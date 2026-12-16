"""Tests for StartupHealingService."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

import pytest
from _factories import (
    _make_conflict_rules,
    _make_prune_conflicts,
    _record_operations_at_lease,
    _refused_by_conflict_rule,
)
from fakes.fake_path_exists_reader import FakePathExistsReader
from fakes.fake_resolved_path import FakeResolvedPath
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.running_loop import running_loop
from fakes.system_time import FakeClock

from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from domain.sync_run import SyncRun
from services.startup_healing import StartupHealingService, StartupHealingServiceConfig

if TYPE_CHECKING:
    from lib.prune_conflicts import PruneConflicts


class _FakeSteamConfig:
    """The shortcut file's launch options, as ``SteamConfigStore.read_shortcut_launch_options`` answers them."""

    def __init__(self, held: dict[int, str] | None = None) -> None:
        self.held = held
        self.reads = 0

    def read_shortcut_launch_options(self) -> dict[int, str] | None:
        self.reads += 1
        return self.held


@pytest.fixture
def logger() -> logging.Logger:
    return logging.getLogger("test_startup_healing")


def _make_rom(rom_id: int, *, shortcut_app_id: int | None = None) -> Rom:
    return Rom(
        rom_id=rom_id,
        platform_slug="n64",
        name=f"Game {rom_id}",
        fs_name=f"game_{rom_id}.z64",
        shortcut_app_id=1000 + rom_id if shortcut_app_id is None else shortcut_app_id,
        last_synced_at="2025-01-01T00:00:00",
    )


def _seed_install(
    uow: FakeUnitOfWork,
    rom_id: int,
    *,
    file_path: str,
    rom_dir: str | None = None,
    rom: Rom | None = None,
    folder: str | None = None,
) -> None:
    """Seed the FK-parent Rom THEN its install record, in one commit.

    *rom* overrides the default ROM identity row.
    """
    install = RomInstall.mark_installed(
        rom_id=rom_id,
        file_path=file_path,
        rom_dir=rom_dir,
        platform_slug="n64",
        system=None if folder is not None else "n64",
        installed_at="2025-01-01T00:00:00",
        origin=InstallOrigin.DOWNLOADED,
        folder=folder,
    )
    with uow:
        uow.roms.save(rom if rom is not None else _make_rom(rom_id))
        uow.rom_installs.save(install)


def _make_service(
    *,
    logger: logging.Logger,
    path_probe: FakePathExistsReader | None = None,
    resolve_path: FakeResolvedPath | None = None,
    uow: FakeUnitOfWork | None = None,
    clock: FakeClock | None = None,
    steam_config: _FakeSteamConfig | None = None,
    prune_conflicts: PruneConflicts | None = None,
) -> StartupHealingService:
    probe = path_probe if path_probe is not None else FakePathExistsReader()
    return StartupHealingService(
        config=StartupHealingServiceConfig(
            logger=logger,
            clock=clock if clock is not None else FakeClock(),
            path_probe=probe,
            resolve_path=resolve_path if resolve_path is not None else FakeResolvedPath(),
            uow_factory=FakeUnitOfWorkFactory(uow) if uow is not None else FakeUnitOfWorkFactory(),
            steam_config=steam_config if steam_config is not None else _FakeSteamConfig({}),  # type: ignore[arg-type]
            loop=running_loop(),
            conflict_rules=_make_conflict_rules(prune_conflicts=prune_conflicts),
        ),
    )


def _missing_reports(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [rec.message for rec in caplog.records if "missing on disk" in rec.message]


def _waiting_reports(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [rec.message for rec in caplog.records if "pending RetroDECK move" in rec.message]


class TestReportMissingInstalls:
    def test_missing_files_delete_no_row(self, logger, caplog):
        """A moved ROM folder or an unmounted drive leaves every install record in place.

        Nothing on disk here — not the files, not RetroDECK's home — and the
        report still deletes nothing: the user decides on the game page.
        """
        uow = FakeUnitOfWork()
        _seed_install(uow, 1, file_path="/run/media/deck/Emulation/retrodeck/roms/n64/a.z64")
        rom_dir = "/run/media/deck/Emulation/retrodeck/roms/psx/FF7"
        _seed_install(uow, 2, file_path=f"{rom_dir}/FF7.m3u", rom_dir=rom_dir)
        service = _make_service(logger=logger, uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert uow.rom_installs.get(1) is not None
        assert uow.rom_installs.get(2) is not None
        assert uow.roms.get(1) is not None
        assert _missing_reports(caplog) == [
            f"2 download(s) missing on disk: /run/media/deck/Emulation/retrodeck/roms/n64/a.z64, {rom_dir}"
        ]

    def test_a_present_file_is_not_reported(self, logger, caplog):
        uow = FakeUnitOfWork()
        rom_file = "/run/media/deck/Emulation/retrodeck/roms/n64/game.z64"
        _seed_install(uow, 1, file_path=rom_file)
        service = _make_service(logger=logger, path_probe=FakePathExistsReader(paths={rom_file}), uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert uow.rom_installs.get(1) is not None
        assert _missing_reports(caplog) == []

    def test_a_present_rom_dir_is_not_reported(self, logger, caplog):
        """file_path missing but rom_dir exists → not missing (PSX multi-file fallback)."""
        uow = FakeUnitOfWork()
        rom_dir = "/run/media/deck/Emulation/retrodeck/roms/psx/FF7"
        _seed_install(uow, 1, file_path=f"{rom_dir}/FF7.m3u", rom_dir=rom_dir)
        service = _make_service(logger=logger, path_probe=FakePathExistsReader(paths={rom_dir}), uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _missing_reports(caplog) == []

    def test_an_install_under_the_pending_home_waits_for_the_move(self, logger, caplog):
        uow = FakeUnitOfWork()
        _seed_install(uow, 1, file_path="/old/retrodeck/roms/n64/zelda.z64")
        with uow:
            uow.kv_config.set("retrodeck_home_path_previous", "/old/retrodeck")
        service = _make_service(logger=logger, uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert uow.rom_installs.get(1) is not None
        assert _missing_reports(caplog) == []
        assert _waiting_reports(caplog) == [
            "1 download(s) wait for the pending RetroDECK move: /old/retrodeck/roms/n64/zelda.z64"
        ]

    def test_a_game_in_tenders_library_inside_the_pending_home_is_missing(self, logger, caplog):
        uow = FakeUnitOfWork()
        folder = "/old/retrodeck/tender"
        _seed_install(uow, 1, file_path=f"{folder}/roms/n64/zelda.z64", folder=folder)
        with uow:
            uow.kv_config.set("retrodeck_home_path_previous", "/old/retrodeck")
        service = _make_service(logger=logger, uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _waiting_reports(caplog) == []
        assert _missing_reports(caplog) == [f"1 download(s) missing on disk: {folder}/roms/n64/zelda.z64"]

    def test_an_install_under_a_pending_hop_home_waits_for_the_move(self, logger, caplog):
        """A→B→C chained before migrating leaves ``_previous=A`` and ``_hops=[B]`` (#1042)."""
        uow = FakeUnitOfWork()
        _seed_install(uow, 1, file_path="/hop/retrodeck/roms/n64/zelda.z64")
        with uow:
            uow.kv_config.set("retrodeck_home_path_previous", "/old/retrodeck")
            uow.kv_config.set("retrodeck_home_path_hops", json.dumps(["/hop/retrodeck"]))
        service = _make_service(logger=logger, uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _missing_reports(caplog) == []
        assert len(_waiting_reports(caplog)) == 1

    def test_a_pending_home_spelled_through_a_symlink_still_matches(self, logger, caplog):
        """#1838: the marker and the install path name one directory two ways.

        A pending home recorded before the RetroDECK roots were resolved is
        spelled ``/home/...``, while every install under it was recorded through
        ``safe_join`` as ``/var/home/...``.
        """
        uow = FakeUnitOfWork()
        _seed_install(uow, 1, file_path="/var/home/player/old-retrodeck/roms/n64/zelda.z64")
        with uow:
            uow.kv_config.set("retrodeck_home_path_previous", "/home/player/old-retrodeck")
        service = _make_service(logger=logger, resolve_path=FakeResolvedPath({"/home": "/var/home"}), uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _missing_reports(caplog) == []
        assert len(_waiting_reports(caplog)) == 1

    def test_a_row_recorded_under_the_other_spelling_still_matches(self, logger, caplog):
        """``remap_under_current`` joins the home the migration ran under verbatim,
        so such a row is not resolved the way a ``safe_join`` download is — here
        the marker is the resolved one and the row is not.
        """
        uow = FakeUnitOfWork()
        rom_dir = "/home/player/old-retrodeck/roms/psx/FF7"
        _seed_install(uow, 1, file_path=f"{rom_dir}/FF7.m3u", rom_dir=rom_dir)
        with uow:
            uow.kv_config.set("retrodeck_home_path_previous", "/var/home/player/old-retrodeck")
        service = _make_service(logger=logger, resolve_path=FakeResolvedPath({"/home": "/var/home"}), uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _missing_reports(caplog) == []
        assert len(_waiting_reports(caplog)) == 1

    def test_a_prefix_that_is_not_a_parent_is_reported_missing(self, logger, caplog):
        """``pending_home="/foo"`` does NOT cover ``/foobar/x``."""
        uow = FakeUnitOfWork()
        _seed_install(uow, 1, file_path="/foobar/x.z64")
        with uow:
            uow.kv_config.set("retrodeck_home_path_previous", "/foo")
        service = _make_service(logger=logger, uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _missing_reports(caplog) == ["1 download(s) missing on disk: /foobar/x.z64"]
        assert uow.rom_installs.get(1) is not None

    def test_many_missing_downloads_cost_one_line_naming_the_first_three(self, logger, caplog):
        uow = FakeUnitOfWork()
        for rom_id in range(1, 6):
            _seed_install(uow, rom_id, file_path=f"/sd/roms/n64/game_{rom_id}.z64")
        service = _make_service(logger=logger, uow=uow)

        with caplog.at_level(logging.INFO):
            service.report_missing_installs()

        assert _missing_reports(caplog) == [
            "5 download(s) missing on disk; the first 3: "
            "/sd/roms/n64/game_1.z64, /sd/roms/n64/game_2.z64, /sd/roms/n64/game_3.z64"
        ]

    def test_the_report_writes_nothing(self, logger):
        uow = FakeUnitOfWork()
        _seed_install(uow, 1, file_path="/gone/dead.z64")
        saves_after_seeding = uow.rom_installs.save_count
        service = _make_service(logger=logger, uow=uow)

        service.report_missing_installs()

        assert uow.rom_installs.save_count == saves_after_seeding
        assert list(uow.rom_installs.iter_all()) != []


class TestReconcileOrphanedSyncRuns:
    def _seed_run(self, uow: FakeUnitOfWork, run: SyncRun) -> None:
        with uow:
            uow.sync_runs.save(run)

    def test_running_run_marked_interrupted(self, logger):
        """A crash-orphaned running run transitions to interrupted with the restart reason."""
        uow = FakeUnitOfWork()
        clock = FakeClock()
        self._seed_run(
            uow, SyncRun.start(id="run-1", at="2026-01-01T00:00:00+00:00", platforms_planned=2, roms_planned=5)
        )
        service = _make_service(logger=logger, uow=uow, clock=clock)

        service.reconcile_orphaned_sync_runs()

        with uow:
            healed = uow.sync_runs.get("run-1")
        assert healed is not None
        assert healed.status == "interrupted"
        assert healed.error == "interrupted by restart"
        assert healed.finished_at == clock.now().isoformat()
        assert uow.committed is True

    def test_completed_run_untouched(self, logger):
        """A completed run is terminal — reconciliation leaves it exactly as-is."""
        uow = FakeUnitOfWork()
        run = SyncRun.start(id="run-1", at="2026-01-01T00:00:00+00:00", platforms_planned=1, roms_planned=3)
        run.complete(at="2026-01-01T00:05:00+00:00", platforms=["n64"], collections=[])
        self._seed_run(uow, run)
        service = _make_service(logger=logger, uow=uow)

        service.reconcile_orphaned_sync_runs()

        with uow:
            unchanged = uow.sync_runs.get("run-1")
        assert unchanged is not None
        assert unchanged.status == "completed"
        assert unchanged.error is None
        assert unchanged.finished_at == "2026-01-01T00:05:00+00:00"

    def test_no_running_run_is_noop(self, logger):
        """No running run → nothing to heal, no save."""
        uow = FakeUnitOfWork()
        service = _make_service(logger=logger, uow=uow)

        service.reconcile_orphaned_sync_runs()

        assert uow.sync_runs.save_count == 0


def _seed_bound(uow: FakeUnitOfWork, rom_id: int, app_id: int | None) -> None:
    with uow:
        uow.roms.save(_make_rom(rom_id, shortcut_app_id=app_id) if app_id is not None else _unbound_rom(rom_id))


def _unbound_rom(rom_id: int) -> Rom:
    rom = _make_rom(rom_id)
    rom.unbind_shortcut()
    return rom


class TestGetBoundLaunchOptions:
    """Every bound shortcut whose launch options in Steam's shortcut file are not its appId is listed."""

    async def test_a_shortcut_still_carrying_an_old_command_is_listed_with_its_app_id(self, logger):
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, 1001)
        steam = _FakeSteamConfig({1001: "flatpak run net.retrodeck.retrodeck '/roms/n64/a.z64'"})
        service = _make_service(logger=logger, uow=uow, steam_config=steam)

        assert (await service.get_bound_launch_options())["items"] == [{"app_id": 1001, "launch_options": "1001"}]

    async def test_a_shortcut_carrying_its_app_id_is_not_listed(self, logger):
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, 1001)
        service = _make_service(logger=logger, uow=uow, steam_config=_FakeSteamConfig({1001: "1001"}))

        assert (await service.get_bound_launch_options())["items"] == []

    async def test_a_game_that_is_not_installed_is_listed_all_the_same(self, logger):
        # Every bound shortcut carries its appId, installed or not (#2221 D10).
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, 1001)
        service = _make_service(logger=logger, uow=uow, steam_config=_FakeSteamConfig({1001: ""}))

        assert (await service.get_bound_launch_options())["items"] == [{"app_id": 1001, "launch_options": "1001"}]

    async def test_a_shortcut_the_file_does_not_hold_is_listed(self, logger):
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, 1001)
        service = _make_service(logger=logger, uow=uow, steam_config=_FakeSteamConfig({}))

        assert (await service.get_bound_launch_options())["items"] == [{"app_id": 1001, "launch_options": "1001"}]

    async def test_an_unreadable_file_lists_every_bound_shortcut(self, logger):
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, 1001)
        _seed_bound(uow, 2, 1002)
        service = _make_service(logger=logger, uow=uow, steam_config=_FakeSteamConfig(None))

        assert (await service.get_bound_launch_options())["items"] == [
            {"app_id": 1001, "launch_options": "1001"},
            {"app_id": 1002, "launch_options": "1002"},
        ]

    async def test_an_unbound_rom_is_never_listed(self, logger):
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, None)
        service = _make_service(logger=logger, uow=uow, steam_config=_FakeSteamConfig(None))

        assert (await service.get_bound_launch_options())["items"] == []


_STALE = {1001: "flatpak run net.retrodeck.retrodeck '/roms/n64/a.z64'"}


class TestTheInstalledReconcileLease:
    """Items to set carry an ``installed_reconcile`` lease for the frontend's Steam writes; none carry no lease."""

    @staticmethod
    def _service(logger, prune_conflicts, held):
        uow = FakeUnitOfWork()
        _seed_bound(uow, 1, 1001)
        steam = _FakeSteamConfig(held)
        return _make_service(logger=logger, uow=uow, steam_config=steam, prune_conflicts=prune_conflicts), steam

    async def test_items_carry_a_lease(self, logger):
        prune_conflicts = _make_prune_conflicts()
        service, _ = self._service(logger, prune_conflicts, _STALE)

        result = await service.get_bound_launch_options()

        assert result["success"] is True
        assert result["prune_lease_token"].startswith("installed_reconcile:")
        assert prune_conflicts.conflicting_operations == 1

    async def test_the_lease_is_taken_while_the_calls_operation_still_holds(self, logger, monkeypatch):
        """No cleanup can start between the call's operation and the lease that outlasts it."""
        prune_conflicts = _make_prune_conflicts()
        service, _ = self._service(logger, prune_conflicts, _STALE)
        seen = _record_operations_at_lease(prune_conflicts, monkeypatch)

        await service.get_bound_launch_options()

        assert seen == [["get_bound_launch_options"]]

    async def test_no_items_carry_no_lease(self, logger):
        prune_conflicts = _make_prune_conflicts()
        service, _ = self._service(logger, prune_conflicts, {1001: "1001"})

        assert await service.get_bound_launch_options() == {
            "success": True,
            "items": [],
            "prune_lease_token": None,
        }
        assert prune_conflicts.conflicting_operations == 0

    async def test_a_running_cleanup_refuses_it_before_the_file_is_read(self, logger):
        prune_conflicts = _make_prune_conflicts()
        prune_conflicts.register_run("held-run")
        service, steam = self._service(logger, prune_conflicts, _STALE)

        with _refused_by_conflict_rule("prune_active"):
            await service.get_bound_launch_options()

        assert steam.reads == 0
        assert prune_conflicts.conflicting_operations == 0
