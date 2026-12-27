"""RomM API adapter.

Single adapter covering the full RomM REST surface. All methods map
directly to HTTP endpoints via RommHttpAdapter.
"""

from __future__ import annotations

import logging
import reprlib
import urllib.parse
from typing import TYPE_CHECKING, Any

from domain.game_files import file_ids_query
from domain.hidden_roms import hidden_rom_ids
from domain.platform_listing import folder_without_an_id
from domain.rom_id import is_rom_id
from lib.errors import (
    PairingCodeInvalidError,
    PairingCodeOwnerDisabledError,
    PairingCodeRateLimitedError,
    PairingCodeTokenGoneError,
    RommApiError,
    RommForbiddenError,
    RommNotFoundError,
    RommPlatformListingUnreadable,
    RommServerError,
    RommSyncDisabledError,
)
from lib.romm_paging import LIST_PAGE_SIZE

# RomM 5.0.0 returns a 400 with this exact FastAPI detail from ``negotiate`` when
# the user disabled sync for this device server-side (the only API-mode
# enforcement point of the per-device ``sync_enabled`` switch). Matched verbatim:
# a changed server copy safely degrades to the prior sessionless behavior rather
# than mistranslating an unrelated 400.
_SYNC_DISABLED_DETAIL = "Sync is disabled for this device"

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from adapters.romm.http import RommHttpAdapter
    from models.cover import CoverRevalidation
    from models.play_sessions import PlaySessionIngestEntry, PlaySessionIngestResponse
    from models.sync import (
        ClientSaveState,
        SyncCompleteResponse,
        SyncNegotiateResponse,
    )

_logger = logging.getLogger(__name__)

_PLATFORMS_PATH = "/api/platforms"


def platform_listing_of(answer: object) -> list[dict[str, Any]]:
    """RomM's platform listing in *answer*, its answer to ``/api/platforms``.

    Raises :class:`RommPlatformListingUnreadable` where Tender cannot read it
    (#2761 D4, D8): an answer that is no list, an item that is no object, or an
    entry with a folder (``fs_slug``) but no usable ``id``
    (:func:`~domain.platform_listing.folder_without_an_id`) — never an empty
    list, and never only that entry left out. Shared by
    :meth:`RommApiAdapter.list_platforms` and the fake RomM, so both read an
    answer alike.
    """
    if not isinstance(answer, list):
        raise RommPlatformListingUnreadable(f"RomM answered with a {type(answer).__name__}, not a list")
    listing: list[Any] = answer
    no_objects = [item for item in listing if not isinstance(item, dict)]
    if no_objects:
        raise RommPlatformListingUnreadable(f"an item is a {type(no_objects[0]).__name__}, not an object")
    folder = folder_without_an_id(listing)
    if folder is not None:
        raise RommPlatformListingUnreadable(f"platform {folder} has no usable id")
    return listing


# An id or a name of RomM's in an error, which has no use for more of it.
_SHORTENED = reprlib.Repr(maxstring=60)


def rom_of(answer: Any, rom_id: int, path: str) -> dict[str, Any]:
    """The ROM in *answer*, RomM's answer at *path* to a question about *rom_id*.

    Raises :class:`RommApiError` where it is no object or its ``id`` is not
    *rom_id*. Never :class:`RommNotFoundError`, which says the ROM is gone.
    """
    stated = answer.get("id") if isinstance(answer, dict) else None
    if not is_rom_id(stated) or stated != rom_id:
        raise RommApiError(
            f"Unexpected response from {path}: not ROM {rom_id} (its id is {_SHORTENED.repr(stated)})",
            url=path,
            method="GET",
        )
    return answer


def rom_page_of(answer: Any, asked: str, path: str) -> dict[str, Any]:
    """One page of ROMs in *answer*, RomM's answer to the ``/api/roms`` list request *path* about *asked*.

    Raises :class:`RommApiError` where it holds no list of ROMs, or an entry
    without a ROM id (:func:`~domain.rom_id.is_rom_id`) — never the page less
    that entry: why is in docs/architecture/backend-architecture.md,
    "RommApiAdapter notes: the id of a ROM RomM answers with".
    """
    roms = answer.get("items") if isinstance(answer, dict) else answer
    problem = _problem_with_ids(roms) if isinstance(roms, list) else "no list of ROMs"
    if problem is not None:
        raise RommApiError(f"Unexpected response from /api/roms for {asked}: {problem}", url=path, method="GET")
    return answer


def _problem_with_ids(roms: list[Any]) -> str | None:
    for place, rom in enumerate(roms, start=1):
        stated, name = (rom.get("id"), rom.get("name")) if isinstance(rom, dict) else (None, None)
        if not is_rom_id(stated):
            entry = _SHORTENED.repr(name) if isinstance(name, str) and name else f"entry {place}"
            return f"{entry} has no usable id ({_SHORTENED.repr(stated)})"
    return None


def hidden_rom_ids_answered_by(list_hidden_roms: Callable[[], object]) -> frozenset[int] | None:
    """Every ROM *list_hidden_roms* names as hidden by the user; ``None``, logged, where it raises or cannot be read.

    ``None`` takes nothing for hidden, so a failed request never removes a
    shortcut or offers a game as gone (#2502 D2, D5). Shared by
    :meth:`RommApiAdapter.read_hidden_rom_ids` and the fake RomM, so both read
    an answer alike.
    """
    try:
        answer = list_hidden_roms()
    except Exception as e:  # any failure establishes nothing
        _logger.warning(f"The list of ROMs hidden in RomM could not be read; nothing is taken for hidden: {e}")
        return None
    hidden = hidden_rom_ids(answer)
    if hidden is None:
        _logger.warning("The list of ROMs hidden in RomM was not readable; nothing is taken for hidden")
    return hidden


# ``/api/play-sessions`` pagination guard: stop after this many pages so a server
# that never returns a short page (e.g. ignores ``offset``) can't loop forever.
_MAX_PLAY_SESSION_PAGES = 50

# RomM computes an unused character index and a filter-values aggregation on
# every ``/api/roms`` list request unless disabled. Tender reads neither, so
# both are turned off to skip that server-side work. Appended to every
# list-endpoint query string. The id index (``with_rom_id_index``) stays on even
# where it goes unread: RomM takes ``total`` from it, and without it runs a count
# query of its own, measured slower on a live server (#743 D5).
_LIST_AGGREGATIONS_DISABLED = "&with_char_index=false&with_filter_values=false"

# RomM orders ``/api/roms`` by ``name_sort_key`` unless told otherwise (5.3.0
# ``handler/database/roms_handler.py``), and offset paging over that order shifts
# every later page when a concurrent scan inserts a ROM earlier in name order: one
# row comes back twice and another not at all. In ``id`` order a new ROM appends
# at the end. Appended to every ``/api/roms`` walk that pages with ``offset``;
# the single-request probes do not page and go without it.
_WALK_ORDER = "&order_by=id"

# The platform skip's probe: the most recently updated ROM first. What RomM
# sorts by is docs/architecture/backend-architecture.md, "Incremental skip".
_NEWEST_FIRST = "&order_by=updated_at&order_dir=desc"

# The ``/api/roms`` filter each collection kind is listed by.
_COLLECTION_FILTER = {
    "standard": "collection_id",
    "smart": "smart_collection_id",
    "virtual": "virtual_collection_id",
}


# Public pairing-code exchange endpoint (unauthenticated — the code is the credential).
_PAIRING_CODE_ENDPOINT = "/api/client-tokens/exchange"
# Case-folded needle identifying the exchange 404 raised when the token a pairing
# code was minted for was deleted between pairing and exchange — distinct from the
# invalid/expired/used-code 404, which the two share only by their FastAPI
# ``detail`` string. Source string "Token no longer exists": RomM backend
# ``utils/client_tokens.py`` (read at 5.3.0). Matched by
# case-insensitive substring containment so a wording/casing/punctuation tweak on
# the server doesn't silently reroute it to the invalid-code branch.
_PAIRING_TOKEN_GONE_NEEDLE = "token no longer exists"

# Scopes requested for the minted Client API Token. Deliberately excludes
# ``me.write`` so the token itself cannot mint or delete tokens — that
# stays a Basic-auth-only operation. ``roms.user.read`` is requested so the
# token can read per-user ROM data (native play-session history — #1219 /
# #1234 Phase 5); we already hold ``roms.user.write`` for the ingest POST.
_TOKEN_SCOPES = [
    "me.read",
    "platforms.read",
    "roms.read",
    "roms.user.read",
    "collections.read",
    "firmware.read",
    "assets.read",
    "devices.read",
    "assets.write",
    "devices.write",
    "roms.user.write",
]


def _rom_content_path(rom_id: int, filename: str, file_ids: tuple[int, ...] | None) -> str:
    """The content endpoint's path for *filename*, asking for exactly *file_ids* where given."""
    query = file_ids_query(file_ids) if file_ids is not None else ""
    return f"/api/roms/{rom_id}/content/{urllib.parse.quote(filename, safe='')}{query}"


def _platform_filter(platform_ids: Sequence[int] | None) -> str:
    """The ``platform_ids`` query fragment, one repetition per id; empty for ``None`` or no ids.

    RomM reads ``platform_ids`` as a repeatable list parameter
    (``RomFilterParams``, 5.3.0 ``handler/database/rom_filters.py``) and
    ``filter_roms`` applies it beside the collection filter, so the two narrow
    together (5.3.0 ``handler/database/roms_handler.py``).
    """
    if platform_ids is None:
        return ""
    return "".join(f"&platform_ids={pid}" for pid in platform_ids)


class RommApiAdapter:
    """Concrete RomM API adapter."""

    def __init__(self, client: RommHttpAdapter) -> None:
        self._client = client
        self._version: str | None = None

    def set_version(self, version: str | None) -> None:
        """Store the detected server version string. ``None`` clears the cache."""
        self._version = version

    def get_version(self) -> str | None:
        """Return the detected server version string, or ``None`` if unset."""
        return self._version

    # ── Server / Auth ─────────────────────────────────────────────────

    # Fast-fail point probes: a single ~3s attempt, no retry. Keeps verdicts
    # snappy instead of waiting through 3 attempts and accumulated timeouts.
    _PROBE_TIMEOUT_SECONDS = 3

    def heartbeat(self) -> dict[str, Any]:
        return self._client.request("/api/heartbeat")

    def heartbeat_once(self) -> dict[str, Any]:
        """Single-attempt, short-timeout heartbeat for the reachability probe.

        Unlike :meth:`heartbeat` (3 retries, 30s/attempt), this fires one
        ``/api/heartbeat`` GET with a ~3s timeout so an offline verdict returns
        fast. The retrying :meth:`heartbeat` stays the path the version/sync
        flows use.
        """
        return self._client.request_once("/api/heartbeat", timeout=self._PROBE_TIMEOUT_SECONDS)

    def list_platforms(self) -> list[dict[str, Any]]:
        """RomM's platform listing, read by :func:`platform_listing_of`."""
        return platform_listing_of(self._client.request(_PLATFORMS_PATH))

    def get_current_user(self) -> dict[str, Any]:
        return self._client.request("/api/users/me")

    # ── ROMs ──────────────────────────────────────────────────────────

    def get_rom(self, rom_id: int) -> dict[str, Any]:
        path = f"/api/roms/{rom_id}"
        return rom_of(self._client.request(path), rom_id, path)

    def get_rom_simple(self, rom_id: int) -> dict[str, Any]:
        """The ROM over RomM's simple schema, through the retry ladder."""
        path = f"/api/roms/{rom_id}/simple"
        return rom_of(self._client.request(path), rom_id, path)

    def get_rom_once(self, rom_id: int) -> dict[str, Any]:
        """Single-attempt, short-timeout exact-ROM read for liveness probes, over the simple schema."""
        path = f"/api/roms/{rom_id}/simple"
        return rom_of(self._client.request_once(path, timeout=self._PROBE_TIMEOUT_SECONDS), rom_id, path)

    def _request_rom_page(self, asked: str, path: str) -> dict[str, Any]:
        return rom_page_of(self._client.request(path), asked, path)

    def list_roms(self, platform_id: int, limit: int = LIST_PAGE_SIZE, offset: int = 0) -> dict[str, Any]:
        return self._request_rom_page(
            f"platform {platform_id}",
            f"/api/roms?platform_ids={platform_id}&limit={limit}&offset={offset}"
            f"{_WALK_ORDER}{_LIST_AGGREGATIONS_DISABLED}",
        )

    def list_roms_newest_first(self, platform_id: int) -> dict[str, Any]:
        return self._request_rom_page(
            f"platform {platform_id}",
            f"/api/roms?platform_ids={platform_id}&limit=1{_NEWEST_FIRST}{_LIST_AGGREGATIONS_DISABLED}",
        )

    def list_hidden_roms(self) -> dict[str, Any]:
        """RomM's list of the ROMs this user hid, one item at most; its ``rom_id_index`` names every one."""
        return self._request_rom_page(
            "the hidden ROMs", f"/api/roms?statuses=hidden&limit=1{_LIST_AGGREGATIONS_DISABLED}"
        )

    def read_hidden_rom_ids(self) -> frozenset[int] | None:
        """Every ROM the user hid in RomM, by :func:`hidden_rom_ids_answered_by` over :meth:`list_hidden_roms`."""
        return hidden_rom_ids_answered_by(self.list_hidden_roms)

    def download_rom_content(
        self,
        rom_id: int,
        filename: str,
        dest: str,
        progress_callback=None,
        *,
        resume: bool = False,
        on_meta: Any = None,
        file_ids: tuple[int, ...] | None = None,
    ) -> None:
        self._client.download(
            _rom_content_path(rom_id, filename, file_ids),
            dest,
            progress_callback,
            resume=resume,
            on_meta=on_meta,
        )

    def rom_content_url(self, rom_id: int, filename: str, file_ids: tuple[int, ...] | None = None) -> str:
        return self._client.url_for(_rom_content_path(rom_id, filename, file_ids))

    def download_cover(
        self, cover_url: str, dest: str, *, etag: str | None = None, last_modified: str | None = None
    ) -> CoverRevalidation:
        # Routes through the conditional GET (#1454): with a validator it may draw
        # a 304 (dest untouched); without one it is a plain download. Either way
        # the response's ETag/Last-Modified come back so the caller can record
        # them for the next sync's revalidation.
        return self._client.download_conditional(cover_url, dest, etag=etag, last_modified=last_modified)

    def download_cover_from_url(self, url: str, dest: str) -> None:
        self._client.download_external(url, dest)

    # ── Collections ───────────────────────────────────────────────────

    def list_collections(self) -> list[dict[str, Any]]:
        return self._request_listing("/api/collections")

    def list_virtual_collections(self, collection_type: str) -> list[dict[str, Any]]:
        return self._request_listing(f"/api/collections/virtual?type={collection_type}")

    def list_smart_collections(self) -> list[dict[str, Any]]:
        return self._request_listing("/api/collections/smart")

    def _request_listing(self, path: str) -> list[dict[str, Any]]:
        """Return the listing at *path*, raising :class:`RommApiError` when RomM answers with anything but a list.

        Never an empty list in its place: why is in docs/architecture/backend-architecture.md,
        "A listing that fails stops the run".
        """
        result = self._client.request(path)
        if not isinstance(result, list):
            raise RommApiError(f"Unexpected response from {path}: {type(result).__name__}")
        return result

    def list_roms_by_collection(
        self,
        collection_id: int,
        limit: int = LIST_PAGE_SIZE,
        offset: int = 0,
        platform_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        return self._request_rom_page(
            f"collection {collection_id}",
            f"/api/roms?collection_id={collection_id}{_platform_filter(platform_ids)}&limit={limit}&offset={offset}"
            f"{_WALK_ORDER}{_LIST_AGGREGATIONS_DISABLED}",
        )

    def list_collection_roms_updated_after(
        self,
        collection_id: int | str,
        kind: str,
        updated_after: str,
        limit: int = 1,
        offset: int = 0,
    ) -> dict[str, Any]:
        # RomM's /api/roms takes each collection filter alongside
        # ``updated_after`` (5.3.0 endpoints/roms/__init__.py). A virtual id is a
        # base64 string and is encoded like the virtual walk's.
        param = _COLLECTION_FILTER.get(kind, "collection_id")
        quoted_id = urllib.parse.quote(str(collection_id), safe="")
        quoted_after = urllib.parse.quote(updated_after)
        return self._request_rom_page(
            f"{kind} collection {collection_id}",
            f"/api/roms?{param}={quoted_id}&limit={limit}&offset={offset}"
            f"&updated_after={quoted_after}{_LIST_AGGREGATIONS_DISABLED}",
        )

    def list_roms_by_virtual_collection(
        self,
        virtual_id: str,
        limit: int = LIST_PAGE_SIZE,
        offset: int = 0,
        platform_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        encoded_id = urllib.parse.quote(str(virtual_id), safe="")
        return self._request_rom_page(
            f"virtual collection {virtual_id}",
            f"/api/roms?virtual_collection_id={encoded_id}{_platform_filter(platform_ids)}"
            f"&limit={limit}&offset={offset}{_WALK_ORDER}{_LIST_AGGREGATIONS_DISABLED}",
        )

    def list_roms_by_smart_collection(
        self,
        smart_id: int,
        limit: int = LIST_PAGE_SIZE,
        offset: int = 0,
        platform_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        return self._request_rom_page(
            f"smart collection {smart_id}",
            f"/api/roms?smart_collection_id={smart_id}{_platform_filter(platform_ids)}&limit={limit}&offset={offset}"
            f"{_WALK_ORDER}{_LIST_AGGREGATIONS_DISABLED}",
        )

    # ── Firmware / BIOS ───────────────────────────────────────────────

    def download_firmware(self, firmware_id: int, filename: str, dest: str) -> None:
        quoted_filename = urllib.parse.quote(filename, safe="")
        self._client.download(
            f"/api/firmware/{firmware_id}/content/{quoted_filename}",
            dest,
        )

    # ── Saves ─────────────────────────────────────────────────────────

    def list_saves(
        self,
        rom_id: int,
        *,
        device_id: str | None = None,
        slot: str | None = None,
    ) -> list[dict[str, Any]]:
        query = f"/api/saves?rom_id={rom_id}"
        if device_id is not None:
            query += f"&device_id={urllib.parse.quote(device_id, safe='')}"
        if slot is not None:
            query += f"&slot={urllib.parse.quote(slot, safe='')}"
        result = self._client.request(query)
        return result if isinstance(result, list) else []

    def upload_save(
        self,
        rom_id: int,
        file_path: str,
        emulator: str,
        save_id: int | None = None,
        *,
        device_id: str | None = None,
        slot: str | None = None,
        overwrite: bool = False,
        autocleanup_limit: int | None = None,
        content_hash: str | None = None,
    ) -> dict[str, Any]:
        params = f"rom_id={rom_id}&emulator={urllib.parse.quote(emulator, safe='')}"
        if device_id is not None:
            params += f"&device_id={urllib.parse.quote(device_id, safe='')}"
        if slot is not None:
            params += f"&slot={urllib.parse.quote(slot, safe='')}"
        if overwrite:
            params += "&overwrite=true"
        if content_hash is not None:
            params += f"&content_hash={urllib.parse.quote(content_hash, safe='')}"
        if save_id is not None:
            return self._client.upload_multipart(f"/api/saves/{save_id}?{params}", file_path, method="PUT")
        # POST creates the save entry and is the only path that stacks versions —
        # PUT updates in place. RomM's autocleanup defaults OFF, so capping the
        # retained version count requires enabling it explicitly alongside the
        # limit; hence both params, and only here (POST).
        if autocleanup_limit is not None:
            params += f"&autocleanup=true&autocleanup_limit={autocleanup_limit}"
        return self._client.upload_multipart(f"/api/saves?{params}", file_path, method="POST")

    def download_save_content(
        self,
        save_id: int,
        dest_path: str,
        *,
        device_id: str | None = None,
        optimistic: bool = True,
    ) -> None:
        path = f"/api/saves/{save_id}/content"
        if device_id is not None:
            opt = "true" if optimistic else "false"
            path += f"?device_id={urllib.parse.quote(device_id, safe='')}&optimistic={opt}"
        self._client.download(path, dest_path)

    def confirm_download(self, save_id: int, device_id: str, *, content_hash: str | None = None) -> dict[str, Any]:
        body = {"device_id": device_id}
        if content_hash is not None:
            body["content_hash"] = content_hash
        return self._client.post_json(f"/api/saves/{save_id}/downloaded", body)

    def get_save_summary(self, rom_id: int) -> dict[str, Any]:
        return self._client.request(f"/api/saves/summary?rom_id={rom_id}")

    def delete_server_saves(self, save_ids: list[int]) -> dict[str, Any]:
        return self._client.post_json("/api/saves/delete", {"saves": save_ids})

    # ── Sync sessions (4.9 negotiate) ─────────────────────────────────

    def negotiate_sync(
        self, device_id: str, saves: list[ClientSaveState], *, rom_ids: list[int] | None = None
    ) -> SyncNegotiateResponse:
        """Open a sync session: POST this device's inventory, get the planned ops.

        The server compares *saves* (per ``(rom_id, slot)``) against its own
        state and returns a ``session_id`` plus the ``upload`` / ``download`` /
        ``conflict`` / ``no_op`` operations to execute. It detects but never
        resolves — a ``conflict`` carries no resolution directive. Opening a
        session cancels this device's prior in-flight sessions server-side.

        With *rom_ids* the server evaluates only those ROMs and the ones the
        posted saves name (RomM 5.3.0, which
        refuses a list over its cap with 422); without it, the whole library.

        A 400 carrying the per-device sync-disabled ``detail`` is translated to
        :class:`RommSyncDisabledError` so the engine can stop the run with a
        visible policy reason (#1489); every other error propagates unchanged.
        """
        body: dict[str, Any] = {"device_id": device_id, "saves": saves}
        if rom_ids is not None:
            body["rom_ids"] = rom_ids
        try:
            return self._client.post_json("/api/sync/negotiate", body)
        except RommApiError as e:
            if getattr(e, "detail", None) == _SYNC_DISABLED_DETAIL:
                raise RommSyncDisabledError(_SYNC_DISABLED_DETAIL, url=e.url, method=e.method) from e
            raise

    def complete_sync_session(
        self,
        session_id: int,
        *,
        operations_completed: int = 0,
        operations_failed: int = 0,
    ) -> SyncCompleteResponse:
        """Close the negotiated session, reporting how many ops ran."""
        return self._client.post_json(
            f"/api/sync/sessions/{session_id}/complete",
            {
                "operations_completed": operations_completed,
                "operations_failed": operations_failed,
            },
        )

    # ── Devices ───────────────────────────────────────────────────────

    def register_device(
        self,
        name: str,
        platform: str,
        client: str,
        client_version: str,
        hostname: str | None = None,
    ) -> dict[str, Any]:
        payload = {
            "name": name,
            "platform": platform,
            "client": client,
            "client_version": client_version,
        }
        if hostname is not None:
            payload["hostname"] = hostname
        return self._client.post_json("/api/devices", payload)

    def list_devices(self) -> list[dict[str, Any]]:
        result = self._client.request("/api/devices")
        return result if isinstance(result, list) else []

    def update_device(self, device_id: str, **fields) -> dict[str, Any]:
        payload = {k: v for k, v in fields.items() if v is not None}
        return self._client.put_json(f"/api/devices/{urllib.parse.quote(device_id, safe='')}", payload)

    # ── Play sessions (native ingest, ADR-0018) ───────────────────────

    def ingest_play_sessions(self, device_id: str, sessions: list[PlaySessionIngestEntry]) -> PlaySessionIngestResponse:
        return self._client.post_json("/api/play-sessions", {"device_id": device_id, "sessions": sessions})

    def list_play_sessions(self, rom_id: int, limit: int = 100) -> list[dict[str, Any]]:
        """Fetch every stored play-session row for a ROM, paginating on ``offset``.

        Loops accumulating pages until a short/empty page (fewer than ``limit``
        rows), so a ROM with more than ``limit`` sessions is fully summed by the
        caller. Accepts both a bare list and a paginated ``{items, total}``
        envelope; an unrecognized dict envelope logs a debug breadcrumb and ends
        the scan. Capped at ``_MAX_PLAY_SESSION_PAGES`` to guard against a server
        that never returns a short page.
        """
        sessions: list[dict[str, Any]] = []
        offset = 0
        for _ in range(_MAX_PLAY_SESSION_PAGES):
            result = self._client.request(f"/api/play-sessions?rom_id={rom_id}&limit={limit}&offset={offset}")
            if isinstance(result, list):
                page = result
            elif isinstance(result, dict):
                items = result.get("items")
                if isinstance(items, list):
                    page = items
                else:
                    _logger.debug(
                        "list_play_sessions: unrecognized response envelope for rom %s (keys=%s)",
                        rom_id,
                        sorted(result.keys()),
                    )
                    break
            else:
                break
            sessions.extend(page)
            if len(page) < limit:
                break
            offset += limit
        else:
            _logger.debug(
                "list_play_sessions hit the %d-page cap for rom %s (%d rows) — possible truncation",
                _MAX_PLAY_SESSION_PAGES,
                rom_id,
                len(sessions),
            )
        return sessions

    # ── Client Tokens ─────────────────────────────────────────────────

    def mint_client_token(self, username: str, password: str, *, token_name: str) -> dict[str, Any]:
        """Mint a scoped, never-expiring Client API Token via Basic auth.

        ``username`` / ``password`` are passed straight to a one-off
        Basic-authenticated ``POST /api/client-tokens``; the minting
        identity needs ``me.write``, which the minted token deliberately
        lacks. Returns the server response including ``id`` and the
        one-time ``raw_token``.
        """
        return self._client.basic_auth_request(
            "/api/client-tokens",
            username,
            password,
            method="POST",
            data={"name": token_name, "scopes": _TOKEN_SCOPES, "expires_in": "never"},
        )

    def delete_client_token(self, username: str, password: str, *, token_id: int) -> None:
        """Delete a previously minted Client API Token via Basic auth.

        Swallows a not-found response (the token is already gone, which
        is the desired end state); any other error propagates.
        """
        try:
            self._client.basic_auth_request(
                f"/api/client-tokens/{token_id}",
                username,
                password,
                method="DELETE",
            )
        except RommNotFoundError:
            return

    def exchange_pairing_code(self, code: str) -> dict[str, Any]:
        """Exchange a short-lived RomM pairing code for a Client API Token.

        POSTs ``{"code": code}`` to the PUBLIC ``/api/client-tokens/exchange``
        endpoint with no Authorization header and no retry — the one-time code is
        itself the credential, and a replay would burn both the single-use code
        and the server-side rate limit. Returns RomM's token schema, whose
        ``raw_token`` is the freshly rotated bearer (the exchange regenerates the
        token server-side). Neither the code nor the returned token is logged.

        Failure mapping the caller branches on: a 404 for an invalid/expired/used
        code raises :class:`PairingCodeInvalidError`; a 404 whose ``detail`` says
        the token is gone raises :class:`PairingCodeTokenGoneError`; a 403 raises
        :class:`PairingCodeOwnerDisabledError`; a 429 raises
        :class:`PairingCodeRateLimitedError`. Transport failures propagate as
        their transport ``RommApiError`` subclass.
        """
        try:
            return self._client.unauthenticated_post_json(_PAIRING_CODE_ENDPOINT, {"code": code})
        except RommNotFoundError as exc:
            # Only a real string detail is inspected — a non-string / absent detail
            # falls through to the invalid/expired branch (never coerced in).
            detail = exc.detail
            if isinstance(detail, str) and _PAIRING_TOKEN_GONE_NEEDLE in detail.casefold():
                raise PairingCodeTokenGoneError("Pairing token no longer exists") from exc
            raise PairingCodeInvalidError("Pairing code is invalid or expired") from exc
        except RommForbiddenError as exc:
            raise PairingCodeOwnerDisabledError("Pairing token owner is disabled") from exc
        except RommServerError as exc:
            if exc.status_code == 429:
                raise PairingCodeRateLimitedError("Too many pairing-code exchange attempts") from exc
            raise
