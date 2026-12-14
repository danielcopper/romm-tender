"""Tests for PlatformSystemService — the kept ids, their one live read, and an installed game's system."""

from __future__ import annotations

import json
import logging
from unittest.mock import MagicMock

import pytest
from fakes.fake_listing_refiler import FakeListingRefiler
from fakes.fake_romm_api import FakeRommApi
from fakes.fake_source_platform_systems import RETRODECK_SOURCE, FakeSourcePlatformSystems
from fakes.fake_unit_of_work import FakeUnitOfWorkFactory

from domain.emulator_sources import ALL_SOURCES_SWITCHED_OFF
from domain.platform_system import (
    FOUND,
    NO_SYSTEM,
    PLATFORM_IDS_KEY,
    UNASKED,
    KeptPlatform,
    PlatformKeys,
    decode_platform_ids,
    encode_platform_ids,
)
from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from lib.errors import RommAuthError, RommConnectionError, classify_error
from services.platform_systems import PlatformSystemService, PlatformSystemServiceConfig

_SNES = {"id": 3, "slug": "snes", "fs_slug": "snes", "name": "Super Nintendo", "igdb_id": 19, "ss_id": 4}
_PSX = {"id": 7, "slug": "psx", "fs_slug": "psx", "name": "PlayStation", "igdb_id": 7, "tgdb_id": 10}
_KEPT_SNES = KeptPlatform(
    slug="snes",
    fs_slug="snes",
    platform_id=3,
    name="Super Nintendo",
    ids={"fs_slug": "snes", "igdb_id": 19, "ss_id": 4},
)
_KEPT_PSX = KeptPlatform(
    slug="psx", fs_slug="psx", platform_id=7, name="PlayStation", ids={"fs_slug": "psx", "igdb_id": 7, "tgdb_id": 10}
)


@pytest.fixture
def uow_factory() -> FakeUnitOfWorkFactory:
    return FakeUnitOfWorkFactory()


@pytest.fixture
def romm() -> FakeRommApi:
    api = FakeRommApi()
    api.platforms = [_SNES, _PSX]
    return api


@pytest.fixture
def sources() -> FakeSourcePlatformSystems:
    return FakeSourcePlatformSystems()


@pytest.fixture
def refiling() -> FakeListingRefiler:
    return FakeListingRefiler()


@pytest.fixture
def service(uow_factory, romm, sources, refiling) -> PlatformSystemService:
    built = PlatformSystemService(
        config=PlatformSystemServiceConfig(
            uow_factory=uow_factory,
            romm_api=romm,
            refiling=refiling,
            source_platform_systems=sources,
            logger=logging.getLogger("test_platform_systems"),
            log_debug=MagicMock(),
        )
    )
    refiling.keeper = built
    return built


def _keep(uow_factory: FakeUnitOfWorkFactory, value: str) -> None:
    uow_factory.uow.kv_config.set(PLATFORM_IDS_KEY, value)


def _listing_reads(romm: FakeRommApi) -> int:
    return sum(1 for name, _args, _kwargs in romm.call_log if name == "list_platforms")


class TestTheKeptIds:
    def test_the_kept_ids_are_what_the_source_is_asked_with(self, service, uow_factory, romm, sources):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19, "libretro_slug": None, "ss_id": None, "tgdb_id": 6}}))

        service.platform_system(PlatformKeys("snes", "snes"))

        assert sources.asked == [(PlatformKeys("snes", "snes"), None)]
        assert _listing_reads(romm) == 0

    def test_the_named_source_is_passed_on(self, service, uow_factory, sources):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))

        service.platform_system(PlatformKeys("snes", "snes"), source="retrodeck")

        assert sources.asked[0][1] == "retrodeck"

    def test_the_platform_is_named_by_its_kept_display_name(self, service, uow_factory):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))
        uow_factory.uow.kv_config.set("platform_names", json.dumps({"snes": "Super Nintendo"}))

        assert service.platform_system(PlatformKeys("snes", "snes")).platform_name == "Super Nintendo"

    def test_the_name_is_the_one_kept_for_the_kept_platform_s_fs_slug(self, service, uow_factory):
        """The names cache is keyed by ``fs_slug``; the platform is asked by its slug (#2452 D10)."""
        kept = KeptPlatform(slug="ngc", fs_slug="gamecube", name="Nintendo GameCube", ids={"igdb_id": 21})
        _keep(uow_factory, encode_platform_ids({"gamecube": kept}))
        names = {"gamecube": "Nintendo GameCube (gamecube)", "ngc": "Another platform whose fs_slug is ngc"}
        uow_factory.uow.kv_config.set("platform_names", json.dumps(names))

        assert service.platform_system(PlatformKeys("ngc", "gamecube")).platform_name == "Nintendo GameCube (gamecube)"

    def test_a_platform_no_sync_named_is_named_by_the_name_kept_with_its_ids(self, service, uow_factory):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19, "name": "Super Famicom"}}))

        assert service.platform_system(PlatformKeys("snes", "snes")).platform_name == "Super Famicom"

    def test_without_a_kept_name_the_slug_names_it(self, service, uow_factory):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))

        assert service.platform_system(PlatformKeys("snes", "snes")).platform_name == "snes"


class TestWhereNoneAreKept:
    def test_they_are_read_once_from_rom_m_and_kept(self, service, uow_factory, romm, sources):
        service.platform_system(PlatformKeys("snes", "snes"))
        service.platform_system(PlatformKeys("psx", "psx"))

        assert _listing_reads(romm) == 1
        assert [keys for keys, _source in sources.asked] == [PlatformKeys("snes", "snes"), PlatformKeys("psx", "psx")]
        assert decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) == {
            "snes": _KEPT_SNES,
            "psx": _KEPT_PSX,
        }

    def test_a_platform_kept_before_is_kept_beside_the_listing(self, service, uow_factory, romm):
        _keep(uow_factory, json.dumps({"n64": {"igdb_id": 4}}))

        service.platform_system(PlatformKeys("snes", "snes"))

        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept is not None
        assert kept["n64"] == KeptPlatform(slug="n64", ids={"igdb_id": 4})
        assert kept["snes"] == _KEPT_SNES

    def test_the_listings_name_names_a_platform_with_no_kept_name(self, service):
        assert service.platform_system(PlatformKeys("psx", "psx")).platform_name == "PlayStation"

    def test_a_platform_rom_m_does_not_list_is_kept_with_no_ids(self, service, uow_factory, romm, sources):
        service.platform_system(PlatformKeys("vic-20", "vic-20"))
        service.platform_system(PlatformKeys("vic-20", "vic-20"))

        assert _listing_reads(romm) == 1
        assert sources.asked[-1][0] == PlatformKeys("vic-20", "vic-20")

    def test_a_platform_rom_m_does_not_list_is_kept_under_the_folder_it_was_asked_with(
        self, service, uow_factory, romm, sources
    ):
        service.platform_system(PlatformKeys("vic-20", "vic20"))
        service.platform_system(PlatformKeys("vic-20", "vic20"))

        assert _listing_reads(romm) == 1
        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) or {}
        assert kept["vic20"] == KeptPlatform(slug="vic-20", fs_slug="vic20")
        assert sources.asked[-1][0] == PlatformKeys("vic-20", "vic20")

    def test_a_read_that_cannot_reach_rom_m_answers_unreachable_and_keeps_nothing(
        self, service, uow_factory, romm, sources
    ):
        romm.list_platforms_side_effect = RommConnectionError("connection refused")

        platform = service.platform_system(PlatformKeys("snes", "snes"), source="retrodeck")

        assert (platform.state, platform.unasked) == (UNASKED, "server_unreachable")
        assert platform.unasked_message == classify_error(RommConnectionError("x"))[1]
        assert platform.source == RETRODECK_SOURCE
        assert sources.asked == []
        assert uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY) is None

    def test_a_failed_read_with_no_source_to_ask_says_why_none_would_be(self, service, romm, sources):
        romm.list_platforms_side_effect = RommConnectionError("connection refused")
        sources.source = None
        sources.unanswered = ALL_SOURCES_SWITCHED_OFF

        platform = service.platform_system(PlatformKeys("snes", "snes"))

        assert (platform.unasked, platform.source, platform.unanswered) == (
            "server_unreachable",
            None,
            ALL_SOURCES_SWITCHED_OFF,
        )

    def test_a_refused_read_answers_its_own_reason(self, service, romm):
        romm.list_platforms_side_effect = RommAuthError("401")

        assert service.platform_system(PlatformKeys("snes", "snes")).unasked == "auth_failed"

    @pytest.mark.parametrize(
        ("error", "level"),
        [(RommConnectionError("connection refused"), logging.INFO), (RommAuthError("401"), logging.WARNING)],
    )
    def test_a_failed_read_is_logged_once_at_the_classifier_s_level(self, service, romm, caplog, error, level):
        romm.list_platforms_side_effect = error
        caplog.set_level(logging.DEBUG, logger="test_platform_systems")

        service.platform_system(PlatformKeys("snes", "snes"))

        lines = [(r.levelno, r.getMessage()) for r in caplog.records if r.name == "test_platform_systems"]
        assert lines == [
            (level, f"[platforms] no ids kept for snes, and RomM's listing failed: {type(error).__name__}: {error}")
        ]

    def test_the_next_read_with_rom_m_reachable_keeps_the_ids(self, service, uow_factory, romm):
        romm.list_platforms_side_effect = RommConnectionError("connection refused")
        service.platform_system(PlatformKeys("snes", "snes"))
        romm.list_platforms_side_effect = None

        assert service.platform_system(PlatformKeys("snes", "snes")).state == FOUND
        assert decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) is not None

    def test_a_caller_that_must_not_reach_rom_m_gets_no_ids(self, service, uow_factory, romm, sources):
        service.platform_system(PlatformKeys("snes", "snes"), ask_romm=False)

        assert _listing_reads(romm) == 0
        assert sources.asked == [(PlatformKeys("snes", "snes"), None)]
        assert uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY) is None


class TestTheRecordKeyedByFolder:
    def test_a_platform_is_asked_with_the_folder_the_caller_names_never_another_of_its_slug(
        self, service, uow_factory, sources
    ):
        """#2217 D16 (changed 2026-11-18): the game's folder, or the page's, never the last kept of the slug."""
        kept = {
            "megadrive": KeptPlatform(slug="genesis", fs_slug="megadrive", name="Mega Drive"),
            "megadrivejp": KeptPlatform(slug="genesis", fs_slug="megadrivejp", name="Mega Drive (Japan)"),
        }
        _keep(uow_factory, encode_platform_ids(kept))

        first = service.platform_system(PlatformKeys("genesis", "megadrive"))
        second = service.platform_system(PlatformKeys("genesis", "megadrivejp"))

        assert [keys for keys, _source in sources.asked] == [
            PlatformKeys("genesis", "megadrive"),
            PlatformKeys("genesis", "megadrivejp"),
        ]
        assert (first.platform_name, second.platform_name) == ("Mega Drive", "Mega Drive (Japan)")

    def test_without_a_folder_the_platform_is_asked_by_its_slug_alone(self, service, uow_factory, sources):
        """#2217 D16: no folder of the slug's is put in for one the caller does not name."""
        _keep(uow_factory, encode_platform_ids({"gc": KeptPlatform(slug="ngc", fs_slug="gc", name="GameCube")}))

        platform = service.platform_system(PlatformKeys("ngc"))

        assert sources.asked == [(PlatformKeys("ngc"), None)]
        assert platform.platform_name == "GameCube"

    def test_a_record_kept_by_slug_alone_is_read_again_for_a_folder(self, service, uow_factory, romm, sources):
        before = {"igdb_id": 21, "libretro_slug": "Nintendo - GameCube", "ss_id": 13, "tgdb_id": 2, "name": "GameCube"}
        _keep(uow_factory, json.dumps({"ngc": before}))
        romm.platforms = [{"id": 12, "slug": "ngc", "fs_slug": "gc", **before}]

        service.platform_system(PlatformKeys("ngc", "gc"))

        assert _listing_reads(romm) == 1
        assert sources.asked == [(PlatformKeys("ngc", "gc"), None)]

    def test_a_platform_kept_by_slug_that_the_listing_names_is_replaced(self, service, uow_factory, romm):
        romm.platforms = [{"id": 3, "slug": "snes", "fs_slug": "sfc", "igdb_id": 19}, _PSX]
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 99}, "n64": {"igdb_id": 4}}))

        service.platform_system(PlatformKeys("psx", "psx"))

        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept is not None
        assert sorted(kept) == ["n64", "psx", "sfc"]

    def test_a_listed_folder_takes_the_key_of_a_slug_the_listing_does_not_name(self, service, uow_factory, romm):
        romm.platforms = [{"id": 12, "slug": "ngc", "fs_slug": "gc", "igdb_id": 21}]

        service.platform_system(PlatformKeys("gc"))

        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept is not None
        assert kept["gc"].slug == "ngc"

    def test_a_live_read_keeps_the_rom_m_version_it_was_read_with(self, service, uow_factory, romm):
        romm.set_version("5.4.1")

        service.platform_system(PlatformKeys("snes", "snes"))

        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept is not None
        assert {entry.romm_version for entry in kept.values()} == {"5.4.1"}

    def test_the_listed_platforms_are_named_by_their_slug_and_their_folder(self, service, uow_factory):
        _keep(uow_factory, encode_platform_ids({"gc": KeptPlatform(slug="ngc", fs_slug="gc")}))

        assert service.listed_platforms() == frozenset({PlatformKeys("ngc", "gc")})


class TestAPlatformListedWithoutAName:
    """#2564 D2: a platform listed with a ``display_name`` and no ``name`` is named by neither."""

    def test_its_display_name_names_neither_its_kept_record_nor_its_system(self, service, uow_factory, romm):
        unnamed = {k: v for k, v in _SNES.items() if k != "name"}
        romm.platforms = [{**unnamed, "display_name": "SNES Custom"}]

        answer = service.platform_system(PlatformKeys("snes", "snes"))

        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept is not None
        assert kept["snes"].name is None
        assert answer.platform_name == "snes"

    def test_its_system_is_named_by_its_fs_slug_before_any_sync_named_it(self, service, romm):
        """#2761 D3 (changed): the platform system's answer names it as its Steam collection is."""
        romm.platforms = [{"id": 12, "slug": "ngc", "fs_slug": "gc", "display_name": "GameCube", "igdb_id": 21}]

        assert service.platform_system(PlatformKeys("ngc", "gc")).platform_name == "gc"


class TestAnInstalledGame:
    def test_it_keeps_the_system_its_install_record_holds(self, service, sources, romm):
        install = RomInstall(
            rom_id=1,
            file_path="/roms/snes/a.sfc",
            rom_dir=None,
            platform_slug="snes",
            system="sfc",
            installed_at="2026-01-01T00:00:00+00:00",
            origin=InstallOrigin.DOWNLOADED,
        )

        platform = service.rom_system(PlatformKeys("snes", "snes"), install)

        assert (platform.state, platform.taken) == (FOUND, "sfc")
        assert sources.asked == []
        assert _listing_reads(romm) == 0

    def test_a_game_not_installed_follows_the_platforms_answer(self, service, uow_factory, sources):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))
        sources.answers["snes"] = (NO_SYSTEM, None)

        assert service.rom_system(PlatformKeys("snes", "snes"), None).state == NO_SYSTEM
        assert len(sources.asked) == 1


def _library_install(platform_slug: str = "snes") -> RomInstall:
    return RomInstall(
        rom_id=1,
        file_path="/home/deck/Tender/roms/sfc/a.sfc",
        rom_dir=None,
        platform_slug=platform_slug,
        system=None,
        installed_at="2026-01-01T00:00:00+00:00",
        origin=InstallOrigin.DOWNLOADED,
        folder="/home/deck/Tender",
    )


def _seed_rom(uow_factory: FakeUnitOfWorkFactory, platform_fs_slug: str | None) -> None:
    uow_factory.uow.roms.save(
        Rom.synced(
            rom_id=1,
            platform_slug="snes",
            platform_fs_slug=platform_fs_slug,
            name="A",
            fs_name="a.sfc",
            shortcut_app_id=None,
            synced_at="2026-01-01T00:00:00+00:00",
        )
    )


class TestTheSystemAnInstalledGameIsAskedAbout:
    def test_one_in_the_library_asks_its_platform_by_the_games_slug_and_folder(self, service, uow_factory, sources):
        _keep(uow_factory, encode_platform_ids({"sfc": KeptPlatform(slug="snes", fs_slug="sfc", name="SNES")}))
        _seed_rom(uow_factory, "sfc")
        sources.answers["sfc"] = (FOUND, "sfc")

        assert service.installed_system(_library_install()) == "sfc"
        assert sources.asked == [(PlatformKeys("snes", "sfc"), None)]

    def test_one_whose_game_row_is_gone_asks_its_platform_by_its_slug_alone(self, service, uow_factory, sources):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))

        assert service.installed_system(_library_install()) == "snes"
        assert sources.asked == [(PlatformKeys("snes"), None)]

    def test_one_whose_platform_no_source_names_has_none(self, service, uow_factory, sources):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))
        _seed_rom(uow_factory, "snes")
        sources.answers["snes"] = (NO_SYSTEM, None)

        assert service.installed_system(_library_install()) is None

    def test_asking_reads_nothing_from_rom_m(self, service, uow_factory, romm):
        _seed_rom(uow_factory, "sfc")

        service.installed_system(_library_install())

        assert _listing_reads(romm) == 0

    def test_one_recording_a_system_opens_no_unit_of_work_and_asks_no_source(self, service, uow_factory, sources):
        install = RomInstall(
            rom_id=1,
            file_path="/roms/snes/a.sfc",
            rom_dir=None,
            platform_slug="snes",
            system="sfc",
            installed_at="2026-01-01T00:00:00+00:00",
            origin=InstallOrigin.DOWNLOADED,
        )

        assert service.installed_system(install) == "sfc"
        assert uow_factory.call_count == 0
        assert sources.asked == []


class TestTheListedPlatforms:
    def test_they_are_every_platform_whose_ids_are_kept(self, service, uow_factory, romm):
        _keep(uow_factory, json.dumps({"gb": {"igdb_id": 33}, "gbc": {"igdb_id": 22}}))

        assert service.listed_platforms() == frozenset({PlatformKeys("gb"), PlatformKeys("gbc")})
        assert _listing_reads(romm) == 0

    def test_without_any_kept_there_is_no_answer(self, service, romm):
        assert service.listed_platforms() is None
        assert _listing_reads(romm) == 0


class TestAPlatformJustReadIsNamedByItsFolder:
    def test_a_platform_read_from_the_listing_is_named_by_the_name_kept_for_its_fs_slug(
        self, service, uow_factory, romm
    ):
        """The names cache is keyed by ``fs_slug`` (#2452 D10), also for a platform no ids were kept for."""
        romm.platforms = [{"id": 7, "slug": "psx", "fs_slug": "ps", "name": "PlayStation", "igdb_id": 7}]
        uow_factory.uow.kv_config.set("platform_names", json.dumps({"ps": "Sony PlayStation"}))

        assert service.platform_system(PlatformKeys("psx", "ps")).platform_name == "Sony PlayStation"


class TestAListingReadHereIsRefiled:
    """The listing read here is handed to the refiling (#2452 D6, D7)."""

    def test_the_listing_read_for_a_platform_with_no_ids_is_handed_over(self, service, romm, refiling):
        service.platform_system(PlatformKeys("snes", "snes"))

        assert refiling.listings == [romm.platforms]

    def test_kept_ids_read_no_listing_and_hand_nothing_over(self, service, uow_factory, refiling):
        _keep(uow_factory, json.dumps({"snes": {"igdb_id": 19}}))

        service.platform_system(PlatformKeys("snes", "snes"))

        assert refiling.listings == []


class TestTheListingTheRefilingIsHandedIsKept:
    """Every listing handed to the refiling is kept, so a game with no fs_slug finds its slug's platform (#2452 D15)."""

    def test_every_listed_platform_is_kept_beside_those_of_slugs_it_does_not_name(self, service, uow_factory):
        kept_before = {
            "gc": KeptPlatform(slug="gamecube", fs_slug="gc"),
            "ps": KeptPlatform(slug="psx", fs_slug="ps", platform_id=1),
        }
        uow_factory.uow.kv_config.set(PLATFORM_IDS_KEY, encode_platform_ids(kept_before))

        service.keep_listing([{"id": 9, "slug": "psx", "fs_slug": "psx-hacks", "name": "PlayStation"}])

        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) or {}
        assert sorted(kept) == ["gc", "psx-hacks"]

    def test_the_kept_folders_of_a_slug(self, service):
        service.keep_listing(
            [
                {"id": 1, "slug": "snes", "fs_slug": "snes", "name": "SNES"},
                {"id": 2, "slug": "snes", "fs_slug": "snes-hacks", "name": "SNES"},
                {"id": 3, "slug": "gba", "fs_slug": "gba", "name": "GBA"},
            ]
        )

        assert service.kept_folders("snes") == frozenset({"snes", "snes-hacks"})
        assert service.kept_folders("n64") == frozenset()


class TestAPlatformReadHereIsKeptOnce:
    """The listing read here is kept by the refiling it is handed to; only a platform it does not name is added."""

    @staticmethod
    def _writes(uow_factory: FakeUnitOfWorkFactory, monkeypatch) -> list[str]:
        written: list[str] = []
        kv = uow_factory.uow.kv_config
        set_value = kv.set

        def counting(key: str, value: str) -> None:
            if key == PLATFORM_IDS_KEY:
                written.append(value)
            set_value(key, value)

        monkeypatch.setattr(kv, "set", counting)
        return written

    def test_a_platform_the_listing_names_is_written_once(self, service, uow_factory, monkeypatch):
        writes = self._writes(uow_factory, monkeypatch)

        service.platform_system(PlatformKeys("snes", "snes"))

        assert len(writes) == 1
        assert sorted(decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) or {}) == ["psx", "snes"]

    def test_a_platform_the_listing_does_not_name_is_added_beside_it(self, service, uow_factory, monkeypatch):
        writes = self._writes(uow_factory, monkeypatch)

        service.platform_system(PlatformKeys("n64", "n64"))

        assert len(writes) == 2
        kept = decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) or {}
        assert sorted(kept) == ["n64", "psx", "snes"]


class TestTheSyncListingReplacesTheKept:
    def test_only_the_platforms_the_listing_names_are_kept(self, service, uow_factory):
        uow_factory.uow.kv_config.set(
            PLATFORM_IDS_KEY, encode_platform_ids({"n64": KeptPlatform(slug="n64", fs_slug="n64")})
        )

        service.replace_listing([_SNES, _PSX])

        assert sorted(decode_platform_ids(uow_factory.uow.kv_config.get(PLATFORM_IDS_KEY)) or {}) == ["psx", "snes"]

    def test_a_write_that_fails_is_said_and_raises_nothing(self, service, uow_factory, monkeypatch, caplog):
        def _fails(key: str, value: str) -> None:
            raise OSError("db locked")

        monkeypatch.setattr(uow_factory.uow.kv_config, "set", _fails)
        with caplog.at_level(logging.WARNING):
            service.replace_listing([_SNES])

        assert "Could not keep the platforms' ids: db locked" in caplog.text
