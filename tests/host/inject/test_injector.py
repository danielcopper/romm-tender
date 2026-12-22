"""The loop: attach, load the panel once, load it again when the context is rebuilt."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import pytest

import host.inject.injector as injector_module
import host.inject.recovery as recovery_module
from host.inject.bootstrap import (
    DECKY_TOO_OLD_REFUSAL,
    GLOBALS_INSTALLER,
    MARKER,
    STOP_BINDING,
    STOP_PAYLOAD,
    marker_present_expression,
    outcome_expression,
)
from host.inject.bundles import COEXISTENCE_PANEL, GLOBALS_BUNDLE, REFUSED, STANDALONE_PANEL, choose_bundles
from host.inject.injector import InjectionSetup, PanelInjector
from host.inject.machine import DeckyAge, DeckyReading
from host.inject.module_scopes import NEXT_EXPRESSION
from host.inject.recovery import RUNNING_APPS_EXPRESSION, ListedApp
from host.inject.reload_limit import RELOAD_LIMIT_FILENAME, RELOAD_WINDOW_SECONDS
from host.inject.watchdog import INJECT_FORCE, INJECT_OFF, WATCHDOG_FILENAME, CrashWatchdog, Fingerprint
from host.protocol import ReloadOutlook
from tests.host.conftest import (
    DECKY_3_FRONTEND,
    DECKY_4_FRONTEND,
    close_at_once,
    close_listener,
    decky_loader,
    free_port,
    wait_until,
)
from tests.host.inject.fake_debugger import FakeDebugger, FakePage, FakeTarget, never_answer, refuse

LOGGER = logging.getLogger("test_injector")
TOKEN = "an-admission-token"
RENDERER = "renderer-target"


@pytest.fixture(autouse=True)
def quick_timings(monkeypatch):
    """The waits this loop is built around, shrunk to test scale."""
    monkeypatch.setattr(injector_module, "RECONNECT_SECONDS", 0.05)
    monkeypatch.setattr(injector_module, "DISCOVERY_POLL_SECONDS", 0.01)
    monkeypatch.setattr(injector_module, "DISCOVERY_WINDOW_SECONDS", 1.0)
    monkeypatch.setattr(injector_module, "READY_POLL_SECONDS", 0.01)
    monkeypatch.setattr(injector_module, "READY_WINDOW_SECONDS", 1.0)
    monkeypatch.setattr(injector_module, "ALIVE_AFTER_SECONDS", 0.1)
    monkeypatch.setattr(recovery_module, "APP_POLL_SECONDS", 0.02)
    monkeypatch.setattr(recovery_module, "PANEL_BACK_AFTER_RELOAD_SECONDS", 0.3)
    monkeypatch.setattr(recovery_module, "PANEL_BACK_AFTER_RESTART_SECONDS", 0.3)


def a_page(*, decky_is_serving: bool = False) -> FakePage:
    return FakePage(
        marker_expression=marker_present_expression(MARKER),
        ready_when=choose_bundles(DeckyAge.CURRENT if decky_is_serving else None).ready_when,
    )


class FakePanel:
    """This backend's panel as the server sees it: connected, or not yet."""

    def __init__(self) -> None:
        self._present = asyncio.Event()

    @property
    def connected(self) -> bool:
        return self._present.is_set()

    async def wait_connected(self) -> None:
        await self._present.wait()

    def connect(self) -> None:
        self._present.set()


class FakeWebhelper:
    """The seam that would terminate Steam's web helper; it only counts."""

    def __init__(self) -> None:
        self.terminations = 0
        self.processes = 3
        self.breaks = False

    def terminate(self) -> int:
        self.terminations += 1
        if self.breaks:
            raise RuntimeError("the process table moved")
        return self.processes


class Running:
    """A started injector and everything a test asserts against."""

    def __init__(
        self,
        debugger: FakeDebugger,
        page: FakePage,
        setup: InjectionSetup,
        injector: PanelInjector,
        panel: FakePanel,
        webhelper: FakeWebhelper,
        task: asyncio.Task[None],
    ) -> None:
        self.debugger = debugger
        self.page = page
        self.setup = setup
        self.injector = injector
        self.panel = panel
        self.webhelper = webhelper
        self.task = task

    def watchdog_record(self) -> dict[str, object]:
        """The record as it stands, or an empty one before it is first written."""
        try:
            with open(f"{self.setup.state_dir}/{WATCHDOG_FILENAME}", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}


@pytest.fixture
async def injecting(tmp_path):
    """Start a real injector against a fake debugger; stop it after the test."""
    started: list[Running] = []

    async def start(
        *,
        page: FakePage | None = None,
        targets: list[FakeTarget] | None = None,
        decky_port: int | None = None,
        override: str = "",
        handlers: dict[str, Any] | None = None,
        hold: str = "",
        panel: FakePanel | None = None,
    ) -> Running:
        used_page = page if page is not None else a_page()
        debugger = FakeDebugger(used_page)
        debugger.handlers.update(handlers or {})
        debugger.hold_method = hold
        await debugger.start()
        debugger.targets = targets if targets is not None else [FakeTarget(id=RENDERER, title="SharedJSContext")]
        debugger.handlers["Page.enable"] = lambda _params: {}

        static_root = tmp_path / "dist"
        static_root.mkdir(exist_ok=True)
        for name in (GLOBALS_BUNDLE, STANDALONE_PANEL, COEXISTENCE_PANEL):
            (static_root / name).write_text(f"// {name}\n", encoding="utf-8")
        state_dir = tmp_path / "state"
        state_dir.mkdir(exist_ok=True)

        setup = InjectionSetup(
            static_root=str(static_root),
            state_dir=str(state_dir),
            user_home=str(tmp_path / "home"),
            version="1.2.3",
            override=override,
            debugger_port=debugger.port,
            decky_port=decky_port if decky_port is not None else free_port(),
        )
        used_panel = panel if panel is not None else FakePanel()
        webhelper = FakeWebhelper()
        injector = PanelInjector(
            setup=setup,
            asset_url=lambda name: f"http://127.0.0.1:27737/{name}?token={TOKEN}",
            token=TOKEN,
            panel=used_panel,
            terminate_webhelper=webhelper.terminate,
            logger=LOGGER,
        )
        # A marker planted without saying whose is this process's own: the
        # tests that plant one for an earlier backend name that backend.
        if used_page.marker_instance is None:
            used_page.marker_instance = injector.instance
        running = Running(
            debugger, used_page, setup, injector, used_panel, webhelper, asyncio.ensure_future(injector.run())
        )
        started.append(running)
        return running

    try:
        yield start
    finally:
        for running in started:
            running.debugger.held.set()
            running.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await running.task
            await running.debugger.stop()


class TestWhatItSendsForTheApplication:
    """The one thing the host does in Steam for the application: execute a ``steam://`` URL."""

    async def test_a_url_is_executed_in_the_attached_renderer(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)

        sent = await running.injector.execute_steam_url("steam://forceinputappid/769")

        assert sent is True
        assert running.page.evaluated[-1] == 'SteamClient.URL.ExecuteSteamURL("steam://forceinputappid/769")'

    async def test_the_url_reaches_the_expression_only_as_a_json_string(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        url = 'steam://x/"); window.evil("'

        await running.injector.execute_steam_url(url)

        assert running.page.evaluated[-1] == f"SteamClient.URL.ExecuteSteamURL({json.dumps(url)})"
        assert running.page.evaluated[-1] == 'SteamClient.URL.ExecuteSteamURL("steam://x/\\"); window.evil(\\"")'

    async def test_a_page_that_throws_is_a_url_that_did_not_go_out(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        # The fake page throws for every expression it does not recognise once this is set.
        running.page.bootstrap_raises = True

        assert await running.injector.execute_steam_url("steam://forceinputappid/769") is False

    async def test_with_the_panel_not_loaded_at_all_nothing_goes_out(self, injecting):
        running = await injecting(override=INJECT_OFF)
        await running.task

        assert await running.injector.execute_steam_url("steam://forceinputappid/769") is False
        assert running.page.evaluated == []


class TestWhatItReadsForTheApplication:
    """The two readings the host hands on: Steam's running apps, and when the reload limit frees up."""

    async def test_the_running_apps_are_read_off_the_attached_renderer(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        running.page.running_apps = ["Celeste", "Hades"]
        running.page.apps_status_unread = ["Metroid"]

        assert await running.injector.running_apps() == (
            ListedApp("Celeste", status_read=True),
            ListedApp("Hades", status_read=True),
            ListedApp("Metroid", status_read=False),
        )

    async def test_it_reads_the_expression_the_reload_waits_on(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        checks = running.page.app_checks

        await running.injector.running_apps()

        assert running.page.app_checks == checks + 1
        assert running.page.evaluated[-1] == RUNNING_APPS_EXPRESSION

    async def test_a_definite_none_is_an_empty_reading(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        running.page.running_apps = []

        assert await running.injector.running_apps() == ()

    async def test_a_list_steam_would_not_give_is_no_reading_and_its_reason_is_logged(self, injecting, caplog):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        running.page.running_apps = None

        with caplog.at_level(logging.DEBUG, logger="test_injector"):
            assert await running.injector.running_apps() is None
        assert any(
            "Steam's running apps could not be read: Steam's list of running apps could not be read" in r.message
            for r in caplog.records
        )

    async def test_with_the_panel_not_loaded_at_all_no_reading_can_be_taken(self, injecting):
        running = await injecting(override=INJECT_OFF)
        await running.task

        assert await running.injector.running_apps() is None

    async def test_the_reload_limit_is_the_one_in_the_state_directory(self, injecting):
        running = await injecting(override=INJECT_OFF)
        now = time.time()
        with open(f"{running.setup.state_dir}/{RELOAD_LIMIT_FILENAME}", "w", encoding="utf-8") as handle:
            json.dump({"takedowns": [now - 30, now - 90]}, handle)

        assert await running.injector.reload_frees_at() == now - 90 + RELOAD_WINDOW_SECONDS

    async def test_an_empty_reload_record_is_free_now(self, injecting):
        running = await injecting(override=INJECT_OFF)

        assert await running.injector.reload_frees_at() is None


class TestLoadingThePanel:
    async def test_it_loads_the_panel_into_the_renderer(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.marker)
        assert len(running.page.bootstraps) == 1

    async def test_it_loads_the_two_standalone_bundles_in_order(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)
        carried = running.page.bootstraps[0]
        assert carried.index(GLOBALS_BUNDLE) < carried.index(STANDALONE_PANEL)
        assert COEXISTENCE_PANEL not in carried

    async def test_the_addresses_it_loads_from_carry_the_admission_token(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)
        assert f"{STANDALONE_PANEL}?token={TOKEN}" in running.page.bootstraps[0]

    async def test_it_waits_for_steam_to_have_started_before_loading(self, injecting):
        page = a_page()
        page.ready = False
        await injecting(page=page)

        await wait_until(lambda: page.evaluated.count(page.ready_expression) >= 2)
        assert page.bootstraps == []

        page.ready = True
        await wait_until(lambda: page.bootstraps)

    async def test_a_page_that_never_becomes_ready_is_given_up_and_attached_to_again(
        self, injecting, monkeypatch, caplog
    ):
        """Waiting on one attachment for ever would never see Steam change."""
        monkeypatch.setattr(injector_module, "READY_WINDOW_SECONDS", 0.2)
        page = a_page()
        page.ready = False
        with caplog.at_level(logging.WARNING, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: sum(1 for method, _ in running.debugger.calls if method == "Page.enable") >= 2)
        assert page.bootstraps == []
        line = next(record.message for record in caplog.records if "was not ready" in record.message)
        # The condition, not a summary of it: on a machine where something that
        # is not Decky Loader answers on its port, this is the only line that
        # says why no panel ever appears.
        assert "DFL" not in line
        assert "BFinishedInit" in line

    async def test_a_context_that_already_carries_the_panel_is_left_alone(self, injecting):
        page = a_page()
        page.marker = True
        running = await injecting(page=page)

        await wait_until(lambda: page.marker_expression in page.evaluated)
        await asyncio.sleep(0.15)
        assert page.bootstraps == []
        assert running.debugger.connections == 1

    async def test_it_waits_for_steam_to_name_the_renderer(self, injecting):
        running = await injecting(targets=[FakeTarget(id=RENDERER, title="")])
        await asyncio.sleep(0.1)
        assert running.page.bootstraps == []

        running.debugger.targets = [FakeTarget(id=RENDERER, title="SharedJSContext")]
        await wait_until(lambda: running.page.bootstraps)

    async def test_a_debugger_that_never_names_a_renderer_is_reported_by_count(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            await injecting(targets=[FakeTarget(id="a", title=""), FakeTarget(id="b", title="")])
            await wait_until(lambda: any("has not named its renderer" in r.message for r in caplog.records))
        line = next(r.message for r in caplog.records if "has not named its renderer" in r.message)
        assert "2 target(s), 2 still unnamed" in line


def carried_facts(bootstrap: str) -> dict[str, Any]:
    """The one JSON object the evaluated source was built around."""
    found = re.search(r"const T = (\{.*?\});", bootstrap, re.DOTALL)
    assert found is not None
    return json.loads(found.group(1))


class TestInstallingTheGlobals:
    async def test_the_source_is_told_which_address_defines_the_installer(self, injecting):
        """The index is the bundle choice's answer, carried through untouched."""
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)
        carried = carried_facts(running.page.bootstraps[0])
        assert carried["installer"] == GLOBALS_INSTALLER
        assert GLOBALS_BUNDLE in carried["urls"][carried["globals_at"]]

    async def test_beside_decky_there_is_no_such_address_and_it_says_so(self, injecting):
        loader = await asyncio.start_server(close_at_once, host="127.0.0.1", port=0)
        port = loader.sockets[0].getsockname()[1]
        try:
            running = await injecting(page=a_page(decky_is_serving=True), decky_port=port)
            await wait_until(lambda: running.page.bootstraps)
            assert carried_facts(running.page.bootstraps[0])["globals_at"] is None
        finally:
            await close_listener(loader)


class TestTheCardsOneButton:
    async def test_its_callback_is_installed_before_the_card_can_exist(self, injecting):
        """The card is drawn by the evaluate, so the button is wired before it runs."""
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        running = await injecting(page=page)
        await wait_until(lambda: page.bootstraps)

        methods = [method for method, _ in running.debugger.calls]
        drew_the_card = next(
            index
            for index, (method, params) in enumerate(running.debugger.calls)
            if method == "Runtime.evaluate" and params.get("expression") == page.bootstraps[0]
        )
        assert methods.index("Runtime.addBinding") < drew_the_card
        assert carried_facts(page.bootstraps[0])["binding"] == STOP_BINDING

    async def test_the_press_is_listened_for_only_once_a_card_is_up(self, injecting):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        running = await injecting(page=page)
        await wait_until(lambda: any(method == "Runtime.enable" for method, _ in running.debugger.calls))

    async def test_a_load_that_worked_turns_no_runtime_events_on(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)
        await asyncio.sleep(0.1)

        assert "Runtime.enable" not in [method for method, _ in running.debugger.calls]

    async def test_a_press_stops_loading_anything_more_into_steam(self, injecting, caplog):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        running = await injecting(page=page)
        await wait_until(lambda: page.bootstraps)

        with caplog.at_level(logging.WARNING, logger="test_injector"):
            await running.debugger.emit(
                "Runtime.bindingCalled", {"name": STOP_BINDING, "payload": STOP_PAYLOAD, "executionContextId": 1}
            )
            await wait_until(lambda: running.task.done())

        assert any("until this backend is restarted" in record.message for record in caplog.records)
        assert len(page.bootstraps) == 1

    async def test_a_rebuild_after_a_press_loads_nothing(self, injecting):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        running = await injecting(page=page)
        await wait_until(lambda: page.bootstraps)
        await running.debugger.emit(
            "Runtime.bindingCalled", {"name": STOP_BINDING, "payload": STOP_PAYLOAD, "executionContextId": 1}
        )
        await wait_until(lambda: running.task.done())

        page.marker = False
        await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
        await asyncio.sleep(0.15)
        assert len(page.bootstraps) == 1

    async def test_another_binding_call_is_not_that_press(self, injecting):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        running = await injecting(page=page)
        await wait_until(lambda: page.bootstraps)

        await running.debugger.emit("Runtime.bindingCalled", {"name": "somebody-elses", "payload": STOP_PAYLOAD})
        await running.debugger.emit("Runtime.bindingCalled", {"name": STOP_BINDING, "payload": "something-else"})
        await asyncio.sleep(0.15)
        assert not running.task.done()

    async def test_a_button_that_cannot_reach_the_backend_is_said_to_be_one(self, injecting, caplog):
        """The binding went on, the card drew its button, and the press reaches nothing.

        The card cannot be taken back — the evaluate that drew it has returned —
        so the log is the only thing that can say the button on screen is inert,
        and it names the way out, which is not inside Steam.
        """
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        with caplog.at_level(logging.WARNING, logger="test_injector"):
            await injecting(page=page, handlers={"Runtime.enable": lambda _params: refuse("not today")})
            await wait_until(lambda: any("cannot reach this backend" in r.message for r in caplog.records))
        line = next(r.message for r in caplog.records if "cannot reach this backend" in r.message)
        assert "TENDER_INJECT=off" in line

    async def test_a_refused_callback_leaves_the_card_without_a_button(self, injecting, caplog):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError", "shown": True}
        with caplog.at_level(logging.INFO, logger="test_injector"):
            await injecting(page=page, handlers={"Runtime.addBinding": lambda _params: refuse("no such command")})
            await wait_until(lambda: page.bootstraps)

        assert carried_facts(page.bootstraps[0])["binding"] == ""
        assert any("will draw no button" in record.message for record in caplog.records)


class TestAShutdown:
    async def test_one_that_arrives_while_a_verdict_is_dropped_is_not_lost(self, injecting):
        running = await injecting(override=INJECT_OFF)
        check = running.injector._alive_check = asyncio.ensure_future(asyncio.sleep(60))
        dropping = asyncio.ensure_future(running.injector._abandon_alive_check())
        while not check.cancelling():
            await asyncio.sleep(0)

        dropping.cancel()

        with pytest.raises(asyncio.CancelledError):
            await dropping


class TestWhenSomethingUnexpectedGoesWrong:
    async def test_the_loop_says_so_and_carries_on(self, injecting, monkeypatch, caplog):
        """This task is awaited only at shutdown, so an escaping exception is silent."""
        attempts = 0
        real = injector_module.list_targets

        async def sometimes_broken(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("something nobody thought of")
            return await real(*args, **kwargs)

        monkeypatch.setattr(injector_module, "list_targets", sometimes_broken)
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            running = await injecting()
            await wait_until(lambda: running.page.bootstraps)
        assert any("unexpected failure" in record.message for record in caplog.records)


class TestBesideDeckyLoader:
    async def test_it_loads_the_coexistence_panel_and_never_the_globals(self, injecting):
        loader = await asyncio.start_server(close_at_once, host="127.0.0.1", port=0)
        port = loader.sockets[0].getsockname()[1]
        try:
            running = await injecting(page=a_page(decky_is_serving=True), decky_port=port)
            await wait_until(lambda: running.page.bootstraps)
            carried = running.page.bootstraps[0]
            assert COEXISTENCE_PANEL in carried
            assert GLOBALS_BUNDLE not in carried
        finally:
            await close_listener(loader)


class TestBesideADeckyLoaderThatIsTooOld:
    @pytest.fixture
    async def old_decky(self):
        server, port = await decky_loader(DECKY_3_FRONTEND)
        yield port
        await close_listener(server)

    async def test_nothing_is_loaded_and_the_card_is_what_the_page_gets(self, injecting, old_decky, caplog):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "too old", "shown": True}
        with caplog.at_level(logging.WARNING, logger="test_injector"):
            running = await injecting(page=page, decky_port=old_decky)
            await wait_until(lambda: any(method == "Runtime.enable" for method, _ in running.debugger.calls))

        carried = carried_facts(page.bootstraps[0])
        assert carried["urls"] == []
        assert carried["refusal"] == DECKY_TOO_OLD_REFUSAL
        assert carried["binding"] == STOP_BINDING
        assert any("Update Decky Loader or remove it" in record.message for record in caplog.records)

    async def test_it_is_no_attempt_the_crash_watchdog_counts(self, injecting, old_decky):
        page = a_page()
        running = await injecting(page=page, decky_port=old_decky)
        await wait_until(lambda: page.bootstraps)
        await asyncio.sleep(0.2)

        assert running.watchdog_record() == {}

    async def test_the_context_that_was_told_is_not_told_again(self, injecting, old_decky):
        page = a_page()
        running = await injecting(page=page, decky_port=old_decky)
        await wait_until(lambda: page.bootstraps)
        await running.debugger.drop_connections()
        await wait_until(lambda: [method for method, _ in running.debugger.calls].count("Page.enable") == 2)
        await asyncio.sleep(0.1)

        assert len(page.bootstraps) == 1

    async def test_a_decky_new_enough_that_is_only_slow_is_waited_for_and_not_refused(self, injecting):
        server, port = await decky_loader(DECKY_4_FRONTEND)
        try:
            page = a_page(decky_is_serving=True)
            page.ready = False
            await injecting(page=page, decky_port=port)
            await wait_until(lambda: page.evaluated.count(page.ready_expression) >= 3)
            assert page.bootstraps == []

            page.ready = True
            await wait_until(lambda: page.bootstraps)
            assert COEXISTENCE_PANEL in page.bootstraps[0]
        finally:
            await close_listener(server)

    @pytest.mark.parametrize(
        ("met", "named", "unnamed"),
        [([True, False], "DFL", "BFinishedInit"), ([False, True], "BFinishedInit", "DFL")],
    )
    async def test_the_warning_names_the_half_that_was_missing(
        self, injecting, monkeypatch, caplog, met, named, unnamed
    ):
        monkeypatch.setattr(injector_module, "READY_WINDOW_SECONDS", 0.2)
        server, port = await decky_loader(DECKY_4_FRONTEND)
        try:
            page = a_page(decky_is_serving=True)
            page.ready = met
            with caplog.at_level(logging.WARNING, logger="test_injector"):
                await injecting(page=page, decky_port=port)
                await wait_until(lambda: logged(caplog, "was not ready"))
        finally:
            await close_listener(server)

        line = logged(caplog, "was not ready")[0]
        assert named in line
        assert unnamed not in line

    async def test_an_age_that_cannot_be_told_is_waited_for_and_said_once(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(injector_module, "READY_WINDOW_SECONDS", 0.05)
        server, port = await decky_loader(None)
        try:
            page = a_page(decky_is_serving=True)
            page.ready = False
            with caplog.at_level(logging.WARNING, logger="test_injector"):
                await injecting(page=page, decky_port=port)
                await wait_until(lambda: len(logged(caplog, "was not ready")) >= 3)
            assert page.bootstraps == []
            (line,) = logged(caplog, "cannot tell how old the Decky Loader")
            assert "status 404" in line

            page.ready = True
            await wait_until(lambda: page.bootstraps)
            assert COEXISTENCE_PANEL in page.bootstraps[0]
        finally:
            await close_listener(server)

    async def test_what_a_peer_answers_with_does_not_make_it_said_again(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(injector_module, "READY_WINDOW_SECONDS", 0.05)
        answers = itertools.count()

        def never_the_same(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            writer.write(f"answer {next(answers)}\r\n\r\n".encode())
            writer.close()

        server = await asyncio.start_server(never_the_same, host="127.0.0.1", port=0)
        try:
            page = a_page(decky_is_serving=True)
            page.ready = False
            with caplog.at_level(logging.WARNING, logger="test_injector"):
                await injecting(page=page, decky_port=server.sockets[0].getsockname()[1])
                await wait_until(lambda: len(logged(caplog, "was not ready")) >= 3)
        finally:
            await close_listener(server)

        assert len(logged(caplog, "cannot tell how old the Decky Loader")) == 1

    async def test_another_reason_is_said_too_and_neither_again_when_it_returns(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(injector_module, "READY_WINDOW_SECONDS", 0.05)
        late = DeckyReading(DeckyAge.UNKNOWN, "it was late", "late")
        odd = DeckyReading(DeckyAge.UNKNOWN, "it was odd", "odd")
        readings = itertools.cycle([late, odd])

        async def read(_port: int) -> DeckyReading:
            return next(readings)

        monkeypatch.setattr(injector_module, "read_decky_age", read)
        server = await asyncio.start_server(close_at_once, host="127.0.0.1", port=0)
        try:
            page = a_page(decky_is_serving=True)
            page.ready = False
            with caplog.at_level(logging.WARNING, logger="test_injector"):
                await injecting(page=page, decky_port=server.sockets[0].getsockname()[1])
                await wait_until(lambda: len(logged(caplog, "was not ready")) >= 4)
        finally:
            await close_listener(server)

        first, second = logged(caplog, "cannot tell how old the Decky Loader")
        assert "it was late" in first
        assert "it was odd" in second


class TestReadingSteamsModuleScopes:
    async def test_the_page_is_asked_for_modules_once_the_bootstrap_is_on_its_way(self, injecting):
        running = await injecting()
        await wait_until(lambda: NEXT_EXPRESSION in running.page.evaluated)

        evaluated = running.page.evaluated
        assert evaluated.index(running.page.bootstraps[0]) < evaluated.index(NEXT_EXPRESSION)

    async def test_beside_decky_nothing_is_asked(self, injecting):
        server, port = await decky_loader(DECKY_4_FRONTEND)
        try:
            running = await injecting(page=a_page(decky_is_serving=True), decky_port=port)
            await wait_until(lambda: running.page.bootstraps)
            await asyncio.sleep(0.1)
            assert NEXT_EXPRESSION not in running.page.evaluated
        finally:
            await close_listener(server)


class TestWhenSteamRebuildsItsContext:
    async def test_it_loads_the_panel_again(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)

        running.page.marker = False
        await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
        await wait_until(lambda: len(running.page.bootstraps) == 2)

    async def test_a_rebuild_that_left_the_marker_standing_loads_nothing(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)

        await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
        await asyncio.sleep(0.15)
        assert len(running.page.bootstraps) == 1

    async def test_a_lost_connection_is_attached_to_again(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)

        running.page.marker = False
        await running.debugger.drop_connections()
        await wait_until(lambda: len(running.page.bootstraps) == 2)

    async def test_a_debugger_that_goes_away_entirely_is_waited_for(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)

        await running.debugger.stop()
        await asyncio.sleep(0.15)
        assert not running.task.done()


class TestDidTheInterfaceSurviveIt:
    async def test_an_interface_that_is_still_there_closes_the_record(self, injecting):
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")]
        )
        await wait_until(lambda: running.page.bootstraps)
        await wait_until(lambda: running.watchdog_record().get("open") is False)
        assert running.watchdog_record()["failures"] == 0

    async def test_an_interface_that_vanished_leaves_the_record_open(self, injecting, caplog):
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")]
        )
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            await wait_until(lambda: running.watchdog_record().get("open") is True)
            running.debugger.targets = [FakeTarget(id=RENDERER, title="SharedJSContext")]
            await wait_until(lambda: any("Steam's interface is gone" in r.message for r in caplog.records))
        assert running.watchdog_record().get("open") is True

    async def test_a_panel_that_refused_to_load_is_not_a_crash_of_steam(self, injecting):
        """The record closes clean: a refusal is a load failure like any other.

        Refusing to import the panel because a global is missing answers
        ``{ok: false}`` exactly as a bundle that threw does, and the interface is
        untouched either way. Counted as a crash it would take two such refusals
        to stop the injection for good — over a fault a newer bundle repairs.
        """
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "the globals could not all be installed", "shown": True}
        running = await injecting(
            page=page,
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")],
        )
        await wait_until(lambda: running.watchdog_record().get("open") is False)
        assert running.watchdog_record()["failures"] == 0

    async def test_an_injection_with_nothing_else_open_is_not_judged(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting()
            await wait_until(lambda: any("is not judged" in r.message for r in caplog.records))
        assert running.watchdog_record().get("open") is False
        assert running.watchdog_record()["failures"] == 0

    async def test_a_debugger_that_stopped_answering_is_not_judged(self, injecting, monkeypatch, caplog):
        """The debugger goes after there is a check to ask, and before it asks.

        Two orderings have to hold, and the record shows neither of them. It is
        armed BEFORE the evaluate, so a stop that lands while the evaluate is
        still in flight ends the injection instead: no check is ever created and
        nothing ever says "stopped answering". So what this waits for is the
        line the injector logs once the evaluate has RETURNED — the check is
        created in the same step, with nothing awaited in between. The stop then
        has to land inside the check's own window, which is widened here because
        the stop is the subject of this test rather than something to race it.
        Nothing re-arms meanwhile: every reattach needs the debugger this test
        has just taken away.
        """
        monkeypatch.setattr(injector_module, "ALIVE_AFTER_SECONDS", 2.0)
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")]
        )
        with caplog.at_level(logging.INFO, logger="test_injector"):
            await wait_until(lambda: any("the panel is loaded" in r.message for r in caplog.records))
            assert running.watchdog_record().get("open") is True
            await running.debugger.stop()
            await wait_until(
                lambda: any("stopped answering" in r.message for r in caplog.records),
                timeout=10.0,
            )
        assert running.watchdog_record().get("open") is False

    async def test_a_rebuild_inside_the_check_window_is_not_a_crash(self, injecting, monkeypatch):
        """The record this process armed is answered for before the next one reads it.

        A JS-context rebuild inside the alive window starts a second injection
        while the first record is still open and unanswered — ordinary during
        start-up settle, and exactly what ``mise run dev:bpm-reset`` produces.
        Read as a crash, two of them stop the injection on a machine where
        nothing was ever wrong.
        """
        monkeypatch.setattr(injector_module, "ALIVE_AFTER_SECONDS", 5.0)
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")]
        )
        await wait_until(lambda: running.page.bootstraps)

        running.page.marker = False
        await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
        await wait_until(lambda: len(running.page.bootstraps) == 2)

        assert running.watchdog_record().get("failures") == 0

    async def test_a_connection_lost_before_the_check_exists_is_closed_by_the_next_attempt(self, injecting):
        """The record is armed, the connection goes, and no check was ever made.

        ``CdpConnectionLost`` escapes the install of the card's callback, which
        catches only the two refusals, so the attachment ends with an armed
        record and nothing to answer for it. What closes it is the reattach's own
        answer, before it reads one — and read unanswered it is a crash that
        never happened.
        """
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")],
            hold="Runtime.addBinding",
        )
        await wait_until(lambda: running.watchdog_record().get("open") is True)

        await running.debugger.drop_connections()
        running.debugger.hold_method = ""
        running.debugger.held.set()

        await wait_until(lambda: running.page.bootstraps)
        assert running.watchdog_record().get("failures") == 0

    async def test_a_shutdown_before_the_check_even_exists_closes_the_record(self, injecting):
        """The record is armed a moment before the check that answers for it exists."""
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")],
            hold="Runtime.addBinding",
        )
        await wait_until(lambda: running.watchdog_record().get("open") is True)
        running.task.cancel()
        running.debugger.held.set()
        with contextlib.suppress(asyncio.CancelledError):
            await running.task

        assert running.watchdog_record().get("open") is False

    async def test_shutting_the_backend_down_mid_check_closes_the_record(self, injecting):
        running = await injecting(
            targets=[FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")]
        )
        await wait_until(lambda: running.watchdog_record().get("open") is True)
        running.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running.task
        assert running.watchdog_record().get("open") is False


class TestWhenTheWatchdogHasHadEnough:
    def refuse_from_now_on(self, running: Running) -> None:
        record = f"{running.setup.state_dir}/{WATCHDOG_FILENAME}"
        for _ in range(2):
            watchdog = CrashWatchdog(record)
            watchdog.judge(_fingerprint_of(running))
            watchdog.arm(_fingerprint_of(running))

    async def test_it_loads_nothing_and_says_what_state_it_is_in(self, injecting, caplog):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)
        running.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running.task

        self.refuse_from_now_on(running)
        page = a_page()
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            await injecting(page=page)
            await wait_until(lambda: any("not loading the panel into Steam" in r.message for r in caplog.records))

    async def test_the_switch_loads_it_anyway(self, injecting, tmp_path, caplog):
        first = await injecting()
        await wait_until(lambda: first.page.bootstraps)
        first.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await first.task
        self.refuse_from_now_on(first)

        page = a_page()
        with caplog.at_level(logging.WARNING, logger="test_injector"):
            await injecting(page=page, override=INJECT_FORCE)
            await wait_until(lambda: page.bootstraps)


class TestTheSwitch:
    async def test_off_loads_nothing_at_all(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(override=INJECT_OFF)
            await wait_until(lambda: running.task.done())
        assert running.page.evaluated == []
        assert running.debugger.connections == 0
        assert any("TENDER_INJECT=off" in record.message for record in caplog.records)

    def test_only_the_two_known_words_are_a_switch(self):
        read = InjectionSetup.from_environment
        common = {"static_root": "/d", "state_dir": "/s", "user_home": "/h", "version": "1"}
        assert read({"TENDER_INJECT": "off"}, **common).override == INJECT_OFF
        assert read({"TENDER_INJECT": " FORCE "}, **common).override == INJECT_FORCE
        assert read({"TENDER_INJECT": "yes please"}, **common).override == ""
        assert read({}, **common).override == ""


class TestWhatItSaysAboutAFailedLoad:
    async def test_a_bundle_that_does_not_mount_is_reported_with_its_reason(self, injecting, caplog):
        page = a_page()
        page.bootstrap_answer = {"ok": False, "reason": "TypeError: undefined", "shown": True}
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            await injecting(page=page)
            await wait_until(lambda: any("the panel did not load" in r.message for r in caplog.records))
        line = next(r.message for r in caplog.records if "the panel did not load" in r.message)
        assert "TypeError: undefined" in line
        assert "the load-failure card is up" in line

    async def test_a_bootstrap_that_would_not_compile_is_reported_as_such(self, injecting, caplog):
        page = a_page()
        page.bootstrap_raises = True
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            await injecting(page=page)
            await wait_until(lambda: any("could not be evaluated" in r.message for r in caplog.records))

    async def test_a_panel_nobody_can_open_is_reported_and_its_card_has_nothing_to_listen_for(self, injecting, caplog):
        page = a_page()
        page.bootstrap_answer = {"ok": True, "unreachable": True, "reason": "no entry", "shown": True}
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: logged(caplog, "without a Quick Access entry"))
            await running.debugger.drop_connections()
            await wait_until(lambda: attachments(running) == 2)
            await asyncio.sleep(0.1)

        (line,) = logged(caplog, "without a Quick Access entry")
        assert "no entry" in line
        assert "the load-failure card is up" in line
        assert listens(running) == 0
        page.running_apps = ["Celeste"]
        assert await running.injector.running_apps() == (ListedApp("Celeste", status_read=True),)


CARD_IS_UP = {"ok": False, "reason": "TypeError: undefined", "shown": True}


def attachments(running: Running) -> int:
    return [method for method, _ in running.debugger.calls].count("Page.enable")


def listens(running: Running) -> int:
    return [method for method, _ in running.debugger.calls].count("Runtime.enable")


class TestALoadNothingWasHeardBackFrom:
    async def test_a_connection_lost_during_it_is_said_and_the_next_attachment_reports_it(self, injecting, caplog):
        page = a_page()
        page.loads_in_silence = True
        page.bootstrap_answer = CARD_IS_UP
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.bootstraps)
            await running.debugger.drop_connections()
            await wait_until(lambda: listens(running) == 1)

        (unknown,) = [record for record in caplog.records if "its outcome is unknown" in record.message]
        assert unknown.levelno == logging.WARNING
        assert "TypeError: undefined" in logged(caplog, "the panel did not load")[0]
        assert len(page.bootstraps) == 1

        methods = [method for method, _ in running.debugger.calls]
        second = methods.index("Page.enable", methods.index("Page.enable") + 1)
        assert "Runtime.addBinding" in methods[second:]
        await running.debugger.emit("Runtime.bindingCalled", {"name": STOP_BINDING, "payload": STOP_PAYLOAD})
        await wait_until(lambda: running.task.done())

    async def test_the_time_limit_is_no_different(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(injector_module, "EVALUATE_TIMEOUT_SECONDS", 0.2)
        page = a_page()
        page.loads_in_silence = True
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: logged(caplog, "the panel is loaded"))
            await asyncio.sleep(0.1)

        assert any("TimeoutError" in line for line in logged(caplog, "its outcome is unknown"))
        assert len(page.bootstraps) == 1
        assert page.evaluated.count(outcome_expression()) == 1
        assert listens(running) == 0

    async def test_what_the_page_got_is_reported_with_it(self, injecting, caplog):
        page = a_page()
        page.loads_in_silence = True
        page.bootstrap_answer = {
            "ok": True,
            "scopes": {"read": 3, "unreadFiles": ["a.js"], "overran": False, "seconds": 1},
        }
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.bootstraps)
            await running.debugger.drop_connections()
            await wait_until(lambda: logged(caplog, "the panel is loaded"))

        assert "a.js" in logged(caplog, "went without their scope")[0]

    async def test_a_reason_known_before_the_answer_was_lost_is_kept(self, injecting, caplog):
        page = a_page()
        page.loads_in_silence = True
        page.scopes_asked_for = [{"key": "1", "file": "a.js"}]
        page.bootstrap_answer = {
            "ok": True,
            "scopes": {"read": 3, "unreadFiles": ["a.js", "b.js"], "overran": False, "seconds": 1},
        }
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: any('.give("1")' in expression for expression in page.evaluated))
            await running.debugger.drop_connections()
            await wait_until(lambda: logged(caplog, "the panel is loaded"))

        (line,) = logged(caplog, "went without their scope")
        assert "a.js: the page no longer holds the function; b.js: no answer reached the page" in line

    async def test_a_load_that_never_ends_is_asked_about_once_more_and_then_left(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(injector_module, "EVALUATE_TIMEOUT_SECONDS", 0.1)
        page = a_page()
        page.loads_in_silence = True
        evaluate = page.evaluate
        monkeypatch.setattr(
            page,
            "evaluate",
            lambda params: never_answer(params) if params["expression"] == outcome_expression() else evaluate(params),
        )
        with caplog.at_level(logging.WARNING, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: logged(caplog, "did not say how it went"))
            await running.debugger.drop_connections()
            await wait_until(lambda: attachments(running) == 3)
            await asyncio.sleep(0.2)

        # On the attachment that gave up asking, and on the one after it: the card can still come.
        assert listens(running) == 2
        assert "restart Steam" in logged(caplog, "did not say how it went")[0]
        assert [params.get("expression") for _, params in running.debugger.calls].count(outcome_expression()) == 1
        assert attachments(running) == 3
        assert len(page.bootstraps) == 1

    async def test_a_card_already_reported_is_listened_for_again_on_a_new_connection(self, injecting, caplog):
        page = a_page()
        page.bootstrap_answer = CARD_IS_UP
        with caplog.at_level(logging.ERROR, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: listens(running) == 1)
            await running.debugger.drop_connections()
            await wait_until(lambda: listens(running) == 2)

        assert len(logged(caplog, "the panel did not load")) == 1

    async def test_a_callback_refused_on_the_new_connection_is_no_missing_button(self, injecting, caplog):
        page = a_page()
        page.loads_in_silence = True
        page.bootstrap_answer = CARD_IS_UP
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.bootstraps)
            running.debugger.handlers["Runtime.addBinding"] = lambda _params: refuse("not today")
            await running.debugger.drop_connections()
            await wait_until(lambda: logged(caplog, "cannot reach this backend"))
            await running.debugger.drop_connections()
            await wait_until(lambda: len(logged(caplog, "cannot reach this backend")) == 2)

        assert all("not today" in line for line in logged(caplog, "cannot reach this backend"))
        assert logged(caplog, "will draw no button") == []

    async def test_a_card_drawn_without_a_button_is_neither_listened_for_nor_warned_about(self, injecting, caplog):
        page = a_page()
        page.bootstrap_answer = CARD_IS_UP
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page, handlers={"Runtime.addBinding": lambda _params: refuse("not today")})
            await wait_until(lambda: logged(caplog, "the panel did not load"))
            await running.debugger.drop_connections()
            await wait_until(lambda: attachments(running) == 2)
            await asyncio.sleep(0.1)

        assert listens(running) == 0
        assert logged(caplog, "cannot reach this backend") == []

    @pytest.mark.parametrize("answers", [True, False], ids=["heard", "never-heard"])
    async def test_its_crash_record_is_closed_once_the_load_is_taken_up(self, injecting, monkeypatch, caplog, answers):
        page = a_page()
        page.loads_in_silence = True
        if not answers:
            monkeypatch.setattr(injector_module, "EVALUATE_TIMEOUT_SECONDS", 0.1)
            evaluate = page.evaluate
            monkeypatch.setattr(
                page,
                "evaluate",
                lambda params: (
                    never_answer(params) if params["expression"] == outcome_expression() else evaluate(params)
                ),
            )
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page, targets=WITH_BIG_PICTURE)
            await wait_until(lambda: page.bootstraps)
            assert running.watchdog_record()["open"] is True
            await running.debugger.drop_connections()
            await wait_until(lambda: logged(caplog, "the panel is loaded") or logged(caplog, "did not say how it went"))
            await wait_until(lambda: running.watchdog_record()["open"] is False)

        assert running.watchdog_record()["failures"] == 0


EARLIER = "an-earlier-backend"
WITH_BIG_PICTURE = [FakeTarget(id=RENDERER, title="SharedJSContext"), FakeTarget(id="bpm", title="Big Picture")]


def stranded_page(*, instance: str = EARLIER) -> FakePage:
    """A context carrying a panel another backend process loaded."""
    page = a_page()
    page.marker = True
    page.marker_instance = instance
    page.marker_version = "0.33.0"
    return page


async def rebuild(running: Running) -> None:
    """What Steam does when its JS context is rebuilt: the marker goes, the event comes."""
    running.page.marker = False
    await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})


def logged(caplog, text: str) -> list[str]:
    return [record.message for record in caplog.records if text in record.message]


class TestAPanelAnEarlierBackendLeftBehind:
    async def test_it_is_replaced_by_having_steam_rebuild_its_context(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(recovery_module, "PANEL_BACK_AFTER_RELOAD_SECONDS", 5.0)
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: running.page.reloads == 1)
            assert running.page.bootstraps == []

            await rebuild(running)
            await wait_until(lambda: running.page.bootstraps)
            running.panel.connect()
            await wait_until(lambda: logged(caplog, "the panel is back"))

        assert carried_facts(running.page.bootstraps[0])["instance"] == running.injector.instance
        assert running.page.reloads == 1
        assert running.webhelper.terminations == 0
        assert logged(caplog, "an earlier backend loaded (Tender 0.33.0)")
        assert logged(caplog, "no app is running; reloading Steam's JS context")

    async def test_a_refusal_it_left_is_loaded_over_and_costs_no_reload(self, injecting):
        page = stranded_page()
        page.marker_kind = REFUSED
        running = await injecting(page=page)
        await wait_until(lambda: page.bootstraps)
        await asyncio.sleep(0.1)

        carried = carried_facts(page.bootstraps[0])
        assert carried["instance"] == running.injector.instance
        assert carried["globals_at"] == 0
        assert page.reloads == 0
        assert running.webhelper.terminations == 0
        assert await running.injector.reload_outlook() is ReloadOutlook.NO_RELOAD

    async def test_what_names_this_backend_on_the_marker_is_its_own_and_not_the_token(self, injecting):
        first = await injecting()
        second = await injecting()
        await wait_until(lambda: first.page.bootstraps and second.page.bootstraps)

        named = [carried_facts(running.page.bootstraps[0])["instance"] for running in (first, second)]
        assert named == [first.injector.instance, second.injector.instance]
        assert named[0] != named[1]
        assert TOKEN not in named

    async def test_the_reload_is_scheduled_so_the_evaluation_returns_first(self, injecting):
        running = await injecting(page=stranded_page())
        await wait_until(lambda: running.page.reloads == 1)

        asked = next(e for e in running.page.evaluated if "RestartJSContext" in e)
        assert "setTimeout(() => browser.RestartJSContext(), 200)" in asked
        assert asked.count("RestartJSContext()") == 1

    async def test_a_marker_from_before_markers_named_their_backend_is_replaced_too(self, injecting):
        running = await injecting(page=stranded_page(instance=""))
        await wait_until(lambda: running.page.reloads == 1)

    async def test_its_own_panel_found_again_after_a_reattach_is_left_alone(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)

        await running.debugger.drop_connections()
        await wait_until(lambda: sum(1 for method, _ in running.debugger.calls if method == "Page.enable") >= 2)
        await wait_until(lambda: running.page.evaluated.count(running.page.owner_expression) >= 1)
        await asyncio.sleep(0.2)

        assert running.page.reloads == 0
        assert running.page.app_checks == 0
        assert len(running.page.bootstraps) == 1

    async def test_a_connected_panel_of_this_backend_means_nothing_is_reloaded(self, injecting, caplog):
        """The marker is the signal, never a refused knock on the port; and even
        a foreign marker is no reason to reload over a panel that is connected."""
        panel = FakePanel()
        panel.connect()
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page(), panel=panel)
            await wait_until(lambda: running.page.owner_expression in running.page.evaluated)
            await asyncio.sleep(0.2)

        assert running.page.reloads == 0
        assert running.page.app_checks == 0
        assert not logged(caplog, "earlier backend")

    async def test_a_marker_whose_owner_cannot_be_read_is_left_alone(self, injecting, caplog):
        page = stranded_page()
        page.owner_raises = True
        with caplog.at_level(logging.WARNING, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: logged(caplog, "would not say which backend loaded it"))
            await asyncio.sleep(0.2)

        assert running.page.reloads == 0
        assert running.page.bootstraps == []
        line = logged(caplog, "would not say which backend loaded it")[0]
        assert "restart Steam" in line
        assert next(r for r in caplog.records if r.message == line).levelno == logging.WARNING


class TestWhileAnAppIsRunning:
    async def test_it_waits_and_reloads_once_the_app_has_exited(self, injecting, caplog):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 3)
            assert page.reloads == 0

            page.running_apps = []
            await wait_until(lambda: page.reloads == 1)

        assert len(logged(caplog, "waiting for Celeste to exit before reloading Steam's JS context")) == 1
        assert running.webhelper.terminations == 0

    async def test_an_app_held_only_by_an_unread_status_is_named_as_such(self, injecting, caplog):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        page.apps_status_unread = ["Hades"]
        with caplog.at_level(logging.INFO, logger="test_injector"):
            await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 2)

        assert page.reloads == 0
        assert logged(caplog, "waiting for Celeste, Hades (status unread) to exit before reloading Steam's JS context")

    async def test_it_is_announced_once_however_often_the_context_is_read_again(self, injecting, caplog):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 1)
            await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
            await wait_until(lambda: page.evaluated.count(page.owner_expression) >= 2)
            await wait_until(lambda: page.app_checks >= 3)

        assert len(logged(caplog, "an earlier backend loaded")) == 1

    async def test_a_renderer_that_is_gone_is_no_answer_either(self, injecting, caplog):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 1)
            await running.debugger.stop()
            await wait_until(lambda: logged(caplog, "no renderer is attached"))

        assert page.reloads == 0
        assert logged(caplog, "cannot tell whether an app is running")

    @pytest.mark.parametrize("unreadable", ["null", "threw"])
    async def test_a_list_it_cannot_read_is_not_an_empty_one(self, injecting, caplog, unreadable):
        page = stranded_page()
        if unreadable == "null":
            page.running_apps = None
        else:
            page.apps_raise = True
        with caplog.at_level(logging.INFO, logger="test_injector"):
            await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 3)

        assert page.reloads == 0
        assert logged(caplog, "cannot tell whether an app is running")

    async def test_one_empty_reading_is_not_enough(self, injecting):
        """A freshly rebuilt context can list no app for a few seconds while a
        game is still up, so it takes two empty readings a poll apart."""
        page = stranded_page()
        page.apps_script = [[], ["Celeste"], []]
        page.running_apps = ["Celeste"]
        await injecting(page=page)
        await wait_until(lambda: page.app_checks >= 6)

        assert page.reloads == 0

    async def test_two_empty_readings_in_a_row_and_a_live_look_at_the_marker_let_it_reload(self, injecting):
        page = stranded_page()
        page.apps_script = [[], ["Celeste"]]
        await injecting(page=page)
        await wait_until(lambda: page.reloads == 1)

        before = page.evaluated[: page.evaluated.index(page.reload_expression)]
        assert before.count(page.apps_expression) == 4
        assert before[-1] == page.owner_expression

    async def test_nothing_is_reloaded_when_the_earlier_panel_goes_by_itself(self, injecting, caplog):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 2)
            await rebuild(running)
            await wait_until(lambda: page.bootstraps)
            await wait_until(lambda: logged(caplog, "gone without a reload"))
            page.running_apps = []
            await asyncio.sleep(0.2)

        assert page.reloads == 0


class TestWhenTheReloadChangesNothing:
    async def test_it_falls_back_to_the_web_helper_once_and_then_gives_up(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: running.webhelper.terminations == 1)
            await wait_until(lambda: logged(caplog, "giving up"))

            await running.debugger.emit("Page.domContentEventFired", {"timestamp": 2})
            await wait_until(lambda: logged(caplog, "not trying again"))
            await asyncio.sleep(0.2)

        assert running.page.reloads == 1
        assert running.webhelper.terminations == 1
        assert logged(caplog, "falling back to terminating steamwebhelper")
        assert logged(caplog, "sent SIGTERM to 3 steamwebhelper process(es)")

    async def test_the_fallback_waits_for_a_running_app_as_well(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: running.page.reloads == 1)
            running.page.running_apps = ["Celeste"]
            await wait_until(lambda: logged(caplog, "waiting for Celeste to exit before terminating steamwebhelper"))
            assert running.webhelper.terminations == 0

            running.page.running_apps = []
            await wait_until(lambda: running.webhelper.terminations == 1)

    async def test_a_web_helper_that_brings_the_panel_back_is_not_a_crash(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(recovery_module, "PANEL_BACK_AFTER_RESTART_SECONDS", 5.0)
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page(), targets=list(WITH_BIG_PICTURE))
            await wait_until(lambda: running.webhelper.terminations == 1)

            running.debugger.targets = [
                FakeTarget(id="renderer-2", title="SharedJSContext"),
                FakeTarget(id="bpm-2", title="Big Picture"),
            ]
            running.page.marker = False
            await running.debugger.drop_connections()
            await wait_until(lambda: running.page.bootstraps)
            running.panel.connect()
            await wait_until(lambda: logged(caplog, "the panel is back"))
            await wait_until(lambda: running.watchdog_record().get("open") is False)

        assert logged(caplog, "after terminating steamwebhelper")
        assert running.watchdog_record()["failures"] == 0

    @pytest.mark.parametrize(("answer", "said"), [(False, "offers no"), (None, "got no answer")])
    async def test_a_reload_steam_did_not_take_still_ends_in_the_fallback(self, injecting, caplog, answer, said):
        page = stranded_page()
        page.reload_answer = answer
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: running.webhelper.terminations == 1)

        assert logged(caplog, said)

    async def test_a_steam_that_says_it_cannot_reload_is_not_waited_on(self, injecting, monkeypatch, caplog):
        monkeypatch.setattr(recovery_module, "PANEL_BACK_AFTER_RELOAD_SECONDS", 30.0)
        page = stranded_page()
        page.reload_answer = False
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: running.webhelper.terminations == 1)

        assert not logged(caplog, "no panel of this backend connected within 30s of asking")

    async def test_a_context_rebuilt_without_word_is_looked_at_again_before_the_fallback(self, injecting, caplog):
        """The fallback asks the page itself, not the last reading it remembers."""
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: running.page.reloads == 1)
            running.page.marker = False
            await wait_until(lambda: logged(caplog, "the earlier backend's panel is gone; not terminating"))

        assert running.webhelper.terminations == 0

    async def test_no_web_helper_to_terminate_is_said_and_given_up_on(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            running.webhelper.processes = 0
            await wait_until(lambda: logged(caplog, "found no steamwebhelper process"))

        assert running.webhelper.terminations == 1

    async def test_an_unplanned_failure_is_said_rather_than_lost(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            running.webhelper.breaks = True
            await wait_until(lambda: logged(caplog, "failed unexpectedly"))

        assert running.page.reloads == 1

    async def test_a_rebuilt_context_whose_panel_is_slow_is_left_to_load(self, injecting, caplog):
        """The reload did its work; taking the interface away again would only
        interrupt the load that is now under way."""
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: running.page.reloads == 1)
            await rebuild(running)
            await wait_until(lambda: running.page.bootstraps)
            await wait_until(lambda: logged(caplog, "the ordinary load takes it from here"))
            await asyncio.sleep(0.2)

        assert running.webhelper.terminations == 0


class TestWhatThisBackendDoesToSteamIsNeverACrash:
    async def test_a_reload_while_a_verdict_is_pending_closes_the_record_uncounted(
        self, injecting, monkeypatch, caplog
    ):
        """The interface goes while this backend's own reload is under way.

        Reaching a reload with a record open takes a marker changing owner under
        a live attachment, which a second backend cannot do while this one holds
        the lock — so the page is told to by hand. The rule it pins is general:
        whatever this process does to take the interface down is not judged.
        """
        monkeypatch.setattr(injector_module, "ALIVE_AFTER_SECONDS", 1.0)
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(targets=list(WITH_BIG_PICTURE))
            await wait_until(lambda: running.page.bootstraps)
            assert running.watchdog_record().get("open") is True

            running.page.marker_instance = EARLIER
            await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
            await wait_until(lambda: running.page.reloads == 1)
            running.debugger.targets = [FakeTarget(id=RENDERER, title="SharedJSContext")]
            await wait_until(lambda: logged(caplog, "took Steam's interface down itself"))

        assert running.watchdog_record().get("open") is False
        assert running.watchdog_record()["failures"] == 0
        assert not logged(caplog, "Steam's interface is gone")


def reload_record(running_or_state_dir) -> Path:
    return Path(running_or_state_dir) / RELOAD_LIMIT_FILENAME


class TestAcrossBackendStarts:
    """The once-rule is per stranded panel; what stops a crash loop is the record on disk."""

    @staticmethod
    def planted(tmp_path, *ago: float) -> Path:
        state = tmp_path / "state"
        state.mkdir(exist_ok=True)
        record = reload_record(state)
        now = time.time()
        record.write_text(json.dumps({"takedowns": [now - seconds for seconds in ago]}), encoding="utf-8")
        return record

    async def test_under_the_limit_it_reloads_and_records_it(self, injecting, tmp_path, caplog):
        record = self.planted(tmp_path, 60)
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(
                lambda: running.webhelper.terminations == 1 or logged(caplog, "already taken Steam's interface down")
            )

        assert running.page.reloads == 1
        assert running.webhelper.terminations == 0
        assert len(json.loads(record.read_text(encoding="utf-8"))["takedowns"]) == 2

    async def test_at_the_limit_it_reloads_nothing_and_says_so_once(self, injecting, tmp_path, caplog):
        record = self.planted(tmp_path, 300, 60)
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: logged(caplog, "Restart Steam to load this backend's panel"))
            await running.debugger.emit("Page.domContentEventFired", {"timestamp": 1})
            await wait_until(lambda: running.page.evaluated.count(running.page.owner_expression) >= 3)
            await asyncio.sleep(0.2)

        assert running.page.reloads == 0
        assert running.webhelper.terminations == 0
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "2 times in the last 10 minutes" in warnings[0].message
        assert len(json.loads(record.read_text(encoding="utf-8"))["takedowns"]) == 2

    async def test_the_fallback_counts_towards_it_too(self, injecting, tmp_path, caplog):
        self.planted(tmp_path, 60)
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: logged(caplog, "Restart Steam to load this backend's panel"))

        assert running.page.reloads == 1
        assert running.webhelper.terminations == 0

    async def test_a_reload_steam_refused_took_nothing_down_and_does_not_count(self, injecting, tmp_path, caplog):
        record = self.planted(tmp_path, 60)
        page = stranded_page()
        page.reload_answer = False
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(
                lambda: running.webhelper.terminations == 1 or logged(caplog, "already taken Steam's interface down")
            )

        assert running.webhelper.terminations == 1
        assert len(json.loads(record.read_text(encoding="utf-8"))["takedowns"]) == 2

    async def test_a_reload_that_got_no_answer_may_have_happened_and_counts(self, injecting, tmp_path, caplog):
        record = self.planted(tmp_path, 60)
        page = stranded_page()
        page.reload_answer = None
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(
                lambda: running.webhelper.terminations == 1 or logged(caplog, "already taken Steam's interface down")
            )

        assert running.webhelper.terminations == 0
        assert len(json.loads(record.read_text(encoding="utf-8"))["takedowns"]) == 2

    async def test_takedowns_the_window_has_passed_do_not_count(self, injecting, tmp_path):
        self.planted(tmp_path, 3600, 1800)
        running = await injecting(page=stranded_page())
        await wait_until(lambda: running.page.reloads == 1)


class TestWhatAStrandedPanelIsTold:
    """Whether a reload is to come — what the server's close tells a panel it cannot admit.

    Nothing until the injector has read the context's marker for the first
    time; after that, strict: ``RELOAD_TO_COME`` only while the recovery is
    under way for a panel it has seen and the limit would let it act now.
    """

    async def test_nothing_is_said_before_the_injector_has_read_the_context(self, injecting):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        running = await injecting(page=page, hold="Runtime.evaluate")
        await wait_until(lambda: any(method == "Runtime.evaluate" for method, _ in running.debugger.calls))

        assert await running.injector.reload_outlook() is ReloadOutlook.NOT_YET_LOOKED

        running.debugger.held.set()
        await wait_until(lambda: page.app_checks >= 1)

        assert await running.injector.reload_outlook() is ReloadOutlook.RELOAD_TO_COME

    async def test_nothing_is_said_before_the_injector_has_attached(self, injecting):
        running = await injecting(targets=[])

        assert await running.injector.reload_outlook() is ReloadOutlook.NOT_YET_LOOKED

    async def test_none_is_to_come_where_no_earlier_panel_was_seen(self, injecting):
        running = await injecting()
        await wait_until(lambda: running.page.bootstraps)

        assert await running.injector.reload_outlook() is ReloadOutlook.NO_RELOAD

    async def test_a_reload_is_to_come_while_the_recovery_waits_for_a_game(self, injecting):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        running = await injecting(page=page)
        await wait_until(lambda: page.app_checks >= 1)

        assert await running.injector.reload_outlook() is ReloadOutlook.RELOAD_TO_COME

    async def test_none_is_to_come_where_the_limit_would_refuse_it_now(self, injecting, tmp_path):
        TestAcrossBackendStarts.planted(tmp_path, 300, 60)
        page = stranded_page()
        page.running_apps = ["Celeste"]
        running = await injecting(page=page)
        await wait_until(lambda: page.app_checks >= 1)

        assert await running.injector.reload_outlook() is ReloadOutlook.NO_RELOAD

    async def test_none_is_to_come_once_the_recovery_gave_up(self, injecting, caplog):
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=stranded_page())
            await wait_until(lambda: logged(caplog, "giving up"))

        assert await running.injector.reload_outlook() is ReloadOutlook.NO_RELOAD

    async def test_none_is_to_come_once_the_earlier_panel_is_gone(self, injecting, caplog):
        page = stranded_page()
        page.running_apps = ["Celeste"]
        with caplog.at_level(logging.INFO, logger="test_injector"):
            running = await injecting(page=page)
            await wait_until(lambda: page.app_checks >= 1)
            await rebuild(running)
            await wait_until(lambda: logged(caplog, "gone without a reload"))

        assert await running.injector.reload_outlook() is ReloadOutlook.NO_RELOAD


def _fingerprint_of(running: Running) -> Fingerprint:
    from host.inject.bundles import bundle_digest

    return Fingerprint(
        tender=running.setup.version,
        bundle=bundle_digest(running.setup.static_root, (GLOBALS_BUNDLE, STANDALONE_PANEL)),
        steam="",
    )
