from __future__ import annotations

import contextlib
import errno
import os
import stat
import time
from typing import TYPE_CHECKING

from adapters.start_record import END, FILE_MODE, own_folder, write_record
from domain.start_request import start_request

if TYPE_CHECKING:
    import logging

    from domain.start_command import PreparedStart
    from domain.start_request import StartRequest

_BELL = "bell"
_COMMAND_SUFFIX = ".command"

# Longer than the 15 seconds a launcher waits for its answer.
_LEFTOVER_AFTER_SECONDS = 60


class StartRequestsAdapter:
    """Reads what launchers ask for in their folder, and answers each one under its own name."""

    def __init__(self, *, folder: str, logger: logging.Logger) -> None:
        self.folder = folder
        self._logger = logger
        self._bell = -1

    def listen(self) -> int:
        """Put the bell in place and answer its descriptor, readable once a launcher has rung it.

        The bell stays in the folder when this closes: a launcher that found it
        gone between looking and ringing would leave a plain file in its place.
        """
        own_folder(self.folder)
        path = os.path.join(self.folder, _BELL)
        if os.path.lexists(path) and not stat.S_ISFIFO(os.lstat(path).st_mode):
            os.unlink(path)
        with contextlib.suppress(FileExistsError):
            os.mkfifo(path, FILE_MODE)
        # For writing too: a FIFO whose last writer closed stays readable, at its end (pipe(7)).
        self._bell = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        return self._bell

    def silence(self) -> None:
        """Take what was rung off the bell, so it is readable again only for the next launcher. Never blocks."""
        with contextlib.suppress(BlockingIOError):
            rung = os.read(self._bell, 4096)
            while rung:
                rung = os.read(self._bell, 4096)

    def close(self) -> None:
        if self._bell >= 0:
            os.close(self._bell)
            self._bell = -1

    def waiting(self) -> tuple[StartRequest, ...]:
        """Every request whose launcher still waits; what a launcher that is gone left behind is removed."""
        waiting: list[StartRequest] = []
        for name in sorted(os.listdir(self.folder)):
            if name == _BELL:
                continue
            request = start_request(name)
            if request is None:
                self._remove_leftover(name)
                continue
            try:
                if self._is_waited_for(request):
                    waiting.append(request)
            except OSError as exc:
                self._logger.warning(f"Could not look at the start request {name}: {exc}")
        return tuple(waiting)

    def answer_start(self, request: StartRequest, start: PreparedStart) -> bool:
        """Hand *start* to the launcher that asked; ``False``, with nothing left behind, where it no longer waits.

        Raises what :meth:`StartHandoverAdapter.hand_over` raises; the request
        then still stands.
        """
        answer = self._open_answer(request)
        if answer is None:
            self._remove_unless_answered(request)
            return False
        try:
            command = self._path(request) + _COMMAND_SUFFIX
            write_record(command, start.folder, start.argv, create_folder=start.create_folder)
            return self._say(request, answer, "start")
        finally:
            os.close(answer)

    def answer_refusal(self, request: StartRequest, sentence: str) -> bool:
        """Tell the launcher that asked why nothing starts; ``False`` where it no longer waits."""
        answer = self._open_answer(request)
        if answer is None:
            self._remove_unless_answered(request)
            return False
        try:
            return self._say(request, answer, "refused", sentence.replace(END, ""))
        finally:
            os.close(answer)

    def _path(self, request: StartRequest) -> str:
        return os.path.join(self.folder, request.name)

    def _is_waited_for(self, request: StartRequest) -> bool:
        answer = self._open_answer(request)
        if answer is None:
            self._remove_unless_answered(request)
            return False
        os.close(answer)
        return True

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
            os.write(answer, "".join(word + END for word in words).encode("utf-8", errors="replace"))
        except BrokenPipeError:
            self._remove_command(request)
            return False
        return True

    def _remove_unless_answered(self, request: StartRequest) -> None:
        try:
            os.unlink(self._path(request))
        except FileNotFoundError:
            return
        self._remove_command(request)

    def _remove_command(self, request: StartRequest) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self._path(request) + _COMMAND_SUFFIX)

    def _remove_leftover(self, name: str) -> None:
        path = os.path.join(self.folder, name)
        with contextlib.suppress(OSError):
            if time.time() - os.lstat(path).st_mtime > _LEFTOVER_AFTER_SECONDS:
                os.unlink(path)
