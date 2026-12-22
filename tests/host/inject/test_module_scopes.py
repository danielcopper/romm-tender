"""Reading the scopes of Steam's modules over the debugger, against a real V8.

What a debugger shows of a function is V8's own business, so the page here is a
node process with its inspector open rather than a script of what an answer looks
like. The refusals no healthy V8 gives are scripted, on the fake debugger.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import subprocess
from typing import IO, TYPE_CHECKING, Any

import pytest

import host.inject.module_scopes as module_scopes
from host.inject.bootstrap import GLOBALS_INSTALLER, MODULES_UNREAD, build_bootstrap, build_facts
from host.inject.bundles import choose_bundles
from host.inject.cdp import CdpConnection, list_targets
from host.inject.injector import InjectionSetup, PanelInjector
from host.inject.module_scopes import DESK, ModuleScopeReader
from tests.host.inject.fake_debugger import FakeDebugger, FakeTarget, never_answer, refuse
from tests.host.inject.test_bootstrap import node_or_skip

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

LOGGER = logging.getLogger("test_module_scopes")

# ``load`` stands in for ``import``, which node refuses to an expression its
# inspector evaluates.
_PAGE = """
globalThis.window = globalThis;
globalThis.load = (url) => import(url);
globalThis.document = { createElement: () => ({ style: {}, appendChild() {}, addEventListener() {} }),
                        body: { appendChild() {} } };
setInterval(() => {}, 1000);
console.error("page ready");
"""

# Like a chunk of Steam's: what matters is declared and used, and not exported.
_CHUNK = """
const router = () => [page, router];
const page = { draws: "the game page" };
export { router as a };
export const b = Math.max;
"""


def _read_until_ready(stderr: IO[str]) -> str:
    said = ""
    for line in stderr:
        said += line
        if line == "page ready\n":
            break
    return said


@pytest.fixture
async def page(tmp_path: Path) -> AsyncIterator[CdpConnection]:
    """A connection to a node process standing in for Steam's renderer."""
    script = tmp_path / "SharedJSContext"
    script.write_text(_PAGE, encoding="utf-8")
    (tmp_path / "chunk.mjs").write_text(_CHUNK, encoding="utf-8")
    process = subprocess.Popen(
        [node_or_skip(), "--inspect=127.0.0.1:0", str(script)], stderr=subprocess.PIPE, text=True
    )
    try:
        assert process.stderr is not None
        # The inspector answers before the script has run, so its address alone is no page yet.
        said = await asyncio.get_running_loop().run_in_executor(None, _read_until_ready, process.stderr)
        found = re.search(r"127\.0\.0\.1:(\d+)", said)
        assert found is not None, said
        (target,) = await list_targets(int(found.group(1)))
        connection = await CdpConnection.connect(target.websocket_url, logger=LOGGER)
        try:
            yield connection
        finally:
            await connection.close()
    finally:
        process.kill()
        process.communicate()


def _bootstrap(tmp_path: Path, installer: str, *, react_found: bool = True, not_imported: tuple[str, ...] = ()) -> str:
    """The real bootstrap around a globals bundle whose installer runs *installer*, and a panel that loads."""
    globals_bundle = tmp_path / "globals.mjs"
    report = {"installed": {"SP_REACT": react_found}, "notImported": not_imported}
    body = f"{installer}; return {json.dumps(report)};"
    globals_bundle.write_text(
        f"window.{GLOBALS_INSTALLER} = async (resolve, unread) => {{ {body} }};", encoding="utf-8"
    )
    panel = tmp_path / "panel.mjs"
    panel.write_text("window.panel = true;", encoding="utf-8")
    source = build_bootstrap(
        build_facts(
            instance="this-backend",
            kind="standalone",
            version="1.2.3",
            steam_build="1",
            log_path="/log",
            urls=(globals_bundle.as_uri(), panel.as_uri()),
            globals_at=0,
            token="a-token",
        )
    )
    assert source.count("await import(") == 1
    return source.replace("await import(", "await load(")


class _NoPanel:
    connected = False

    async def wait_connected(self) -> None:
        await asyncio.Event().wait()


async def _run(connection: CdpConnection, source: str) -> dict[str, Any]:
    """Have the injector evaluate *source* and answer what it asks; what came back, without the seconds it took."""
    injector = PanelInjector(
        setup=InjectionSetup(static_root="", state_dir="", user_home="", version="1.2.3"),
        asset_url=str,
        token="",
        panel=_NoPanel(),
        terminate_webhelper=lambda: 0,
        logger=LOGGER,
    )
    async with asyncio.timeout(20):
        answer = await injector._evaluate_answering_scopes(connection, source, choose_bundles(None))
    value = answer["result"]["value"]
    value["scopes"].pop("seconds")
    return value


def _loaded(read: int, *unread: str, overran: bool = False, not_imported: tuple[str, ...] = ()) -> dict[str, Any]:
    """The answer of a load that worked, in which *read* modules gave their scope and *unread* did not."""
    scopes = {"read": read, "unreadFiles": list(unread), "overran": overran, "notImported": list(not_imported)}
    return {"ok": True, "scopes": scopes}


def _lines(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [record.message for record in caplog.records if record.levelno == level]


async def _read(connection: CdpConnection, expression: str) -> Any:
    answer = await connection.call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
    return answer["result"].get("value")


class TestAgainstV8:
    async def test_the_page_gets_what_a_module_declares_without_exporting_it(self, page, tmp_path, caplog):
        chunk = (tmp_path / "chunk.mjs").as_uri()
        installer = (
            f"const chunk = await load({json.dumps(chunk)});"
            "const scope = await resolve(chunk.a, 'chunk.js');"
            "window.found = scope.object.page.draws; window.same = scope.object.router === chunk.a"
        )
        with caplog.at_level(logging.INFO, logger="test_module_scopes"):
            answer = await _run(page, _bootstrap(tmp_path, installer))

        assert answer == _loaded(1)
        assert await _read(page, "[window.found, window.same, window.panel]") == ["the game page", True, True]
        assert any("read the scopes of 1 of Steam's modules" in line for line in _lines(caplog, logging.INFO))
        assert _lines(caplog, logging.WARNING) == []

    async def test_a_function_of_no_module_costs_that_one_and_the_next_is_asked(self, page, tmp_path, caplog):
        chunk = (tmp_path / "chunk.mjs").as_uri()
        installer = (
            f"const chunk = await load({json.dumps(chunk)});"
            "window.none = await resolve(chunk.b, 'chunk.js') === undefined;"
            "window.other = await resolve(chunk.b, 'native.js') === undefined;"
            "window.found = (await resolve(chunk.a, 'chunk.js')).object.page.draws"
        )
        with caplog.at_level(logging.WARNING, logger="test_module_scopes"):
            answer = await _run(page, _bootstrap(tmp_path, installer))

        assert answer == _loaded(1, "native.js")
        assert await _read(page, "[window.none, window.other, window.found]") == [True, True, "the game page"]
        (line,) = _lines(caplog, logging.WARNING)
        assert "1 of Steam's modules went without their scope" in line
        assert "native.js: the function" in line
        assert "chunk.js" not in line

    async def test_many_at_once_each_get_their_own(self, page, tmp_path):
        installer = (
            "const made = await Promise.all([...Array(40).keys()].map((n) => load("
            "`data:text/javascript,const mine=${n};export const a=()=>mine`)));"
            "const scopes = await Promise.all(made.map((one, n) => resolve(one.a, `chunk-${n}.js`)));"
            "window.right = scopes.every((scope, n) => scope.object.mine === n)"
        )

        assert await _run(page, _bootstrap(tmp_path, installer)) == _loaded(40)
        assert await _read(page, "window.right") is True

    async def test_a_module_whose_functions_show_none_is_given_up_on(self, page, tmp_path, monkeypatch):
        monkeypatch.setattr("host.inject.bootstrap.ATTEMPTS_PER_MODULE", 3)
        asked: list[str] = []
        monkeypatch.setattr(ModuleScopeReader, "_hand_over", lambda _self, key: _recorded(asked, key))
        installer = "for (let n = 0; n < 50; n += 1) await resolve(Math.max, 'chunk.js')"

        assert await _run(page, _bootstrap(tmp_path, installer)) == _loaded(0, "chunk.js")
        assert len(asked) == 3

    async def test_nothing_of_it_is_left_on_the_page(self, page, tmp_path):
        installer = "await resolve(() => 1, 'chunk.js')"

        await _run(page, _bootstrap(tmp_path, installer))

        assert await _read(page, f"{json.dumps(DESK)} in window") is False

    async def test_a_backend_that_falls_silent_holds_the_page_up_no_longer_than_the_budget(
        self, page, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("host.inject.bootstrap.BUDGET_SECONDS", 0.2)
        installer = (
            "window.none = await resolve(() => 1, 'chunk.js') === undefined;"
            "window.later = await resolve(() => 1, 'other.js') === undefined"
        )
        async with asyncio.timeout(10):
            answer = await page.call(
                "Runtime.evaluate",
                {"expression": _bootstrap(tmp_path, installer), "awaitPromise": True, "returnByValue": True},
            )

        assert answer["result"]["value"]["ok"] is True
        assert await _read(page, "[window.none, window.later, window.panel]") == [True, True, True]

    async def test_what_the_page_no_longer_waited_for_is_said_with_the_limit_and_never_counted_as_read(
        self, page, tmp_path, monkeypatch, caplog
    ):
        monkeypatch.setattr("host.inject.bootstrap.BUDGET_SECONDS", 0.2)
        monkeypatch.setattr(module_scopes, "BUDGET_SECONDS", 0.2)
        read = ModuleScopeReader._hand_over

        async def late(self, key):
            await asyncio.sleep(0.5)
            return await read(self, key)

        monkeypatch.setattr(ModuleScopeReader, "_hand_over", late)
        chunk = json.dumps((tmp_path / "chunk.mjs").as_uri())
        installer = (
            f"const chunk = await load({chunk});"
            "await resolve(chunk.a, 'slow.js');"
            "await resolve(chunk.a, 'later.js');"
            "window.told = unread()"
        )

        with caplog.at_level(logging.INFO, logger="test_module_scopes"):
            answer = await _run(page, _bootstrap(tmp_path, installer))

        assert answer == _loaded(0, "slow.js", "later.js", overran=True)
        assert await _read(page, "window.told") == ["slow.js", "later.js"]
        assert not any("read the scopes of" in line for line in _lines(caplog, logging.INFO))
        warned = "\n".join(_lines(caplog, logging.WARNING))
        assert "read the scope of none of Steam's modules" in warned
        assert "after its limit of 0.2s" in warned
        assert "later.js: the page had stopped waiting for it; slow.js: the page" in warned

    async def test_a_load_in_which_no_scope_was_asked_for_is_said(self, page, tmp_path, caplog):
        with caplog.at_level(logging.INFO, logger="test_module_scopes"):
            assert await _run(page, _bootstrap(tmp_path, "")) == _loaded(0)

        (line,) = _lines(caplog, logging.WARNING)
        assert "read the scope of none of Steam's modules" in line

    @pytest.mark.parametrize("react_found", [True, False])
    async def test_a_module_whose_import_failed_is_named_in_the_log(self, page, tmp_path, caplog, react_found):
        chunk = json.dumps((tmp_path / "chunk.mjs").as_uri())
        installer = f"const chunk = await load({chunk}); await resolve(chunk.a, 'chunk.js')"
        source = _bootstrap(tmp_path, installer, react_found=react_found, not_imported=("lost.js", "gone.js"))

        with caplog.at_level(logging.WARNING, logger="test_module_scopes"):
            answer = await _run(page, source)

        assert answer["scopes"] == _loaded(1, not_imported=("lost.js", "gone.js"))["scopes"]
        (line,) = _lines(caplog, logging.WARNING)
        assert "2 of Steam's modules could not be imported" in line
        assert "gone.js, lost.js" in line
        assert MODULES_UNREAD not in str(answer.get("reason"))

    async def test_globals_missing_from_a_load_with_unread_modules_send_the_user_to_a_restart(self, page, tmp_path):
        installer = "await resolve(Math.max, 'chunk.js')"

        answer = await _run(page, _bootstrap(tmp_path, installer, react_found=False))

        assert answer["ok"] is False
        assert MODULES_UNREAD in answer["reason"]

    async def test_a_reader_that_breaks_is_logged_with_its_traceback(self, page, tmp_path, monkeypatch, caplog):
        monkeypatch.setattr("host.inject.bootstrap.BUDGET_SECONDS", 0.2)

        async def broken(_self):
            raise KeyError("nobody planned for this")

        monkeypatch.setattr(ModuleScopeReader, "_next", broken)
        with caplog.at_level(logging.ERROR, logger="test_module_scopes"):
            answer = await _run(page, _bootstrap(tmp_path, "await resolve(() => 1, 'chunk.js')"))

        assert answer == _loaded(0, "chunk.js", overran=True)
        (record,) = [record for record in caplog.records if record.levelno == logging.ERROR]
        assert record.exc_info is not None
        assert "nobody planned for this" in caplog.text


async def _recorded(asked: list[str], key: str) -> str:
    asked.append(key)
    return "scripted"


@pytest.fixture
async def scripted() -> AsyncIterator[tuple[FakeDebugger, CdpConnection, list[str]]]:
    """A debugger that hands over two functions and then none, and what it was told to give the page."""
    debugger = FakeDebugger()
    given: list[str] = []
    batches: list[Any] = [[{"key": "1", "file": "bad.js"}, {"key": "2", "file": "good.js"}], None]

    def evaluate(params: dict[str, Any]) -> dict[str, Any]:
        expression = params["expression"]
        if ".next()" in expression:
            return {"result": {"type": "object", "value": batches.pop(0)}}
        if ".declared(" in expression:
            return {"result": {"type": "function", "objectId": f"function-{expression[-3]}"}}
        given.append(f"nothing for {expression[-3]}")
        return {"result": {"type": "undefined"}}

    def properties(params: dict[str, Any]) -> dict[str, Any]:
        kind, key = params["objectId"].split("-")
        if kind == "function":
            scopes = {"name": "[[Scopes]]", "value": {"objectId": f"scopes-{key}"}}
            return {"result": [], "internalProperties": [scopes]}
        return {
            "result": [
                {"name": "0", "value": {"description": "Closure (a)", "objectId": f"closure-{key}"}},
                {"name": "1", "value": {"description": "Module", "objectId": f"module-{key}"}},
            ]
        }

    def give(params: dict[str, Any]) -> dict[str, Any]:
        given.append(params["objectId"])
        return {"result": {"type": "undefined"}}

    debugger.handlers = {
        "Runtime.evaluate": evaluate,
        "Runtime.getProperties": properties,
        "Runtime.callFunctionOn": give,
    }
    await debugger.start()
    debugger.targets = [FakeTarget(id="renderer", title="SharedJSContext")]
    (target,) = await list_targets(debugger.port)
    connection = await CdpConnection.connect(target.websocket_url, logger=LOGGER)
    try:
        yield debugger, connection, given
    finally:
        await connection.close()
        await debugger.stop()


class TestWhatCannotBeRead:
    async def test_the_module_scope_is_taken_and_no_other(self, scripted):
        _debugger, connection, given = scripted

        await ModuleScopeReader(connection, LOGGER).answer_the_page()

        assert sorted(given) == ["module-1", "module-2"]

    @pytest.mark.parametrize("trouble", [lambda _: refuse("Cannot find object"), never_answer])
    async def test_one_the_debugger_will_not_show_costs_that_one_alone(self, scripted, monkeypatch, trouble):
        monkeypatch.setattr(module_scopes, "ONE_SCOPE_SECONDS", 0.2)
        debugger, connection, given = scripted
        properties = debugger.handlers["Runtime.getProperties"]
        debugger.handlers["Runtime.getProperties"] = lambda params: (
            trouble(params) if params["objectId"] == "function-1" else properties(params)
        )

        reader = ModuleScopeReader(connection, LOGGER)
        await reader.answer_the_page()

        assert sorted(given) == ["module-2", "nothing for 1"]
        assert list(reader.failures) == ["bad.js"]

    async def test_one_that_fails_in_a_way_nobody_planned_for_costs_that_one_alone(self, scripted, monkeypatch, caplog):
        _debugger, connection, given = scripted
        read = ModuleScopeReader._hand_over

        async def broken(self, key):
            if key == "1":
                raise KeyError("nobody planned for this")
            return await read(self, key)

        monkeypatch.setattr(ModuleScopeReader, "_hand_over", broken)
        reader = ModuleScopeReader(connection, LOGGER)
        with caplog.at_level(logging.ERROR, logger="test_module_scopes"):
            await reader.answer_the_page()

        assert sorted(given) == ["module-2", "nothing for 1"]
        assert reader.failures == {"bad.js": "an unexpected KeyError"}
        assert "Traceback" in caplog.text

    @pytest.mark.parametrize(
        "answer",
        [refuse("no context"), {"exceptionDetails": {"text": "Uncaught"}}, {"result": {"value": "what"}}],
        ids=["refused", "threw", "not-a-list"],
    )
    async def test_a_page_that_cannot_be_asked_what_it_needs_is_said(self, scripted, caplog, answer):
        debugger, connection, given = scripted
        debugger.handlers["Runtime.evaluate"] = lambda _params: answer

        with caplog.at_level(logging.WARNING, logger="test_module_scopes"):
            await ModuleScopeReader(connection, LOGGER).answer_the_page()

        assert given == []
        assert any("could not be asked which of Steam's modules it needs read" in line for line in caplog.messages)

    async def test_what_it_held_on_the_page_is_let_go(self, scripted):
        debugger, connection, _given = scripted

        await ModuleScopeReader(connection, LOGGER).answer_the_page()

        groups = {params["objectGroup"] for _, params in debugger.calls if "objectGroup" in params}
        released = [
            params["objectGroup"] for method, params in debugger.calls if method == "Runtime.releaseObjectGroup"
        ]
        assert released == list(groups)

    @pytest.mark.parametrize("waiting_for", ["Runtime.getProperties", "Runtime.evaluate"])
    async def test_a_connection_that_goes_ends_it_without_an_exception(self, scripted, waiting_for):
        debugger, connection, _given = scripted
        debugger.handlers[waiting_for] = never_answer
        reading = asyncio.ensure_future(ModuleScopeReader(connection, LOGGER).answer_the_page())
        while not any(method == waiting_for for method, _ in debugger.calls):
            await asyncio.sleep(0.01)

        await debugger.drop_connections()

        with contextlib.suppress(asyncio.CancelledError):
            async with asyncio.timeout(5):
                await reading
        assert reading.done()
        assert reading.exception() is None
