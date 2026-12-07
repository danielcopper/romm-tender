"""ArtworkService — cover art download, per-ROM cache, grid publish, cleanup.

Cover art is downloaded per RomM ID into Tender's own per-ROM cover cache
(``{rom_id}.png``), the single source of truth for a ROM's cover. The active
version of a sibling group is *published* onto the shared Steam grid as
``{app_id}p.png`` (a copy, so every sibling keeps its own cache file, ADR-0021).
The persisted ``roms.cover_path`` records the cache path; the frontend reads a
ROM's cover by RomM ID through the base64 query endpoints.

A cache entry is valid only while the server's cover is unchanged: the
persisted ``roms.cover_source`` fingerprint (the full RomM cover source string,
``?ts=…`` cache-buster included) records which server cover the cached bytes
came from, and every sync compares it against the fresh fetch (#1386). A
mismatch re-downloads the cache and republishes the grid copy; a NULL
fingerprint with an existing cache file is adopted without a download, so the
fingerprint's introduction never mass re-downloads an existing library.

The fallback to ``url_cover`` on a RomM 404 and the revalidation on a ts-only
fingerprint change: docs/architecture/backend-architecture.md, "``url_cover``
fallback on a 404 RomM asset" and "Conditional-request revalidation on a
ts-only change".
"""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.artwork_paths import final_filename, grid_image_filenames, staging_filename
from domain.artwork_slot import ArtworkSlot
from domain.cover_refresh import cover_ts_only_change, scan_cover_refresh_candidates
from domain.sync_stage import SyncStage
from lib.errors import Refused, with_system_text
from services.artwork._cover_cache import (
    CoverWrite,
    copy_atomic,
    cover_cache_path,
    cover_meta_path,
    download_cover_atomic,
    read_cover_meta,
    record_cover_meta,
    seed_cache,
)
from services.artwork._cover_set_in_steam import covers_set_in_steam
from services.artwork._steamgriddb_cover import (
    forget_steamgriddb_cover_io,
    steamgriddb_covers_among_io,
    steamgriddb_covers_io,
)

# Emit a cover-download progress frame on the first cover, every Nth cover, and
# the last one, so a large library's cover phase narrates its progress (a moving
# counter, not a frozen bar) without a WebSocket frame per cover.
_COVER_PROGRESS_INTERVAL = 50


def _narrates_cover(processed: int, total: int) -> bool:
    """Whether the *processed*-th cover of *total* gets a progress frame."""
    return processed == 1 or processed == total or processed % _COVER_PROGRESS_INTERVAL == 0


if TYPE_CHECKING:
    import asyncio
    import logging
    from collections.abc import Awaitable, Callable, Collection

    from models.state import ShortcutRegistryEntry
    from services.artwork.orphan_sweep import ArtworkOrphanSweep
    from services.protocols import (
        ConflictRules,
        CoverArtFileStore,
        PendingSyncReader,
        RommRomReader,
        SteamConfigStore,
        UnitOfWorkFactory,
    )


@dataclass(frozen=True)
class ArtworkServiceConfig:
    """``cover_cache_dir`` is Tender's own per-ROM cover cache, never the shared Steam grid dir."""

    romm_api: RommRomReader
    steam_config: SteamConfigStore
    cover_art_file_store: CoverArtFileStore
    cover_cache_dir: str
    loop: asyncio.AbstractEventLoop
    logger: logging.Logger
    get_pending_sync: PendingSyncReader
    uow_factory: UnitOfWorkFactory
    conflict_rules: ConflictRules
    orphan_sweep: ArtworkOrphanSweep


class ArtworkService:
    """Manages artwork downloading, caching, grid publishing, and cleanup.

    A use case an endpoint calls checks its conflict rules at its entry, under
    that endpoint's name, and raises the rule's refusal when one holds
    (GLOSSARY.md → Conflict rules). The library sync's own cover work reaches
    this service through ``ArtworkManager`` and checks no rule.
    """

    def __init__(self, *, config: ArtworkServiceConfig) -> None:
        self._romm_api = config.romm_api
        self._steam_config = config.steam_config
        self._cover_art_file_store = config.cover_art_file_store
        self._cover_cache_dir = config.cover_cache_dir
        self._loop = config.loop
        self._logger = config.logger
        self._get_pending_sync = config.get_pending_sync
        self._uow_factory = config.uow_factory
        self._rules = config.conflict_rules
        self._orphan_sweep = config.orphan_sweep

    # ── Existing cover path check ──────────────────────────────────────────

    def existing_cover_path(self, rom_id: int, grid: str) -> str | None:
        """Return an existing grid cover path for *rom_id*, or ``None``.

        The grid-side fallback for the base64 query: the canonical
        ``{app_id}p.png`` for a bound ROM, else a legacy staging file.
        """
        with self._uow_factory() as uow:
            rom = uow.roms.get(rom_id)
        if rom is not None and rom.shortcut_app_id is not None:
            final = os.path.join(grid, final_filename(rom.shortcut_app_id))
            if self._cover_art_file_store.exists(final):
                return final

        staging = os.path.join(grid, staging_filename(rom_id))
        if self._cover_art_file_store.exists(staging):
            return staging

        return None

    # ── Artwork download ───────────────────────────────────────────────────

    async def download_artwork(
        self,
        all_roms: list[dict[str, Any]],
        emit_progress: Callable[..., Awaitable[None]],
        is_cancelling: Callable[[], bool],
        progress_step: int = 4,
        progress_total_steps: int = 6,
        label: str = "",
        applied_sources: dict[int, str] | None = None,
    ) -> dict[int, str]:
        """Download cover artwork into the per-ROM cache, returning rom_id → cache path.

        Per ROM the short-circuit is: reuse an existing cache file; else seed the
        cache from an already-present grid cover (the released single-version
        flow — avoids a mass re-download on the first sync after the cache
        landed); else download from RomM. The returned cache path becomes the
        pending-sync ``cover_path`` that ``finalize_cover_path`` publishes onto
        the grid once the Steam app_id is known.

        ``applied_sources`` is an optional accumulator the caller passes to learn
        which cover source each resolved ROM's bytes actually came from —
        ``path_cover_large``/``path_cover_small`` for the common case, or the
        ROM's ``url_cover`` when the RomM asset 404s and the external fallback
        wins (#1450). It is filled per resolved ROM (fresh download, reuse, or
        grid seed), so the per-unit commit persists a truthful ``cover_source``
        fingerprint even for fallback covers — the caller keys its own
        derivation off it. Absent/unread, ``download_artwork`` behaves as before.

        A bound ROM whose cover is set in Steam, or chosen by the user, is left
        out of both: nothing is downloaded for it, and with no cache path the commit copies nothing
        over its ``{app_id}p.png`` and adopts no new ``cover_source``, so a
        cover change RomM made stays pending.

        Progress is narrated under the ``fetching`` stage with the ``covers``
        sub-stage (this runs in the per-unit prep phase, before the shortcuts
        are applied) as "Preparing covers for <label>", throttled to the
        first/last/every-Nth cover — the sub-stage places these frames in the
        unit's covers sub-slice of the bar (#1407). ``label`` is the owning
        unit's display name; blank falls back to a bare "Preparing covers".
        """
        cover_paths: dict[int, str] = {}
        grid = self._steam_config.grid_dir()
        if not grid:
            self._logger.warning("Cannot find grid directory, skipping artwork")
            return cover_paths

        self._cover_art_file_store.make_dirs(self._cover_cache_dir)
        left_alone = await self._loop.run_in_executor(None, self._bound_covers_left_alone_io, all_roms)
        total = len(all_roms)
        cover_target = f"Preparing covers for {label}" if label else "Preparing covers"

        for i, rom in enumerate(all_roms):
            if is_cancelling():
                return cover_paths

            processed = i + 1
            if _narrates_cover(processed, total):
                await emit_progress(
                    SyncStage.FETCHING,
                    current=processed,
                    total=total,
                    message=f"{cover_target} ({processed}/{total})",
                    step=progress_step,
                    total_steps=progress_total_steps,
                    sub_stage="covers",
                )

            prepared = await self._prepare_cover(rom, grid, left_alone)
            if prepared is None:
                continue
            cover_paths[rom["id"]], applied_source = prepared
            if applied_sources is not None:
                applied_sources[rom["id"]] = applied_source

        return cover_paths

    async def _prepare_cover(self, rom: dict[str, Any], grid: str, left_alone: set[int]) -> tuple[str, str] | None:
        """Ready *rom*'s cover in the cache, returning ``(cache_path, applied_source)``.

        ``applied_source`` is the cover source the cache bytes came from.
        ``None`` where *rom* has no cover, its ID is among *left_alone*, or
        the download failed, which is logged.
        """
        cover_url = rom.get("path_cover_large") or rom.get("path_cover_small")
        if not cover_url or rom["id"] in left_alone:
            return None

        rom_id = rom["id"]
        cache_path = cover_cache_path(self._cover_cache_dir, rom_id)
        existing, stored_source = self._resolve_cached_cover(rom_id, cache_path, grid, cover_url)
        if existing:
            return existing, cover_url

        try:
            result = await self._loop.run_in_executor(
                None,
                self._fetch_and_record_cover,
                rom_id,
                cover_url,
                cache_path,
                rom.get("url_cover"),
                stored_source,
            )
        except Exception as e:
            self._logger.warning(f"Failed to download artwork for {rom['name']}: {e}")
            return None
        return cache_path, result.applied_source

    def _resolve_cached_cover(
        self, rom_id: int, cache_path: str, grid: str, cover_url: str
    ) -> tuple[str | None, str | None]:
        """Resolve *rom_id*'s cache cover, returning ``(reuse_path, stored_source)``.

        ``reuse_path`` is a ready cache cover to reuse, or ``None`` when a
        download is needed; ``stored_source`` is the persisted
        ``roms.cover_source`` fingerprint (surfaced so the caller can decide
        between a plain download and a #1454 conditional revalidation without a
        second DB read).

        The reuse gate is fingerprint-aware (#1386): a persisted
        ``roms.cover_source`` that differs from the fresh *cover_url* means the
        server-side cover changed since the cache was written, so neither the
        cache file nor the grid seed may be reused — the caller downloads
        fresh. A ``None`` fingerprint (pre-migration row, or no row yet) adopts
        whatever local bytes exist, matching the pre-fingerprint behaviour.

        With the fingerprint unchanged/unknown: a cache hit reuses the file. On
        a miss, a **single-version** bound ROM whose grid ``{app_id}p.png``
        already exists seeds the cache from it (grid → cache copy) so the
        released single-version install is not re-downloaded. A multi-version
        group is *never* seeded: its members share one grid file that holds
        whatever version was last published, so seeding would copy a different
        version's art into this ROM's cache — those members download their own
        cover fresh instead (ADR-0021 / #1346).
        """
        with self._uow_factory() as uow:
            rom = uow.roms.get(rom_id)
            stored_source = rom.cover_source if rom is not None else None
            seedable = rom is not None and rom.shortcut_app_id is not None and not self._is_multi_version(uow, rom)
            app_id = rom.shortcut_app_id if rom is not None else None
        if stored_source is not None and stored_source != cover_url:
            return None, stored_source
        if self._cover_art_file_store.exists(cache_path):
            return cache_path, stored_source
        if seedable and app_id is not None:
            final = os.path.join(grid, final_filename(app_id))
            if self._cover_art_file_store.exists(final) and seed_cache(
                final, cache_path, file_store=self._cover_art_file_store, logger=self._logger
            ):
                return cache_path, stored_source
        return None, stored_source

    @staticmethod
    def _is_multi_version(uow: Any, rom: Any) -> bool:
        """True when *rom*'s sibling group holds more than one synced row.

        A NULL ``sibling_group_key`` is a solo row (single version). A non-NULL
        key may still be a single-version group (synced singles carry a derived
        key), so group *size* — not key presence — is the test.
        """
        group_key = rom.sibling_group_key
        if group_key is None:
            return False
        members = iter(uow.roms.iter_by_group_key(group_key))
        if next(members, None) is None:
            return False
        return next(members, None) is not None

    # ── Cover-cache invalidation pass (#1386) ──────────────────────────────

    async def refresh_changed_covers(
        self,
        all_roms: list[dict[str, Any]],
        registry: dict[str, dict[str, Any]],
        emit_progress: Callable[..., Awaitable[None]],
        is_cancelling: Callable[[], bool],
        progress_step: int = 4,
        progress_total_steps: int = 6,
        label: str = "",
    ) -> list[dict[str, int]]:
        """Refresh the cover cache of every BOUND fetched ROM whose server cover changed.

        The delta-restricted apply never re-downloads a skipped ROM's cover, so a
        server-side cover change would otherwise stay invisible forever. This
        pass runs over a unit's live fetch (*all_roms*) before the apply: for
        each bound ROM whose persisted ``cover_source`` differs from the fresh
        cover string, the cache file is re-downloaded (atomic tmp+rename — a
        failed download leaves the old bytes AND the old fingerprint intact, so
        the change is retried next sync), the grid ``{app_id}p.png`` copy is
        republished, and the new fingerprint is persisted. A ``None`` stored
        fingerprint with an existing cache file is ADOPTED without a download
        (the pre-fingerprint upgrade path — no thundering herd); with no cache
        file it is left for the apply path, as before. Unbound ROMs are the
        apply path's job and are never touched here.

        *registry* is the caller's bound-row projection keyed by ``str(rom_id)``
        (each entry carrying ``app_id`` and ``cover_source``) — the same read
        the apply's group collapse diffs against, so the pass opens no extra
        per-ROM DB lookups of its own.

        A changed cover that is set in Steam, or that the user chose
        (:meth:`_covers_left_alone_io`), is skipped: its cache and its fingerprint stay as they are, so RomM's
        change stays pending (what becomes of it: docs/architecture/backend-architecture.md,
        "Cover-cache invalidation"). An automatic cover Tender picked from
        SteamGridDB while RomM had none counts as changed once RomM has one,
        whatever its fingerprint, is downloaded whole, and loses its record
        once RomM's cover is in its place.

        Returns the refreshed ``[{"rom_id", "app_id"}]`` list — the shortcuts
        whose Steam tile the frontend must re-apply via
        ``SetCustomArtworkForApp`` (the grid file alone leaves the in-session
        tile stale until a client restart). One ROM's failure never aborts the
        pass. Progress is narrated under the ``fetching`` stage with the
        ``covers`` sub-stage (the same sub-slice as the cover-download loop,
        #1407), throttled the same way.
        """
        adoptions, changed = await self._loop.run_in_executor(
            None, self._scan_cover_refresh_candidates, all_roms, registry
        )
        if adoptions:
            await self._loop.run_in_executor(None, self._adopt_cover_sources_io, adoptions)
        changed = await self._without_covers_left_alone(changed)
        if not changed:
            return []

        self._cover_art_file_store.make_dirs(self._cover_cache_dir)
        grid = self._steam_config.grid_dir()
        url_covers = {int(rom["id"]): rom.get("url_cover") for rom in all_roms if "id" in rom}
        refresh_target = f"Refreshing covers for {label}" if label else "Refreshing covers"
        refreshed: list[dict[str, int]] = []
        total = len(changed)
        for i, (rom_id, app_id, cover_url) in enumerate(changed):
            if is_cancelling():
                break
            processed = i + 1
            if _narrates_cover(processed, total):
                await emit_progress(
                    SyncStage.FETCHING,
                    current=processed,
                    total=total,
                    message=f"{refresh_target} ({processed}/{total})",
                    step=progress_step,
                    total_steps=progress_total_steps,
                    sub_stage="covers",
                )
            stored_source = registry.get(str(rom_id), {}).get("cover_source")
            ok = await self._loop.run_in_executor(
                None, self._refresh_one_cover_io, rom_id, app_id, cover_url, grid, url_covers.get(rom_id), stored_source
            )
            if ok:
                refreshed.append({"rom_id": rom_id, "app_id": app_id})
        if refreshed:
            self._logger.info(f"Cover refresh: {len(refreshed)} of {total} changed cover(s) re-downloaded")
        return refreshed

    async def count_cover_refreshes(self, all_roms: list[dict[str, Any]], registry: dict[str, dict[str, Any]]) -> int:
        """The preview's cover work: how many covers :meth:`refresh_changed_covers` would refresh.

        The changed covers of the kernel the pass scans by
        (:func:`domain.cover_refresh.scan_cover_refresh_candidates`), less the
        ones set in Steam or chosen by the user, read the same way the pass
        reads them. It reads the grid directory, the cover cache, the recorded
        outcomes and the choices; it downloads and writes nothing.
        """
        steamgriddb = await self._loop.run_in_executor(
            None, steamgriddb_covers_among_io, self._uow_factory, all_roms, registry
        )
        changed = scan_cover_refresh_candidates(all_roms, registry, steamgriddb).changed
        return len(await self._without_covers_left_alone(changed))

    async def _without_covers_left_alone(self, changed: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
        if not changed:
            return []
        covers = [(rom_id, app_id) for rom_id, app_id, _ in changed]
        left_alone = await self._loop.run_in_executor(None, self._covers_left_alone_io, covers)
        if left_alone:
            self._logger.info(
                f"Cover refresh: {len(left_alone)} changed cover(s) set in Steam or chosen by the user are left alone"
            )
        return [entry for entry in changed if entry[0] not in left_alone]

    def _covers_left_alone_io(self, covers: Collection[tuple[int, int]]) -> set[int]:
        """The ROMs among *covers*, ``(rom_id, app_id)`` pairs, whose cover the sync leaves alone.

        A cover set in Steam, and one the user chose from SteamGridDB, which
        the RomM cover refresh leaves alone until the slot is set back to
        automatic.
        """
        return self._covers_set_in_steam_io(covers) | self._chosen_covers_io([rom_id for rom_id, _ in covers])

    def _covers_set_in_steam_io(self, covers: Collection[tuple[int, int]]) -> set[int]:
        """The ROMs among *covers*, ``(rom_id, app_id)`` pairs, whose cover is set in Steam."""
        return covers_set_in_steam(
            covers,
            steam_config=self._steam_config,
            file_store=self._cover_art_file_store,
            uow_factory=self._uow_factory,
            cover_cache_dir=self._cover_cache_dir,
            logger=self._logger,
        )

    def _chosen_covers_io(self, rom_ids: Collection[int]) -> set[int]:
        """The ROMs among *rom_ids* whose cover the user chose, in one short read UoW."""
        if not rom_ids:
            return set()
        with self._uow_factory() as uow:
            return {rom_id for rom_id in rom_ids if uow.artwork_slot_choices.get(rom_id, ArtworkSlot.COVER) is not None}

    def _bound_covers_left_alone_io(self, all_roms: list[dict[str, Any]]) -> set[int]:
        """The ROMs among *all_roms* bound to a shortcut whose cover the apply's download leaves alone.

        Besides those the refresh leaves alone, a cover that is Tender's
        SteamGridDB pick: only the refresh replaces it, never a seed from it.
        """
        with self._uow_factory() as uow:
            bound = [
                (rom.rom_id, rom.shortcut_app_id)
                for raw in all_roms
                if "id" in raw and (rom := uow.roms.get(int(raw["id"]))) is not None and rom.shortcut_app_id is not None
            ]
        return self._covers_left_alone_io(bound) | steamgriddb_covers_io(self._uow_factory, [rom for rom, _ in bound])

    def is_cover_set_in_steam(self, rom_id: int, app_id: int) -> bool:
        """Implements ``services.protocols.CoverSlotReader.is_cover_set_in_steam``."""
        return int(rom_id) in self._covers_set_in_steam_io([(int(rom_id), int(app_id))])

    def _scan_cover_refresh_candidates(
        self, all_roms: list[dict[str, Any]], registry: dict[str, dict[str, Any]]
    ) -> tuple[list[tuple[int, str]], list[tuple[int, int, str]]]:
        """Split a unit's fetched ROMs into fingerprint adoptions and changed covers.

        Returns ``(adoptions, changed)``: ``adoptions`` are ``(rom_id, fresh_source)``
        pairs whose stored fingerprint is ``None`` but whose cache file exists (adopt
        without download); ``changed`` are ``(rom_id, app_id, fresh_source)`` triples
        whose stored fingerprint differs from the fresh one (re-download + republish).
        Only BOUND rows qualify — *registry* projects them, so a ROM with no fresh
        cover, no registry entry, or an unchanged fingerprint is skipped; the
        compare itself is :func:`domain.cover_refresh.scan_cover_refresh_candidates`
        (the kernel the preview count shares). I/O here is the cache-existence
        check on NULL-fingerprint rows and the read of the ROMs whose automatic
        cover is Tender's SteamGridDB pick.
        """
        steamgriddb = steamgriddb_covers_among_io(self._uow_factory, all_roms, registry)
        scan = scan_cover_refresh_candidates(all_roms, registry, steamgriddb)
        adoptions = [
            (rom_id, fresh)
            for rom_id, fresh in scan.null_fingerprint
            if self._cover_art_file_store.exists(cover_cache_path(self._cover_cache_dir, rom_id))
        ]
        return adoptions, scan.changed

    def _adopt_cover_sources_io(self, adoptions: list[tuple[int, str]]) -> None:
        """Persist adopted fingerprints (no download) in one short write UoW."""
        with self._uow_factory() as uow:
            for rom_id, source in adoptions:
                rom = uow.roms.get(rom_id)
                if rom is None:
                    continue
                rom.adopt_cover_source(source)
                uow.roms.save(rom)

    def _refresh_one_cover_io(
        self,
        rom_id: int,
        app_id: int,
        cover_url: str,
        grid: str | None,
        url_cover: str | None = None,
        stored_source: str | None = None,
    ) -> bool:
        """Re-download (or revalidate) one changed cover, republish, persist the fingerprint.

        Ordered so nothing advances on failure: the fetch either replaces the
        cache in full (200), keeps it on a 304 revalidation (#1454), or leaves the
        old bytes on error. A 200 republishes the grid ``{app_id}p.png`` (a missing
        grid dir skips the publish — the cache is the source of truth), persists
        the new ``cover_source``, and returns ``True`` so the frontend re-applies
        the tile; a 304 only persists the fingerprint (the bytes and the tile are
        already current) and returns ``False``; a failure persists nothing and
        returns ``False``. The persisted fingerprint is the source actually
        applied — *url_cover* when the RomM asset 404s and the fallback wins
        (#1450), else *cover_url*. When *stored_source* differs from *cover_url* by
        only its ``?ts=`` and a validator sidecar exists, the fetch revalidates
        with a conditional request instead of re-downloading. In place of
        Tender's SteamGridDB pick, RomM's cover is downloaded whole, and the
        pick's record goes once RomM's cover is published.
        """
        cache_path = cover_cache_path(self._cover_cache_dir, rom_id)
        steamgriddb_cover = bool(steamgriddb_covers_io(self._uow_factory, [rom_id]))
        if steamgriddb_cover:
            stored_source = None
        try:
            result = self._fetch_and_record_cover(rom_id, cover_url, cache_path, url_cover, stored_source)
        except Exception as e:
            self._logger.warning(f"Cover refresh: failed to download cover for rom {rom_id}: {e}")
            return False
        if result.not_modified:
            # A 304 confirmed the cached bytes — and the already-published grid
            # tile — are current; only the fingerprint advances. No republish and
            # no ``refreshed`` entry (the frontend need not re-apply an unchanged
            # tile), the whole point of the #1454 revalidation.
            self._persist_cover_source(rom_id, result.applied_source)
            return False
        if grid:
            self.finalize_cover_path(grid, cache_path, app_id, str(rom_id))
        self._persist_cover_source(rom_id, result.applied_source)
        if steamgriddb_cover:
            forget_steamgriddb_cover_io(self._uow_factory, rom_id)
        return True

    def _persist_cover_source(self, rom_id: int, source: str) -> None:
        """Record the confirmed cover fingerprint on the ROM row in a short write UoW."""
        with self._uow_factory() as uow:
            rom = uow.roms.get(rom_id)
            if rom is None:
                return
            rom.adopt_cover_source(source)
            uow.roms.save(rom)

    # ── Cover download-or-revalidate ───────────────────────────────────────

    def _fetch_and_record_cover(
        self, rom_id: int | str, cover_url: str, cache_path: str, url_cover: str | None, stored_source: str | None
    ) -> CoverWrite:
        """Download-or-revalidate *rom_id*'s cover and record its validator sidecar (#1454).

        Sync worker for the executor. Revalidates with a conditional request
        (instead of re-downloading) only when *stored_source* differs from
        *cover_url* by ONLY its ``?ts=`` cache-buster, a validator sidecar
        exists, and the cache file is present. Otherwise it is a plain
        download. Either way the sidecar is refreshed from the response so the
        *next* sync can revalidate. Returns the :class:`CoverWrite` the caller
        persists as the ``cover_source`` fingerprint.
        """
        etag, last_modified = read_cover_meta(self._cover_cache_dir, rom_id, file_store=self._cover_art_file_store)
        revalidate = (
            bool(etag or last_modified)
            and cover_ts_only_change(stored_source, cover_url)
            and self._cover_art_file_store.exists(cache_path)
        )
        result = download_cover_atomic(
            cover_url,
            cache_path,
            url_cover,
            etag if revalidate else None,
            last_modified if revalidate else None,
            romm_api=self._romm_api,
            file_store=self._cover_art_file_store,
            logger=self._logger,
        )
        record_cover_meta(self._cover_cache_dir, rom_id, result, file_store=self._cover_art_file_store)
        return result

    # ── Artwork finalisation ───────────────────────────────────────────────

    def finalize_cover_path(self, grid: str | None, cover_path: str, app_id: int, rom_id_str: str) -> str:
        """Publish the per-ROM cache cover onto the grid as ``{app_id}p.png``.

        Copies (never renames) the cache cover so the per-ROM cache file
        survives — the group's siblings each keep their own cover even though
        they share the one grid file. Returns *cover_path* (the cache path, the
        persisted ``roms.cover_path``). A legacy row whose ``cover_path`` is
        already the grid file, or a missing staged file, degrades to the grid
        path so callers still resolve an on-disk cover.
        """
        if not grid or not cover_path:
            return cover_path
        final_path = os.path.join(grid, final_filename(app_id))
        if not self._cover_art_file_store.exists(cover_path):
            return final_path if self._cover_art_file_store.exists(final_path) else cover_path
        if cover_path != final_path:
            try:
                copy_atomic(cover_path, final_path, file_store=self._cover_art_file_store)
            except OSError as e:
                self._logger.warning(f"Failed to copy artwork for rom {rom_id_str}: {e}")
        return cover_path

    # ── Artwork removal ────────────────────────────────────────────────────

    def remove_artwork_files(self, grid: str, rom_id: str | int, entry: ShortcutRegistryEntry) -> None:
        """Remove all artwork files for a registry entry, including the cache cover.

        Sweeps the FULL grid-image set for the removed shortcut's appId —
        portrait/wide/hero/logo/icon across png/jpg/jpeg — not just the
        ``{app_id}p.png`` Tender itself writes: Steam (or the user) may
        have saved companion art beside the portrait, and a removed shortcut
        must not leave any of it behind.
        """
        # The persisted cover_path (a cache path, or a legacy grid path)
        cover_path = entry.get("cover_path", "")
        if cover_path and self._cover_art_file_store.exists(cover_path):
            self._cover_art_file_store.remove_file(cover_path)
        # Sweep every grid-image form for the removed shortcut's appId
        app_id = entry.get("app_id")
        if app_id:
            self.remove_grid_images(grid, app_id)
        # Fallback: legacy artwork_id format
        artwork_id = entry.get("artwork_id")
        if artwork_id:
            self.remove_grid_images(grid, artwork_id)
        # Clean up any leftover staging file
        staging = os.path.join(grid, staging_filename(rom_id))
        if self._cover_art_file_store.exists(staging):
            self._cover_art_file_store.remove_file(staging)
        # Remove the per-ROM cover cache file
        cache_path = cover_cache_path(self._cover_cache_dir, rom_id)
        if self._cover_art_file_store.exists(cache_path):
            self._cover_art_file_store.remove_file(cache_path)
        # Remove the per-ROM cover-validator sidecar (#1454)
        meta_path = cover_meta_path(self._cover_cache_dir, rom_id)
        if self._cover_art_file_store.exists(meta_path):
            self._cover_art_file_store.remove_file(meta_path)

    def remove_grid_images(self, grid: str, app_id: int | str) -> None:
        """Remove every grid-image form for *app_id* from the grid dir."""
        for filename in grid_image_filenames(app_id):
            path = os.path.join(grid, filename)
            if self._cover_art_file_store.exists(path):
                self._cover_art_file_store.remove_file(path)

    # ── Artwork base64 query ───────────────────────────────────────────────

    async def _read_base64(self, path: str) -> str | None:
        """Read *path* and return its base64 string, or ``None`` on failure."""
        try:
            data = await self._loop.run_in_executor(None, self._cover_art_file_store.read_bytes, path)
            return base64.b64encode(data).decode("ascii")
        except Exception as e:
            self._logger.warning(f"Failed to read artwork for {path}: {e}")
            return None

    async def get_artwork_base64(self, rom_id: int) -> dict[str, Any]:
        """Return base64-encoded cover artwork for a single ROM (read-only).

        Resolution order: the in-flight sync's pending cover path → the ROM
        row's persisted ``cover_path`` (a cache path, or a legacy grid path —
        read as-is) → the per-ROM cache file → a legacy staging file → the grid
        ``{app_id}p.png`` fallback.
        """
        cover_path = self._recorded_cover_path(rom_id)

        # 4/5. Legacy staging + grid {app_id}p.png fallback (grid-dir bound)
        grid = self._steam_config.grid_dir()
        if not cover_path and grid:
            cover_path = self._grid_cover_path(rom_id, grid)

        if cover_path and self._cover_art_file_store.exists(cover_path):
            b64 = await self._read_base64(cover_path)
            if b64 is not None:
                return {"base64": b64}

        return {"base64": None}

    def _recorded_cover_path(self, rom_id: int) -> str:
        """The cover path the first three of :meth:`get_artwork_base64`'s places name; ``""`` where none does."""
        # 1. Pending sync data (in-flight sync's staged cache path)
        pending = self._get_pending_sync().get(rom_id, {})
        if cover_path := pending.get("cover_path", ""):
            return cover_path

        # 2. Persisted cover path on the ROM row (cache or legacy grid path)
        with self._uow_factory() as uow:
            rom = uow.roms.get(rom_id)
        if rom is not None and rom.cover_path:
            return rom.cover_path

        # 3. Per-ROM cover cache file
        cache_path = cover_cache_path(self._cover_cache_dir, rom_id)
        if self._cover_art_file_store.exists(cache_path):
            return cache_path
        return ""

    def _grid_cover_path(self, rom_id: int, grid: str) -> str:
        """*rom_id*'s legacy staging file in *grid*, else its grid ``{app_id}p.png``; ``""`` where neither exists."""
        staging = os.path.join(grid, staging_filename(rom_id))
        if self._cover_art_file_store.exists(staging):
            return staging
        return self.existing_cover_path(rom_id, grid) or ""

    async def fetch_cover_base64(self, rom_id: int) -> dict[str, Any]:
        """Cache-first cover fetch for the version picker (ADR-0021).

        A cache hit reads the per-ROM cache cover directly; a miss fetches the
        ROM's cover from RomM into the cache and returns the fresh bytes. Works
        for a group version that has no local ``roms`` row (the picker lists
        not-yet-synced siblings). Every failure — server unreachable, no cover,
        read error — returns ``{"base64": None}`` silently; a data endpoint, not
        a ``{success, reason, message}`` result, except that a call made while a
        cleanup is running is refused. Never re-downloads a cached cover.
        """
        async with self._rules.hold("fetch_cover_base64", prune=True):
            rom_id = int(rom_id)
            cache_path = cover_cache_path(self._cover_cache_dir, rom_id)
            if self._cover_art_file_store.exists(cache_path):
                return {"base64": await self._read_base64(cache_path)}

            try:
                rom = await self._loop.run_in_executor(None, self._romm_api.get_rom, rom_id)
            except Exception as e:
                self._logger.warning(f"fetch_cover: failed to fetch rom {rom_id}: {e}")
                return {"base64": None}
            if not rom:
                return {"base64": None}

            cover_url = rom.get("path_cover_large") or rom.get("path_cover_small")
            if not cover_url:
                return {"base64": None}

            self._cover_art_file_store.make_dirs(self._cover_cache_dir)
            try:
                await self._loop.run_in_executor(
                    None, self._fetch_and_record_cover, rom_id, cover_url, cache_path, rom.get("url_cover"), None
                )
            except Exception as e:
                self._logger.warning(f"fetch_cover: failed to download cover for rom {rom_id}: {e}")
                return {"base64": None}

            return {"base64": await self._read_base64(cache_path)}

    # ── Cover refresh (single-ROM repair) ──────────────────────────────────

    async def refresh_cover(self, rom_id: int) -> dict[str, Any]:
        """Re-download a ROM's RomM cover into the cache and republish it.

        Looks up the ROM's current ``shortcut_app_id`` from ``uow.roms``,
        fetches the fresh cover URL from RomM, downloads it into the per-ROM
        cache (overwriting any stale cache file — this is an explicit repair, so
        it never short-circuits on a cache hit), publishes the cache cover onto
        the grid as ``{app_id}p.png``, and records the cache path via
        ``Rom.update_cover_path`` plus the confirmed ``cover_source``
        fingerprint (#1386). ADR-0006: the read and write each own a short
        UoW with the RomM/file I/O in between, outside any transaction.

        The answer carries an ``sgdb_artwork`` lease in ``prune_lease_token``
        for the frontend to hand the cover to Steam under. Refuses with
        ``not_synced``, ``no_grid_dir``, ``not_found`` (RomM answered no ROM),
        ``no_cover``, and ``download_failed`` where this device raises an
        ``OSError`` around the download — the cover's folder, the file the
        download writes, the move into place, the validator sidecar; the ROM
        row is left as it was. A RomM error propagates.
        """
        async with self._rules.hold("refresh_cover_artwork", update=True, migration=True, prune=True):
            answer = await self.refresh_cover_unchecked(rom_id)
            return {**answer, "prune_lease_token": await self._rules.acquire_lease("sgdb_artwork")}

    async def refresh_cover_unchecked(self, rom_id: int) -> dict[str, Any]:
        """:meth:`refresh_cover` without its conflict rules, for a use case that checked its own.

        Implements ``services.protocols.CoverSlotReader.refresh_cover_unchecked``.
        """
        app_id = await self._loop.run_in_executor(None, self._read_bound_app_id, rom_id)
        if app_id is None:
            raise Refused("not_synced", "ROM is not synced to Steam")

        grid = self._steam_config.grid_dir()
        if not grid:
            raise Refused("no_grid_dir", "Steam grid directory not found")

        rom = await self._loop.run_in_executor(None, self._romm_api.get_rom, rom_id)
        if not rom:
            raise Refused("not_found", "Could not fetch ROM from server")

        cover_url = rom.get("path_cover_large") or rom.get("path_cover_small")
        if not cover_url:
            raise Refused("no_cover", "RomM has no cover artwork")

        cache_path = cover_cache_path(self._cover_cache_dir, rom_id)
        self._cover_art_file_store.make_dirs(self._cover_cache_dir)
        try:
            # A manual repair forces a fresh download (stored_source=None never
            # matches, so it never revalidates), but still seeds the validator.
            result = await self._loop.run_in_executor(
                None, self._fetch_and_record_cover, rom_id, cover_url, cache_path, rom.get("url_cover"), None
            )
        except OSError as e:
            self._logger.warning(f"refresh_cover: failed to save the cover for rom {rom_id}: {e}")
            raise Refused("download_failed", with_system_text("The cover could not be saved on this device", e)) from e

        self.finalize_cover_path(grid, cache_path, app_id, str(rom_id))
        await self._loop.run_in_executor(None, self._persist_cover_path, rom_id, cache_path, result.applied_source)
        await self._loop.run_in_executor(None, forget_steamgriddb_cover_io, self._uow_factory, rom_id)

        return {
            "success": True,
            "message": "Cover refreshed",
            "cover_path": cache_path,
        }

    def _read_bound_app_id(self, rom_id: int) -> int | None:
        """Return the ROM's ``shortcut_app_id``, or ``None`` when unsynced/unbound."""
        with self._uow_factory() as uow:
            rom = uow.roms.get(rom_id)
        return rom.shortcut_app_id if rom is not None else None

    def _persist_cover_path(self, rom_id: int, cover_path: str, cover_source: str) -> None:
        """Record *cover_path* + the confirmed *cover_source* fingerprint in one write UoW."""
        with self._uow_factory() as uow:
            rom = uow.roms.get(rom_id)
            if rom is None:
                return
            rom.update_cover_path(cover_path)
            rom.adopt_cover_source(cover_source)
            uow.roms.save(rom)

    # ── Orphaned artwork ───────────────────────────────────────────────────

    def is_staging_file_orphaned(self, grid: str, registry: dict[str, int], rom_id: str) -> bool:
        return self._orphan_sweep.is_staging_file_orphaned(grid, registry, rom_id)

    def prune_orphaned_staging_artwork(self) -> None:
        self._orphan_sweep.prune_orphaned_staging_artwork()

    def prune_orphaned_cover_cache(self) -> None:
        self._orphan_sweep.prune_orphaned_cover_cache()

    async def cleanup_orphaned_grid_images(self, live_app_ids: list[int], dry_run: bool) -> dict[str, Any]:
        async with self._rules.hold("cleanup_orphaned_grid_images", update=True, migration=True, sync=True, prune=True):
            return await self._orphan_sweep.cleanup_orphaned_grid_images(live_app_ids, dry_run)
