"""A start the shortcut launcher asks for itself, and what the player reads where it is refused (#2936).

The launcher shows the sentence in a small window, with no panel there to word
the refusal, so the few sentences are the backend's own here. Where the panel
has a sentence for the same refusal, this one says the same words
(``frontend/src/utils/emulatorStart.ts``, ``emulatorSourceWording.ts``).

Pure compute — no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.emulator_choice import CHOOSE, NO_ENTRY
from domain.emulator_commands import NOT_INSTALLED
from domain.start_command import SOURCE_STARTS_NO_GAMES

if TYPE_CHECKING:
    from collections.abc import Mapping

COULD_NOT_START = "Tender couldn't start the game. The reason is in Tender's log."
NOT_DOWNLOADED = "ROM not downloaded. Download it from its game page first."
PRESS_PLAY_AGAIN = "Couldn't start the game this time. Press Play again."
UNKNOWN_GAME = "Couldn't start the game: Tender has no game for this shortcut."

_SOURCE_NAMES = {
    "retrodeck": "RetroDECK",
    "emudeck": "EmuDeck",
    "bare_retroarch_flatpak": "RetroArch (Flatpak)",
    "bare_retroarch_native": "RetroArch (native)",
}

# ``<appId>.<launcher's pid>.<epoch second>``, as ``bin/tender-rom-launcher`` names a request.
_REQUEST_NAME = re.compile(r"([0-9]+)\.[0-9]+\.[0-9]+", re.ASCII)


@dataclass(frozen=True, slots=True)
class StartRequest:
    """One launcher's request: the name it asked under, unique to that launcher, and the shortcut it stands for."""

    name: str
    app_id: int


def start_request(name: str) -> StartRequest | None:
    """The request a launcher makes under *name*, or ``None`` where *name* is none a launcher gives."""
    match = _REQUEST_NAME.fullmatch(name)
    return StartRequest(name=name, app_id=int(match[1])) if match is not None else None


def source_off_sentence(kind: str) -> str:
    """Why nothing starts while the source of *kind*, which would start the game, is switched off."""
    return f"{_source_name(kind)} is switched off in Settings › Emulator sources."


def start_refusal_sentence(start: Mapping[str, Any]) -> str:
    """Why a game whose ``start`` (:func:`domain.emulator_choice.start_payload`) refuses it cannot start.

    A command the resolver does not complete reads the same whatever its
    reason: the reasons' own words are the panel's.
    """
    if start["state"] == NO_ENTRY:
        return "No emulator starts this game."
    entry = start["entry"] or "The emulator"
    if start["state"] == CHOOSE:
        return f"No emulator is the default, because whether {entry} is installed could not be established."
    if start["reason"] == NOT_INSTALLED:
        return f"{entry} is not installed, so this game cannot start."
    if start["reason"] == SOURCE_STARTS_NO_GAMES:
        return f"Tender cannot start games through {_source_name(start.get('source') or '')} yet."
    return f"Tender cannot start {entry} yet."


def _source_name(kind: str) -> str:
    return _SOURCE_NAMES.get(kind, kind)
