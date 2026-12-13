from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from _factories import _make_install_bounds
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory

from domain.platform_sync_state import PlatformSyncState
from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from domain.version_metadata import VersionMetadata
from services.prune.preview import PreviewBuilder, PreviewBuilderConfig

if TYPE_CHECKING:
    from collections.abc import Iterable


class _Recovery:
    def free_bytes(self) -> int:
        return 1000

    def root(self) -> str:
        return "/recovery"


class _Paths:
    def rom_root(self) -> str:
        return "/roms"

    def rom_folders(self, systems: Iterable[str]) -> dict[str, str]:
        return {system: f"/roms/{system}" for system in systems}


def _rom(rom_id: int, *, name: str, group: str, fetch_id: str | None, main: bool = False) -> Rom:
    row = Rom.synced(
        rom_id=rom_id,
        platform_slug="dc",
        platform_fs_slug="dc",
        name=name,
        fs_name=f"{name}.chd",
        shortcut_app_id=None,
        synced_at="now",
        version=VersionMetadata(sibling_group_key=group, is_main_sibling=main),
    )
    if fetch_id is not None:
        row.record_fetch_generation(fetch_id)
    return row


def _builder(uow: FakeUnitOfWork) -> PreviewBuilder:
    return PreviewBuilder(
        config=PreviewBuilderConfig(
            uow_factory=FakeUnitOfWorkFactory(uow),
            recovery_store=cast("Any", _Recovery()),
            install_bounds=_make_install_bounds(cast("Any", _Paths()), FakeUnitOfWorkFactory(uow)),
            settings={},
        )
    )


def _two_groups() -> FakeUnitOfWork:
    """Two sibling groups, each a dropped row beside a generation-current one."""
    uow = FakeUnitOfWork()
    with uow:
        uow.roms.save(_rom(4375, name="Game A", group="igdb:1217:53", fetch_id="old"))
        uow.roms.save(_rom(25135, name="Game A", group="igdb:1217:53", fetch_id="current"))
        uow.roms.save(_rom(4376, name="Game B", group="igdb:1218:53", fetch_id="old"))
        uow.roms.save(_rom(25136, name="Game B", group="igdb:1218:53", fetch_id="current"))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=2, fetch_id="current")
        )
    return uow


def test_page_counts_only_removable_rows_as_candidates() -> None:
    builder = _builder(_two_groups())

    preview = builder.build("preview", "bulk", None)
    page = builder.page(preview, 0, 50)

    # Every group member stays disclosed — a fresh probe, not the local fetch
    # generation, decides whole-game removal, so a generation-current row can
    # still be taken and may never be deleted unseen.
    assert page["total"] == 4
    # ...but only the dropped rows are what this run can remove on its own.
    assert page["candidate_total"] == 2
    assert {item["rom_id"] for item in page["items"] if item["candidate"]} == {4375, 4376}
    assert {item["rom_id"] for item in page["items"] if not item["candidate"]} == {25135, 25136}


def test_a_platform_whose_skip_was_revoked_still_discovers_its_dropped_rows() -> None:
    """A platform turned off, or one whose shortcuts were removed, still gets its removed games found."""
    uow = _two_groups()
    with uow:
        uow.platform_sync_state.revoke_skip("dc")
    builder = _builder(uow)

    preview = builder.build("preview", "bulk", None)
    page = builder.page(preview, 0, 50)

    assert page["candidate_total"] == 2
    assert {item["rom_id"] for item in page["items"] if item["candidate"]} == {4375, 4376}


def test_page_orders_candidates_ahead_of_disclosed_siblings() -> None:
    builder = _builder(_two_groups())

    preview = builder.build("preview", "bulk", None)
    page = builder.page(preview, 0, 50)

    assert [item["rom_id"] for item in page["items"]] == [4375, 4376, 25135, 25136]


def test_page_reports_a_candidate_total_the_first_window_cannot_see() -> None:
    builder = _builder(_two_groups())

    preview = builder.build("preview", "bulk", None)
    first = builder.page(preview, 0, 1)

    # The headline count must be right before the list has been paged through.
    assert len(first["items"]) == 1
    assert (first["total"], first["candidate_total"]) == (4, 2)


def test_empty_page_still_carries_both_counts() -> None:
    builder = _builder(_two_groups())

    preview = builder.build("preview", "bulk", None)
    refreshed = builder.page(preview, 0, 0)

    # The free-space refresh asks for limit=0 and must not blank the counts.
    assert refreshed["items"] == []
    assert (refreshed["total"], refreshed["candidate_total"]) == (4, 2)


def test_a_row_carries_its_text_whole_and_no_truncation_flag() -> None:
    long = 10_000
    uow = FakeUnitOfWork()
    with uow:
        row = Rom.synced(
            rom_id=1,
            platform_slug="dc",
            platform_fs_slug="dc",
            name="n" * long,
            fs_name="f" * long,
            shortcut_app_id=None,
            synced_at="now",
            version=VersionMetadata(sibling_group_key="g" * long),
        )
        row.record_fetch_generation("old")
        uow.roms.save(row)
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=1,
                file_path="/roms/dc/1.chd",
                rom_dir=None,
                platform_slug="dc",
                system="dc",
                installed_at="now",
                origin=InstallOrigin.DOWNLOADED,
            )
        )
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )

    class _UnmeasurableRecovery(_Recovery):
        def measure_path(self, path: str, roms_root: str) -> int:
            raise OSError("w" * long)

    builder = PreviewBuilder(
        config=PreviewBuilderConfig(
            uow_factory=FakeUnitOfWorkFactory(uow),
            recovery_store=cast("Any", _UnmeasurableRecovery()),
            install_bounds=_make_install_bounds(cast("Any", _Paths()), FakeUnitOfWorkFactory(uow)),
            settings={},
        )
    )

    page = builder.page(builder.build("preview", "bulk", None), 0, 50)

    [item] = page["items"]
    assert (item["name"], item["fs_name"], item["group_id"], item["warning"]) == (
        "n" * long,
        "f" * long,
        "g" * long,
        "w" * long,
    )
    assert [key for key in item if key.endswith("_truncated")] == []


def test_a_row_says_whether_a_shortcut_is_on_that_version() -> None:
    uow = FakeUnitOfWork()
    with uow:
        bound = _rom(4375, name="Game A", group="igdb:1217:53", fetch_id="old")
        bound.bind_shortcut(900)
        uow.roms.save(bound)
        uow.roms.save(_rom(25135, name="Game A", group="igdb:1217:53", fetch_id="current"))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )
    builder = _builder(uow)

    page = builder.page(builder.build("preview", "bulk", None), 0, 50)

    assert {item["rom_id"]: item["bound"] for item in page["items"]} == {4375: True, 25135: False}


def test_a_row_says_whether_it_is_gone_from_romm_by_its_platforms_stamp_or_its_mark() -> None:
    uow = _two_groups()
    with uow:
        marked = uow.roms.get(25136)
        assert marked is not None
        marked.mark_gone_from_romm("not_found")
        uow.roms.save(marked)
    builder = _builder(uow)

    page = builder.page(builder.build("preview", "bulk", None), 0, 50)

    assert {item["rom_id"]: item["gone_from_romm"] for item in page["items"]} == {
        4375: True,
        25135: False,
        4376: True,
        25136: True,
    }


def test_the_trash_icons_preview_says_which_of_the_games_other_versions_are_gone_too() -> None:
    uow = FakeUnitOfWork()
    with uow:
        uow.roms.save(_rom(4375, name="Game A (USA)", group="igdb:1217:53", fetch_id="old"))
        uow.roms.save(_rom(4377, name="Game A (Europe)", group="igdb:1217:53", fetch_id="old"))
        uow.roms.save(_rom(25135, name="Game A (Japan)", group="igdb:1217:53", fetch_id="current"))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )
    builder = _builder(uow)

    page = builder.page(builder.build("preview", "rom", 4375), 0, 50)

    assert {item["rom_id"]: (item["candidate"], item["gone_from_romm"]) for item in page["items"]} == {
        4375: (True, True),
        4377: (False, True),
        25135: (False, False),
    }


def test_the_trash_icon_offers_the_whole_game_where_every_version_of_it_is_gone() -> None:
    uow = FakeUnitOfWork()
    with uow:
        uow.roms.save(_rom(4375, name="Game A (USA)", group="igdb:1217:53", fetch_id="old"))
        uow.roms.save(_rom(4377, name="Game A (Europe)", group="igdb:1217:53", fetch_id="old"))
        uow.roms.save(_rom(25136, name="Game B", group="igdb:1218:53", fetch_id="current"))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )
    builder = _builder(uow)

    preview = builder.build("preview", "rom", 4375)
    page = builder.page(preview, 0, 50)

    assert preview.candidate_ids == frozenset({4375, 4377})
    assert page["candidate_total"] == 2
    assert {item["rom_id"] for item in page["items"]} == {4375, 4377}


def test_a_row_carries_its_file_name_without_its_extension() -> None:
    builder = _builder(_two_groups())

    page = builder.page(builder.build("preview", "bulk", None), 0, 50)

    assert {item["rom_id"]: item["fs_name_no_ext"] for item in page["items"]} == {
        4375: "Game A",
        25135: "Game A",
        4376: "Game B",
        25136: "Game B",
    }


def test_a_row_says_whether_it_is_its_groups_main_sibling() -> None:
    uow = FakeUnitOfWork()
    with uow:
        uow.roms.save(_rom(4375, name="Game A (Japan)", group="igdb:1217:53", fetch_id="old"))
        uow.roms.save(_rom(25135, name="Game A (USA)", group="igdb:1217:53", fetch_id="current", main=True))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )
    builder = _builder(uow)

    page = builder.page(builder.build("preview", "bulk", None), 0, 50)

    assert {item["rom_id"]: item["is_main_sibling"] for item in page["items"]} == {4375: False, 25135: True}


def test_the_trash_icon_offers_its_version_as_gone_while_its_platforms_last_fetch_still_holds_it() -> None:
    """The picker offers the trash only after a live 404, which the stamp and the marks do not know of yet."""
    uow = FakeUnitOfWork()
    with uow:
        uow.roms.save(_rom(4375, name="Game A (USA)", group="igdb:1217:53", fetch_id="current"))
        uow.roms.save(_rom(25135, name="Game A (Japan)", group="igdb:1217:53", fetch_id="current"))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=2, fetch_id="current")
        )
    builder = _builder(uow)

    page = builder.page(builder.build("preview", "rom", 4375), 0, 50)

    assert {item["rom_id"]: (item["candidate"], item["gone_from_romm"]) for item in page["items"]} == {
        4375: (True, True),
        25135: (False, False),
    }
    assert page["candidate_total"] == 1


def test_the_trash_icon_offers_the_whole_game_where_its_version_was_the_last_one_still_in_the_fetch() -> None:
    uow = FakeUnitOfWork()
    with uow:
        uow.roms.save(_rom(4375, name="Game A (USA)", group="igdb:1217:53", fetch_id="current"))
        uow.roms.save(_rom(4377, name="Game A (Europe)", group="igdb:1217:53", fetch_id="old"))
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )
    builder = _builder(uow)

    preview = builder.build("preview", "rom", 4375)

    assert preview.candidate_ids == frozenset({4375, 4377})


def test_a_row_the_user_hid_in_romm_is_not_offered_as_gone() -> None:
    """A hidden row is absent from every fetch and still on RomM, so discovery does not take it for gone (#2502 D5)."""
    builder = _builder(_two_groups())

    preview = builder.build("preview", "bulk", None, frozenset({4375}))
    page = builder.page(preview, 0, 50)

    assert {item["rom_id"] for item in page["items"] if item["candidate"]} == {4376}
    assert [item["gone_from_romm"] for item in page["items"] if item["rom_id"] == 4375] == []
    assert preview.hidden_rom_ids == frozenset({4375})


def test_a_game_in_the_library_is_measured_inside_its_platforms_folder_there(tmp_path) -> None:
    tender = tmp_path / "Tender"
    uow = FakeUnitOfWork()
    with uow:
        row = _rom(1, name="Game", group="g", fetch_id="old")
        uow.roms.save(row)
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=1,
                file_path=str(tender / "roms" / "dc" / "Game.chd"),
                rom_dir=None,
                platform_slug="dc",
                system="dc",
                installed_at="now",
                origin=InstallOrigin.DOWNLOADED,
                folder=str(tender),
            )
        )
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(platform_folder="dc", at="now", rom_count=1, fetch_id="current")
        )
    measured: list[tuple[str, str]] = []

    class _MeasuringRecovery(_Recovery):
        def measure_path(self, path: str, roms_root: str) -> int:
            measured.append((path, roms_root))
            return 42

    builder = PreviewBuilder(
        config=PreviewBuilderConfig(
            uow_factory=FakeUnitOfWorkFactory(uow),
            recovery_store=cast("Any", _MeasuringRecovery()),
            install_bounds=_make_install_bounds(cast("Any", _Paths()), FakeUnitOfWorkFactory(uow)),
            settings={},
        )
    )

    [item] = builder.page(builder.build("preview", "bulk", None), 0, 50)["items"]

    assert item["installed_bytes"] == 42
    assert measured == [(str(tender / "roms" / "dc" / "Game.chd"), str(tender / "roms" / "dc"))]
