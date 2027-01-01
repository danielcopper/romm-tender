"""Tests for LibraryFetcher — platform/collection roundtrips, ROM fetch pipeline.

Driven end-to-end through :class:`FakeRommApi` so each test seeds
in-memory platforms/ROMs/collections on the fake and asserts on the
observable output of the fetcher (returned ROM lists, mutated state).
Failure paths are exercised with ``fail_on_next`` (one-shot) and the
per-method ``*_side_effect`` attributes (persistent) — no
``run_in_executor`` patching, no ``MagicMock(romm_api)``.
"""

import asyncio
import base64
import json
import logging
import threading
from dataclasses import replace
from typing import Any, ClassVar
from unittest.mock import MagicMock

import pytest
from _romm_platforms import LISTED_GAMECUBE
from fakes.fake_settings_persister import FakeSettingsPersister

from domain.platform_system import PLATFORM_IDS_KEY, KeptPlatform, decode_platform_ids
from domain.sync_diff import ExactAnswers
from domain.sync_state import SyncCancelled, SyncState
from domain.work_unit import WorkUnit
from lib.errors import Refused, RommApiError, RommNotFoundError, RommPlatformListingUnreadable, classify_error
from lib.romm_paging import LIST_PAGE_SIZE
from tests.services.library._helpers import _fetching_frames, _seed_collection_stamp, _seed_persisted_rom


class TestCheckCancelling:
    """Tests for _check_cancelling() — pure state check, no API surface."""

    def test_raises_when_cancelling(self, library):
        library.sync._box.sync_state = SyncState.CANCELLING
        # The cooperative cancel signal is the dedicated ``SyncCancelled``
        # exception — NOT ``asyncio.CancelledError`` — so a cooperative
        # sync cancel is never conflated with a real asyncio task cancel.
        with pytest.raises(SyncCancelled):
            library.sync._fetcher._check_cancelling()

    def test_noop_when_running(self, library):
        library.sync._box.sync_state = SyncState.RUNNING
        library.sync._fetcher._check_cancelling()  # should not raise

    def test_noop_when_idle(self, library):
        library.sync._fetcher._check_cancelling()  # should not raise


class TestFetchEnabledPlatforms:
    """Tests for _fetch_enabled_platforms() — list_platforms + enabled-filter."""

    @pytest.mark.asyncio
    async def test_filters_by_enabled(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "N64", "slug": "n64"},
            {"id": 2, "name": "SNES", "slug": "snes"},
            {"id": 3, "name": "GBA", "slug": "gba"},
        ]
        library.settings["enabled_platforms"] = {"n64": True, "snes": False, "gba": True}

        result, _unwalked = await library.sync._fetcher._fetch_enabled_platforms()
        assert len(result) == 2
        names = [p["name"] for p in result]
        assert "N64" in names
        assert "GBA" in names
        assert "SNES" not in names

    @pytest.mark.asyncio
    async def test_a_listing_that_is_not_a_list_raises(self, make_library):
        """A non-list answer raises instead of reading as no platforms, and never as a 404 verdict."""
        from adapters.romm.romm_api import RommApiAdapter

        client = MagicMock()
        client.request.return_value = {"error": "bad response"}
        library = make_library(romm_api=RommApiAdapter(client))

        with pytest.raises(RommPlatformListingUnreadable, match=r"RomM answered with a dict, not a list$") as exc_info:
            await library.sync._fetcher._fetch_enabled_platforms()
        assert not isinstance(exc_info.value, RommNotFoundError)


class TestAPageWithAnEntryWithoutAnId:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("stated", ["2", None], ids=["number-as-text", "null"])
    async def test_it_fails_the_platform_s_fetch(self, make_library, stated):
        """Never the platform less that game, which the run would take for one RomM no longer lists."""
        from adapters.romm.romm_api import RommApiAdapter

        client = MagicMock()
        client.request.return_value = {"items": [{"id": 1, "name": "A"}, {"id": stated, "name": "B"}], "total": 2}
        library = make_library(romm_api=RommApiAdapter(client))
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        with pytest.raises(
            RommApiError, match=r"^Unexpected response from /api/roms for platform 1: 'B' has no usable id"
        ):
            await library.sync._fetcher.fetch_platform_unit(unit)


class TestTheTogglesAreKeptByFolder:
    """Each listed platform is synced and shown by its own toggle, kept by its fs_slug (#2452 D8, D24, D26)."""

    _SHARING_A_SLUG: ClassVar[list[dict[str, Any]]] = [
        {"id": 1, "name": "Super Nintendo", "slug": "snes", "fs_slug": "snes", "rom_count": 2},
        {"id": 2, "name": "Super Nintendo", "slug": "snes", "fs_slug": "snes-hacks", "rom_count": 1},
    ]

    @pytest.mark.asyncio
    async def test_the_sync_reads_only_the_platforms_whose_own_toggle_is_on(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {"snes": False, "snes-hacks": True}

        result, unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert [p["id"] for p in result] == [2]
        assert unwalked == (1,)

    @pytest.mark.asyncio
    async def test_a_fresh_setup_syncs_no_platform(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {}

        result, unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert result == []
        assert unwalked == (1, 2)

    @pytest.mark.asyncio
    async def test_a_platform_without_an_fs_slug_is_never_synced(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "GBA", "slug": "gba", "fs_slug": "gba"},
            {"id": 2, "name": "Arcade", "slug": "arcade", "fs_slug": "  "},
        ]
        library.settings["enabled_platforms"] = {"gba": True, "  ": True, "arcade": True}

        result, unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert [p["id"] for p in result] == [1]
        assert unwalked == (2,)

    @pytest.mark.asyncio
    async def test_the_tab_shows_each_platform_by_its_own_toggle(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {"snes-hacks": True}

        result = await library.sync._fetcher.get_platforms()

        assert [(p["fs_slug"], p["sync_enabled"]) for p in result["platforms"]] == [
            ("snes", False),
            ("snes-hacks", True),
        ]

    @pytest.mark.asyncio
    async def test_a_fresh_setup_shows_every_platform_off_and_writes_nothing(self, make_library, fake_romm_api):
        """#2452 D24: nothing is switched on when the Platforms tab first opens."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {}

        result = await library.sync._fetcher.get_platforms()

        assert [p["sync_enabled"] for p in result["platforms"]] == [False, False]
        assert library.settings["enabled_platforms"] == {}
        assert library.settings_persister.save_count == 0

    @pytest.mark.parametrize(
        ("by_id", "synced"),
        [({"1": False, "2": True}, [2]), ({"1": True}, [1]), ({}, [1, 2])],
        ids=["switched", "one-saved", "never-touched"],
    )
    @pytest.mark.asyncio
    async def test_toggles_that_have_not_moved_sync_exactly_the_platforms_switched_on_before(
        self, make_library, fake_romm_api, caplog, by_id, synced
    ):
        """#2452 D27: the harness's refiling moves nothing, as a move that failed."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_platform_ids"] = by_id

        with caplog.at_level(logging.WARNING):
            result, _unwalked = await library.sync._fetcher._fetch_enabled_platforms()
        shown = await library.sync._fetcher.get_platforms()

        assert [p["id"] for p in result] == synced
        assert [p["id"] for p in shown["platforms"] if p["sync_enabled"]] == synced
        assert "toggles kept by RomM's platform ids have not moved" in caplog.text

    @pytest.mark.asyncio
    async def test_a_platform_switched_while_the_move_is_pending_is_synced_as_switched(
        self, make_library, fake_romm_api
    ):
        """#2452 D27: the user's own toggle wins over the one still kept by RomM id."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_platform_ids"] = {"1": True, "2": True}

        await library.sync._fetcher.save_platform_sync("snes", False)
        result, _unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert [p["id"] for p in result] == [2]

    @staticmethod
    async def _cancel_the_call_while_it_saves(make_library, caplog, *, fails: bool, ended: str) -> Any:
        """Cancel ``save_platform_sync("snes", False)`` while its write is saving; then let the save end."""
        saving = threading.Event()
        release = threading.Event()

        class _SlowPersister(FakeSettingsPersister):
            def save_settings(self) -> None:
                saving.set()
                release.wait(5)
                if fails:
                    raise OSError("disk full")

        library = make_library(settings_persister=_SlowPersister())
        library.settings["enabled_platforms"] = {"snes": True}
        call = asyncio.create_task(library.sync._fetcher.save_platform_sync("snes", False))
        await asyncio.to_thread(saving.wait, 5)

        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        with caplog.at_level(logging.INFO):
            release.set()
            for _ in range(200):
                if ended in caplog.text:
                    break
                await asyncio.sleep(0.01)
        return library

    @pytest.mark.asyncio
    async def test_a_save_whose_call_was_cancelled_still_says_it_failed(self, make_library, caplog):
        """A panel that disconnects cancels its calls; the write it asked for goes on in its thread."""
        failed = "Saving the per-platform sync toggles failed after the call that asked for it ended: disk full"

        library = await self._cancel_the_call_while_it_saves(make_library, caplog, fails=True, ended=failed)

        errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
        assert errors == [failed]
        assert library.settings["enabled_platforms"] == {"snes": True}

    @pytest.mark.asyncio
    async def test_a_save_whose_call_was_cancelled_and_that_succeeds_keeps_the_toggle_and_says_so(
        self, make_library, caplog
    ):
        saved = "Saved the per-platform sync toggles after the call that asked for it ended"

        library = await self._cancel_the_call_while_it_saves(make_library, caplog, fails=False, ended=saved)

        assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
        assert saved in caplog.text
        assert library.settings["enabled_platforms"] == {"snes": False}

    @pytest.mark.asyncio
    async def test_toggles_that_have_moved_are_read_without_a_warning(self, make_library, fake_romm_api, caplog):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = list(self._SHARING_A_SLUG)
        library.settings["enabled_platforms"] = {"snes": True}
        library.settings["enabled_platform_ids"] = None

        with caplog.at_level(logging.WARNING):
            result, _unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert [p["id"] for p in result] == [1]
        assert "have not moved" not in caplog.text

    @pytest.mark.asyncio
    async def test_switching_one_off_after_enable_all_keeps_the_others_on(self, make_library, fake_romm_api):
        """#1007: switching exactly ONE platform off leaves every other platform synced."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "N64", "slug": "n64", "rom_count": 3},
            {"id": 2, "name": "SNES", "slug": "snes", "rom_count": 5},
            {"id": 3, "name": "GBA", "slug": "gba", "rom_count": 7},
        ]
        await library.sync._fetcher.set_all_platforms_sync(True)

        await library.sync._fetcher.save_platform_sync("snes", False)
        filtered, _unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert {p["name"] for p in filtered} == {"N64", "GBA"}


class TestAPlatformUnitCarriesItsFsSlug:
    """A platform unit carries the listing's ``fs_slug``, and a platform whose fs_slug is blank builds none
    (#2452 D1, D26)."""

    @pytest.mark.asyncio
    async def test_each_unit_carries_its_own_fs_slug_and_a_platform_without_one_builds_no_unit(
        self, make_library, fake_romm_api
    ):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "SNES", "slug": "snes", "fs_slug": "snes"},
            {"id": 2, "name": "SNES", "slug": "snes", "fs_slug": "snes-hacks"},
            {"id": 3, "name": "GBA", "slug": "gba", "fs_slug": "   "},
        ]
        library.settings["enabled_platforms"] = {"snes": True, "snes-hacks": True}
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {}}

        units = await library.sync._fetcher.build_work_queue()

        assert {u.id: u.platform_folder for u in units} == {1: "snes", 2: "snes-hacks"}


class TestAPlatformUnitIsNamedAsTheTabNamesIt:
    """#2761 D2, D3, D5: a platform unit reads its fields through the one reader of the listing."""

    @staticmethod
    async def _units(make_library, fake_romm_api, platforms, switched_on):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = platforms
        library.settings["enabled_platforms"] = dict.fromkeys(switched_on, True)
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {}}
        return library, await library.sync._fetcher.build_work_queue()

    @pytest.mark.asyncio
    async def test_a_platform_sharing_its_name_is_named_with_its_fs_slug(self, make_library, fake_romm_api):
        _library, units = await self._units(
            make_library,
            fake_romm_api,
            [
                {"id": 1, "name": "Super Nintendo", "slug": "snes", "fs_slug": "snes", "rom_count": 2},
                {"id": 2, "name": "Super Nintendo", "slug": "snes", "fs_slug": "snes-hacks", "rom_count": 1},
            ],
            ["snes", "snes-hacks"],
        )

        assert [u.name for u in units] == ["Super Nintendo", "Super Nintendo (snes-hacks)"]

    @pytest.mark.asyncio
    async def test_a_platform_listed_with_a_display_name_and_no_name_is_named_by_its_fs_slug(
        self, make_library, fake_romm_api
    ):
        unnamed = {k: v for k, v in LISTED_GAMECUBE.items() if k != "name"}

        _library, units = await self._units(make_library, fake_romm_api, [unnamed], ["gc"])

        assert [(u.name, u.platform_folder) for u in units] == [("gc", "gc")]

    @pytest.mark.asyncio
    async def test_its_roms_carry_its_name(self, make_library, fake_romm_api):
        library, units = await self._units(
            make_library,
            fake_romm_api,
            [
                {"id": 1, "name": "Super Nintendo", "slug": "snes", "fs_slug": "snes", "rom_count": 1},
                {"id": 2, "name": "Super Nintendo", "slug": "snes", "fs_slug": "snes-hacks", "rom_count": 1},
            ],
            ["snes-hacks"],
        )
        fake_romm_api.roms = {5: {"id": 5, "platform_id": 2, "name": "Hack", "platform_display_name": "SNES"}}

        roms, _skipped = await library.sync._fetcher.fetch_platform_unit(units[0])

        assert [(r["id"], r["platform_name"]) for r in roms] == [(5, "Super Nintendo (snes-hacks)")]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("rom_count", [None, "many"], ids=["null", "text"])
    async def test_a_rom_count_that_is_not_a_number_counts_as_0_and_the_platform_is_synced(
        self, make_library, fake_romm_api, rom_count
    ):
        _library, units = await self._units(
            make_library,
            fake_romm_api,
            [{"id": 1, "name": "GBA", "slug": "gba", "fs_slug": "gba", "rom_count": rom_count}],
            ["gba"],
        )

        assert [(u.id, u.rom_count, u.planned_count(), u.new_shortcut_count) for u in units] == [(1, None, 0, None)]

    @pytest.mark.asyncio
    async def test_a_platform_with_an_unknown_count_still_fetches_its_games(self, make_library, fake_romm_api):
        library, units = await self._units(
            make_library,
            fake_romm_api,
            [{"id": 1, "name": "GBA", "slug": "gba", "fs_slug": "gba", "rom_count": "many"}],
            ["gba"],
        )
        fake_romm_api.roms = {5: {"id": 5, "platform_id": 1, "name": "Advance Wars"}}

        roms, skipped = await library.sync._fetcher.fetch_platform_unit(units[0])

        assert ([r["id"] for r in roms], skipped) == ([5], False)

    @pytest.mark.asyncio
    async def test_a_switched_on_platform_without_an_id_fails_the_listing_rather_than_being_left_out(
        self, make_library, fake_romm_api, monkeypatch
    ):
        """#2761 D4: it fails the listing rather than being left out.

        The adapter refuses such a listing first, so the entry is read without
        its id here, past that check.
        """
        from services.library import fetcher

        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "GBA", "slug": "gba", "fs_slug": "gba"}]
        library.settings["enabled_platforms"] = {"gba": True}
        read = fetcher.platform_entry_of
        monkeypatch.setattr(fetcher, "platform_entry_of", lambda platform: replace(read(platform), platform_id=None))

        with pytest.raises(RommPlatformListingUnreadable) as excinfo:
            await library.sync._fetcher.build_work_queue()

        assert classify_error(excinfo.value)[0] == "platform_listing_unreadable"

    @pytest.mark.asyncio
    async def test_an_entry_without_a_folder_or_an_id_is_left_out(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "GBA", "slug": "gba", "fs_slug": "gba"},
            {"id": 2, "name": "SNES", "slug": "snes", "fs_slug": "snes"},
            {"name": "Mystery", "slug": "mystery", "fs_slug": None},
        ]
        library.settings["enabled_platforms"] = {"gba": True}

        synced, unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert ([p["id"] for p in synced], unwalked) == ([1], (2,))


class TestBuildWorkQueueErrorPaths:
    """Tests for build_work_queue() collection-list failure / filter branches."""

    @pytest.mark.asyncio
    async def test_standard_collection_list_failure_fails_the_build(self, make_library, fake_romm_api):
        """A failed standard listing raises instead of reading as no collections."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {
            "standard": {"1": True},
            "smart": {},
            "virtual": {"42": True},
        }

        fake_romm_api.list_collections_side_effect = RuntimeError("standard collections boom")
        fake_romm_api.virtual_collections = {
            "franchise": [
                {"id": "42", "name": "Faves", "slug": "faves", "rom_count": 3},
            ],
        }

        with pytest.raises(RuntimeError, match="standard collections boom"):
            await library.sync._fetcher.build_work_queue()

    @pytest.mark.asyncio
    async def test_virtual_collection_list_failure_fails_the_build(self, make_library, fake_romm_api):
        """A virtual listing that fails for every type raises instead of reading as no collections."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {
            "standard": {"7": True},
            "smart": {},
            "virtual": {"100": True},
        }

        fake_romm_api.collections = [{"id": "7", "name": "Faves", "slug": "faves", "rom_count": 4}]
        fake_romm_api.list_virtual_collections_side_effect = RuntimeError("virtual collections boom")

        with pytest.raises(RuntimeError, match="virtual collections boom"):
            await library.sync._fetcher.build_work_queue()

    @pytest.mark.asyncio
    async def test_one_virtual_type_failure_fails_the_build(self, make_library, fake_romm_api):
        """One failing virtual type fails the build even though the other type answers."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {
            "standard": {},
            "smart": {},
            "virtual": {"fr-1": True, "vc-1": True},
        }
        # The franchise type is down; the collection type answers normally.
        fake_romm_api.virtual_collections = {
            "collection": [{"id": "vc-1", "name": "Series One", "slug": "s1", "rom_count": 2}],
        }
        fake_romm_api.list_virtual_collections_side_effect_by_type = {
            "franchise": RuntimeError("franchise endpoint down"),
        }

        with pytest.raises(RuntimeError, match="franchise endpoint down"):
            await library.sync._fetcher.build_work_queue()

    @pytest.mark.asyncio
    async def test_virtual_type_threads_onto_work_units(self, make_library, fake_romm_api):
        """Each virtual unit carries its query virtual_type; standard units carry None (#1539)."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {
            "standard": {"7": True},
            "smart": {},
            "virtual": {"fr-1": True, "vc-1": True},
        }
        fake_romm_api.collections = [{"id": "7", "name": "Faves", "slug": "faves", "rom_count": 4}]
        fake_romm_api.virtual_collections = {
            "franchise": [{"id": "fr-1", "name": "coll-fr", "slug": "coll-fr", "rom_count": 3}],
            "collection": [{"id": "vc-1", "name": "coll-vc", "slug": "coll-vc", "rom_count": 2}],
        }

        units = await library.sync._fetcher.build_work_queue()

        by_name = {u.name: u for u in units}
        assert by_name["coll-fr"].virtual_type == "franchise"
        assert by_name["coll-vc"].virtual_type == "collection"
        # A standard collection has no virtual sub-type.
        assert by_name["Faves"].virtual_type is None

    @pytest.mark.asyncio
    async def test_smart_collection_list_failure_fails_the_build(self, make_library, fake_romm_api):
        """A failed smart listing raises instead of reading as no collections."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {
            "standard": {"7": True},
            "smart": {"5": True},
            "virtual": {},
        }

        fake_romm_api.collections = [{"id": "7", "name": "Faves", "slug": "faves", "rom_count": 4}]
        fake_romm_api.list_smart_collections_side_effect = RuntimeError("smart collections boom")

        with pytest.raises(RuntimeError, match="smart collections boom"):
            await library.sync._fetcher.build_work_queue()

    @pytest.mark.parametrize(
        ("kind", "listing"),
        [
            ("standard", "list_collections"),
            ("smart", "list_smart_collections"),
            ("virtual", "list_virtual_collections"),
        ],
    )
    @pytest.mark.asyncio
    async def test_a_kind_with_no_enabled_id_is_never_listed(self, make_library, fake_romm_api, kind, listing):
        """A kind the user syncs nothing of is not listed, so its listing failing cannot fail the build."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        # Every kind has an enabled collection except *kind*, whose only id is off.
        enabled = {"standard": {"7": True}, "smart": {"5": True}, "virtual": {"fr-1": True}}
        enabled[kind] = {next(iter(enabled[kind])): False}
        library.settings["enabled_collections"] = enabled
        fake_romm_api.collections = [{"id": "7", "name": "Faves", "slug": "faves", "rom_count": 4}]
        fake_romm_api.smart_collections = [{"id": "5", "name": "Recent", "slug": "recent", "rom_count": 2}]
        fake_romm_api.virtual_collections = {
            "franchise": [{"id": "fr-1", "name": "Series", "slug": "series", "rom_count": 3}],
        }
        boom = RuntimeError(f"{listing} boom")
        fake_romm_api.list_collections_side_effect = boom if kind == "standard" else None
        fake_romm_api.list_smart_collections_side_effect = boom if kind == "smart" else None
        fake_romm_api.list_virtual_collections_side_effect = boom if kind == "virtual" else None

        units = await library.sync._fetcher.build_work_queue()

        assert {u.collection_kind for u in units} == {"standard", "smart", "virtual"} - {kind}
        assert listing not in {name for name, _args, _kwargs in fake_romm_api.call_log}

    @pytest.mark.asyncio
    async def test_a_virtual_type_with_no_enabled_id_is_never_listed(self, make_library, fake_romm_api):
        """Only the virtual types the enabled ids encode are listed, so another type failing cannot fail the build."""
        library = make_library(romm_api=fake_romm_api)
        series_id = base64.urlsafe_b64encode(json.dumps({"name": "Halo", "type": "collection"}).encode()).decode()
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {series_id: True}}
        fake_romm_api.virtual_collections = {
            "collection": [{"id": series_id, "name": "Halo", "slug": "halo", "rom_count": 2}],
        }
        fake_romm_api.list_virtual_collections_side_effect_by_type = {
            "franchise": RuntimeError("franchise endpoint down"),
        }

        units = await library.sync._fetcher.build_work_queue()

        assert [(u.name, u.virtual_type) for u in units] == [("Halo", "collection")]
        listed = [args for name, args, _kwargs in fake_romm_api.call_log if name == "list_virtual_collections"]
        assert listed == [("collection",)]

    @pytest.mark.parametrize(
        ("kind", "failing_listing", "label"),
        [
            ("standard", "list_collections_side_effect", "standard"),
            ("smart", "list_smart_collections_side_effect", "smart"),
            ("virtual", "list_virtual_collections_side_effect", "franchise"),
        ],
    )
    @pytest.mark.asyncio
    async def test_the_log_names_the_listing_that_failed(
        self, make_library, fake_romm_api, caplog, kind, failing_listing, label
    ):
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {kind: {"7": True}}
        setattr(fake_romm_api, failing_listing, RuntimeError("Connection refused"))

        with caplog.at_level(logging.WARNING), pytest.raises(RuntimeError):
            await library.sync._fetcher.build_work_queue()

        assert f"Failed to list {label} collections for the work queue: Connection refused" in caplog.text

    @pytest.mark.asyncio
    async def test_skips_disabled_collections_in_all_buckets(self, make_library, fake_romm_api):
        """Collections returned by the API but not in enabled_ids are filtered out."""
        library = make_library(romm_api=fake_romm_api)
        library.settings["enabled_platforms"] = {}
        # Only the "1" user / "5" smart / "100" virtual collections are enabled.
        library.settings["enabled_collections"] = {
            "standard": {"1": True, "2": False},
            "smart": {"5": True, "6": False},
            "virtual": {"100": True, "200": False},
        }

        fake_romm_api.collections = [
            {"id": "1", "name": "Enabled User", "slug": "eu", "rom_count": 1},
            {"id": "2", "name": "Disabled User", "slug": "du", "rom_count": 1},
        ]
        fake_romm_api.smart_collections = [
            {"id": "5", "name": "Enabled Smart", "slug": "es", "rom_count": 1},
            {"id": "6", "name": "Disabled Smart", "slug": "ds", "rom_count": 1},
        ]
        fake_romm_api.virtual_collections = {
            "franchise": [
                {"id": "100", "name": "Enabled Franchise", "slug": "ef", "rom_count": 1},
                {"id": "200", "name": "Disabled Franchise", "slug": "df", "rom_count": 1},
            ],
        }

        units = await library.sync._fetcher.build_work_queue()

        # Only enabled collections survive the cid-not-in-enabled_ids skip.
        assert [u.name for u in units] == ["Enabled User", "Enabled Smart", "Enabled Franchise"]
        kinds = [u.collection_kind for u in units]
        assert kinds == ["standard", "smart", "virtual"]


class TestGetCollectionsVirtualFailOpen:
    """get_collections is per-virtual-type fail-open (#1538)."""

    @pytest.mark.asyncio
    async def test_one_virtual_type_failure_still_lists_the_other(self, make_library, fake_romm_api):
        """AC1 fail-open at the use case: one failing virtual type never fails
        get_collections nor drops the healthy type's collection."""
        library = make_library(romm_api=fake_romm_api)
        # The franchise type is down; the collection type answers normally.
        fake_romm_api.virtual_collections = {
            "collection": [{"id": "vc-1", "name": "Series One", "slug": "s1", "rom_count": 2}],
        }
        fake_romm_api.list_virtual_collections_side_effect_by_type = {
            "franchise": RuntimeError("franchise endpoint down"),
        }

        result = await library.sync._fetcher.get_collections()

        assert result["success"] is True
        # The healthy collection-type virtual collection is present and tagged...
        by_id = {c["id"]: c for c in result["collections"]}
        assert by_id["vc-1"]["kind"] == "virtual"
        assert by_id["vc-1"]["virtual_type"] == "collection"
        assert by_id["vc-1"]["is_own"] is True
        # ...and the failed franchise type contributes nothing (no franchise-typed row).
        assert not [c for c in result["collections"] if c.get("virtual_type") == "franchise"]


class TestGetCollectionsMalformedListing:
    @pytest.mark.asyncio
    async def test_a_standard_listing_that_is_not_a_list_fails_the_call(self, make_library):
        """The adapter raises on a non-list answer, and the standard listing's failure fails the whole call."""
        from adapters.romm.romm_api import RommApiAdapter

        client = MagicMock()
        client.request.side_effect = lambda path: {"detail": "not a list"} if path == "/api/collections" else []
        library = make_library(romm_api=RommApiAdapter(client))
        call = library.sync._fetcher.get_collections()

        with pytest.raises(RommApiError) as excinfo:
            await call

        assert classify_error(excinfo.value) == (
            "server_unreachable",
            "Unexpected response from /api/collections: dict",
        )


_UNREADABLE_LISTINGS = pytest.mark.parametrize(
    ("answer", "detail"),
    [
        ({"detail": "not a list"}, "RomM answered with a dict, not a list"),
        (["n64"], "an item is a str, not an object"),
        ([{"slug": "n64", "fs_slug": "n64", "id": None}], "platform n64 has no usable id"),
    ],
    ids=["no-list", "item-no-object", "folder-without-id"],
)


class TestPlatformListingThatIsNotAList:
    """The Library page's two platform reads let the adapter's unreadable-listing error reach the caller (#2761 D8)."""

    @staticmethod
    def _library_over(make_library, answer):
        from adapters.romm.romm_api import RommApiAdapter

        client = MagicMock()
        client.request.return_value = answer
        return make_library(romm_api=RommApiAdapter(client))

    @_UNREADABLE_LISTINGS
    @pytest.mark.asyncio
    async def test_get_platforms_fails(self, make_library, answer, detail):
        library = self._library_over(make_library, answer)
        call = library.sync._fetcher.get_platforms()

        with pytest.raises(RommApiError) as excinfo:
            await call

        assert classify_error(excinfo.value) == (
            "platform_listing_unreadable",
            f"RomM's platform list could not be read (/api/platforms): {detail}",
        )

    @_UNREADABLE_LISTINGS
    @pytest.mark.asyncio
    async def test_set_all_platforms_sync_fails_and_writes_nothing(self, make_library, answer, detail):
        library = self._library_over(make_library, answer)
        library.settings["enabled_platforms"] = {"n64": True}
        call = library.sync._fetcher.set_all_platforms_sync(False)

        with pytest.raises(RommApiError) as excinfo:
            await call

        assert classify_error(excinfo.value)[0] == "platform_listing_unreadable"
        assert library.settings["enabled_platforms"] == {"n64": True}


class TestSaveCollectionsSync:
    """save_collections_sync — batch-stamp a filtered subset into one kind bucket (#1539)."""

    def test_stamps_multiple_ids_in_one_write(self, library):
        """Every id in the list lands enabled in the kind bucket, one persist."""
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {}}
        recorder = library.settings_persister

        result = library.sync._fetcher.save_collections_sync(["10", "20", "30"], "standard", True)

        assert result == {"success": True}
        bucket = library.settings["enabled_collections"]["standard"]
        assert bucket == {"10": True, "20": True, "30": True}
        # A single settings write for the whole batch.
        assert recorder.save_count == 1

    def test_disable_stamps_false_without_touching_other_buckets(self, library):
        """Disabling a subset writes False for those ids and leaves siblings intact."""
        library.settings["enabled_collections"] = {
            "standard": {},
            "smart": {"5": True, "6": True},
            "virtual": {},
        }

        result = library.sync._fetcher.save_collections_sync(["5"], "smart", False)

        assert result == {"success": True}
        assert library.settings["enabled_collections"]["smart"] == {"5": False, "6": True}

    def test_coerces_non_string_ids_to_string_keys(self, library):
        """Integer ids are coerced to string keys (parity with save_collection_sync)."""
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {}}

        library.sync._fetcher.save_collections_sync([7, 8], "standard", True)

        bucket = library.settings["enabled_collections"]["standard"]
        assert bucket == {"7": True, "8": True}

    def test_rejects_invalid_kind(self, library):
        """An unknown kind refuses with ``invalid_kind``, no write."""
        recorder = library.settings_persister
        save_collections_sync = library.sync._fetcher.save_collections_sync

        with pytest.raises(Refused) as excinfo:
            save_collections_sync(["1"], "bogus", True)

        assert excinfo.value.reason == "invalid_kind"
        assert "Invalid collection kind" in excinfo.value.message
        assert recorder.save_count == 0

    def test_rejects_non_list_ids(self, library):
        """A non-list ids argument from the wire refuses with ``invalid_ids``, no write."""
        recorder = library.settings_persister
        save_collections_sync = library.sync._fetcher.save_collections_sync

        with pytest.raises(Refused) as excinfo:
            save_collections_sync("not-a-list", "standard", True)

        assert excinfo.value.reason == "invalid_ids"
        assert excinfo.value.message == "collection_ids must be a list"
        assert recorder.save_count == 0

    def test_empty_ids_is_a_success_no_op(self, library):
        """An empty id list stamps nothing and does not write settings."""
        library.settings["enabled_collections"] = {"standard": {"1": True}, "smart": {}, "virtual": {}}
        recorder = library.settings_persister

        result = library.sync._fetcher.save_collections_sync([], "standard", True)

        assert result == {"success": True}
        # Unchanged bucket, no persist.
        assert library.settings["enabled_collections"]["standard"] == {"1": True}
        assert recorder.save_count == 0

    def test_materializes_missing_buckets_before_stamping(self, library):
        """A settings dict seeded without enabled_collections gets all buckets."""
        library.settings.pop("enabled_collections", None)

        library.sync._fetcher.save_collections_sync(["100"], "virtual", True)

        ec = library.settings["enabled_collections"]
        assert ec["virtual"]["100"] is True
        assert ec["standard"] == {}
        assert ec["smart"] == {}


class TestBuildWorkQueueOwnerScope:
    """build_work_queue applies the collection owner scope (#1532)."""

    @staticmethod
    def _seed(fake_romm_api):
        """Two user, two smart (one own / one foreign each), one virtual — all enabled."""
        fake_romm_api.collections = [
            {"id": "1", "name": "Mine", "slug": "mine", "rom_count": 1, "user_id": 7},
            {"id": "2", "name": "Theirs", "slug": "theirs", "rom_count": 1, "user_id": 8},
        ]
        fake_romm_api.smart_collections = [
            {"id": "5", "name": "MySmart", "slug": "ms", "rom_count": 1, "user_id": 7},
            {"id": "6", "name": "TheirSmart", "slug": "ts", "rom_count": 1, "user_id": 8},
        ]
        fake_romm_api.virtual_collections = {
            "franchise": [{"id": "100", "name": "Mario", "slug": "mario", "rom_count": 1}],
        }

    @staticmethod
    def _enable_all(library):
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {
            "standard": {"1": True, "2": True},
            "smart": {"5": True, "6": True},
            "virtual": {"100": True},
        }

    @pytest.mark.asyncio
    async def test_own_scope_drops_foreign_keeps_own_and_virtual(self, make_library, fake_romm_api):
        """AC2: a foreign user + foreign smart collection are excluded; own + ALL virtual survive."""
        library = make_library(romm_api=fake_romm_api)
        self._enable_all(library)
        self._seed(fake_romm_api)
        library.settings["romm_user_id"] = 7
        library.settings["collection_owner_scope"] = "own"

        units = await library.sync._fetcher.build_work_queue()

        assert [u.name for u in units] == ["Mine", "MySmart", "Mario"]

    @pytest.mark.asyncio
    async def test_all_scope_keeps_every_collection(self, make_library, fake_romm_api):
        """AC3: the default "all" scope syncs every collection — today's behaviour, byte-for-byte."""
        library = make_library(romm_api=fake_romm_api)
        self._enable_all(library)
        self._seed(fake_romm_api)
        library.settings["romm_user_id"] = 7
        library.settings["collection_owner_scope"] = "all"

        units = await library.sync._fetcher.build_work_queue()

        assert [u.name for u in units] == ["Mine", "Theirs", "MySmart", "TheirSmart", "Mario"]

    @pytest.mark.asyncio
    async def test_own_scope_unknown_identity_keeps_every_collection(self, make_library, fake_romm_api):
        """AC4 (load-bearing): "own" with no known identity must drop nothing."""
        library = make_library(romm_api=fake_romm_api)
        self._enable_all(library)
        self._seed(fake_romm_api)
        library.settings.pop("romm_user_id", None)
        library.settings["collection_owner_scope"] = "own"

        units = await library.sync._fetcher.build_work_queue()

        assert [u.name for u in units] == ["Mine", "Theirs", "MySmart", "TheirSmart", "Mario"]

    @pytest.mark.asyncio
    async def test_own_scope_is_default_all_when_setting_absent(self, make_library, fake_romm_api):
        """No collection_owner_scope setting → treated as "all" (nothing dropped)."""
        library = make_library(romm_api=fake_romm_api)
        self._enable_all(library)
        self._seed(fake_romm_api)
        library.settings["romm_user_id"] = 7
        library.settings.pop("collection_owner_scope", None)

        units = await library.sync._fetcher.build_work_queue()

        assert [u.name for u in units] == ["Mine", "Theirs", "MySmart", "TheirSmart", "Mario"]


class TestTryUnitIncrementalSkip:
    """Tests for _try_unit_incremental_skip() exception fallback."""

    @pytest.mark.asyncio
    async def test_falls_back_on_delta_api_exception(self, make_library, fake_romm_api):
        """Lines 447-451: delta-fetch raises => warning logged, returns None to force full fetch."""
        library = make_library(romm_api=fake_romm_api)

        fake_romm_api.list_roms_newest_first_side_effect = RuntimeError("delta boom")

        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)
        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        # Falls back to "force full fetch" sentinel.
        assert result is None


def _seed_completed_run(uow):
    """A completed SyncRun so the skip gate has a ``last_sync`` to diff against."""
    from domain.sync_run import SyncRun

    run = SyncRun.start(id="r1", at="2025-01-01T00:00:00", platforms_planned=1, roms_planned=3)
    run.complete("2025-01-01T00:00:00", ["N64"], [])
    with uow:
        uow.sync_runs.save(run)


class TestIncrementalSkipGroupParity:
    """Skip-gate parity with sibling groups (#1296 / ADR-0021): the platform
    rom_count is compared against ALL persisted rows, not just the bound reps."""

    @pytest.mark.asyncio
    async def test_skips_when_all_persisted_rows_match_server_count(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        # A 3-sibling group: one bound representative + two unbound siblings.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        # No server rows updated after the stamp → delta total 0. RomM's rom_count
        # (all siblings) matches the 3 persisted rows → skip. Under the old
        # bound-only count this platform full-fetched forever.
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        # The reconstructed unit_roms are the bound representatives (the shortcuts).
        assert {r["id"] for r in result} == {10}

    @pytest.mark.asyncio
    async def test_a_skip_keeps_what_the_last_sync_stored_of_whether_romm_has_a_file(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", has_file_on_disk=False)
        _seed_persisted_rom(uow, 20, app_id=1002, group_key="igdb:200:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"]: r["has_file_on_disk"] for r in result} == {10: False, 20: True}

    @pytest.mark.asyncio
    async def test_no_skip_when_server_count_differs_from_persisted(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_completed_run(uow)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        # Server reports 3 ROMs but only 2 are persisted → a new sibling appeared.
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_null_group_key_forces_full_fetch_backfill(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_completed_run(uow)
        # A legacy bound row whose sibling_group_key was never captured — even
        # though the count matches, the backfill forces a full fetch.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key=None)
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None


class TestIncrementalSkipZeroBoundRows:
    """Skip-gate guard for a mass-deleted platform (on-device #1025).

    Deleting every RomM shortcut leaves the ``roms`` rows behind as
    unbind-only (their ``shortcut_app_id`` cleared, ADR-0007). A completed
    run, an unchanged server, and matching counts otherwise satisfy the
    skip — but the skip reconstructs the unit's ROMs from the *bound* rows,
    so with zero bindings the reconstructed list is empty and the diff sees
    nothing to re-add. The guard must fall through to a full fetch instead.
    """

    @pytest.mark.asyncio
    async def test_no_skip_when_zero_bound_rows(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_completed_run(uow)
        # Rows persist but every shortcut_app_id was cleared by the mass delete;
        # each carries a group key so the backfill gate would NOT fire — the
        # only reason to full-fetch is the zero-bindings guard under test.
        _seed_persisted_rom(uow, 10, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_fetch_platform_unit_full_fetches_when_zero_bound_rows(self, make_library, fake_romm_api):
        """End-to-end: the mass-deleted platform re-paginates its ROMs (skipped=False)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_completed_run(uow)
        _seed_persisted_rom(uow, 10, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        # The full-fetch path paginates the live server list back into the re-add path.
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "name": f"G{i}"} for i in range(3)}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        unit_roms, skipped = await library.sync._fetcher.fetch_platform_unit(unit)

        assert skipped is False
        assert len(unit_roms) == 3

    @pytest.mark.asyncio
    async def test_skips_when_a_bound_row_survives(self, make_library, fake_romm_api):
        """Guard is scoped to zero bindings: one surviving shortcut still skips."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        # One bound representative survives + two unbound siblings → registry_count > 0.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"] for r in result} == {10}


def _seed_platform_stamp(uow, slug, *, at, rom_count, fetch_id=None, rom_ids=(), fetch_started_at=None):
    """Persist a per-platform completion stamp (ADR-0023) so the skip can honor it.

    ``fetch_id`` is the generation the stamp's fetch marked its rows with (#1504);
    ``None`` lets a test's rows carry none, since every row then counts. That
    pairing is a test convenience: production writes a generation on every stamp
    with a checksum, and a stamp without one predates the checksum.
    ``rom_ids`` are the ids the stamp's fetch returned, whose checksum the skip
    compares RomM's id set with — none by default, which is what the fake serves
    for a platform it holds no ROMs for. ``fetch_started_at`` defaults to ``at``.
    """
    from domain.platform_skip import rom_id_checksum
    from domain.platform_sync_state import PlatformSyncState

    with uow:
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(
                platform_folder=slug,
                at=at,
                rom_count=rom_count,
                fetch_id=fetch_id,
                fetch_started_at=fetch_started_at or at,
                rom_id_checksum=rom_id_checksum(rom_ids),
            )
        )


# Before every stamp's reference in these tests (fetch start 2025-01-01 less ten
# minutes): a ROM RomM last updated then leaves the skip standing.
_OLD_UPDATED_AT = "2024-06-01T00:00:00+00:00"


def _seed_stamp_from_before_031(uow, slug, *, rom_count, fetch_id):
    """Persist a stamp as migration 031 leaves one written before it: no fetch start, no checksum."""
    from domain.platform_sync_state import PlatformSyncState

    with uow:
        uow.platform_sync_state.save(
            PlatformSyncState.stamp(
                platform_folder=slug, at="2025-01-01T00:00:00", rom_count=rom_count, fetch_id=fetch_id
            )
        )


class TestIncrementalSkipSupersededRows:
    """Superseded rows must stop defeating the skip forever (#1504).

    RomM re-creating a ROM under a new id leaves the old row behind unbound, and
    ADR-0007 keeps it as an identity anchor. Counting it inflated the local total
    past the server's ``rom_count``, so such a platform full-fetched on every
    single sync. The stamp's fetch generation is what excludes it — nothing is
    deleted.
    """

    @pytest.mark.asyncio
    async def test_platform_with_superseded_rows_skips_again(self, make_library, fake_romm_api):
        """The headline case: 2 server ROMs, 4 local rows (2 superseded) → skip."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new")
        # The two rows the last complete fetch returned.
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 25136, app_id=1002, group_key="igdb:200:1", fetch_id="run-new")
        # Their superseded predecessors: unbound, ids the server has since dropped.
        _seed_persisted_rom(uow, 4375, app_id=None, group_key="igdb:100:1", fetch_id="run-old")
        _seed_persisted_rom(uow, 4376, app_id=None, group_key="igdb:200:1", fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"] for r in result} == {25135, 25136}

    @pytest.mark.asyncio
    async def test_superseded_rows_are_not_deleted_by_the_skip(self, make_library, fake_romm_api):
        """The skip excludes the superseded rows from the count but leaves them on
        disk — ADR-0007's identity anchors survive (no destructive op here)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new")
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 4375, app_id=None, group_key="igdb:100:1", fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        assert await library.sync._fetcher._try_unit_incremental_skip(unit) is not None

        with uow:
            superseded = uow.roms.get(4375)
        assert superseded is not None
        assert superseded.last_fetch_id == "run-old"

    @pytest.mark.asyncio
    async def test_skip_repeats_because_the_reference_point_never_drifts(self, make_library, fake_romm_api):
        """Two consecutive skips, not just the first.

        A skipped unit returns before any apply chunk, so neither the stamp's
        generation nor the rows' generation is rewritten. The skip therefore
        compares against the SAME reference point every run — the failure mode
        that would wedge the skip off after exactly one success.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new")
        # A bound representative plus an UNBOUND sibling — both rode the last
        # fetch, so both count. An unbound sibling is absent from the reconstructed
        # list, which is exactly what a re-stamp on skip would lose.
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 25136, app_id=None, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 4375, app_id=None, group_key="igdb:100:1", fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        first = await library.sync._fetcher._try_unit_incremental_skip(unit)
        second = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert first is not None
        assert second is not None
        assert {r["id"] for r in first} == {r["id"] for r in second} == {25135}
        with uow:
            stamp = uow.platform_sync_state.get("n64")
            sibling = uow.roms.get(25136)
        assert stamp is not None
        assert stamp.fetch_id == "run-new"
        assert sibling is not None
        assert sibling.last_fetch_id == "run-new"

    @pytest.mark.asyncio
    async def test_genuine_divergence_still_full_fetches(self, make_library, fake_romm_api):
        """A real local/server gap must NOT be masked by the generation filter: RomM
        serves a third ROM the last fetch did not return → full fetch."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(
            uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new", rom_ids=(25135, 25136)
        )
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 25136, app_id=1002, group_key="igdb:200:1", fetch_id="run-new")
        # A superseded row must never stand in for the third server ROM.
        _seed_persisted_rom(uow, 4375, app_id=None, group_key="igdb:100:1", fetch_id="run-old")
        fake_romm_api.roms = {
            i: {"id": i, "platform_id": 1, "updated_at": _OLD_UPDATED_AT} for i in (25135, 25136, 25137)
        }
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_no_row_carries_the_stamps_generation_forces_full_fetch(self, make_library, fake_romm_api):
        """Every row predates the stamp's generation → nothing countable → full fetch."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new")
        _seed_persisted_rom(uow, 4375, app_id=1001, group_key="igdb:100:1", fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_dropped_null_key_row_no_longer_forces_a_backfill_fetch(self, make_library, fake_romm_api):
        """A dropped row's NULL group key can never be filled in, so it must not
        wedge the platform into a full fetch on every sync forever."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new")
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        # Superseded by 25135 and dropped by the server before the key was ever
        # captured — no fetch will return it again to backfill it.
        _seed_persisted_rom(uow, 4375, app_id=None, group_key=None, fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"] for r in result} == {25135}

    @pytest.mark.asyncio
    async def test_current_generation_null_key_row_still_forces_a_backfill_fetch(self, make_library, fake_romm_api):
        """The gate is narrowed, not disabled: a row the last fetch returned with
        no group key is backfillable and still costs a full fetch."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new")
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key=None, fetch_id="run-new")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_pre_migration_stamp_backfills_on_any_null_key_row(self, make_library, fake_romm_api):
        """A stamp with no generation cannot say which rows its fetch saw, so it
        keeps the pre-#1504 behaviour and lets any NULL-key row force the fetch."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id=None)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", fetch_id=None)
        _seed_persisted_rom(uow, 11, app_id=None, group_key=None, fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_pre_migration_stamp_is_fetched_in_full(self, make_library, fake_romm_api):
        """A stamp written before the generation contract predates migration 031 too,
        so it records no checksum and no fetch start: the platform is fetched in full
        rather than skipping through the upgrade (#743 D2)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_stamp_from_before_031(uow, "n64", rom_count=2, fetch_id=None)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", fetch_id=None)
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1", fetch_id=None)
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None


class TestIncrementalSkipBoundRowNotReturned:
    """A bound row the stamp's fetch did not return no longer holds the skip (#743 D10).

    Such a row is a version gone from RomM, hidden or deleted, that the stale
    removal kept bound. The stamp's checksum records that its fetch did not return
    it, so an unchanged id set and nothing updated since leave nothing for a full
    fetch to learn: the platform skips, the row stays bound, and the rebuilt unit
    carries it. A re-import that reissued an id changes the id set, so the full
    fetch the same-dump move needs still happens.
    """

    @pytest.mark.asyncio
    async def test_bound_row_of_an_older_generation_no_longer_holds_the_skip(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new", rom_ids=(1, 2))
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id="run-new")
        # Deleted on RomM before the stamping fetch, still bound.
        _seed_persisted_rom(uow, 3, app_id=5003, group_key="igdb:3:1", fetch_id="run-old")
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "updated_at": _OLD_UPDATED_AT} for i in (1, 2)}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        unit_roms, skipped = await library.sync._fetcher.fetch_platform_unit(unit)

        assert skipped is True
        assert {r["id"] for r in unit_roms} == {1, 2, 3}
        with uow:
            assert uow.roms.get(3).shortcut_app_id == 5003

    @pytest.mark.asyncio
    async def test_bound_row_with_no_generation_no_longer_holds_the_skip(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new", rom_ids=(1, 2))
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 3, app_id=5003, group_key="igdb:3:1", fetch_id=None)
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "updated_at": _OLD_UPDATED_AT} for i in (1, 2)}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"] for r in result} == {1, 2, 3}

    @pytest.mark.asyncio
    async def test_a_reissued_id_forces_a_full_fetch(self, make_library, fake_romm_api):
        """RomM serving the gone version's dump under a new id changes the id set, so the platform is walked."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new", rom_ids=(1, 2))
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 3, app_id=5003, group_key="igdb:3:1", fetch_id="run-old")
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "updated_at": _OLD_UPDATED_AT} for i in (1, 2, 4)}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        unit_roms, skipped = await library.sync._fetcher.fetch_platform_unit(unit)

        assert skipped is False
        assert {r["id"] for r in unit_roms} == {1, 2, 4}

    @pytest.mark.asyncio
    async def test_skips_when_every_bound_row_carries_the_generation(self, make_library, fake_romm_api):
        """The control: every bound row rode the stamp's fetch, and an unbound row of
        an older generation holds nothing off."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new")
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 3, app_id=None, group_key="igdb:3:1", fetch_id="run-old")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"] for r in result} == {1, 2}

    @pytest.mark.asyncio
    async def test_pre_migration_stamp_is_fetched_in_full_whatever_generation_a_bound_row_carries(
        self, make_library, fake_romm_api
    ):
        """A stamp with no generation predates migration 031 as well, so it records no
        checksum: full fetch (#743 D2)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_stamp_from_before_031(uow, "n64", rom_count=2, fetch_id=None)
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-old")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id=None)
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None


class TestIncrementalSkipFromPlatformStamp:
    """Per-platform completion stamp drives the skip even without a completed run (ADR-0023 / #1025).

    A run that durably synced a platform but was cancelled/crashed before the
    whole run finished leaves NO completed ``SyncRun`` (so the library-wide
    ``last_sync`` never advances) but DOES leave a per-platform stamp. The skip
    compares RomM's answer with that stamp's fetch start and checksum.
    """

    @pytest.mark.asyncio
    async def test_skip_fires_from_stamp_without_completed_run(self, make_library, fake_romm_api):
        """The crash-resume scenario: stamp present, NO completed run → still skips."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        # NO completed run is seeded — only the per-platform stamp.
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert {r["id"] for r in result} == {10}

    @pytest.mark.asyncio
    async def test_a_revoked_stamp_never_skips(self, make_library, fake_romm_api):
        """The crash-resume scenario above with the stamp's skip revoked: a full fetch, and no probe."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        with uow:
            uow.platform_sync_state.revoke_skip("n64")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None
        assert not [c for c in fake_romm_api.call_log if c[0] == "list_roms_newest_first"]

    @pytest.mark.asyncio
    async def test_the_reference_is_the_fetch_start_less_the_margin(self, make_library, fake_romm_api):
        """The stamp's fetch start less ten minutes, not its ``completed_at``, is the reference (#743 D1).

        The fetch started at 23:00 and the run completed an hour later. A ROM last
        updated at 22:50, the reference itself, is not after it: skip. The one
        request asks RomM for the newest ROM and sends no time filter.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_completed_run(uow)
        _seed_platform_stamp(
            uow, "n64", at="2025-06-01T00:00:00", rom_count=1, rom_ids=(10,), fetch_started_at="2025-05-31T23:00:00"
        )
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1, "updated_at": "2025-05-31T22:50:00+00:00"}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None
        assert [c[:2] for c in fake_romm_api.call_log] == [("list_roms_newest_first", (1,))]

    @pytest.mark.asyncio
    async def test_a_rom_edited_after_the_fetch_started_but_before_the_run_completed_is_fetched_in_full(
        self, make_library, fake_romm_api
    ):
        """#743 Done when: an edit between the platform's fetch and the run's completion is seen next sync."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(
            uow, "n64", at="2025-06-01T00:00:00", rom_count=1, rom_ids=(10,), fetch_started_at="2025-05-31T23:00:00"
        )
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1, "updated_at": "2025-05-31T23:30:00+00:00"}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_the_full_fetch_log_says_which_rom_was_newer_than_the_reference(
        self, make_library, fake_romm_api, logger, caplog
    ):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(
            uow, "n64", at="2025-06-01T00:00:00", rom_count=1, rom_ids=(10,), fetch_started_at="2025-05-31T23:00:00"
        )
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1, "updated_at": "2025-05-31T23:30:00+00:00"}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        with caplog.at_level(logging.INFO, logger=logger.name):
            await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert (
            "Per-unit fetch N64: newest updated_at 2025-05-31T23:30:00+00:00 is after the reference "
            "2025-05-31T22:50:00+00:00; 1 visible id, checksum matches the stamp's"
        ) in caplog.text

    @pytest.mark.asyncio
    async def test_the_full_fetch_log_says_when_the_answer_could_not_be_read(
        self, make_library, fake_romm_api, logger, caplog
    ):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, rom_ids=(10,))
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        with caplog.at_level(logging.INFO, logger=logger.name):
            await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert "Per-unit fetch N64: RomM's answer could not be read (" in caplog.text

    @pytest.mark.asyncio
    async def test_a_rom_with_no_readable_updated_at_is_fetched_in_full(self, make_library, fake_romm_api):
        """Nothing establishes that such a ROM is unchanged, so it holds the skip off."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, rom_ids=(10,))
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_as_many_roms_added_as_removed_with_nothing_newer_is_fetched_in_full(
        self, make_library, fake_romm_api
    ):
        """#743 Done when: the count and every ``updated_at`` agree, only the id set differs."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-1", rom_ids=(10, 11))
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", fetch_id="run-1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:110:1", fetch_id="run-1")
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "updated_at": _OLD_UPDATED_AT} for i in (10, 12)}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_a_stamp_without_a_checksum_is_fetched_in_full_without_asking_romm(self, make_library, fake_romm_api):
        """#743 Done when: every stamp upgraded by migration 031 records none."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_stamp_from_before_031(uow, "n64", rom_count=1, fetch_id="run-1")
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", fetch_id="run-1")
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1, "updated_at": _OLD_UPDATED_AT}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None
        assert not [c for c in fake_romm_api.call_log if c[0] == "list_roms_newest_first"]

    @pytest.mark.asyncio
    async def test_the_skip_check_is_one_request(self, make_library, fake_romm_api):
        """#743 Done when: a skipped platform costs RomM exactly one request, whatever its size."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        ids = tuple(range(1, 1201))
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=len(ids), fetch_id="run-1", rom_ids=ids)
        _seed_persisted_rom(uow, 1, app_id=1001, group_key="igdb:1:1", fetch_id="run-1")
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "updated_at": _OLD_UPDATED_AT} for i in ids}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=len(ids))

        _unit_roms, skipped = await library.sync._fetcher.fetch_platform_unit(unit)

        assert skipped is True
        assert [c[:2] for c in fake_romm_api.call_log] == [("list_roms_newest_first", (1,))]

    @pytest.mark.asyncio
    async def test_a_changed_server_rom_count_alone_does_not_hold_the_skip(self, make_library, fake_romm_api):
        """RomM's platform count includes hidden ROMs, so it no longer decides the skip (#743 D2).

        The stamped count (3) differs from the server's (4) — a hidden ROM
        deleted, say — while the visible ids and every ``updated_at`` are as the
        stamp recorded: the platform skips.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 13, app_id=None, group_key="igdb:100:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=4)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is not None

    @pytest.mark.asyncio
    async def test_no_skip_when_stamp_and_zero_bound_rows(self, make_library, fake_romm_api):
        """Guard precedence: even with a valid stamp, zero bound rows force a full fetch.

        The zero-bound-rows guard (a mass-deleted platform, ADR-0007) is checked
        before the stamp reference is trusted, so a stamp can never resurrect a
        skip that has no shortcuts to reconstruct.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_no_stamp_never_skips_even_with_completed_run(self, make_library, fake_romm_api):
        """The stamp is the SOLE skip authority: no stamp → full fetch, run history irrelevant.

        A completed run alone cannot vouch for a platform's completeness — its
        shortcuts may have been locally removed and only partially re-applied
        since (the #1025 silent-gap scenario). With a completed run seeded but
        no stamp, the skip must NOT fire and no delta probe is sent.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_completed_run(uow)  # finished at 2025-01-01T00:00:00, no stamp
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None
        delta_calls = [c for c in fake_romm_api.call_log if c[0] == "list_roms_newest_first"]
        assert not delta_calls  # no stamp → no probe; the guard rejects before any server call


class TestAGroupWithSeveralShortcutsIsFetchedInFull:
    """A platform holding a group with more than one bound row is not skipped until it has converged (#2645)."""

    @pytest.mark.asyncio
    async def test_two_bound_rows_of_one_group_refuse_the_skip_and_ask_romm_nothing(
        self, make_library, fake_romm_api, caplog
    ):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, rom_ids=(10, 11))
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:100:1")
        for rom_id in (10, 11):
            fake_romm_api.roms[rom_id] = {"id": rom_id, "platform_id": 1, "updated_at": "2024-01-01T00:00:00+00:00"}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        with caplog.at_level(logging.INFO):
            result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None
        assert not [c for c in fake_romm_api.call_log if c[0] == "list_roms_newest_first"]
        assert "holds more than one shortcut" in caplog.text

    @pytest.mark.asyncio
    async def test_a_bound_row_an_earlier_fetch_returned_still_refuses_the_skip(self, make_library, fake_romm_api):
        """A version RomM no longer lists keeps an older generation, and converges as well (D1)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new", rom_ids=(10,))
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:100:1", fetch_id="run-old")
        # RomM's answer matches the stamp: only the convergence holds the skip off.
        fake_romm_api.roms[10] = {"id": 10, "platform_id": 1, "updated_at": "2024-01-01T00:00:00+00:00"}
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        assert await library.sync._fetcher._try_unit_incremental_skip(unit) is None

    @pytest.mark.asyncio
    async def test_the_plan_predicts_no_skip_for_it(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 2}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:100:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False


class TestStaleStampPartialGapRegression:
    """#1025 silent-gap: a stale stamp must never skip a platform left partially bound.

    The whole fix — the apply-start stamp clear (``sync_orchestrator``) and the
    local-removal stamp invalidation (``shortcut_removal``) — exists so this exact
    state can't arise with a surviving stamp. This pins the fetcher end of the
    contract: given the partial state, the presence or absence of the stamp is the
    SOLE decider of the wrongful skip, so clearing the stamp is what closes the gap.
    """

    @pytest.mark.asyncio
    async def test_stale_stamp_skips_partial_platform_but_cleared_stamp_refetches(self, make_library, fake_romm_api):
        """The interrupted-re-apply aftermath: 5 persisted rows, only 2 rebound before a
        crash, 3 still unbound. The server is unchanged (delta 0) and its rom_count (5)
        still equals the 5 persisted rows — every count the skip matches on lines up,
        and there is NO completed run, so the stamp alone can drive a skip.

        With the stale stamp present the skip FIRES (the bug: the 3 unbound games are
        never recreated). Once the stamp is cleared — exactly what the apply-start clear
        / local-removal invalidation does — the platform full-fetches and recreates them.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        # Two rebound representatives (chunk 0 committed before the crash) ...
        _seed_persisted_rom(uow, 10, app_id=1010, group_key="igdb:10:1")
        _seed_persisted_rom(uow, 11, app_id=1011, group_key="igdb:11:1")
        # ... and three siblings the crashed run never rebound (still unbound).
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:12:1")
        _seed_persisted_rom(uow, 13, app_id=None, group_key="igdb:13:1")
        _seed_persisted_rom(uow, 14, app_id=None, group_key="igdb:14:1")
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=5)

        # A surviving stale stamp (rom_count still matches the server) → wrongful skip.
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=5)
        skipped = await library.sync._fetcher._try_unit_incremental_skip(unit)
        assert skipped is not None, "baseline: a stale stamp over a partially-bound platform skips (the bug)"
        assert {r["id"] for r in skipped} == {10, 11}  # only the 2 rebound rows reconstruct — 3 games lost

        # The fix clears that stamp; with no stamp and no completed run there is no
        # time reference at all, so the skip cannot fire and the platform re-fetches.
        with uow:
            uow.platform_sync_state.delete("n64")
        assert await library.sync._fetcher._try_unit_incremental_skip(unit) is None


class TestFetchPlatformUnit:
    """Tests for fetch_platform_unit() — wrong-type guard, error propagation, pagination."""

    @pytest.mark.asyncio
    async def test_raises_on_non_platform_unit(self, library):
        """Line 478: fetch_platform_unit must reject collection units."""
        unit = WorkUnit(type="collection", id="1", name="Coll", slug="", rom_count=0)
        with pytest.raises(ValueError, match="non-platform unit"):
            await library.sync._fetcher.fetch_platform_unit(unit)

    @pytest.mark.asyncio
    async def test_first_page_exception_propagates(self, make_library, fake_romm_api):
        """A page-fetch failure must raise so the orchestrator aborts before stale-cleanup.

        Previous behaviour swallowed the exception and returned ``([], False)``
        — which classified every existing ROM as stale and wiped the Steam
        shortcut library. See #630.
        """
        library = make_library(romm_api=fake_romm_api)
        # No prior sync => incremental skip returns None and we fall through to pagination.

        fake_romm_api.list_roms_side_effect = RuntimeError("page boom")

        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=10)
        with pytest.raises(RuntimeError, match="page boom"):
            await library.sync._fetcher.fetch_platform_unit(unit)

    @pytest.mark.asyncio
    async def test_second_page_exception_propagates(self, make_library, fake_romm_api):
        """Page 1 OK + page 2 raises must propagate so partial accumulation never
        reaches the stale-cleanup pass. See #630.

        ``fail_on_next`` arms the first call to raise, which would fire on
        page 1 — instead we wrap ``list_roms`` to raise on the second call
        after the first page's bytes are already consumed by the caller.
        """
        library = make_library(romm_api=fake_romm_api)

        # Seed exactly one full page worth of ROMs (500 items at limit=500) so a
        # full page 1 advances the offset and a second request is attempted.
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "name": f"G{i}"} for i in range(LIST_PAGE_SIZE)}

        original_list_roms = fake_romm_api.list_roms
        call_count = {"n": 0}

        def list_roms_with_second_page_failure(platform_id, limit=LIST_PAGE_SIZE, offset=0):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise RuntimeError("page 2 boom")
            return original_list_roms(platform_id, limit, offset)

        fake_romm_api.list_roms = list_roms_with_second_page_failure  # type: ignore[method-assign]

        unit = WorkUnit(
            type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=LIST_PAGE_SIZE + 100
        )
        with pytest.raises(RuntimeError, match="page 2 boom"):
            await library.sync._fetcher.fetch_platform_unit(unit)

    @pytest.mark.asyncio
    async def test_paginates_across_multiple_pages(self, make_library, fake_romm_api):
        """A full first page must trigger offset += limit and a second fetch."""
        library = make_library(romm_api=fake_romm_api)

        # One full page + a one-ROM tail at the 500-ROM page size => page 1 fills
        # to the limit, page 2 carries the tail (exercises offset += limit).
        rom_count = LIST_PAGE_SIZE + 1
        fake_romm_api.roms = {i: {"id": i, "platform_id": 1, "name": f"G{i}"} for i in range(rom_count)}

        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=rom_count)
        unit_roms, skipped = await library.sync._fetcher.fetch_platform_unit(unit)

        assert skipped is False
        assert len(unit_roms) == rom_count
        assert {r["platform_name"] for r in unit_roms} == {"N64"}


class TestTheWorkQueueNamesThePlatformsLeftOff:
    @pytest.mark.asyncio
    async def test_fetch_enabled_platforms_answers_every_listed_platform_it_does_not_sync(
        self, make_library, fake_romm_api
    ):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "N64", "slug": "n64"},
            {"id": 2, "name": "SNES", "slug": "snes"},
            {"id": 3, "name": "GBA", "slug": "gba"},
        ]
        library.settings["enabled_platforms"] = {"n64": True, "snes": False, "gba": False}

        _enabled, unwalked = await library.sync._fetcher._fetch_enabled_platforms()

        assert unwalked == (2, 3)

    @pytest.mark.asyncio
    async def test_every_collection_unit_carries_the_platforms_left_off_and_its_listed_members(
        self, make_library, fake_romm_api
    ):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "N64", "slug": "n64", "rom_count": 1},
            {"id": 2, "name": "GBA", "slug": "gba", "rom_count": 1},
        ]
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "rom_count": 2, "rom_ids": [10, 11]}]
        fake_romm_api.virtual_collections = {"franchise": [{"id": "fr-1", "name": "Mario", "rom_ids": [12]}]}
        library.settings["enabled_platforms"] = {"n64": True, "gba": False}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {"fr-1": True}}

        units = await library.sync._fetcher.build_work_queue()

        collections = [(u.id, u.member_rom_ids, u.unwalked_platform_ids) for u in units if u.type == "collection"]
        assert collections == [("7", (10, 11), (2,)), ("fr-1", (12,), (2,))]


def _seed_pages(fake_romm_api, *, platform_id, count):
    """Seed *count* ROMs on one platform so a full fetch paginates over them."""
    fake_romm_api.roms = {i: {"id": i, "platform_id": platform_id, "name": f"G{i}"} for i in range(count)}


class TestFetchProgressNarration:
    """Per-page ``fetching`` progress frames during the paginated fetch (#1025).

    The QAM's coarse bar sat frozen on "Applying shortcuts" for the minutes a
    large platform's fetch takes; the fetch now narrates page progress under the
    ``fetching`` stage. At the 500-ROM page size a large platform is only a
    handful of pages, so every page emits a frame
    (``_fetch_pages.FETCH_PROGRESS_PAGE_INTERVAL`` is 1) — "page 3/7" every few seconds.
    """

    @pytest.mark.asyncio
    async def test_platform_fetch_emits_per_page_fetching_frames(self, make_library, fake_romm_api, emit):
        library = make_library(romm_api=fake_romm_api)
        # 3084 ROMs at the 500-ROM page size → 7 pages (6 full + an 84-item tail).
        # Every page emits a frame (interval 1).
        rom_count = 3084
        _seed_pages(fake_romm_api, platform_id=1, count=rom_count)

        unit = WorkUnit(type="platform", id=1, name="GBA", slug="gba", platform_folder="gba", rom_count=rom_count)
        await library.sync._fetcher.fetch_platform_unit(unit, progress_step=3, progress_total_steps=12)

        frames = _fetching_frames(emit)
        assert [f["current"] for f in frames] == [1, 2, 3, 4, 5, 6, 7]
        # Every frame keeps the run's coarse position and names the platform+page,
        # and carries the ``fetch`` sub-stage so the bar fills the fetch sub-slice
        # (#1407).
        for f in frames:
            assert f["stage"] == "fetching"
            assert f["subStage"] == "fetch"
            assert f["step"] == 3
            assert f["totalSteps"] == 12
            assert f["total"] == 7
        assert frames[0]["message"] == "Fetching GBA (page 1/7)"
        assert frames[-1]["message"] == "Fetching GBA (page 7/7)"

    @pytest.mark.asyncio
    async def test_single_page_fetch_emits_one_frame(self, make_library, fake_romm_api, emit):
        library = make_library(romm_api=fake_romm_api)
        _seed_pages(fake_romm_api, platform_id=1, count=3)

        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)
        await library.sync._fetcher.fetch_platform_unit(unit, progress_step=1, progress_total_steps=1)

        frames = _fetching_frames(emit)
        assert [f["current"] for f in frames] == [1]
        assert frames[0]["message"] == "Fetching N64 (page 1/1)"

    @pytest.mark.asyncio
    async def test_incremental_skip_emits_no_fetching_frame(self, make_library, fake_romm_api, emit):
        """A platform that incremental-skips returns before any page → no frames."""

        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")

        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)
        _unit_roms, skipped = await library.sync._fetcher.fetch_platform_unit(
            unit, progress_step=1, progress_total_steps=1
        )

        assert skipped is True
        assert _fetching_frames(emit) == []

    @pytest.mark.asyncio
    async def test_no_step_context_leaves_bar_indeterminate(self, make_library, fake_romm_api, emit):
        """Callers that pass no coarse position (default 0) still narrate pages,
        but leave step/totalSteps at 0 so the main bar stays indeterminate."""

        library = make_library(romm_api=fake_romm_api)
        _seed_pages(fake_romm_api, platform_id=1, count=3)

        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=3)
        await library.sync._fetcher.fetch_platform_unit(unit)

        frames = _fetching_frames(emit)
        assert len(frames) == 1
        assert frames[0]["step"] == 0
        assert frames[0]["totalSteps"] == 0


class TestPlanEstimates:
    """build_work_queue's plan-time estimate riders (#1382).

    ``predicted_skip`` / ``collapsed_count`` / ``bound_count`` /
    ``new_shortcut_count`` are
    estimate-only fields that price the ``sync_plan`` payload — the fetch-time
    gate (``_try_unit_incremental_skip``) stays the sole skip authority
    (ADR-0023); see :class:`TestPredictionNeverFeedsSkipGate` for the guard.
    """

    @pytest.mark.asyncio
    async def test_predicts_skip_and_collapsed_count_when_local_conditions_hold(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        # A 3-sibling group: one bound representative + two unbound siblings —
        # collapses to ONE shortcut.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")

        units = await library.sync._fetcher.build_work_queue()

        assert len(units) == 1
        assert units[0].predicted_skip is True
        assert units[0].collapsed_count == 1

    @pytest.mark.asyncio
    async def test_a_revoked_stamp_predicts_no_skip_and_no_collapsed_count(self, make_library, fake_romm_api):
        """The estimate reads the stamp the gate reads, so a revoked one is no stamp here either."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        with uow:
            uow.platform_sync_state.revoke_skip("n64")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False
        assert units[0].collapsed_count is None

    @pytest.mark.asyncio
    async def test_bound_row_not_returned_predicts_a_skip(self, make_library, fake_romm_api):
        """A bound row the stamp's fetch did not return no longer holds the gate's
        skip (#743 D10), so the estimate prices the platform as one."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 2}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new")
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 3, app_id=5003, group_key="igdb:3:1", fetch_id="run-old")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is True

    @pytest.mark.asyncio
    async def test_every_bound_row_carrying_the_generation_predicts_skip(self, make_library, fake_romm_api):
        """The control for the case above: the stale row unbound, the skip returns."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 2}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new")
        _seed_persisted_rom(uow, 1, app_id=5001, group_key="igdb:1:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 2, app_id=5002, group_key="igdb:2:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 3, app_id=None, group_key="igdb:3:1", fetch_id="run-old")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is True

    @pytest.mark.asyncio
    async def test_a_group_with_two_bound_duplicates_counts_one_shortcut(self, make_library, fake_romm_api):
        """A pre-ADR-0021 group with two bound duplicates converges to one
        shortcut (#2645), so the plan estimate prices one per group."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].collapsed_count == 1

    @pytest.mark.asyncio
    async def test_never_synced_platform_predicts_no_skip_and_no_collapsed_count(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False
        assert units[0].collapsed_count is None

    @pytest.mark.asyncio
    async def test_partial_rows_without_stamp_predict_no_collapsed_count(self, make_library, fake_romm_api):
        """#1412: a never-synced but enabled platform carrying only partial
        collection-sibling rows (no completion stamp) must NOT price the ETA at
        the partial local count — the estimate omits collapsed_count so the
        frontend weights the unit at the full server rom_count instead.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        # A big platform whose only local rows are a couple of favorited siblings
        # (ADR-0021) — no stamp, because it was never synced as a platform.
        fake_romm_api.platforms = [{"id": 1, "name": "SNES", "slug": "snes", "rom_count": 3344}]
        library.settings["enabled_platforms"] = {"snes": True}
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", platform_slug="snes")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:101:1", platform_slug="snes")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False
        assert units[0].collapsed_count is None
        # bound_count is NOT stamp-gated: those two favorited siblings really do
        # have Steam shortcuts, so they are genuinely updates, not creates.
        assert units[0].bound_count == 2

    @pytest.mark.asyncio
    async def test_bound_count_counts_rows_carrying_a_shortcut(self, make_library, fake_romm_api):
        """#1511: the count of rows already bound to a Steam shortcut, which the
        frontend prices at the cheap update rate instead of the create rate."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:101:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:102:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].bound_count == 2

    @pytest.mark.asyncio
    async def test_bound_count_is_zero_for_a_platform_with_no_persisted_rows(self, make_library, fake_romm_api):
        """Zero is knowledge, not absence: a never-synced platform mirrors
        nothing, so every planned item really is a create."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].bound_count == 0

    @pytest.mark.asyncio
    async def test_force_full_sync_shape_keeps_bound_count_so_the_re_apply_prices_as_updates(
        self, make_library, fake_romm_api
    ):
        """The #1511 over-read: a Force Full Sync clears every completion stamp
        but unbinds nothing, so the run is all cheap updates. Without
        bound_count the plan prices it as a fresh import (~4x the real cost)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 2}]
        library.settings["enabled_platforms"] = {"n64": True}
        # No stamp — exactly what clear_sync_cache leaves behind — but the rows
        # keep their shortcut_app_id.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:101:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False
        assert units[0].collapsed_count is None
        assert units[0].bound_count == 2

    @pytest.mark.asyncio
    async def test_force_full_sync_of_a_sibling_heavy_platform_mints_nothing(self, make_library, fake_romm_api):
        """The #1517 over-read: a Force Full Sync drops the collapsed count, so
        the unit is weighed at the pre-collapse rom_count — which counts each
        sibling duplicate. Deriving creates by subtracting the bound rows from
        that weight prices every duplicate as a phantom new shortcut (plus a
        cover download it never performs); new_shortcut_count reports none,
        because the clear takes the stamps and not the bindings.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 4}]
        library.settings["enabled_platforms"] = {"n64": True}
        # No stamp — what clear_sync_cache leaves behind. Two sibling groups
        # (ADR-0021), each a bound representative plus an unbound duplicate.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=1002, group_key="igdb:200:1")
        _seed_persisted_rom(uow, 13, app_id=None, group_key="igdb:200:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].collapsed_count is None
        assert units[0].bound_count == 2
        assert units[0].new_shortcut_count == 0

    @pytest.mark.asyncio
    async def test_never_synced_partial_platform_counts_the_unmirrored_remainder(self, make_library, fake_romm_api):
        """The safety-critical shape (#1412 / #1517): a never-synced platform
        whose only local rows are collection siblings (ADR-0021). Counting
        creates from the known rows alone would price a handful of items for a
        whole platform — a short read. The unmirrored server ROMs count too, so
        creates + bound rows still cover the full rom_count.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "SNES", "slug": "snes", "rom_count": 100}]
        library.settings["enabled_platforms"] = {"snes": True}
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1", platform_slug="snes")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:101:1", platform_slug="snes")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:102:1", platform_slug="snes")

        units = await library.sync._fetcher.build_work_queue()

        # One unbound group + the 97 server ROMs no row is held for.
        assert units[0].new_shortcut_count == 98
        assert units[0].bound_count == 2
        assert units[0].new_shortcut_count + units[0].bound_count == units[0].rom_count

    @pytest.mark.asyncio
    async def test_first_ever_sync_counts_every_server_rom_as_a_create(self, make_library, fake_romm_api):
        """Nothing persisted, nothing bound — the whole platform is new work."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].new_shortcut_count == 3
        assert units[0].bound_count == 0

    @pytest.mark.asyncio
    async def test_partially_applied_platform_mints_only_its_unbound_groups(self, make_library, fake_romm_api):
        """A fetched-but-not-fully-applied platform: the groups that never got a
        shortcut are the creates, the bound rows the updates."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 4}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=4)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:200:1")
        _seed_persisted_rom(uow, 13, app_id=None, group_key="igdb:300:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].new_shortcut_count == 2
        assert units[0].bound_count == 1
        # The two terms partition the collapsed count — no item priced twice.
        assert units[0].new_shortcut_count + units[0].bound_count == units[0].collapsed_count

    @pytest.mark.asyncio
    async def test_a_changed_server_count_still_predicts_a_skip_and_keeps_collapsed_count(
        self, make_library, fake_romm_api
    ):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        # Server reports 4 ROMs since the 3-ROM stamp: the gate no longer reads the
        # count (#743 D2), so neither does the estimate, and the persisted rows
        # still collapse to a displayable count.
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 4}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=3)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=1002, group_key="igdb:200:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is True
        assert units[0].collapsed_count == 2

    @pytest.mark.asyncio
    async def test_backfill_pending_predicts_no_skip(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 1}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1)
        # A legacy row with no group key forces the gate's backfill full fetch;
        # the keyless row is a singleton for the collapsed count.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key=None)

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False
        assert units[0].collapsed_count == 1

    @pytest.mark.asyncio
    async def test_dropped_null_key_row_predicts_a_skip(self, make_library, fake_romm_api):
        """The estimate replays the gate's generation-gated backfill too, so a
        dropped keyless row no longer prices a phantom full fetch every run."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 1}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new")
        _seed_persisted_rom(uow, 25135, app_id=1001, group_key="igdb:100:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 4375, app_id=None, group_key=None, fetch_id="run-old")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is True

    @pytest.mark.asyncio
    async def test_zero_bound_rows_predicts_no_skip(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 2}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=2)
        # Mass delete left unbind-only rows (ADR-0007) — the gate re-fetches.
        _seed_persisted_rom(uow, 10, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].predicted_skip is False

    @pytest.mark.asyncio
    async def test_unstamped_collection_is_predicted_fetched_and_carries_no_counts(self, make_library, fake_romm_api):
        """Without a stamp a collection's membership is unknown — it is predicted
        to be fetched, every count stays None, and the seed prices the unit
        exactly as it did pre-#1511."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = []
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "slug": "faves", "rom_count": 4}]
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}

        units = await library.sync._fetcher.build_work_queue()

        assert [u.type for u in units] == ["collection"]
        assert units[0].predicted_skip is False
        assert units[0].collapsed_count is None
        # None, NOT 0 — the platform side reports 0 for "nothing mirrored", but a
        # collection with no stamp has no member set to count at all (#1511).
        assert units[0].bound_count is None
        # Platform-only: a collection's rows belong to their platform's unit, so
        # counting creates here would price the same shortcuts twice (#1517).
        assert units[0].new_shortcut_count is None

    @pytest.mark.asyncio
    async def test_stamped_collection_counts_its_bound_members(self, make_library, fake_romm_api):
        """#1511: a stamped collection's member set comes from the stamp (no ROM
        fetch), so its already-bound members price at the cheap update rate."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = []
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "slug": "faves", "rom_count": 3}]
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}
        # Three members; two already hold a Steam shortcut.
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=1002, group_key="igdb:101:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:102:1")
        _seed_collection_stamp(
            uow,
            "7",
            "standard",
            updated_at="2026-01-01T00:00:00",
            completed_at="2026-01-01T00:00:00",
            rom_count=3,
            member_rom_ids=(10, 11, 12),
        )

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].bound_count == 2
        assert units[0].new_shortcut_count is None

    @pytest.mark.asyncio
    async def test_stamped_collection_ignores_members_with_no_persisted_row(self, make_library, fake_romm_api):
        """A stale member set can name ROMs no longer persisted locally; those
        are not bound and must not be counted (estimate-only, no freshness probe)."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = []
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "slug": "faves", "rom_count": 2}]
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_collection_stamp(
            uow,
            "7",
            "standard",
            updated_at="2026-01-01T00:00:00",
            completed_at="2026-01-01T00:00:00",
            rom_count=2,
            member_rom_ids=(10, 999),
        )

        units = await library.sync._fetcher.build_work_queue()

        assert units[0].bound_count == 1

    @pytest.mark.asyncio
    async def test_an_unstamped_virtual_collection_carries_no_bound_count(self, make_library, fake_romm_api):
        """The count is read from the stamp's stored member set only, so an
        unstamped collection is omitted and priced as all-creates."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = []
        fake_romm_api.virtual_collections = {
            "franchise": [{"id": "fr-1", "name": "Zelda", "slug": "zelda", "rom_count": 5}]
        }
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {"fr-1": True}}
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")

        units = await library.sync._fetcher.build_work_queue()

        assert [u.collection_kind for u in units] == ["virtual"]
        assert units[0].bound_count is None

    @pytest.mark.asyncio
    async def test_a_stamped_virtual_collection_counts_its_bound_members(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = []
        fake_romm_api.virtual_collections = {
            "franchise": [{"id": "fr-1", "name": "Zelda", "slug": "zelda", "rom_count": 2, "rom_ids": [10, 11]}]
        }
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {}, "smart": {}, "virtual": {"fr-1": True}}
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_collection_stamp(
            uow,
            "fr-1",
            "virtual",
            updated_at="",
            completed_at="2026-06-01T00:00:00",
            rom_count=2,
            member_rom_ids=(10, 11),
        )

        units = await library.sync._fetcher.build_work_queue()

        assert [(u.collection_kind, u.bound_count) for u in units] == [("virtual", 1)]

    @pytest.mark.asyncio
    async def test_collection_bound_count_read_failure_leaves_the_field_none(self, make_library, fake_romm_api):
        """Fail-open, like the platform sibling: a DB failure degrades the
        estimate to its pre-#1511 reading, never the plan."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = []
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "slug": "faves", "rom_count": 3}]
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}

        def _boom():
            raise RuntimeError("db down")

        library.sync._fetcher._uow_factory = _boom

        units = await library.sync._fetcher.build_work_queue()

        assert len(units) == 1
        assert units[0].bound_count is None

    @pytest.mark.asyncio
    async def test_a_failed_collection_read_leaves_its_prediction_unknown(self, make_library, fake_romm_api):
        """Fail-open: a DB failure leaves ``predicted_skip`` absent rather than predicting either way (#2623)."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = []
        fake_romm_api.collections = [
            {"id": 7, "name": "Faves", "rom_count": 1, "rom_ids": [10], "updated_at": "2026-01-01T00:00:00"}
        ]
        library.settings["enabled_platforms"] = {}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}

        def _boom():
            raise RuntimeError("db down")

        library.sync._fetcher._uow_factory = _boom

        units = await library.sync._fetcher.build_work_queue()

        assert [u.type for u in units] == ["collection"]
        assert units[0].predicted_skip is None

    @pytest.mark.asyncio
    async def test_force_full_sync_clears_stamps_so_plan_predicts_no_skips(self, make_library, fake_romm_api):
        """clear_sync_cache runs BEFORE the run, so a forced plan reads no stamps.

        Pins the PLATFORM-vs-COLLECTION asymmetry the clear exposes (#1511): a
        platform keeps its ``bound_count`` (read straight from the rows, no stamp
        gate) while a collection loses its — a collection's membership is knowable
        only from the stamp the clear just deleted, so its unit reverts to create
        pricing for that run. The estimate reads long, never short.
        """
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 1}]
        library.settings["enabled_platforms"] = {"n64": True}
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        # A stamped collection with one bound member. Its member row sits on
        # another platform so it cannot perturb the N64 unit's own counts.
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "slug": "faves", "rom_count": 1}]
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}
        _seed_persisted_rom(uow, 20, app_id=2001, group_key="igdb:200:1", platform_slug="snes")
        _seed_collection_stamp(
            uow,
            "7",
            "standard",
            updated_at="2026-01-01T00:00:00",
            completed_at="2026-01-01T00:00:00",
            rom_count=1,
            member_rom_ids=(20,),
        )

        before = {u.name: u for u in await library.sync._fetcher.build_work_queue()}
        assert before["N64"].predicted_skip is True
        assert before["N64"].collapsed_count == 1
        assert before["Faves"].bound_count == 1

        await library.sync.clear_sync_cache()

        after = {u.name: u for u in await library.sync._fetcher.build_work_queue()}
        assert after["N64"].predicted_skip is False
        # The stamp clear also drops the collapsed count (#1412 gate): the forced
        # re-apply recreates every shortcut, so the ETA is priced at the full
        # server rom_count, not the (now stale) persisted collapse. The rows
        # survive the clear, but without a stamp the count is not emitted.
        assert after["N64"].collapsed_count is None
        # The platform's BINDING survives the clear, and so does its bound_count —
        # it reads the rows directly, so the re-apply is priced as a walk of cheap
        # updates (#1511).
        assert after["N64"].bound_count == 1
        # The collection is the opposite case, and this pairing is the point: its
        # shortcut is just as intact, but the clear deleted its stamp, and a
        # collection's count is read from the stamp only, so it is absent — not
        # 0. Absent means the seed prices the unit's items as creates for this
        # run.
        assert after["Faves"].bound_count is None
        with uow:
            assert uow.roms.get(20).shortcut_app_id == 2001

    @pytest.mark.asyncio
    async def test_estimate_read_failure_leaves_fields_none_and_plan_intact(self, make_library, fake_romm_api):
        """Fail-open: a DB failure degrades the estimate, never the plan."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}

        def _boom():
            raise RuntimeError("db down")

        library.sync._fetcher._uow_factory = _boom

        units = await library.sync._fetcher.build_work_queue()

        assert len(units) == 1
        assert units[0].predicted_skip is None
        assert units[0].collapsed_count is None
        assert units[0].bound_count is None


_LISTED_AT = "2026-01-01T00:00:00"


def _seed_unchanged_collection(library, fake_romm_api, *, kind="standard", listing=None, stamp=True, pre_032=False):
    """A collection whose listing matches its stamp: members 10 and 11; N64 has a unit, GBA is left off.

    *listing* overrides fields of the listing entry; *stamp* ``False`` leaves it
    unstamped, *pre_032* stamps it without a fetch start or a checksum.
    """
    cid = "fr-1" if kind == "virtual" else 7
    entry = {"id": cid, "name": "Faves", "rom_count": 2, "rom_ids": [10, 11], "updated_at": _LISTED_AT}
    entry.update(listing or {})
    fake_romm_api.platforms = [
        {"id": 1, "name": "N64", "slug": "n64", "rom_count": 0},
        {"id": 2, "name": "GBA", "slug": "gba", "rom_count": 0},
    ]
    library.settings["enabled_platforms"] = {"n64": True, "gba": False}
    if kind == "virtual":
        fake_romm_api.virtual_collections = {"franchise": [entry]}
    else:
        fake_romm_api.collections = [entry]
    library.settings["enabled_collections"] = {
        "standard": {} if kind == "virtual" else {"7": True},
        "smart": {},
        "virtual": {"fr-1": True} if kind == "virtual" else {},
    }
    if stamp:
        _seed_collection_stamp(
            library.uow,
            str(cid),
            kind,
            updated_at="" if kind == "virtual" else _LISTED_AT,
            completed_at="2026-06-01T00:30:00+00:00",
            rom_count=2,
            member_rom_ids=(10, 11),
            fetch_started_at=None if pre_032 else "2026-06-01T00:10:00+00:00",
            listing_rom_ids=None if pre_032 else (10, 11),
        )


def _seed_a_game_with_two_shortcuts(library, *, slug):
    """Member 10 and a version Faves does not list, both bound under one game's key, on *slug*."""
    _seed_persisted_rom(library.uow, 10, app_id=1010, group_key="igdb:10:2", platform_slug=slug)
    _seed_persisted_rom(library.uow, 30, app_id=1030, group_key="igdb:10:2", platform_slug=slug)


class TestThePlanPredictsWhatTheCollectionGateDecides:
    """A collection unit's ``predicted_skip`` is the collection gate's answer when its probe finds nothing (#2623 D1).

    Each case runs the plan, then the gate on the unit the plan built, over the
    same stored state; the fake's probe answers no member updated, the one
    condition the prediction does not replay.
    """

    @pytest.mark.parametrize(
        ("case", "expected"),
        [
            ("unchanged", True),
            ("listing_without_updated_at", False),
            ("virtual_without_updated_at", True),
            ("no_stamp", False),
            ("updated_at_changed", False),
            ("listed_ids_changed", False),
            ("stamp_without_fetch_start_or_checksum", False),
            ("game_to_converge_on_a_platform_left_off", False),
            ("game_with_two_shortcuts_on_a_platform_with_a_unit", True),
        ],
    )
    @pytest.mark.asyncio
    async def test_the_prediction_agrees_with_the_gate(self, make_library, fake_romm_api, case, expected):
        library = make_library(romm_api=fake_romm_api)
        if case == "listing_without_updated_at":
            _seed_unchanged_collection(library, fake_romm_api, listing={"updated_at": None})
        elif case == "virtual_without_updated_at":
            _seed_unchanged_collection(library, fake_romm_api, kind="virtual", listing={"updated_at": None})
        elif case == "no_stamp":
            _seed_unchanged_collection(library, fake_romm_api, stamp=False)
        elif case == "updated_at_changed":
            _seed_unchanged_collection(library, fake_romm_api, listing={"updated_at": "2026-02-01T00:00:00"})
        elif case == "listed_ids_changed":
            _seed_unchanged_collection(library, fake_romm_api, listing={"rom_ids": [10, 11, 12]})
        elif case == "stamp_without_fetch_start_or_checksum":
            _seed_unchanged_collection(library, fake_romm_api, pre_032=True)
        elif case == "game_to_converge_on_a_platform_left_off":
            _seed_unchanged_collection(library, fake_romm_api)
            _seed_a_game_with_two_shortcuts(library, slug="gba")
        elif case == "game_with_two_shortcuts_on_a_platform_with_a_unit":
            _seed_unchanged_collection(library, fake_romm_api)
            _seed_a_game_with_two_shortcuts(library, slug="n64")
        else:
            _seed_unchanged_collection(library, fake_romm_api)

        units = await library.sync._fetcher.build_work_queue()
        [unit] = [u for u in units if u.type == "collection"]
        skip = await library.collection_fetcher._try_collection_incremental_skip(unit)

        assert unit.predicted_skip is expected
        assert (skip.member_rom_ids is not None) is expected


class TestTheSyncKeepsThePlatformsIds:
    """Every sync keeps each listed platform's record, whose slug and folder the platform's system is asked with."""

    @pytest.mark.asyncio
    async def test_every_listed_platform_is_kept_switched_off_ones_too(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [
            {"id": 1, "name": "N64", "slug": "n64", "fs_slug": "n64", "rom_count": 3, "igdb_id": 4},
            {"id": 2, "name": "SNES", "slug": "snes", "fs_slug": "sfc", "rom_count": 2, "igdb_id": 19, "tgdb_id": 6},
        ]
        library.settings["enabled_platforms"] = {"n64": True, "sfc": False}

        await library.sync._fetcher.build_work_queue()

        with library.sync._fetcher._uow_factory() as uow:
            kept = decode_platform_ids(uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept == {
            "n64": KeptPlatform(
                slug="n64", fs_slug="n64", platform_id=1, name="N64", ids={"fs_slug": "n64", "igdb_id": 4}
            ),
            "sfc": KeptPlatform(
                slug="snes",
                fs_slug="sfc",
                platform_id=2,
                name="SNES",
                ids={"fs_slug": "sfc", "igdb_id": 19, "tgdb_id": 6},
            ),
        }

    @pytest.mark.asyncio
    async def test_each_platform_is_kept_by_its_folder_with_every_identifier_rom_m_sent(
        self, make_library, fake_romm_api
    ):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.set_version("5.4.1")
        fake_romm_api.platforms = [LISTED_GAMECUBE, {**LISTED_GAMECUBE, "id": 13, "fs_slug": "gamecube", "newdb_id": 7}]
        library.settings["enabled_platforms"] = {"gc": True, "gamecube": True}

        await library.sync._fetcher.build_work_queue()

        with library.sync._fetcher._uow_factory() as uow:
            raw = json.loads(uow.kv_config.get(PLATFORM_IDS_KEY) or "{}")
        identifiers = {key: value for key, value in LISTED_GAMECUBE.items() if key.endswith(("_id", "_slug"))}
        assert raw == {
            "gc": {
                "slug": "ngc",
                "fs_slug": "gc",
                "id": 12,
                "name": "Nintendo GameCube",
                "is_identified": True,
                "romm_version": "5.4.1",
                "ids": identifiers,
            },
            "gamecube": {
                "slug": "ngc",
                "fs_slug": "gamecube",
                "id": 13,
                "name": "Nintendo GameCube",
                "is_identified": True,
                "romm_version": "5.4.1",
                "ids": {**identifiers, "fs_slug": "gamecube", "newdb_id": 7},
            },
        }

    @pytest.mark.asyncio
    async def test_a_record_kept_before_the_folder_was_is_filled_by_the_next_sync(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [LISTED_GAMECUBE]
        library.settings["enabled_platforms"] = {"gc": True}
        with library.sync._fetcher._uow_factory() as uow:
            uow.kv_config.set(PLATFORM_IDS_KEY, '{"ngc": {"igdb_id": 21, "name": "Nintendo GameCube"}}')

        await library.sync._fetcher.build_work_queue()

        with library.sync._fetcher._uow_factory() as uow:
            kept = decode_platform_ids(uow.kv_config.get(PLATFORM_IDS_KEY))
        assert kept is not None
        assert list(kept) == ["gc"]
        assert (kept["gc"].slug, kept["gc"].platform_id, kept["gc"].ids["ra_id"]) == ("ngc", 12, 16)

    @pytest.mark.asyncio
    async def test_a_write_that_fails_leaves_the_plan_and_says_so(self, make_library, fake_romm_api, caplog):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 3}]
        library.settings["enabled_platforms"] = {"n64": True}

        def _boom():
            raise RuntimeError("db down")

        library.platform_systems._uow_factory = _boom

        units = await library.sync._fetcher.build_work_queue()

        assert [unit.slug for unit in units] == ["n64"]
        assert "Could not keep the platforms' ids" in caplog.text


class TestGetPlatformsCarriesNoDerivedCount:
    """The payload is RomM's own numbers — nothing derived from the persisted rows.

    It used to garnish a post-collapse shortcut count per platform for the old
    toggle label. The Library page's list shows ``rom_count``, so the garnish had
    no reader, and reading it cost a scan of every persisted ``roms`` row inside
    a ``BEGIN IMMEDIATE`` on the call that gates the page's first paint (#1815).
    ``collapsed_shortcut_count`` itself is alive and still prices a sync unit —
    :class:`TestPlanEstimates` covers that half.
    """

    @pytest.mark.asyncio
    async def test_a_synced_platform_reports_the_server_count_and_nothing_else(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 4}]
        # Stamped and persisted — the exact state that used to produce a garnish.
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=4)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 11, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 12, app_id=None, group_key="igdb:100:1")
        _seed_persisted_rom(uow, 13, app_id=1002, group_key=None)

        result = await library.sync._fetcher.get_platforms()

        assert result["success"] is True
        entry = result["platforms"][0]
        assert entry["rom_count"] == 4
        assert set(entry) == {"id", "name", "slug", "fs_slug", "rom_count", "sync_enabled"}

    @pytest.mark.asyncio
    async def test_the_platform_list_needs_no_database_at_all(self, make_library, fake_romm_api):
        """A dead database no longer even reaches the platform list."""
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 4}]

        def _boom():
            raise RuntimeError("db down")

        library.sync._fetcher._uow_factory = _boom

        result = await library.sync._fetcher.get_platforms()

        assert result["success"] is True
        assert result["platforms"][0]["rom_count"] == 4


class TestPredictionNeverFeedsSkipGate:
    """ADR-0023 guard: the plan-time prediction rides the payload only — the
    fetch-time gate's decision is IDENTICAL whatever the unit's estimate
    fields say."""

    @pytest.mark.asyncio
    async def test_skip_eligible_platform_skips_regardless_of_prediction_fields(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1)
        _seed_persisted_rom(uow, 10, app_id=1001, group_key="igdb:100:1")
        base = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        results = [
            await library.sync._fetcher._try_unit_incremental_skip(unit)
            for unit in (
                base,
                replace(base, predicted_skip=False, collapsed_count=None),
                replace(base, predicted_skip=True, collapsed_count=1),
            )
        ]

        assert all(r is not None for r in results)
        assert [{rom["id"] for rom in r} for r in results] == [{10}] * 3

    @pytest.mark.asyncio
    async def test_ineligible_platform_full_fetches_even_when_prediction_says_skip(self, make_library, fake_romm_api):
        """A (wrong) predicted_skip=True can only mis-estimate, never mis-skip."""
        library = make_library(romm_api=fake_romm_api)
        # No stamp, no rows — the gate must full-fetch.
        unit = WorkUnit(
            type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1, predicted_skip=True
        )

        result = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert result is None

    @pytest.mark.asyncio
    async def test_the_collection_gate_decides_the_same_whatever_its_prediction(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        _seed_unchanged_collection(library, fake_romm_api)
        [skipping] = [u for u in await library.sync._fetcher.build_work_queue() if u.type == "collection"]
        fetching = replace(skipping, collection_updated_at="2026-02-01T00:00:00")

        gate = library.collection_fetcher._try_collection_incremental_skip
        answers = [
            (await gate(replace(unit, predicted_skip=p))).member_rom_ids
            for unit in (skipping, fetching)
            for p in (None, False, True)
        ]

        assert answers == [[10, 11]] * 3 + [None] * 3


class TestAskRommForRoms:
    """``ask_romm_for_roms`` — one exact-id question per ROM, read only as far as it proves."""

    @pytest.mark.asyncio
    async def test_each_answer_is_what_its_question_proved(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        fake_romm_api.roms[1] = {"id": 1, "name": "Still here"}
        fake_romm_api.get_rom_once_side_effect_by_id[2] = RommNotFoundError("Rom with id 2 not found")
        fake_romm_api.get_rom_once_side_effect_by_id[3] = RommApiError("HTTP 404: Not Found")
        fake_romm_api.roms[4] = {"id": 40}

        answers = await library.sync._fetcher.ask_romm_for_roms([4, 3, 2, 1, 1])

        assert answers.answers == {1: "present", 2: "gone", 3: "unknown", 4: "unknown"}
        assert sorted(args for name, args, _kwargs in fake_romm_api.call_log if name == "get_rom_once") == [
            (1,),
            (2,),
            (3,),
            (4,),
        ]

    @pytest.mark.asyncio
    async def test_asking_about_nothing_sends_nothing(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)

        assert await library.sync._fetcher.ask_romm_for_roms([]) == ExactAnswers({}, {})
        assert fake_romm_api.call_log == []


class TestTheHiddenSet:
    """Each sync asks RomM once for every ROM the user hid, and the collection units follow it (#2502 D2, D4)."""

    @staticmethod
    def _seed(library, fake_romm_api):
        fake_romm_api.platforms = [{"id": 1, "name": "N64", "slug": "n64", "rom_count": 2}]
        fake_romm_api.roms = {rid: {"id": rid, "platform_id": 1, "collection_ids": [7]} for rid in (10, 11)}
        fake_romm_api.collections = [{"id": 7, "name": "Faves", "rom_count": 2}]
        library.settings["enabled_platforms"] = {"n64": False}
        library.settings["enabled_collections"] = {"standard": {"7": True}, "smart": {}, "virtual": {}}

    @pytest.mark.asyncio
    async def test_the_work_queue_asks_once_and_the_run_holds_the_answer(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        self._seed(library, fake_romm_api)
        fake_romm_api.hidden_rom_ids = {11}

        await library.sync._fetcher.build_work_queue()

        assert [c[0] for c in fake_romm_api.call_log].count("list_hidden_roms") == 1
        assert library.sync._box.run_hidden_rom_ids == frozenset({11})

    @pytest.mark.asyncio
    async def test_a_collection_unit_s_members_are_its_listing_less_the_hidden_ones(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        self._seed(library, fake_romm_api)
        fake_romm_api.hidden_rom_ids = {11}

        units = await library.sync._fetcher.build_work_queue()

        assert [u.member_rom_ids for u in units if u.type == "collection"] == [(10,)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("unreadable", ["raises", "no-index"])
    async def test_an_answer_that_cannot_be_read_establishes_nothing(
        self, make_library, fake_romm_api, caplog, unreadable
    ):
        library = make_library(romm_api=fake_romm_api)
        self._seed(library, fake_romm_api)
        fake_romm_api.hidden_rom_ids = {11}
        if unreadable == "raises":
            fake_romm_api.list_hidden_roms_side_effect = RommApiError("boom")
        else:
            fake_romm_api.list_hidden_roms_answer = {"items": [], "total": 1}

        with caplog.at_level(logging.WARNING):
            units = await library.sync._fetcher.build_work_queue()

        assert library.sync._box.run_hidden_rom_ids is None
        assert [u.member_rom_ids for u in units if u.type == "collection"] == [(10, 11)]
        assert "hidden" in caplog.text


class TestAHiddenGameIsLeftOutOfAPlatformSkip:
    """A skipped platform never rebuilds a version the user hid whose game no version of the last fetch holds (D2)."""

    @staticmethod
    def _seed(library, fake_romm_api, *, hidden_key, sibling):
        uow = library.uow
        _seed_platform_stamp(
            uow, "n64", at="2025-01-01T00:00:00", rom_count=2, fetch_id="run-new", rom_ids=(10, *sibling)
        )
        _seed_persisted_rom(uow, 10, app_id=1010, group_key="igdb:10:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 11, app_id=1011, group_key=hidden_key, fetch_id="run-old")
        for rom_id in sibling:
            _seed_persisted_rom(uow, rom_id, app_id=None, group_key=hidden_key, fetch_id="run-new")
        for rom_id in (10, 11, *sibling):
            fake_romm_api.roms[rom_id] = {"id": rom_id, "platform_id": 1, "updated_at": _OLD_UPDATED_AT}
        fake_romm_api.hidden_rom_ids = {11}
        library.sync._box.run_hidden_rom_ids = frozenset({11})

    @pytest.mark.asyncio
    @pytest.mark.parametrize("hidden_key", ["igdb:11:1", None], ids=["its-own-game", "no-group-key"])
    async def test_a_game_whose_every_version_is_hidden_is_not_rebuilt(self, make_library, fake_romm_api, hidden_key):
        library = make_library(romm_api=fake_romm_api)
        self._seed(library, fake_romm_api, hidden_key=hidden_key, sibling=())
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        rebuilt = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert [rom["id"] for rom in rebuilt] == [10]

    @pytest.mark.asyncio
    async def test_a_hidden_version_whose_game_the_last_fetch_returned_is_rebuilt(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        self._seed(library, fake_romm_api, hidden_key="igdb:11:1", sibling=(12,))
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=2)

        rebuilt = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert sorted(rom["id"] for rom in rebuilt) == [10, 11]

    @pytest.mark.asyncio
    async def test_a_platform_whose_every_bound_row_is_left_out_still_skips(self, make_library, fake_romm_api):
        """The bound-row guard counts the rows left out: the platform skips and rebuilds nothing, so 11 goes stale."""
        library = make_library(romm_api=fake_romm_api)
        uow = library.uow
        _seed_platform_stamp(uow, "n64", at="2025-01-01T00:00:00", rom_count=1, fetch_id="run-new", rom_ids=(10,))
        _seed_persisted_rom(uow, 10, app_id=None, group_key="igdb:10:1", fetch_id="run-new")
        _seed_persisted_rom(uow, 11, app_id=1011, group_key="igdb:11:1", fetch_id="run-old")
        for rom_id in (10, 11):
            fake_romm_api.roms[rom_id] = {"id": rom_id, "platform_id": 1, "updated_at": _OLD_UPDATED_AT}
        fake_romm_api.hidden_rom_ids = {11}
        library.sync._box.run_hidden_rom_ids = frozenset({11})
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        rebuilt = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert rebuilt == []

    @pytest.mark.asyncio
    async def test_without_a_hidden_set_every_bound_row_is_rebuilt(self, make_library, fake_romm_api):
        library = make_library(romm_api=fake_romm_api)
        self._seed(library, fake_romm_api, hidden_key="igdb:11:1", sibling=())
        library.sync._box.run_hidden_rom_ids = None
        unit = WorkUnit(type="platform", id=1, name="N64", slug="n64", platform_folder="n64", rom_count=1)

        rebuilt = await library.sync._fetcher._try_unit_incremental_skip(unit)

        assert sorted(rom["id"] for rom in rebuilt) == [10, 11]
