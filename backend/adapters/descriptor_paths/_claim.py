from __future__ import annotations

import hashlib
import os
import stat
from typing import TYPE_CHECKING

from adapters.descriptor_paths._traversal import (
    identity_for_fd,
    mount_id_for_fd,
    open_child_directory,
    open_child_regular,
    open_parent,
    require_entry_matches_fd,
    require_mount_id,
    require_same_mount,
    stat_name,
)
from lib.errors import OperationAbortedError

if TYPE_CHECKING:
    from collections.abc import Callable

    from models.prune import SourceClaim, SourceEntry, SourceIdentity


def missing_identity() -> SourceIdentity:
    return {
        "exists": False,
        "mount_id": 0,
        "device": 0,
        "inode": 0,
        "mode": 0,
        "size": 0,
        "mtime_ns": 0,
        "ctime_ns": 0,
    }


def raise_if_aborted(should_abort: Callable[[], bool] | None) -> None:
    """Stop the current worker when its caller has asked it to.

    The single place a cooperative stop becomes an exception, so every long
    loop below reports an abort the same way and callers have one type to
    recognise.
    """
    if should_abort is not None and should_abort():
        raise OperationAbortedError("The operation was cancelled before it committed anything.")


def claim_source(
    path: str,
    safe_root: str,
    should_abort: Callable[[], bool] | None = None,
    *,
    digest: bool = True,
) -> SourceClaim:
    """Capture a complete no-follow identity claim for one source tree.

    *should_abort* makes claiming a large tree interruptible: it is polled per
    directory entry and per hashed chunk, and a true answer raises
    :class:`OperationAbortedError` rather than finishing the walk.

    *digest* decides whether every regular file is also content-hashed. A hash
    binds the claim to bytes held somewhere else — a recovery bundle's copy —
    and costs one full read of the tree per validation pass. A claim sealed and
    consumed by the same caller has no such second copy to bind to, so it takes
    the identity-only form and the claim records which discipline authorized it.
    """
    try:
        parent_fd, name = open_parent(path, safe_root)
    except FileNotFoundError:
        return _claim(path, safe_root, missing_identity(), None, {}, digest)
    try:
        current = stat_name(parent_fd, name)
        if current is None:
            return _claim(path, safe_root, missing_identity(), None, {}, digest)
        if stat.S_ISREG(current.st_mode):
            file_fd = open_child_regular(parent_fd, name)
            try:
                require_same_mount(parent_fd, file_fd, path)
                identity = identity_for_fd(file_fd)
                require_entry_matches_fd(path, current, identity)
                sha256 = None
                if digest:
                    sha256 = _sha256_fd(file_fd, should_abort)
                    if identity_for_fd(file_fd) != identity:
                        raise RuntimeError(f"Recovery source changed while it was claimed: {path}")
            finally:
                os.close(file_fd)
            return _claim(path, safe_root, identity, sha256, {}, digest)
        if stat.S_ISLNK(current.st_mode):
            raise ValueError(f"Recovery source may not be a symlink: {path}")
        if not stat.S_ISDIR(current.st_mode):
            raise ValueError(f"Recovery source has unsupported type: {path}")
        directory_fd = open_child_directory(parent_fd, name)
        try:
            require_same_mount(parent_fd, directory_fd, path)
            identity = identity_for_fd(directory_fd)
            require_entry_matches_fd(path, current, identity)
            entries = _inventory_directory(directory_fd, identity["mount_id"], should_abort=should_abort, digest=digest)
        finally:
            os.close(directory_fd)
        return _claim(path, safe_root, identity, None, entries, digest)
    finally:
        os.close(parent_fd)


def measure_tree(path: str, safe_root: str) -> int:
    """Sum every regular-file byte below one source tree without reading its content.

    Applies the same anchored, no-follow, single-mount discipline as
    :func:`claim_source`, but takes no identity claim and computes no hash — a
    missing source measures as ``0``, an unsupported entry refuses.
    """
    try:
        parent_fd, name = open_parent(path, safe_root)
    except FileNotFoundError:
        return 0
    try:
        current = stat_name(parent_fd, name)
        if current is None:
            return 0
        if stat.S_ISREG(current.st_mode):
            file_fd = open_child_regular(parent_fd, name)
            try:
                require_same_mount(parent_fd, file_fd, path)
                return os.fstat(file_fd).st_size
            finally:
                os.close(file_fd)
        if stat.S_ISLNK(current.st_mode):
            raise ValueError(f"Recovery source may not be a symlink: {path}")
        if not stat.S_ISDIR(current.st_mode):
            raise ValueError(f"Recovery source has unsupported type: {path}")
        directory_fd = open_child_directory(parent_fd, name)
        try:
            require_same_mount(parent_fd, directory_fd, path)
            return _measure_directory(directory_fd, mount_id_for_fd(directory_fd))
        finally:
            os.close(directory_fd)
    finally:
        os.close(parent_fd)


def _inventory_directory(
    directory_fd: int,
    mount_id: int,
    prefix: str = "",
    *,
    should_abort: Callable[[], bool] | None = None,
    digest: bool = True,
) -> dict[str, SourceEntry]:
    entries: dict[str, SourceEntry] = {}
    for name in sorted(os.listdir(directory_fd)):
        raise_if_aborted(should_abort)
        current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        relative = f"{prefix}/{name}" if prefix else name
        if stat.S_ISDIR(current.st_mode):
            child_fd = open_child_directory(directory_fd, name)
            try:
                require_mount_id(child_fd, mount_id, relative)
                identity = identity_for_fd(child_fd)
                require_entry_matches_fd(relative, current, identity)
                entries[relative] = {"identity": identity}
                entries.update(
                    _inventory_directory(child_fd, mount_id, relative, should_abort=should_abort, digest=digest)
                )
            finally:
                os.close(child_fd)
        elif stat.S_ISREG(current.st_mode):
            file_fd = open_child_regular(directory_fd, name)
            try:
                require_mount_id(file_fd, mount_id, relative)
                identity = identity_for_fd(file_fd)
                require_entry_matches_fd(relative, current, identity)
                entry: SourceEntry = {"identity": identity}
                if digest:
                    entry["sha256"] = _sha256_fd(file_fd, should_abort)
                    if identity_for_fd(file_fd) != identity:
                        raise RuntimeError(f"Recovery source changed while inventorying: {relative}")
                entries[relative] = entry
            finally:
                os.close(file_fd)
        else:
            raise ValueError(f"Recovery source contains unsupported entry: {relative}")
    return entries


def _measure_directory(directory_fd: int, mount_id: int, prefix: str = "") -> int:
    total = 0
    for name in sorted(os.listdir(directory_fd)):
        current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        relative = f"{prefix}/{name}" if prefix else name
        if stat.S_ISDIR(current.st_mode):
            child_fd = open_child_directory(directory_fd, name)
            try:
                require_mount_id(child_fd, mount_id, relative)
                total += _measure_directory(child_fd, mount_id, relative)
            finally:
                os.close(child_fd)
        elif stat.S_ISREG(current.st_mode):
            file_fd = open_child_regular(directory_fd, name)
            try:
                require_mount_id(file_fd, mount_id, relative)
                total += os.fstat(file_fd).st_size
            finally:
                os.close(file_fd)
        else:
            raise ValueError(f"Recovery source contains unsupported entry: {relative}")
    return total


def _sha256_fd(fd: int, should_abort: Callable[[], bool] | None = None) -> str:
    digest = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    while block := os.read(fd, 1024 * 1024):
        raise_if_aborted(should_abort)
        digest.update(block)
    return digest.hexdigest()


def _claim(
    path: str,
    safe_root: str,
    identity: SourceIdentity,
    sha256: str | None,
    entries: dict[str, SourceEntry],
    content_bound: bool,
) -> SourceClaim:
    return {
        "source_path": path,
        "safe_root": safe_root,
        "source_identity": identity,
        "sha256": sha256,
        "entries": entries,
        "content_bound": content_bound,
    }


# _mutation.py's revalidation calls these, so a patch of _inventory_directory or _sha256_fd reaches it too.
def inventory_directory(directory_fd: int, mount_id: int, *, digest: bool) -> dict[str, SourceEntry]:
    return _inventory_directory(directory_fd, mount_id, digest=digest)


def sha256_fd(fd: int) -> str:
    return _sha256_fd(fd)
