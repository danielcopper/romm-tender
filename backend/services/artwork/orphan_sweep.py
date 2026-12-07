from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.artwork_paths import (
    COVER_META_SUFFIX,
    TMP_SUFFIX,
    final_filename,
    is_shortcut_app_id,
    parse_grid_image_app_id,
)
from lib.errors import Refused

if TYPE_CHECKING:
    import asyncio
    import logging

    from services.protocols import CoverArtFileStore, SteamConfigStore, UnitOfWorkFactory


@dataclass(frozen=True)
class ArtworkOrphanSweepConfig:
    steam_config: SteamConfigStore
    cover_art_file_store: CoverArtFileStore
    cover_cache_dir: str
    loop: asyncio.AbstractEventLoop
    logger: logging.Logger
    uow_factory: UnitOfWorkFactory


class ArtworkOrphanSweep:
    """Removes the cover cache entries, staging files and grid images no ROM or shortcut owns any more."""

    def __init__(self, *, config: ArtworkOrphanSweepConfig) -> None:
        self._steam_config = config.steam_config
        self._cover_art_file_store = config.cover_art_file_store
        self._cover_cache_dir = config.cover_cache_dir
        self._loop = config.loop
        self._logger = config.logger
        self._uow_factory = config.uow_factory

    def is_staging_file_orphaned(self, grid: str, registry: dict[str, int], rom_id: str) -> bool:
        """Check if a staging artwork file is orphaned (not bound or has final artwork).

        *registry* is a ``{str(rom_id): shortcut_app_id}`` map of the
        currently-bound ROMs (built from ``uow.roms``). A rom_id absent
        from it is unbound/stale → orphaned. A bound rom_id whose final
        ``{app_id}p.png`` already exists no longer needs the staging file.
        """
        if rom_id not in registry:
            return True
        app_id = registry[rom_id]
        if app_id:
            final = os.path.join(grid, final_filename(app_id))
            return self._cover_art_file_store.exists(final)
        return False

    def prune_orphaned_staging_artwork(self) -> None:
        """Remove orphaned romm_{rom_id}_cover.png staging files from Steam grid dir."""
        grid = self._steam_config.grid_dir()
        if not grid or not self._cover_art_file_store.is_dir(grid):
            return
        with self._uow_factory() as uow:
            registry = {
                str(rom.rom_id): rom.shortcut_app_id for rom in uow.roms.iter_all() if rom.shortcut_app_id is not None
            }
        pruned = []
        for filename in self._cover_art_file_store.listdir(grid):
            if not filename.startswith("romm_") or not filename.endswith("_cover.png"):
                continue
            try:
                rom_id = filename[len("romm_") : -len("_cover.png")]
                int(rom_id)
            except (ValueError, IndexError):
                continue
            if not self.is_staging_file_orphaned(grid, registry, rom_id):
                continue
            try:
                self._cover_art_file_store.remove_file(os.path.join(grid, filename))
                pruned.append(filename)
            except OSError as e:
                self._logger.warning(f"Failed to remove orphaned staging artwork {filename}: {e}")
        if pruned:
            self._logger.info(f"Pruned {len(pruned)} orphaned staging artwork file(s)")

    def prune_orphaned_cover_cache(self) -> None:
        """Remove per-ROM cover cache files whose rom_id no longer has a ``roms`` row.

        A cache entry is keyed by RomM ID; every synced sibling (bound or not)
        keeps a row, so its cover survives. A file for a rom_id absent from
        ``roms`` — a removed ROM, or a server-only version whose cover the picker
        cached without ever syncing it — is orphaned.
        """
        cache_dir = self._cover_cache_dir
        if not self._cover_art_file_store.is_dir(cache_dir):
            return
        with self._uow_factory() as uow:
            known = {rom.rom_id for rom in uow.roms.iter_all()}
        pruned = [
            filename
            for filename in self._cover_art_file_store.listdir(cache_dir)
            if self._prune_cache_file(cache_dir, filename, known)
        ]
        if pruned:
            self._logger.info(f"Pruned {len(pruned)} orphaned cover cache file(s)")

    def _prune_cache_file(self, cache_dir: str, filename: str, known: set[int]) -> bool:
        """Remove *filename* from the cover cache when it is orphaned; return whether it was removed.

        *known* holds the rom_ids that have a ``roms`` row.
        """
        # Sweep any leftover atomic-write ``.tmp`` (a crash between write and
        # rename): it belongs to no ROM's live cache. Covers both the cover
        # ``.tmp`` and a crashed validator-sidecar ``.cover-meta.json.tmp``.
        if filename.endswith(TMP_SUFFIX):
            return self._remove_cache_file(cache_dir, filename)
        if filename.endswith(COVER_META_SUFFIX):
            return self._prune_cache_stem(cache_dir, filename, filename[: -len(COVER_META_SUFFIX)], known)
        if not filename.endswith(".png"):
            return False
        return self._prune_cache_stem(cache_dir, filename, filename[: -len(".png")], known)

    def _prune_cache_stem(self, cache_dir: str, filename: str, stem: str, known: set[int]) -> bool:
        """Remove *filename* iff *stem* is a numeric rom_id absent from *known*.

        Shared by the cache-file (``{rom_id}.png``) and validator-sidecar
        (``{rom_id}.cover-meta.json``) sweeps: a non-numeric stem or a live
        rom_id is kept, an orphaned one is removed. Returns whether it was
        removed.
        """
        try:
            rom_id = int(stem)
        except ValueError:
            return False
        if rom_id in known:
            return False
        return self._remove_cache_file(cache_dir, filename)

    def _remove_cache_file(self, cache_dir: str, filename: str) -> bool:
        """Remove one cover-cache file; return whether it was removed."""
        try:
            self._cover_art_file_store.remove_file(os.path.join(cache_dir, filename))
            return True
        except OSError as e:
            self._logger.warning(f"Failed to remove orphaned cover cache {filename}: {e}")
            return False

    async def cleanup_orphaned_grid_images(self, live_app_ids: list[int], dry_run: bool) -> dict[str, Any]:
        """``dry_run`` counts the candidates without deleting (the first tap of the QAM confirm flow).

        The real run hard-deletes and reports ``removed_count`` beside its own
        ``candidate_count``. It re-derives the candidates rather than trusting
        the dry run's, so its count can differ from the one the dry run
        answered; any shortfall of ``removed_count`` below it is candidates
        whose unlink failed, which are still on disk.
        """
        grid = self._steam_config.grid_dir()
        if not grid or not self._cover_art_file_store.is_dir(grid):
            raise Refused("no_grid_dir", "Steam grid directory not found")
        live = {int(app_id) for app_id in live_app_ids}
        return await self._loop.run_in_executor(None, self._cleanup_orphaned_grid_images_io, grid, live, dry_run)

    def _cleanup_orphaned_grid_images_io(self, grid: str, live: set[int], dry_run: bool) -> dict[str, Any]:
        """Sync worker: sanity-check the live set, scan the grid dir, delete orphans.

        The sanity guard runs before any deletion: every bound
        ``roms.shortcut_app_id`` must appear in *live*, else the scan missed
        at least one real shortcut and nothing can be trusted as orphaned.
        """
        with self._uow_factory() as uow:
            bound = {rom.shortcut_app_id for rom in uow.roms.iter_all() if rom.shortcut_app_id is not None}
        missing = bound - live
        if missing:
            raise Refused(
                "incomplete_scan",
                f"Steam's shortcut scan is missing {len(missing)} synced shortcut(s) — "
                "the scan is incomplete, nothing was removed.",
            )

        orphans: list[str] = []
        for filename in self._cover_art_file_store.listdir(grid):
            app_id = parse_grid_image_app_id(filename)
            if app_id is None or not is_shortcut_app_id(app_id) or app_id in live:
                continue
            if self._cover_art_file_store.is_dir(os.path.join(grid, filename)):
                continue
            orphans.append(filename)

        if dry_run:
            return {"success": True, "candidate_count": len(orphans)}

        removed = 0
        for filename in orphans:
            try:
                self._cover_art_file_store.remove_file(os.path.join(grid, filename))
                removed += 1
            except OSError as e:
                self._logger.warning(f"Failed to remove orphaned grid image {filename}: {e}")
        if removed:
            self._logger.info(f"Removed {removed} orphaned grid image(s)")
        return {"success": True, "candidate_count": len(orphans), "removed_count": removed}
