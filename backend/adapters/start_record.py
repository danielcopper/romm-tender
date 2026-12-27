"""One start's command as ``bin/tender-rom-launcher`` reads it from a file.

The record is the folder the command starts in, then the program and its
arguments, each ended by a NUL — the one byte no path and no argument can hold.
It is written whole: into a staging file beside it, then renamed onto its name,
so the launcher never reads one half written.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

# The folders and every file in them are the user's alone.
FOLDER_MODE = 0o700
FILE_MODE = 0o600

END = "\0"


def write_record(path: str, folder: str, argv: Sequence[str], *, create_folder: bool) -> None:
    """Write the command into *path*, creating *folder* where asked; ``ValueError`` for what the record cannot hold."""
    words = (folder, *argv)
    if any(END in word for word in words) or not argv:
        raise ValueError("a start's folder and command must be text without NUL, and name a program")
    if create_folder:
        os.makedirs(folder, exist_ok=True)
    parent, name = os.path.split(path)
    own_folder(parent)
    handle, staging = tempfile.mkstemp(dir=parent, prefix=f".{name}.", suffix=".staging")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="surrogateescape", newline="") as record:
            record.write("".join(word + END for word in words))
        os.chmod(staging, FILE_MODE)
        os.replace(staging, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(staging)
        raise


def own_folder(folder: str) -> None:
    os.makedirs(folder, mode=FOLDER_MODE, exist_ok=True)
    os.chmod(folder, FOLDER_MODE)
