"""Which bundles are loaded, and the one pairing that must never occur."""

from __future__ import annotations

import json
import subprocess

import pytest

from host.inject.bundles import (
    COEXISTENCE,
    COEXISTENCE_PANEL,
    GLOBALS_BUNDLE,
    REFUSED,
    STANDALONE,
    STANDALONE_PANEL,
    bundle_digest,
    choose_bundles,
)
from tests.host.inject.test_bootstrap import node_or_skip


class TestAloneOnTheMachine:
    def test_it_installs_the_react_globals_before_the_panel(self):
        choice = choose_bundles(decky_is_serving=False)
        assert choice.files == (GLOBALS_BUNDLE, STANDALONE_PANEL)
        assert choice.kind == STANDALONE

    def test_it_waits_only_for_steam_to_have_started(self):
        choice = choose_bundles(decky_is_serving=False)
        assert "BFinishedInit" in choice.ready_when
        assert "DFL" not in choice.ready_when

    def test_it_says_which_of_the_files_carries_the_installer(self):
        """Read off the files rather than counted out by the evaluated source."""
        choice = choose_bundles(decky_is_serving=False)
        assert choice.globals_at is not None
        assert choice.files[choice.globals_at] == GLOBALS_BUNDLE


class TestBesideDeckyLoader:
    def test_globals_are_never_loaded_where_decky_is_serving(self):
        assert GLOBALS_BUNDLE not in choose_bundles(decky_is_serving=True).files

    def test_it_loads_the_panel_that_shares_deckys_copy(self):
        choice = choose_bundles(decky_is_serving=True)
        assert choice.files == (COEXISTENCE_PANEL,)
        assert choice.kind == COEXISTENCE

    def test_the_standalone_panel_is_never_loaded_beside_decky_either(self):
        assert STANDALONE_PANEL not in choose_bundles(decky_is_serving=True).files

    def test_there_is_nothing_to_install_and_the_choice_says_so(self):
        """Decky's loader installed them; this choice may install nothing."""
        assert choose_bundles(decky_is_serving=True).globals_at is None

    def test_it_waits_for_deckys_copy_as_well_as_for_steam(self):
        choice = choose_bundles(decky_is_serving=True)
        assert "BFinishedInit" in choice.ready_when
        assert "DFL" in choice.ready_when

    def test_each_choice_carries_the_reason_it_was_taken(self):
        assert "Decky" in choose_bundles(decky_is_serving=True).because
        assert choose_bundles(decky_is_serving=False).because


class TestBesideADeckyLoaderThatIsTooOld:
    def test_nothing_is_loaded_and_only_steam_is_waited_for(self):
        choice = choose_bundles(decky_is_serving=True, decky_is_too_old=True)
        assert choice.files == ()
        assert choice.kind == REFUSED
        assert choice.globals_at is None
        assert "DFL" not in choice.ready_when

    def test_an_age_without_a_decky_that_serves_refuses_nothing(self):
        assert choose_bundles(decky_is_serving=False, decky_is_too_old=True).kind == STANDALONE


_OLDER_DECKY_UI = "DFL: { findModule: () => undefined }"
_DECKY_UI = "DFL: { moduleScopes: new Map() }"


class TestWhatReadyMeans:
    """The conditions evaluated for real, on windows without ``webpackChunksteamui``."""

    @pytest.mark.parametrize(
        ("beside_decky", "window", "ready"),
        [
            (False, "{}", False),
            (False, "{ webpackChunksteamui: [] }", False),
            (False, "{ App: {} }", False),
            (False, "{ App: { BFinishedInitBeforeLogin: () => false } }", False),
            (False, "{ App: { BFinishedInitBeforeLogin: () => true } }", True),
            (False, "{ App: { BFinishedInitStageOne: () => true } }", True),
            (False, "{ App: { BFinishedInitBeforeLogin: () => false, BFinishedInitStageOne: () => true } }", False),
            (True, "{ App: { BFinishedInitBeforeLogin: () => true } }", False),
            (True, "{ App: { BFinishedInitBeforeLogin: () => true }, " + _OLDER_DECKY_UI + " }", False),
            (True, "{ App: { BFinishedInitBeforeLogin: () => true }, " + _DECKY_UI + " }", True),
            (True, "{ App: { BFinishedInitBeforeLogin: () => false }, " + _DECKY_UI + " }", False),
        ],
    )
    def test_it_is_steams_word_and_beside_decky_deckys_modules_too(self, beside_decky, window, ready):
        expression = choose_bundles(decky_is_serving=beside_decky).ready_when
        script = f"const window = {window}; console.log(JSON.stringify({expression}))"
        finished = subprocess.run([node_or_skip(), "-e", script], capture_output=True, text=True, check=False)
        assert finished.returncode == 0, finished.stderr
        assert json.loads(finished.stdout) is ready


class TestTheDigest:
    def test_the_same_bytes_answer_the_same_digest_wherever_they_sit(self, tmp_path):
        """It is over the names and the bytes, and over nothing else.

        Asked twice of ONE directory this says only that the function is
        deterministic; asked of two, it also says the root is not folded in —
        which is the property the watchdog rests on, because the fingerprint it
        compares was written by an earlier run and a moved installation is not
        a changed panel.
        """
        here, there = tmp_path / "here", tmp_path / "there"
        here.mkdir()
        there.mkdir()
        (here / "index.js").write_text("panel", encoding="utf-8")
        (there / "index.js").write_text("panel", encoding="utf-8")
        assert bundle_digest(str(here), ("index.js",)) == bundle_digest(str(there), ("index.js",))

    def test_changed_bytes_answer_a_different_digest(self, tmp_path):
        (tmp_path / "index.js").write_text("panel", encoding="utf-8")
        before = bundle_digest(str(tmp_path), ("index.js",))
        (tmp_path / "index.js").write_text("a newer panel", encoding="utf-8")
        assert bundle_digest(str(tmp_path), ("index.js",)) != before

    def test_a_file_that_arrives_changes_the_digest(self, tmp_path):
        (tmp_path / "index.js").write_text("panel", encoding="utf-8")
        absent = bundle_digest(str(tmp_path), ("globals.js", "index.js"))
        (tmp_path / "globals.js").write_text("globals", encoding="utf-8")
        assert bundle_digest(str(tmp_path), ("globals.js", "index.js")) != absent

    def test_the_two_choices_do_not_share_a_digest_for_the_same_bytes(self, tmp_path):
        (tmp_path / "index.js").write_text("same", encoding="utf-8")
        (tmp_path / "index-coexistence.js").write_text("same", encoding="utf-8")
        assert bundle_digest(str(tmp_path), ("index.js",)) != bundle_digest(str(tmp_path), ("index-coexistence.js",))
