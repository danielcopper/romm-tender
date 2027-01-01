"""External system client Protocols.

Domain-oriented interfaces for the HTTP and IPC surfaces Tender
talks to: RomM's REST API, SteamGridDB's REST API, GitHub's releases
API, and the Steam client's local IPC. Each Protocol declares the semantic operations
services need; concrete implementations live in adapters and own the
raw transport (HTTP requests, file writes, Steam IPC calls).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from lib.romm_paging import LIST_PAGE_SIZE

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from domain.live_device_id import LiveDeviceId
    from domain.update_release import LatestRelease
    from lib.steam_input_apply import SteamInputApply
    from models.cover import CoverRevalidation
    from models.play_sessions import PlaySessionIngestEntry, PlaySessionIngestResponse
    from models.sync import (
        ClientSaveState,
        SyncCompleteResponse,
        SyncNegotiateResponse,
    )


class SteamConfigStore(Protocol):
    """Protocol for Steam configuration operations."""

    def grid_dir(self) -> str | None: ...
    def grid_file_names(self) -> frozenset[str] | None: ...
    def read_grid_file(self, name: str) -> bytes: ...
    def grid_file_stamps(self, names: Collection[str]) -> dict[str, str]: ...
    def read_shortcut_exes(self) -> dict[int, str] | None: ...
    def read_shortcut_launch_options(self) -> dict[int, str] | None: ...
    def read_shortcut_icons(self) -> dict[int, str] | None: ...
    def set_steam_input_config(self, app_ids: list[int], mode: str = "default") -> SteamInputApply: ...
    def write_shortcut_icon(self, app_id: int, icon_bytes: bytes) -> str: ...
    def ensure_grid_file(self, name: str, content: bytes) -> str: ...


class RommDeviceApi(Protocol):
    """RomM device registration / sync API surface."""

    def register_device(
        self,
        name: str,
        platform: str,
        client: str,
        client_version: str,
        hostname: str | None = None,
    ) -> dict[str, Any]:
        """Register this client as a sync device on the RomM server.

        ``name`` is the friendly display label. ``hostname`` is the stable
        machine-derived fingerprint the server dedupes on (``mac_address``
        OR ``hostname`` + ``platform``); when ``None`` it is omitted from
        the payload and registration degrades to no-fingerprint behaviour.

        Returns device dict with id, name, created_at.
        """
        ...

    def list_devices(self) -> list[dict[str, Any]]:
        """List all devices registered with the RomM server for the current user.

        Returns a list of device dicts from /api/devices.
        """
        ...

    def update_device(self, device_id: str, **fields) -> dict[str, Any]:
        """Update a registered device's metadata on the RomM server.

        Currently Tender only sends ``client_version`` via the reconciliation
        loop; the server accepts additional fields per its OpenAPI schema (name,
        platform, client, ip_address, mac_address, hostname, sync_enabled) but
        they are not exercised by Tender.
        """
        ...


class RommFirmwareApi(Protocol):
    """RomM firmware/BIOS API surface."""

    def list_platforms(self) -> list[dict[str, Any]]:
        """Fetch every platform with the firmware files RomM holds for it.

        Returns /api/platforms, each platform carrying its files as ``firmware``.
        Raises ``RommPlatformListingUnreadable`` (``lib/errors.py``) for an
        answer the adapter cannot read; a firmware entry that is no list is the
        firmware read's to refuse.
        """
        ...

    def download_firmware(self, firmware_id: int, filename: str, dest: str) -> None:
        """Download a firmware/BIOS file to a local path.

        Streams /api/firmware/{firmware_id}/content/{filename} to dest.
        """
        ...


class RommPlatformReader(Protocol):
    """Read-only RomM platform listing, with the server version it is read with."""

    def list_platforms(self) -> list[dict[str, Any]]:
        """Fetch all platforms configured on the RomM server.

        Returns a list of platform dicts from /api/platforms. Raises
        ``RommPlatformListingUnreadable`` (``lib/errors.py``) where Tender
        cannot read the answer.
        """
        ...

    def get_version(self) -> str | None:
        """Return the detected RomM server version string, or ``None`` if unset."""
        ...


class RommPlaytimeApi(Protocol):
    """RomM native play-session ingest surface for playtime tracking (ADR-0018)."""

    def ingest_play_sessions(self, device_id: str, sessions: list[PlaySessionIngestEntry]) -> PlaySessionIngestResponse:
        """Batch-ingest per-session windows for this device (max 100 per call).

        POST /api/play-sessions with a top-level ``device_id`` and the
        ``sessions`` batch. The server accumulates the additive union across
        devices and dedupes on ``(user_id, device_id, rom_id, start_time)`` so a
        re-POST is idempotent (returned ``status: "duplicate"``).
        """
        ...

    def list_play_sessions(self, rom_id: int, limit: int = 100) -> list[dict[str, Any]]:
        """Fetch stored play-session rows for a ROM (needs the ``roms.user.read`` scope).

        GET /api/play-sessions filtered by ``rom_id``. Returns the raw session
        dicts (each carrying ``duration_ms``); the caller sums them for the
        cross-device reconcile ``max()``. Degrades to local-only when the token
        lacks the read scope.
        """
        ...


class RommRomLookup(Protocol):
    """RomM's read of one ROM by its id.

    A question about one ROM is answered with that ROM: an answer whose ``id``
    is not the one asked for raises ``RommApiError``.
    """

    def get_rom(self, rom_id: int) -> dict[str, Any]:
        """Fetch a single ROM by ID.

        Returns RomM's detail answer from /api/roms/{rom_id}: the ROM with the
        user's saves, states, screenshots, notes and collections.
        """
        ...


class RommRomReader(RommRomLookup, Protocol):
    """RomM ROM-listing, ROM-download, and cover-download surface.

    Every entry of a list answer carries a ROM id (``domain/rom_id.py``): a
    page that holds no list, or one entry without, raises ``RommApiError``.
    """

    def get_rom_simple(self, rom_id: int) -> dict[str, Any]:
        """Fetch a single ROM by ID over the simple schema, with retries.

        Returns the ROM dict from /api/roms/{rom_id}/simple: the file list and
        the siblings with their ``is_main_sibling``, without the user's saves,
        states, screenshots, notes and collections. For a reader that needs
        the ROM's own fields, files and siblings and none of the user's arrays.
        Its 404 is the same entity answer as :meth:`get_rom`'s.
        """
        ...

    def get_rom_once(self, rom_id: int) -> dict[str, Any]:
        """Fetch a single ROM by ID from /api/roms/{rom_id}/simple once, with the short probe timeout.

        For liveness probes: one attempt, so a verdict comes back fast, and a
        404 that is RomM's entity answer raises ``RommNotFoundError``.
        """
        ...

    def list_roms(self, platform_id: int, limit: int = LIST_PAGE_SIZE, offset: int = 0) -> dict[str, Any]:
        """List ROMs for a platform with pagination.

        Returns paginated response {"items": [...], "total": N}
        from /api/roms filtered by platform_ids.
        """
        ...

    def list_roms_newest_first(self, platform_id: int) -> dict[str, Any]:
        """The platform's most recently updated ROM and its whole visible id set, in one request.

        Returns RomM's list answer for the platform ordered by ``updated_at``
        descending with ``limit=1``: ``items`` holds at most that one ROM, and
        ``rom_id_index`` every id the platform's filtered list holds. The
        platform incremental skip's probe (``domain/platform_skip.py``).
        """
        ...

    def read_hidden_rom_ids(self) -> frozenset[int] | None:
        """The id of every ROM the user hid in RomM, asked in one request; ``None`` where that answer cannot be read.

        A ROM an admin hid for this user is not among them. ``None`` takes
        nothing for hidden, and the reader has already logged why.
        """
        ...

    def list_collection_roms_updated_after(
        self,
        collection_id: int | str,
        kind: str,
        updated_after: str,
        limit: int = 1,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List a collection's ROMs updated after a given timestamp.

        The collection skip's probe (#742): combines the kind-routed collection filter (``collection_id``,
        ``smart_collection_id`` or ``virtual_collection_id`` for ``kind``
        ``"standard"``, ``"smart"`` or ``"virtual"``) with ``updated_after``, so
        the incremental-skip gate can detect a member ROM's content change with a
        single ``limit=1`` probe. A virtual collection's id is its string id.
        Returns paginated response filtered by both parameters.
        """
        ...

    def list_roms_by_collection(
        self,
        collection_id: int,
        limit: int = LIST_PAGE_SIZE,
        offset: int = 0,
        platform_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """List ROMs belonging to a user-created collection with pagination.

        Returns paginated response {"items": [...], "total": N}
        from /api/roms filtered by collection_id. With *platform_ids*, only
        the members on one of those platforms; ``None`` or an empty sequence
        narrows nothing and answers every member.
        """
        ...

    def list_roms_by_virtual_collection(
        self,
        virtual_id: str,
        limit: int = LIST_PAGE_SIZE,
        offset: int = 0,
        platform_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """List ROMs belonging to a virtual (autogenerated) collection with pagination.

        Returns paginated response {"items": [...], "total": N}
        from /api/roms filtered by virtual_collection_id. With *platform_ids*,
        only the members on one of those platforms; ``None`` or an empty
        sequence narrows nothing and answers every member.
        """
        ...

    def list_roms_by_smart_collection(
        self,
        smart_id: int,
        limit: int = LIST_PAGE_SIZE,
        offset: int = 0,
        platform_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """List ROMs belonging to a smart (filter-defined) collection with pagination.

        Returns paginated response {"items": [...], "total": N}
        from /api/roms filtered by smart_collection_id. The server
        resolves the membership from the stored filter on every call, for
        the requesting user, so the result reflects the current library
        state. With *platform_ids*, only the members on one of those
        platforms; ``None`` or an empty sequence narrows nothing and answers
        every member.
        """
        ...

    def list_collections(self) -> list[dict[str, Any]]:
        """Fetch all user-created collections from the RomM server."""
        ...

    def list_virtual_collections(self, collection_type: str) -> list[dict[str, Any]]:
        """Fetch virtual (autogenerated) collections of a given type (e.g., 'franchise', 'collection')."""
        ...

    def list_smart_collections(self) -> list[dict[str, Any]]:
        """Fetch all user-defined smart collections from the RomM server.

        Smart collections are filter-defined: the server resolves
        membership at query time from a stored filter, so the returned
        ``rom_count`` reflects the current library state.
        """
        ...

    def download_rom_content(
        self,
        rom_id: int,
        filename: str,
        dest: str,
        progress_callback: Any = None,
        *,
        resume: bool = False,
        on_meta: Any = None,
        file_ids: tuple[int, ...] | None = None,
    ) -> None:
        """Download a ROM file to a local destination.

        Streams /api/roms/{rom_id}/content/{filename} to dest.
        Filename is URL-encoded. Optional progress_callback for tracking.
        ``resume=True`` appends onto an existing partial transfer when the
        server honours the ``Range`` request; ``on_meta`` is invoked once with
        ``range_supported: bool`` when the response headers arrive.
        *file_ids* asks for exactly those of the ROM's files, and ``None`` for
        all of them.
        """
        ...

    def rom_content_url(self, rom_id: int, filename: str, file_ids: tuple[int, ...] | None = None) -> str:
        """The URL :meth:`download_rom_content` requests for the same arguments.

        Pure: it builds the URL and sends nothing.
        """
        ...

    def download_cover(
        self, cover_url: str, dest: str, *, etag: str | None = None, last_modified: str | None = None
    ) -> CoverRevalidation:
        """Download (or conditionally revalidate) a ROM cover to a local path.

        cover_url is the relative path from the RomM server; spaces in the URL
        are encoded before downloading. When ``etag``/``last_modified`` are
        supplied the request is conditional (``If-None-Match`` preferred,
        ``If-Modified-Since`` fallback): a ``304`` leaves *dest* untouched and
        returns ``not_modified=True`` (#1454). With no validator it is a plain
        download. Either way the returned :class:`CoverRevalidation` carries the
        response's ETag/Last-Modified so the caller can record them.
        """
        ...

    def download_cover_from_url(self, url: str, dest: str) -> None:
        """Download a ROM cover from an external ``url_cover`` CDN to a local path.

        The fallback for a RomM-local cover asset that 404s (#1450): *url* is
        the ROM's absolute ``url_cover`` (SteamGridDB / IGDB / …). Fetched
        WITHOUT the RomM bearer — the host-bound token must never reach a
        third-party origin — with Tender's ``User-Agent`` and spaces
        URL-encoded.
        """
        ...


class RommSaveApi(Protocol):
    """RomM saves API surface (list, up/download, confirm, summary, delete)."""

    def list_saves(
        self,
        rom_id: int,
        *,
        device_id: LiveDeviceId,
        slot: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return saves for ``rom_id``, with this device's ``device_syncs``; ``slot`` filters.

        Takes only the id ``SyncEngine.live_device_id`` answers, so no listing
        goes out with a stored id or none.
        """
        ...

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
        content_hash: str,
    ) -> dict[str, Any]:
        """Upload (or replace) a save; raises ``RommConflictError`` on 409 unless ``overwrite=True``.

        ``autocleanup_limit`` caps the server-retained version count and is honored
        on the POST (create) path only — PUT updates in place and never stacks.
        ``content_hash`` is the uploaded file's RomM content hash, which RomM
        records on this device's sync row.
        """
        ...

    def download_save_content(
        self,
        save_id: int,
        dest_path: str,
        *,
        device_id: str | None = None,
        optimistic: bool = True,
    ) -> None:
        """Stream save content to ``dest_path`` via ``/api/saves/{save_id}/content``.

        Without ``device_id`` the request names no device to RomM;
        ``optimistic=False`` with one defers the sync ack to ``confirm_download``.
        """
        ...

    def confirm_download(self, save_id: int, device_id: LiveDeviceId, *, content_hash: str) -> dict[str, Any]:
        """Record this device as synced on ``save_id`` without a transfer (``POST /api/saves/{id}/downloaded``).

        Acknowledges a deferred-sync download (paired with ``optimistic=False``)
        and an adopted head alike, naming the RomM content hash of the file this
        device holds. Answers the save with its ``device_syncs``. Takes only the
        id ``SyncEngine.live_device_id`` answers.
        """
        ...

    def get_save_summary(self, rom_id: int) -> dict[str, Any]:
        """Return ``/api/saves/summary``, which takes ``rom_id`` alone and answers the ROM's saves grouped by slot.

        Each slot carries its save count and its newest save (RomM 5.3.0 ``SlotSummarySchema``).
        """
        ...

    def delete_server_saves(self, save_ids: list[int]) -> dict[str, Any]:
        """Delete the given save ids via ``POST /api/saves/delete``."""
        ...

    def negotiate_sync(
        self, device_id: str, saves: list[ClientSaveState], *, rom_ids: list[int] | None = None
    ) -> SyncNegotiateResponse:
        """Open a 4.9 sync session: POST the device inventory, get the planned operations.

        The server detects (``upload`` / ``download`` / ``conflict`` / ``no_op``)
        but never resolves; opening a session cancels this device's prior ones.
        With *rom_ids* the server evaluates only those ROMs and the ones the
        posted saves name (RomM 5.3.0, which
        refuses a list over its cap with 422); without it, the whole library.
        """
        ...

    def complete_sync_session(
        self,
        session_id: int,
        *,
        operations_completed: int = 0,
        operations_failed: int = 0,
    ) -> SyncCompleteResponse:
        """Close the negotiated session, reporting executed-op counts."""
        ...


class RommVersion(Protocol):
    """RomM server identity & health-check surface."""

    def set_version(self, version: str | None) -> None:
        """Store the detected RomM server version string.

        Passing ``None`` clears the cached version (used when the server
        becomes unreachable and the cached version should no longer be
        trusted).
        """
        ...

    def get_version(self) -> str | None:
        """Return the detected RomM server version string, or ``None`` if unset."""
        ...

    def heartbeat(self) -> dict[str, Any]:
        """Check server connectivity and retrieve version info.

        Returns the raw heartbeat response dict from /api/heartbeat.
        """
        ...

    def heartbeat_once(self) -> dict[str, Any]:
        """Single-attempt, short-timeout heartbeat for the reachability probe.

        Bypasses the retry/long-timeout path of :meth:`heartbeat` so the launch
        gate reaches an offline verdict fast. Same ``/api/heartbeat`` response
        dict on success; raises on the first transport/auth failure.
        """
        ...

    def get_current_user(self) -> dict[str, Any]:
        """Fetch the currently authenticated user profile.

        Returns user dict from /api/users/me.
        """
        ...


class RommTokenApi(Protocol):
    """RomM Client API Token surface — mint, delete, and pairing-code exchange.

    Mint and delete need a transient Basic-auth identity built from the
    username/password passed at call time (never from stored state), because the
    runtime Bearer token deliberately lacks ``me.write``. The pairing-code
    exchange is unauthenticated — the one-time code is itself the credential.
    """

    def mint_client_token(self, username: str, password: str, *, token_name: str) -> dict[str, Any]:
        """Mint a scoped, never-expiring Client API Token.

        Returns the server response including ``id`` and the one-time
        ``raw_token``.
        """
        ...

    def delete_client_token(self, username: str, password: str, *, token_id: int) -> None:
        """Delete a Client API Token by id; a missing token is treated as success."""
        ...

    def exchange_pairing_code(self, code: str) -> dict[str, Any]:
        """Exchange a short-lived pairing code for a Client API Token (public, no auth).

        POSTs the one-time code to the unauthenticated exchange endpoint — the
        code IS the credential, so no bearer is attached and the call is never
        retried. Returns the server token schema whose ``raw_token`` is the
        freshly rotated bearer. Raises a pairing-specific ``RommApiError``
        subclass on a rejected code (invalid/expired, token-gone, owner-disabled,
        or rate-limited).
        """
        ...


class RommAchievementsApi(RommRomReader, RommVersion, Protocol):
    """RomM surface for AchievementsService — ROM detail + server identity."""


class RommLivenessApi(RommRomReader, RommVersion, Protocol):
    """Exact-ID ROM reads plus the server identity that can vouch for them.

    Removed-game cleanup needs both on one adapter: a 404 from ``get_rom_once``
    is only deletion authority once something has shown that the ROM route is
    answering, and when no ROM answer is available the authenticated user
    identity is the weaker fallback proof.
    """


class RommConnectionApi(RommPlatformReader, RommVersion, RommTokenApi, Protocol):
    """RomM surface for ConnectionService — platform listing, version/heartbeat, token mint/delete."""


class RommLibraryApi(RommPlatformReader, RommRomReader, Protocol):
    """RomM surface for LibraryService — platforms, collections, ROM listing & downloads."""


class RommSyncApi(RommSaveApi, RommRomLookup, RommVersion, RommDeviceApi, Protocol):
    """RomM surface for save-sync — saves cluster + server identity + device registration + the ROM lookup."""


class RommApi(
    RommSyncApi,
    RommLibraryApi,
    RommConnectionApi,
    RommAchievementsApi,
    RommFirmwareApi,
    RommPlaytimeApi,
    Protocol,
):
    """Umbrella Protocol composing all per-domain RomM API Protocols."""


class LatestReleaseFn(Protocol):
    """Read this program's latest published release, or answer that none could be read.

    Implementations never raise and never report a failure: an unreachable
    server, an unreadable answer and a payload naming no Tender release all
    answer ``None``, because the caller's only output is a card it may quietly
    not show.
    """

    def __call__(self) -> LatestRelease | None: ...


class ReleaseAssetDownloadFn(Protocol):
    """Download one asset of this program's releases to a file.

    *progress*, when given, is called with the bytes written so far and the
    size the server announced (``None`` where it announced none), from the
    thread the download runs on. Raises on any failure; on return *dest*
    holds the whole body.
    """

    def __call__(self, url: str, dest: str, progress: Callable[[int, int | None], None] | None) -> None: ...


class SteamGridDbApi(Protocol):
    """SteamGridDB HTTP API — search, artwork fetch, key verification.

    ``request`` and ``verify_api_key`` raise ``lib.errors.SgdbApiError`` on
    every failure to reach SteamGridDB or to read its answer: ``status_code`` is
    the HTTP status of a non-2xx answer (401/403 for a key it refuses), and
    ``None`` where there is none. A key no HTTP header can carry
    (``domain.header_value``) raises ``lib.errors.SgdbKeyUnsendableError``, an
    ``SgdbApiError`` with no status, before any request is made.
    """

    def request(self, path: str) -> dict[str, Any] | None:
        """Authenticated GET to SGDB API v2. Returns the answer's JSON object, or None if no API key."""
        ...

    def download_image(self, url: str, dest_path: str) -> bool:
        """Download image from URL to dest_path with atomic write; answer whether it was written.

        A 429 raises ``lib.errors.SgdbRateLimitedError`` instead of answering ``False``.
        """
        ...

    def verify_api_key(self, api_key: str) -> dict[str, Any]:
        """Verify an API key against SGDB. Returns the answer's JSON object."""
        ...
