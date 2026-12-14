"""What an endpoint answers while a conflict rule it names holds, and which rule answers first.

Six conditions refuse an endpoint before it does anything: an update being
installed (``blocked_by_update``), Tender's folder unreachable
(``folder_unreachable``), a pending RetroDECK migration
(``blocked_by_migration``), a library sync in flight (``sync_active``), a
removed-game cleanup holding its run claim (``prune_active``), and — for
``start_prune`` alone — another local-data operation still running or holding a
lease (``operation_active``). Where more than one applies, they are asked in the
order exclusive start, update, folder, migration, sync, prune active. The
firmware endpoints that write into Tender's firmware store or link into it, and
a download's start and resume, name the folder rule; ``FOLDER`` lists them.

Every test here but the eleven at the bottom drives ``harness.endpoints.<endpoint>``
with frontend-shaped arguments and reads the answer, so it holds wherever the
rules are enforced. Six of those eleven, the ``test_*_names_every_endpoint_*``
tests, read where each rule is declared instead, to keep each list from falling
behind an endpoint that gains or loses a rule: the ``hold("<endpoint>", …)`` or
``hold_start("<endpoint>", …)`` call at the entry of the use case it calls
(``tests/_conflict_rules.py``). Three more read the source the same way to keep
the update rule wherever the migration rule is — at every call site, and at
every direct migration check outside the rules — and nowhere else without it
but the sites ``UPDATE_ONLY`` pins, and one guards that read against finding
nothing. The last,
``test_every_endpoint_with_a_rule_has_its_arguments``, reads only the lists.
Outside this module, ``tests/test_endpoints.py``'s ``TestMigrationRuleCoverage``
reads the migration rule the same way.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from typing import Any

import pytest
from _conflict_rules import (
    call_sites_with_rule,
    endpoints_with_rule,
    functions_checking_migration,
    functions_checking_migration_without_update,
    labels_with_rule_only_where_the_other_is_not,
)

from domain.sync_state import SyncState

from ._harness import (
    hold_migration_pending,
    hold_prune_active,
    hold_sync_in_flight,
    hold_update_in_progress,
    release_prune_active,
)
from ._seed import seed_rom

_MIGRATION_MESSAGE = "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss."
_UPDATE_MESSAGE = "Tender is installing an update and will restart in a moment."

_PRUNE_PREVIEW_REQUEST = {"scope": "bulk", "rom_id": None, "preview_id": None, "offset": 0, "limit": 50}
_START_PRUNE_REQUEST = {
    "preview_id": "no-such-preview",
    "confirmed": True,
    "remove_rows": True,
    "remove_fully_vanished": True,
    "create_recovery_bundle": False,
    "installed_selection_id": None,
}
_SAVE_SYNC_SETTINGS = {
    "save_sync_enabled": True,
    "sync_before_launch": True,
    "sync_after_exit": True,
    "default_slot": "default",
    "autocleanup_limit": 10,
}
_APP_ID = 0x80000001

# The arguments of every endpoint with a rule, positional and typed the way
# ``frontend/src/api/backend.ts`` declares them.
_ARGS: dict[str, tuple[Any, ...]] = {
    "adopt_existing_rom": (41, "/roms/gba/rom-41", None),
    "apply_sgdb_game_id": (41, 7),
    "apply_steam_input_setting": (),
    "choose_artwork_slot_image": (41, "logo", 12),
    "choose_tender_place": (None,),
    "cleanup_orphaned_grid_images": ([], False),
    "clear_game_core": (41,),
    "clear_sync_cache": (),
    "confirm_slot_choice": (41, "default", False, None, False),
    "connect_with_credentials": ("https://server.example", "user", "pass", False),
    "connect_with_pairing_code": ("https://server.example", "code", False),
    "connect_with_token": ("https://server.example", "token", False),
    "copy_save_to_slot": (41, 7, "default"),
    "delete_bios_file": ("n64", "n64", "pifdata.bin"),
    "delete_local_saves": (41,),
    "delete_platform_bios": ("n64", "n64"),
    "delete_platform_saves": ("n64",),
    "delete_slot": (41, "default"),
    "download_all_firmware": ("n64", "n64", None),
    "download_platform_firmware_file": ("n64", "n64", "pifdata.bin"),
    "download_required_firmware": ("n64", "n64", None),
    "fetch_cover_base64": (41,),
    "finalize_game_session": (41,),
    "forget_download": (41,),
    "forget_tender_folder_records": ("/run/media/deck/SD/Tender",),
    "get_artwork_game": (41,),
    "get_artwork_slot_candidates": (41, "logo", 0),
    "get_artwork_slots": (41, _APP_ID),
    "get_bound_launch_options": (),
    "get_prune_preview": (_PRUNE_PREVIEW_REQUEST,),
    "prepare_game_start": (41,),
    "get_save_slots": (41,),
    "get_save_status": (41,),
    "get_sgdb_artwork_base64": (41, 0),
    "get_sgdb_resolution": (41,),
    "get_sgdb_slot_artwork": (41, _APP_ID, "grid"),
    "keep_artwork_current": (41,),
    "migrate_retrodeck_files": (None,),
    "pre_launch_sync": (41,),
    "reconcile_playtime": (41,),
    "reconcile_shortcuts": ([],),
    "record_session_start": (41,),
    "refresh_cover_artwork": (41,),
    "refresh_save_status": (41,),
    "refresh_sgdb_artwork": (41, 7),
    "remove_all_shortcuts": (),
    "remove_platform_shortcuts": ("n64",),
    "remove_rom": (41,),
    "replace_bios_file": ("n64", "n64", "/retrodeck/bios/pifdata.bin"),
    "report_removal_results": ([], None),
    "report_sgdb_slot_artwork": (41, "grid", "set", 7, 12, "ab"),
    "report_sync_removals": ([], []),
    "report_unit_results": ({}, "run", "unit", 0),
    "resolve_sync_conflict": (41, "Game.srm", 7, "keep_local"),
    "resume_download": (41,),
    "save_collection_sync": ("7", "standard", True),
    "save_collections_sync": (["7"], "standard", True),
    "save_custom_headers": ([],),
    "save_platform_sync": ("snes", True),
    "save_server_url": ("https://server.example", False),
    "save_shortcut_icon": (_APP_ID, 41),
    "saves_rollback_to_version": (41, "default", 7),
    "select_disc": (41, None),
    "set_all_platforms_sync": (True,),
    "set_artwork_slot_automatic": (41, "logo"),
    "set_game_core": (41, "core"),
    "set_system_core": ("n64", "n64", ""),
    "sign_out": (),
    "start_download": (41, False, None, None, False),
    "start_prune": (_START_PRUNE_REQUEST,),
    "start_sync": (),
    "switch_slot": (41, "default"),
    "switch_version": (_APP_ID, 41, False),
    "sync_all_saves": (),
    "sync_apply_delta": ("preview",),
    "sync_preview": (),
    "sync_rom_saves": (41,),
    "test_connection": (),
    "uninstall_all_roms": (),
    "update_bios_links": ("n64", "n64", None),
    "update_save_sync_settings": (_SAVE_SYNC_SETTINGS,),
    "use_recorded_tender_folder": ("/run/media/deck/SD/Tender",),
}

PRUNE_ACTIVE = (
    "adopt_existing_rom",
    "apply_sgdb_game_id",
    "apply_steam_input_setting",
    "choose_artwork_slot_image",
    "choose_tender_place",
    "cleanup_orphaned_grid_images",
    "clear_game_core",
    "clear_sync_cache",
    "confirm_slot_choice",
    "connect_with_credentials",
    "connect_with_pairing_code",
    "connect_with_token",
    "copy_save_to_slot",
    "delete_local_saves",
    "delete_platform_saves",
    "delete_slot",
    "fetch_cover_base64",
    "finalize_game_session",
    "forget_download",
    "forget_tender_folder_records",
    "get_artwork_game",
    "get_artwork_slot_candidates",
    "get_artwork_slots",
    "get_bound_launch_options",
    "get_save_slots",
    "get_save_status",
    "get_sgdb_artwork_base64",
    "get_sgdb_resolution",
    "get_sgdb_slot_artwork",
    "keep_artwork_current",
    "migrate_retrodeck_files",
    "pre_launch_sync",
    "prepare_game_start",
    "reconcile_playtime",
    "reconcile_shortcuts",
    "record_session_start",
    "refresh_cover_artwork",
    "refresh_save_status",
    "refresh_sgdb_artwork",
    "remove_all_shortcuts",
    "remove_platform_shortcuts",
    "remove_rom",
    "report_removal_results",
    "report_sgdb_slot_artwork",
    "report_sync_removals",
    "report_unit_results",
    "resolve_sync_conflict",
    "resume_download",
    "save_custom_headers",
    "save_server_url",
    "save_shortcut_icon",
    "saves_rollback_to_version",
    "select_disc",
    "set_artwork_slot_automatic",
    "set_game_core",
    "set_system_core",
    "sign_out",
    "start_download",
    "start_sync",
    "switch_slot",
    "switch_version",
    "sync_all_saves",
    "sync_apply_delta",
    "sync_preview",
    "sync_rom_saves",
    "test_connection",
    "uninstall_all_roms",
    "use_recorded_tender_folder",
)

MIGRATION = (
    "adopt_existing_rom",
    "cleanup_orphaned_grid_images",
    "clear_game_core",
    "clear_sync_cache",
    "confirm_slot_choice",
    "copy_save_to_slot",
    "delete_bios_file",
    "delete_local_saves",
    "delete_platform_bios",
    "delete_platform_saves",
    "delete_slot",
    "download_all_firmware",
    "download_platform_firmware_file",
    "download_required_firmware",
    "forget_download",
    "forget_tender_folder_records",
    "get_prune_preview",
    "pre_launch_sync",
    "refresh_cover_artwork",
    "remove_all_shortcuts",
    "remove_platform_shortcuts",
    "remove_rom",
    "replace_bios_file",
    "resolve_sync_conflict",
    "resume_download",
    "save_collection_sync",
    "save_collections_sync",
    "save_platform_sync",
    "saves_rollback_to_version",
    "select_disc",
    "set_all_platforms_sync",
    "set_artwork_slot_automatic",
    "set_game_core",
    "set_system_core",
    "start_download",
    "start_prune",
    "start_sync",
    "switch_slot",
    "switch_version",
    "sync_all_saves",
    "sync_apply_delta",
    "sync_preview",
    "sync_rom_saves",
    "uninstall_all_roms",
    "update_bios_links",
    "update_save_sync_settings",
)

SYNC_ACTIVE = (
    "cleanup_orphaned_grid_images",
    "get_prune_preview",
    "remove_all_shortcuts",
    "remove_platform_shortcuts",
    "start_prune",
    "uninstall_all_roms",
)

EXCLUSIVE_START = ("start_prune",)

FOLDER = (
    "delete_bios_file",
    "delete_platform_bios",
    "download_all_firmware",
    "download_platform_firmware_file",
    "download_required_firmware",
    "replace_bios_file",
    "resume_download",
    "start_download",
    "update_bios_links",
)

# Refused while an update is being installed, beside every endpoint a pending
# migration refuses: work that would start after the press. The migration
# itself does not name the migration rule, and moving files is new work.
UPDATE_ONLY = ("migrate_retrodeck_files",)

UPDATE = (*MIGRATION, *UPDATE_ONLY)

_IN_FLIGHT = [SyncState.RUNNING, SyncState.CANCELLING]


async def _call(harness, endpoint: str) -> dict[str, Any]:
    return await getattr(harness.endpoints, endpoint)(*_ARGS[endpoint])


def _assert_refused(result: dict[str, Any], reason: str) -> None:
    assert result["success"] is False
    assert result["reason"] == reason
    assert isinstance(result["message"], str)
    assert result["message"]


def _assert_migration_refusal(result: dict[str, Any]) -> None:
    assert result["success"] is False
    assert result["reason"] == "blocked_by_migration"
    assert result["message"] == _MIGRATION_MESSAGE
    assert "blocked_by_migration" not in result


# The keys a save-sync endpoint's refusal carries beside the shape.
_SYNC_KEYS: dict[str, dict[str, int]] = {
    "pre_launch_sync": {"synced": 0},
    "sync_rom_saves": {"synced": 0},
    "sync_all_saves": {"synced": 0, "conflicts": 0},
}


def _assert_update_refusal(result: dict[str, Any], endpoint: str) -> None:
    assert result == {
        "success": False,
        "reason": "blocked_by_update",
        "message": _UPDATE_MESSAGE,
        **_SYNC_KEYS.get(endpoint, {}),
    }


async def _until_entered(entered: asyncio.Event, running: asyncio.Task[Any]) -> None:
    """Wait for ``entered``, failing fast when ``running`` ends or stalls before it is set."""
    waiting = asyncio.create_task(entered.wait())
    await asyncio.wait({waiting, running}, timeout=10, return_when=asyncio.FIRST_COMPLETED)
    waiting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await waiting
    if entered.is_set():
        return
    if running.done():
        pytest.fail(f"the endpoint answered before it reached the held call: {running.result()!r}")
    running.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await running
    pytest.fail("the endpoint neither reached the held call nor answered within 10 s")


# ── The four refusals ────────────────────────────────────────────────────────


@pytest.mark.parametrize("endpoint", PRUNE_ACTIVE)
async def test_a_held_cleanup_refuses_the_endpoint(harness, endpoint):
    hold_prune_active(harness)

    _assert_refused(await _call(harness, endpoint), "prune_active")

    # The refusal registered nothing: once the cleanup lets go, the exclusive
    # start finds no conflicting operation.
    release_prune_active(harness)
    assert (await harness.endpoints.start_prune(_START_PRUNE_REQUEST))["reason"] == "stale_preview"


@pytest.mark.parametrize("endpoint", UPDATE)
async def test_an_update_in_progress_refuses_the_endpoint(harness, endpoint):
    hold_update_in_progress(harness)

    _assert_update_refusal(await _call(harness, endpoint), endpoint)


@pytest.mark.parametrize("endpoint", MIGRATION)
async def test_a_pending_migration_refuses_the_endpoint(harness, endpoint):
    hold_migration_pending(harness)

    _assert_migration_refusal(await _call(harness, endpoint))


@pytest.mark.parametrize("state", _IN_FLIGHT)
@pytest.mark.parametrize("endpoint", SYNC_ACTIVE)
async def test_a_sync_in_flight_refuses_the_endpoint(harness, endpoint, state):
    hold_sync_in_flight(harness, state)

    _assert_refused(await _call(harness, endpoint), "sync_active")


async def test_the_migration_refusal_is_the_canonical_failure_shape(harness):
    hold_migration_pending(harness)

    assert await harness.endpoints.save_platform_sync(*_ARGS["save_platform_sync"]) == {
        "success": False,
        "reason": "blocked_by_migration",
        "message": _MIGRATION_MESSAGE,
    }


async def test_start_prune_is_refused_while_a_lease_is_held_and_no_longer_once_it_is_released(harness):
    seed_rom(harness, 41)
    removed = await harness.endpoints.remove_all_shortcuts()
    token = removed["prune_lease_token"]

    _assert_refused(await harness.endpoints.start_prune(_START_PRUNE_REQUEST), "operation_active")

    await harness.endpoints.release_prune_conflict_lease(token)
    assert (await harness.endpoints.start_prune(_START_PRUNE_REQUEST))["reason"] == "stale_preview"


async def test_start_prune_is_refused_while_a_conflicting_endpoint_is_running(harness, monkeypatch):
    harness.settings["romm_url"] = "https://server.example"
    harness.settings["romm_api_token"] = "token"
    entered = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    answer_heartbeat = harness.romm.heartbeat

    def held_heartbeat():
        loop.call_soon_threadsafe(entered.set)
        release.wait(timeout=10)
        return answer_heartbeat()

    monkeypatch.setattr(harness.romm, "heartbeat", held_heartbeat)
    running = asyncio.create_task(harness.endpoints.test_connection())
    await _until_entered(entered, running)

    try:
        _assert_refused(await harness.endpoints.start_prune(_START_PRUNE_REQUEST), "operation_active")
    finally:
        release.set()
        await running

    assert (await harness.endpoints.start_prune(_START_PRUNE_REQUEST))["reason"] == "stale_preview"


# ── Which condition answers first ────────────────────────────────────────────


@pytest.mark.parametrize("endpoint", UPDATE)
async def test_an_update_in_progress_answers_before_every_other_condition(harness, endpoint):
    hold_update_in_progress(harness)
    hold_migration_pending(harness)
    hold_sync_in_flight(harness)
    hold_prune_active(harness)

    _assert_update_refusal(await _call(harness, endpoint), endpoint)


@pytest.mark.parametrize("endpoint", sorted(set(MIGRATION) & set(PRUNE_ACTIVE)))
async def test_a_pending_migration_answers_before_a_held_cleanup(harness, endpoint):
    hold_migration_pending(harness)
    hold_prune_active(harness)

    _assert_migration_refusal(await _call(harness, endpoint))
    # Nothing the refused call registered stays behind: once the cleanup lets
    # go, the exclusive start, asked first, finds no conflicting operation and
    # the migration answers.
    release_prune_active(harness)
    _assert_migration_refusal(await harness.endpoints.start_prune(_START_PRUNE_REQUEST))


@pytest.mark.parametrize("endpoint", sorted(set(MIGRATION) & set(SYNC_ACTIVE)))
async def test_a_pending_migration_answers_before_a_sync_in_flight(harness, endpoint):
    hold_migration_pending(harness)
    hold_sync_in_flight(harness)

    _assert_migration_refusal(await _call(harness, endpoint))


@pytest.mark.parametrize("endpoint", sorted(set(SYNC_ACTIVE) & set(PRUNE_ACTIVE)))
async def test_a_sync_in_flight_answers_before_a_held_cleanup(harness, endpoint):
    hold_sync_in_flight(harness)
    hold_prune_active(harness)

    _assert_refused(await _call(harness, endpoint), "sync_active")


@pytest.mark.parametrize("endpoint", sorted(set(MIGRATION) & set(SYNC_ACTIVE) & set(PRUNE_ACTIVE)))
async def test_a_pending_migration_answers_before_both_other_conditions(harness, endpoint):
    hold_migration_pending(harness)
    hold_sync_in_flight(harness)
    hold_prune_active(harness)

    _assert_migration_refusal(await _call(harness, endpoint))


async def test_a_held_lease_answers_start_prune_before_a_pending_migration(harness):
    seed_rom(harness, 41)
    assert (await harness.endpoints.remove_all_shortcuts())["prune_lease_token"]
    hold_migration_pending(harness)

    _assert_refused(await harness.endpoints.start_prune(_START_PRUNE_REQUEST), "operation_active")


async def test_a_held_lease_answers_start_prune_before_a_sync_in_flight(harness):
    seed_rom(harness, 41)
    assert (await harness.endpoints.remove_all_shortcuts())["prune_lease_token"]
    hold_sync_in_flight(harness)

    _assert_refused(await harness.endpoints.start_prune(_START_PRUNE_REQUEST), "operation_active")


async def test_start_prune_refused_for_a_pending_migration_leaves_no_cleanup_claim_behind(harness):
    hold_migration_pending(harness)

    _assert_migration_refusal(await harness.endpoints.start_prune(_START_PRUNE_REQUEST))

    assert (await harness.endpoints.test_connection())["reason"] == "config_error"


async def test_start_prune_refused_for_a_sync_in_flight_leaves_no_cleanup_claim_behind(harness):
    hold_sync_in_flight(harness)

    _assert_refused(await harness.endpoints.start_prune(_START_PRUNE_REQUEST), "sync_active")

    assert (await harness.endpoints.test_connection())["reason"] == "config_error"


# ── The lists above against the rules they stand for ─────────────────────────


def test_the_prune_active_matrix_names_every_endpoint_with_the_rule():
    """Holds ``PRUNE_ACTIVE`` equal to the endpoints whose use case's ``hold`` names the prune rule.

    Reads where the rule is declared, not behaviour.
    """
    assert set(PRUNE_ACTIVE) == endpoints_with_rule("prune")


def test_the_migration_matrix_names_every_endpoint_with_the_rule():
    """Holds ``MIGRATION`` equal to the endpoints whose use case's ``hold`` or ``hold_start`` names the migration rule.

    Reads where the rule is declared, not behaviour.
    """
    assert set(MIGRATION) == endpoints_with_rule("migration")


def test_the_update_matrix_names_every_endpoint_with_the_rule():
    """Holds ``UPDATE`` equal to the endpoints whose use case's ``hold`` or ``hold_start`` names the update rule.

    Reads where the rule is declared, not behaviour.
    """
    assert set(UPDATE) == endpoints_with_rule("update")


def test_every_call_site_naming_the_migration_rule_names_the_update_rule():
    """Holds every ``hold`` and ``hold_start`` call that names the migration rule to name the update rule too.

    Finer than the matrices: a use case with two calls under one label, only
    one of them naming the update rule, passes the label equality and fails
    here.
    """
    assert call_sites_with_rule("migration") <= call_sites_with_rule("update")


def test_the_update_rule_stands_without_the_migration_rule_only_where_pinned():
    assert labels_with_rule_only_where_the_other_is_not("update", "migration") == set(UPDATE_ONLY)


def test_every_direct_migration_check_is_answered_by_the_update_rule_too():
    """The save engine's backstops and the post-exit sync ask the migration outside the rules; each asks both."""
    assert functions_checking_migration_without_update() == set()


def test_the_read_behind_the_direct_check_sees_the_checks_it_is_about():
    """Guards the equality above: a read that found no direct migration check at all would pass it vacuously."""
    assert functions_checking_migration() >= {
        "pre_launch_sync",
        "post_exit_sync",
        "follow_save_directory",
        "_build_sync_result",
    }


def test_the_folder_matrix_names_every_endpoint_with_the_rule():
    """Holds ``FOLDER`` equal to the endpoints whose use case's ``hold`` or ``hold_start`` names the folder rule.

    Reads where the rule is declared, not behaviour.
    """
    assert set(FOLDER) == endpoints_with_rule("folder")


def test_the_sync_active_matrix_names_every_endpoint_with_the_rule():
    """Holds ``SYNC_ACTIVE`` equal to the endpoints whose use case's ``hold`` or ``hold_start`` names the sync rule.

    Reads where the rule is declared, not behaviour.
    """
    assert set(SYNC_ACTIVE) == endpoints_with_rule("sync")


def test_the_exclusive_start_names_every_endpoint_that_takes_it():
    """Holds ``EXCLUSIVE_START`` equal to the endpoints whose use case checks its rules through ``hold_start``.

    Reads where the rule is declared, not behaviour.
    """
    assert set(EXCLUSIVE_START) == endpoints_with_rule("exclusive_start")


def test_every_endpoint_with_a_rule_has_its_arguments():
    assert set(_ARGS) == set(PRUNE_ACTIVE) | set(MIGRATION) | set(SYNC_ACTIVE) | set(EXCLUSIVE_START) | set(FOLDER)
