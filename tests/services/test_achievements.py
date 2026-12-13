import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fakes.fake_active_core_resolver import FakeActiveCoreResolver
from fakes.fake_path_exists_reader import FakePathExistsReader
from fakes.fake_platform_systems import FakePlatformSystems
from fakes.fake_retrodeck_folders import FakeRetroDeckFolders
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.running_loop import running_loop
from fakes.system_time import FakeClock

from domain.rom import Rom
from lib.errors import (
    RommConnectionError,
    RommForbiddenError,
    RommNotFoundError,
    RommServerError,
    RommTimeoutError,
)
from services.achievements import AchievementsService, AchievementsServiceConfig, NoRaUsername
from services.game_detail import GameDetailService, GameDetailServiceConfig


def _seed_rom(uow: FakeUnitOfWork, rom_id: int, *, app_id=None, ra_id=None, name="Game", platform_slug="snes") -> None:
    """Seed one ``Rom`` row into *uow* (the synced-shortcut registry).

    *app_id* defaults to ``1000 + rom_id`` so the ROM is bound; pass ``ra_id``
    to expose a RetroAchievements id for the achievements reads.
    """
    rom = Rom(
        rom_id=rom_id,
        platform_slug=platform_slug,
        name=name,
        fs_name=f"game_{rom_id}.sfc",
        shortcut_app_id=app_id if app_id is not None else 1000 + rom_id,
        last_synced_at="2026-01-01T00:00:00",
        ra_id=ra_id,
    )
    with uow:
        uow.roms.save(rom)


@pytest.fixture
def clock():
    """FakeClock pinned to a synthetic instant.

    Shared between AchievementsService and GameDetailService so cache seeds
    stamped via ``clock.time()`` are comparable across both services.
    """
    return FakeClock(now=datetime(2026, 1, 1, tzinfo=UTC))


@dataclass
class AchievementsHarness:
    """The achievements service, the game-detail service that reads it, and their seams.

    ``uow`` is the one :class:`FakeUnitOfWork` both services read, so a
    ``roms`` row a test seeds there is visible to the achievements reads and
    to the game-detail aggregation alike.
    """

    service: AchievementsService
    game_detail: GameDetailService
    uow: FakeUnitOfWork
    romm_api: MagicMock


@pytest.fixture
def achievements(clock, logger) -> AchievementsHarness:
    settings = {
        "romm_url": "http://romm.local",
        "romm_user": "user",
        "romm_pass": "pass",
        "enabled_platforms": {},
        "log_level": "warn",
    }
    romm_api = MagicMock()
    uow = FakeUnitOfWork()

    service = AchievementsService(
        config=AchievementsServiceConfig(
            romm_api=romm_api,
            uow_factory=FakeUnitOfWorkFactory(uow=uow),
            loop=running_loop(),
            logger=logger,
            clock=clock,
            log_debug=lambda msg: None,
        ),
    )
    bios_checker = MagicMock()
    bios_checker.check_platform_bios = AsyncMock(return_value={"needs_bios": False})
    game_detail = GameDetailService(
        config=GameDetailServiceConfig(
            settings=settings,
            loop=running_loop(),
            logger=logger,
            clock=clock,
            uow_factory=FakeUnitOfWorkFactory(uow=uow),
            bios_checker=bios_checker,
            achievements=service,
            active_core=FakeActiveCoreResolver(default=(None, None)),
            path_exists=FakePathExistsReader(),
            retrodeck_folders=FakeRetroDeckFolders(),
            platform_systems=FakePlatformSystems(),
            candidate_probe=lambda keys, fs_name: False,
        ),
    )
    return AchievementsHarness(service=service, game_detail=game_detail, uow=uow, romm_api=romm_api)


@pytest.fixture(autouse=True)
async def _set_event_loop(achievements):
    """Bind the achievements service to the running event loop."""
    achievements.service._loop = asyncio.get_running_loop()


@pytest.fixture
def svc(achievements):
    return achievements.service


# ── Sample data helpers ──────────────────────────────────────


def _sample_achievements():
    """Return a list of two sample RA achievements as they appear in ra_metadata."""
    return [
        {
            "ra_id": 1001,
            "title": "First Blood",
            "description": "Defeat the first boss",
            "points": 10,
            "badge_url": "http://badges/1001.png",
            "badge_url_lock": "http://badges/1001_lock.png",
            "display_order": 1,
            "type": "progression",
            "num_awarded": 5000,
            "num_awarded_hardcore": 2000,
        },
        {
            "ra_id": 1002,
            "title": "Completionist",
            "description": "Find all secrets",
            "points": 50,
            "badge_url": "http://badges/1002.png",
            "badge_url_lock": "http://badges/1002_lock.png",
            "display_order": 2,
            "type": "missable",
            "num_awarded": 100,
            "num_awarded_hardcore": 50,
        },
    ]


def _sample_rom_data(achievements=None, use_merged=False):
    """Build a mock RomM ROM detail response with ra_metadata."""
    key = "merged_ra_metadata" if use_merged else "ra_metadata"
    return {
        "id": 42,
        "ra_id": 9999,
        key: {"achievements": achievements or _sample_achievements()},
    }


def _sample_user_data(ra_id, earned=5, total=10, earned_hardcore=3, ra_username="RetroPlayer"):
    """Build a mock /api/users/me response with ra_progression and ra_username."""
    return {
        "ra_username": ra_username,
        "ra_progression": {
            "results": [
                {
                    "rom_ra_id": ra_id,
                    "num_awarded": earned,
                    "num_awarded_hardcore": earned_hardcore,
                    "max_possible": total,
                    "earned_achievements": [1001, 1002, 1003, 1004, 1005][:earned],
                },
            ],
        },
    }


def _seed_ra_username_cache(svc, username="RetroPlayer"):
    """Pre-populate the RA username cache to simulate a known user."""
    svc._achievements_cache["_ra_user"] = {
        "username": username,
        "cached_at": svc._clock.time(),
    }


# --- get_ra_username (reads from achievements cache, not settings) ---


class TestGetRaUsername:
    def test_returns_username_from_cache(self, svc):
        _seed_ra_username_cache(svc, "RetroPlayer")
        assert svc.get_ra_username() == "RetroPlayer"

    def test_returns_empty_when_no_cache(self, svc):
        assert svc.get_ra_username() == ""

    def test_returns_empty_when_cache_expired(self, svc):
        svc._achievements_cache["_ra_user"] = {
            "username": "RetroPlayer",
            "cached_at": svc._clock.time() - (2 * 3600),  # 2h old > 1h TTL
        }
        assert svc.get_ra_username() == ""

    def test_returns_cached_when_fresh(self, svc):
        svc._achievements_cache["_ra_user"] = {
            "username": "JohnDoe",
            "cached_at": svc._clock.time() - 1800,  # 30min old < 1h TTL
        }
        assert svc.get_ra_username() == "JohnDoe"


# --- _fetch_ra_username ---


class TestFetchRaUsername:
    @pytest.mark.asyncio
    async def test_fetches_and_caches(self, svc, achievements):
        user_data = {"ra_username": "  RetroPlayer  "}

        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc._fetch_ra_username()

        assert result == "RetroPlayer"
        assert svc._achievements_cache["_ra_user"]["username"] == "RetroPlayer"

    @pytest.mark.asyncio
    async def test_returns_empty_when_no_ra_username_on_user(self, svc, achievements):
        user_data = {"ra_username": None}

        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc._fetch_ra_username()

        assert result == ""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(RommTimeoutError("Request timed out"), id="timeout"),
            pytest.param(RommServerError("HTTP 500", status_code=500), id="server-error"),
            pytest.param(RommForbiddenError("HTTP 403"), id="forbidden"),
        ],
    )
    async def test_romm_error_propagates_when_nothing_is_cached(self, svc, achievements, logger, caplog, error):
        achievements.romm_api.get_current_user.side_effect = error

        with caplog.at_level(logging.DEBUG, logger=logger.name), pytest.raises(type(error)):
            await svc._fetch_ra_username()

        assert caplog.records == []
        assert "_ra_user" not in svc._achievements_cache

    @pytest.mark.asyncio
    async def test_romm_error_propagates_when_stale_cache_has_empty_username(self, svc, achievements, logger, caplog):
        svc._achievements_cache["_ra_user"] = {
            "username": "",
            "cached_at": svc._clock.time() - (2 * 3600),
        }
        achievements.romm_api.get_current_user.side_effect = RommConnectionError("Connection refused")

        with caplog.at_level(logging.DEBUG, logger=logger.name), pytest.raises(RommConnectionError):
            await svc._fetch_ra_username()

        assert caplog.records == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "level"),
        [
            pytest.param(RommConnectionError("Network error"), logging.INFO, id="unreachable"),
            pytest.param(RommForbiddenError("HTTP 403"), logging.WARNING, id="forbidden"),
        ],
    )
    async def test_returns_stale_cache_on_romm_error(self, svc, achievements, logger, caplog, error, level):
        svc._achievements_cache["_ra_user"] = {
            "username": "OldUser",
            "cached_at": svc._clock.time() - (2 * 3600),  # expired
        }

        achievements.romm_api.get_current_user.side_effect = error
        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc._fetch_ra_username()

        assert result == "OldUser"
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                level,
                f"Failed to fetch RA username from RomM, answering the stale username: {type(error).__name__}: {error}",
            )
        ]

    @pytest.mark.asyncio
    async def test_non_romm_error_propagates_past_stale_cache(self, svc, achievements):
        svc._achievements_cache["_ra_user"] = {
            "username": "OldUser",
            "cached_at": svc._clock.time() - (2 * 3600),
        }
        achievements.romm_api.get_current_user.side_effect = ValueError("bad response")

        with pytest.raises(ValueError, match="bad response"):
            await svc._fetch_ra_username()

    @pytest.mark.asyncio
    async def test_empty_string_ra_username(self, svc, achievements):
        user_data = {"ra_username": ""}

        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc._fetch_ra_username()

        assert result == ""


# --- _get_achievements_cache_entry / get_progress_cache_entry ---


class TestAchievementsCacheEntry:
    def test_returns_entry_when_fresh(self, svc):
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1}],
            "cached_at": svc._clock.time(),
        }
        result = svc._get_achievements_cache_entry("42")
        assert result is not None
        assert result["achievements"] == [{"ra_id": 1}]

    def test_returns_none_when_expired(self, svc):
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1}],
            "cached_at": svc._clock.time() - (25 * 3600),  # 25h old > 24h TTL
        }
        result = svc._get_achievements_cache_entry("42")
        assert result is None

    def test_returns_none_when_missing(self, svc):
        result = svc._get_achievements_cache_entry("42")
        assert result is None

    def test_returns_none_when_empty_entry(self, svc):
        svc._achievements_cache["42"] = {}
        result = svc._get_achievements_cache_entry("42")
        assert result is None

    def test_boundary_exactly_at_ttl(self, svc):
        """Entry at exactly TTL age is considered expired."""
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1}],
            "cached_at": svc._clock.time() - (24 * 3600 + 1),
        }
        result = svc._get_achievements_cache_entry("42")
        assert result is None


class TestProgressCacheEntry:
    def test_returns_entry_when_fresh(self, svc):
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 5,
                "total": 10,
                "cached_at": svc._clock.time(),
            },
        }
        result = svc.get_progress_cache_entry("42")
        assert result is not None
        assert result["earned"] == 5

    def test_returns_none_when_expired(self, svc):
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 5,
                "total": 10,
                "cached_at": svc._clock.time() - (2 * 3600),  # 2h old > 1h TTL
            },
        }
        result = svc.get_progress_cache_entry("42")
        assert result is None

    def test_returns_none_when_missing(self, svc):
        result = svc.get_progress_cache_entry("42")
        assert result is None

    def test_returns_none_when_no_user_progress_key(self, svc):
        svc._achievements_cache["42"] = {"achievements": []}
        result = svc.get_progress_cache_entry("42")
        assert result is None

    def test_returns_none_when_user_progress_is_none(self, svc):
        svc._achievements_cache["42"] = {"user_progress": None}
        result = svc.get_progress_cache_entry("42")
        assert result is None

    def test_entry_includes_cached_at(self, svc):
        """Returned progress entry includes cached_at timestamp."""
        store_time = svc._clock.time() - 300
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 3,
                "total": 10,
                "cached_at": store_time,
            },
        }
        result = svc.get_progress_cache_entry("42")
        assert result is not None
        assert "cached_at" in result
        assert result["cached_at"] == store_time

    def test_cached_at_reflects_storage_time(self, svc):
        """cached_at is the original storage time, not current time."""
        store_time = svc._clock.time() - 1800  # 30 min ago
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 1,
                "total": 5,
                "cached_at": store_time,
            },
        }
        result = svc.get_progress_cache_entry("42")
        assert result["cached_at"] == store_time
        assert result["cached_at"] < svc._clock.time() - 1700


# --- get_achievements ---


class TestGetAchievements:
    @pytest.mark.asyncio
    async def test_happy_path_fetches_and_caches(self, svc, achievements):
        """Fetches from API, returns achievements, caches result."""
        _seed_rom(achievements.uow, 42, ra_id=9999, app_id=100)
        rom_data = _sample_rom_data()

        achievements.romm_api.get_rom.return_value = rom_data
        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["total"] == 2
        assert len(result["achievements"]) == 2
        assert result["achievements"][0]["title"] == "First Blood"
        # Verify cached
        assert "42" in svc._achievements_cache
        assert len(svc._achievements_cache["42"]["achievements"]) == 2
        assert svc._achievements_cache["42"]["ra_id"] == 9999

    @pytest.mark.asyncio
    async def test_cache_hit_returns_without_api_call(self, svc, achievements):
        """Returns cached data without calling get_rom."""
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1001, "title": "Cached"}],
            "cached_at": svc._clock.time(),
        }
        _seed_rom(achievements.uow, 42, ra_id=9999)

        result = await svc.get_achievements(42)

        achievements.romm_api.get_rom.assert_not_called()
        assert result["success"] is True
        assert result["total"] == 1
        assert result["achievements"][0]["title"] == "Cached"

    @pytest.mark.asyncio
    async def test_cache_expired_refetches(self, svc, achievements):
        """Refetches from API when cache is older than TTL."""
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1001, "title": "Old"}],
            "cached_at": svc._clock.time() - (25 * 3600),
        }
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()

        achievements.romm_api.get_rom.return_value = rom_data
        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["total"] == 2
        assert result["achievements"][0]["title"] == "First Blood"

    @pytest.mark.asyncio
    async def test_no_ra_id_returns_empty(self, svc, achievements):
        """When no ra_id in registry, returns empty with no_ra_id flag."""
        _seed_rom(achievements.uow, 42, app_id=100)  # no ra_id

        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["achievements"] == []
        assert result["total"] == 0
        assert result["no_ra_id"] is True

    @pytest.mark.asyncio
    async def test_no_registry_entry_returns_empty(self, svc):
        """When rom_id not in registry at all, returns empty with no_ra_id flag."""
        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["achievements"] == []
        assert result["no_ra_id"] is True

    @pytest.mark.asyncio
    async def test_api_error_returns_stale_cache(self, svc, achievements):
        """On API error, returns stale cache if available."""
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1001, "title": "Stale"}],
            "cached_at": svc._clock.time() - (25 * 3600),  # expired
        }
        _seed_rom(achievements.uow, 42, ra_id=9999)

        achievements.romm_api.get_rom.side_effect = RommConnectionError("Connection refused")
        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["stale"] is True
        assert result["achievements"][0]["title"] == "Stale"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "level"),
        [
            pytest.param(RommConnectionError("Connection refused"), logging.INFO, id="unreachable"),
            pytest.param(RommNotFoundError("HTTP 404: Not Found"), logging.WARNING, id="not-found"),
        ],
    )
    async def test_the_stale_list_is_answered_with_one_line_at_the_romm_error_level(
        self, svc, achievements, logger, caplog, error, level
    ):
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1001, "title": "Stale"}],
            "cached_at": svc._clock.time() - (25 * 3600),  # expired
        }
        _seed_rom(achievements.uow, 42, ra_id=9999)
        achievements.romm_api.get_rom.side_effect = error

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc.get_achievements(42)

        assert result["stale"] is True
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                level,
                "Failed to fetch achievements for rom_id=42, answering the stale list: "
                f"{type(error).__name__}: {error}",
            )
        ]

    @pytest.mark.asyncio
    async def test_api_error_no_cache_propagates_the_romm_error(self, svc, achievements):
        _seed_rom(achievements.uow, 42, ra_id=9999)

        achievements.romm_api.get_rom.side_effect = RommConnectionError("Connection refused")
        fetching = svc.get_achievements(42)

        with pytest.raises(RommConnectionError):
            await fetching

    @pytest.mark.asyncio
    async def test_definitive_404_propagates_as_not_found(self, svc, achievements):
        """A 404 must not drive the achievements tab's offline line.

        AchievementsTab feeds the global connection store on
        reason == "server_unreachable" from this very call. The 404 reaches the
        translator as the 404 it is, which answers ``not_found``.
        """
        _seed_rom(achievements.uow, 42, ra_id=9999)

        achievements.romm_api.get_rom.side_effect = RommNotFoundError("HTTP 404: Not Found")
        fetching = svc.get_achievements(42)

        with pytest.raises(RommNotFoundError):
            await fetching

    @pytest.mark.asyncio
    async def test_an_error_that_is_not_romms_propagates_past_a_stale_cache(self, svc, achievements):
        svc._achievements_cache["42"] = {
            "achievements": [{"ra_id": 1001, "title": "Stale"}],
            "cached_at": svc._clock.time() - (25 * 3600),  # expired
        }
        _seed_rom(achievements.uow, 42, ra_id=9999)
        achievements.romm_api.get_rom.side_effect = ValueError("not a ROM")
        fetching = svc.get_achievements(42)

        with pytest.raises(ValueError, match="not a ROM"):
            await fetching

    @pytest.mark.asyncio
    async def test_rom_id_cast_to_int(self, svc, achievements):
        """rom_id is cast to int, so string input works too."""
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()

        achievements.romm_api.get_rom.return_value = rom_data
        result = await svc.get_achievements("42")

        assert result["success"] is True
        assert result["total"] == 2

    @pytest.mark.asyncio
    async def test_empty_achievements_from_api(self, svc, achievements):
        """API returns ROM with no achievements."""
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = {"id": 42, "ra_metadata": {"achievements": []}}

        achievements.romm_api.get_rom.return_value = rom_data
        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["total"] == 0
        assert result["achievements"] == []


# --- get_achievement_progress ---


class TestGetAchievementProgress:
    @pytest.mark.asyncio
    async def test_happy_path(self, svc, achievements):
        """Fetches user progression, returns earned/total."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = _sample_user_data(ra_id=9999, earned=5, total=10, earned_hardcore=3)

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["earned"] == 5
        assert result["total"] == 10
        assert result["earned_hardcore"] == 3
        assert len(result["earned_achievements"]) == 5

    @pytest.mark.asyncio
    async def test_no_ra_username_fetches_from_romm(self, svc, achievements):
        """When no cached RA username, fetches from get_current_user."""
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data_with_username = _sample_user_data(ra_id=9999, earned=5, total=10)

        achievements.romm_api.get_rom.return_value = rom_data
        # First call: _fetch_ra_username, second call: progression fetch
        achievements.romm_api.get_current_user.side_effect = [
            {"ra_username": "RetroPlayer"},
            user_data_with_username,
        ]
        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["earned"] == 5
        # RA username should now be cached
        assert svc._achievements_cache["_ra_user"]["username"] == "RetroPlayer"

    @pytest.mark.asyncio
    async def test_no_ra_username_anywhere_refuses_no_ra_username(self, svc, achievements):
        """When no RA username in cache and RomM user has none, refuses."""
        _seed_rom(achievements.uow, 42, ra_id=9999)

        achievements.romm_api.get_current_user.return_value = {"ra_username": None}
        fetching = svc.get_achievement_progress(42)

        with pytest.raises(NoRaUsername) as refused:
            await fetching

        assert (refused.value.reason, refused.value.message) == ("no_ra_username", "No RA username configured in RomM")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(RommTimeoutError("Request timed out"), id="timeout"),
            pytest.param(RommServerError("HTTP 500", status_code=500), id="server-error"),
            pytest.param(RommForbiddenError("HTTP 403"), id="forbidden"),
        ],
    )
    async def test_romm_error_fetching_ra_username_propagates_instead_of_no_ra_username(self, svc, achievements, error):
        _seed_rom(achievements.uow, 42, ra_id=9999)
        achievements.romm_api.get_current_user.side_effect = error

        with pytest.raises(type(error)):
            await svc.get_achievement_progress(42)

    @pytest.mark.asyncio
    async def test_no_ra_id_returns_zeros(self, svc, achievements):
        """When no ra_id in registry, returns zeros with no_ra_id flag."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, app_id=100)  # no ra_id

        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["earned"] == 0
        assert result["total"] == 0
        assert result["no_ra_id"] is True

    @pytest.mark.asyncio
    async def test_cache_hit(self, svc, achievements):
        """Returns cached progress without API call."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 3,
                "earned_hardcore": 1,
                "total": 10,
                "earned_achievements": [1001, 1002, 1003],
                "cached_at": svc._clock.time(),
            },
        }

        result = await svc.get_achievement_progress(42)

        achievements.romm_api.get_rom.assert_not_called()
        achievements.romm_api.get_current_user.assert_not_called()
        assert result["success"] is True
        assert result["earned"] == 3
        assert result["total"] == 10

    @pytest.mark.asyncio
    async def test_game_not_found_in_progression(self, svc, achievements):
        """When the game's ra_id is not in progression results, returns zeros."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        # User data has progression for a different game
        user_data = {
            "ra_username": "RetroPlayer",
            "ra_progression": {"results": [{"rom_ra_id": 1111, "num_awarded": 5}]},
        }

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["earned"] == 0
        assert result["total"] == 2  # total from achievements list

    @pytest.mark.asyncio
    async def test_api_error_returns_stale_cache(self, svc, achievements):
        """On API error, returns stale progress cache if available."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        # Pre-populate achievements cache so get_achievements succeeds from cache
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
            "user_progress": {
                "earned": 2,
                "earned_hardcore": 0,
                "total": 10,
                "earned_achievements": [1001, 1002],
                "cached_at": svc._clock.time() - (2 * 3600),  # expired progress
            },
        }

        # get_achievements cache hit, then get_current_user fails
        achievements.romm_api.get_current_user.side_effect = RommConnectionError("Network error")
        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["stale"] is True
        assert result["earned"] == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "level"),
        [
            pytest.param(RommConnectionError("Network error"), logging.INFO, id="unreachable"),
            pytest.param(RommNotFoundError("HTTP 404: Not Found"), logging.WARNING, id="not-found"),
        ],
    )
    async def test_the_stale_progress_is_answered_with_one_line_at_the_romm_error_level(
        self, svc, achievements, logger, caplog, error, level
    ):
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
            "user_progress": {
                "earned": 2,
                "earned_hardcore": 0,
                "total": 10,
                "earned_achievements": [1001, 1002],
                "cached_at": svc._clock.time() - (2 * 3600),  # expired progress
            },
        }
        achievements.romm_api.get_current_user.side_effect = error

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc.get_achievement_progress(42)

        assert result["stale"] is True
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                level,
                "Failed to fetch achievement progress for rom_id=42, answering the stale progress: "
                f"{type(error).__name__}: {error}",
            )
        ]

    @pytest.mark.asyncio
    async def test_api_error_no_cache_propagates_the_romm_error(self, svc, achievements):
        """On API error with no stale cache, the RomM error propagates."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        # Pre-populate achievements cache so get_achievements succeeds
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
        }

        achievements.romm_api.get_current_user.side_effect = RommConnectionError("Network error")
        fetching = svc.get_achievement_progress(42)

        with pytest.raises(RommConnectionError):
            await fetching

    @pytest.mark.asyncio
    async def test_definitive_404_propagates_as_not_found(self, svc, achievements):
        """The progress call's 404 twin — same store-feed hazard."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
        }

        achievements.romm_api.get_current_user.side_effect = RommNotFoundError("HTTP 404: Not Found")
        fetching = svc.get_achievement_progress(42)

        with pytest.raises(RommNotFoundError):
            await fetching

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(RommConnectionError("Connection refused"), id="unreachable"),
            pytest.param(RommNotFoundError("HTTP 404: Not Found"), id="not-found"),
        ],
    )
    async def test_a_list_fetch_romm_error_carries_on_with_a_total_of_zero(
        self, svc, achievements, logger, caplog, error
    ):
        """The list's failure is a debug line only: the RomM error is reported where it is answered."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        debug_lines: list[str] = []
        svc._log_debug = debug_lines.append
        achievements.romm_api.get_rom.side_effect = error
        achievements.romm_api.get_current_user.return_value = {
            "ra_username": "RetroPlayer",
            "ra_progression": {"results": [{"rom_ra_id": 1111, "num_awarded": 5}]},
        }

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc.get_achievement_progress(42)

        assert result == {
            "success": True,
            "earned": 0,
            "earned_hardcore": 0,
            "total": 0,
            "earned_achievements": [],
        }
        assert debug_lines == [
            f"Achievement list for rom_id=42 unavailable, progress counts it as 0: {type(error).__name__}: {error}"
        ]
        assert caplog.records == []

    @pytest.mark.asyncio
    async def test_an_error_that_is_not_romms_propagates_past_stale_progress(self, svc, achievements):
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
            "user_progress": {
                "earned": 2,
                "earned_hardcore": 0,
                "total": 10,
                "earned_achievements": [1001, 1002],
                "cached_at": svc._clock.time() - (2 * 3600),  # expired progress
            },
        }
        achievements.romm_api.get_current_user.side_effect = ValueError("not a user")
        fetching = svc.get_achievement_progress(42)

        with pytest.raises(ValueError, match="not a user"):
            await fetching

    @pytest.mark.asyncio
    async def test_empty_ra_progression(self, svc, achievements):
        """User data with empty ra_progression returns zeros."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = {"ra_username": "RetroPlayer", "ra_progression": {"results": []}}

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["earned"] == 0
        assert result["total"] == 2  # from achievement list count

    @pytest.mark.asyncio
    async def test_none_ra_progression(self, svc, achievements):
        """User data with None ra_progression returns zeros."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = {"ra_username": "RetroPlayer", "ra_progression": None}

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        assert result["success"] is True
        assert result["earned"] == 0

    @pytest.mark.asyncio
    async def test_progress_caches_result(self, svc, achievements):
        """Successful progress fetch is cached in _achievements_cache."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = _sample_user_data(ra_id=9999, earned=7, total=10)

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        await svc.get_achievement_progress(42)

        cached = svc._achievements_cache["42"]["user_progress"]
        assert cached["earned"] == 7
        assert cached["total"] == 10
        assert "cached_at" in cached

    @pytest.mark.asyncio
    async def test_cached_at_not_in_response(self, svc, achievements):
        """The cached_at timestamp is not leaked into the response."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = _sample_user_data(ra_id=9999, earned=7, total=10)

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        assert "cached_at" not in result

    @pytest.mark.asyncio
    async def test_max_possible_fallback_to_total(self, svc, achievements):
        """When max_possible is None/0, falls back to total from achievements list."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = {
            "ra_username": "RetroPlayer",
            "ra_progression": {
                "results": [
                    {"rom_ra_id": 9999, "num_awarded": 1, "max_possible": 0},
                ],
            },
        }

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        # Fallback: total should be len(achievements) = 2
        assert result["total"] == 2

    @pytest.mark.asyncio
    async def test_none_num_awarded_treated_as_zero(self, svc, achievements):
        """When num_awarded is None in progression, treat as 0."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = {
            "ra_username": "RetroPlayer",
            "ra_progression": {
                "results": [
                    {
                        "rom_ra_id": 9999,
                        "num_awarded": None,
                        "num_awarded_hardcore": None,
                        "max_possible": 10,
                    },
                ],
            },
        }

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        result = await svc.get_achievement_progress(42)

        assert result["earned"] == 0
        assert result["earned_hardcore"] == 0

    @pytest.mark.asyncio
    async def test_caches_ra_username_from_users_me_response(self, svc, achievements):
        """The get_current_user call in progress fetch also caches ra_username."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = _sample_user_data(ra_id=9999, earned=5, total=10, ra_username="NewUser")

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        await svc.get_achievement_progress(42)

        # RA username should have been updated from the users/me response
        assert svc._achievements_cache["_ra_user"]["username"] == "NewUser"


# --- sync_achievements_after_session ---


class TestSyncAchievementsAfterSession:
    @pytest.mark.asyncio
    async def test_invalidates_cache_and_refetches(self, svc, achievements):
        """Invalidates progress cache and fetches fresh data."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)

        # Pre-populate cache with old progress
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
            "user_progress": {
                "earned": 1,
                "total": 10,
                "cached_at": svc._clock.time(),
            },
        }

        user_data = _sample_user_data(ra_id=9999, earned=5, total=10)

        achievements.romm_api.get_current_user.return_value = user_data
        await svc.sync_achievements_after_session(42)

        # Old progress should have been replaced
        assert svc._achievements_cache["42"]["user_progress"]["earned"] == 5

    @pytest.mark.asyncio
    async def test_cache_cleared_before_refetch(self, svc, achievements):
        """Verifies that user_progress is deleted before get_achievement_progress is called."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
            "user_progress": {
                "earned": 1,
                "total": 10,
                "cached_at": svc._clock.time(),
            },
        }

        call_order = []

        original_get_progress = svc.get_achievement_progress

        async def spy_get_progress(rom_id):
            # At the time get_achievement_progress is called, user_progress should be gone
            entry = svc._achievements_cache.get("42", {})
            call_order.append("user_progress" not in entry)
            return await original_get_progress(rom_id)

        user_data = _sample_user_data(ra_id=9999, earned=5, total=10)

        achievements.romm_api.get_current_user.return_value = user_data
        with patch.object(svc, "get_achievement_progress", side_effect=spy_get_progress):
            await svc.sync_achievements_after_session(42)

        assert call_order == [True], "user_progress should have been deleted before refetch"

    @pytest.mark.asyncio
    async def test_works_when_no_prior_cache(self, svc, achievements):
        """Works correctly when no prior cache exists."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        rom_data = _sample_rom_data()
        user_data = _sample_user_data(ra_id=9999, earned=3, total=10)

        achievements.romm_api.get_rom.return_value = rom_data
        achievements.romm_api.get_current_user.return_value = user_data
        await svc.sync_achievements_after_session(42)

        assert svc._achievements_cache["42"]["user_progress"]["earned"] == 3

    @pytest.mark.asyncio
    async def test_preserves_achievements_cache_on_invalidation(self, svc, achievements):
        """Invalidating progress cache preserves the achievements list cache."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {
            "achievements": _sample_achievements(),
            "cached_at": svc._clock.time(),
            "ra_id": 9999,
            "user_progress": {
                "earned": 1,
                "total": 10,
                "cached_at": svc._clock.time(),
            },
        }

        user_data = _sample_user_data(ra_id=9999, earned=5, total=10)

        achievements.romm_api.get_current_user.return_value = user_data
        await svc.sync_achievements_after_session(42)

        # Achievements list should still be cached
        assert len(svc._achievements_cache["42"]["achievements"]) == 2
        assert svc._achievements_cache["42"]["ra_id"] == 9999

    @pytest.mark.asyncio
    async def test_success_logs_one_info_line_and_answers_nothing(self, svc, achievements, logger, caplog):
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        achievements.romm_api.get_rom.return_value = _sample_rom_data()
        achievements.romm_api.get_current_user.return_value = _sample_user_data(ra_id=9999, earned=3, total=10)

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc.sync_achievements_after_session(42)

        assert result is None
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "Post-session achievement sync for rom_id=42: 3/10 earned")
        ]

    @pytest.mark.asyncio
    async def test_no_ra_username_ends_it_quietly_with_a_debug_line(self, svc, achievements, logger, caplog):
        _seed_rom(achievements.uow, 42, ra_id=9999)
        achievements.romm_api.get_current_user.return_value = {"ra_username": None}
        debug_lines: list[str] = []
        svc._log_debug = debug_lines.append

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc.sync_achievements_after_session(42)

        assert result is None
        assert debug_lines == ["Post-session achievement sync for rom_id=42 skipped: no RA username available"]
        assert caplog.records == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "level"),
        [
            pytest.param(RommConnectionError("Connection refused"), logging.INFO, id="unreachable"),
            pytest.param(RommServerError("HTTP 500", status_code=500), logging.INFO, id="server-error"),
            pytest.param(RommNotFoundError("HTTP 404: Not Found"), logging.WARNING, id="not-found"),
        ],
    )
    async def test_a_romm_error_ends_it_with_one_line(self, svc, achievements, logger, caplog, error, level):
        """Below warning where ``classify_error`` answers ``server_unreachable``, as the translator logs it."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        svc._achievements_cache["42"] = {"achievements": _sample_achievements(), "cached_at": svc._clock.time()}
        achievements.romm_api.get_current_user.side_effect = error

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            result = await svc.sync_achievements_after_session(42)

        assert result is None
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (level, f"Post-session achievement sync failed for rom_id=42: {type(error).__name__}: {error}")
        ]

    @pytest.mark.asyncio
    async def test_offline_with_no_list_cached_logs_one_line(self, svc, achievements, logger, caplog):
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999)
        error = RommConnectionError("Connection refused")
        achievements.romm_api.get_rom.side_effect = error
        achievements.romm_api.get_current_user.side_effect = error

        with caplog.at_level(logging.DEBUG, logger=logger.name):
            await svc.sync_achievements_after_session(42)

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.INFO,
                "Post-session achievement sync failed for rom_id=42: RommConnectionError: Connection refused",
            )
        ]


# --- Integration: get_cached_game_detail with achievements ---


class TestGetCachedGameDetailAchievements:
    @pytest.mark.asyncio
    async def test_includes_ra_id_and_summary_with_cache(self, svc, achievements):
        """When ra_id exists, RA username cached, and progress cached: includes achievement_summary."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999, app_id=100, name="Test Game", platform_slug="")
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 5,
                "total": 10,
                "earned_hardcore": 3,
                "cached_at": svc._clock.time(),
            },
        }

        result = await achievements.game_detail.get_cached_game_detail(100)

        assert result["found"] is True
        assert result["ra_id"] == 9999
        assert result["achievement_summary"] is not None
        assert result["achievement_summary"]["earned"] == 5
        assert result["achievement_summary"]["total"] == 10
        assert result["achievement_summary"]["earned_hardcore"] == 3

    @pytest.mark.asyncio
    async def test_no_ra_username_returns_none_summary(self, svc, achievements):
        """When ra_id exists but no RA username cached, achievement_summary is None."""
        _ = svc
        _seed_rom(achievements.uow, 42, ra_id=9999, app_id=100, name="Test Game", platform_slug="")

        result = await achievements.game_detail.get_cached_game_detail(100)

        assert result["found"] is True
        assert result["ra_id"] == 9999
        assert result["achievement_summary"] is None

    @pytest.mark.asyncio
    async def test_no_ra_id_returns_none(self, svc, achievements):
        """When no ra_id on the ROM, ra_id is None and achievement_summary is None."""
        _ = svc
        _seed_rom(achievements.uow, 42, app_id=100, name="Test Game", platform_slug="")  # no ra_id

        result = await achievements.game_detail.get_cached_game_detail(100)

        assert result["found"] is True
        assert result["ra_id"] is None
        assert result["achievement_summary"] is None

    @pytest.mark.asyncio
    async def test_ra_username_cached_but_no_progress(self, svc, achievements):
        """When RA username cached and ra_id exists but no progress cache, summary is None."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999, app_id=100, name="Test Game", platform_slug="")

        result = await achievements.game_detail.get_cached_game_detail(100)

        assert result["found"] is True
        assert result["ra_id"] == 9999
        assert result["achievement_summary"] is None

    @pytest.mark.asyncio
    async def test_expired_progress_cache_returns_none_summary(self, svc, achievements):
        """Expired progress cache returns None for achievement_summary."""
        _seed_ra_username_cache(svc)
        _seed_rom(achievements.uow, 42, ra_id=9999, app_id=100, name="Test Game", platform_slug="")
        svc._achievements_cache["42"] = {
            "user_progress": {
                "earned": 5,
                "total": 10,
                "earned_hardcore": 3,
                "cached_at": svc._clock.time() - (2 * 3600),  # expired
            },
        }

        result = await achievements.game_detail.get_cached_game_detail(100)

        assert result["found"] is True
        assert result["achievement_summary"] is None


# --- Integration: the achievements reader picks up ra_id from the roms table ---


class TestReadsRaIdFromRoms:
    """The ra_id the sync stamps on the ``Rom`` row drives the achievements reads."""

    @pytest.mark.asyncio
    async def test_rom_with_ra_id_unlocks_fetch(self, svc, achievements):
        """A ROM whose ``Rom.ra_id`` is set is fetched (not short-circuited as no_ra_id)."""
        _seed_rom(achievements.uow, 42, ra_id=9999)
        achievements.romm_api.get_rom.return_value = _sample_rom_data()

        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["total"] == 2
        assert "no_ra_id" not in result

    @pytest.mark.asyncio
    async def test_rom_without_ra_id_short_circuits(self, svc, achievements):
        """A ROM row with NULL ``ra_id`` short-circuits to the no_ra_id response."""
        _seed_rom(achievements.uow, 42, app_id=100)  # ra_id stays None

        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["no_ra_id"] is True
        achievements.romm_api.get_rom.assert_not_called()

    @pytest.mark.asyncio
    async def test_missing_rom_row_short_circuits(self, svc, achievements):
        """No ``roms`` row at all short-circuits to the no_ra_id response."""
        result = await svc.get_achievements(42)

        assert result["success"] is True
        assert result["no_ra_id"] is True
        achievements.romm_api.get_rom.assert_not_called()
