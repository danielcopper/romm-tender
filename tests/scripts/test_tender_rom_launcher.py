"""Tests for ``bin/tender-rom-launcher`` — the Steam shortcut launcher.

Steam starts the launcher as ``tender-rom-launcher <appId>``. The start check
has handed it that start's command in ``$XDG_RUNTIME_DIR/romm-tender/start/<appId>``
(#2221 D15): the folder to start in, then the program and its arguments, each
ended by a NUL. These tests run the real script with ``bash`` under a runtime
directory of their own, and assert it runs exactly what was handed over, in the
folder handed over, once — and, without a hand-over or with one older than 30
seconds, what the backend answers and nothing else (#2936). The backend's half
of that is the real adapter, in ``tests/adapters/test_start_requests.py`` too.
"""

from __future__ import annotations

import logging
import os
import signal
import stat
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from _launcher import Launcher

from adapters.start_requests import StartRequestsAdapter
from domain.start_command import PreparedStart

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Iterator

_APP_ID = "2981234567"

_NOT_RESPONDING = "Tender isn't responding — couldn't start the game."


_NOT_SET_UP = (
    "This shortcut is not set up for this version of Tender yet. "
    "Restart Steam while Tender is running, then press Play again."
)

_NO_COMMAND = "Couldn't start the game: Tender's command for it is missing or incomplete. Press Play again."

_PANEL_SENTENCES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "launchOptionsReconcile.ts"


def _handover(runtime: Path, app_id: str = _APP_ID) -> Path:
    return runtime / "romm-tender" / "start" / app_id


def _hand_over(runtime: Path, folder: Path, *argv: str, app_id: str = _APP_ID, age: float = 0) -> Path:
    """Write the record the start check writes, *age* seconds old."""
    path = _handover(runtime, app_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(word.encode() + b"\0" for word in (str(folder), *argv)))
    if age:
        stamp = path.stat().st_mtime - age
        os.utime(path, (stamp, stamp))
    return path


def _requests(runtime: Path) -> Path:
    return runtime / "romm-tender" / "start-requests"


def _run(runtime: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the launcher where nobody answers it, waiting one second for an answer instead of fifteen."""
    return Launcher(runtime, runtime=runtime, answer_wait=1).run(*args)


def test_it_runs_the_handed_over_command_in_the_folder_handed_over(tmp_path: Path) -> None:
    folder = tmp_path / "emulator"
    folder.mkdir()
    _hand_over(tmp_path, folder, "/bin/sh", "-c", 'printf "%s|%s" "$PWD" "$1"', "sh", "two words")

    result = _run(tmp_path, _APP_ID)

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{folder}|two words"


def test_it_takes_the_hand_over_once(tmp_path: Path) -> None:
    _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "started")

    launcher = Launcher(tmp_path, runtime=tmp_path, answer_wait=1)
    first = launcher.run(_APP_ID)
    second = launcher.run(_APP_ID)

    assert (first.returncode, first.stdout) == (0, "started")
    assert second.returncode == 1
    assert second.stdout == ""
    assert list(_handover(tmp_path).parent.iterdir()) == []


def test_a_hand_over_for_another_shortcut_is_left_alone(tmp_path: Path) -> None:
    marker = tmp_path / "started"
    other = _hand_over(tmp_path, tmp_path, "/usr/bin/touch", str(marker), app_id="111")

    result = _run(tmp_path, _APP_ID)

    assert result.returncode == 1
    assert f"no start was handed over for {_APP_ID}" in result.stderr
    assert not marker.exists()
    assert other.exists()


def test_a_hand_over_older_than_thirty_seconds_is_removed_and_never_run(tmp_path: Path) -> None:
    marker = tmp_path / "started"
    path = _hand_over(tmp_path, tmp_path, "/usr/bin/touch", str(marker), age=31)

    result = _run(tmp_path, _APP_ID)

    assert result.returncode == 1
    assert "within 30 seconds" in result.stderr
    assert not marker.exists()
    assert list(path.parent.iterdir()) == []


def test_a_hand_over_within_thirty_seconds_starts(tmp_path: Path) -> None:
    _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "started", age=25)

    result = _run(tmp_path, _APP_ID)

    assert (result.returncode, result.stdout) == (0, "started")


def test_every_word_after_the_app_id_is_ignored(tmp_path: Path) -> None:
    _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "%s", "as handed over")

    result = _run(tmp_path, _APP_ID, "flatpak", "run", "net.retrodeck.retrodeck", "'/old/rom.iso'")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "as handed over"


@pytest.mark.parametrize("words", [(), ("flatpak", "run")])
def test_a_shortcut_without_an_app_id_starts_nothing_and_says_how_it_gets_one(
    tmp_path: Path, words: tuple[str, ...]
) -> None:
    """A shortcut still carrying an old baked command names a program first, never an appId."""
    _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "x", app_id="flatpak")
    launcher = Launcher(tmp_path, runtime=tmp_path)
    launcher.add_window_program("zenity")

    result = launcher.run(*words)

    assert (result.returncode, result.stdout) == (1, "")
    assert "no appId given" in result.stderr
    assert f"--text={_NOT_SET_UP}" in (launcher.shown("zenity") or [])


def test_without_a_runtime_directory_it_starts_nothing(tmp_path: Path) -> None:
    launcher = Launcher(tmp_path, runtime=None)
    launcher.add_window_program("zenity")

    result = launcher.run(_APP_ID)

    assert result.returncode == 1
    assert "no runtime directory" in result.stderr
    assert f"--text={_NOT_RESPONDING}" in (launcher.shown("zenity") or [])


def test_the_panel_says_the_same_where_tender_does_not_answer() -> None:
    assert f'"{_NOT_RESPONDING}"' in _PANEL_SENTENCES.read_text(encoding="utf-8")


def test_the_programs_exit_code_is_the_launchers(tmp_path: Path) -> None:
    _hand_over(tmp_path, tmp_path, "/bin/sh", "-c", "exit 7")

    assert _run(tmp_path, _APP_ID).returncode == 7


class _Backend:
    """The backend's half: answers every request the launcher makes, once, through the real adapter."""

    def __init__(self, runtime: Path) -> None:
        self.adapter = StartRequestsAdapter(folder=str(_requests(runtime)), logger=logging.getLogger("test_launcher"))
        self.answered: list[bool] = []
        self.looked = False
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()

    def answer(
        self,
        *,
        start: PreparedStart | None = None,
        sentence: str = "",
        after: float = 0,
        once: Path | None = None,
        listening: bool = True,
    ) -> None:
        """Answer from *after* seconds on, or from when *once* is there; not *listening*, it hears no bell."""

        def serve() -> None:
            time.sleep(after)
            while once is not None and not once.exists():
                time.sleep(0.01)
            if listening:
                self.adapter.listen()
            while not self._stop.is_set():
                waiting = self.adapter.waiting()
                self.looked = True
                for request in waiting:
                    if start is not None:
                        self.answered.append(self.adapter.answer_start(request, start))
                    else:
                        self.answered.append(self.adapter.answer_refusal(request, sentence))
                time.sleep(0.02)

        thread = threading.Thread(target=serve)
        thread.start()
        self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join()
        self.adapter.close()


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[_Backend]:
    serving = _Backend(tmp_path)
    yield serving
    serving.stop()


def _start(folder: Path, *argv: str) -> PreparedStart:
    return PreparedStart(app_id=int(_APP_ID), folder=str(folder), argv=argv, create_folder=False)


def _shown(launcher: Launcher) -> str:
    return next((word for word in launcher.shown("zenity") or [] if word.startswith("--text=")), "")


class TestACommandThatCannotRun:
    @pytest.fixture(params=["handed over", "answered"])
    def run(self, request: pytest.FixtureRequest, tmp_path: Path, backend: _Backend):
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity")

        def run(folder: Path, *argv: str) -> tuple[subprocess.CompletedProcess[str], str]:
            if request.param == "handed over":
                _hand_over(tmp_path, folder, *argv)
            else:
                backend.answer(start=_start(folder, *argv))
            return launcher.run(_APP_ID), _shown(launcher)

        return run

    def test_a_missing_folder_is_named_in_the_window(self, run, tmp_path: Path) -> None:
        result, shown = run(tmp_path / "gone", "/usr/bin/printf", "started")

        assert (result.returncode, result.stdout) == (1, "")
        assert "Couldn't start the game" in shown
        assert str(tmp_path / "gone") in shown

    def test_a_missing_program_is_named_in_the_window(self, run, tmp_path: Path) -> None:
        result, shown = run(tmp_path, str(tmp_path / "no-emulator"), "--fullscreen")

        assert result.returncode == 1
        assert "Couldn't start the game" in shown
        assert str(tmp_path / "no-emulator") in shown

    def test_a_record_that_names_no_program_is_said_in_the_window(self, tmp_path: Path) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity")
        _hand_over(tmp_path, tmp_path)

        assert launcher.run(_APP_ID).returncode == 1
        assert _shown(launcher) == f"--text={_NO_COMMAND}"

    def test_an_answered_start_whose_command_is_gone_is_said_in_the_window(
        self, tmp_path: Path, backend: _Backend
    ) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity")
        process = launcher.start(_APP_ID)
        request = _wait_for_the_request(tmp_path)
        with open(request, "wb", buffering=0) as answer:
            answer.write(b"start\0")
        process.communicate(timeout=30)

        assert process.returncode == 1
        assert _shown(launcher) == f"--text={_NO_COMMAND}"


def _left_behind(runtime: Path) -> list[str]:
    return sorted(entry.name for entry in _requests(runtime).iterdir() if entry.name != "bell")


def _wait_for_the_request(runtime: Path) -> Path:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if _requests(runtime).is_dir():
            for entry in _requests(runtime).iterdir():
                if entry.name.startswith(_APP_ID):
                    return entry
        time.sleep(0.01)
    raise AssertionError("the launcher asked for nothing")


class TestAStartNothingWasHandedOverFor:
    def test_it_runs_the_command_the_backend_answers(self, tmp_path: Path, backend: _Backend) -> None:
        folder = tmp_path / "emulator"
        folder.mkdir()
        backend.answer(start=_start(folder, "/bin/sh", "-c", 'printf "%s|%s" "$PWD" "$1"', "sh", "two words"))

        result = Launcher(tmp_path, runtime=tmp_path).run(_APP_ID)

        assert result.returncode == 0, result.stderr
        assert result.stdout == f"{folder}|two words"
        assert _left_behind(tmp_path) == []

    def test_after_an_expired_hand_over_it_runs_the_backends_command(self, tmp_path: Path, backend: _Backend) -> None:
        _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "old", age=31)
        backend.answer(start=_start(tmp_path, "/usr/bin/printf", "new"))

        assert Launcher(tmp_path, runtime=tmp_path).run(_APP_ID).stdout == "new"

    def test_a_hand_over_whose_age_cannot_be_read_counts_as_expired(self, tmp_path: Path, backend: _Backend) -> None:
        _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "old")
        backend.answer(start=_start(tmp_path, "/usr/bin/printf", "new"))
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.replace_tool("stat", "exit 1")

        assert launcher.run(_APP_ID).stdout == "new"

    def test_pressed_before_the_backend_is_up_it_starts_once_it_is(self, tmp_path: Path, backend: _Backend) -> None:
        backend.answer(start=_start(tmp_path, "/usr/bin/printf", "started"), after=1)

        assert Launcher(tmp_path, runtime=tmp_path).run(_APP_ID).stdout == "started"

    def test_the_request_is_the_users_alone(self, tmp_path: Path) -> None:
        process = Launcher(tmp_path, runtime=tmp_path).start(_APP_ID)
        try:
            request = _wait_for_the_request(tmp_path)

            assert stat.S_IMODE(request.stat().st_mode) == 0o600
            assert stat.S_IMODE(_requests(tmp_path).stat().st_mode) == 0o700
        finally:
            process.send_signal(signal.SIGTERM)
            process.communicate(timeout=30)

    def test_the_game_inherits_neither_the_umask_nor_the_requests_descriptor(
        self, tmp_path: Path, backend: _Backend
    ) -> None:
        script = 'umask; for fd in /proc/$$/fd/*; do /usr/bin/readlink "$fd"; done; true'
        backend.answer(start=_start(tmp_path, "/bin/bash", "-c", script))
        before = os.umask(0o022)
        try:
            result = Launcher(tmp_path, runtime=tmp_path).run(_APP_ID)
        finally:
            os.umask(before)

        umask, *descriptors = result.stdout.splitlines()
        assert umask == "0022"
        assert len(descriptors) >= 3
        assert str(_requests(tmp_path)) not in result.stdout

    def test_a_bell_that_cannot_be_rung_does_not_end_the_start(self, tmp_path: Path, backend: _Backend) -> None:
        _requests(tmp_path).mkdir(parents=True)
        os.mkfifo(_requests(tmp_path) / "bell", 0o000)
        backend.answer(start=_start(tmp_path, "/usr/bin/printf", "started"), listening=False)

        assert Launcher(tmp_path, runtime=tmp_path).run(_APP_ID).stdout == "started"

    def test_a_start_with_a_hand_over_asks_nobody(self, tmp_path: Path) -> None:
        _hand_over(tmp_path, tmp_path, "/usr/bin/printf", "started")

        assert _run(tmp_path, _APP_ID).stdout == "started"
        assert not _requests(tmp_path).exists()


class TestWithNoAnswer:
    def test_it_gives_up_says_so_and_leaves_nothing(self, tmp_path: Path) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path, answer_wait=1)
        launcher.add_window_program("zenity")

        result = launcher.run(_APP_ID)

        assert result.returncode == 1
        assert _NOT_RESPONDING in result.stderr
        assert f"--text={_NOT_RESPONDING}" in (launcher.shown("zenity") or [])
        assert _left_behind(tmp_path) == []

    def test_nothing_starts_from_a_backend_that_comes_up_while_the_window_stands(
        self, tmp_path: Path, backend: _Backend
    ) -> None:
        marker = tmp_path / "started"
        launcher = Launcher(tmp_path, runtime=tmp_path, answer_wait=1, window_stays=2)
        launcher.add_window_program("zenity", then="exec /bin/sleep 30")
        backend.answer(start=_start(tmp_path, "/usr/bin/touch", str(marker)), once=launcher.record_of("zenity"))

        result = launcher.run(_APP_ID)

        assert result.returncode == 1
        assert not marker.exists()
        assert backend.looked
        assert backend.answered == []

    @pytest.mark.parametrize(
        ("tool", "script"),
        [("mkfifo", 'for last; do :; done; /bin/mkdir "$last"'), ("mv", "exit 1")],
        ids=["opening the request", "naming the request"],
    )
    def test_a_request_that_cannot_be_made_is_said_in_the_window(self, tmp_path: Path, tool: str, script: str) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity")
        launcher.replace_tool(tool, script)

        assert launcher.run(_APP_ID).returncode == 1
        assert _shown(launcher) == f"--text={_NOT_RESPONDING}"

    def test_a_launcher_ended_while_it_waits_takes_its_request_with_it(self, tmp_path: Path) -> None:
        process = Launcher(tmp_path, runtime=tmp_path).start(_APP_ID)
        _wait_for_the_request(tmp_path)

        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)

        assert _left_behind(tmp_path) == []


class TestTheWindow:
    def _refused(self, launcher: Launcher, backend: _Backend, sentence: str) -> subprocess.CompletedProcess[str]:
        backend.answer(sentence=sentence)
        return launcher.run(_APP_ID)

    def test_a_refusal_is_shown_in_the_backends_words(self, tmp_path: Path, backend: _Backend) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity")

        result = self._refused(launcher, backend, "ROM not downloaded.")

        assert result.returncode == 1
        assert "ROM not downloaded." in result.stderr
        shown = launcher.shown("zenity") or []
        assert "--text=ROM not downloaded." in shown
        assert "--no-markup" in shown
        assert launcher.shown("kdialog") is None

    def test_a_name_with_markup_options_and_escapes_reaches_zenity_as_one_plain_argument(
        self, tmp_path: Path, backend: _Backend
    ) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity")

        self._refused(launcher, backend, r"--help <b>A & B</b> \n $(id)")

        assert (launcher.shown("zenity") or [])[-1] == r"--text=--help <b>A & B</b> \\n $(id)"

    def test_without_zenity_kdialog_shows_it_with_its_markup_escaped(self, tmp_path: Path, backend: _Backend) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("kdialog")

        self._refused(launcher, backend, r"--help <b>A & B</b> \n")

        assert launcher.shown("kdialog") == [
            "--title",
            "Tender",
            "--error",
            r"<qt>--help &lt;b&gt;A &amp; B&lt;/b&gt; \\n</qt>",
        ]

    def test_without_a_window_program_the_sentence_is_on_stderr(self, tmp_path: Path, backend: _Backend) -> None:
        result = self._refused(Launcher(tmp_path, runtime=tmp_path), backend, "ROM not downloaded.")

        assert result.returncode == 1
        assert "ROM not downloaded." in result.stderr

    def test_it_closes_by_itself(self, tmp_path: Path, backend: _Backend) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path, window_stays=1)
        launcher.add_window_program("zenity", then="exec /bin/sleep 60")

        assert self._refused(launcher, backend, "No.").returncode == 1

    @pytest.mark.parametrize("then", ["exit 1", "/bin/sleep 0.8; exit 255"], ids=["at once", "in failure"])
    def test_where_zenity_cannot_show_it_kdialog_does(self, tmp_path: Path, backend: _Backend, then: str) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program("zenity", then=then)
        launcher.add_window_program("kdialog")

        result = self._refused(launcher, backend, "No.")

        assert "<qt>No.</qt>" in (launcher.shown("kdialog") or [])
        assert f"zenity ended with status {then.split()[-1]}" in result.stderr

    @pytest.mark.parametrize(
        ("then", "logged"),
        [
            ("/bin/sleep 0.8; exit 0", False),
            ("/bin/sleep 0.8; exit 1", True),
            ("exec /bin/sleep 60", False),
        ],
        ids=["confirmed", "closed, or failed slowly", "timed out"],
    )
    def test_a_window_that_was_shown_is_not_shown_again(
        self, tmp_path: Path, backend: _Backend, then: str, logged: bool
    ) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path, window_stays=1)
        launcher.add_window_program("zenity", then=then)
        launcher.add_window_program("kdialog")

        result = self._refused(launcher, backend, "No.")

        assert launcher.shown("kdialog") is None
        assert ("zenity ended with status 1" in result.stderr) == logged
        assert ("status" in result.stderr) == logged

    @pytest.mark.parametrize("program", ["zenity", "kdialog"])
    def test_the_window_program_starts_without_steams_loader_variables(
        self, tmp_path: Path, backend: _Backend, program: str
    ) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.add_window_program(program)
        launcher.env["LD_LIBRARY_PATH"] = str(tmp_path / "steam-libraries")
        launcher.env["LD_PRELOAD"] = str(tmp_path / "gameoverlayrenderer.so")

        self._refused(launcher, backend, "No.")

        assert launcher.loader_of(program) == "unset|unset"

    def test_the_game_keeps_steams_loader_variables(self, tmp_path: Path, backend: _Backend) -> None:
        launcher = Launcher(tmp_path, runtime=tmp_path)
        launcher.env["LD_LIBRARY_PATH"] = "/steam/libraries"
        launcher.env["LD_PRELOAD"] = "/steam/gameoverlayrenderer.so"
        backend.answer(start=_start(tmp_path, "/bin/bash", "-c", 'printf "%s|%s" "$LD_LIBRARY_PATH" "$LD_PRELOAD"'))

        assert launcher.run(_APP_ID).stdout == "/steam/libraries|/steam/gameoverlayrenderer.so"
