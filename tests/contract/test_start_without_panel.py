"""A start with no panel to hold it: the real launcher asks the real wiring, and the game starts (#2936).

The resolver's command is the one thing stood in for, by a program that writes
down that it ran: the tree the harness seeds states no ES-DE build, so the real
resolver completes none (``test_game_start.py``).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from typing import TYPE_CHECKING, Any

import pytest
from _launcher import Launcher

from domain.rom_save_sync_state import RomSaveSyncState
from domain.start_command import StartCommand
from domain.start_request import PRESS_PLAY_AGAIN

from ._harness import hold_migration_pending, hold_update_in_progress
from ._seed import enable_save_sync, seed_es_systems, seed_install, seed_retrodeck_marker, seed_save_state

if TYPE_CHECKING:
    import subprocess
    from collections.abc import AsyncIterator, Callable, Coroutine
    from pathlib import Path

_ROM = 42
# The seeding binds a game's shortcut to its own id.
_APP_ID = _ROM


class _Commands:
    def __init__(self, *argv: str) -> None:
        self._argv = argv

    def start_command(self, *_asked: Any, **_grants: Any) -> StartCommand:
        return StartCommand(argv=self._argv, folder=None)


@pytest.fixture
def played(tmp_path) -> Path:
    return tmp_path / "played"


@pytest.fixture
def installed(harness, played):
    """A downloaded game with a shortcut, whose command writes *played*."""
    seed_retrodeck_marker(harness)
    seed_es_systems(harness)
    seed_install(harness, _ROM, system="gba", platform_slug="gba", file_name="game.gba")
    script = f'printf "%s" "$PWD" >"{played}"'
    harness.app.services.game_start_service._start_commands = _Commands("/bin/sh", "-c", script)
    return harness


@pytest.fixture
async def press_play(
    installed, tmp_path
) -> AsyncIterator[Callable[[], Coroutine[Any, Any, subprocess.CompletedProcess[str]]]]:
    """Start the shortcut as Steam does, with the backend answering and no hand-over."""
    answering = asyncio.ensure_future(installed.app.services.start_requests_service.run())
    launcher = Launcher(tmp_path, runtime=installed.session_runtime_dir)

    async def press() -> subprocess.CompletedProcess[str]:
        return await asyncio.to_thread(launcher.run, str(_APP_ID))

    yield press
    answering.cancel()
    await asyncio.gather(answering, return_exceptions=True)
    await installed.app.services.start_requests_service.shutdown()


async def test_without_a_panel_a_start_runs_the_games_command(press_play, played, installed):
    result = await press_play()

    assert result.returncode == 0, result.stderr
    assert played.read_text() == os.path.join(installed.data_dir, "start-folder")


async def test_it_runs_no_save_sync_and_records_no_playtime(press_play, played, installed):
    enable_save_sync(installed)

    await press_play()

    assert played.exists()
    assert installed.romm.call_log == []
    with installed.uow_factory() as uow:
        assert uow.playtime.get(_ROM) is None


async def test_the_panel_is_told_when_its_launcher_asked(press_play, installed):
    before = int(time.time())
    assert installed.endpoints.get_start_requests_without_panel() == {}

    await press_play()

    ((app_id, asked_at_ms),) = installed.endpoints.get_start_requests_without_panel().items()
    assert app_id == str(_APP_ID)
    assert before * 1000 <= asked_at_ms <= time.time() * 1000


async def test_the_panel_is_told_of_a_refused_one_too(press_play, installed):
    hold_migration_pending(installed)

    await press_play()

    assert list(installed.endpoints.get_start_requests_without_panel()) == [str(_APP_ID)]


async def test_while_a_panel_holds_starts_it_never_starts_a_game(press_play, played, installed):
    assert installed.endpoints.panel_holds_starts() == {"success": True}

    result = await press_play()

    assert result.returncode == 1
    assert PRESS_PLAY_AGAIN in result.stderr
    assert not played.exists()


@pytest.mark.parametrize("hold", [hold_migration_pending, hold_update_in_progress])
async def test_a_pending_migration_and_a_running_update_refuse_it(press_play, played, installed, hold):
    hold(installed)

    result = await press_play()

    assert result.returncode == 1
    assert not played.exists()


async def test_with_the_emulator_source_switched_off_it_starts_nothing(press_play, played, installed):
    await installed.endpoints.set_emulator_source_enabled("retrodeck", False)

    result = await press_play()

    assert "RetroDECK is switched off" in result.stderr
    assert not played.exists()


async def test_the_next_sync_after_it_reports_a_conflict_and_overwrites_nothing(press_play, installed):
    """Another device's save landed and this game, started without a sync, wrote its own beside it."""
    enable_save_sync(installed)
    local = os.path.join(installed.saves_root, "gba", "game.srm")
    os.makedirs(os.path.dirname(local), exist_ok=True)
    with open(local, "wb") as save:
        save.write(b"last synced")
    state = RomSaveSyncState(active_slot="default", slot_confirmed=True, system="gba")
    state.adopt_baseline("game.srm", tracked_save_id=10, last_sync_hash=hashlib.md5(b"last synced").hexdigest())
    seed_save_state(installed, _ROM, state)
    foreign = installed.romm.seed_foreign_save(
        _ROM,
        uploaded_by="device-B",
        slot="default",
        filename="game.srm",
        updated_at="2026-03-01T00:00:00Z",
        content=b"another device's progress",
    )
    installed.app.services.game_start_service._start_commands = _Commands(
        "/bin/sh", "-c", f'printf "this device" >"{local}"'
    )

    assert (await press_play()).returncode == 0
    result = await installed.endpoints.sync_rom_saves(_ROM)

    ((conflict),) = result["conflicts"]
    assert (conflict["type"], conflict["server_save_id"]) == ("sync_conflict", foreign["id"])
    with open(local, "rb") as save:
        assert save.read() == b"this device"
    assert not [call for call in installed.romm.call_log if call[0] in ("upload_save", "download_save_content")]
