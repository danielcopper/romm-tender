"""Which files are loaded into Steam, and what has to be true before they are.

Contract: the SELECTION — the file names, the order, and the condition each
choice waits on. Nothing here fetches or evaluates anything; it decides what the
bootstrap will be built around.

Alone — the normal case — Tender installs Steam's React globals itself and loads
the panel that carries its own copy of ``@decky/ui``. Beside Decky Loader, the
loader has already installed those globals and already holds a loaded copy of the
package, so the panel that shares them is loaded and nothing is installed at all.
Beside a Decky Loader too old for the Steam client Tender runs in, nothing is
loaded.

**The rule this module exists to make unreachable**: ``globals.js`` and
``index.js`` are never loaded where Decky Loader is running
(``docs/architecture/frontend-bundles.md``, "Two panel bundles"). The choice is
therefore taken from the machine (``machine.decky_loader_is_serving``) and never
from the window.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from host.inject.machine import DeckyAge

# What the frontend build produces; ``docs/architecture/frontend-bundles.md``
# owns what each one is.
GLOBALS_BUNDLE = "globals.js"
STANDALONE_PANEL = "index.js"
COEXISTENCE_PANEL = "index-coexistence.js"

STANDALONE = "standalone"
COEXISTENCE = "coexistence"

REFUSED = "refused"

# Steam's own word for having started, asked of its boot object: the first name,
# or the second on a client without it. Before it, modules the panel searches may
# not have been evaluated.
_STEAM_READY = "(window.App?.BFinishedInitBeforeLogin?.() ?? window.App?.BFinishedInitStageOne?.() ?? false) === true"

# Decky's copy of ``@decky/ui``, read by the coexistence bundle while it
# evaluates, with the modules it has resolved: ``DFL`` without them is the
# package's version 4, which this client cannot be searched with. Waiting for it
# is not a reading of whether Decky is there — the machine has already answered
# that — it is waiting for something known to be coming.
_DECKY_UI_READY = 'Boolean(window["DFL"]?.moduleScopes)'


@dataclass(frozen=True)
class BundleChoice:
    """One decision about what to load, with the reason it was taken.

    ``ready_when`` holds one expression per condition, each answering a boolean.
    """

    files: tuple[str, ...]
    kind: str
    because: str
    ready_when: tuple[str, ...]

    @property
    def globals_at(self) -> int | None:
        """Where in :attr:`files` the bundle that installs the globals sits.

        The bootstrap calls that bundle's installer after importing it and
        before importing the panel, so WHICH of the files it is is answered
        where the files are chosen rather than counted out by the evaluated
        source — which would be reading "the first of two" off an order it does
        not own. ``None`` where the choice carries no such bundle, and then
        nothing is installed at all.
        """
        return self.files.index(GLOBALS_BUNDLE) if GLOBALS_BUNDLE in self.files else None


def choose_bundles(decky: DeckyAge | None) -> BundleChoice:
    """Pick the bundles to load beside a Decky Loader of age *decky*, or alone where it is ``None``."""
    if decky is DeckyAge.TOO_OLD:
        return BundleChoice(
            files=(),
            kind=REFUSED,
            because="the Decky Loader that is serving is too old for this Steam client to run Tender beside",
            ready_when=(_STEAM_READY,),
        )
    if decky is not None:
        return BundleChoice(
            files=(COEXISTENCE_PANEL,),
            kind=COEXISTENCE,
            because="Decky Loader is serving, so the panel takes @decky/ui and the React globals it installed",
            ready_when=(_STEAM_READY, _DECKY_UI_READY),
        )
    return BundleChoice(
        files=(GLOBALS_BUNDLE, STANDALONE_PANEL),
        kind=STANDALONE,
        because="nothing else is loading into Steam, so Tender installs the React globals itself",
        ready_when=(_STEAM_READY,),
    )


def bundle_digest(static_root: str, files: tuple[str, ...]) -> str:
    """A digest over the files *files* names under *static_root*.

    One of the three things whose change lets the crash watchdog start trying
    again, so it has to change when the panel changes and not otherwise. A file
    that is not there is folded in by name rather than skipped: its arrival is
    a change, and a digest that ignored it would read the same before and after.
    """
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode("utf-8"))
        try:
            with open(os.path.join(static_root, name), "rb") as handle:
                digest.update(handle.read())
        except OSError:
            digest.update(b"\0absent")
    return digest.hexdigest()
