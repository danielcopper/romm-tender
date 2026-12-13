from __future__ import annotations

import contextlib
import os
import stat
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from models.prune import SourceIdentity


def identity_for_stat(value: os.stat_result, mount_id: int = 0) -> SourceIdentity:
    return {
        "exists": True,
        "mount_id": mount_id,
        "device": value.st_dev,
        "inode": value.st_ino,
        "mode": value.st_mode,
        "size": value.st_size,
        "mtime_ns": value.st_mtime_ns,
        "ctime_ns": value.st_ctime_ns,
    }


def ensure_directory(path: str, safe_root: str, mode: int = 0o700) -> None:
    """Create and open each directory component beneath an anchored root."""
    parts = _relative_parts(path, safe_root)
    fd = _open_directory(safe_root, safe_root)
    try:
        root_mount_id = _mount_id(fd)
        for component in parts:
            try:
                next_fd = open_child_directory(fd, component)
            except FileNotFoundError:
                os.mkdir(component, mode, dir_fd=fd)
                os.fsync(fd)
                next_fd = open_child_directory(fd, component)
            if _mount_id(next_fd) != root_mount_id:
                os.close(next_fd)
                raise ValueError(f"Path crosses a mount boundary: {path}")
            os.close(fd)
            fd = next_fd
    finally:
        os.close(fd)


def require_directory(path: str, safe_root: str) -> None:
    """Require every component through *path* to be a real directory, never a symlink."""
    fd = _open_directory(path, safe_root)
    os.close(fd)


def open_directory_fd(path: str, safe_root: str) -> int:
    """Open an anchored directory path with no-follow traversal."""
    return _open_directory(path, safe_root)


def open_regular_fd(path: str, safe_root: str) -> int:
    """Open an anchored regular file with no-follow traversal."""
    parent_fd, name = open_parent(path, safe_root)
    try:
        fd = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=parent_fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError(f"Expected a regular file: {path}")
        return fd
    finally:
        os.close(parent_fd)


def mount_id_for_fd(fd: int) -> int:
    """Return Linux's descriptor-bound mount identity, failing closed if unavailable."""
    return _mount_id(fd)


def containing_root(absolute_path: str, safe_root: str) -> str | None:
    """Return the spelling of *safe_root* that *absolute_path* lies below, or ``None``.

    One directory answers to two names when the root itself is reached through a
    symlink — image-based distributions ship ``/home`` as a link to
    ``/var/home``. What is tolerated is the ROOT's spelling, because a caller
    can hand one back rather than derive it: a recovery bundle replays the
    ``safe_root`` its claim was sealed with, and a bundle sealed before the
    RetroDECK roots were resolved stored the other spelling (#1838). Both name
    the directory the caller declared as its root.

    The *path* gets no such tolerance, and must not: it is matched against the
    root as spelled, so one handed in the other spelling is refused outright.

    Only the ROOT is resolved here. The components below it are left exactly as
    spelled, because the callers walk them with ``O_NOFOLLOW`` from the root's
    realpath: resolving them would authorize a traversal through a symlink the
    walk exists to refuse.
    """
    lexical_root = os.path.abspath(safe_root)
    for candidate in (lexical_root, os.path.realpath(lexical_root)):
        try:
            if os.path.commonpath((candidate, absolute_path)) == candidate:
                return candidate
        except ValueError:
            continue
    return None


def open_parent(path: str, safe_root: str) -> tuple[int, str]:
    parts = _relative_parts(path, safe_root)
    if not parts:
        raise ValueError(f"Path must be below its safe root: {path}")
    parent = os.path.join(safe_root, *parts[:-1]) if len(parts) > 1 else safe_root
    return _open_directory(parent, safe_root), parts[-1]


def _open_directory(path: str, safe_root: str) -> int:
    root = os.path.realpath(os.path.abspath(safe_root))
    parts = _relative_parts(path, safe_root)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(root, flags)
    root_mount_id = _mount_id(fd)
    try:
        for component in parts:
            next_fd = os.open(component, flags, dir_fd=fd)
            if _mount_id(next_fd) != root_mount_id:
                os.close(next_fd)
                raise ValueError(f"Path crosses a mount boundary: {path}")
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        with contextlib.suppress(OSError):
            os.close(fd)
        raise


def _relative_parts(path: str, safe_root: str) -> list[str]:
    # *path* is deliberately never resolved: the components below the root are
    # walked with O_NOFOLLOW so that a symlink among them is refused, and a
    # realpath here would resolve away exactly what the guard exists to reject.
    absolute_path = os.path.abspath(path)
    absolute_root = containing_root(absolute_path, safe_root)
    if absolute_root is None:
        raise ValueError(f"Path is outside its safe root: {path}")
    relative = os.path.relpath(absolute_path, absolute_root)
    if relative == ".":
        return []
    parts = relative.split(os.sep)
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"Unsafe path component: {path}")
    return parts


def stat_name(parent_fd: int, name: str) -> os.stat_result | None:
    try:
        return os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def open_child_directory(parent_fd: int, name: str) -> int:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    return os.open(name, flags, dir_fd=parent_fd)


def open_child_regular(parent_fd: int, name: str) -> int:
    return os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=parent_fd)


def identity_for_fd(fd: int) -> SourceIdentity:
    return identity_for_stat(os.fstat(fd), _mount_id(fd))


def _mount_id(fd: int) -> int:
    with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as info:
        for line in info:
            key, separator, value = line.partition(":")
            if key == "mnt_id" and separator:
                return int(value.strip())
    raise OSError(f"Mount identity is unavailable for descriptor {fd}")


def require_same_mount(parent_fd: int, child_fd: int, path: str) -> None:
    require_mount_id(child_fd, _mount_id(parent_fd), path)


def require_mount_id(fd: int, expected: int, path: str) -> None:
    if _mount_id(fd) != expected:
        raise ValueError(f"Recovery source crosses a mount boundary: {path}")


def require_entry_matches_fd(path: str, entry: os.stat_result, identity: SourceIdentity) -> None:
    fields = ("device", "inode", "mode", "size", "mtime_ns", "ctime_ns")
    entry_identity = identity_for_stat(entry, identity["mount_id"])
    if any(entry_identity[field] != identity[field] for field in fields):
        raise RuntimeError(f"Recovery source changed while opening: {path}")
