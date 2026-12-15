from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from lib.background_tasks import BackgroundTasks
from lib.conflict_rules import ConflictRuleSet
from lib.errors import Refused
from lib.prune_conflicts import PruneConflicts

# A refusal as ``_said`` reads it: reason, message and details.
_UPDATE_REFUSAL = ("blocked_by_update", "Tender is installing an update and will restart in a moment.", {})
_MIGRATION_REFUSAL = (
    "blocked_by_migration",
    "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss.",
    {},
)
_FOLDER_MESSAGE = "Tender's folder at /run/media/deck/SD/Tender cannot be reached: the drive is not connected."
_FOLDER_REFUSAL = (
    "folder_unreachable",
    _FOLDER_MESSAGE,
    {"folder": "/run/media/deck/SD/Tender", "state": "drive_not_mounted"},
)
_SYNC_REFUSAL = ("sync_active", "A library sync is in progress — wait for it to finish or cancel it first.", {})
_PRUNE_REFUSAL = (
    "prune_active",
    "A removed-game cleanup is in progress; wait for it to finish before changing local game data.",
    {},
)


class _RecordingLogger:
    def __init__(self) -> None:
        self.info_lines: list[str] = []

    def info(self, message: str) -> None:
        self.info_lines.append(message)


class _Condition:
    """A condition a rule reads, counting how often it was asked."""

    def __init__(self, *, holds: bool = False) -> None:
        self.holds = holds
        self.asked = 0

    def __call__(self) -> bool:
        self.asked += 1
        return self.holds


class _FolderCondition:
    """The folder rule's reading: a fresh refusal while the folder is unreachable, counting how often it was asked."""

    def __init__(self, *, holds: bool = False) -> None:
        self.holds = holds
        self.asked = 0

    def __call__(self) -> Refused | None:
        self.asked += 1
        if not self.holds:
            return None
        return Refused(
            "folder_unreachable", _FOLDER_MESSAGE, folder="/run/media/deck/SD/Tender", state="drive_not_mounted"
        )


class _Rules:
    def __init__(
        self,
        *,
        update: bool = False,
        folder: bool = False,
        migration: bool = False,
        sync: bool = False,
        cleanup: bool = False,
    ) -> None:
        self.logger = _RecordingLogger()
        self.conflicts = PruneConflicts(
            logger=self.logger,
            log_debug=lambda _msg: None,
            release_tasks=BackgroundTasks(logger=logging.getLogger("test-prune-conflicts")),
        )
        if cleanup:
            self.conflicts.register_run("held-run")
        self.update = _Condition(holds=update)
        self.folder = _FolderCondition(holds=folder)
        self.migration = _Condition(holds=migration)
        self.sync = _Condition(holds=sync)
        self.rules = ConflictRuleSet(
            prune_conflicts=self.conflicts,
            update_in_progress=self.update,
            folder_rule_refusal=self.folder,
            migration_pending=self.migration,
            sync_in_flight=self.sync,
        )


async def _refusal(rules: ConflictRuleSet, **named: Any) -> Refused | None:
    """What ``hold`` raises for *named*, or ``None`` when it ran the block; a refused block never runs."""
    ran = False
    try:
        async with rules.hold("the_endpoint", **named):
            ran = True
    except Refused as refused:
        assert ran is False
        return refused
    assert ran is True
    return None


def _said(refused: Refused | None) -> tuple[str, str, dict[str, Any]] | None:
    """*refused* as reason, message and details; a conflict refusal is a plain ``Refused``, never a named one."""
    if refused is None:
        return None
    assert type(refused) is Refused
    return (refused.reason, refused.message, refused.details)


# ── Each rule on its own ─────────────────────────────────────────────────────


async def test_an_update_in_progress_refuses_a_use_case_that_names_the_update_rule():
    assert _said(await _refusal(_Rules(update=True).rules, update=True)) == _UPDATE_REFUSAL


async def test_an_update_in_progress_does_not_refuse_a_use_case_that_names_only_the_migration_rule():
    rules = _Rules(update=True)

    assert await _refusal(rules.rules, migration=True) is None
    assert rules.update.asked == 0


async def test_an_unreachable_folder_refuses_a_use_case_that_names_the_folder_rule():
    assert _said(await _refusal(_Rules(folder=True).rules, folder=True)) == _FOLDER_REFUSAL


async def test_an_unreachable_folder_does_not_refuse_a_use_case_that_does_not_name_the_folder_rule():
    rules = _Rules(folder=True)

    assert await _refusal(rules.rules, update=True, migration=True, sync=True, prune=True) is None
    assert rules.folder.asked == 0


async def test_a_pending_migration_refuses_a_use_case_that_names_the_migration_rule():
    assert _said(await _refusal(_Rules(migration=True).rules, migration=True)) == _MIGRATION_REFUSAL


async def test_a_sync_in_flight_refuses_a_use_case_that_names_the_sync_rule():
    assert _said(await _refusal(_Rules(sync=True).rules, sync=True)) == _SYNC_REFUSAL


async def test_a_running_cleanup_refuses_a_use_case_that_names_the_prune_rule():
    assert _said(await _refusal(_Rules(cleanup=True).rules, prune=True)) == _PRUNE_REFUSAL


async def test_no_condition_holding_lets_the_block_run():
    assert await _refusal(_Rules().rules, update=True, folder=True, migration=True, sync=True, prune=True) is None


async def test_a_condition_the_use_case_does_not_name_is_never_asked():
    rules = _Rules(update=True, folder=True, migration=True, sync=True, cleanup=True)

    assert await _refusal(rules.rules) is None

    assert rules.update.asked == 0
    assert rules.folder.asked == 0
    assert rules.migration.asked == 0
    assert rules.sync.asked == 0
    assert rules.conflicts.conflicting_operations == 0


async def test_each_refusal_is_a_fresh_exception():
    rules = _Rules(migration=True).rules

    first = await _refusal(rules, migration=True)
    second = await _refusal(rules, migration=True)

    assert first is not None
    assert second is not first
    assert _said(second) == _MIGRATION_REFUSAL


# ── The order they are asked in ──────────────────────────────────────────────


async def test_an_update_in_progress_answers_before_every_other_rule():
    rules = _Rules(update=True, folder=True, migration=True, sync=True, cleanup=True)

    refusal = await _refusal(rules.rules, update=True, folder=True, migration=True, sync=True, prune=True)

    assert _said(refusal) == _UPDATE_REFUSAL
    assert rules.folder.asked == 0
    assert rules.migration.asked == 0
    assert rules.sync.asked == 0


async def test_an_unreachable_folder_answers_before_a_migration_a_sync_and_a_running_cleanup():
    rules = _Rules(folder=True, migration=True, sync=True, cleanup=True)

    refusal = await _refusal(rules.rules, update=True, folder=True, migration=True, sync=True, prune=True)

    assert _said(refusal) == _FOLDER_REFUSAL
    assert rules.migration.asked == 0
    assert rules.sync.asked == 0
    assert rules.conflicts.conflicting_operations == 0


async def test_a_pending_migration_answers_before_a_sync_in_flight_and_a_running_cleanup():
    rules = _Rules(migration=True, sync=True, cleanup=True)

    assert _said(await _refusal(rules.rules, migration=True, sync=True, prune=True)) == _MIGRATION_REFUSAL
    assert rules.sync.asked == 0


async def test_a_sync_in_flight_answers_before_a_running_cleanup():
    rules = _Rules(sync=True, cleanup=True)

    assert _said(await _refusal(rules.rules, migration=True, sync=True, prune=True)) == _SYNC_REFUSAL


# ── What a call holds, and for how long ──────────────────────────────────────


@pytest.mark.parametrize(
    ("condition", "named"),
    [
        ({"update": True}, {"update": True, "prune": True}),
        ({"folder": True}, {"folder": True, "prune": True}),
        ({"migration": True}, {"migration": True, "prune": True}),
        ({"sync": True}, {"sync": True, "prune": True}),
        ({"cleanup": True}, {"prune": True}),
    ],
)
async def test_a_refused_call_registers_nothing(condition, named):
    rules = _Rules(**condition)

    assert await _refusal(rules.rules, **named) is not None

    assert rules.conflicts.conflicting_operations == 0


async def test_the_prune_rule_holds_an_operation_named_after_the_endpoint_for_the_whole_block():
    rules = _Rules()

    async with rules.rules.hold("the_endpoint", prune=True):
        assert rules.conflicts.conflicting_operations == 1
        assert await rules.conflicts.reserve_start("start_prune") is not None
        assert "the_endpoint (operation" in rules.logger.info_lines[-1]

    assert rules.conflicts.conflicting_operations == 0


async def test_an_update_pressed_while_the_operation_waited_to_register_refuses_the_block():
    """The first ask passed; the press came while the registration waited for the prune conflicts' lock."""
    rules = _Rules()
    await rules.conflicts._lock.acquire()
    waiting = asyncio.ensure_future(_refusal(rules.rules, update=True, prune=True))
    await asyncio.sleep(0)
    assert rules.update.asked == 1
    rules.update.holds = True
    rules.conflicts._lock.release()

    assert _said(await waiting) == _UPDATE_REFUSAL
    assert rules.conflicts.conflicting_operations == 0


async def test_a_folder_that_became_unusable_while_the_operation_waited_to_register_refuses_the_block():
    """The first ask passed; the place changed while the registration waited for the prune conflicts' lock."""
    rules = _Rules()
    await rules.conflicts._lock.acquire()
    waiting = asyncio.ensure_future(_refusal(rules.rules, folder=True, prune=True))
    await asyncio.sleep(0)
    assert rules.folder.asked == 1
    rules.folder.holds = True
    rules.conflicts._lock.release()

    assert _said(await waiting) == _FOLDER_REFUSAL
    assert rules.conflicts.conflicting_operations == 0


async def _raise_inside_a_prune_block(rules: _Rules) -> None:
    async with rules.rules.hold("the_endpoint", prune=True):
        raise RuntimeError("boom")


async def test_the_operation_is_released_when_the_block_raises():
    rules = _Rules()

    with pytest.raises(RuntimeError, match="boom"):
        await _raise_inside_a_prune_block(rules)

    assert rules.conflicts.conflicting_operations == 0


async def test_a_block_without_the_prune_rule_holds_nothing():
    rules = _Rules()

    async with rules.rules.hold("the_endpoint", migration=True, sync=True):
        assert rules.conflicts.conflicting_operations == 0


async def test_hold_until_done_holds_an_operation_until_the_detached_task_ends():
    rules = _Rules()
    release = asyncio.Event()
    task = asyncio.create_task(release.wait())

    await rules.rules.hold_until_done(task, "the_endpoint")
    assert rules.conflicts.conflicting_operations == 1

    release.set()
    await task
    await asyncio.gather(*rules.conflicts._release_tasks)
    assert rules.conflicts.conflicting_operations == 0


async def test_a_lease_holds_off_a_cleanup_until_it_is_released_by_its_token():
    rules = _Rules()

    token = await rules.rules.acquire_lease("shortcut_removal")

    assert token.startswith("shortcut_removal:")
    assert await rules.conflicts.reserve_start("start_prune") is not None
    await rules.rules.release_lease(token)
    assert rules.conflicts.conflicting_operations == 0
    assert await rules.conflicts.reserve_start("start_prune") is None


async def test_a_lease_checks_no_rule():
    """The lease is taken inside the call's own ``hold``, which has already answered."""
    rules = _Rules(migration=True, sync=True, cleanup=True)

    await rules.rules.acquire_lease("shortcut_removal")

    assert rules.conflicts.conflicting_operations == 1
    assert rules.migration.asked == 0
    assert rules.sync.asked == 0


# ── An event under a lease ───────────────────────────────────────────────────


class _Emit:
    """The emit a use case passes: records the token it was handed and answers whether anybody heard."""

    def __init__(self, *, heard: bool = True, raises: BaseException | None = None) -> None:
        self.heard = heard
        self.raises = raises
        self.tokens: list[str] = []

    async def __call__(self, token: str) -> bool:
        self.tokens.append(token)
        if self.raises is not None:
            raise self.raises
        return self.heard


async def test_an_event_somebody_heard_keeps_the_lease_its_token_names():
    rules = _Rules()
    emit = _Emit()

    assert await rules.rules.emit_under_lease("download_complete", emit) is True

    (token,) = emit.tokens
    assert token.startswith("download_complete:")
    assert rules.conflicts.conflicting_operations == 1
    await rules.rules.release_lease(token)
    assert rules.conflicts.conflicting_operations == 0


async def test_waiting_for_an_events_lease_ends_once_the_frontend_gives_it_back():
    rules = _Rules()
    emit = _Emit()
    await rules.rules.emit_under_lease("download_complete", emit)
    (token,) = emit.tokens
    waiting = asyncio.create_task(rules.rules.wait_for_lease_end(token))
    await asyncio.sleep(0)
    assert not waiting.done()

    await rules.rules.release_lease(token)

    await asyncio.wait_for(waiting, timeout=5)


async def test_an_event_nobody_heard_gives_its_lease_back():
    rules = _Rules()

    assert await rules.rules.emit_under_lease("download_complete", _Emit(heard=False)) is False

    assert rules.conflicts.conflicting_operations == 0


async def test_an_event_whose_emit_raises_gives_its_lease_back():
    rules = _Rules()
    emit = _Emit(raises=RuntimeError("transport rejected event"))

    with pytest.raises(RuntimeError, match="transport rejected event"):
        await rules.rules.emit_under_lease("download_complete", emit)

    assert rules.conflicts.conflicting_operations == 0


async def test_an_event_under_a_lease_checks_no_rule():
    """The emit happens while something else still refuses a cleanup's start."""
    rules = _Rules(migration=True, sync=True, cleanup=True)

    await rules.rules.emit_under_lease("download_complete", _Emit())

    assert rules.conflicts.conflicting_operations == 1
    assert rules.migration.asked == 0
    assert rules.sync.asked == 0


# ── A cleanup's exclusive start ──────────────────────────────────────────────


async def _start_refusal(rules: ConflictRuleSet, **named: bool) -> Refused | None:
    """What ``hold_start`` raises for *named*, or ``None`` when it ran the block; a refused block never runs."""
    ran = False
    try:
        async with rules.hold_start("start_prune", **named):
            ran = True
    except Refused as refused:
        assert ran is False
        return refused
    assert ran is True
    return None


async def test_a_held_operation_refuses_the_start_naming_its_holder():
    rules = _Rules()
    await rules.rules.acquire_lease("launch_reconfirm")

    refusal = await _start_refusal(rules.rules, migration=True, sync=True)

    assert _said(refusal) == (
        "operation_active",
        (
            "Another local-data operation is in progress (preparing a game's start); wait for it to "
            "finish before starting cleanup."
        ),
        {},
    )
    assert rules.conflicts.cleanup_running is False


async def test_a_shortcut_icon_hand_over_refuses_the_start_naming_it():
    rules = _Rules()
    await rules.rules.acquire_lease("shortcut_artwork")

    refusal = await _start_refusal(rules.rules, migration=True, sync=True)

    assert _said(refusal) == (
        "operation_active",
        (
            "Another local-data operation is in progress (setting shortcut artwork); wait for it to finish before "
            "starting cleanup."
        ),
        {},
    )


async def test_the_reservation_is_asked_before_the_migration_and_the_sync_rule():
    rules = _Rules(migration=True, sync=True)
    await rules.rules.acquire_lease("launch_reconfirm")

    refusal = await _start_refusal(rules.rules, migration=True, sync=True)

    assert refusal is not None
    assert refusal.reason == "operation_active"
    assert rules.migration.asked == 0
    assert rules.sync.asked == 0


async def test_the_rules_are_asked_while_the_reservation_is_held():
    """Nothing can start between the sync rule's answer and the reservation: the reservation came first."""
    rules = _Rules()
    seen: list[bool] = []

    def sync_in_flight() -> bool:
        seen.append(rules.conflicts.cleanup_running)
        return False

    rules.rules = ConflictRuleSet(
        prune_conflicts=rules.conflicts,
        update_in_progress=rules.update,
        folder_rule_refusal=rules.folder,
        migration_pending=rules.migration,
        sync_in_flight=sync_in_flight,
    )

    assert await _start_refusal(rules.rules, sync=True) is None

    assert seen == [True]


async def test_an_update_in_progress_answers_the_start_before_a_pending_migration():
    rules = _Rules(update=True, migration=True)

    assert _said(await _start_refusal(rules.rules, update=True, migration=True, sync=True)) == _UPDATE_REFUSAL
    assert rules.migration.asked == 0


async def test_an_unreachable_folder_answers_the_start_after_an_update_and_before_a_pending_migration():
    rules = _Rules(folder=True, migration=True)

    assert _said(await _start_refusal(rules.rules, update=True, folder=True, migration=True)) == _FOLDER_REFUSAL
    assert rules.update.asked == 1
    assert rules.migration.asked == 0


async def test_a_pending_migration_answers_the_start_before_a_sync_in_flight():
    rules = _Rules(migration=True, sync=True)

    assert _said(await _start_refusal(rules.rules, migration=True, sync=True)) == _MIGRATION_REFUSAL
    assert rules.sync.asked == 0


async def test_a_sync_in_flight_refuses_the_start():
    assert _said(await _start_refusal(_Rules(sync=True).rules, migration=True, sync=True)) == _SYNC_REFUSAL


@pytest.mark.parametrize("condition", [{"update": True}, {"folder": True}, {"migration": True}, {"sync": True}])
async def test_a_refused_start_gives_its_reservation_back_before_it_raises(condition):
    rules = _Rules(**condition)

    with pytest.raises(Refused):
        async with rules.rules.hold_start("start_prune", update=True, folder=True, migration=True, sync=True):
            pass

    assert rules.conflicts.cleanup_running is False
    assert await _refusal(rules.rules, prune=True) is None


async def test_the_start_holds_its_reservation_for_the_whole_block():
    rules = _Rules()

    async with rules.rules.hold_start("start_prune", migration=True, sync=True):
        assert rules.conflicts.cleanup_running is True
        assert _said(await _refusal(rules.rules, prune=True)) == _PRUNE_REFUSAL

    assert rules.conflicts.cleanup_running is False


async def _raise_inside_a_start_block(rules: _Rules) -> None:
    async with rules.rules.hold_start("start_prune"):
        raise RuntimeError("boom")


async def test_the_reservation_is_given_back_when_the_block_raises():
    rules = _Rules()

    with pytest.raises(RuntimeError, match="boom"):
        await _raise_inside_a_start_block(rules)

    assert rules.conflicts.cleanup_running is False


async def test_a_rule_that_raises_gives_the_reservation_back():
    rules = _Rules()

    def migration_pending() -> bool:
        raise RuntimeError("database locked")

    rules.rules = ConflictRuleSet(
        prune_conflicts=rules.conflicts,
        update_in_progress=rules.update,
        folder_rule_refusal=rules.folder,
        migration_pending=migration_pending,
        sync_in_flight=rules.sync,
    )

    with pytest.raises(RuntimeError, match="database locked"):
        await _start_refusal(rules.rules, migration=True)

    assert rules.conflicts.cleanup_running is False


async def test_a_run_claim_does_not_refuse_the_start():
    """The prune service refuses a second start itself."""
    assert await _start_refusal(_Rules(cleanup=True).rules, migration=True, sync=True) is None


# ── Leases the frontend renews and disowns ───────────────────────────────────


async def test_a_live_lease_renews_and_an_unknown_one_does_not():
    rules = _Rules()
    token = await rules.rules.acquire_lease("sgdb_artwork")

    assert await rules.rules.renew_lease(token) is True
    await rules.rules.release_lease(token)
    assert await rules.rules.renew_lease(token) is False


async def test_disowning_drops_every_lease_and_counts_them():
    rules = _Rules()
    await rules.rules.acquire_lease("sgdb_artwork")
    await rules.rules.acquire_lease("installed_reconcile")

    assert await rules.rules.release_orphaned_leases() == 2
    assert rules.conflicts.conflicting_operations == 0
