"""Tests for the launcher's request and the sentences a refused one is answered with (#2936)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from domain.emulator_choice import CHOOSE, NO_ENTRY
from domain.emulator_commands import NOT_INSTALLED
from domain.start_command import ENTRY_UNKNOWN, SOURCE_STARTS_NO_GAMES
from domain.start_request import (
    NOT_DOWNLOADED,
    SOURCE_NAMES,
    SOURCE_OFF_SENTENCES,
    UNKNOWN_GAME,
    StartRequest,
    source_off_sentence,
    start_refusal_sentence,
    start_request,
)

_PANEL = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils"


class TestTheRequestsName:
    def test_it_names_the_shortcut_and_the_second_it_was_asked_in(self):
        assert start_request("2981234567.12.1700000000") == StartRequest(
            name="2981234567.12.1700000000", app_id=2981234567, asked_at=1700000000
        )

    @pytest.mark.parametrize(
        "name", ["42", "42.1", ".42.1.2", "42.1.2.command", "bell", "42.1.2\n", "../1.2.3", "x.1.2", "٤.1.2"]
    )
    def test_any_other_name_is_no_request(self, name):
        assert start_request(name) is None


class TestTheSentences:
    @pytest.mark.parametrize(
        ("start", "sentence"),
        [
            ({"state": NO_ENTRY, "reason": None, "entry": None}, "No emulator starts this game."),
            (
                {"state": CHOOSE, "reason": None, "entry": "mGBA"},
                "No emulator is the default, because whether mGBA is installed could not be established.",
            ),
            (
                {"state": "cannot_start", "reason": NOT_INSTALLED, "entry": "PCSX2"},
                "PCSX2 is not installed, so this game cannot start.",
            ),
            (
                {
                    "state": "cannot_start",
                    "reason": SOURCE_STARTS_NO_GAMES,
                    "entry": "PCSX2",
                    "source": "bare_retroarch_flatpak",
                },
                "Tender cannot start games through RetroArch (Flatpak) yet.",
            ),
            (
                {"state": "cannot_start", "reason": "frontend_build_unread", "entry": "mGBA"},
                "Tender cannot start mGBA yet.",
            ),
            (
                {"state": "cannot_start", "reason": ENTRY_UNKNOWN, "entry": "mGBA"},
                "Your choice 'mGBA' no longer exists in its emulator source.",
            ),
        ],
    )
    def test_a_start_that_is_refused_says_why(self, start, sentence):
        assert start_refusal_sentence(start) == sentence

    def test_a_switched_off_source_is_named_and_where_to_switch_it(self):
        assert source_off_sentence("retrodeck") == (
            "RetroDECK is switched off in Settings › Emulator sources, "
            "and Tender can only start games through RetroDECK yet."
        )

    def test_a_source_without_a_name_of_its_own_is_named_as_it_is(self):
        assert source_off_sentence("other") == "other is switched off in Settings › Emulator sources."


def _read(module: str) -> str:
    return (_PANEL / module).read_text(encoding="utf-8")


def _map_in(module: str, name: str) -> dict[str, str]:
    block = re.search(
        rf"const {name}: ReadonlyMap<string, string> = new Map\(\[\n(.*?)\n\]\);", _read(module), re.DOTALL
    )
    assert block is not None
    return dict(re.findall(r'\[\s*"([^"]+)",\s*"([^"]+)",?\s*\]', block[1]))


def _refused(state: str, reason: str | None = None, source: str | None = None) -> str:
    """The sentence as the panel's source spells it: the names it fills in stand as its placeholders."""
    return start_refusal_sentence({"state": state, "reason": reason, "entry": "${entry}", "source": source})


class TestThePanelSaysTheSame:
    def test_the_sources_have_the_same_names(self):
        assert _map_in("emulatorSourceWording.ts", "SOURCE_NAMES") == SOURCE_NAMES

    def test_a_switched_off_source_reads_the_same(self):
        assert _map_in("emulatorSourceWording.ts", "STARTING_SOURCE_OFF_SENTENCES") == SOURCE_OFF_SENTENCES
        assert f"`{source_off_sentence('${sourceName(kind)}')}`" in _read("emulatorSourceWording.ts")

    @pytest.mark.parametrize(
        ("module", "written"),
        [
            ("launchOptionsReconcile.ts", f'"{UNKNOWN_GAME}"'),
            ("launchInterceptor.ts", f'"{NOT_DOWNLOADED}"'),
            ("emulatorStart.ts", f'"{_refused(NO_ENTRY)}"'),
            ("emulatorStart.ts", f"`{_refused('cannot_start', ENTRY_UNKNOWN)}`"),
            ("emulatorStart.ts", f"`{_refused('cannot_start', NOT_INSTALLED).replace('this game', '${subject}')}"),
            (
                "emulatorSourceWording.ts",
                f"`{_refused('cannot_start', SOURCE_STARTS_NO_GAMES, '${sourceName(kind)}')}`",
            ),
        ],
    )
    def test_a_sentence_both_have_reads_the_same(self, module, written):
        assert written in _read(module)

    @pytest.mark.parametrize(
        "shorter", [_refused(CHOOSE), _refused("cannot_start", "frontend_build_unread")], ids=["choose", "command"]
    )
    def test_a_shorter_one_is_how_the_panels_begins(self, shorter):
        assert f"`{shorter.removesuffix('.')}" in _read("emulatorStart.ts")
