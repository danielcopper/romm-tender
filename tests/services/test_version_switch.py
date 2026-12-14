"""Tests for VersionSwitchService — get_version_list (read) + switch_version (write)."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import threading
from typing import Any

import pytest
from _factories import (
    _make_conflict_rules,
    _make_install_bounds,
    _make_prune_conflicts,
    _record_operations_at_lease,
    _refused_by_conflict_rule,
)
from fakes.fake_retrodeck_folders import FakeRetroDeckFolders
from fakes.fake_romm_api import FakeRommApi
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.system_time import FakeClock

from domain.artwork_slot import ArtworkSlot
from domain.artwork_slot_choice import ArtworkSlotChoice
from domain.artwork_slot_handover import ArtworkSlotHandover
from domain.artwork_slot_outcome import ArtworkSlotOutcome
from domain.rom import Rom
from domain.rom_file import NoFileOnRomm
from domain.rom_install import InstallOrigin, RomInstall
from lib.errors import (
    NamedRefused,
    Refused,
    RommAuthError,
    RommConnectionError,
    RommNotFoundError,
    RommServerError,
    RommSSLError,
    RommTimeoutError,
)
from services.version_switch import UnsyncedSaves, VersionSwitchService, VersionSwitchServiceConfig, VersionVanished

_GROUP = "igdb:100:57"
_APP_ID = 42


class _FakeDriftProbe:
    """Stand-in for ``SaveService.check_local_drift`` (async, per rom_id)."""

    def __init__(self, *, drifted: bool = False) -> None:
        self.drifted = drifted
        self.calls: list[int] = []

    async def __call__(self, rom_id: int) -> dict[str, Any]:
        self.calls.append(rom_id)
        return {
            "drifted": self.drifted,
            "only_here": False,
            "stranding": "unsynced" if self.drifted else "none",
            "rom_id": rom_id,
        }


class _FakeReachabilityProbe:
    """Stand-in for ``ConnectionService.probe_reachability`` (async, no args)."""

    def __init__(self, *, online: bool = True) -> None:
        self.online = online
        self.calls = 0

    async def __call__(self) -> dict[str, Any]:
        self.calls += 1
        return {"online": self.online}


class _FakeActiveDownloads:
    """Stand-in for ``DownloadService.active_download_rom_ids`` (returns a set)."""

    def __init__(self, ids: set[int] | None = None) -> None:
        self.ids = set(ids or ())

    def __call__(self) -> set[int]:
        return set(self.ids)


def _seed_rom(
    uow: FakeUnitOfWork,
    *,
    rom_id: int,
    group_key: str | None = _GROUP,
    app_id: int | None = None,
    name: str | None = None,
    fs_name: str | None = None,
    regions: tuple[str, ...] = (),
    languages: tuple[str, ...] = (),
    revision: str = "",
    tags: tuple[str, ...] = (),
    is_main_sibling: bool = False,
    shortcut_applied: bool = False,
    has_file_on_disk: bool = True,
) -> None:
    uow.roms.save(
        Rom(
            rom_id=rom_id,
            platform_slug="snes",
            name=name or f"Game {rom_id}",
            fs_name=fs_name or f"game_{rom_id}.sfc",
            shortcut_app_id=app_id,
            last_synced_at="2026-01-01T00:00:00Z",
            sibling_group_key=group_key,
            regions=regions,
            languages=languages,
            revision=revision,
            tags=tags,
            is_main_sibling=is_main_sibling,
            shortcut_applied=shortcut_applied,
            has_file_on_disk=has_file_on_disk,
        )
    )


def _seed_install(
    uow: FakeUnitOfWork, rom_id: int, origin: InstallOrigin = InstallOrigin.DOWNLOADED, *, folder: str | None = None
) -> None:
    place = "/roms" if folder is None else f"{folder}/roms"
    uow.rom_installs.save(
        RomInstall(
            rom_id=rom_id,
            file_path=f"{place}/snes/game_{rom_id}.sfc",
            rom_dir=None,
            platform_slug="snes",
            system="snes",
            installed_at="2026-01-01T00:00:00Z",
            origin=origin,
            folder=folder,
        )
    )


@pytest.fixture
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def uow_factory(uow) -> FakeUnitOfWorkFactory:
    return FakeUnitOfWorkFactory(uow=uow)


@pytest.fixture
def romm() -> FakeRommApi:
    return FakeRommApi()


@pytest.fixture
def drift_probe() -> _FakeDriftProbe:
    return _FakeDriftProbe()


@pytest.fixture
def reachability_probe() -> _FakeReachabilityProbe:
    return _FakeReachabilityProbe()


@pytest.fixture
def active_downloads() -> _FakeActiveDownloads:
    return _FakeActiveDownloads()


@pytest.fixture
def prune_conflicts():
    return _make_prune_conflicts()


@pytest.fixture
def unreachable() -> dict[str, Refused]:
    """The Tender folders a test makes unreachable, each with the refusal a change under it waits with."""
    return {}


@pytest.fixture
def service(
    event_loop,
    uow_factory,
    romm,
    drift_probe,
    reachability_probe,
    active_downloads,
    prune_conflicts,
    unreachable,
) -> VersionSwitchService:
    return VersionSwitchService(
        config=VersionSwitchServiceConfig(
            loop=event_loop,
            logger=logging.getLogger("test_version_switch"),
            clock=FakeClock(),
            uow_factory=uow_factory,
            romm_api=romm,
            drift_probe=drift_probe,
            reachability_probe=reachability_probe,
            active_downloads=active_downloads,
            install_bounds=_make_install_bounds(FakeRetroDeckFolders(), uow_factory, unreachable=unreachable),
            conflict_rules=_make_conflict_rules(prune_conflicts=prune_conflicts),
        ),
    )


def _run(loop, coro):
    return loop.run_until_complete(coro)


def _refusal(loop, coro, refusal: type[Refused] = Refused) -> Refused:
    with pytest.raises(refusal) as refused:
        _run(loop, coro)
    return refused.value


def _romm_call_ids(romm: FakeRommApi, name: str) -> list[int]:
    return [int(args[0]) for called_name, args, _kwargs in romm.call_log if called_name == name]


# ── get_version_list ─────────────────────────────────────────────────────


class TestGetVersionList:
    def test_unknown_app_id_not_multi(self, event_loop, service):
        assert _run(event_loop, service.get_version_list(999)) == {
            "multi_version": False,
            "server_query_failed": False,
            "bound_vanished": False,
        }

    def test_solo_group_not_multi(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["multi_version"] is False
        assert result["server_query_failed"] is False
        assert result["bound_vanished"] is False
        assert result["bound_version"]["rom_id"] == 1
        assert result["bound_version"]["active"] is True
        assert result["bound_version"]["is_default"] is False

    def test_null_group_key_is_a_solo_group(self, event_loop, service, uow, romm):
        # An unbackfilled row is its own group, not a bucket every keyless row
        # shares: rom 2 is equally keyless and must not be listed as a version.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=None)
        _seed_rom(uow, rom_id=2, app_id=None, group_key=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["multi_version"] is False
        assert result["bound_version"]["rom_id"] == 1

    def test_local_members_listed_with_markers(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        _seed_rom(uow, rom_id=2, app_id=None, regions=("Japan",), is_main_sibling=True)
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        assert result["multi_version"] is True
        assert result["server_query_failed"] is False
        assert result["bound_vanished"] is False
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[1]["active"] is True
        assert by_id[2]["active"] is False
        assert by_id[1]["synced"] is True and by_id[2]["synced"] is True
        assert by_id[1]["vanished"] is False and by_id[2]["vanished"] is False
        # Default badge ignores the current binding → the is_main_sibling wins.
        assert by_id[2]["is_default"] is True
        assert by_id[1]["is_default"] is False

    def test_a_member_on_another_shortcut_is_marked_bound_elsewhere_and_stays_switchable(
        self, event_loop, service, uow, romm
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=777)
        _seed_rom(uow, rom_id=3, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert {rom_id: row["bound_elsewhere"] for rom_id, row in by_id.items()} == {1: False, 2: True, 3: False}
        assert by_id[2]["switchable"] is True

    def test_a_version_on_another_shortcut_carries_the_badge_romm_flags_it_with(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=777, is_main_sibling=True)
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert (by_id[2]["bound_elsewhere"], by_id[2]["is_default"]) == (True, True)
        assert by_id[1]["is_default"] is False

    def test_every_version_romm_flags_carries_the_badge(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None, is_main_sibling=True)
        _seed_rom(uow, rom_id=3, app_id=None, is_main_sibling=True)
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert {rom_id: row["is_default"] for rom_id, row in by_id.items()} == {1: False, 2: True, 3: True}

    def test_a_server_only_version_is_never_bound_elsewhere(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "fs_name_no_ext": "Game (Japan)"}]}
        romm.roms[5] = {"id": 5, "platform_id": 57, "fs_name_no_ext": "Game (Japan)"}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert (by_id[5]["synced"], by_id[5]["bound_elsewhere"]) == (False, False)

    def test_server_only_stub_marked_unsynced(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        romm.roms[1] = {
            "id": 1,
            "sibling_roms": [{"id": 5, "name": "Game (Japan)", "fs_name_no_ext": "Game (Japan)"}],
        }
        romm.roms[5] = {"id": 5, "platform_id": 57, "regions": ["Japan"], "fs_name_no_ext": "Game (Japan)"}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[5]["synced"] is False
        assert by_id[5]["vanished"] is False
        assert by_id[5]["label"] == "Game (Japan)"
        assert by_id[5]["regions"] == ["Japan"]

    def test_the_bound_and_per_sibling_reads_ask_the_simple_reader(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Game (Japan)"}]}
        romm.roms[5] = {"id": 5, "platform_id": 57, "regions": ["Japan"]}

        _run(event_loop, service.get_version_list(_APP_ID))

        assert _romm_call_ids(romm, "get_rom_simple") == [1, 5]
        assert _romm_call_ids(romm, "get_rom") == []

    def test_local_members_are_switchable(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        _seed_rom(uow, rom_id=2, app_id=None, regions=("Japan",))
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[1]["switchable"] is True
        assert by_id[2]["switchable"] is True

    def test_never_synced_sibling_matching_key_is_switchable(self, event_loop, service, uow, romm):
        # A RomM sibling with no local row yet whose WOULD-BE key (derived from its
        # server metadata) matches the bound group — selecting it persists a row
        # that joins the group, so it is switchable (and marked not synced, #1360).
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP, regions=("USA",))
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Game (Japan)"}]}
        romm.roms[5] = {"id": 5, "platform_id": 57, "igdb_id": 100, "name": "Game (Japan)"}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[5]["synced"] is False
        assert by_id[5]["switchable"] is True

    def test_never_synced_bridged_sibling_different_key_not_switchable(self, event_loop, service, uow, romm):
        # #1360: a never-synced RomM sibling whose would-be key lands it in its OWN
        # group (shares only a lower-priority id — igdb differs) is LISTED but not
        # switchable; a switch would bind the shortcut cross-group.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP, regions=("USA",))
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Lara"}]}
        romm.roms[5] = {"id": 5, "platform_id": 57, "igdb_id": 999, "ss_id": 22, "name": "Lara"}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert set(by_id) == {1, 5}  # the bridged sibling is still LISTED
        assert by_id[5]["synced"] is False
        assert by_id[5]["switchable"] is False

    def test_cross_group_local_sibling_is_not_switchable(self, event_loop, service, uow, romm):
        # #1359: RomM's sibling_roms bridges two local groups (a shared lower-
        # priority metadata id). Rom 5 is synced locally under a DIFFERENT group
        # key, so the picker lists it (the user sees the version) but it is not
        # switchable — switch_version would reject a cross-group local target.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP, regions=("USA",))
        _seed_rom(uow, rom_id=5, app_id=None, group_key="ss:19274:57", regions=("Japan",))
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Lara", "fs_name_no_ext": "Lara"}]}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert set(by_id) == {1, 5}  # the cross-group sibling is still LISTED
        assert by_id[1]["switchable"] is True
        assert by_id[5]["switchable"] is False

    def test_switchable_flag_agrees_with_switch_version(self, event_loop, service, uow, romm):
        # Single-authority property: the picker's switchable flag predicts EXACTLY
        # whether switch_version rejects the target as not_in_group — both decide
        # via target_in_sibling_group. allow_stranded skips the unrelated drift
        # gate so only the membership verdict decides.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)  # bound, in group
        _seed_rom(uow, rom_id=2, app_id=None, group_key=_GROUP)  # local, in group
        _seed_rom(uow, rom_id=5, app_id=None, group_key="ss:19274:57")  # local, other group
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Lara", "fs_name_no_ext": "Lara"}]}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}
        assert by_id[2]["switchable"] is True
        assert by_id[5]["switchable"] is False

        # The non-switchable cross-group target IS rejected by the switch...
        cross = _refusal(event_loop, service.switch_version(_APP_ID, 5, True))
        assert cross.reason == "not_in_group"
        # ...and the switchable in-group target is NOT rejected as not_in_group.
        in_group = _run(event_loop, service.switch_version(_APP_ID, 2, True))
        assert in_group["success"] is True

    def test_switchable_flag_agrees_with_switch_version_server_only(self, event_loop, service, uow, romm):
        # Single-authority property for NEVER-SYNCED siblings (#1360): the picker's
        # switchable flag predicts EXACTLY whether switch_version accepts the target
        # — both derive the target's would-be key and compare it to the bound group.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)  # bound, igdb:100:57
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "in"}, {"id": 6, "name": "out"}]}
        # rom 5: would-be key matches the bound group. rom 6: bridged, differs.
        romm.roms[5] = {"id": 5, "platform_id": 57, "igdb_id": 100, "platform_slug": "snes", "fs_name": "in.sfc"}
        romm.roms[6] = {"id": 6, "platform_id": 57, "igdb_id": 999, "ss_id": 22, "platform_slug": "snes"}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}
        assert by_id[5]["switchable"] is True
        assert by_id[6]["switchable"] is False

        # The bridged (non-switchable) server-only target IS rejected by the switch...
        rejected = _refusal(event_loop, service.switch_version(_APP_ID, 6, True))
        assert rejected.reason == "not_in_group"
        # ...and the matching server-only target is accepted (persisted + bound).
        accepted = _run(event_loop, service.switch_version(_APP_ID, 5, True))
        assert accepted["success"] is True
        assert accepted["rom_id"] == 5
        with uow as u:
            assert u.roms.get(5).sibling_group_key == _GROUP
            assert u.roms.get(5).shortcut_app_id == _APP_ID

    def test_a_cross_group_sibling_romm_flags_carries_the_badge_and_stays_unswitchable(
        self, event_loop, service, uow, romm
    ):
        # A cross-group RomM sibling RomM flags as its default carries the badge —
        # the label is RomM's — while it stays non-switchable for this group.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP, regions=("USA",))
        _seed_rom(uow, rom_id=2, app_id=None, group_key=_GROUP, regions=("Japan",))
        _seed_rom(uow, rom_id=5, app_id=None, group_key="ss:19274:57")
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Lara", "fs_name_no_ext": "Lara"}]}
        romm.roms[5] = {"id": 5, "platform_id": 57, "rom_user": {"is_main_sibling": True}}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}
        assert by_id[5]["switchable"] is False
        assert by_id[5]["is_default"] is True

    def test_server_unreachable_degrades_to_local_only(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.get_rom_simple_side_effect = ConnectionError("down")

        result = _run(event_loop, service.get_version_list(_APP_ID))
        assert result["multi_version"] is True
        assert result["server_query_failed"] is True
        assert result["bound_vanished"] is False
        assert {v["rom_id"] for v in result["versions"]} == {1, 2}
        assert all(v["vanished"] is False for v in result["versions"])

    def test_bound_rom_404_marks_only_bound_without_claiming_offline(self, event_loop, service, uow, romm):
        """A 404 on the bound id must NOT raise server_query_failed (#1570).

        The picker funnels that flag into the GLOBAL connection store, so a
        ROM the server merely no longer has would black out the whole UI.
        The list still degrades to local-only — only the flag differs.
        """
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.get_rom_simple_side_effect = RommNotFoundError("HTTP 404: Not Found")

        result = _run(event_loop, service.get_version_list(_APP_ID))
        assert result["multi_version"] is True
        assert result["server_query_failed"] is False
        assert result["bound_vanished"] is True
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[1]["vanished"] is True
        assert by_id[2]["vanished"] is False

    def test_direct_local_sibling_is_live_and_only_absent_local_id_is_probed(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_rom(uow, rom_id=3, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 2}]}
        romm.roms[3] = {"id": 3}
        # If rom 2 were probed this would mark it vanished; direct presence is
        # already a positive live statement and must suppress that probe.
        romm.get_rom_once_side_effect_by_id[2] = RommNotFoundError("stale injected 404")

        result = _run(event_loop, service.get_version_list(_APP_ID))

        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[2]["vanished"] is False
        assert by_id[3]["vanished"] is False
        probe_ids = [args[0] for name, args, _kwargs in romm.call_log if name == "get_rom_once"]
        assert probe_ids == [3]

    def test_absent_transitive_member_exact_404_is_vanished(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        romm.get_rom_once_side_effect_by_id[2] = RommNotFoundError("HTTP 404: Not Found")

        result = _run(event_loop, service.get_version_list(_APP_ID))

        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[2]["vanished"] is True
        # Liveness does not rewrite sibling membership semantics.
        assert by_id[2]["switchable"] is True
        assert [args[0] for name, args, _kwargs in romm.call_log if name == "get_rom_once"] == [2]

    @pytest.mark.parametrize(
        "failure",
        [
            RommTimeoutError("timeout"),
            RommAuthError("unauthorized"),
            RommServerError("server error", status_code=503),
            ConnectionError("transport"),
        ],
    )
    def test_non_404_probe_failures_fail_open(self, event_loop, service, uow, romm, failure):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        romm.get_rom_once_side_effect_by_id[2] = failure

        result = _run(event_loop, service.get_version_list(_APP_ID))

        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[2]["vanished"] is False
        assert sum(1 for name, _args, _kwargs in romm.call_log if name == "get_rom_once") == 1

    def test_falsy_exact_probe_response_is_live_fail_open(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        romm.roms[2] = {}

        result = _run(event_loop, service.get_version_list(_APP_ID))

        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[2]["vanished"] is False

    def test_falsy_bound_200_fails_open_and_probes_other_local_ids(self, event_loop, service, uow, romm, monkeypatch):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        monkeypatch.setattr(romm, "get_rom_simple", lambda _rom_id: None)
        romm.roms[2] = {"id": 2}

        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["server_query_failed"] is False
        assert result["bound_vanished"] is False
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[1]["vanished"] is False
        assert by_id[2]["vanished"] is False
        assert [args[0] for name, args, _kwargs in romm.call_log if name == "get_rom_once"] == [2]

    def test_bound_404_probes_every_other_local_member_and_allows_mixed_verdicts(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_rom(uow, rom_id=3, app_id=None)
        romm.get_rom_simple_side_effect = RommNotFoundError("bound gone")
        romm.get_rom_once_side_effect_by_id[2] = RommNotFoundError("sibling gone")
        romm.roms[3] = {"id": 3}

        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["bound_vanished"] is True
        assert result["server_query_failed"] is False
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert {rom_id: row["vanished"] for rom_id, row in by_id.items()} == {1: True, 2: True, 3: False}
        probe_ids = [args[0] for name, args, _kwargs in romm.call_log if name == "get_rom_once"]
        assert sorted(probe_ids) == [2, 3]

    def test_single_bound_404_preserves_bound_verdict_in_non_multi_shape(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.get_rom_simple_side_effect = RommNotFoundError("bound gone")

        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["multi_version"] is False
        assert result["server_query_failed"] is False
        assert result["bound_vanished"] is True
        assert result["bound_version"]["rom_id"] == 1
        assert result["bound_version"]["active"] is True
        assert result["bound_version"]["vanished"] is True
        assert result["bound_version"]["is_default"] is False

    def test_a_vanished_version_romm_flagged_carries_the_badge(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=None, is_main_sibling=True)
        _seed_rom(uow, rom_id=10, app_id=_APP_ID)
        romm.roms[10] = {"id": 10, "sibling_roms": []}
        romm.get_rom_once_side_effect_by_id[1] = RommNotFoundError("old id gone")

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert by_id[1]["vanished"] is True
        assert by_id[1]["is_default"] is True
        assert by_id[10]["is_default"] is False

    def test_a_vanished_version_without_a_flag_carries_no_badge(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=None, name="Same", fs_name="same.sfc")
        _seed_rom(uow, rom_id=10, app_id=_APP_ID, name="Same", fs_name="same.sfc")
        romm.roms[10] = {"id": 10, "sibling_roms": []}
        romm.get_rom_once_side_effect_by_id[1] = RommNotFoundError("old id gone")

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert by_id[1]["vanished"] is True
        assert (by_id[1]["is_default"], by_id[10]["is_default"]) == (False, False)

    def test_a_member_without_a_file_is_marked_and_carries_the_badge_romm_flags_it_with(
        self, event_loop, service, uow, romm
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None, is_main_sibling=True, has_file_on_disk=False)
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert (by_id[1]["no_file"], by_id[2]["no_file"]) == (False, True)
        assert (by_id[1]["is_default"], by_id[2]["is_default"]) == (False, True)

    def test_a_server_only_version_without_a_file_is_marked_and_carries_the_badge_romm_flags_it_with(
        self, event_loop, service, uow, romm
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "fs_name_no_ext": "Game (Japan)"}]}
        romm.roms[5] = {
            "id": 5,
            "platform_id": 57,
            "fs_name_no_ext": "Game (Japan)",
            "rom_user": {"is_main_sibling": True},
            "has_file_on_disk": False,
            "is_physical": True,
        }

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert by_id[5]["no_file"] is True
        assert (by_id[1]["is_default"], by_id[5]["is_default"]) == (False, True)

    def test_a_single_version_without_a_flag_carries_no_badge(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, has_file_on_disk=False)
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        bound = _run(event_loop, service.get_version_list(_APP_ID))["bound_version"]

        assert (bound["no_file"], bound["is_default"]) == (True, False)

    def test_liveness_is_recomputed_on_every_load(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        romm.get_rom_once_side_effect_by_id[2] = RommNotFoundError("temporarily gone")

        first = _run(event_loop, service.get_version_list(_APP_ID))
        assert {v["rom_id"]: v["vanished"] for v in first["versions"]}[2] is True

        romm.get_rom_once_side_effect_by_id.clear()
        romm.roms[2] = {"id": 2}
        second = _run(event_loop, service.get_version_list(_APP_ID))
        assert {v["rom_id"]: v["vanished"] for v in second["versions"]}[2] is False
        assert sum(1 for name, _args, _kwargs in romm.call_log if name == "get_rom_once") == 2

    def test_multiple_exact_probes_run_concurrently(self, event_loop, service, uow, romm, monkeypatch):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_rom(uow, rom_id=3, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        barrier = threading.Barrier(2)

        def get_rom_once(rom_id: int) -> dict[str, Any]:
            barrier.wait(timeout=2)
            return {"id": rom_id}

        monkeypatch.setattr(romm, "get_rom_once", get_rom_once)

        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["multi_version"] is True
        assert all(v["vanished"] is False for v in result["versions"])

    def test_without_a_flag_no_version_carries_the_badge(self, event_loop, service, uow, romm):
        # No is_main_sibling anywhere → RomM holds no default, and no region
        # ranking stands in for one.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        _seed_rom(uow, rom_id=2, app_id=None, regions=("Japan",))
        romm.roms[1] = {"id": 1, "sibling_roms": []}

        result = _run(event_loop, service.get_version_list(_APP_ID))
        by_id = {v["rom_id"]: v for v in result["versions"]}
        assert by_id[2]["is_default"] is False
        assert by_id[1]["is_default"] is False


def _default_rom_id(result: dict[str, Any]) -> int | None:
    return next((v["rom_id"] for v in result["versions"] if v["is_default"]), None)


class TestTheDefaultReadsTheLiveMainVersionFlag:
    """The Default badge takes each version's default-version flag from the bound ROM's live answer (#743 D4).

    ``_seed_group`` stores the flag on rom 2 alone, so a badge anywhere else
    can only come from the live answer, and none at all means the live answer
    took the stored flag back.
    """

    @staticmethod
    def _seed_group(uow: FakeUnitOfWork) -> None:
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        _seed_rom(uow, rom_id=2, app_id=None, fs_name="game_8.sfc", regions=("USA",), is_main_sibling=True)
        _seed_rom(uow, rom_id=3, app_id=None, regions=("USA",))

    def test_a_pick_made_in_romm_since_the_last_sync_moves_the_default(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": False},
            "sibling_roms": [{"id": 2, "is_main_sibling": False}, {"id": 3, "is_main_sibling": True}],
        }

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 3

    def test_a_pick_of_the_bound_version_is_read_off_its_own_rom_user(self, event_loop, service, uow, romm):
        # The bound version's own flag is stated only in its rom_user.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, fs_name="game_9.sfc", regions=("USA",))
        _seed_rom(uow, rom_id=2, app_id=None, fs_name="game_8.sfc", regions=("USA",), is_main_sibling=True)
        _seed_rom(uow, rom_id=3, app_id=None, regions=("USA",))
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": True},
            "sibling_roms": [{"id": 2, "is_main_sibling": False}, {"id": 3, "is_main_sibling": False}],
        }

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 1

    def test_a_pick_taken_back_in_romm_leaves_no_default(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": False},
            "sibling_roms": [{"id": 2, "is_main_sibling": False}, {"id": 3, "is_main_sibling": False}],
        }

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) is None

    def test_a_stub_without_the_flag_keeps_its_members_stored_flag(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.roms[1] = {"id": 1, "rom_user": {"is_main_sibling": False}, "sibling_roms": [{"id": 2}, {"id": 3}]}

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 2

    def test_a_member_absent_from_the_live_answer_keeps_its_stored_flag(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": False},
            "sibling_roms": [{"id": 3, "is_main_sibling": False}],
        }
        romm.roms[2] = {"id": 2}

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 2

    def test_a_bound_answer_without_a_rom_user_keeps_the_bound_versions_stored_flag(
        self, event_loop, service, uow, romm
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, fs_name="game_8.sfc", regions=("USA",), is_main_sibling=True)
        _seed_rom(uow, rom_id=2, app_id=None, regions=("USA",))
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 2, "is_main_sibling": False}]}

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 1

    def test_a_failed_live_fetch_leaves_the_stored_flags_to_decide(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.get_rom_simple_side_effect = ConnectionError("down")

        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["server_query_failed"] is True
        assert _default_rom_id(result) == 2

    def test_a_vanished_bound_version_leaves_the_stored_flags_to_decide(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.get_rom_simple_side_effect = RommNotFoundError("HTTP 404: Not Found")

        result = _run(event_loop, service.get_version_list(_APP_ID))

        assert result["bound_vanished"] is True
        assert _default_rom_id(result) == 2

    def test_a_server_only_version_takes_its_flag_from_its_stub(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": False},
            "sibling_roms": [{"id": 5, "fs_name_no_ext": "game_9", "is_main_sibling": True}],
        }
        romm.roms[5] = {"id": 5, "platform_id": 57, "regions": ["USA"], "rom_user": {"is_main_sibling": False}}

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 5

    def test_a_server_only_stub_without_the_flag_falls_back_to_its_detail(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, regions=("USA",))
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": False},
            "sibling_roms": [{"id": 5, "fs_name_no_ext": "game_9"}],
        }
        romm.roms[5] = {"id": 5, "platform_id": 57, "regions": ["USA"], "rom_user": {"is_main_sibling": True}}

        assert _default_rom_id(_run(event_loop, service.get_version_list(_APP_ID))) == 5

    def test_the_live_flag_is_not_written_to_the_stored_row(self, event_loop, service, uow, romm):
        self._seed_group(uow)
        romm.roms[1] = {
            "id": 1,
            "rom_user": {"is_main_sibling": True},
            "sibling_roms": [{"id": 2, "is_main_sibling": False}, {"id": 3, "is_main_sibling": False}],
        }

        _run(event_loop, service.get_version_list(_APP_ID))

        with uow as u:
            assert [u.roms.get(rom_id).is_main_sibling for rom_id in (1, 2, 3)] == [False, True, False]


# ── switch_version ───────────────────────────────────────────────────────


def _assert_success(result: dict[str, Any], *, rom_id: int, installed: bool) -> None:
    result = dict(result)
    assert result.pop("prune_lease_token").startswith("version_switch:")
    assert result == {
        "success": True,
        "rom_id": rom_id,
        "target_installed": installed,
        "app_id": _APP_ID,
    }


class TestAVersionTheUserHidInRomm:
    """The picker marks a version the user hid in RomM, asking RomM once per open (#2502 D1, D5)."""

    @staticmethod
    def _seed(uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 2}, {"id": 5, "fs_name_no_ext": "Game (Japan)"}]}
        romm.roms[2] = {"id": 2}
        romm.roms[5] = {"id": 5, "platform_id": 57, "fs_name_no_ext": "Game (Japan)"}

    def test_a_hidden_member_and_a_hidden_server_only_version_are_marked_and_stay_switchable(
        self, event_loop, service, uow, romm
    ):
        self._seed(uow, romm)
        romm.hidden_rom_ids = {2, 5}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert {rom_id: row["hidden"] for rom_id, row in by_id.items()} == {1: False, 2: True, 5: True}
        assert (by_id[2]["switchable"], by_id[5]["switchable"]) == (True, True)
        assert [name for name, _args, _kwargs in romm.call_log].count("list_hidden_roms") == 1

    def test_the_hidden_bound_version_is_marked(self, event_loop, service, uow, romm):
        self._seed(uow, romm)
        romm.hidden_rom_ids = {1}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert {rom_id: row["hidden"] for rom_id, row in by_id.items()} == {1: True, 2: False, 5: False}

    def test_a_bound_version_romm_no_longer_has_still_marks_a_hidden_sibling(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.get_rom_simple_side_effect = RommNotFoundError("HTTP 404: Not Found")
        romm.hidden_rom_ids = {2}
        romm.roms[2] = {"id": 2}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert {rom_id: row["hidden"] for rom_id, row in by_id.items()} == {1: False, 2: True}

    @pytest.mark.parametrize("unreadable", ["raises", "no-index"])
    def test_an_answer_that_cannot_be_read_marks_nothing(self, event_loop, service, uow, romm, caplog, unreadable):
        self._seed(uow, romm)
        romm.hidden_rom_ids = {2, 5}
        if unreadable == "raises":
            romm.list_hidden_roms_side_effect = RommConnectionError("down")
        else:
            romm.list_hidden_roms_answer = {"items": [{"id": 2}], "total": 2}

        with caplog.at_level(logging.WARNING):
            result = _run(event_loop, service.get_version_list(_APP_ID))

        assert [v["hidden"] for v in result["versions"]] == [False, False, False]
        assert result["server_query_failed"] is False
        assert "hidden in RomM" in caplog.text


class TestUnderABoundRowWithoutAGroupKey:
    """A version with a local row is marked from that row, not offered as a not-synced one (#2502 D6)."""

    @staticmethod
    def _seed(uow, romm, *, app_id_of_2):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=None)
        _seed_rom(uow, rom_id=2, app_id=app_id_of_2, group_key=_GROUP)
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 2}, {"id": 5}]}
        romm.roms[2] = {"id": 2, "platform_id": 57}
        romm.roms[5] = {"id": 5, "platform_id": 57}

    def test_a_version_on_its_own_shortcut_is_marked_synced_and_bound_elsewhere(self, event_loop, service, uow, romm):
        self._seed(uow, romm, app_id_of_2=777)

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert (by_id[2]["synced"], by_id[2]["bound_elsewhere"]) == (True, True)
        assert (by_id[5]["synced"], by_id[5]["bound_elsewhere"]) == (False, False)
        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert refused.reason == "bound_elsewhere"

    def test_a_version_with_a_local_row_and_no_shortcut_is_marked_synced_only(self, event_loop, service, uow, romm):
        self._seed(uow, romm, app_id_of_2=None)

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert (by_id[2]["synced"], by_id[2]["bound_elsewhere"], by_id[2]["switchable"]) == (True, False, True)

    def test_under_a_keyed_bound_row_a_version_of_another_group_stays_unmarked(self, event_loop, service, uow, romm):
        """Such a version is refused ``not_in_group`` first, so the picker shows it as not switchable alone."""
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        _seed_rom(uow, rom_id=2, app_id=777, group_key="ss:19274:57")
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 2}]}

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}

        assert (by_id[2]["synced"], by_id[2]["bound_elsewhere"], by_id[2]["switchable"]) == (False, False, False)


class TestSwitchVersion:
    def test_unknown_app_id_not_found(self, event_loop, service, romm):
        refused = _refusal(event_loop, service.switch_version(999, 2, False))
        assert (refused.reason, refused.message, refused.details) == (
            "not_found",
            "No game is bound to shortcut 999",
            {},
        )
        assert _romm_call_ids(romm, "get_rom_once") == []

    def test_f1_active_download_of_group_member_blocks_switch(
        self, event_loop, service, uow, romm, active_downloads, drift_probe
    ):
        # A sibling (rom 2) is mid-download → the switch is refused with the
        # cancel-first shape, before the drift probe or any write.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        active_downloads.ids = {2}

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert (refused.reason, refused.message, refused.details) == (
            "download_in_progress",
            "Cancel the running download first.",
            {},
        )
        assert drift_probe.calls == []  # refused upstream of the drift probe
        assert _romm_call_ids(romm, "get_rom_once") == []
        with uow as u:
            assert u.roms.get(1).shortcut_app_id == _APP_ID  # nothing switched
            assert u.roms.get(2).shortcut_app_id is None

    def test_f1_active_download_of_bound_member_blocks_switch(self, event_loop, service, uow, active_downloads):
        # The *bound* version itself is downloading → still refused (any group
        # member counts, including the one being switched away from).
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        active_downloads.ids = {1}

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert refused.reason == "download_in_progress"

    def test_f1_active_download_outside_group_does_not_block(self, event_loop, service, uow, active_downloads):
        # A download of an unrelated ROM (not a group member) never blocks.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        active_downloads.ids = {999}

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))
        _assert_success(result, rom_id=2, installed=False)

    def test_t2_switch_away_synced_saves_is_free(self, event_loop, service, uow, romm, drift_probe, reachability_probe):
        # Bound version installed, saves synced (no drift) → free switch after one
        # exact-id target probe; the retrying detail path stays untouched.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))
        _assert_success(result, rom_id=2, installed=False)
        assert drift_probe.calls == [1]  # drift probed on the bound (installed) version
        assert reachability_probe.calls == 0  # no block → no reachability probe
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        assert _romm_call_ids(romm, "get_rom") == []
        with uow as u:
            assert u.roms.get(2).shortcut_app_id == _APP_ID
            assert u.roms.get(1).shortcut_app_id is None

    def test_local_target_404_refuses_without_mutation(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, shortcut_applied=True)
        _seed_rom(uow, rom_id=2, app_id=None, shortcut_applied=True)
        _seed_install(uow, 2)
        romm.get_rom_once_side_effect_by_id[2] = RommNotFoundError("HTTP 404: Not Found")

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False), VersionVanished)

        assert (refused.message, refused.details) == ("This version is no longer available on RomM.", {})
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        assert _romm_call_ids(romm, "get_rom") == []
        with uow as current:
            assert current.roms.get(1).shortcut_app_id == _APP_ID
            assert current.roms.get(1).shortcut_applied is True
            assert current.roms.get(2).shortcut_app_id is None
            assert current.roms.get(2).shortcut_applied is True
            assert current.rom_installs.get(2) is not None

    def test_allow_stranded_does_not_bypass_local_target_404(self, event_loop, service, uow, romm, drift_probe):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        drift_probe.drifted = True
        romm.get_rom_once_side_effect_by_id[2] = RommNotFoundError("gone")

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, True), VersionVanished)

        assert (refused.message, refused.details) == ("This version is no longer available on RomM.", {})
        assert drift_probe.calls == []
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        with uow as current:
            assert current.roms.get(1).shortcut_app_id == _APP_ID
            assert current.roms.get(2).shortcut_app_id is None

    @pytest.mark.parametrize(
        "failure",
        [
            RommTimeoutError("timeout"),
            RommConnectionError("transport"),
            RommSSLError("ssl"),
            RommAuthError("unauthorized"),
            RommServerError("server error", status_code=503),
            ConnectionError("raw transport"),
        ],
        ids=["timeout", "transport", "ssl", "auth", "server-5xx", "raw-transport"],
    )
    def test_local_target_probe_uncertainty_logs_and_fails_open(self, event_loop, service, uow, romm, caplog, failure):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.get_rom_once_side_effect_by_id[2] = failure

        with caplog.at_level(logging.WARNING, logger="test_version_switch"):
            result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=False)
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        assert _romm_call_ids(romm, "get_rom") == []
        assert "target liveness probe failed open for rom 2" in caplog.text

    @pytest.mark.parametrize(
        "response",
        [None, {}, [], "malformed", {"id": 999}],
        ids=["none", "empty", "list", "string", "wrong-id"],
    )
    def test_local_target_falsy_or_malformed_probe_payload_fails_open(
        self, event_loop, service, uow, romm, monkeypatch, caplog, response
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        calls: list[int] = []

        def get_rom_once(rom_id: int) -> Any:
            calls.append(rom_id)
            return response

        monkeypatch.setattr(romm, "get_rom_once", get_rom_once)

        with caplog.at_level(logging.WARNING, logger="test_version_switch"):
            result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=False)
        assert calls == [2]
        assert _romm_call_ids(romm, "get_rom") == []
        assert "target liveness probe returned an untrustworthy payload for rom 2; failing open" in caplog.text

    def test_a_switch_onto_an_installed_target_records_no_launch_command(self, event_loop, service, uow):
        # The sticky shortcut's launch options are its appId; the next start asks
        # for the target's command, so nothing is written or recorded here.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 2)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=True)
        with uow as u:
            assert u.roms.get(2).shortcut_applied is False

    def test_a_switch_onto_an_uninstalled_target_records_no_launch_command(self, event_loop, service, uow):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=False)
        with uow as u:
            assert u.roms.get(2).shortcut_applied is False

    @pytest.mark.parametrize("origin", list(InstallOrigin))
    def test_t3_switch_back_to_installed_answers_it_installed(self, event_loop, service, uow, origin):
        # Switching onto a still-downloaded version answers it installed.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 2, origin)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))
        _assert_success(result, rom_id=2, installed=True)

    @pytest.mark.parametrize("origin", list(InstallOrigin))
    def test_t4_unsynced_saves_online_soft_blocks(
        self, event_loop, service, uow, romm, drift_probe, reachability_probe, origin
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, fs_name="Game (USA).sfc")
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1, origin)
        drift_probe.drifted = True
        reachability_probe.online = True

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False), UnsyncedSaves)
        assert refused.message == "Unsynced saves on the current version."
        assert refused.details == {
            "stranding": "unsynced",
            "server_reachable": True,
            "unsynced_rom_id": 1,
            "unsynced_version_name": "Game (USA)",
        }
        assert _romm_call_ids(romm, "get_rom_once") == []
        # Nothing switched — the binding is untouched.
        with uow as u:
            assert u.roms.get(1).shortcut_app_id == _APP_ID
            assert u.roms.get(2).shortcut_app_id is None

    @pytest.mark.parametrize(
        ("answer", "stranding"),
        [
            ({"drifted": False, "only_here": True, "stranding": "unsynced"}, "unsynced"),
            ({"drifted": False, "only_here": False, "stranding": "unchecked"}, "unchecked"),
        ],
        ids=["no-recorded-sync", "could-not-check"],
    )
    def test_a_save_the_stranding_verdict_holds_soft_blocks_without_drift(
        self, event_loop, service, uow, reachability_probe, answer, stranding
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, fs_name="Game (USA).sfc")
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)

        async def _probe(rom_id: int) -> dict[str, Any]:
            return {"rom_id": rom_id, **answer}

        service._drift_probe = _probe
        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False), UnsyncedSaves)

        assert refused.details["stranding"] == stranding
        with uow as u:
            assert u.roms.get(1).shortcut_app_id == _APP_ID

    def test_a_drifted_save_the_verdict_does_not_hold_switches_freely(self, event_loop, service, uow):
        # With save sync off the check still reports drift for the offline
        # launch, and its stranding verdict is "none": the switch goes through.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)

        async def _probe(rom_id: int) -> dict[str, Any]:
            return {"rom_id": rom_id, "drifted": True, "only_here": False, "stranding": "none"}

        service._drift_probe = _probe
        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        assert result["success"] is True
        assert result["rom_id"] == 2

    def test_t5_unsynced_saves_offline_still_soft_blocks(
        self, event_loop, service, uow, drift_probe, reachability_probe
    ):
        # Server unreachable is ALSO a soft block (not a hard block); server_reachable
        # is reported False so the frontend omits the "Sync now & switch" action.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        drift_probe.drifted = True
        reachability_probe.online = False

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False), UnsyncedSaves)
        assert refused.details["server_reachable"] is False

    def test_t5_allow_stranded_switches_even_offline(
        self, event_loop, service, uow, romm, drift_probe, reachability_probe
    ):
        # "Switch anyway" overrides only the save gate. The target liveness probe
        # still runs, but transport uncertainty fails open without a retry ladder.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        drift_probe.drifted = True
        reachability_probe.online = False
        romm.get_rom_once_side_effect_by_id[2] = ConnectionError("offline")

        result = _run(event_loop, service.switch_version(_APP_ID, 2, True))
        _assert_success(result, rom_id=2, installed=False)
        assert drift_probe.calls == []
        assert reachability_probe.calls == 0
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        assert _romm_call_ids(romm, "get_rom") == []
        with uow as u:
            assert u.roms.get(2).shortcut_app_id == _APP_ID

    def test_post_save_sync_retry_probes_target(self, event_loop, service, uow, romm, drift_probe):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        drift_probe.drifted = True

        _refusal(event_loop, service.switch_version(_APP_ID, 2, False), UnsyncedSaves)
        assert _romm_call_ids(romm, "get_rom_once") == []

        drift_probe.drifted = False
        retried = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(retried, rom_id=2, installed=False)
        assert _romm_call_ids(romm, "get_rom_once") == [2]

    def test_switch_anyway_retry_probes_target(self, event_loop, service, uow, romm, drift_probe):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        drift_probe.drifted = True

        _refusal(event_loop, service.switch_version(_APP_ID, 2, False), UnsyncedSaves)
        assert _romm_call_ids(romm, "get_rom_once") == []

        forced = _run(event_loop, service.switch_version(_APP_ID, 2, True))

        _assert_success(forced, rom_id=2, installed=False)
        assert _romm_call_ids(romm, "get_rom_once") == [2]

    def test_t6_synced_offline_switch_probe_fails_open(
        self, event_loop, service, uow, romm, drift_probe, reachability_probe
    ):
        # Bound installed, saves synced, offline — the optional exact-id probe is
        # attempted once and fails open; no reachability or retrying detail call.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)
        drift_probe.drifted = False
        reachability_probe.online = False
        romm.get_rom_once_side_effect_by_id[2] = ConnectionError("offline")

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))
        _assert_success(result, rom_id=2, installed=False)
        assert reachability_probe.calls == 0
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        assert _romm_call_ids(romm, "get_rom") == []

    def test_switch_to_active_is_noop_success(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, name="Game 1")
        _seed_install(uow, 1)

        result = _run(event_loop, service.switch_version(_APP_ID, 1, False))
        _assert_success(result, rom_id=1, installed=True)
        assert _romm_call_ids(romm, "get_rom_once") == []

    def test_a_local_target_without_a_file_that_is_not_installed_is_refused(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None, has_file_on_disk=False)

        switch = service.switch_version(_APP_ID, 2, False)
        with pytest.raises(NoFileOnRomm):
            _run(event_loop, switch)

        with uow as u:
            assert u.roms.get(1).shortcut_app_id == _APP_ID
            assert u.roms.get(2).shortcut_app_id is None

    def test_an_installed_local_target_without_a_file_switches(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None, has_file_on_disk=False)
        _seed_install(uow, 2)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        assert result["success"] is True
        assert result["rom_id"] == 2
        with uow as u:
            assert u.roms.get(2).shortcut_app_id == _APP_ID

    def test_a_server_only_target_without_a_file_is_refused_and_not_persisted(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        romm.roms[3] = {
            "id": 3,
            "name": "Game (Japan)",
            "fs_name": "Game (Japan).sfc",
            "platform_id": 57,
            "platform_slug": "snes",
            "igdb_id": 100,
            "sibling_roms": [{"id": 1}],
            "has_file_on_disk": False,
        }

        switch = service.switch_version(_APP_ID, 3, False)
        with pytest.raises(NoFileOnRomm):
            _run(event_loop, switch)

        with uow as u:
            assert u.roms.get(3) is None
            assert u.roms.get(1).shortcut_app_id == _APP_ID

    def test_bound_elsewhere_rejects(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=777)  # already a different shortcut

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert (refused.reason, refused.message) == (
            "bound_elsewhere",
            "This version is on another shortcut of this game — switch that shortcut to another version first.",
        )
        assert _romm_call_ids(romm, "get_rom_once") == []

    def test_local_target_other_group_not_in_group(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        _seed_rom(uow, rom_id=2, app_id=None, group_key="igdb:999:57")

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert refused.reason == "not_in_group"
        assert _romm_call_ids(romm, "get_rom_once") == []

    def test_not_in_group_message_is_human_readable(self, event_loop, service, uow):
        # The refusal message is human-readable and carries no raw internals (the
        # target rom id or the "sibling group" key jargon it once dumped, #1359).
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        _seed_rom(uow, rom_id=2, app_id=None, group_key="igdb:999:57")

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert refused.reason == "not_in_group"
        assert refused.message == (
            "This version's metadata match conflicts with this game's — fix the match in RomM to switch to it."
        )
        assert "sibling group" not in refused.message.lower()
        assert refused.details == {}

    def test_unknown_target_not_in_group(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.roms[1] = {"id": 1, "sibling_roms": []}
        # rom 99 has no server entry → get_rom returns {"id": 99}, not a sibling.
        refused = _refusal(event_loop, service.switch_version(_APP_ID, 99, False))
        assert refused.reason == "not_in_group"

    def test_toctou_write_uow_recheck_catches_late_bind(self, event_loop, service, uow, uow_factory):
        # A rebind/download lands during the drift probe (after the context read,
        # before the write UoW): the target gets bound to another shortcut. The
        # write-UoW re-check reads the fresh row and refuses bound_elsewhere — the
        # stale context read (which saw it unbound) does NOT decide.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)  # bound installed → drift probe runs

        class _MutatingDriftProbe:
            async def __call__(self, rom_id: int) -> dict[str, Any]:
                with uow_factory() as u:
                    target = u.roms.get(2)
                    target.bind_shortcut(999)
                    u.roms.save(target)
                return {"drifted": False, "only_here": False, "stranding": "none", "rom_id": rom_id}

        service._drift_probe = _MutatingDriftProbe()
        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))
        assert refused.reason == "bound_elsewhere"

    def test_probe_callback_race_still_hits_write_uow_bound_elsewhere_guard(
        self, event_loop, service, uow, uow_factory, romm, monkeypatch
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        original_get_rom_once = romm.get_rom_once

        def rebind_during_probe(rom_id: int) -> dict[str, Any]:
            response = original_get_rom_once(rom_id)
            with uow_factory() as current:
                target = current.roms.get(rom_id)
                target.bind_shortcut(999)
                current.roms.save(target)
            return response

        monkeypatch.setattr(romm, "get_rom_once", rebind_during_probe)

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))

        assert refused.reason == "bound_elsewhere"
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        with uow as current:
            assert current.roms.get(1).shortcut_app_id == _APP_ID
            assert current.roms.get(2).shortcut_app_id == 999

    def test_server_only_target_persisted_and_bound(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        romm.roms[3] = {
            "id": 3,
            "name": "Game (Japan)",
            "fs_name": "Game (Japan).sfc",
            "platform_id": 57,
            "platform_slug": "snes",
            "igdb_id": 100,
            "regions": ["Japan"],
            "fs_size_bytes": 4_194_304,
            "sibling_roms": [{"id": 1}],
        }

        result = _run(event_loop, service.switch_version(_APP_ID, 3, False))
        _assert_success(result, rom_id=3, installed=False)
        assert _romm_call_ids(romm, "get_rom_once") == []
        assert _romm_call_ids(romm, "get_rom") == [3]
        with uow as u:
            persisted = u.roms.get(3)
            assert persisted is not None
            assert persisted.shortcut_app_id == _APP_ID
            assert persisted.regions == ("Japan",)
            assert persisted.sibling_group_key == "igdb:100:57"
            assert u.roms.get(1).shortcut_app_id is None

    def test_a_server_only_target_is_persisted_without_the_size_of_the_whole_game(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        romm.roms[3] = {
            "id": 3,
            "name": "Game (Japan)",
            "fs_name": "Game (Japan).sfc",
            "platform_id": 57,
            "platform_slug": "snes",
            "fs_size_bytes": 4_194_304,
            "sibling_roms": [{"id": 1}],
        }

        _assert_success(_run(event_loop, service.switch_version(_APP_ID, 3, False)), rom_id=3, installed=False)

        with uow as u:
            persisted = u.roms.get(3)
        assert persisted is not None
        assert 4_194_304 not in dataclasses.astuple(persisted)

    def test_vanished_bound_id_can_recover_to_live_local_target(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        romm.get_rom_simple_side_effect = RommNotFoundError("bound gone")

        before = _run(event_loop, service.get_version_list(_APP_ID))
        assert before["bound_vanished"] is True

        romm.call_log.clear()
        romm.get_rom_simple_side_effect = None
        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=False)
        assert _romm_call_ids(romm, "get_rom_once") == [2]
        with uow as current:
            assert current.roms.get(1).shortcut_app_id is None
            assert current.roms.get(2).shortcut_app_id == _APP_ID

    def test_vanished_bound_id_can_recover_to_live_server_only_target(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.get_rom_simple_side_effect = RommNotFoundError("bound gone")
        before = _run(event_loop, service.get_version_list(_APP_ID))
        assert before["bound_vanished"] is True

        romm.call_log.clear()
        romm.get_rom_simple_side_effect = None
        romm.roms[3] = {
            "id": 3,
            "name": "Game 3",
            "fs_name": "game_3.sfc",
            "platform_id": 57,
            "platform_slug": "snes",
            "igdb_id": 100,
            "sibling_roms": [{"id": 1}],
        }

        result = _run(event_loop, service.switch_version(_APP_ID, 3, False))

        _assert_success(result, rom_id=3, installed=False)
        assert _romm_call_ids(romm, "get_rom_once") == []
        assert _romm_call_ids(romm, "get_rom") == [3]
        with uow as current:
            assert current.roms.get(1).shortcut_app_id is None
            assert current.roms.get(3).shortcut_app_id == _APP_ID

    def test_uneven_coverage_server_only_switchable_and_adopts_bound_key(self, event_loop, service, uow, romm):
        # #1368: the bound group keys on igdb; a never-synced sibling matched only on
        # ss/hasheous (NO igdb) is canonical-compatible (absent at the canonical
        # source), so it is switchable AND the switch persists it under the BOUND
        # group's key — not its own ss:2002:57 (which the old would-be logic wrongly
        # split on). The next sync re-canonicalizes the whole component together.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key="igdb:1001:57")
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 5, "name": "Game (Europe)"}]}
        romm.roms[5] = {
            "id": 5,
            "platform_id": 57,
            "ss_id": 2002,
            "hasheous_id": 3003,
            "platform_slug": "snes",
            "fs_name": "game_5.sfc",
            "name": "Game (Europe)",
            "sibling_roms": [{"id": 1}],
        }

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}
        assert by_id[5]["switchable"] is True

        switched = _run(event_loop, service.switch_version(_APP_ID, 5, True))
        assert switched["success"] is True
        assert switched["rom_id"] == 5
        with uow as u:
            assert u.roms.get(5).sibling_group_key == "igdb:1001:57"
            assert u.roms.get(5).shortcut_app_id == _APP_ID
            assert u.roms.get(1).shortcut_app_id is None

    def test_canonical_conflict_server_only_listed_disabled_and_rejected(self, event_loop, service, uow, romm):
        # #1368: a never-synced sibling carrying a DIFFERENT id at the bound
        # canonical source (a genuine cross-game bridge) is listed but disabled, and
        # the switch rejects it as not_in_group — nothing persisted.
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key="igdb:1001:57")
        romm.roms[1] = {"id": 1, "sibling_roms": [{"id": 6, "name": "Other"}]}
        romm.roms[6] = {
            "id": 6,
            "platform_id": 57,
            "igdb_id": 2002,
            "ss_id": 22,
            "platform_slug": "snes",
            "sibling_roms": [{"id": 1}],
        }

        by_id = {v["rom_id"]: v for v in _run(event_loop, service.get_version_list(_APP_ID))["versions"]}
        assert set(by_id) == {1, 6}
        assert by_id[6]["switchable"] is False

        rejected = _refusal(event_loop, service.switch_version(_APP_ID, 6, True))
        assert rejected.reason == "not_in_group"
        with uow as u:
            assert u.roms.get(6) is None

    def test_server_only_target_soft_blocks_on_bound_drift_before_fetch(
        self, event_loop, service, uow, romm, drift_probe
    ):
        # A server-only target still gates on the BOUND version's save drift, and the
        # refusal is upstream of the target fetch (get_rom never fires).
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        _seed_install(uow, 1)
        drift_probe.drifted = True
        romm.roms[3] = {"id": 3, "platform_slug": "snes", "sibling_roms": [{"id": 1}]}

        _refusal(event_loop, service.switch_version(_APP_ID, 3, False), UnsyncedSaves)
        assert not any(name == "get_rom" for name, _args, _kwargs in romm.call_log)

    def test_a_connection_error_on_the_target_fetch_reaches_the_caller(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.get_rom_side_effect = RommConnectionError("down")

        coro = service.switch_version(_APP_ID, 3, False)
        with pytest.raises(RommConnectionError):
            _run(event_loop, coro)

    def test_server_only_target_auth_failure_reaches_the_caller(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.get_rom_side_effect = RommAuthError("unauthorized")

        coro = service.switch_version(_APP_ID, 3, False)
        with pytest.raises(RommAuthError):
            _run(event_loop, coro)

        assert _romm_call_ids(romm, "get_rom_once") == []
        assert _romm_call_ids(romm, "get_rom") == [3]

    def test_server_only_target_404_is_version_vanished_without_row(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        romm.get_rom_side_effect = RommNotFoundError("HTTP 404: Not Found")

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 3, False), VersionVanished)
        assert (refused.message, refused.details) == ("This version is no longer available on RomM.", {})
        assert _romm_call_ids(romm, "get_rom_once") == []
        assert _romm_call_ids(romm, "get_rom") == [3]
        with uow as current:
            assert current.roms.get(1).shortcut_app_id == _APP_ID
            assert current.roms.get(3) is None

    def test_server_target_unbuildable_is_invalid_target(self, event_loop, service, uow, romm):
        # The server detail is IN the group (its would-be key matches the bound
        # group, so membership passes) but carries an id the Rom aggregate rejects
        # (<= 0), so Rom.synced raises and the switch fails as invalid_target — NOT
        # not_in_group (the payload just couldn't be turned into a local row).
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        romm.roms[3] = {
            "id": 0,
            "platform_id": 57,
            "igdb_id": 100,
            "platform_slug": "snes",
            "sibling_roms": [{"id": 1}],
        }

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 3, False))
        assert (refused.reason, refused.message, refused.details) == (
            "invalid_target",
            "Version 0's server details could not be turned into a local version.",
            {},
        )


# ── The switch's conflict rules, its lease, and the unchecked twin ────────────


def _seed_active_install(uow: FakeUnitOfWork) -> None:
    _seed_rom(uow, rom_id=1, app_id=_APP_ID, name="Game 1")
    _seed_install(uow, 1)


class TestTheVersionSwitchLease:
    """A switch that succeeded carries a ``version_switch`` lease for the frontend's Steam write."""

    def test_a_switch_that_succeeded_carries_a_lease(self, event_loop, service, uow, prune_conflicts):
        _seed_active_install(uow)

        result = _run(event_loop, service.switch_version(_APP_ID, 1, False))

        assert result["prune_lease_token"].startswith("version_switch:")
        assert prune_conflicts.conflicting_operations == 1

    def test_the_lease_is_taken_while_the_switchs_operation_still_holds(
        self, event_loop, service, uow, prune_conflicts, monkeypatch
    ):
        """No cleanup can start between the switch's operation and the lease that outlasts it."""
        _seed_active_install(uow)
        seen = _record_operations_at_lease(prune_conflicts, monkeypatch)

        _run(event_loop, service.switch_version(_APP_ID, 1, False))

        assert seen == [["switch_version"]]

    def test_a_refused_switch_takes_no_lease(self, event_loop, service, prune_conflicts):
        refused = _refusal(event_loop, service.switch_version(999, 2, False))

        assert refused.reason == "not_found"
        assert prune_conflicts.conflicting_operations == 0

    @pytest.mark.parametrize(
        ("migration_pending", "cleanup_running", "reason"),
        [(True, False, "blocked_by_migration"), (False, True, "prune_active")],
    )
    def test_a_switch_its_rules_refuse_moves_nothing(
        self, event_loop, service, uow, prune_conflicts, migration_pending, cleanup_running, reason
    ):
        _seed_active_install(uow)
        _seed_rom(uow, rom_id=2, app_id=None)
        if cleanup_running:
            prune_conflicts.register_run("held-run")
        service._rules = _make_conflict_rules(prune_conflicts=prune_conflicts, migration_pending=migration_pending)

        with _refused_by_conflict_rule(reason):
            _run(event_loop, service.switch_version(_APP_ID, 2, False))

        assert uow.roms.get(1).shortcut_app_id == _APP_ID
        assert uow.roms.get(2).shortcut_app_id is None
        assert prune_conflicts.conflicting_operations == 0


class TestTheNamedRefusals:
    """The two reasons the panel branches on each have a class of their own, which carries the reason."""

    @pytest.mark.parametrize(
        ("named", "reason"),
        [(VersionVanished, "version_vanished"), (UnsyncedSaves, "unsynced_saves")],
    )
    def test_each_carries_its_reason(self, named, reason):
        refused = named("Not now.", unsynced_rom_id=1)

        assert isinstance(refused, NamedRefused)
        assert (refused.reason, refused.message, refused.details) == (reason, "Not now.", {"unsynced_rom_id": 1})


class TestTheTargetsSteamGridDbCover:
    """D28: the switch forgets the target's record of Tender's SteamGridDB cover, so the next cover is judged anew."""

    def _seed_cover(self, uow: FakeUnitOfWork, rom_id: int, *, chosen: bool) -> None:
        uow.artwork_slot_outcomes.save(
            ArtworkSlotOutcome.record_set(
                rom_id=rom_id, slot=ArtworkSlot.COVER, sgdb_id=7, image_id=12, image_sha256="ab", recorded_at=1.0
            )
        )
        uow.artwork_slot_handovers.save(
            ArtworkSlotHandover.hand_over(
                rom_id=rom_id, slot=ArtworkSlot.COVER, image_id=13, image_sha256="cd", handed_at=2.0
            )
        )
        if chosen:
            uow.artwork_slot_choices.save(
                ArtworkSlotChoice(rom_id=rom_id, slot=ArtworkSlot.COVER, image_id=12, chosen_at=1.0)
            )

    def test_an_automatic_steamgriddb_cover_record_goes_with_the_switch(self, event_loop, service, uow):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        self._seed_cover(uow, 2, chosen=False)

        _run(event_loop, service.switch_version(_APP_ID, 2, False))

        with uow as u:
            assert u.artwork_slot_outcomes.get(2, ArtworkSlot.COVER) is None
            assert u.artwork_slot_handovers.get(2, ArtworkSlot.COVER) is None

    def test_a_chosen_cover_keeps_its_record(self, event_loop, service, uow):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        self._seed_cover(uow, 2, chosen=True)

        _run(event_loop, service.switch_version(_APP_ID, 2, False))

        with uow as u:
            assert u.artwork_slot_outcomes.get(2, ArtworkSlot.COVER) is not None


class TestAServerOnlyTargetKeepsItsPlatformFolder:
    """A detail that names no ``fs_slug`` takes the bound row's: versions share one platform (#2452 D1)."""

    def test_the_bound_row_s_folder_stands_in(self, event_loop, service, uow, romm):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID, group_key=_GROUP)
        with uow as u:
            bound = u.roms.get(1)
            bound.record_platform_folder("snes-hacks")
            u.roms.save(bound)
        romm.roms[3] = {
            "id": 3,
            "name": "Game (Japan)",
            "fs_name": "Game (Japan).sfc",
            "platform_id": 57,
            "igdb_id": 100,
            "sibling_roms": [{"id": 1}],
        }

        _assert_success(_run(event_loop, service.switch_version(_APP_ID, 3, False)), rom_id=3, installed=False)

        with uow as u:
            assert u.roms.get(3).platform_fs_slug == "snes-hacks"


_TENDER = "/run/media/deck/SD/Tender"
_UNREACHABLE = Refused(
    "folder_unreachable",
    f"Tender's folder at {_TENDER} cannot be reached: the drive is not connected.",
    folder=_TENDER,
    state="drive_not_mounted",
)


class TestWhileTheLibraryCannotBeReached:
    @pytest.mark.parametrize("installed", [1, 2], ids=["leaving-a-version-in-it", "switching-to-a-version-in-it"])
    def test_a_switch_waits_with_the_reason(self, event_loop, service, uow, romm, drift_probe, unreachable, installed):
        unreachable[_TENDER] = _UNREACHABLE
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, installed, folder=_TENDER)

        refused = _refusal(event_loop, service.switch_version(_APP_ID, 2, False))

        assert refused is _UNREACHABLE
        assert drift_probe.calls == []
        assert _romm_call_ids(romm, "get_rom_once") == []
        with uow as u:
            assert u.roms.get(1).shortcut_app_id == _APP_ID
            assert u.roms.get(2).shortcut_app_id is None

    def test_a_switch_between_versions_in_retrodecks_folder_goes_on(self, event_loop, service, uow, unreachable):
        unreachable[_TENDER] = _UNREACHABLE
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=False)

    def test_a_switch_from_a_version_in_a_library_that_can_be_reached_goes_on_with_no_platform_folder_yet(
        self, event_loop, service, uow
    ):
        _seed_rom(uow, rom_id=1, app_id=_APP_ID)
        _seed_rom(uow, rom_id=2, app_id=None)
        _seed_install(uow, 1, folder=_TENDER)

        result = _run(event_loop, service.switch_version(_APP_ID, 2, False))

        _assert_success(result, rom_id=2, installed=False)
