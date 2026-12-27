"""Tests for the start requests adapter — what a launcher asks for where no start was handed over (#2936 D3).

A launcher is played by a FIFO this test holds open for reading, as
``bin/tender-rom-launcher`` does; the real script runs against the real adapter
in ``tests/scripts/test_tender_rom_launcher.py``.
"""

from __future__ import annotations

import logging
import os
import select
import stat
import time
from typing import TYPE_CHECKING

import pytest

from adapters.start_requests import StartRequestsAdapter
from domain.start_command import PreparedStart
from domain.start_request import StartRequest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

_REQUEST = StartRequest(name="42.100.1700000000", app_id=42, asked_at=1700000000)


def _adapter(folder: Path) -> StartRequestsAdapter:
    return StartRequestsAdapter(folder=str(folder), logger=logging.getLogger("test_start_requests_adapter"))


def _prepared(folder: Path, *, create_folder: bool = False) -> PreparedStart:
    return PreparedStart(app_id=42, folder=str(folder), argv=("/bin/true", "a b"), create_folder=create_folder)


@pytest.fixture
def folder(tmp_path) -> Path:
    return tmp_path / "romm-tender" / "start-requests"


@pytest.fixture
def adapter(folder) -> Iterator[StartRequestsAdapter]:
    requests = _adapter(folder)
    requests.listen()
    yield requests
    requests.close()


@pytest.fixture
def ask(folder) -> Iterator[Callable[..., int]]:
    """Play a launcher: make its FIFO and answer the descriptor it reads its answer on."""
    held: list[int] = []

    def make(name: str = _REQUEST.name) -> int:
        os.mkfifo(folder / name, 0o600)
        held.append(os.open(folder / name, os.O_RDWR | os.O_NONBLOCK))
        return held[-1]

    yield make
    for descriptor in held:
        os.close(descriptor)


def _names(folder: Path) -> list[str]:
    return sorted(entry.name for entry in folder.iterdir() if entry.name != "bell")


def _readable(descriptor: int) -> bool:
    return bool(select.select([descriptor], [], [], 0)[0])


class TestTheBell:
    def test_the_folder_and_the_bell_are_the_users_alone(self, adapter, folder):
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_ISFIFO((folder / "bell").stat().st_mode)
        assert stat.S_IMODE((folder / "bell").stat().st_mode) == 0o600

    def test_it_is_readable_after_a_ring_and_not_again_until_the_next(self, folder):
        requests = _adapter(folder)
        bell = requests.listen()
        assert not _readable(bell)

        for _ in range(2):
            with open(folder / "bell", "wb", buffering=0) as ringing:
                ringing.write(b".")
            assert _readable(bell)
            requests.silence()
            assert not _readable(bell)
        requests.close()

    def test_a_bell_left_by_an_earlier_backend_is_used_again(self, folder):
        first = _adapter(folder)
        first.listen()
        first.close()
        assert (folder / "bell").exists()

        second = _adapter(folder)
        second.listen()
        second.close()

    def test_a_plain_file_in_its_place_is_replaced(self, folder):
        folder.mkdir(parents=True)
        (folder / "bell").write_text(".")

        requests = _adapter(folder)
        requests.listen()
        requests.close()

        assert stat.S_ISFIFO((folder / "bell").stat().st_mode)


class TestWhoWaits:
    def test_a_request_whose_launcher_reads_is_waiting(self, adapter, ask):
        ask()

        assert adapter.waiting() == (_REQUEST,)

    def test_a_request_a_gone_launcher_left_is_removed_with_its_command(self, adapter, folder):
        os.mkfifo(folder / _REQUEST.name)
        (folder / f"{_REQUEST.name}.command").write_text("x")

        assert adapter.waiting() == ()
        assert _names(folder) == []

    def test_what_is_no_fifo_is_no_request(self, adapter, folder, tmp_path):
        (folder / _REQUEST.name).write_text("x")
        (folder / "7.1.1").symlink_to(tmp_path / "elsewhere")

        assert adapter.waiting() == ()
        assert _names(folder) == []

    def test_a_launcher_still_preparing_its_request_is_left_alone(self, adapter, folder):
        os.mkfifo(folder / f".{_REQUEST.name}")

        assert adapter.waiting() == ()
        assert _names(folder) == [f".{_REQUEST.name}"]

    def test_any_other_file_is_removed_once_no_launcher_can_want_it(self, adapter, folder):
        for name in (f".{_REQUEST.name}", "9.1.1.command"):
            (folder / name).write_text("x")
            stamp = time.time() - 61
            os.utime(folder / name, (stamp, stamp))

        adapter.waiting()

        assert _names(folder) == []

    def test_a_look_that_an_answer_overtakes_leaves_the_command_to_its_launcher(
        self, adapter, folder, ask, tmp_path, monkeypatch
    ):
        ask()
        listed = os.listdir

        def list_then_answer(path):
            names = listed(path)
            monkeypatch.setattr(os, "listdir", listed)
            assert adapter.answer_start(_REQUEST, _prepared(tmp_path)) is True
            return names

        monkeypatch.setattr(os, "listdir", list_then_answer)

        assert adapter.waiting() == ()
        assert _names(folder) == [f"{_REQUEST.name}.command"]

    def test_an_entry_that_cannot_be_read_is_named_in_the_log_and_the_others_are_answered(
        self, adapter, folder, ask, caplog
    ):
        (folder / "7.1.1").mkdir()
        ask()

        with caplog.at_level(logging.WARNING):
            assert adapter.waiting() == (_REQUEST,)

        assert "7.1.1" in caplog.text


class TestTheAnswer:
    def test_a_start_is_the_word_and_the_command_beside_it(self, adapter, folder, ask, tmp_path):
        launcher = ask()

        assert adapter.answer_start(_REQUEST, _prepared(tmp_path)) is True

        assert os.read(launcher, 100) == b"start\0"
        assert _names(folder) == [f"{_REQUEST.name}.command"]
        command = folder / f"{_REQUEST.name}.command"
        assert command.read_bytes() == f"{tmp_path}\0/bin/true\0a b\0".encode()
        assert stat.S_IMODE(command.stat().st_mode) == 0o600

    def test_a_refusal_is_the_word_and_the_sentence(self, adapter, folder, ask):
        launcher = ask()

        assert adapter.answer_refusal(_REQUEST, "RetroDECK is off — no\0 start.") is True

        assert os.read(launcher, 200) == "refused\0RetroDECK is off — no start.\0".encode()
        assert _names(folder) == []

    def test_an_answered_request_waits_no_longer(self, adapter, ask):
        ask()
        adapter.answer_refusal(_REQUEST, "No.")

        assert adapter.waiting() == ()

    def test_a_launcher_that_gave_up_gets_no_start_and_nothing_is_left(self, adapter, folder, tmp_path):
        os.mkfifo(folder / _REQUEST.name)
        start = tmp_path / "start-folder"

        assert adapter.answer_start(_REQUEST, _prepared(start, create_folder=True)) is False
        assert _names(folder) == []
        assert not start.exists()

    def test_a_launcher_that_gives_up_while_the_command_is_written_leaves_nothing(
        self, adapter, folder, tmp_path, monkeypatch
    ):
        os.mkfifo(folder / _REQUEST.name)
        launcher = os.open(folder / _REQUEST.name, os.O_RDONLY | os.O_NONBLOCK)
        put_in_place = os.replace

        def replace(source, target):
            put_in_place(source, target)
            os.close(launcher)

        monkeypatch.setattr(os, "replace", replace)

        assert adapter.answer_start(_REQUEST, _prepared(tmp_path)) is False
        assert _names(folder) == []

    def test_a_refusal_nobody_waits_for_is_none(self, adapter, folder):
        os.mkfifo(folder / _REQUEST.name)

        assert adapter.answer_refusal(_REQUEST, "No.") is False
        assert _names(folder) == []

    def test_a_command_that_cannot_be_written_raises_and_the_request_still_stands(self, adapter, ask, tmp_path):
        ask()
        start = PreparedStart(app_id=42, folder=str(tmp_path), argv=("a\0b",), create_folder=False)

        with pytest.raises(ValueError, match="NUL"):
            adapter.answer_start(_REQUEST, start)

        assert adapter.waiting() == (_REQUEST,)
