from __future__ import annotations

from typing import Any, cast

import pytest
from _factories import _make_install_bounds
from fakes.fake_retrodeck_folders import FakeRetroDeckFolders
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.system_time import FakeClock, FakeUuidGen

from domain.playtime import Playtime
from domain.retrodeck_folders import EveryFolderRefused, unanswered_refusal, uninstall_not_installed
from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from domain.rom_metadata import RomMetadata
from domain.rom_save_sync_state import RomSaveSyncState
from lib.errors import Refused
from services.prune.recovery import RecoveryCoordinator, RecoveryCoordinatorConfig


def _coordinator(uow: FakeUnitOfWork, install_bounds: Any = None) -> RecoveryCoordinator:
    unused = cast("Any", object())
    return RecoveryCoordinator(
        config=RecoveryCoordinatorConfig(
            uow_factory=FakeUnitOfWorkFactory(uow),
            recovery_store=unused,
            prepare_folder=unused,
            prune_artifacts=unused,
            steam_recovery=unused,
            install_bounds=unused if install_bounds is None else install_bounds,
            clock=FakeClock(),
            uuid_gen=FakeUuidGen(),
        )
    )


def test_snapshot_is_lossless_for_every_per_rom_child_and_playtime_outbox() -> None:
    uow = FakeUnitOfWork()
    rom = Rom.synced(
        rom_id=7,
        platform_slug="gba",
        name="Removed Game",
        fs_name="Removed Game.gba",
        shortcut_app_id=9001,
        synced_at="2026-01-01T00:00:00Z",
    )
    install = RomInstall.mark_installed(
        rom_id=7,
        file_path="/roms/gba/Removed Game.gba",
        rom_dir=None,
        platform_slug="gba",
        system="gba",
        installed_at="2026-01-01T00:00:00Z",
        origin=InstallOrigin.DOWNLOADED,
    )
    metadata = RomMetadata.cached(
        summary="summary",
        genres=("Adventure",),
        companies=("Studio",),
        first_release_date=1,
        average_rating=90.0,
        game_modes=("Single player",),
        player_count="1",
        cached_at=123.0,
    )
    save_state = RomSaveSyncState(system="gba")
    save_state.adopt_baseline("Removed Game.srm", tracked_save_id=4, last_sync_hash="abc")
    playtime = Playtime(total_seconds=3600, session_count=2, last_session_duration_sec=600)
    playtime.begin_session("2026-01-02T10:00:00Z", monotonic=100.0)
    playtime.enqueue_session(
        device_id="device-1",
        start_time="2026-01-01T10:00:00Z",
        end_time="2026-01-01T11:00:00Z",
        duration_ms=3_600_000,
    )
    with uow:
        uow.roms.save(rom)
        uow.rom_installs.save(install)
        uow.rom_metadata.save(7, metadata)
        uow.rom_save_sync_states.save(7, save_state)
        uow.playtime.save(7, playtime)

    snapshot = cast(
        "dict[str, Any]",
        _coordinator(uow).snapshot_state(
            [7],
            {"app_id": 9001, "minutes_playtime_forever": 90},
        ),
    )

    assert snapshot["roms"][0]["rom_id"] == 7
    assert snapshot["installs"][0]["file_path"] == "/roms/gba/Removed Game.gba"
    assert snapshot["metadata"][0]["state"]["summary"] == "summary"
    assert snapshot["save_sync"][0]["state"]["files"]["Removed Game.srm"]["last_sync_hash"] == "abc"
    playtime_state = snapshot["playtime"][0]["state"]
    assert playtime_state["last_session_start"] == "2026-01-02T10:00:00Z"
    assert playtime_state["pending_sessions"]["2026-01-01T10:00:00Z"] == {
        "device_id": "device-1",
        "end_time": "2026-01-01T11:00:00Z",
        "duration_ms": 3_600_000,
        "attempts": 0,
    }
    assert snapshot["steam"] == {"app_id": 9001, "minutes_playtime_forever": 90}


def test_playtime_text_includes_open_and_pending_session_details() -> None:
    text = RecoveryCoordinator._playtime_text(
        {
            "playtime": [
                {
                    "rom_id": 7,
                    "state": {
                        "total_seconds": 3600,
                        "session_count": 2,
                        "last_played": "2026-01-01T11:00:00Z",
                        "last_session_duration_sec": 600,
                        "last_session_start": "2026-01-02T10:00:00Z",
                        "last_session_start_monotonic": 100.0,
                        "pending_sessions": {
                            "2026-01-01T10:00:00Z": {
                                "device_id": "device-1",
                                "end_time": "2026-01-01T11:00:00Z",
                                "duration_ms": 3_600_000,
                                "attempts": 1,
                            }
                        },
                    },
                }
            ],
            "steam": {
                "app_id": 9001,
                "minutes_playtime_forever": 90,
                "minutes_playtime_last_two_weeks": 15,
            },
        }
    )

    assert "open_session_start: 2026-01-02T10:00:00Z" in text
    assert "open_session_monotonic: 100.0" in text
    assert "start_time: 2026-01-01T10:00:00Z" in text
    assert "device_id: device-1" in text
    assert "duration_ms: 3600000" in text
    assert "attempts: 1" in text
    assert "Steam appId: 9001" in text


def test_a_bundle_holds_a_game_in_the_library_bounded_by_its_platforms_folder_and_none_that_waits(tmp_path) -> None:
    tender = tmp_path / "Tender"
    away = tmp_path / "SD" / "Tender"
    uow = FakeUnitOfWork()
    with uow:
        for rom_id, folder in ((1, tender), (2, away)):
            uow.roms.save(
                Rom.synced(
                    rom_id=rom_id,
                    platform_slug="gba",
                    platform_fs_slug="gba",
                    name=f"Game {rom_id}",
                    fs_name=f"Game {rom_id}.gba",
                    shortcut_app_id=None,
                    synced_at="2026-01-01T00:00:00Z",
                )
            )
            uow.rom_installs.save(
                RomInstall.mark_installed(
                    rom_id=rom_id,
                    file_path=str(folder / "roms" / "gba" / f"Game {rom_id}.gba"),
                    rom_dir=None,
                    platform_slug="gba",
                    system=None,
                    installed_at="2026-01-01T00:00:00Z",
                    origin=InstallOrigin.DOWNLOADED,
                    folder=str(folder),
                )
            )
    waiting = Refused("folder_unreachable", "Tender's folder cannot be reached.")
    coordinator = _coordinator(
        uow,
        _make_install_bounds(FakeRetroDeckFolders(), FakeUnitOfWorkFactory(uow), unreachable={str(away): waiting}),
    )
    snapshot = coordinator.snapshot_state([1, 2], None)

    artifacts = coordinator._installed_rom_artifacts(snapshot, {1, 2})

    assert artifacts == [
        {
            "source_path": str(tender / "roms" / "gba" / "Game 1.gba"),
            "safe_root": str(tender / "roms" / "gba"),
            "kind": "installed_rom",
            "rom_id": 1,
        }
    ]


def _recorded_group(uow: FakeUnitOfWork, tmp_path, *, in_library: tuple[bool, ...]) -> None:
    tender = tmp_path / "Tender"
    with uow:
        for rom_id, library in enumerate(in_library, start=1):
            place = tender / "roms" / "gba" if library else tmp_path / "retrodeck" / "roms" / "gba"
            uow.roms.save(
                Rom.synced(
                    rom_id=rom_id,
                    platform_slug="gba",
                    platform_fs_slug="gba",
                    name=f"Game {rom_id}",
                    fs_name=f"Game {rom_id}.gba",
                    shortcut_app_id=None,
                    synced_at="2026-01-01T00:00:00Z",
                )
            )
            uow.rom_installs.save(
                RomInstall.mark_installed(
                    rom_id=rom_id,
                    file_path=str(place / f"Game {rom_id}.gba"),
                    rom_dir=None,
                    platform_slug="gba",
                    system=None if library else "gba",
                    installed_at="2026-01-01T00:00:00Z",
                    origin=InstallOrigin.DOWNLOADED,
                    folder=str(tender) if library else None,
                )
            )


def test_while_retrodecks_folders_cannot_be_established_a_group_only_in_them_is_refused(tmp_path) -> None:
    uow = FakeUnitOfWork()
    _recorded_group(uow, tmp_path, in_library=(False, False))
    refusal = unanswered_refusal()
    coordinator = _coordinator(
        uow, _make_install_bounds(FakeRetroDeckFolders(refusal=refusal), FakeUnitOfWorkFactory(uow))
    )
    snapshot = coordinator.snapshot_state([1, 2], None)

    with pytest.raises(EveryFolderRefused) as refused:
        coordinator._installed_rom_artifacts(snapshot, {1, 2})

    assert refused.value is refusal


def test_where_retrodeck_is_not_installed_a_group_only_in_its_folders_bundles_no_installed_content(tmp_path) -> None:
    uow = FakeUnitOfWork()
    _recorded_group(uow, tmp_path, in_library=(False, False))
    coordinator = _coordinator(
        uow, _make_install_bounds(FakeRetroDeckFolders(refusal=uninstall_not_installed()), FakeUnitOfWorkFactory(uow))
    )
    snapshot = coordinator.snapshot_state([1, 2], None)

    assert coordinator._installed_rom_artifacts(snapshot, {1, 2}) == []


def test_while_retrodecks_folders_cannot_be_established_a_game_in_the_library_beside_them_is_bundled(
    tmp_path,
) -> None:
    uow = FakeUnitOfWork()
    _recorded_group(uow, tmp_path, in_library=(True, False))
    coordinator = _coordinator(
        uow, _make_install_bounds(FakeRetroDeckFolders(refusal=unanswered_refusal()), FakeUnitOfWorkFactory(uow))
    )
    snapshot = coordinator.snapshot_state([1, 2], None)

    artifacts = coordinator._installed_rom_artifacts(snapshot, {1, 2})

    assert [artifact.get("rom_id") for artifact in artifacts] == [1]
