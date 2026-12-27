"""Single owner of handing one start's command to the shortcut launcher.

Two ways, both inside the runtime directory, which is in memory, the user's
alone and emptied at logout. ``bin/tender-rom-launcher`` is the other half of
each.

**The panel holds the start**: the start check writes the command into
``<runtime dir>/start/<appId>`` just before Steam starts the shortcut, and the
launcher claims that file, removes it and runs what it holds (#2221 D15).

**Nothing was handed over**: the launcher asks in
``<runtime dir>/start-requests`` (#2936 D3). It makes a FIFO of its own there,
named for this one request, keeps it open for reading, and writes a byte into
the folder's ``bell``, a FIFO this backend reads — so nothing here polls. The
answer goes into the request's own FIFO as words each ended by a NUL:
``start``, with the command in a file beside the request, or ``refused`` and
the sentence for the player. A FIFO nobody reads any more refuses to be opened
for writing, which is how a launcher that gave up or is gone is known.

A command's record is the folder it starts in, then the program and its
arguments, each ended by a NUL — the one byte no path and no argument can hold.
It is written whole: into a staging file beside it, then renamed onto its name,
so the launcher never reads one half written.
"""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import tempfile
import time
from typing import TYPE_CHECKING

from domain.start_request import start_request

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.start_command import PreparedStart
    from domain.start_request import StartRequest

# Both folders and every file in them are the user's alone.
_FOLDER_MODE = 0o700
_FILE_MODE = 0o600

_END = "\0"

_BELL = "bell"
_COMMAND_SUFFIX = ".command"

# Longer than the 15 seconds a launcher waits for its answer.
_LEFTOVER_AFTER_SECONDS = 60


def _write_record(path: str, folder: str, argv: Sequence[str], *, create_folder: bool) -> None:
    """Write the command into *path*, creating *folder* where asked; ``ValueError`` for what the record cannot hold."""
    words = (folder, *argv)
    if any(_END in word for word in words) or not argv:
        raise ValueError("a start's folder and command must be text without NUL, and name a program")
    if create_folder:
        os.makedirs(folder, exist_ok=True)
    parent, name = os.path.split(path)
    _own_folder(parent)
    handle, staging = tempfile.mkstemp(dir=parent, prefix=f".{name}.", suffix=".staging")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="surrogateescape", newline="") as record:
            record.write("".join(word + _END for word in words))
        os.chmod(staging, _FILE_MODE)
        os.replace(staging, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(staging)
        raise


def _own_folder(folder: str) -> None:
    os.makedirs(folder, mode=_FOLDER_MODE, exist_ok=True)
    os.chmod(folder, _FOLDER_MODE)


class StartHandoverAdapter:
    """Writes one start's command where the shortcut launcher looks for it."""

    def __init__(self, *, folder: str) -> None:
        self._folder = folder

    def hand_over(self, app_id: int, folder: str, argv: Sequence[str], *, create_folder: bool) -> None:
        """Hand *argv*, started in *folder*, to the launcher for the next start of *app_id*.

        *create_folder* creates *folder* where it is missing. A hand-over left
        from an earlier press is replaced. Raises ``OSError`` where the folder
        or the file cannot be written, and ``ValueError`` for a value the
        record cannot hold.
        """
        _write_record(os.path.join(self._folder, str(app_id)), folder, argv, create_folder=create_folder)


class StartRequestsAdapter:
    """Reads what launchers ask for in their folder, and answers each one under its own name."""

    def __init__(self, *, folder: str) -> None:
        self._folder = folder
        self._bell = -1

    def listen(self) -> int:
        """Put the bell in place and answer its descriptor, readable once a launcher has rung it.

        The bell stays in the folder when this closes: a launcher that found it
        gone between looking and ringing would leave a plain file in its place.
        """
        _own_folder(self._folder)
        path = os.path.join(self._folder, _BELL)
        if os.path.lexists(path) and not stat.S_ISFIFO(os.lstat(path).st_mode):
            os.unlink(path)
        with contextlib.suppress(FileExistsError):
            os.mkfifo(path, _FILE_MODE)
        # For writing too: a FIFO whose last writer closed stays readable, at its end (fifo(7)).
        self._bell = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        return self._bell

    def silence(self) -> None:
        """Take what was rung off the bell, so it is readable again only for the next launcher. Never blocks."""
        with contextlib.suppress(BlockingIOError):
            while os.read(self._bell, 4096):
                pass

    def close(self) -> None:
        if self._bell >= 0:
            os.close(self._bell)
            self._bell = -1

    def waiting(self) -> tuple[StartRequest, ...]:
        """Every request whose launcher still waits; what a launcher that is gone left behind is removed."""
        waiting: list[StartRequest] = []
        for name in sorted(os.listdir(self._folder)):
            if name == _BELL:
                continue
            request = start_request(name)
            if request is None:
                self._remove_leftover(name)
                continue
            answer = self._open_answer(request)
            if answer is None:
                self._forget(request)
                continue
            os.close(answer)
            waiting.append(request)
        return tuple(waiting)

    def answer_start(self, request: StartRequest, start: PreparedStart) -> bool:
        """Hand *start* to the launcher that asked; ``False``, with nothing left behind, where it no longer waits.

        Raises what :meth:`StartHandoverAdapter.hand_over` raises; the request
        then still stands.
        """
        answer = self._open_answer(request)
        if answer is None:
            self._forget(request)
            return False
        try:
            command = self._path(request) + _COMMAND_SUFFIX
            _write_record(command, start.folder, start.argv, create_folder=start.create_folder)
            return self._say(request, answer, "start")
        finally:
            os.close(answer)

    def answer_refusal(self, request: StartRequest, sentence: str) -> bool:
        """Tell the launcher that asked why nothing starts; ``False`` where it no longer waits."""
        answer = self._open_answer(request)
        if answer is None:
            self._forget(request)
            return False
        try:
            return self._say(request, answer, "refused", sentence.replace(_END, ""))
        finally:
            os.close(answer)

    def _path(self, request: StartRequest) -> str:
        return os.path.join(self._folder, request.name)

    def _open_answer(self, request: StartRequest) -> int | None:
        """The request's FIFO, open for writing; ``None`` where no launcher reads it."""
        try:
            answer = os.open(self._path(request), os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        except OSError as exc:
            # ENXIO: a FIFO without a reader (fifo(7)). ELOOP: a symlink, which no launcher makes.
            if exc.errno in (errno.ENXIO, errno.ENOENT, errno.ELOOP):
                return None
            raise
        if not stat.S_ISFIFO(os.fstat(answer).st_mode):
            os.close(answer)
            return None
        return answer

    def _say(self, request: StartRequest, answer: int, *words: str) -> bool:
        # The name goes before the words do, so no later look finds an answered request waiting.
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self._path(request))
        try:
            os.write(answer, "".join(word + _END for word in words).encode("utf-8", errors="replace"))
        except BrokenPipeError:
            self._forget(request)
            return False
        return True

    def _forget(self, request: StartRequest) -> None:
        for path in (self._path(request), self._path(request) + _COMMAND_SUFFIX):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)

    def _remove_leftover(self, name: str) -> None:
        path = os.path.join(self._folder, name)
        with contextlib.suppress(OSError):
            if time.time() - os.lstat(path).st_mtime > _LEFTOVER_AFTER_SECONDS:
                os.unlink(path)
