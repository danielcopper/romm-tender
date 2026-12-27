"""StartRequestsService — answers a launcher that asks for a start, because no panel handed one over (#2936).

Nothing polls: the loop wakes this service when a launcher rings.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.start_request import (
    COULD_NOT_START,
    MIGRATION_PENDING,
    NOT_DOWNLOADED,
    PRESS_PLAY_AGAIN,
    UNKNOWN_GAME,
    source_off_sentence,
    start_refusal_sentence,
)
from lib.background_tasks import BackgroundTasks
from lib.conflict_rules import UPDATE_MESSAGE
from lib.errors import Refused

if TYPE_CHECKING:
    import logging

    from domain.start_command import PreparedStart
    from domain.start_request import StartRequest
    from services.protocols import (
        PanelStarts,
        SessionMigrationReader,
        ShortcutStarts,
        Sleeper,
        StartRequests,
        StartSourceReader,
        UpdateInProgressFn,
    )


_LISTEN_AGAIN_SECONDS = 30


class _NotStarted(Exception):
    """A start this service refuses itself; its text is what the player reads."""


@dataclass(frozen=True)
class StartRequestsServiceConfig:
    """Frozen wiring bundle handed to ``StartRequestsService.__init__``.

    ``requests`` is ``None`` where this session has no runtime directory for a
    launcher to ask in.
    """

    requests: StartRequests | None
    panel_starts: PanelStarts
    starts: ShortcutStarts
    start_source: StartSourceReader
    migration: SessionMigrationReader
    update_in_progress: UpdateInProgressFn
    sleeper: Sleeper
    loop: asyncio.AbstractEventLoop
    logger: logging.Logger


class StartRequestsService:
    def __init__(self, *, config: StartRequestsServiceConfig) -> None:
        self._requests = config.requests
        self._panel_starts = config.panel_starts
        self._starts = config.starts
        self._start_source = config.start_source
        self._migration_reader = config.migration
        self._update_in_progress = config.update_in_progress
        self._sleeper = config.sleeper
        self._loop = config.loop
        self._logger = config.logger
        self._rung = asyncio.Event()
        # The requests being answered, by name: a second launcher's ring finds the first still waiting.
        self._in_hand: set[str] = set()
        self._answered_since_the_look_began: set[str] = set()
        self._started_at_ms: dict[int, int] = {}
        self._answers = BackgroundTasks(logger=config.logger)

    def panel_holds_starts(self) -> dict[str, bool]:
        self._panel_starts.note_held()
        return {"success": True}

    def get_starts_without_panel(self) -> dict[str, int]:
        return {str(app_id): at for app_id, at in self._started_at_ms.items()}

    async def run(self) -> None:
        """Answer launchers until cancelled, first the ones that asked before this backend was up."""
        requests = self._requests
        if requests is None:
            self._logger.warning(
                "This session has no runtime directory (XDG_RUNTIME_DIR), so no launcher can ask Tender for a start: "
                "without the panel no game starts"
            )
            return
        bell = await self._listen(requests)
        self._loop.add_reader(bell, self._ring, requests)
        try:
            while True:
                await self._take_waiting(requests)
                await self._rung.wait()
                self._rung.clear()
        finally:
            self._loop.remove_reader(bell)
            requests.close()

    async def shutdown(self) -> None:
        """Stop answering; a launcher left without an answer is the next backend's, for as long as it waits."""
        await self._answers.shutdown()

    async def _listen(self, requests: StartRequests) -> int:
        failed = False
        while True:
            try:
                bell = await self._loop.run_in_executor(None, requests.listen)
            except OSError as exc:
                if not failed:
                    self._logger.error(
                        f"Launchers cannot ask Tender for a start in {requests.folder}: {exc}. Without the panel no "
                        f"game starts; trying again every {_LISTEN_AGAIN_SECONDS} seconds"
                    )
                failed = True
                await self._sleeper.sleep(_LISTEN_AGAIN_SECONDS)
                continue
            if failed:
                self._logger.info(f"Launchers can ask Tender for a start in {requests.folder} now")
            return bell

    def _ring(self, requests: StartRequests) -> None:
        requests.silence()
        self._rung.set()

    async def _take_waiting(self, requests: StartRequests) -> None:
        self._answered_since_the_look_began.clear()
        try:
            waiting = await self._loop.run_in_executor(None, requests.waiting)
        except OSError as exc:
            self._logger.warning(f"Could not read which starts launchers ask for: {exc}")
            return
        for request in waiting:
            if request.name not in self._in_hand | self._answered_since_the_look_began:
                self._in_hand.add(request.name)
                self._answers.spawn(self._answer(requests, request), f"start request {request.name}")

    async def _answer(self, requests: StartRequests, request: StartRequest) -> None:
        try:
            sentence = await self._start(requests, request)
            if sentence is not None:
                await self._loop.run_in_executor(None, requests.answer_refusal, request, sentence)
        finally:
            self._in_hand.discard(request.name)
            self._answered_since_the_look_began.add(request.name)

    async def _start(self, requests: StartRequests, request: StartRequest) -> str | None:
        """Start the game, or answer what the player reads instead."""

        async def hand_over(start: PreparedStart) -> None:
            # Asked again: the panel may have finished loading, and an update or a migration begun, meanwhile.
            if self._panel_starts.held():
                raise _NotStarted(PRESS_PLAY_AGAIN)
            self._refuse_while_updating_or_migrating()
            if await self._loop.run_in_executor(None, requests.answer_start, request, start):
                self._started_at_ms[request.app_id] = request.asked_at * 1000
                self._logger.info(
                    f"start without the panel: app_id={start.app_id} handed to the launcher, "
                    "with no save sync and no playtime"
                )
            else:
                self._logger.info(f"start without the panel: app_id={start.app_id}: the launcher no longer waits")

        why = ""
        try:
            if self._panel_starts.held():
                knows_it = await self._starts.knows_shortcut(request.app_id)
                raise _NotStarted(PRESS_PLAY_AGAIN if knows_it else UNKNOWN_GAME)
            await self._refuse_to_protect_the_users_data()
            await self._starts.prepare_shortcut_start(request.app_id, hand_over)
            return None
        except _NotStarted as refusal:
            sentence = str(refusal)
        except Refused as refusal:
            sentence = _sentence(refusal)
            why = f" ({refusal.reason}: {refusal.message})"
        except Exception:
            self._logger.exception(f"start without the panel: app_id={request.app_id} failed")
            sentence = COULD_NOT_START
        self._logger.info(f"start without the panel: app_id={request.app_id} refused: {sentence}{why}")
        return sentence

    def _refuse_while_updating_or_migrating(self) -> None:
        if self._update_in_progress():
            raise _NotStarted(UPDATE_MESSAGE)
        if self._migration_reader.is_retrodeck_migration_pending():
            raise _NotStarted(MIGRATION_PENDING)

    async def _refuse_to_protect_the_users_data(self) -> None:
        # A pending migration is known without the refresh, which would count its files first.
        self._refuse_while_updating_or_migrating()
        await self._migration_reader.refresh_state()
        self._refuse_while_updating_or_migrating()
        switched_off = (await self._start_source.check_start_source())["switched_off"]
        if switched_off is not None:
            raise _NotStarted(source_off_sentence(switched_off))


# The refusals whose own message is written for the log rather than the player.
_SENTENCES = {
    "not_found": UNKNOWN_GAME,
    "not_installed": NOT_DOWNLOADED,
}


def _sentence(refusal: Refused) -> str:
    start = refusal.details.get("start")
    if isinstance(start, dict):
        return start_refusal_sentence(start)
    return _SENTENCES.get(refusal.reason, refusal.message)
