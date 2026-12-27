"""Tests for the launcher's request and the sentences a refused one is answered with (#2936)."""

from __future__ import annotations

import pytest

from domain.emulator_choice import CHOOSE, NO_ENTRY
from domain.emulator_commands import NOT_INSTALLED
from domain.start_command import SOURCE_STARTS_NO_GAMES
from domain.start_request import StartRequest, source_off_sentence, start_refusal_sentence, start_request


class TestTheRequestsName:
    def test_it_names_the_shortcut(self):
        assert start_request("2981234567.12.1700000000") == StartRequest("2981234567.12.1700000000", 2981234567)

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
        ],
    )
    def test_a_start_that_is_refused_says_why(self, start, sentence):
        assert start_refusal_sentence(start) == sentence

    def test_a_switched_off_source_is_named_and_where_to_switch_it(self):
        assert source_off_sentence("retrodeck") == "RetroDECK is switched off in Settings › Emulator sources."

    def test_a_source_without_a_name_of_its_own_is_named_as_it_is(self):
        assert source_off_sentence("other") == "other is switched off in Settings › Emulator sources."
