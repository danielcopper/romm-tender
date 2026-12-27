"""StartRequestsService — answers a launcher that asks for a start, because no panel handed one over (#2936).

A panel that holds starts hands every command over before Steam starts the
shortcut, so a launcher that asks was started past it: no panel is loaded, or
the one loading does not know Tender's shortcuts yet. The game then starts with
the command it would have got from the panel, after the checks that protect the
user's data and settings (D4), but with no save sync and no playtime. Where a
panel does hold starts the launcher is told to press Play again, so this is no
way past the save sync (D1).

Nothing polls: the loop wakes this service when a launcher rings.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.start_request import (
    COULD_NOT_START,
    NOT_DOWNLOADED,
    PRESS_PLAY_AGAIN,
    UNKNOWN_GAME,
    source_off_sentence,
    start_refusal_sentence,
)
from lib.background_tasks import BackgroundTasks
from lib.conflict_rules import MIGRATION_MESSAGE, UPDATE_MESSAGE
from lib.errors import Refused

if TYPE_CHECKING:
    import logging

    from domain.start_command import PreparedStart
    from domain.start_request import StartRequest
    from services.protocols import (
        PanelStarts,
        SessionMigrationReader,
        ShortcutStarts,
        StartRequests,
        StartSourceReader,
        UpdateInProgressFn,
    )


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
    loop: asyncio.AbstractEventLoop
    logger: logging.Logger


class StartRequestsService:
    """Answers launchers, and takes the panel's word that it holds starts."""

    def __init__(self, *, config: StartRequestsServiceConfig) -> None:
        self._requests = config.requests
        self._panel_starts = config.panel_starts
        self._starts = config.starts
        self._start_source = config.start_source
        self._migration_reader = config.migration
        self._update_in_progress = config.update_in_progress
        self._loop = config.loop
        self._logger = config.logger
        self._rung = asyncio.Event()
        # The requests being answered, by name: a second launcher's ring finds the first still waiting.
        self._in_hand: set[str] = set()
        self._answers = BackgroundTasks(logger=config.logger)

    def panel_holds_starts(self) -> dict[str, bool]:
        """Take the panel's word that it holds starts, for as long as the connection of this call stands (D1)."""
        self._panel_starts.note_held()
        return {"success": True}

    async def run(self) -> None:
        """Answer launchers until cancelled, first the ones that asked before this backend was up."""
        requests = self._requests
        if requests is None:
            return
        bell = await self._loop.run_in_executor(None, requests.listen)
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

    def _ring(self, requests: StartRequests) -> None:
        requests.silence()
        self._rung.set()

    async def _take_waiting(self, requests: StartRequests) -> None:
        try:
            waiting = await self._loop.run_in_executor(None, requests.waiting)
        except OSError as exc:
            self._logger.warning(f"Could not read which starts launchers ask for: {exc}")
            return
        for request in waiting:
            if request.name not in self._in_hand:
                self._in_hand.add(request.name)
                self._answers.spawn(self._answer(requests, request), f"start request {request.name}")

    async def _answer(self, requests: StartRequests, request: StartRequest) -> None:
        try:
            sentence = await self._start(requests, request)
            if sentence is not None:
                self._logger.info(f"start without the panel: app_id={request.app_id} refused: {sentence}")
                await self._loop.run_in_executor(None, requests.answer_refusal, request, sentence)
        finally:
            self._in_hand.discard(request.name)

    async def _start(self, requests: StartRequests, request: StartRequest) -> str | None:
        """Start the game, or answer what the player reads instead."""

        async def hand_over(start: PreparedStart) -> None:
            # Asked again: the panel may have finished loading while the command was read.
            self._refuse_while_the_panel_holds_starts()
            if await self._loop.run_in_executor(None, requests.answer_start, request, start):
                self._logger.info(
                    f"start without the panel: app_id={start.app_id} started, with no save sync and no playtime"
                )
            else:
                self._logger.info(f"start without the panel: app_id={start.app_id}: the launcher no longer waits")

        try:
            self._refuse_while_the_panel_holds_starts()
            await self._refuse_to_protect_the_users_data()
            await self._starts.prepare_shortcut_start(request.app_id, hand_over)
        except _NotStarted as refusal:
            return str(refusal)
        except Refused as refusal:
            return _sentence(refusal)
        except Exception:
            self._logger.exception(f"start without the panel: app_id={request.app_id} failed")
            return COULD_NOT_START
        return None

    def _refuse_while_the_panel_holds_starts(self) -> None:
        if self._panel_starts.held():
            raise _NotStarted(PRESS_PLAY_AGAIN)

    async def _refuse_to_protect_the_users_data(self) -> None:
        """The launch check's own refusals (D4). RetroDECK's home is looked at afresh, as the panel does per start."""
        if self._update_in_progress():
            raise _NotStarted(UPDATE_MESSAGE)
        # A pending one is known without the refresh, which would count its files first.
        if not self._migration_reader.is_retrodeck_migration_pending():
            await self._migration_reader.refresh_state()
        if self._migration_reader.is_retrodeck_migration_pending():
            raise _NotStarted(MIGRATION_MESSAGE)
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
