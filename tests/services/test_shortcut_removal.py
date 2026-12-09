"""Tests for ShortcutRemovalService."""

import asyncio
import json
import sqlite3
import threading
from unittest.mock import MagicMock

import pytest
from _factories import (
    _make_conflict_rules,
    _make_prune_conflicts,
    _record_operations_at_lease,
    _refused_by_conflict_rule,
)
from fakes.fake_shortcut_artwork_job import FakeShortcutArtworkJob
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.running_loop import running_loop

from adapters.steam_config import SteamConfigAdapter
from domain.rom import Rom
from services.shortcut_removal import ShortcutRemovalService, ShortcutRemovalServiceConfig

_PLATFORM_NAMES_KEY = "platform_names"


def _seed_rom(uow, rom_id, *, app_id, platform_slug="n64", name="Game", cover_path=None):
    """Insert a bound (app_id set) or unbound (app_id None) ROM into the fake UoW."""
    rom = Rom(
        rom_id=rom_id,
        platform_slug=platform_slug,
        platform_fs_slug=platform_slug,
        name=name,
        fs_name=f"{name}.z64",
        shortcut_app_id=app_id,
        last_synced_at="2025-01-01T00:00:00",
        cover_path=cover_path,
    )
    with uow:
        uow.roms.save(rom)


def _seed_platform_names(uow, mapping):
    with uow:
        uow.kv_config.set(_PLATFORM_NAMES_KEY, json.dumps(mapping))


def _seed_stamp(uow, slug, *, at="2025-01-01T00:00:00", rom_count=100):
    """Persist a per-platform completion stamp (ADR-0023) into the fake UoW."""
    from domain.platform_sync_state import PlatformSyncState

    with uow:
        uow.platform_sync_state.save(PlatformSyncState.stamp(platform_folder=slug, at=at, rom_count=rom_count))


def _skip_revoked(uow, slug):
    """The stamp's ``skip_revoked`` flag, or ``None`` when *slug* has no stamp at all."""
    with uow:
        stamp = uow.platform_sync_state.get(slug)
    return None if stamp is None else stamp.skip_revoked


def _seed_collection_stamp(uow, cid, kind, *, member_rom_ids):
    """Persist a per-collection completion stamp (#742) into the fake UoW."""
    from domain.collection_sync_state import CollectionSyncState

    with uow:
        uow.collection_sync_state.save(
            CollectionSyncState.stamp(
                collection_id=cid,
                collection_kind=kind,
                updated_at="2025-01-01T00:00:00",
                completed_at="2025-01-01T00:05:00",
                rom_count=len(member_rom_ids),
                member_rom_ids=member_rom_ids,
            )
        )


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def uow_factory(uow) -> FakeUnitOfWorkFactory:
    return FakeUnitOfWorkFactory(uow)


@pytest.fixture
def steam_config(logger, home):
    return SteamConfigAdapter(user_home=str(home), logger=logger)


@pytest.fixture
def artwork_remover_mock():
    return MagicMock()


@pytest.fixture
def prune_conflicts():
    return _make_prune_conflicts()


@pytest.fixture
def artwork_job():
    return FakeShortcutArtworkJob()


@pytest.fixture
def svc(steam_config, artwork_remover_mock, uow_factory, logger, prune_conflicts, artwork_job):
    return ShortcutRemovalService(
        config=ShortcutRemovalServiceConfig(
            steam_config=steam_config,
            loop=running_loop(),
            logger=logger,
            artwork_remover=artwork_remover_mock,
            uow_factory=uow_factory,
            conflict_rules=_make_conflict_rules(prune_conflicts=prune_conflicts),
            held_claims=prune_conflicts.held_claims,
            artwork_job=artwork_job,
        ),
    )


@pytest.fixture(autouse=True)
async def _set_event_loop(svc):
    svc._loop = asyncio.get_running_loop()


# ── TestRemoveAllShortcuts ────────────────────────────────────────────────────


class TestRemoveAllShortcuts:
    @pytest.mark.asyncio
    async def test_returns_app_ids_and_rom_ids(self, svc, uow):
        _seed_rom(uow, 10, app_id=1001, name="Game A")
        _seed_rom(uow, 20, app_id=1002, name="Game B")
        _seed_rom(uow, 30, app_id=None, name="Game C")  # unbound — no Steam app

        result = await svc.remove_all_shortcuts()
        assert result["success"] is True
        assert set(result["app_ids"]) == {1001, 1002}
        assert set(result["rom_ids"]) == {"10", "20", "30"}

    @pytest.mark.asyncio
    async def test_empty_registry(self, svc):
        result = await svc.remove_all_shortcuts()
        assert result["success"] is True
        assert result["app_ids"] == []
        assert result["rom_ids"] == []

    @pytest.mark.asyncio
    async def test_does_not_unbind_roms(self, svc, uow):
        """remove_all_shortcuts just returns data; unbinding happens in report_removal_results."""
        _seed_rom(uow, 10, app_id=1001, name="Game A")
        await svc.remove_all_shortcuts()
        with uow:
            assert uow.roms.get(10).shortcut_app_id == 1001


# ── TestRemovePlatformShortcuts ───────────────────────────────────────────────


class TestRemovePlatformShortcuts:
    @pytest.mark.asyncio
    async def test_returns_matching_platform_entries(self, svc, uow):
        _seed_platform_names(uow, {"n64": "Nintendo 64", "snes": "Super Nintendo"})
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64", name="Mario 64")
        _seed_rom(uow, 20, app_id=1002, platform_slug="n64", name="Zelda OOT")
        _seed_rom(uow, 30, app_id=1003, platform_slug="snes", name="DKC")

        result = await svc.remove_platform_shortcuts("n64")
        assert result["success"] is True
        assert set(result["app_ids"]) == {1001, 1002}
        assert set(result["rom_ids"]) == {"10", "20"}
        assert result["platform_name"] == "Nintendo 64"

    @pytest.mark.asyncio
    async def test_excludes_unbound_rows(self, svc, uow):
        """Unbound (NULL shortcut_app_id) ROMs carry no Steam app id."""
        _seed_platform_names(uow, {"n64": "Nintendo 64"})
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64", name="Mario 64")
        _seed_rom(uow, 20, app_id=None, platform_slug="n64", name="Unbound")

        result = await svc.remove_platform_shortcuts("n64")
        assert result["app_ids"] == [1001]
        assert set(result["rom_ids"]) == {"10", "20"}

    @pytest.mark.asyncio
    async def test_platform_with_no_roms(self, svc, uow):
        """A slug with no synced ROMs returns empty sets and degrades the name to the slug."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64", name="Mario 64")

        result = await svc.remove_platform_shortcuts("gba")
        assert result["success"] is True
        assert result["app_ids"] == []
        assert result["rom_ids"] == []
        assert result["platform_name"] == "gba"

    @pytest.mark.asyncio
    async def test_degrades_to_slug_when_name_cache_missing(self, svc, uow):
        """Offline (no cached name) → display name falls back to the bare slug."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64", name="Mario 64")

        result = await svc.remove_platform_shortcuts("n64")
        assert result["success"] is True
        assert result["app_ids"] == [1001]
        assert result["platform_name"] == "n64"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("blob", ["not json at all {", '"a json string, not a dict"', "[1, 2, 3]"])
    async def test_degrades_to_slug_when_name_cache_corrupt(self, svc, uow, blob):
        """A corrupt / non-dict ``platform_names`` blob decodes to ``{}`` so the
        display name degrades to the slug (bad-path for the decode guard)."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64", name="Mario 64")
        with uow:
            uow.kv_config.set(_PLATFORM_NAMES_KEY, blob)

        result = await svc.remove_platform_shortcuts("n64")
        assert result["success"] is True
        assert result["app_ids"] == [1001]
        assert result["platform_name"] == "n64"

    @pytest.mark.asyncio
    async def test_does_not_unbind_roms(self, svc, uow):
        """remove_platform_shortcuts just returns data; unbinding happens in report_removal_results."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64", name="Mario 64")

        await svc.remove_platform_shortcuts("n64")
        with uow:
            assert uow.roms.get(10).shortcut_app_id == 1001

    @pytest.mark.asyncio
    async def test_a_failed_database_read_arrives_as_a_transport_error(self, svc):
        """Nothing but the database can fail the read, and a database failure is not a refusal: it propagates."""
        mock_loop = MagicMock()
        mock_loop.run_in_executor = MagicMock(side_effect=sqlite3.OperationalError("database is locked"))
        svc._loop = mock_loop

        coro = svc.remove_platform_shortcuts("n64")
        with pytest.raises(sqlite3.OperationalError):
            await coro


# ── TestReportRemovalResults ──────────────────────────────────────────────────


class TestReportRemovalResults:
    @pytest.mark.asyncio
    async def test_unbinds_removed_roms_but_keeps_rows(self, svc, uow):
        _seed_rom(uow, 10, app_id=1001, name="Game A")
        _seed_rom(uow, 20, app_id=1002, name="Game B")

        result = await svc.report_removal_results([10, 20], None)
        assert result["success"] is True
        with uow:
            rom10 = uow.roms.get(10)
            rom20 = uow.roms.get(20)
        # Rows survive (ADR-0007), only the Steam link is cleared.
        assert rom10 is not None and rom10.shortcut_app_id is None
        assert rom20 is not None and rom20.shortcut_app_id is None
        assert uow.committed is True

    @pytest.mark.asyncio
    async def test_partial_removal_leaves_others_bound(self, svc, uow):
        _seed_rom(uow, 10, app_id=1001, name="Game A")
        _seed_rom(uow, 20, app_id=1002, name="Game B")

        await svc.report_removal_results([10], None)
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None
            assert uow.roms.get(20).shortcut_app_id == 1002

    @pytest.mark.asyncio
    async def test_already_unbound_rom_is_skipped(self, svc, uow):
        """A NULL-app_id row is left untouched (no Steam Input reset, no re-save)."""
        _seed_rom(uow, 10, app_id=None, name="Already Unbound")

        result = await svc.report_removal_results([10], None)
        assert result["success"] is True
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None

    @pytest.mark.asyncio
    async def test_missing_rom_is_skipped(self, svc, uow):
        """A rom_id with no row in SQLite is ignored, not an error."""
        _seed_rom(uow, 10, app_id=1001, name="Game A")

        result = await svc.report_removal_results([99], None)
        assert result["success"] is True
        with uow:
            assert uow.roms.get(10).shortcut_app_id == 1001

    @pytest.mark.asyncio
    async def test_cleans_up_artwork_via_callback(self, svc, uow, steam_config, artwork_remover_mock, tmp_path):
        grid_dir = tmp_path / "grid"
        grid_dir.mkdir()
        steam_config.grid_dir = lambda: str(grid_dir)
        _seed_rom(uow, 10, app_id=1001, name="Game A", cover_path="/covers/10.png")

        await svc.report_removal_results([10], None)
        artwork_remover_mock.remove_artwork_files.assert_called_once()
        call = artwork_remover_mock.remove_artwork_files.call_args
        assert call.args[0] == str(grid_dir)
        assert call.args[1] == 10
        assert call.args[2]["cover_path"] == "/covers/10.png"
        assert call.args[2]["app_id"] == 1001


class TestReportSyncRemovals:
    """After the panel saw the shortcuts a sync removed gone from Steam (#2645 D2, #2653 D1)."""

    @pytest.mark.asyncio
    async def test_resets_steam_input_for_the_removed_app_ids(self, svc, steam_config):
        steam_config.set_steam_input_config = MagicMock()

        result = await svc.report_sync_removals([], [{"rom_id": 10, "app_id": 1001}, {"rom_id": 20, "app_id": 1002}])

        assert result["success"] is True
        steam_config.set_steam_input_config.assert_called_once_with([1001, 1002], mode="default")

    @pytest.mark.asyncio
    async def test_a_steam_input_write_that_fails_still_sweeps_the_grid(
        self, svc, steam_config, artwork_remover_mock, tmp_path
    ):
        steam_config.set_steam_input_config = MagicMock(side_effect=OSError("VDF write failed"))
        steam_config.grid_dir = lambda: str(tmp_path)

        result = await svc.report_sync_removals([], [{"rom_id": 10, "app_id": 1001}])

        assert result["success"] is True
        artwork_remover_mock.remove_grid_images.assert_called_once_with(str(tmp_path), 1001)

    @pytest.mark.asyncio
    async def test_unbinds_the_reported_row_and_leaves_the_cover_cache(
        self, svc, uow, steam_config, artwork_remover_mock, tmp_path
    ):
        """The run's finalize kept the binding; the report clears it. The per-ROM cover cache stays the ROM's."""
        steam_config.set_steam_input_config = MagicMock()
        steam_config.grid_dir = lambda: str(tmp_path)
        _seed_rom(uow, 10, app_id=1001, name="Game A", cover_path="/covers/10.png")

        await svc.report_sync_removals([], [{"rom_id": 10, "app_id": 1001}])

        with uow:
            assert uow.roms.get(10).shortcut_app_id is None
        artwork_remover_mock.remove_artwork_files.assert_not_called()

    @pytest.mark.asyncio
    async def test_the_artwork_job_is_stopped_and_asked_for_again(self, svc, steam_config, artwork_job):
        steam_config.set_steam_input_config = MagicMock()

        await svc.report_sync_removals([], [{"rom_id": 10, "app_id": 1001}])

        assert (artwork_job.removal_stops, artwork_job.requests) == (1, [False])

    @pytest.mark.asyncio
    async def test_a_stale_removal_is_unbound_with_no_steam_input_reset_and_no_grid_sweep(
        self, svc, uow, steam_config, artwork_remover_mock, tmp_path
    ):
        steam_config.set_steam_input_config = MagicMock()
        steam_config.grid_dir = lambda: str(tmp_path)
        _seed_rom(uow, 10, app_id=1001, name="Game A")

        result = await svc.report_sync_removals([{"rom_id": 10, "app_id": 1001}], [])

        assert result["unbound_count"] == 1
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None
        steam_config.set_steam_input_config.assert_not_called()
        artwork_remover_mock.remove_grid_images.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_row_bound_to_another_shortcut_since_keeps_it(self, svc, uow, steam_config):
        """Compare-and-unbind: a later run bound the row to a new shortcut before the report arrived."""
        steam_config.set_steam_input_config = MagicMock()
        _seed_rom(uow, 10, app_id=2002, name="Game A")
        _seed_rom(uow, 20, app_id=None, name="Game B")

        result = await svc.report_sync_removals(
            [{"rom_id": 10, "app_id": 1001}, {"rom_id": 20, "app_id": 1002}, {"rom_id": 99, "app_id": 9900}], []
        )

        assert result == {"success": True, "unbound_count": 0, "message": "Unbound 0 removed shortcuts"}
        with uow:
            assert (uow.roms.get(10).shortcut_app_id, uow.roms.get(20).shortcut_app_id) == (2002, None)

    @pytest.mark.asyncio
    async def test_the_report_neither_revokes_a_skip_nor_deletes_a_collection_stamp(self, svc, uow, steam_config):
        """The run's finalize settled both when it emitted the removal."""
        steam_config.set_steam_input_config = MagicMock()
        _seed_rom(uow, 10, app_id=1001, name="Game A", platform_slug="snes")
        _seed_stamp(uow, "snes")
        _seed_collection_stamp(uow, "7", "standard", member_rom_ids=(10,))

        await svc.report_sync_removals([{"rom_id": 10, "app_id": 1001}], [])

        assert _skip_revoked(uow, "snes") is False
        with uow:
            assert uow.collection_sync_state.get("7", "standard") is not None


class TestConvergedRemovalSweepsTheGrid:
    """Integration: the report drives the real ArtworkService's grid sweep."""

    @pytest.mark.asyncio
    async def test_every_grid_image_of_the_removed_shortcut_goes_and_the_cover_cache_stays(
        self, uow, steam_config, tmp_path, logger
    ):
        from domain.artwork_paths import cache_filename

        _seed_rom(uow, 10, app_id=100001, name="Game A")
        grid_dir = tmp_path / "grid"
        grid_dir.mkdir()
        removed = [grid_dir / name for name in ("100001p.png", "100001.jpg", "100001_hero.png", "100001_logo.png")]
        kept = grid_dir / "100002p.png"
        for path in [*removed, kept]:
            path.write_text("fake")
        cache = tmp_path / "covers" / cache_filename(10)
        cache.parent.mkdir()
        cache.write_text("cover")
        steam_config.grid_dir = lambda: str(grid_dir)
        steam_config.set_steam_input_config = MagicMock()

        svc = _artwork_integration_service(uow, steam_config, tmp_path, logger)
        await svc.report_sync_removals([], [{"rom_id": 10, "app_id": 100001}])

        assert [path.exists() for path in removed] == [False] * len(removed)
        assert kept.exists()
        assert cache.exists()


# ── TestReconcileLiveShortcuts ────────────────────────────────────────────────


class TestReconcileLiveShortcuts:
    @pytest.mark.asyncio
    async def test_unbinds_appid_absent_from_live_set(self, svc, uow):
        """A bound appId not in the live Steam set is unbound; present ones survive."""
        _seed_rom(uow, 10, app_id=100, name="Game A")
        _seed_rom(uow, 20, app_id=200, name="Game B")
        _seed_rom(uow, 30, app_id=300, name="Game C")

        result = await svc.reconcile_live_shortcuts([100, 200])
        assert result["success"] is True
        assert result["unbound_count"] == 1
        assert isinstance(result["message"], str)
        with uow:
            assert uow.roms.get(10).shortcut_app_id == 100
            assert uow.roms.get(20).shortcut_app_id == 200
            # 300 was deleted from Steam → unbound (row kept, link cleared).
            assert uow.roms.get(30).shortcut_app_id is None

    @pytest.mark.asyncio
    async def test_all_present_leaves_everything_bound(self, svc, uow):
        """When the live set covers every binding nothing is unbound."""
        _seed_rom(uow, 10, app_id=100, name="Game A")
        _seed_rom(uow, 20, app_id=200, name="Game B")

        result = await svc.reconcile_live_shortcuts([100, 200, 999])
        assert result["success"] is True
        assert result["unbound_count"] == 0
        with uow:
            assert uow.roms.get(10).shortcut_app_id == 100
            assert uow.roms.get(20).shortcut_app_id == 200

    @pytest.mark.asyncio
    async def test_empty_live_set_unbinds_all_bound(self, svc, uow):
        """An empty live set means the scan found zero RomM shortcuts → unbind every binding.

        This is the correct semantic: the frontend only calls this when its scan
        actually ran (Steam's store was readable), so [] is a real "they're all
        gone" signal. The rows survive (ADR-0007); the next sync recreates them.
        """
        _seed_rom(uow, 10, app_id=100, name="Game A")
        _seed_rom(uow, 20, app_id=200, name="Game B")

        result = await svc.reconcile_live_shortcuts([])
        assert result["success"] is True
        assert result["unbound_count"] == 2
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None
            assert uow.roms.get(20).shortcut_app_id is None

    @pytest.mark.asyncio
    async def test_already_unbound_rows_ignored(self, svc, uow):
        """NULL-app_id rows are not counted and never re-saved (no churn)."""
        _seed_rom(uow, 10, app_id=None, name="Already Unbound")
        _seed_rom(uow, 20, app_id=200, name="Bound But Live")

        result = await svc.reconcile_live_shortcuts([200])
        assert result["success"] is True
        assert result["unbound_count"] == 0
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None
            assert uow.roms.get(20).shortcut_app_id == 200

    @pytest.mark.asyncio
    async def test_string_app_ids_coerced_and_matched(self, svc, uow):
        """Frontend-serialized string appIds match numeric bindings (no spurious unbind)."""
        _seed_rom(uow, 10, app_id=100, name="Game A")

        result = await svc.reconcile_live_shortcuts(["100"])
        assert result["unbound_count"] == 0
        with uow:
            assert uow.roms.get(10).shortcut_app_id == 100

    @pytest.mark.asyncio
    async def test_non_numeric_live_entry_dropped(self, svc, uow):
        """A non-numeric live entry can never match, so it never blocks an unbind and never crashes."""
        _seed_rom(uow, 10, app_id=100, name="Game A")
        _seed_rom(uow, 20, app_id=200, name="Game B")

        result = await svc.reconcile_live_shortcuts(["junk", 200])
        assert result["success"] is True
        # 100 absent from the (sanitized) live set {200} → unbound; 200 survives.
        assert result["unbound_count"] == 1
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None
            assert uow.roms.get(20).shortcut_app_id == 200

    @pytest.mark.asyncio
    async def test_empty_registry(self, svc):
        """No ROMs at all → nothing to unbind, canonical success shape."""
        result = await svc.reconcile_live_shortcuts([100, 200])
        assert result["success"] is True
        assert result["unbound_count"] == 0

    @pytest.mark.asyncio
    async def test_a_failed_database_write_arrives_as_a_transport_error(self, svc):
        """Nothing but the database can fail the reconcile, and a database failure is not a refusal: it propagates."""
        mock_loop = MagicMock()
        mock_loop.run_in_executor = MagicMock(side_effect=sqlite3.OperationalError("database is locked"))
        svc._loop = mock_loop

        coro = svc.reconcile_live_shortcuts([100])
        with pytest.raises(sqlite3.OperationalError):
            await coro


# ── TestRemovalCleansUpArtwork ────────────────────────────────────────────────


class TestRemovalCleansUpArtwork:
    """Integration: report_removal_results drives the real ArtworkService remover."""

    @pytest.mark.asyncio
    async def test_removes_app_id_artwork(self, uow, steam_config, tmp_path, logger):
        grid_dir = tmp_path / "grid"
        grid_dir.mkdir()
        art_file = grid_dir / "100001p.png"
        art_file.write_text("fake")

        _seed_rom(uow, 10, app_id=100001, name="Game A")
        steam_config.grid_dir = lambda: str(grid_dir)

        svc = _artwork_integration_service(uow, steam_config, tmp_path, logger)
        await svc.report_removal_results([10], None)
        assert not art_file.exists()

    @pytest.mark.asyncio
    async def test_removes_staging_leftover(self, uow, steam_config, tmp_path, logger):
        grid_dir = tmp_path / "grid"
        grid_dir.mkdir()
        staging = grid_dir / "romm_10_cover.png"
        staging.write_text("fake")

        _seed_rom(uow, 10, app_id=100001, name="Game A")
        steam_config.grid_dir = lambda: str(grid_dir)

        svc = _artwork_integration_service(uow, steam_config, tmp_path, logger)
        await svc.report_removal_results([10], None)
        assert not staging.exists()


def _artwork_integration_service(uow, steam_config, tmp_path, logger) -> ShortcutRemovalService:
    """Wire a ShortcutRemovalService backed by the real ArtworkService remover."""
    from fakes.fake_unit_of_work import FakeUnitOfWorkFactory

    from adapters.cover_art_file_store import CoverArtFileStoreAdapter
    from services.artwork import ArtworkOrphanSweep, ArtworkOrphanSweepConfig, ArtworkService, ArtworkServiceConfig

    file_store = CoverArtFileStoreAdapter()
    cover_cache_dir = str(tmp_path / "covers")
    artwork_svc = ArtworkService(
        config=ArtworkServiceConfig(
            romm_api=MagicMock(),
            steam_config=steam_config,
            cover_art_file_store=file_store,
            cover_cache_dir=cover_cache_dir,
            loop=asyncio.get_running_loop(),
            logger=logger,
            get_pending_sync=dict,
            uow_factory=FakeUnitOfWorkFactory(uow),
            conflict_rules=_make_conflict_rules(),
            orphan_sweep=ArtworkOrphanSweep(
                config=ArtworkOrphanSweepConfig(
                    steam_config=steam_config,
                    cover_art_file_store=file_store,
                    cover_cache_dir=cover_cache_dir,
                    loop=asyncio.get_running_loop(),
                    logger=logger,
                    uow_factory=FakeUnitOfWorkFactory(uow),
                ),
            ),
        ),
    )
    svc = ShortcutRemovalService(
        config=ShortcutRemovalServiceConfig(
            steam_config=steam_config,
            loop=asyncio.get_running_loop(),
            logger=logger,
            artwork_remover=artwork_svc,
            uow_factory=FakeUnitOfWorkFactory(uow),
            conflict_rules=_make_conflict_rules(),
            held_claims=tuple,
            artwork_job=FakeShortcutArtworkJob(),
        ),
    )
    svc._loop = asyncio.get_running_loop()
    return svc


# ── TestReportRemovalSteamInputCleanup ────────────────────────────────────────


class TestReportRemovalRevokesSkips:
    """Bulk shortcut removals must revoke the skip (ADR-0023) of every platform they
    touch, or the next sync's incremental-skip gate skips the platform wholesale and
    never recreates the removed shortcuts (#1025). The stamp itself stays, because
    removed-game discovery still reads its fetch generation."""

    @pytest.mark.asyncio
    async def test_remove_all_revokes_every_touched_platform_skip(self, svc, uow):
        """remove-all reports ROMs across all platforms → each touched slug's skip is
        revoked; a platform with no removed ROM keeps its skip."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64")
        _seed_rom(uow, 20, app_id=1002, platform_slug="snes")
        _seed_stamp(uow, "n64")
        _seed_stamp(uow, "snes")
        _seed_stamp(uow, "gba")  # no ROM removed for gba

        await svc.report_removal_results([10, 20], None)

        assert _skip_revoked(uow, "n64") is True
        assert _skip_revoked(uow, "snes") is True
        assert _skip_revoked(uow, "gba") is False

    @pytest.mark.asyncio
    async def test_per_platform_removal_revokes_only_that_platform_skip(self, svc, uow):
        """A per-platform removal (the Library page's Platforms tab) reports only
        that platform's ROMs, so only its skip is revoked — sibling platforms are untouched."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64")
        _seed_rom(uow, 11, app_id=1003, platform_slug="n64")
        _seed_rom(uow, 20, app_id=1002, platform_slug="snes")
        _seed_stamp(uow, "n64")
        _seed_stamp(uow, "snes")

        await svc.report_removal_results([10, 11], None)

        assert _skip_revoked(uow, "n64") is True
        assert _skip_revoked(uow, "snes") is False

    @pytest.mark.asyncio
    async def test_already_unbound_removed_rom_still_revokes_the_skip(self, svc, uow):
        """remove-all reports every rom_id, including already-unbound siblings; the
        platform is still being wiped, so its skip must go even when this row had no
        binding to clear."""
        _seed_rom(uow, 10, app_id=None, platform_slug="n64")
        _seed_stamp(uow, "n64")

        await svc.report_removal_results([10], None)

        assert _skip_revoked(uow, "n64") is True

    @pytest.mark.asyncio
    async def test_missing_rom_leaves_skips_untouched(self, svc, uow):
        """A rom_id with no row contributes no platform, so no skip is revoked."""
        _seed_stamp(uow, "n64")

        await svc.report_removal_results([99], None)

        assert _skip_revoked(uow, "n64") is False


class TestReconcileRevokesSkips:
    """A shortcut deleted through Steam's own UI unbinds its row; its platform's skip
    must be revoked too so the next sync recreates the shortcut instead of skipping the
    platform (completing #1046 under the persisted-count skip)."""

    @pytest.mark.asyncio
    async def test_reconcile_revokes_the_skips_of_unbound_platforms_only(self, svc, uow):
        _seed_rom(uow, 10, app_id=100, platform_slug="n64")
        _seed_rom(uow, 20, app_id=200, platform_slug="snes")
        _seed_stamp(uow, "n64")
        _seed_stamp(uow, "snes")

        # Live set covers snes (200) but not n64 (100) → only n64 is unbound.
        result = await svc.reconcile_live_shortcuts([200])
        assert result["unbound_count"] == 1

        assert _skip_revoked(uow, "n64") is True
        assert _skip_revoked(uow, "snes") is False

    @pytest.mark.asyncio
    async def test_reconcile_keeps_the_skip_when_nothing_unbound(self, svc, uow):
        """When every binding is still live nothing is unbound, so no skip is revoked."""
        _seed_rom(uow, 10, app_id=100, platform_slug="n64")
        _seed_stamp(uow, "n64")

        result = await svc.reconcile_live_shortcuts([100])
        assert result["unbound_count"] == 0

        assert _skip_revoked(uow, "n64") is False


class TestRemovalInvalidatesCollectionStamps:
    """A removed shortcut that was a collection member must drop that collection's stamp
    (#742), or the collection's incremental skip rebuilds membership from a stale set and
    never recreates the removed shortcut. Surgical: only collections that contained a
    removed ROM lose their stamp."""

    @pytest.mark.asyncio
    async def test_removal_drops_only_collections_containing_a_removed_member(self, svc, uow):
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64")
        _seed_rom(uow, 20, app_id=1002, platform_slug="snes")
        # Collection A contains removed ROM 10; collection B does not.
        _seed_collection_stamp(uow, "7", "standard", member_rom_ids=(10, 99))
        _seed_collection_stamp(uow, "8", "smart", member_rom_ids=(20, 30))

        await svc.report_removal_results([10], None)
        with uow:
            assert uow.collection_sync_state.get("7", "standard") is None
            assert uow.collection_sync_state.get("8", "smart") is not None

    @pytest.mark.asyncio
    async def test_removal_with_no_collection_member_keeps_all_collection_stamps(self, svc, uow):
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64")
        _seed_collection_stamp(uow, "7", "standard", member_rom_ids=(50, 51))

        await svc.report_removal_results([10], None)
        with uow:
            assert uow.collection_sync_state.get("7", "standard") is not None

    @pytest.mark.asyncio
    async def test_already_unbound_removed_member_still_invalidates_collection_stamp(self, svc, uow):
        """remove-all reports every rom_id (bound or not); an unbound member of a
        collection still means that collection lost a shortcut → drop its stamp."""
        _seed_rom(uow, 10, app_id=None, platform_slug="n64")
        _seed_collection_stamp(uow, "7", "standard", member_rom_ids=(10,))

        await svc.report_removal_results([10], None)
        with uow:
            assert uow.collection_sync_state.get("7", "standard") is None

    @pytest.mark.asyncio
    async def test_reconcile_drops_collection_stamp_of_unbound_member(self, svc, uow):
        _seed_rom(uow, 10, app_id=100, platform_slug="n64")
        _seed_rom(uow, 20, app_id=200, platform_slug="snes")
        _seed_collection_stamp(uow, "7", "standard", member_rom_ids=(10,))
        _seed_collection_stamp(uow, "8", "standard", member_rom_ids=(20,))

        # Live set covers snes (200) but not n64 (100) → only ROM 10 is unbound.
        result = await svc.reconcile_live_shortcuts([200])
        assert result["unbound_count"] == 1
        with uow:
            assert uow.collection_sync_state.get("7", "standard") is None
            assert uow.collection_sync_state.get("8", "standard") is not None

    @pytest.mark.asyncio
    async def test_reconcile_keeps_collection_stamp_when_nothing_unbound(self, svc, uow):
        _seed_rom(uow, 10, app_id=100, platform_slug="n64")
        _seed_collection_stamp(uow, "7", "standard", member_rom_ids=(10,))

        result = await svc.reconcile_live_shortcuts([100])
        assert result["unbound_count"] == 0
        with uow:
            assert uow.collection_sync_state.get("7", "standard") is not None


class TestReportRemovalSteamInputCleanup:
    @pytest.mark.asyncio
    async def test_cleans_up_steam_input_config(self, svc, uow, steam_config):
        steam_config.grid_dir = lambda: None
        _seed_rom(uow, 10, app_id=1001, name="Game A")

        steam_config.set_steam_input_config = MagicMock()
        await svc.report_removal_results([10], None)
        steam_config.set_steam_input_config.assert_called_once_with([1001], mode="default")

    @pytest.mark.asyncio
    async def test_skips_steam_input_for_unbound_rom(self, svc, uow, steam_config):
        """Unbound rows contribute no app_id, so Steam Input reset is not invoked."""
        steam_config.grid_dir = lambda: None
        _seed_rom(uow, 10, app_id=None, name="Unbound")

        steam_config.set_steam_input_config = MagicMock()
        await svc.report_removal_results([10], None)
        steam_config.set_steam_input_config.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_steam_input_exception(self, svc, uow, steam_config):
        steam_config.grid_dir = lambda: None
        _seed_rom(uow, 10, app_id=1001, name="Game A")

        steam_config.set_steam_input_config = MagicMock(side_effect=Exception("VDF write failed"))

        # Should not raise, and the ROM is still unbound despite the cleanup failure.
        result = await svc.report_removal_results([10], None)
        assert result["success"] is True
        with uow:
            assert uow.roms.get(10).shortcut_app_id is None


# ── TestTheRemovalLease ───────────────────────────────────────────────────────


class TestTheRemovalLease:
    """A removal set the frontend acts on carries a ``shortcut_removal`` lease.

    ``report_removal_results`` gives it back.
    """

    async def test_a_removal_set_naming_a_shortcut_carries_a_lease(self, svc, uow, prune_conflicts):
        _seed_rom(uow, 10, app_id=1001)

        result = await svc.remove_all_shortcuts()

        assert result["prune_lease_token"].startswith("shortcut_removal:")
        assert prune_conflicts.conflicting_operations == 1

    async def test_a_platform_removal_set_naming_a_shortcut_carries_a_lease(self, svc, uow, prune_conflicts):
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64")

        result = await svc.remove_platform_shortcuts("n64")

        assert result["prune_lease_token"].startswith("shortcut_removal:")
        assert prune_conflicts.conflicting_operations == 1

    @pytest.mark.parametrize(
        ("endpoint", "call"),
        [
            ("remove_all_shortcuts", lambda svc: svc.remove_all_shortcuts()),
            ("remove_platform_shortcuts", lambda svc: svc.remove_platform_shortcuts("n64")),
        ],
    )
    async def test_the_lease_is_taken_while_the_removals_operation_still_holds(
        self, svc, uow, prune_conflicts, monkeypatch, endpoint, call
    ):
        """No cleanup can start between the removal's operation and the lease that outlasts it."""
        _seed_rom(uow, 10, app_id=1001, platform_slug="n64")
        seen = _record_operations_at_lease(prune_conflicts, monkeypatch)

        await call(svc)

        assert seen == [[endpoint]]

    async def test_a_removal_set_naming_no_shortcut_carries_none(self, svc, uow, prune_conflicts):
        _seed_rom(uow, 10, app_id=None)

        result = await svc.remove_all_shortcuts()

        assert result["success"] is True
        assert "prune_lease_token" not in result
        assert prune_conflicts.conflicting_operations == 0

    async def test_a_failed_platform_read_takes_no_lease(self, svc, prune_conflicts):
        def _raise(_slug):
            raise RuntimeError("database is gone")

        svc._remove_platform_shortcuts_io = _raise

        coro = svc.remove_platform_shortcuts("n64")
        with pytest.raises(RuntimeError):
            await coro

        assert prune_conflicts.conflicting_operations == 0

    async def test_a_refused_removal_carries_none(self, svc, uow, prune_conflicts):
        _seed_rom(uow, 10, app_id=1001)
        prune_conflicts.register_run("held-run")

        with _refused_by_conflict_rule("prune_active"):
            await svc.remove_all_shortcuts()

        assert prune_conflicts.conflicting_operations == 0

    async def test_reporting_the_results_releases_the_lease(self, svc, uow, prune_conflicts):
        _seed_rom(uow, 10, app_id=1001)
        token = (await svc.remove_all_shortcuts())["prune_lease_token"]

        await svc.report_removal_results([10], token)

        assert prune_conflicts.conflicting_operations == 0

    async def test_the_lease_is_released_when_the_unbind_raises(self, svc, uow, prune_conflicts):
        _seed_rom(uow, 10, app_id=1001)
        token = (await svc.remove_all_shortcuts())["prune_lease_token"]

        def _raise(_ids):
            raise RuntimeError("database is gone")

        svc._report_removal_results_io = _raise

        with pytest.raises(RuntimeError, match="database is gone"):
            await svc.report_removal_results([10], token)

        assert prune_conflicts.conflicting_operations == 0

    async def test_a_report_without_a_token_releases_nothing(self, svc, prune_conflicts, monkeypatch):
        """The panel sends ``null`` when it held no lease; that is no token, not the token ``"None"``."""
        released: list[str] = []
        release = prune_conflicts.release_lease

        async def _recording_release(token: str) -> None:
            released.append(token)
            await release(token)

        monkeypatch.setattr(prune_conflicts, "release_lease", _recording_release)

        await svc.report_removal_results([], None)

        assert released == []

    @pytest.mark.asyncio
    async def test_report_removal_results_holds_prune_claim(self, svc, prune_conflicts):
        held_during_report: list[list[str]] = []
        orig_io = svc._report_removal_results_io

        def recording_io(ids):
            held_during_report.append([h.label for h in prune_conflicts._operations.values()])
            return orig_io(ids)

        svc._report_removal_results_io = recording_io
        await svc.report_removal_results([], None)
        assert held_during_report == [["report_removal_results"]]


# ── TestTheShortcutArtworkJob ─────────────────────────────────────────────────


class TestTheShortcutArtworkJob:
    """A removal stops the shortcut artwork job once its claim is held, and asks for it again once it is over."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("platform", [None, "n64"])
    async def test_the_job_is_stopped_once_the_removal_is_in_flight(self, svc, uow, artwork_job, platform):
        _seed_rom(uow, 10, app_id=1001)
        in_flight_at_stop: list[bool] = []

        async def stop_for_removal() -> None:
            in_flight_at_stop.append(svc.is_removal_in_flight())

        artwork_job.stop_for_removal = stop_for_removal

        if platform is None:
            await svc.remove_all_shortcuts()
        else:
            await svc.remove_platform_shortcuts(platform)

        assert in_flight_at_stop == [True]

    @pytest.mark.asyncio
    async def test_the_removal_stays_in_flight_until_its_report_and_then_asks_for_the_job(self, svc, uow, artwork_job):
        _seed_rom(uow, 10, app_id=1001)
        in_flight_at_request: list[bool] = []
        artwork_job.request_run = lambda **_options: in_flight_at_request.append(svc.is_removal_in_flight())

        answer = await svc.remove_all_shortcuts()
        assert svc.is_removal_in_flight() is True
        assert in_flight_at_request == []

        await svc.report_removal_results(["10"], answer["prune_lease_token"])

        assert svc.is_removal_in_flight() is False
        assert in_flight_at_request == [False]

    @pytest.mark.asyncio
    async def test_a_report_stops_the_job_before_it_deletes_anything(self, svc, uow, artwork_job):
        _seed_rom(uow, 10, app_id=1001)
        steps: list[str] = []
        orig_io = svc._report_removal_results_io

        async def stop_for_removal() -> None:
            steps.append(f"stop in flight={svc.is_removal_in_flight()}")

        def recording_io(ids):
            steps.append("delete")
            return orig_io(ids)

        artwork_job.stop_for_removal = stop_for_removal
        svc._report_removal_results_io = recording_io

        await svc.report_removal_results(["10"], None)

        assert steps == ["stop in flight=True", "delete"]

    @pytest.mark.asyncio
    async def test_a_report_without_a_lease_keeps_the_job_yielding_while_it_deletes(self, svc, uow):
        _seed_rom(uow, 10, app_id=1001)
        deleting = threading.Event()
        release = threading.Event()
        orig_io = svc._report_removal_results_io

        def held_io(ids):
            deleting.set()
            if not release.wait(timeout=5):
                raise TimeoutError("test did not release the report")
            return orig_io(ids)

        svc._report_removal_results_io = held_io
        report = asyncio.create_task(svc.report_removal_results(["10"], None))
        assert await asyncio.get_running_loop().run_in_executor(None, deleting.wait, 5)

        in_flight_while_deleting = svc.is_removal_in_flight()
        release.set()
        await report

        assert in_flight_while_deleting is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("method", ["remove_all_shortcuts", "remove_platform_shortcuts"])
    async def test_a_removal_with_nothing_to_remove_asks_for_the_job_at_once(self, svc, artwork_job, method):
        if method == "remove_all_shortcuts":
            answer = await svc.remove_all_shortcuts()
        else:
            answer = await svc.remove_platform_shortcuts("n64")

        assert "prune_lease_token" not in answer
        assert artwork_job.removal_stops == 1
        assert artwork_job.requests == [False]
        assert svc.is_removal_in_flight() is False

    @pytest.mark.asyncio
    async def test_a_removal_that_fails_asks_for_the_job_again(self, svc, artwork_job):
        def broken_read():
            raise sqlite3.OperationalError("database is locked")

        svc._uow_factory = broken_read

        with pytest.raises(sqlite3.OperationalError):
            await svc.remove_all_shortcuts()

        assert artwork_job.removal_stops == 1
        assert artwork_job.requests == [False]
