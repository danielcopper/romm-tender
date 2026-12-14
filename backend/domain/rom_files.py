"""ROM file format logic — pure decision/content functions.

These functions contain no I/O. File discovery and writing remain
in the calling service. The functions operate on file lists passed
as parameters.
"""

from __future__ import annotations

import os
from typing import Any

from domain.disc_formats import TRACK_DESCRIPTORS
from domain.game_files import game_files

# The suffix a single-file download — a ROM's or a firmware file's — is written
# under until it is whole, and the one a download RomM serves as a ZIP is written
# under before it is extracted.
TMP_EXT = ".tmp"
ZIP_TMP_EXT = ".zip.tmp"

_SHAPE_FLAGS = ("has_simple_single_file", "has_nested_single_file", "has_multiple_files")


def is_multi_file_download(rom_detail: dict[str, Any]) -> bool:
    """Whether RomM serves this ROM's download as a ZIP that must be extracted.

    RomM's content endpoint zips whenever it serves more than one file, counting
    every file it serves, nested ones included, and serves a single file as
    itself (``get_rom_content``, RomM 5.4.1). A download asks for the files
    ``game_files`` fetches, so those are the ones counted wherever the payload
    lists its files. ``has_multiple_files`` stands in only for a payload that
    lists none: two files directly in the game's folder are not both fetched
    where RomM's own read of a file files it under another category, as it does
    a Switch update or DLC lying beside the base game.
    """
    if rom_detail.get("files"):
        return len(game_files(rom_detail).fetched) > 1
    return bool(rom_detail.get("has_multiple_files", False))


def lands_as_folder(rom_detail: dict[str, Any]) -> bool:
    """Whether a download of this ROM lies in a folder of its own rather than directly in its system's folder.

    The shape RomM holds the game in decides, never the number of files fetched
    (#2223 D31): only a game RomM states is one file (``has_simple_single_file``)
    lies flat. RomM sets none of its three shape flags for a folder with no
    file directly in it, such as a Wii U dump (``code/``, ``content/``,
    ``meta/``) or a PS3 dump with no file at its root, and that is a folder
    too. A payload that does not state all three flags is a folder where it
    lists more than one file.
    """
    if rom_detail.get("has_simple_single_file"):
        return False
    if rom_detail.get("has_multiple_files") or rom_detail.get("has_nested_single_file"):
        return True
    if all(flag in rom_detail for flag in _SHAPE_FLAGS):
        return True
    return len(rom_detail.get("files") or []) > 1


def needs_m3u(disc_files: list[str], m3u_supported: bool) -> bool:
    """Return True if an M3U playlist should be generated.

    Gated first on *m3u_supported* — whether the platform's emulator can read a
    playlist at all (per ES-DE's own ``es_systems.xml`` extension list). When the
    platform does not support ``.m3u`` this returns ``False`` unconditionally, so
    no playlist is created for a system whose launch would break on one.

    When supported, an M3U is generated for **multi-disc** ROMs (2 or more disc
    images of any format in ``DISC_IMAGE_EXTENSIONS``, so the emulator can switch
    discs) and for **single-disc bin/cue** ROMs (exactly one ``.cue`` — so the
    extract dir can be named after a game-named playlist for ES-DE collapse).
    Every other single disc gets no M3U; why is
    docs/architecture/backend-architecture.md, "M3U generation rule". Two
    descriptors of the same disc (a ``.cue`` beside a ``.ccd``) count once
    — the caller reduces them with ``one_descriptor_per_disc``.

    Parameters
    ----------
    disc_files:
        Relative paths of the disc images (``DISC_IMAGE_EXTENSIONS``) found in
        the extraction directory. Must already exclude any existing .m3u files.
    m3u_supported:
        Whether the target platform supports ``.m3u`` (ES-DE lists it as a
        supported extension for the system).
    """
    if not m3u_supported:
        return False
    return len(disc_files) >= 2 or (len(disc_files) == 1 and disc_files[0].lower().endswith(".cue"))


def build_m3u_content(disc_files: list[str]) -> str:
    """Build M3U playlist content string for the given disc files.

    Parameters
    ----------
    disc_files:
        Relative paths to disc files, sorted in playlist order.

    Returns
    -------
    str
        M3U playlist content with newline-separated entries and a
        trailing newline.
    """
    sorted_files = sorted(disc_files)
    return "\n".join(sorted_files) + "\n"


def _first_by_extension(paths: list[str], extensions: tuple[str, ...]) -> str | None:
    """The first of *paths* ending in the first of *extensions* any of them ends in, case-folded."""
    for ext in extensions:
        matches = [p for p in paths if p.lower().endswith(ext)]
        if matches:
            return matches[0]
    return None


def detect_launch_file(files: list[tuple[str, int]], m3u_supported: bool) -> str | None:
    """Pick the best launch file from a list of (path, size) tuples.

    Priority order:
    1. M3U playlist — only when *m3u_supported* (platform-gated; otherwise a
       RomM-bundled ``.m3u`` is skipped so selection falls through to the real
       game file)
    2. CUE sheet
    3. WiiU: .rpx (loadiine format in code/ subdirectory)
    4. WiiU disc images: .wud, .wux, .wua
    5. PS3: EBOOT.BIN
    6. 3DS: .3ds > .cia > .cxi
    7. Any other multi-track descriptor: .gdi > .ccd > .toc > .mds
    8. Largest file by size

    The other descriptors come after the platform rules because their
    extensions also name files inside a game's own data — a PS3 dump can carry a
    ``levels.toc`` under ``USRDIR`` — and a layout one of those rules recognises
    launches from it, never from such a file.

    Parameters
    ----------
    files:
        List of (absolute_path, size_in_bytes) tuples to consider.
        If empty, returns None.
    m3u_supported:
        Whether the target platform supports ``.m3u`` (ES-DE lists it as a
        supported extension for the system). When ``False``, a ``.m3u`` is never
        chosen as the launch file.

    Returns
    -------
    str | None
        Absolute path to the best launch file, or None if ``files`` is empty.
    """
    if not files:
        return None

    paths = [path for path, _size in files]

    # Prefer M3U > CUE — but only honor .m3u on platforms that support it.
    for ext in (".m3u", ".cue") if m3u_supported else (".cue",):
        matches = [p for p in paths if p.lower().endswith(ext)]
        if matches:
            return matches[0]

    # WiiU: loadiine format has .rpx in code/ subdirectory
    rpx_files = [p for p in paths if p.lower().endswith(".rpx")]
    if rpx_files:
        return rpx_files[0]

    # WiiU disc images
    for ext in (".wud", ".wux", ".wua"):
        matches = [p for p in paths if p.lower().endswith(ext)]
        if matches:
            return matches[0]

    # PS3: EBOOT.BIN in PS3_GAME/USRDIR/
    eboot_files = [p for p in paths if p.endswith("EBOOT.BIN")]
    if eboot_files:
        return eboot_files[0]

    # 3DS: prefer .3ds > .cia > .cxi
    for ext in (".3ds", ".cia", ".cxi"):
        matches = [p for p in paths if p.lower().endswith(ext)]
        if matches:
            return matches[0]

    # The descriptor, never the largest track, is what an emulator opens.
    descriptor = _first_by_extension(paths, tuple(ext for ext in TRACK_DESCRIPTORS if ext != ".cue"))
    if descriptor is not None:
        return descriptor

    # Largest file by pre-computed size
    return max(files, key=lambda t: t[1])[0]


def synthetic_rom_name(rom_detail: dict[str, Any]) -> str:
    """Last-resort identity name for a ROM whose ``fs_name`` is missing or unusable.

    ``rom_<id>`` (or ``rom_unknown`` when ``id`` is also absent). Shared by the
    local-filename and extract-dir resolvers as the fallback so a ROM without a
    usable server-supplied name still lands under a single, stable identity — and
    used again by the download service as the substitute when a server-supplied
    name coerces to a degenerate path component.
    """
    return f"rom_{rom_detail.get('id', 'unknown')}"


def resolve_local_file_name(rom_detail: dict[str, Any]) -> tuple[str, bool]:
    """Resolve the on-disk filename for a ROM.

    For nested-single-file ROMs RomM reports ``fs_name`` as the parent
    folder, so the actual filename (with extension) is the fetched file
    (``game_files``) lying directly in that folder — RomM sorts ``files`` by
    name, so a dump's inner asset can come first — else the first fetched file
    where the payload places none there. For all other layouts ``fs_name`` is
    already the correct filename. When ``fs_name`` is missing the synthetic
    ``rom_<id>`` (or ``rom_unknown`` if ``id`` is also missing) is used.

    Returns
    -------
    tuple[str, bool]
        ``(filename, has_inconsistency)`` where ``has_inconsistency`` is
        ``True`` when ``has_nested_single_file=True`` but the ``files``
        list is empty — the caller may want to log a warning. In that
        inconsistent state the resolved name still falls back to
        ``fs_name``.
    """
    fs_name = rom_detail.get("fs_name", synthetic_rom_name(rom_detail))
    if not rom_detail.get("has_nested_single_file"):
        return (fs_name, False)
    fetched = game_files(rom_detail).fetched
    if not fetched:
        return (fs_name, True)
    at_root = [entry for entry in fetched if entry.rel_path and "/" not in entry.rel_path]
    return ((at_root or fetched)[0].file_name or fs_name, False)


def library_folder_name(rom_detail: dict[str, Any]) -> str:
    """The name of a game's own folder in the library, unsanitized (#2223 D42).

    A game RomM holds as a folder (:func:`lands_as_folder`) is named exactly as
    RomM's folder, ``fs_name``: RomM's ``fs_name_no_ext`` cuts a dotted tail off
    a folder's name too (``Game v1.1`` → ``Game v1``). An archive Tender unpacks
    takes the archive's name without its extension (:func:`resolve_extract_dir_name`).
    """
    if lands_as_folder(rom_detail) and rom_detail.get("fs_name"):
        return rom_detail["fs_name"]
    return resolve_extract_dir_name(rom_detail)


def resolve_extract_dir_name(rom_detail: dict[str, Any]) -> str:
    """Resolve the directory name for an extracted multi-file ROM.

    The extract directory must carry the ROM's own identity, because
    everything downstream inherits it — the launch ``file_path`` and the
    ``rom_dir`` install record. RomM reports
    the extensionless ROM name as ``fs_name_no_ext``; when that is absent the
    extension is stripped from ``fs_name``, and when ``fs_name`` is also
    missing the synthetic ``rom_<id>`` (or ``rom_unknown``) mirrors
    ``resolve_local_file_name``.

    Deliberately never reads ``files[0]``: for a ``has_nested_single_file``
    ROM that RomM serves as a ZIP (a folder game such as a PS3 title),
    ``files[0]`` is an arbitrary inner asset, so naming the directory after it
    would misname the whole install.
    """
    fs_name_no_ext = rom_detail.get("fs_name_no_ext")
    if fs_name_no_ext:
        return fs_name_no_ext
    fs_name = rom_detail.get("fs_name", synthetic_rom_name(rom_detail))
    return os.path.splitext(fs_name)[0]
