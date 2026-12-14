"""Wire-level contracts for explicit vanished-ROM cleanup."""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from _vendor.atlas.installations import RetroDeck

from domain.platform_sync_state import PlatformSyncState
from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from domain.rom_save_sync_state import FileSyncState, RomSaveSyncState
from domain.sync_state import SyncState
from domain.version_metadata import VersionMetadata
from lib.errors import RommNotFoundError

from ._harness import hold_sync_in_flight
from ._seed import seed_es_systems

# Every adoption and removal here acts in RetroDECK's folders; a download lands in the library.
pytestmark = pytest.mark.usefixtures("seeded_retrodeck")

CONTROL_ROM_ID = 900041


def _seed_bulk_candidate(harness, rom_id: int = 41, *, control: bool = True) -> None:
    rom = Rom.synced(
        rom_id=rom_id,
        platform_slug="gba",
        platform_fs_slug="gba",
        name="Removed Game",
        fs_name="Removed Game.gba",
        shortcut_app_id=None,
        synced_at="2026-01-01T00:00:00",
    )
    rom.record_fetch_generation("older-fetch")
    control_rom = Rom.synced(
        rom_id=CONTROL_ROM_ID,
        platform_slug="snes",
        platform_fs_slug="snes",
        name="Kept Game",
        fs_name="Kept Game.sfc",
        shortcut_app_id=None,
        synced_at="2026-01-01T00:00:00",
    )
    control_rom.record_fetch_generation("snes-fetch")
    with harness.uow_factory() as uow:
        uow.roms.save(rom)
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(
                platform_folder="gba",
                at="2026-01-02T00:00:00",
                rom_count=1,
                fetch_id="completed-fetch",
            )
        )
        if control:
            # A row the server is known to have served, on its own platform so it
            # is neither a candidate nor part of any gba-scoped assertion. Cleanup
            # asks it whether the ROM endpoint answers before trusting a 404.
            uow.roms.save(control_rom)
            uow.platform_sync_state.save(
                PlatformSyncState.stamp(
                    platform_folder="snes",
                    at="2026-01-02T00:00:00",
                    rom_count=1,
                    fetch_id="snes-fetch",
                )
            )


def _seed_installed_bulk_candidate(harness, rom_id: int = 41) -> Path:
    _seed_bulk_candidate(harness, rom_id)
    rom_path = Path(harness.roms_root) / "gba" / "Removed Game.gba"
    rom_path.parent.mkdir(parents=True, exist_ok=True)
    rom_path.write_bytes(b"installed rom")
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=rom_id,
                file_path=str(rom_path),
                rom_dir=None,
                platform_slug="gba",
                system="gba",
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )
        )
    return rom_path


def _preview_request(preview_id=None):
    return {"scope": "bulk", "rom_id": None, "preview_id": preview_id, "offset": 0, "limit": 50}


def _selection_request(preview_id, selection_id, rom_ids, final):
    return {"preview_id": preview_id, "selection_id": selection_id, "rom_ids": rom_ids, "final": final}


async def test_preview_is_local_paged_and_frontend_shaped(harness):
    _seed_bulk_candidate(harness)

    result = await harness.endpoints.get_prune_preview(_preview_request())

    assert set(result) == {
        "success",
        "preview_id",
        "scope",
        "items",
        "offset",
        "limit",
        "total",
        "candidate_total",
        "free_bytes",
        "recovery_root",
    }
    assert result["success"] is True
    assert result["scope"] == "bulk"
    assert result["total"] == 1
    assert result["candidate_total"] == 1
    assert result["items"][0]["rom_id"] == 41
    assert result["items"][0]["installed"] is False
    assert result["recovery_root"] == str(harness.tmp_path / "home" / "Tender" / "recovery")
    assert harness.romm.call_log == [("list_hidden_roms", (), {})]


async def test_preview_discovers_on_a_platform_whose_skip_was_revoked(harness):
    """The stale removal and the local removals revoke a platform's skip; discovery reads the stamp regardless."""
    _seed_bulk_candidate(harness)
    with harness.uow_factory() as uow:
        uow.platform_sync_state.revoke_skip("gba")

    result = await harness.endpoints.get_prune_preview(_preview_request())

    assert result["success"] is True
    assert result["candidate_total"] == 1
    assert result["items"][0]["rom_id"] == 41


@pytest.mark.parametrize("state", [SyncState.RUNNING, SyncState.CANCELLING])
async def test_preview_refuses_active_sync_with_canonical_shape(harness, state):
    hold_sync_in_flight(harness, state)

    result = await harness.endpoints.get_prune_preview(_preview_request())

    assert set(result) == {"success", "reason", "message"}
    assert result["success"] is False
    assert result["reason"] == "sync_active"
    assert result["message"]


async def test_unbound_exact_404_cleanup_deletes_real_aggregate_and_emits_completion(harness):
    _seed_bulk_candidate(harness)
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())

    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "include_installed_rom_ids": [],
        }
    )

    assert set(started) == {"success", "run_id", "status"}
    assert started["success"] is True
    assert started["status"] == "running"
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    with harness.uow_factory() as uow:
        assert uow.roms.get(41) is None
    probes = [entry for entry in harness.romm.call_log if entry[0] == "get_rom_once"]
    # Three re-proof rounds. Nothing answered live in any of them, so each also
    # asks one control whether the ROM endpoint answers at all before its 404
    # is honoured — one extra request per round, never per candidate.
    assert probes == [("get_rom_once", (41,), {}), ("get_rom_once", (CONTROL_ROM_ID,), {})] * 3
    complete_calls = [item for item in harness.emit.await_args_list if item.args[0] == "prune_complete"]
    assert len(complete_calls) == 1
    payload = complete_calls[0].args[1]
    assert payload["success"] is True
    assert payload["partial"] is False
    assert payload["removed_rom_ids"] == [41]
    assert payload["results"][0]["status"] == "removed"


async def test_a_misrouted_404_removes_nothing_over_the_real_wire(harness):
    """End to end: 404s that no control corroborates never reach the aggregate."""
    _seed_bulk_candidate(harness)
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("misrouted")
    harness.romm.get_rom_once_side_effect_by_id[CONTROL_ROM_ID] = RommNotFoundError("misrouted")
    preview = await harness.endpoints.get_prune_preview(_preview_request())

    await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "include_installed_rom_ids": [],
        }
    )
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    with harness.uow_factory() as uow:
        assert uow.roms.get(41) is not None
    payload = [item for item in harness.emit.await_args_list if item.args[0] == "prune_complete"][-1].args[1]
    assert payload["removed_rom_ids"] == []
    assert payload["results"][0]["status"] == "skipped"
    assert payload["results"][0]["reason"] == "unconfirmed_server"


async def test_cancel_prune_stops_the_running_run_over_the_real_wire(harness):
    _seed_bulk_candidate(harness)
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "include_installed_rom_ids": [],
        }
    )

    result = await harness.endpoints.cancel_prune(started["run_id"])

    assert set(result) == {"success", "run_id", "already_cancelling", "message"}
    assert result["success"] is True
    assert result["run_id"] == started["run_id"]
    assert result["already_cancelling"] is False
    task = harness.app.services.prune_service._task
    assert task is not None
    with pytest.raises(asyncio.CancelledError):
        await task
    # The claim is released, so cleanup is reachable again immediately and
    # nothing it conflicts with is refused any longer.
    assert harness.app.services.prune_service.is_active() is False
    assert harness.prune_conflicts.cleanup_running is False


async def test_a_cleanup_refuses_conflicting_endpoints_from_its_start_to_its_end(harness, monkeypatch):
    """No gap: the start's reservation covers validation, and the run claim is taken before it is given back."""
    _seed_bulk_candidate(harness)
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    entered = threading.Event()
    release = threading.Event()
    service = harness.app.services.prune_service
    original = service._preview_builder.build

    def held_refresh(*args):
        entered.set()
        if not release.wait(timeout=10):
            raise TimeoutError("test did not release the preview refresh")
        return original(*args)

    monkeypatch.setattr(service._preview_builder, "build", held_refresh)
    start = asyncio.create_task(
        harness.endpoints.start_prune(
            {
                "preview_id": preview["preview_id"],
                "confirmed": True,
                "remove_rows": True,
                "remove_fully_vanished": True,
                "create_recovery_bundle": False,
                "include_installed_rom_ids": [],
            }
        )
    )
    try:
        assert await asyncio.get_running_loop().run_in_executor(None, entered.wait, 10)

        # Validating: only the reservation stands, since no run is registered yet.
        assert service._run_id is None
        assert (await harness.endpoints.reconcile_shortcuts([]))["reason"] == "prune_active"
    finally:
        release.set()
    assert (await start)["success"] is True
    # Started: the reservation is given back, and the run claim refuses instead.
    assert (await harness.endpoints.reconcile_shortcuts([]))["reason"] == "prune_active"

    task = service._task
    assert task is not None
    await task
    assert (await harness.endpoints.reconcile_shortcuts([])).get("reason") != "prune_active"


@pytest.mark.parametrize("run_id", ["no-such-run", "", None])
async def test_cancel_prune_refuses_an_unknown_run_with_the_canonical_shape(harness, run_id):
    result = await harness.endpoints.cancel_prune(run_id)

    assert set(result) == {"success", "reason", "message"}
    assert result["success"] is False
    assert result["reason"] in {"stale_run", "invalid_run_id"}
    assert result["message"]


async def test_action_report_rejects_stale_token_with_canonical_shape(harness):
    result = await harness.endpoints.report_prune_action(
        {
            "phase": "complete",
            "run_id": "old-run",
            "action_token": "old-token",
            "success": True,
            "message": "late",
        }
    )

    assert result == {
        "success": False,
        "reason": "stale_action",
        "message": "This cleanup action token is no longer active.",
    }


@pytest.mark.parametrize("operation", ["save_status", "download"])
async def test_detached_writer_lifetime_blocks_prune_start(harness, monkeypatch, operation):
    _seed_bulk_candidate(harness)
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    release = asyncio.Event()
    task = None
    if operation == "save_status":
        entered = asyncio.Event()
        finished = asyncio.Event()

        async def delayed_status(_rom_id):
            entered.set()
            await release.wait()
            finished.set()

        monkeypatch.setattr(harness.app.services.save_sync_service, "check_save_status_background", delayed_status)
        assert (await harness.endpoints.refresh_save_status(41))["success"] is True
        await entered.wait()
    else:
        task = asyncio.create_task(release.wait())

        async def begin_download(_rom_id, **_answers):
            return {"success": True, "message": "started"}

        monkeypatch.setattr(harness.app.services.download_service, "_begin_download", begin_download)
        monkeypatch.setattr(harness.app.services.download_service, "task_for_rom", lambda _rom_id: task)
        assert (await harness.endpoints.start_download(41))["success"] is True

    blocked = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "installed_selection_id": None,
        }
    )
    assert blocked["reason"] == "operation_active"

    release.set()
    if task is not None:
        await task
    else:
        await finished.wait()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "installed_selection_id": None,
        }
    )
    assert started["success"] is True
    running = harness.app.services.prune_service._task
    assert running is not None
    await running


async def _switch_with_a_lease(harness, monkeypatch) -> str:
    """A version switch's answer, whose lease covers the frontend's Steam writes after it."""

    async def move_binding(_app_id, _target_rom_id, _allow_stranded):
        return {"success": True, "rom_id": 41, "target_installed": False, "app_id": 0x80000041}

    monkeypatch.setattr(harness.app.services.version_switch_service, "_move_binding", move_binding)
    return (await harness.endpoints.switch_version(0x80000041, 41, False))["prune_lease_token"]


async def test_frontend_switch_continuation_lease_blocks_prune_until_ack(harness, monkeypatch):
    _seed_bulk_candidate(harness)
    preview = await harness.endpoints.get_prune_preview(_preview_request())

    token = await _switch_with_a_lease(harness, monkeypatch)

    blocked = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "installed_selection_id": None,
        }
    )
    assert blocked["reason"] == "operation_active"

    assert (await harness.endpoints.release_prune_conflict_lease(token))["success"] is True
    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "installed_selection_id": None,
        }
    )
    assert started["success"] is True
    await harness.app.services.prune_service.shutdown()


async def _wait_for_prune_action(harness, action: str, *, timeout: float = 5.0):
    # A deadline rather than an iteration count: what the service does between
    # two polls is not bounded by the poll's own latency.
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        for emitted in harness.emit.await_args_list:
            if emitted.args[0] == "prune_action_required" and emitted.args[1]["action"] == action:
                return emitted.args[1]
        if asyncio.get_running_loop().time() >= deadline:
            raise AssertionError(f"Prune action {action} was not emitted within {timeout} s")
        await asyncio.sleep(0.01)


async def test_a_bound_vanished_version_with_a_live_sibling_keeps_its_shortcut_row_and_files(harness):
    app_id = 0x80000041
    source = Rom.synced(
        rom_id=41,
        platform_slug="gba",
        platform_fs_slug="gba",
        name="Removed Game",
        fs_name="Removed Game.gba",
        shortcut_app_id=app_id,
        synced_at="2026-01-01T00:00:00",
        version=VersionMetadata(sibling_group_key="group-41", regions=("USA",)),
    )
    source.record_fetch_generation("older-fetch")
    target = Rom.synced(
        rom_id=42,
        platform_slug="gba",
        platform_fs_slug="gba",
        name="Live Game",
        fs_name="Live Game.gba",
        shortcut_app_id=None,
        synced_at="2026-01-01T00:00:00",
        version=VersionMetadata(sibling_group_key="group-41", regions=("USA",)),
    )
    target.record_fetch_generation("completed-fetch")
    rom_path = Path(harness.roms_root) / "gba" / source.fs_name
    rom_path.parent.mkdir(parents=True)
    rom_path.write_bytes(b"installed rom")
    save_path = Path(harness.saves_root) / "gba" / "Removed Game.srm"
    save_path.parent.mkdir(parents=True)
    save_path.write_bytes(b"local save")
    with harness.uow_factory() as uow:
        uow.roms.save(source)
        uow.roms.save(target)
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=41,
                file_path=str(rom_path),
                rom_dir=None,
                platform_slug="gba",
                system="gba",
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )
        )
        uow.rom_save_sync_states.save(
            41,
            RomSaveSyncState(system="gba", files={"Removed Game.srm": FileSyncState(last_sync_hash="known")}),
        )
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(
                platform_folder="gba",
                at="2026-01-02T00:00:00",
                rom_count=2,
                fetch_id="completed-fetch",
            )
        )
    harness.romm.roms[42] = {"id": 42}
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    staged = await harness.endpoints.stage_prune_installed_selection(
        {
            "preview_id": preview["preview_id"],
            "selection_id": None,
            "rom_ids": [41],
            "final": True,
        }
    )

    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": False,
            "create_recovery_bundle": True,
            "installed_selection_id": staged["selection_id"],
        }
    )
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    assert started["success"] is True
    with harness.uow_factory() as uow:
        kept = uow.roms.get(41)
        assert kept is not None
        assert kept.shortcut_app_id == app_id
        live = uow.roms.get(42)
        assert live is not None
        assert live.shortcut_app_id is None
        assert uow.rom_installs.get(41) is not None
    assert rom_path.read_bytes() == b"installed rom"
    assert save_path.read_bytes() == b"local save"
    events = [call.args[0] for call in harness.emit.await_args_list]
    assert "prune_action_required" not in events
    complete = [call.args[1] for call in harness.emit.await_args_list if call.args[0] == "prune_complete"][-1]
    assert complete["removed_rom_ids"] == []
    assert complete["results"][0]["reason"] == "shortcut_version_kept"
    assert complete["results"][0]["message"] == (
        "The version this game's shortcut is on is kept while another version is on RomM; switch versions first."
    )


async def test_stage_selection_rejects_a_foreign_preview_id(harness):
    _seed_installed_bulk_candidate(harness)
    await harness.endpoints.get_prune_preview(_preview_request())

    result = await harness.endpoints.stage_prune_installed_selection(
        _selection_request("not-the-live-preview", None, [41], True)
    )

    assert result == {
        "success": False,
        "reason": "stale_preview",
        "message": "This cleanup preview is stale. Scan again before confirming.",
    }


async def test_stage_selection_rejects_a_rom_without_disclosed_installed_content(harness):
    _seed_bulk_candidate(harness)
    preview = await harness.endpoints.get_prune_preview(_preview_request())

    result = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], None, [41], False)
    )

    assert result == {
        "success": False,
        "reason": "invalid_selection",
        "message": "Selection contains a ROM without disclosed installed content.",
    }


async def test_stage_selection_rejects_a_foreign_selection_id(harness):
    _seed_installed_bulk_candidate(harness)
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    staged = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], None, [41], False)
    )
    assert set(staged) == {"success", "selection_id", "selected_count", "finalized"}
    assert (staged["success"], staged["selected_count"], staged["finalized"]) == (True, 1, False)

    result = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], "not-the-live-selection", [], True)
    )

    assert result == {
        "success": False,
        "reason": "stale_selection",
        "message": "This installed-content selection is stale.",
    }


async def test_stage_selection_rejects_a_page_after_the_selection_was_finalized(harness):
    _seed_installed_bulk_candidate(harness)
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    staged = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], None, [41], True)
    )
    assert staged["finalized"] is True

    result = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], staged["selection_id"], [41], True)
    )

    assert result == {
        "success": False,
        "reason": "selection_finalized",
        "message": "This installed-content selection is already complete.",
    }


async def test_conflict_lease_renewal_extends_a_live_lease_and_denies_a_released_one(harness, monkeypatch):
    _seed_bulk_candidate(harness)

    token = await _switch_with_a_lease(harness, monkeypatch)

    assert await harness.endpoints.renew_prune_conflict_lease(token) == {
        "success": True,
        "message": "Operation lease renewed.",
    }

    assert (await harness.endpoints.release_prune_conflict_lease(token))["success"] is True
    assert await harness.endpoints.renew_prune_conflict_lease(token) == {
        "success": False,
        "reason": "stale_lease",
        "message": "Operation lease is no longer active.",
    }


@pytest.mark.parametrize("origin", list(InstallOrigin))
async def test_full_purge_leaves_save_states_completely_untouched(harness, origin):
    _seed_bulk_candidate(harness)
    rom_path = Path(harness.roms_root) / "gba" / "Removed Game.gba"
    rom_path.parent.mkdir(parents=True)
    rom_path.write_bytes(b"installed rom")
    saves_dir = Path(harness.saves_root) / "gba"
    saves_dir.mkdir(parents=True)
    save_path = saves_dir / "Removed Game.srm"
    save_path.write_bytes(b"local save")
    state_path = saves_dir / "Removed Game.state"
    state_path.write_bytes(b"emulator save state")
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=41,
                file_path=str(rom_path),
                rom_dir=None,
                platform_slug="gba",
                system="gba",
                installed_at="2026-01-01T00:00:00",
                origin=origin,
            )
        )
        uow.rom_save_sync_states.save(
            41,
            RomSaveSyncState(system="gba", files={"Removed Game.srm": FileSyncState(last_sync_hash="known")}),
        )
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    staged = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], None, [41], True)
    )

    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": True,
            "installed_selection_id": staged["selection_id"],
        }
    )
    assert started["success"] is True
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    with harness.uow_factory() as uow:
        assert uow.roms.get(41) is None
    assert not rom_path.exists()
    assert not save_path.exists()
    assert state_path.exists()
    assert state_path.read_bytes() == b"emulator save state"
    assert list((saves_dir / ".romm-backup").glob("*.state")) == []
    complete = [call.args[1] for call in harness.emit.await_args_list if call.args[0] == "prune_complete"][-1]
    result = complete["results"][0]
    assert result["status"] == "removed"
    bundle = Path(result["bundle_path"])
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert not any(str(item["source_path"]).endswith(".state") for item in manifest["artifacts"])
    assert list(bundle.rglob("*.state")) == []


async def test_a_cleanup_seals_its_bundle_in_tenders_folder_and_leaves_older_bundles_where_they_are(harness):
    _seed_bulk_candidate(harness)
    home = harness.tmp_path / "home"
    older = home / "romm-tender-recovery" / "bundles" / "Older_2026-01-01_abcd1234"
    older.mkdir(parents=True)
    (older / "README.txt").write_text("sealed by an older version")
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())

    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": True,
            "installed_selection_id": None,
        }
    )
    assert started["success"] is True
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    complete = [call.args[1] for call in harness.emit.await_args_list if call.args[0] == "prune_complete"][-1]
    bundle = Path(complete["results"][0]["bundle_path"])
    assert bundle.parent == home / "Tender" / "recovery" / "bundles"
    assert (home / "Tender" / ".tender-folder").is_file()
    assert [path.name for path in (home / "romm-tender-recovery" / "bundles").iterdir()] == [older.name]
    assert (older / "README.txt").read_text() == "sealed by an older version"


async def test_without_a_rom_root_the_cleanup_runs_and_reports_the_files_it_could_not_remove(harness):
    # ES-DE's ROM folder setting names no folder: nothing bounds the removal of
    # the game's files, so they stay and the result says so; the rest runs.
    rom_path = _seed_installed_bulk_candidate(harness)
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    staged = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], None, [41], True)
    )
    settings = (
        Path(harness.tmp_path) / "home" / ".var/app/net.retrodeck.retrodeck/config/ES-DE/settings/es_settings.xml"
    )
    settings.write_text('<string name="ROMDirectory" value="relative/roms" />\n')

    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": True,
            "installed_selection_id": staged["selection_id"],
        }
    )
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    assert started["success"] is True
    assert rom_path.exists()
    complete = [call.args[1] for call in harness.emit.await_args_list if call.args[0] == "prune_complete"][-1]
    assert complete["removed_rom_ids"] == []
    result = complete["results"][0]
    assert result["rom_ids"] == [41]
    assert result["message"] == "RetroDECK names no ROM folder, so Tender cannot uninstall this game."
    assert "ambiguous_mutations" not in result
    # The recovery bundle was still sealed, without the content nothing bounds.
    manifest = json.loads((Path(result["bundle_path"]) / "manifest.json").read_text())
    assert "installed_rom" not in {item["kind"] for item in manifest["artifacts"]}


def _seed_install_at(harness, rom_id: int, rom_path: Path, system: str) -> None:
    rom_path.write_bytes(b"installed rom")
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=rom_id,
                file_path=str(rom_path),
                rom_dir=None,
                platform_slug=system,
                system=system,
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )
        )
    harness.romm.get_rom_once_side_effect_by_id[rom_id] = RommNotFoundError("gone")


async def _run_installed_cleanup(harness, rom_ids: list[int]) -> dict[str, Any]:
    """Preview, select *rom_ids*' installed content, run, and answer the run's completion frame."""
    preview = await harness.endpoints.get_prune_preview(_preview_request())
    staged = await harness.endpoints.stage_prune_installed_selection(
        _selection_request(preview["preview_id"], None, rom_ids, True)
    )
    started = await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": True,
            "installed_selection_id": staged["selection_id"],
        }
    )
    assert started["success"] is True
    task = harness.app.services.prune_service._task
    assert task is not None
    await task
    return [call.args[1] for call in harness.emit.await_args_list if call.args[0] == "prune_complete"][-1]


async def test_a_game_in_a_system_folder_linked_to_another_drive_is_removed_there(harness):
    # The system's own folder bounds the removal, resolved, so the game lands
    # on the other drive and is removed there.
    drive = Path(harness.tmp_path) / "sdcard" / "gba"
    drive.mkdir(parents=True)
    link = Path(harness.roms_root) / "gba"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(drive)
    _seed_bulk_candidate(harness)
    rom_path = drive.resolve() / "Removed Game.gba"
    _seed_install_at(harness, 41, rom_path, "gba")

    complete = await _run_installed_cleanup(harness, [41])

    assert complete["removed_rom_ids"] == [41]
    assert not rom_path.exists()
    assert drive.is_dir()
    assert link.is_symlink()
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(41) is None


_TWO_SYSTEMS_XML = """\
<?xml version="1.0"?>
<systemList>
  <system>
    <name>gba</name>
    <path>%ROMPATH%/gba</path>
    <extension>.gba .GBA .7z .7Z .zip .ZIP</extension>
    <command label="mGBA">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/mgba_libretro.so %ROM%</command>
  </system>
  <system>
    <name>snes</name>
    <path>%ROMPATH%/snes</path>
    <extension>.sfc .SFC .smc .SMC .7z .7Z .zip .ZIP</extension>
    <command label="Snes9x">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/snes9x_libretro.so %ROM%</command>
  </system>
</systemList>
"""


async def test_where_asking_for_one_system_s_folder_raises_the_cleanup_keeps_that_game_and_goes_on(
    harness, monkeypatch
):
    # The failed question refuses the removal of that system's games alone:
    # their records stay and are reported, and every other system's go.
    seed_es_systems(harness, _TWO_SYSTEMS_XML)
    _seed_bulk_candidate(harness)
    gba = Path(harness.roms_root) / "gba" / "Removed Game.gba"
    gba.parent.mkdir(parents=True, exist_ok=True)
    _seed_install_at(harness, 41, gba, "gba")
    snes_row = Rom.synced(
        rom_id=43,
        platform_slug="snes",
        platform_fs_slug="snes",
        name="Removed Snes Game",
        fs_name="Removed Snes Game.sfc",
        shortcut_app_id=None,
        synced_at="2026-01-01T00:00:00",
    )
    snes_row.record_fetch_generation("older-snes-fetch")
    with harness.uow_factory() as uow:
        uow.roms.save(snes_row)
    snes = Path(harness.roms_root) / "snes" / "Removed Snes Game.sfc"
    snes.parent.mkdir(parents=True, exist_ok=True)
    _seed_install_at(harness, 43, snes, "snes")
    asked = RetroDeck.rom_location

    def rom_location(self, system: str):
        if system == "gba":
            raise RuntimeError("the resolver failed")
        return asked(self, system)

    monkeypatch.setattr(RetroDeck, "rom_location", rom_location)

    complete = await _run_installed_cleanup(harness, [41, 43])

    assert complete["removed_rom_ids"] == [43]
    assert gba.exists()
    assert not snes.exists()
    kept = next(result for result in complete["results"] if result["rom_ids"] == [41])
    assert kept["message"] == (
        "RetroDECK's folders could not be established, so Tender downloads into and removes from none of them."
    )
    assert "ambiguous_mutations" not in kept
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(41) is not None
        assert uow.rom_installs.get(43) is None


async def test_a_removed_game_steam_lists_as_running_is_left_as_it_is_over_the_real_wire(harness):
    """#2620 D5: Steam's reading names the shortcut's app id, and the cleanup keeps the whole game."""
    app_id = 0x80000041
    _seed_bulk_candidate(harness)
    with harness.uow_factory() as uow:
        row = uow.roms.get(41)
        assert row is not None
        row.bind_shortcut(app_id)
        uow.roms.save(row)
    harness.steam.listed_app_ids = (app_id,)
    harness.romm.get_rom_once_side_effect_by_id[41] = RommNotFoundError("gone")
    preview = await harness.endpoints.get_prune_preview(_preview_request())

    await harness.endpoints.start_prune(
        {
            "preview_id": preview["preview_id"],
            "confirmed": True,
            "remove_rows": True,
            "remove_fully_vanished": True,
            "create_recovery_bundle": False,
            "include_installed_rom_ids": [],
        }
    )
    task = harness.app.services.prune_service._task
    assert task is not None
    await task

    with harness.uow_factory() as uow:
        kept = uow.roms.get(41)
    assert kept is not None
    assert kept.shortcut_app_id == app_id
    complete_calls = [item for item in harness.emit.await_args_list if item.args[0] == "prune_complete"]
    payload = complete_calls[-1].args[1]
    assert payload["removed_rom_ids"] == []
    assert payload["results"][0]["reason"] == "game_running"
    assert payload["results"][0]["name"] == "Removed Game"
    assert not any(item.args[0] == "prune_action_required" for item in harness.emit.await_args_list)
