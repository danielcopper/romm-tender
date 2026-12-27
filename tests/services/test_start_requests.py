"""Tests for StartRequestsService — a start the launcher asks for because no panel handed one over (#2936).

The folder is a stand-in with a real pipe for its bell, so the loop is woken as
it is in the program; the checks are stand-ins that say what a test sets.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import TYPE_CHECKING, Any

import pytest
from fakes.fake_panel_starts import FakePanelStarts
from fakes.running_loop import running_loop

from domain.start_command import PreparedStart
from domain.start_request import (
    COULD_NOT_START,
    NOT_DOWNLOADED,
    PRESS_PLAY_AGAIN,
    UNKNOWN_GAME,
    StartRequest,
)
from lib.conflict_rules import MIGRATION_MESSAGE, UPDATE_MESSAGE
from lib.errors import NotInstalled, Refused
from services.start_requests import StartRequestsService, StartRequestsServiceConfig

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

_REQUEST = StartRequest(name="42.100.1700000000", app_id=42)
_OTHER = StartRequest(name="7.101.1700000001", app_id=7)


class _Requests:
    def __init__(self) -> None:
        self.asked: list[StartRequest] = []
        self.gone: set[StartRequest] = set()
        self.started: list[tuple[StartRequest, PreparedStart]] = []
        self.refused: list[tuple[StartRequest, str]] = []
        self.looks = 0
        self.unreadable = 0
        self.closed = False
        self._read, self._write = os.pipe()
        os.set_blocking(self._read, False)

    def ring(self, *requests: StartRequest) -> None:
        self.asked.extend(requests)
        os.write(self._write, b".")

    def listen(self) -> int:
        return self._read

    def silence(self) -> None:
        os.read(self._read, 4096)

    def close(self) -> None:
        self.closed = True
        os.close(self._read)
        os.close(self._write)

    def waiting(self) -> tuple[StartRequest, ...]:
        self.looks += 1
        if self.unreadable:
            self.unreadable -= 1
            raise PermissionError("no")
        return tuple(self.asked)

    def answer_start(self, request: StartRequest, start: PreparedStart) -> bool:
        self.asked.remove(request)
        if request in self.gone:
            return False
        self.started.append((request, start))
        return True

    def answer_refusal(self, request: StartRequest, sentence: str) -> bool:
        self.asked.remove(request)
        self.refused.append((request, sentence))
        return True


class _Starts:
    def __init__(self) -> None:
        self.error: Exception | None = None
        self.asked: list[int] = []
        self.while_preparing: Callable[[], Awaitable[None]] | None = None

    async def prepare_shortcut_start(self, app_id: int, hand_over: Callable[[PreparedStart], Awaitable[None]]) -> None:
        self.asked.append(app_id)
        if self.while_preparing is not None:
            await self.while_preparing()
        if self.error is not None:
            raise self.error
        await hand_over(PreparedStart(app_id=app_id, folder="/games", argv=("/bin/true",), create_folder=False))


class _Source:
    def __init__(self) -> None:
        self.switched_off: str | None = None
        self.error: Exception | None = None

    async def check_start_source(self) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        return {"switched_off": self.switched_off}


class _Migration:
    def __init__(self) -> None:
        self.pending = False
        self.found_by_the_look = False
        self.looks = 0

    async def refresh_state(self) -> dict[str, Any]:
        self.looks += 1
        self.pending = self.pending or self.found_by_the_look
        return {}

    def is_retrodeck_migration_pending(self) -> bool:
        return self.pending


class _Fixture:
    def __init__(self) -> None:
        self.requests = _Requests()
        self.panel = FakePanelStarts()
        self.starts = _Starts()
        self.source = _Source()
        self.migration = _Migration()
        self.updating = False
        self.service = StartRequestsService(
            config=StartRequestsServiceConfig(
                requests=self.requests,
                panel_starts=self.panel,
                starts=self.starts,
                start_source=self.source,
                migration=self.migration,
                update_in_progress=lambda: self.updating,
                loop=running_loop(),
                logger=logging.getLogger("test_start_requests"),
            )
        )
        self._run: asyncio.Task[None] | None = None

    def run(self) -> None:
        self._run = asyncio.ensure_future(self.service.run())

    async def settle(self, *, answers: int = 1) -> None:
        async with asyncio.timeout(5):
            while len(self.requests.started) + len(self.requests.refused) < answers:
                await asyncio.sleep(0.005)

    async def end(self) -> None:
        if self._run is not None:
            self._run.cancel()
            await asyncio.gather(self._run, return_exceptions=True)
        await self.service.shutdown()

    async def refusal(self) -> str:
        """What the player reads for one start, which must not start."""
        self.run()
        self.requests.ring(_REQUEST)
        await self.settle()
        assert self.requests.started == []
        ((request, sentence),) = self.requests.refused
        assert request == _REQUEST
        return sentence


@pytest.fixture
async def fixture():
    built = _Fixture()
    yield built
    await built.end()


class TestAStartWithoutAPanel:
    async def test_it_is_handed_the_command_of_its_shortcut(self, fixture, caplog):
        fixture.run()
        with caplog.at_level(logging.INFO):
            fixture.requests.ring(_REQUEST)
            await fixture.settle()

        ((request, start),) = fixture.requests.started
        assert (request, start.app_id, start.argv) == (_REQUEST, 42, ("/bin/true",))
        assert "with no save sync and no playtime" in caplog.text

    async def test_one_asked_for_before_the_backend_was_up_is_answered_at_once(self, fixture):
        fixture.requests.asked.append(_REQUEST)

        fixture.run()
        await fixture.settle()

        assert len(fixture.requests.started) == 1

    async def test_two_shortcuts_are_answered_each_under_its_own_request(self, fixture):
        fixture.run()
        fixture.requests.ring(_REQUEST, _OTHER)
        await fixture.settle(answers=2)

        assert {(request, start.app_id) for request, start in fixture.requests.started} == {(_REQUEST, 42), (_OTHER, 7)}

    async def test_a_second_ring_does_not_answer_a_request_in_hand_twice(self, fixture):
        release = asyncio.Event()
        fixture.starts.while_preparing = release.wait
        fixture.run()
        fixture.requests.ring(_REQUEST)
        async with asyncio.timeout(5):
            while not fixture.starts.asked:
                await asyncio.sleep(0.005)
        looks = fixture.requests.looks

        fixture.requests.ring()
        async with asyncio.timeout(5):
            while fixture.requests.looks == looks:
                await asyncio.sleep(0.005)
        release.set()
        await fixture.settle()

        assert fixture.starts.asked == [42]

    async def test_a_launcher_that_gave_up_is_not_answered_again(self, fixture, caplog):
        fixture.requests.gone.add(_REQUEST)
        fixture.run()
        with caplog.at_level(logging.INFO):
            fixture.requests.ring(_REQUEST)
            fixture.requests.ring(_OTHER)
            await fixture.settle()

        assert [request for request, _start in fixture.requests.started] == [_OTHER]
        assert fixture.requests.refused == []
        assert "the launcher no longer waits" in caplog.text

    async def test_nothing_looks_at_the_folder_while_nobody_asks(self, fixture):
        fixture.run()
        await asyncio.sleep(0.2)

        assert fixture.requests.looks == 1

    async def test_a_folder_that_cannot_be_read_once_does_not_end_the_answering(self, fixture):
        fixture.requests.unreadable = 1
        fixture.run()
        async with asyncio.timeout(5):
            while fixture.requests.looks == 0:
                await asyncio.sleep(0.005)

        fixture.requests.ring(_REQUEST)
        await fixture.settle()

        assert len(fixture.requests.started) == 1

    async def test_ending_the_backend_closes_the_folder(self, fixture):
        fixture.run()
        fixture.requests.ring(_REQUEST)
        await fixture.settle()

        await fixture.end()

        assert fixture.requests.closed

    async def test_without_a_runtime_directory_nothing_runs(self):
        service = StartRequestsService(
            config=StartRequestsServiceConfig(
                requests=None,
                panel_starts=FakePanelStarts(),
                starts=_Starts(),
                start_source=_Source(),
                migration=_Migration(),
                update_in_progress=lambda: False,
                loop=running_loop(),
                logger=logging.getLogger("test_start_requests"),
            )
        )

        await asyncio.wait_for(service.run(), 1)


class TestWhatIsRefused:
    async def test_while_a_panel_holds_starts_the_player_is_asked_to_press_play_again(self, fixture):
        assert fixture.service.panel_holds_starts() == {"success": True}

        assert await fixture.refusal() == PRESS_PLAY_AGAIN
        assert fixture.starts.asked == []

    async def test_a_panel_that_takes_the_starts_over_meanwhile_refuses_it_too(self, fixture):
        async def panel_finishes_loading() -> None:
            fixture.panel.is_held = True

        fixture.starts.while_preparing = panel_finishes_loading

        assert await fixture.refusal() == PRESS_PLAY_AGAIN

    async def test_during_an_update_nothing_starts(self, fixture):
        fixture.updating = True

        assert await fixture.refusal() == UPDATE_MESSAGE

    async def test_with_a_migration_pending_nothing_starts(self, fixture):
        fixture.migration.pending = True

        assert await fixture.refusal() == MIGRATION_MESSAGE
        assert fixture.starts.asked == []

    async def test_retrodecks_home_is_looked_at_afresh(self, fixture):
        fixture.migration.found_by_the_look = True

        assert await fixture.refusal() == MIGRATION_MESSAGE

    async def test_with_the_source_switched_off_nothing_starts(self, fixture):
        fixture.source.switched_off = "retrodeck"

        assert await fixture.refusal() == "RetroDECK is switched off in Settings › Emulator sources."
        assert fixture.starts.asked == []

    async def test_a_source_that_cannot_be_read_starts_nothing(self, fixture):
        fixture.source.error = Refused("detection_failed", "Detecting the emulator sources failed.")

        assert await fixture.refusal() == "Detecting the emulator sources failed."

    @pytest.mark.parametrize(
        ("error", "sentence"),
        [
            (Refused("not_found", "No ROM has the shortcut 42"), UNKNOWN_GAME),
            (NotInstalled("ROM 1 is not installed"), NOT_DOWNLOADED),
            (
                Refused("x", "for the log", start={"state": "no_entry", "reason": None, "entry": None}),
                "No emulator starts this game.",
            ),
            (Refused("prune_active", "A cleanup is running."), "A cleanup is running."),
            (OSError("disk full"), COULD_NOT_START),
        ],
    )
    async def test_a_command_that_does_not_come_about_says_why(self, fixture, error, sentence):
        fixture.starts.error = error

        assert await fixture.refusal() == sentence
