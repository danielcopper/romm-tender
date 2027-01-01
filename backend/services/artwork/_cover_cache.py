"""The per-ROM cover cache's own files: the cover, its validator sidecar, and their atomic writes.

A reader of a cache file or of Steam's grid copy sees either the old file or
the complete new one: every write lands in a ``.tmp`` beside its target and is
renamed over it, and the ``.tmp`` is removed when the write fails.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.artwork_paths import cache_filename, cover_meta_filename, with_tmp_suffix
from lib.errors import RommNotFoundError
from lib.path_safety import child_path

if TYPE_CHECKING:
    import logging

    from services.protocols import CoverArtFileStore, RommRomReader


@dataclass(frozen=True)
class CoverWrite:
    """The outcome of one cover download-or-revalidate (#1454).

    ``applied_source`` is the cover source now reflected by the cache bytes —
    the fresh ``cover_url`` normally, or the ROM's ``url_cover`` when the #1450
    fallback wins. ``not_modified`` is ``True`` when a conditional request drew a
    304 (the cache bytes were kept). ``etag``/``last_modified`` are the validators
    to record in the sidecar, or ``None`` when the server sent none.
    """

    applied_source: str
    not_modified: bool
    etag: str | None
    last_modified: str | None


def cover_cache_path(cover_cache_dir: str, rom_id: int | str) -> str:
    return child_path(cover_cache_dir, cache_filename(rom_id))


def cover_meta_path(cover_cache_dir: str, rom_id: int | str) -> str:
    return child_path(cover_cache_dir, cover_meta_filename(rom_id))


def remove_cache_entry(cover_cache_dir: str, rom_id: int | str, *, file_store: CoverArtFileStore) -> None:
    for path in (cover_cache_path(cover_cache_dir, rom_id), cover_meta_path(cover_cache_dir, rom_id)):
        if file_store.exists(path):
            file_store.remove_file(path)


def seed_cache(src: str, cache_path: str, *, file_store: CoverArtFileStore, logger: logging.Logger) -> bool:
    """A failed copy is logged and answered ``False``, never raised."""
    try:
        copy_atomic(src, cache_path, file_store=file_store)
        return True
    except OSError as e:
        logger.warning(f"Failed to seed cover cache from {src}: {e}")
        return False


def download_cover_atomic(
    cover_url: str,
    dest: str,
    url_cover: str | None,
    etag: str | None,
    last_modified: str | None,
    *,
    romm_api: RommRomReader,
    file_store: CoverArtFileStore,
    logger: logging.Logger,
) -> CoverWrite:
    """Download-or-revalidate the cover into ``dest.tmp`` then atomically publish over *dest*.

    With *etag*/*last_modified* the RomM fetch is a conditional request: a
    304 leaves *dest* untouched (the cache bytes are still current, #1454) and
    nothing is renamed; a 200 renames the freshly-streamed ``dest.tmp`` over
    *dest*. Without a validator it is a plain download. Returns the applied
    source (*cover_url*, or *url_cover* when the #1450 404-fallback wins) plus
    the response validators. ``dest.tmp`` is removed on any failure and on a
    304, so no ``.tmp`` lingers.
    """
    tmp = with_tmp_suffix(dest)
    try:
        result = _fetch_cover_to_tmp(cover_url, tmp, url_cover, etag, last_modified, romm_api=romm_api, logger=logger)
        if result.not_modified:
            file_store.remove_file(tmp)
        else:
            file_store.rename(tmp, dest)
        return result
    except Exception:
        file_store.remove_file(tmp)
        raise


def _fetch_cover_to_tmp(
    cover_url: str,
    tmp: str,
    url_cover: str | None,
    etag: str | None,
    last_modified: str | None,
    *,
    romm_api: RommRomReader,
    logger: logging.Logger,
) -> CoverWrite:
    """Fetch the RomM cover into *tmp*, falling back to *url_cover* only on a RomM 404.

    Every other failure, and a 404 with no *url_cover*, propagates. A 304
    leaves *tmp* unwritten.
    """
    try:
        reval = romm_api.download_cover(cover_url, tmp, etag=etag, last_modified=last_modified)
        return CoverWrite(
            applied_source=cover_url,
            not_modified=reval.not_modified,
            etag=reval.etag,
            last_modified=reval.last_modified,
        )
    except RommNotFoundError:
        if not url_cover:
            raise
        romm_api.download_cover_from_url(url_cover, tmp)
        logger.info(f"Cover asset 404 ({cover_url}); applied url_cover fallback")
        return CoverWrite(applied_source=url_cover, not_modified=False, etag=None, last_modified=None)


def read_cover_meta(
    cover_cache_dir: str, rom_id: int | str, *, file_store: CoverArtFileStore
) -> tuple[str | None, str | None]:
    """Return the stored ``(etag, last_modified)`` validators for *rom_id*, or ``(None, None)``.

    Reads the ``{rom_id}.cover-meta.json`` sidecar (#1454). A missing,
    unreadable, or malformed sidecar degrades to ``(None, None)`` — the
    signal to plain-download rather than revalidate, so a corrupt sidecar is
    never fatal.
    """
    path = cover_meta_path(cover_cache_dir, rom_id)
    if not file_store.exists(path):
        return None, None
    try:
        data = json.loads(file_store.read_bytes(path))
    except Exception:
        return None, None
    if not isinstance(data, dict):
        return None, None
    etag = data.get("etag")
    last_modified = data.get("last_modified")
    return (etag if isinstance(etag, str) else None, last_modified if isinstance(last_modified, str) else None)


def record_cover_meta(
    cover_cache_dir: str, rom_id: int | str, result: CoverWrite, *, file_store: CoverArtFileStore
) -> None:
    """Persist (or clear) *rom_id*'s validator sidecar from a fetch *result* (#1454).

    Writes the sidecar when the response carried a validator; on a genuine
    (re)download that carried NONE, removes any stale sidecar so the next sync
    plain-downloads rather than revalidating bytes it can't validate. A 304
    with no fresh validator keeps the existing sidecar — it still describes
    the unchanged cached bytes.
    """
    path = cover_meta_path(cover_cache_dir, rom_id)
    if result.etag or result.last_modified:
        content = json.dumps({"etag": result.etag, "last_modified": result.last_modified})
        file_store.write_text_atomic(path, content)
    elif not result.not_modified:
        file_store.remove_file(path)


def copy_atomic(src: str, dest: str, *, file_store: CoverArtFileStore) -> None:
    tmp = with_tmp_suffix(dest)
    try:
        file_store.copy_file(src, tmp)
        file_store.rename(tmp, dest)
    except OSError:
        file_store.remove_file(tmp)
        raise
