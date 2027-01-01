"""What the host hands the application about Steam: nothing until the injector exists, then its readings."""

from __future__ import annotations

import pytest

from host.inject.recovery import ListedApp
from host.status import HostStatus, PanelStarts, SteamReadings, SteamUrls


class TestSteamReadings:
    async def test_before_the_injector_exists_no_reading_can_be_taken(self):
        readings = SteamReadings()

        assert await readings.running_apps() is None
        assert await readings.reload_frees_at() is None

    async def test_once_attached_it_answers_with_the_injectors_readings(self):
        readings = SteamReadings()

        async def running_apps() -> tuple[ListedApp, ...] | None:
            return (ListedApp("Celeste", status_read=True),)

        async def reload_frees_at() -> float | None:
            return 1234.5

        readings.attach(running_apps=running_apps, reload_frees_at=reload_frees_at)

        assert await readings.running_apps() == (ListedApp("Celeste", status_read=True),)
        assert await readings.reload_frees_at() == 1234.5

    async def test_every_host_status_carries_one_of_its_own(self):
        first, second = HostStatus(), HostStatus()

        assert isinstance(first.steam, SteamReadings)
        assert first.steam is not second.steam


class TestSteamUrls:
    async def test_before_the_injector_exists_nothing_goes_out(self):
        assert await SteamUrls().execute_steam_url("steam://forceinputappid/769") is False

    async def test_once_attached_it_sends_through_the_injector_and_answers_with_it(self):
        urls = SteamUrls()
        sent: list[str] = []

        async def execute_steam_url(url: str) -> bool:
            sent.append(url)
            return len(sent) == 1

        urls.attach(execute_steam_url=execute_steam_url)

        assert await urls.execute_steam_url("steam://forceinputappid/769") is True
        assert await urls.execute_steam_url("steam://forceinputappid/0") is False
        assert sent == ["steam://forceinputappid/769", "steam://forceinputappid/0"]

    async def test_every_host_status_carries_one_of_its_own(self):
        first, second = HostStatus(), HostStatus()

        assert isinstance(first.steam_urls, SteamUrls)
        assert first.steam_urls is not second.steam_urls


class TestPanelStarts:
    def test_before_the_server_exists_no_panel_holds_starts(self):
        assert PanelStarts().held() is False

    def test_once_attached_it_answers_by_the_server(self):
        starts = PanelStarts()
        answers = [True, False]
        starts.attach(held=lambda: answers.pop(0))

        assert (starts.held(), starts.held()) == (True, False)

    def test_the_word_is_taken_only_inside_a_panels_call(self):
        with pytest.raises(LookupError):
            PanelStarts().note_held()
