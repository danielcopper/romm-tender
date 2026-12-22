"""The source that is evaluated into Steam: what it carries and what it must not."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from host.inject.bootstrap import (
    CLOSE,
    DECKY_TOO_OLD_REFUSAL,
    GLOBALS_INSTALLER,
    GLOBALS_MISSING,
    GLOBALS_UNREPORTED,
    MARKER,
    MODULES_UNREAD,
    NO_INSTALLER,
    STOP,
    STOP_BINDING,
    STOP_NOTE,
    STOP_PAYLOAD,
    TITLE,
    UNREACHABLE_CARDS,
    PanelMarker,
    build_bootstrap,
    build_facts,
    marker_owner_expression,
    marker_present_expression,
    outcome_expression,
    read_panel_marker,
)
from host.inject.bundles import REFUSED

TOKEN = "a-secret-admission-token"
URLS = (f"http://127.0.0.1:27737/globals.js?token={TOKEN}", f"http://127.0.0.1:27737/index.js?token={TOKEN}")

_FRONTEND_SRC = Path(__file__).resolve().parents[3] / "frontend" / "src"
_STEAM_GLOBALS_TS = _FRONTEND_SRC / "boot" / "steamGlobals.ts"


def facts(**overrides):
    values = {
        "instance": "this-backend",
        "kind": "standalone",
        "version": "1.2.3",
        "steam_build": "1788652215",
        "log_path": "/home/deck/.local/state/romm-tender/backend.log",
        "urls": URLS,
        "globals_at": 0,
        "token": TOKEN,
        "binding": STOP_BINDING,
    }
    values.update(overrides)
    return build_facts(**values)


def folded_facts(source: str) -> dict[str, Any]:
    """Read back the one JSON object the template is built around."""
    found = re.search(r"const T = (\{.*?\});", source, re.DOTALL)
    assert found is not None, "the facts object is not where the template puts it"
    return json.loads(found.group(1))


class TestWhatTheSourceCarries:
    def test_the_facts_arrive_as_one_json_object(self):
        carried = folded_facts(build_bootstrap(facts()))
        assert carried["version"] == "1.2.3"
        assert carried["steam_build"] == "1788652215"
        assert carried["log_path"].endswith("backend.log")
        assert carried["urls"] == list(URLS)
        assert carried["marker"] == MARKER

    def test_a_steam_build_nobody_could_read_is_worded_rather_than_left_blank(self):
        assert folded_facts(build_bootstrap(facts(steam_build="")))["steam_build"] == "unknown"

    def test_the_card_says_what_happened_and_where_updates_are_listed(self):
        carried = folded_facts(build_bootstrap(facts()))
        assert carried["title"] == TITLE
        assert "releases" in carried["updates"]

    def test_the_address_of_the_releases_is_text_rather_than_a_button(self):
        """Nothing here updates Tender yet, so a button would be a button that lies."""
        source = build_bootstrap(facts())
        card = source[source.index("const showLoadFailure") : source.index("mark.outcome =")]
        assert "T.updates" in card
        assert card.count('el("button"') == 1

    def test_a_log_path_with_javascript_in_its_name_is_carried_as_data(self):
        awkward = '/tmp/"; window.owned = 1; //'
        carried = folded_facts(build_bootstrap(facts(log_path=awkward)))
        assert carried["log_path"] == awkward


def loading(source: str) -> str:
    """The part that imports the bundles, without the card that may follow."""
    return source[source.index("  const installTheGlobals") : source.index("  const el =")]


def installer(source: str) -> str:
    """The helper that calls the installer and reads what it answered."""
    return source[source.index("  const installTheGlobals") : source.index("  const loadAll")]


class TestInstallingTheGlobals:
    def test_the_installer_is_called_between_the_two_imports(self):
        """There is one import statement, in a loop, and the call is after it.

        So the order is read off three facts rather than off a second import
        written out below the first: the loop imports, the call follows it in the
        same turn, and it is gated on the one index the choice named — which for
        the standalone pair is the bundle that defines the installer.
        """
        source = build_bootstrap(facts())
        body = loading(source)
        assert body.count("await import(") == 1
        assert body.index("panel = await import(T.urls[i]);") < body.index("if (i === T.globals_at)")
        assert body.index("if (i === T.globals_at)") < body.index("await installTheGlobals();")
        assert folded_facts(source)["globals_at"] == 0
        assert len(folded_facts(source)["urls"]) == 2

    def test_the_choice_that_installs_nothing_carries_no_index(self):
        """Beside Decky the loader installed them, so this names no bundle.

        That nothing is then CALLED is what
        ``TestItRunsUnderNode.test_beside_decky_the_panel_is_imported_and_nothing_is_installed``
        answers, by running it; this pins only what the facts carry.
        """
        source = build_bootstrap(facts(globals_at=None, urls=URLS[1:]))
        assert folded_facts(source)["globals_at"] is None

    def test_a_missing_global_stops_the_panel_being_imported(self):
        """The call throws and is awaited, so the loop never reaches the panel.

        A report read into a flag, or a call left un-awaited, would import the
        panel anyway — and the panel reads those globals while its own modules
        evaluate, so it would throw there instead, with nothing left to say why.
        """
        source = build_bootstrap(facts())
        assert "await installTheGlobals();" in loading(source)
        assert "throw new Error(" in installer(source)

    def test_the_refusal_names_the_missing_globals(self):
        source = build_bootstrap(facts())
        assert folded_facts(source)["globals_missing"] == GLOBALS_MISSING
        assert 'missing.join(", ")' in installer(source)

    def test_the_names_are_the_installers_own_rather_than_a_list_kept_here(self):
        """A list spelled here is one more thing to keep in step with the panel."""
        body = installer(build_bootstrap(facts()))
        assert "Object.keys(installed)" in body

    def test_a_report_that_names_nothing_is_a_refusal_rather_than_a_pass(self):
        """Thrown on its own, so the sentence claims nothing about the registry.

        An answer that did not say what it installed names no missing global,
        and is no evidence about Steam's registry either.
        """
        source = build_bootstrap(facts())
        assert folded_facts(source)["globals_unreported"] == GLOBALS_UNREPORTED
        assert "throw new Error(T.globals_unreported);" in installer(source)

    def test_a_bundle_that_left_no_installer_is_reported_as_that(self):
        source = build_bootstrap(facts())
        assert folded_facts(source)["no_installer"] == NO_INSTALLER
        assert 'typeof install !== "function"' in installer(source)

    def test_the_refusal_carries_no_address_and_no_token(self):
        """The sentence reaches the card and the log, so it carries neither."""
        body = installer(build_bootstrap(facts()))
        assert "T.urls" not in body
        assert "T.token" not in body
        assert TOKEN not in body


class TestTheInstallersName:
    def test_it_is_spelled_the_same_in_both_languages(self):
        """The one name this backend and the panel's own bundle both write.

        Read as text rather than imported, because nothing here runs TypeScript:
        a rename on either side has to fail somewhere, and this is the only place
        the two spellings meet.
        """
        written = _STEAM_GLOBALS_TS.read_text(encoding="utf-8")
        assert f"w.{GLOBALS_INSTALLER} = installGlobals;" in written

    def test_the_source_reaches_it_by_that_name(self):
        assert folded_facts(build_bootstrap(facts()))["installer"] == GLOBALS_INSTALLER
        assert "win[T.installer]" in build_bootstrap(facts())


class TestTheToken:
    def test_the_only_field_carrying_it_is_the_one_the_redaction_reads(self):
        source = build_bootstrap(facts())
        carried = folded_facts(source)
        assert [key for key, value in carried.items() if isinstance(value, str) and TOKEN in value] == ["token"]
        assert all(TOKEN in url for url in carried["urls"])

    def test_the_marker_left_on_the_window_carries_no_secret(self):
        source = build_bootstrap(facts())
        marker_write = source[source.index("win[T.marker] =") : source.index("const redact")]
        assert "T.token" not in marker_write
        assert "T.urls" not in marker_write

    def test_what_comes_back_to_the_backend_is_redacted_against_the_token_itself(self):
        source = build_bootstrap(facts())
        assert "split(T.token).join" in source
        assert "redact((error && error.stack) || error)" in source

    def test_the_card_renders_no_address(self):
        source = build_bootstrap(facts())
        card = source[source.index("const showLoadFailure") : source.index("mark.outcome =")]
        assert "T.urls" not in card
        assert "T.token" not in card


class TestTheOneButton:
    def test_it_says_which_program_restarting_means(self):
        carried = folded_facts(build_bootstrap(facts()))
        assert carried["stop"] == STOP
        assert carried["stop_note"] == STOP_NOTE
        assert "backend process" in carried["stop_note"]

    def test_pressing_it_tells_the_backend_and_takes_the_card_away(self):
        source = build_bootstrap(facts())
        assert "ask(T.stop_payload);" in source
        assert "card.remove();" in source
        assert folded_facts(source)["stop_payload"] == STOP_PAYLOAD

    def test_it_reaches_the_backend_through_the_debugger_and_not_a_socket(self):
        source = build_bootstrap(facts())
        assert folded_facts(source)["binding"] == STOP_BINDING
        assert "win[T.binding]" in source
        for forbidden in ("WebSocket", "fetch(", "XMLHttpRequest"):
            assert forbidden not in source

    def test_no_button_is_drawn_where_there_is_nothing_for_it_to_reach(self, tmp_path):
        """A button that cannot report a press is worse here than no button."""
        built = build_bootstrap(facts(urls=(_PANEL_THAT_THROWS,), globals_at=None, binding=""))
        answered = run_under_node(tmp_path, built)
        assert answered["cards"] == 1
        assert answered["buttons"] == []

    def test_a_press_sends_the_one_word_and_takes_the_card_away(self, tmp_path):
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_PANEL_THAT_THROWS,), globals_at=None)))
        assert answered["buttons"] == [STOP]
        assert STOP_NOTE in answered["drawn"][0]
        assert answered["pressed"] == {"told": [STOP_PAYLOAD], "cards": 0}


class TestTheCardNeverTakesTheMachineOver:
    def test_nothing_but_the_one_button_accepts_a_press(self):
        source = build_bootstrap(facts())
        card = source[source.index("const showLoadFailure") : source.index("mark.outcome =")]
        assert card.count('pointerEvents: "none"') == 1
        assert card.count('pointerEvents: "auto"') == 1
        assert card.index('pointerEvents: "none"') < card.index('pointerEvents: "auto"')

    def test_the_button_is_the_only_thing_that_accepts_one(self):
        source = build_bootstrap(facts())
        card = source[source.index("const showLoadFailure") : source.index("mark.outcome =")]
        assert card.count('el("button"') == 1


class TestTheCardIsBuiltFromNothingThatCanBeMissing:
    def test_it_imports_nothing_of_its_own(self):
        source = build_bootstrap(facts())
        card = source[source.index("const showLoadFailure") : source.index("mark.outcome =")]
        assert "import(" not in card
        assert "fetch(" not in card

    def test_it_uses_no_react_and_no_steam_globals(self):
        source = build_bootstrap(facts())
        for forbidden in ("SP_REACT", "SP_REACTDOM", "SP_JSX", "DFL", "React", "createRoot"):
            assert forbidden not in source

    def test_text_is_set_as_text_rather_than_parsed_as_markup(self):
        source = build_bootstrap(facts())
        assert "innerHTML" not in source
        assert "textContent" in source


class TestTheMarker:
    def test_the_source_claims_the_marker_before_it_loads_anything(self):
        source = build_bootstrap(facts())
        assert source.index("win[T.marker] =") < source.index("mark.outcome =")

    def test_a_context_that_already_carries_the_panel_is_left_alone(self):
        assert "if (found && found.kind !== T.refused_kind) {" in build_bootstrap(facts())

    def test_the_question_the_injector_asks_names_the_same_global(self):
        assert MARKER in marker_present_expression()
        assert marker_present_expression().startswith("typeof window[")


def node_or_skip() -> str:
    """Where node is, or skip — it is a mise-managed tool, not a dependency."""
    found = shutil.which("node")
    if found is None:  # pragma: no cover - node is a mise-managed tool
        pytest.skip("node is not on PATH")
    return found


class TestItIsValidJavaScript:
    def test_node_accepts_the_source_it_would_evaluate(self, tmp_path):
        """The one mechanical check available for a language this repo does not
        compile here: the expression is handed to a parser rather than read."""
        written = tmp_path / "bootstrap.js"
        written.write_text(build_bootstrap(facts()), encoding="utf-8")
        asked = [node_or_skip(), "--check", str(written)]
        finished = subprocess.run(asked, capture_output=True, text=True, check=False)
        assert finished.returncode == 0, finished.stderr


# The page the expression is evaluated against: a window with just enough
# document for the card, and two arrays the stub bundles below write their
# record into. ``__TENDER_EXPRESSION__`` is where the built source is spliced,
# which is the shape it arrives in on a device too — a string handed to an
# evaluator rather than a module anybody imports.
_STUB_PAGE = """
globalThis.__ran = [];
globalThis.__installs = [];

const element = (tag) => ({
  tag,
  style: {},
  textContent: "",
  children: [],
  appendChild(child) {
    this.children.push(child);
    return child;
  },
  addEventListener(_name, press) {
    this.press = press;
  },
  remove() {
    const { appended } = globalThis.window.document.body;
    appended.splice(appended.indexOf(this), 1);
  },
});
const textsOf = (node) => [node.textContent, ...node.children.flatMap(textsOf)].filter(Boolean);
const buttonsOf = (node) => [node, ...node.children.flatMap(buttonsOf)].filter((one) => one.tag === "button");
const told = [];

globalThis.window = {
  __TENDER_BINDING__: (word) => told.push(word),
  document: {
    createElement: element,
    body: {
      appended: [],
      appendChild(child) {
        this.appended.push(child);
        return child;
      },
    },
  },
};

__TENDER_EARLIER__;
const answer = await __TENDER_EXPRESSION__;
const { appended } = globalThis.window.document.body;
const buttons = appended.flatMap(buttonsOf);
const press = () => {
  for (const button of buttons) button.press();
  return { told, cards: appended.length };
};
console.log(
  JSON.stringify({
    answer,
    ran: globalThis.__ran,
    installs: globalThis.__installs.length,
    cards: appended.length,
    drawn: appended.map(textsOf),
    buttons: buttons.map((button) => button.textContent),
    owner: __TENDER_OWNER__,
    outcome: await __TENDER_OUTCOME__,
    pressed: press(),
  })
);
"""


def _module(js: str) -> str:
    """*js* as an address node will import — a whole module in one URL."""
    return "data:text/javascript," + quote(js, safe="")


def _globals_bundle(report: dict[str, Any] | None) -> str:
    """A stub of the globals bundle, recording that it ran.

    Where there is a *report* to give it leaves an installer answering it on the
    window, which is where the real bundle leaves one — so an install moved
    above the import that defines it finds nothing to call, exactly as it would
    on a device.
    """
    js = ['globalThis.__ran.push("globals");']
    if report is not None:
        js.append("globalThis.window." + GLOBALS_INSTALLER + " = async () => {")
        js.append("globalThis.__installs.push(1);")
        js.append("return " + json.dumps(report) + ";")
        js.append("};")
    return _module("".join(js))


_PANEL = _module('globalThis.__ran.push("panel");')

_NO_SCOPE = {"read": 0, "unreadFiles": [], "overran": False, "seconds": 0, "notImported": []}

_PANEL_ERROR = "the panel broke while evaluating"

_PANEL_THAT_THROWS = _module(f'globalThis.__ran.push("panel"); throw new Error({json.dumps(_PANEL_ERROR)});')

# The panel with a tripwire on it: an installer that must never be reached, so
# "nothing was installed" is a negative over something there was to call.
_PANEL_WITH_A_TRIPWIRE = _module(
    'globalThis.__ran.push("panel");'
    + "globalThis.window."
    + GLOBALS_INSTALLER
    + " = async () => { globalThis.__installs.push(1); return {}; };"
)


def installer_report(**installed: bool) -> dict[str, Any]:
    """A ``GlobalsReport`` — the shape the globals bundle's installer answers with."""
    return {
        "alreadyPresent": False,
        "source": "tender",
        "installed": dict(installed),
        "reactVersion": "18.3.1",
    }


def run_under_node(tmp_path, built: str, *, after: str = "") -> dict[str, Any]:
    """Evaluate *built* against the stub page, *after* another; answer what came back and what ran."""
    harness = tmp_path / "run-bootstrap.mjs"
    page = _STUB_PAGE.replace("__TENDER_OWNER__", marker_owner_expression())
    page = page.replace("__TENDER_OUTCOME__", f"({outcome_expression()})")
    page = page.replace("__TENDER_BINDING__", STOP_BINDING)
    page = page.replace("__TENDER_EARLIER__", f"await {after.strip()}" if after else "")
    harness.write_text(page.replace("__TENDER_EXPRESSION__", built), encoding="utf-8")
    finished = subprocess.run([node_or_skip(), str(harness)], capture_output=True, text=True, check=False)
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)


class TestItRunsUnderNode:
    """The expression evaluated for real, against a stub page and stub bundles.

    There is no Steam here and no ``@decky/ui``: the stubs stand in for a page
    with a document and for bundles that record having been imported. What that
    buys over reading the text is the ORDER — import, install, import — and the
    refusals, which are exercised rather than asserted about. The installer
    arrives on the window from the bundle that defines it, so every claim about
    when it is called rests on a module having run first.
    """

    def test_it_installs_the_globals_and_then_imports_the_panel(self, tmp_path):
        report = installer_report(SP_REACT=True, SP_REACTDOM=True, SP_JSX=True)
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_globals_bundle(report), _PANEL))))
        assert answered["answer"] == {"ok": True, "scopes": _NO_SCOPE}
        assert answered["ran"] == ["globals", "panel"]
        assert answered["installs"] == 1
        assert answered["cards"] == 0

    def test_a_missing_global_keeps_the_panel_out_and_names_it(self, tmp_path):
        report = installer_report(SP_REACT=True, SP_REACTDOM=True, SP_JSX=False)
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_globals_bundle(report), _PANEL))))
        assert answered["ran"] == ["globals"]
        assert answered["answer"]["ok"] is False
        reason = answered["answer"]["reason"]
        assert GLOBALS_MISSING in reason
        assert "SP_JSX" in reason
        assert "SP_REACT" not in reason
        assert MODULES_UNREAD not in reason
        assert TOKEN not in reason
        assert answered["cards"] == 1

    def test_a_bundle_that_left_no_installer_keeps_the_panel_out(self, tmp_path):
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_globals_bundle(None), _PANEL))))
        assert answered["ran"] == ["globals"]
        assert answered["answer"]["ok"] is False
        assert NO_INSTALLER in answered["answer"]["reason"]
        assert GLOBALS_INSTALLER in answered["answer"]["reason"]
        assert answered["installs"] == 0

    def test_a_report_naming_nothing_keeps_the_panel_out_and_claims_no_reading(self, tmp_path):
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_globals_bundle(installer_report()), _PANEL))))
        assert answered["ran"] == ["globals"]
        assert GLOBALS_UNREPORTED in answered["answer"]["reason"]

    def test_beside_decky_the_panel_is_imported_and_nothing_is_installed(self, tmp_path):
        """One address, no index naming it, and a tripwire nobody trips."""
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_PANEL_WITH_A_TRIPWIRE,), globals_at=None)))
        assert answered["answer"] == {"ok": True}
        assert answered["ran"] == ["panel"]
        assert answered["installs"] == 0

    def test_beside_a_decky_that_is_too_old_nothing_is_imported_and_the_card_says_what_to_do(self, tmp_path):
        built = build_bootstrap(facts(urls=(), globals_at=None, kind=REFUSED))
        carried = folded_facts(built)

        answered = run_under_node(tmp_path, built)

        assert answered["ran"] == []
        assert answered["cards"] == 1
        assert answered["answer"] == {"ok": False, "reason": DECKY_TOO_OLD_REFUSAL, "shown": True}
        assert answered["owner"] == {"instance": "this-backend", "version": "1.2.3", "kind": REFUSED}
        assert "Update Decky Loader" in carried["explanation"]
        assert "remove it" in carried["explanation"]
        assert "decky-loader/releases" in carried["updates"]

    @pytest.mark.parametrize("wording", UNREACHABLE_CARDS)
    @pytest.mark.parametrize("binding", [STOP_BINDING, ""], ids=["bound", "refused"])
    def test_a_panel_nobody_can_open_gets_its_card_with_a_button_that_only_closes_it(self, tmp_path, wording, binding):
        why = f"no entry, and {TOKEN} is not for the screen"
        panel = _module(f"export const unreachable = () => ({json.dumps({'wording': wording, 'reason': why})});")

        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(panel,), globals_at=None, binding=binding)))

        reason = "no entry, and <token> is not for the screen"
        assert answered["answer"] == {"ok": True, "unreachable": True, "reason": reason, "shown": True}
        assert tuple(answered["drawn"][0][:3]) == (*UNREACHABLE_CARDS[wording], reason)
        assert STOP_NOTE not in answered["drawn"][0]
        assert answered["buttons"] == [CLOSE]
        assert answered["pressed"] == {"told": [], "cards": 0}

    def test_the_cards_are_the_ones_the_panel_can_ask_for(self):
        written = (_FRONTEND_SRC / "index.tsx").read_text(encoding="utf-8")
        found = re.search(r"interface UnreachablePanel \{\s*readonly wording:([^;]+);", written)
        assert found is not None
        assert set(re.findall(r'"([^"]+)"', found.group(1))) == set(UNREACHABLE_CARDS)

    def test_a_panel_that_can_be_opened_says_nothing_and_gets_no_card(self, tmp_path):
        panel = _module("export const unreachable = () => null;")

        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(panel,), globals_at=None)))

        assert answered["answer"] == {"ok": True}
        assert answered["cards"] == 0

    def test_how_the_load_went_stays_on_the_marker(self, tmp_path):
        built = build_bootstrap(facts(urls=(_PANEL_THAT_THROWS,), globals_at=None))

        answered = run_under_node(tmp_path, built)

        assert answered["answer"]["ok"] is False
        assert answered["outcome"] == answered["answer"]

    def test_an_earlier_refusal_is_loaded_over_and_its_card_replaced(self, tmp_path):
        refusal = build_bootstrap(facts(urls=(), globals_at=None, kind=REFUSED, instance="earlier"))
        assert run_under_node(tmp_path, refusal)["cards"] == 1

        refused_again = build_bootstrap(facts(urls=(), globals_at=None, kind=REFUSED))
        assert run_under_node(tmp_path, refused_again, after=refusal)["cards"] == 1

        loaded = run_under_node(tmp_path, build_bootstrap(facts(urls=(_PANEL,), globals_at=None)), after=refusal)
        assert loaded["ran"] == ["panel"]
        assert loaded["cards"] == 0
        assert loaded["owner"]["instance"] == "this-backend"

    def test_an_earlier_load_is_never_loaded_over(self, tmp_path):
        earlier = build_bootstrap(facts(urls=(_PANEL_THAT_THROWS,), globals_at=None, instance="earlier"))

        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_PANEL,), globals_at=None)), after=earlier)

        assert answered["answer"] == {"ok": True, "already": True}
        assert answered["ran"] == ["panel"]
        assert answered["owner"]["instance"] == "earlier"


class TestWhoseMarkerItIs:
    """The marker names the backend process that loaded the panel, so a later one can tell."""

    @pytest.mark.parametrize(
        ("urls", "globals_at", "ran", "cause"),
        [
            (
                (_globals_bundle(installer_report(SP_REACT=True, SP_REACTDOM=True, SP_JSX=False)), _PANEL),
                0,
                ["globals"],
                GLOBALS_MISSING,
            ),
            ((_PANEL_THAT_THROWS,), None, ["panel"], _PANEL_ERROR),
        ],
        ids=["a-global-refused", "the-panel-threw"],
    )
    def test_a_load_that_failed_keeps_the_marker(self, tmp_path, urls, globals_at, ran, cause):
        """Only a JS-context rebuild takes a failed load's partial state away, so
        the marker stays: a later attachment must not evaluate into that context
        again, and a later backend must see a context that needs rebuilding."""
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=urls, globals_at=globals_at)))
        assert answered["ran"] == ran
        assert answered["answer"]["ok"] is False
        assert cause in answered["answer"]["reason"]
        assert answered["cards"] == 1
        assert answered["owner"] == {"instance": "this-backend", "version": "1.2.3", "kind": "standalone"}

    def test_the_panel_it_loads_is_marked_as_this_backends(self, tmp_path):
        report = installer_report(SP_REACT=True, SP_REACTDOM=True, SP_JSX=True)
        answered = run_under_node(tmp_path, build_bootstrap(facts(urls=(_globals_bundle(report), _PANEL))))
        assert answered["owner"] == {"instance": "this-backend", "version": "1.2.3", "kind": "standalone"}

    def test_it_is_written_with_the_marker_before_anything_is_loaded(self):
        source = build_bootstrap(facts())
        assert "T.instance" in source[source.index("win[T.marker] =") : source.index("const redact")]

    @pytest.mark.parametrize(
        ("planted", "owner"),
        [
            ("", None),
            (
                '{ instance: "earlier", version: "0.33.0", kind: "standalone" }',
                {"instance": "earlier", "version": "0.33.0", "kind": "standalone"},
            ),
            ('{ version: "0.33.0" }', {"instance": "", "version": "0.33.0", "kind": ""}),
            ("true", {"instance": "", "version": "", "kind": ""}),
            ("{ instance: 7, kind: 7 }", {"instance": "", "version": "", "kind": ""}),
        ],
        ids=["none", "named", "before-instances", "not-an-object", "not-a-string"],
    )
    def test_whose_marker_it_is_is_read_off_the_page(self, tmp_path, planted, owner):
        plant = f"globalThis.window.{MARKER} = {planted};" if planted else ""
        script = tmp_path / "owner.mjs"
        script.write_text(
            f"globalThis.window = {{}};\n{plant}\n"
            f"console.log(JSON.stringify({{ owner: {marker_owner_expression()} }}));",
            encoding="utf-8",
        )
        finished = subprocess.run([node_or_skip(), str(script)], capture_output=True, text=True, check=False)
        assert finished.returncode == 0, finished.stderr
        assert json.loads(finished.stdout)["owner"] == owner

    def test_an_answer_that_is_not_a_marker_reads_as_none(self):
        assert read_panel_marker(None) is None
        assert read_panel_marker("earlier") is None
        assert read_panel_marker({"instance": "earlier", "version": 3}) == PanelMarker(instance="earlier", version="")
