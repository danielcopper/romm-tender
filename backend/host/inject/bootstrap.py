"""The source evaluated into Steam: load the panel, or say why it did not.

Contract: the one expression the injector hands to ``Runtime.evaluate``, built
from facts the backend knows and the page does not. It talks to nothing; it is a
string.

**The load-failure card is written here rather than in the frontend, and it is
not a component.** It may not be built out of anything the panel needs: not
React — the card's own subject is that Steam's React globals may be missing —
and not a second file fetched at the moment of failure, because a fetch is one of
the things that can have failed. What is left is nodes built by hand in the
expression that is already running. ``frontend/src/boot/StartupFailurePanel.tsx`` is its near
relative and answers a DIFFERENT question, which is why it is not called a
fallback page here (GLOSSARY.md → Load-failure card): that one is a React
component rendered inside a panel that DID mount, when a search into Steam's own
interface came back empty.

**The globals installer is called between importing the bundle that defines it
and importing the panel, and the panel is not imported unless the report says
every global it names is installed.** Evaluating that bundle only DEFINES the
installer and leaves it on the window; it installs nothing until it is called.
Why the refusal sits here rather than at the panel:
``docs/architecture/loading-the-panel.md``.

**It never takes the machine over.** Whether Steam's controller focus can reach
a node appended to its document from outside its own React tree is not
established here, and the card is built so that the answer does not matter: it is
drawn with ``pointer-events: none`` everywhere except its one button, so every
control underneath it stays reachable whatever happens to that button. A fixed
overlay that swallowed input would be worse than the fault it reports.

**The button that stops the loading reaches this process through a debugger
binding**, which is why it can act at all: the card holds no token, opens no
socket, and this backend grows no route for it. Whether it is drawn is the
injector's answer — it installs the binding before this source is evaluated and
says so in the facts — because a button that cannot report a press is worse here
than no button.

**The token is in the addresses, and in one field beside them.** It has to be in
the addresses — the panel reads the port and the token off the URL it was
imported from (``frontend/src/api/host.ts`` hands ``import.meta.url`` to
``hostSocket.ts``'s ``addressFromBundleUrl``) — and it is carried a second time
as a field of the same facts object, because the redaction below matches on the
token itself rather than on a pattern. Both live and die with the expression.
Where it is NOT: not on the marker left on the window, not on the card, and not
in what comes back to the backend.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from host.inject.bundles import REFUSED
from host.inject.module_scopes import ATTEMPTS_PER_MODULE, BUDGET_SECONDS, DESK, DESK_SOURCE

if TYPE_CHECKING:
    from collections.abc import Mapping

# The global that says this context already has the panel. Measured: a JS-context
# rebuild wipes it and everything short of one leaves it standing, which is
# exactly the question the injector puts to it.
MARKER = "__tender_panel__"

# The function the debugger installs on the page so one press on the card can
# reach this process, and the word that press sends. A binding is the whole of
# the card's way back: the page holds no token, opens no socket of its own, and
# this backend adds no route for it.
STOP_BINDING = "__tender_stop_loading__"
STOP_PAYLOAD = "stop"

# The window property the React bootstrap leaves its installer on
# (``frontend/src/boot/steamGlobals.ts``), and the name the source below calls it
# by. Spelled in two languages, with nothing but
# ``tests/host/inject/test_bootstrap.py`` holding the two against each other.
GLOBALS_INSTALLER = "__TENDER_INSTALL_GLOBALS"

_FACTS_PLACEHOLDER = "__TENDER_FACTS__"
_DESK_PLACEHOLDER = "__TENDER_SCOPE_DESK__"

# Everything the evaluated source needs arrives as ONE JSON object, so the
# template below has a single substitution made per injection and no string of
# ours is ever spliced into JavaScript syntax.
_SOURCE = """
(() => {
  const T = __TENDER_FACTS__;
  const win = window;
  const found = win[T.marker];
  if (found && found.kind !== T.refused_kind) {
    return Promise.resolve({ ok: true, already: true });
  }
  if (found && found.card) {
    found.card.remove();
  }
  win[T.marker] = { version: T.version, kind: T.kind, instance: T.instance };
  const mark = win[T.marker];

  const redact = (value) => {
    const text = String(value);
    return T.token ? text.split(T.token).join("<token>") : text;
  };

__TENDER_SCOPE_DESK__
  const desk = T.globals_at === null ? null : openTheDesk(T.scope_attempts, T.scope_budget_ms);
  if (desk) {
    win[T.scopes] = desk;
  }
  const closeTheDesk = () => {
    if (desk) {
      desk.close();
      delete win[T.scopes];
    }
  };

  let notImported = [];
  const installTheGlobals = async () => {
    const install = win[T.installer];
    if (typeof install !== "function") {
      throw new Error(`${T.no_installer} ${T.installer}`);
    }
    const report = await install(desk.resolve, desk.unread).finally(closeTheDesk);
    notImported = (report && report.notImported) || [];
    const installed = (report && report.installed) || {};
    const names = Object.keys(installed);
    if (names.length === 0) {
      throw new Error(T.globals_unreported);
    }
    const missing = names.filter((name) => !installed[name]);
    if (missing.length > 0) {
      const unread = desk.unread().length > 0 ? ` ${T.modules_unread}` : "";
      throw new Error(`${T.globals_missing} ${missing.join(", ")}.${unread}`);
    }
  };

  const loadAll = async () => {
    if (T.refusal) {
      throw T.refusal;
    }
    let panel;
    for (let i = 0; i < T.urls.length; i += 1) {
      panel = await import(T.urls[i]);
      if (i === T.globals_at) {
        await installTheGlobals();
      }
    }
    return panel.unreachable?.();
  };

  const el = (tag, style, text) => {
    const node = win.document.createElement(tag);
    Object.assign(node.style, style);
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  };

  const row = (label, value) => {
    const line = el("div", { display: "flex", gap: "8px", margin: "2px 0" });
    line.appendChild(el("span", { opacity: "0.7", minWidth: "96px" }, label));
    line.appendChild(el("span", { fontFamily: "monospace", wordBreak: "break-all" }, value));
    return line;
  };

  const showLoadFailure = (title, explanation, reason, stops) => {
    const card = el("div", {
      position: "fixed",
      left: "16px",
      bottom: "16px",
      zIndex: "2147483000",
      maxWidth: "620px",
      maxHeight: "60vh",
      overflow: "auto",
      padding: "16px 18px",
      borderRadius: "8px",
      border: "1px solid rgba(255, 255, 255, 0.18)",
      background: "rgba(16, 19, 24, 0.96)",
      color: "#e6e8eb",
      font: "14px/1.45 system-ui, sans-serif",
      pointerEvents: "none"
    });
    card.appendChild(el("div", { fontSize: "16px", fontWeight: "600", marginBottom: "8px" }, title));
    card.appendChild(el("p", { margin: "0 0 10px" }, explanation));
    card.appendChild(el("div", {
      margin: "0 0 10px",
      padding: "8px",
      fontFamily: "monospace",
      fontSize: "12px",
      wordBreak: "break-all",
      background: "rgba(0, 0, 0, 0.35)",
      borderRadius: "4px"
    }, reason));
    const facts = el("div", { fontSize: "12px", margin: "0 0 10px" });
    facts.appendChild(row("Tender", T.version));
    facts.appendChild(row("Steam build", T.steam_build));
    facts.appendChild(row("Log", T.log_path));
    card.appendChild(facts);
    card.appendChild(el("p", { margin: "0 0 10px", fontSize: "12px", opacity: "0.75" }, T.updates));
    if (T.binding || !stops) {
      const button = el("button", {
        pointerEvents: "auto",
        padding: "6px 14px",
        fontSize: "13px",
        color: "inherit",
        background: "rgba(255, 255, 255, 0.12)",
        border: "1px solid rgba(255, 255, 255, 0.24)",
        borderRadius: "4px",
        cursor: "pointer"
      }, stops ? T.stop : T.close);
      button.addEventListener("click", () => {
        const ask = win[T.binding];
        if (stops && typeof ask === "function") {
          ask(T.stop_payload);
        }
        card.remove();
      });
      card.appendChild(button);
    }
    if (T.binding && stops) {
      card.appendChild(el("p", { margin: "8px 0 0", fontSize: "12px", opacity: "0.75" }, T.stop_note));
    }
    win.document.body.appendChild(card);
    mark.card = card;
  };

  const drawn = (title, explanation, reason, stops) => {
    try {
      showLoadFailure(title, explanation, reason, stops);
      return { reason: reason, shown: true };
    } catch (drawing) {
      return { reason: reason, shown: false, drawing: redact(drawing) };
    }
  };

  mark.outcome = loadAll().finally(closeTheDesk).then(
    (unreachable) => unreachable
      ? {
          ok: true,
          unreachable: true,
          ...drawn(...T.unreachable_cards[unreachable.wording], redact(unreachable.reason), false)
        }
      : { ok: true },
    (error) => ({ ok: false, ...drawn(T.title, T.explanation, redact((error && error.stack) || error), true) })
  ).then((told) => (desk ? { ...told, scopes: { ...desk.ledger(), notImported } } : told));
  return mark.outcome;
})()
""".replace(_DESK_PLACEHOLDER, DESK_SOURCE)


@dataclass(frozen=True)
class BootstrapFacts:
    """Everything the evaluated source is told, and the whole of it.

    The wording lives here rather than in the JavaScript so that the sentences a
    user reads are in the language the rest of this backend is written in, and
    so a test can assert them without parsing a script.
    """

    marker: str
    instance: str
    kind: str
    version: str
    steam_build: str
    log_path: str
    urls: tuple[str, ...]
    globals_at: int | None
    installer: str
    token: str
    binding: str
    stop_payload: str
    title: str
    explanation: str
    updates: str
    stop: str
    stop_note: str
    close: str
    globals_missing: str
    globals_unreported: str
    modules_unread: str
    no_installer: str
    unreachable_cards: Mapping[str, tuple[str, str]]
    refused_kind: str
    refusal: str
    scopes: str
    scope_attempts: int
    scope_budget_ms: int


TITLE = "Tender could not load its panel"
EXPLANATION = (
    "Steam is unaffected and nothing in your library has been changed. Tender did not start at all, "
    "rather than starting half-way, and it will try again when Steam's interface reloads."
)
# Printed rather than offered as a button: docs/architecture/loading-the-panel.md,
# "Checking for an update is text rather than a button".
UPDATES_AT = "Releases are listed at github.com/danielcopper/romm-tender/releases"
# One button rather than two, and a Dismiss beside it is the road not taken:
# the card blocks nothing already (it accepts a press nowhere but here), so
# "off my screen" is a weak need, and a second button whose effect is "gone
# until the next rebuild draws it again" is the ambiguous one on the page whose
# whole job is to be unambiguous. What this button costs is answered the way the
# crash state answers it — by starting the backend again.
STOP = "Stop trying until Tender restarts"
# "Restart" is the one word on this card a reader can get wrong, so the card
# spells out which program it means. It is the same way back the crash state
# has, for the same reason: the way out of a state Steam is in cannot be inside
# Steam.
STOP_NOTE = "That is Tender's own backend process. The panel is loaded again the next time it starts."
# The names are not spelled here: they come back in the installer's own report,
# so this backend states no list it would have to keep in step with the frontend.
GLOBALS_MISSING = "The panel was not loaded: the globals it renders through could not all be installed. Missing:"
# Thrown on its own rather than folded into the sentence above, because an
# answer naming nothing names no missing global either — and an answer this
# unreadable is no evidence about Steam, so it claims none.
GLOBALS_UNREPORTED = "The panel was not loaded: the installer answered without saying what it installed."
MODULES_UNREAD = (
    "Some of Steam's modules could not be read during this load; restarting Steam is the first thing to try."
)
# The globals bundle was imported and left nothing to call. A panel imported
# after it would throw on its first read of a global — the fault this path
# exists to report rather than reproduce.
NO_INSTALLER = "The panel was not loaded: the globals bundle left no installer on the window under the name"

UNREACHABLE_CARDS = {
    "missing": (
        "Tender is running, but its panel cannot be opened",
        "Tender could not add its entry to Steam's Quick Access menu, nor show a notification about it. "
        "Steam is unaffected and nothing in your library has been changed.",
    ),
    "may-be-missing": (
        "Tender is running, but may be missing from the Quick Access menu",
        "Tender could not add its entry everywhere Steam draws that menu, nor show a notification about it. "
        "Steam is unaffected and nothing in your library has been changed.",
    ),
    "did-not-start": (
        "Tender did not start",
        "Parts of Steam that Tender needs were not found. Its section on a game's page, the check before a game "
        "starts and the save sync around a game are not running. "
        "Steam is unaffected and nothing in your library has been changed.",
    ),
}
CLOSE = "Close"

DECKY_TOO_OLD_TITLE = "Tender did not load: Decky Loader is too old"
DECKY_TOO_OLD_EXPLANATION = (
    "Update Decky Loader to version 4 or newer, or remove it — Tender does not need it. Then restart Steam. "
    "Steam is unaffected and nothing in your library has been changed."
)
DECKY_TOO_OLD_REFUSAL = (
    "The Decky Loader running on this machine cannot read this version of Steam, and Tender's panel cannot run "
    "beside it."
)
DECKY_RELEASES_AT = "Decky Loader's releases are listed at github.com/SteamDeckHomebrew/decky-loader/releases"


def build_facts(
    *,
    instance: str,
    kind: str,
    version: str,
    steam_build: str,
    log_path: str,
    urls: tuple[str, ...],
    globals_at: int | None,
    token: str,
    binding: str = "",
) -> BootstrapFacts:
    """Assemble what the evaluated source is given.

    *instance* names the backend process doing the loading, and is what the
    marker carries so a later process can tell a panel it loaded from one an
    earlier process left behind. It is not the token and authorises nothing.

    *globals_at* is which of *urls* leaves the globals installer on the window,
    as ``bundles.BundleChoice`` answers it, or ``None`` where the choice carries
    no such bundle and nothing is installed.

    *binding* is the name of the callback the debugger installed, or the empty
    string when it could not be installed. The card draws the button that stops
    the loading only when there is something for it to reach: a button that
    cannot report a press is worse on this card than no button, because this is
    the page a user reads when nothing else worked.

    A *kind* of ``bundles.REFUSED`` has the source load nothing and draw the
    card saying so.
    """
    decky_too_old = kind == REFUSED
    return BootstrapFacts(
        marker=MARKER,
        instance=instance,
        kind=kind,
        version=version,
        steam_build=steam_build or "unknown",
        log_path=log_path,
        urls=urls,
        globals_at=globals_at,
        installer=GLOBALS_INSTALLER,
        token=token,
        binding=binding,
        stop_payload=STOP_PAYLOAD,
        title=DECKY_TOO_OLD_TITLE if decky_too_old else TITLE,
        explanation=DECKY_TOO_OLD_EXPLANATION if decky_too_old else EXPLANATION,
        updates=DECKY_RELEASES_AT if decky_too_old else UPDATES_AT,
        stop=STOP,
        stop_note=STOP_NOTE,
        close=CLOSE,
        globals_missing=GLOBALS_MISSING,
        globals_unreported=GLOBALS_UNREPORTED,
        modules_unread=MODULES_UNREAD,
        no_installer=NO_INSTALLER,
        unreachable_cards=UNREACHABLE_CARDS,
        refused_kind=REFUSED,
        refusal=DECKY_TOO_OLD_REFUSAL if decky_too_old else "",
        scopes=DESK,
        scope_attempts=ATTEMPTS_PER_MODULE,
        scope_budget_ms=int(BUDGET_SECONDS * 1000),
    )


def build_bootstrap(facts: BootstrapFacts) -> str:
    """The expression to evaluate, with *facts* folded in as one JSON object."""
    return _SOURCE.replace(_FACTS_PLACEHOLDER, json.dumps(asdict(facts)))


def marker_present_expression(marker: str = MARKER) -> str:
    """An expression answering whether this context already carries the panel."""
    return f'typeof window[{json.dumps(marker)}] !== "undefined"'


@dataclass(frozen=True)
class PanelMarker:
    """What a context's marker says about the panel it carries.

    ``instance`` is empty for a marker written before markers carried one,
    which is a panel no running backend can have loaded either.
    """

    instance: str
    version: str
    kind: str = ""

    @property
    def is_a_refusal(self) -> bool:
        """Does it stand for a context nothing was loaded into?"""
        return self.kind == REFUSED


def marker_owner_expression(marker: str = MARKER) -> str:
    """An expression answering who loaded the panel on this context, or ``null``."""
    return (
        "(() => {"
        f" const found = window[{json.dumps(marker)}];"
        ' if (typeof found === "undefined") { return null; }'
        ' const text = (value) => (typeof value === "string" ? value : "");'
        " return found ? { instance: text(found.instance), version: text(found.version), kind: text(found.kind) }"
        ' : { instance: "", version: "", kind: "" };'
        " })()"
    )


def outcome_expression(marker: str = MARKER) -> str:
    """An expression answering, once it is settled, how the load behind this context's marker went."""
    return f"window[{json.dumps(marker)}]?.outcome ?? null"


def read_panel_marker(value: object) -> PanelMarker | None:
    """Read what :func:`marker_owner_expression` answered; ``None`` is no marker."""
    if not isinstance(value, dict):
        return None
    instance, version, kind = value.get("instance"), value.get("version"), value.get("kind")
    return PanelMarker(
        instance=instance if isinstance(instance, str) else "",
        version=version if isinstance(version, str) else "",
        kind=kind if isinstance(kind, str) else "",
    )
