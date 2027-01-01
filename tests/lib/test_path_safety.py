"""Tests for lib.path_safety — path containment predicates with realpath resolution."""

import os

import pytest

from lib.path_safety import (
    PathTraversalError,
    child_path,
    coerce_safe_component,
    is_inside_folder,
    is_safe_rom_path,
    safe_join,
    safe_path_component,
)


class TestSafePathComponent:
    def test_accepts_clean_name(self):
        assert safe_path_component("game.z64") == "game.z64"

    def test_accepts_name_with_spaces_and_parens(self):
        # Decoded ZIP basenames commonly carry these — must stay valid.
        assert safe_path_component("Final Fantasy VII (USA).cue") == "Final Fantasy VII (USA).cue"

    def test_rejects_parent_dir(self):
        with pytest.raises(PathTraversalError):
            safe_path_component("..")

    def test_rejects_current_dir(self):
        with pytest.raises(PathTraversalError):
            safe_path_component(".")

    def test_rejects_empty(self):
        with pytest.raises(PathTraversalError):
            safe_path_component("")

    def test_rejects_nul_byte(self):
        with pytest.raises(PathTraversalError):
            safe_path_component("evil\x00.sh")

    def test_rejects_absolute_path(self):
        with pytest.raises(PathTraversalError):
            safe_path_component("/etc/passwd")

    def test_rejects_separator(self):
        # A single component must stay a single component.
        with pytest.raises(PathTraversalError):
            safe_path_component("a/b")

    def test_rejects_decoded_traversal(self):
        # ``%2e%2e%2fevil.sh`` decodes to this — the #968 attack vector.
        with pytest.raises(PathTraversalError):
            safe_path_component("../evil.sh")

    def test_rejects_embedded_traversal_segment(self):
        with pytest.raises(PathTraversalError):
            safe_path_component("sub/../../evil")


class TestCoerceSafeComponent:
    _FALLBACK = "rom_42"

    def test_legit_name_is_byte_identical_and_unchanged(self):
        assert coerce_safe_component("Metal Gear Solid 4", self._FALLBACK) == ("Metal Gear Solid 4", False)

    def test_legit_name_with_spaces_preserved_byte_identical(self):
        # Leading/trailing spaces in a legit name are NOT stripped (only tested
        # for degeneracy) — the component stays byte-identical.
        assert coerce_safe_component("  My Game  ", self._FALLBACK) == ("  My Game  ", False)

    def test_directory_portion_stripped_to_basename(self):
        assert coerce_safe_component("../../etc/pwned", self._FALLBACK) == ("pwned", True)

    def test_absolute_path_stripped_to_basename(self):
        assert coerce_safe_component("/etc/passwd", self._FALLBACK) == ("passwd", True)

    def test_dotdot_falls_back(self):
        # os.path.basename("..") == ".." — the load-bearing degenerate case.
        assert coerce_safe_component("..", self._FALLBACK) == (self._FALLBACK, True)

    def test_dot_falls_back(self):
        assert coerce_safe_component(".", self._FALLBACK) == (self._FALLBACK, True)

    def test_empty_falls_back(self):
        assert coerce_safe_component("", self._FALLBACK) == (self._FALLBACK, True)

    def test_trailing_slash_basenames_to_empty_falls_back(self):
        # os.path.basename("foo/") == "" — a directory-shaped name.
        assert coerce_safe_component("foo/", self._FALLBACK) == (self._FALLBACK, True)

    def test_whitespace_only_falls_back(self):
        assert coerce_safe_component("   ", self._FALLBACK) == (self._FALLBACK, True)

    def test_dotdot_wrapped_in_dirs_falls_back(self):
        # os.path.basename("foo/..") == ".." → still degenerate.
        assert coerce_safe_component("foo/..", self._FALLBACK) == (self._FALLBACK, True)

    def test_leading_dots_name_is_not_degenerate(self):
        # "..foo" is a real (if unusual) child name, not a traversal.
        assert coerce_safe_component("..foo", self._FALLBACK) == ("..foo", False)

    def test_a_nul_byte_falls_back(self):
        assert coerce_safe_component("ga\x00me", self._FALLBACK) == (self._FALLBACK, True)

    @pytest.mark.parametrize("fallback", ["", ".", "..", "  ", "rom_7/b", "rom\x007"])
    def test_a_fallback_that_is_no_safe_component_is_never_answered(self, fallback):
        with pytest.raises(PathTraversalError):
            coerce_safe_component("..", fallback)


class TestChildPath:
    def test_joins_one_component(self):
        assert child_path("/roms/snes", "Game (USA).sfc") == "/roms/snes/Game (USA).sfc"

    @pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a\x00b"])
    def test_refuses_anything_else(self, name):
        with pytest.raises(PathTraversalError):
            child_path("/roms/snes", name)

    def test_a_linked_child_is_joined_as_it_is(self, tmp_path):
        (tmp_path / "drive").mkdir()
        system = tmp_path / "snes"
        system.mkdir()
        (system / "Game").symlink_to(tmp_path / "drive")
        assert child_path(str(system), "Game") == str(system / "Game")


class TestSafeJoin:
    def test_accepts_legit_single_component(self, tmp_path):
        base = str(tmp_path / "bios")
        os.makedirs(base)
        result = safe_join(base, "scph5501.bin")
        assert result == os.path.realpath(os.path.join(base, "scph5501.bin"))

    def test_accepts_legit_multi_component(self, tmp_path):
        # The registry ``dc/dc_boot.bin`` shape must pass.
        base = str(tmp_path / "bios")
        os.makedirs(base)
        result = safe_join(base, "dc/dc_boot.bin")
        assert result == os.path.realpath(os.path.join(base, "dc", "dc_boot.bin"))

    def test_rejects_parent_traversal(self, tmp_path):
        base = str(tmp_path / "bios")
        os.makedirs(base)
        with pytest.raises(PathTraversalError):
            safe_join(base, "../evil.desktop")

    def test_rejects_deep_traversal(self, tmp_path):
        base = str(tmp_path / "retrodeck" / "roms")
        os.makedirs(base)
        with pytest.raises(PathTraversalError):
            safe_join(base, "../../etc/passwd")

    def test_rejects_absolute_second_arg(self, tmp_path):
        # os.path.join resets to an absolute part — must be caught.
        base = str(tmp_path / "bios")
        os.makedirs(base)
        with pytest.raises(PathTraversalError):
            safe_join(base, "/home/deck/.config/autostart/evil.desktop")

    def test_rejects_equality_with_base(self, tmp_path):
        # Strictly-below semantics: resolving exactly to base is rejected.
        base = str(tmp_path / "bios")
        os.makedirs(base)
        with pytest.raises(PathTraversalError):
            safe_join(base, ".")

    def test_rejects_symlink_escape(self, tmp_path):
        # A symlink planted UNDER base pointing OUTSIDE must not be a usable
        # escape — realpath resolves it, lexical normalization would not.
        base = tmp_path / "bios"
        base.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "secret.bin").write_bytes(b"x")
        # base/link -> ../outside
        (base / "link").symlink_to(outside)
        with pytest.raises(PathTraversalError):
            safe_join(str(base), "link/secret.bin")

    def test_allow_base_accepts_a_link_that_lands_on_the_base(self, tmp_path):
        # RetroDECK's ``<bios>/pcsx2/bios`` -> ``<bios>``: a real firmware
        # destination that resolves onto the base, which the default rejects.
        base = tmp_path / "bios"
        (base / "pcsx2").mkdir(parents=True)
        (base / "pcsx2" / "bios").symlink_to(base)

        assert safe_join(str(base), "pcsx2/bios", allow_base=True) == os.path.realpath(str(base))

    def test_allow_base_still_rejects_an_escape(self, tmp_path):
        # It widens containment to *at or below*, and nothing else.
        base = str(tmp_path / "bios")
        os.makedirs(base)
        with pytest.raises(PathTraversalError):
            safe_join(base, "../evil.desktop", allow_base=True)


class TestIsInsideFolder:
    """The bound a system's own ROM folder is: strictly inside it, symlinks resolved on both sides."""

    def test_a_file_in_the_folder_is_inside(self, tmp_path):
        assert is_inside_folder(str(tmp_path / "psx" / "game.chd"), str(tmp_path / "psx")) is True

    def test_the_folder_itself_is_not(self, tmp_path):
        assert is_inside_folder(str(tmp_path / "psx"), str(tmp_path / "psx")) is False

    def test_a_neighbouring_folder_with_the_same_prefix_is_not(self, tmp_path):
        assert is_inside_folder(str(tmp_path / "psx2" / "game.iso"), str(tmp_path / "psx")) is False

    def test_a_link_inside_that_points_out_is_not(self, tmp_path):
        folder = tmp_path / "psx"
        folder.mkdir()
        (tmp_path / "elsewhere").mkdir()
        (folder / "escape").symlink_to(tmp_path / "elsewhere")
        assert is_inside_folder(str(folder / "escape" / "game.chd"), str(folder)) is False

    def test_a_folder_reached_through_a_link_holds_what_lies_at_its_target(self, tmp_path):
        drive = tmp_path / "sdcard" / "psx"
        drive.mkdir(parents=True)
        (tmp_path / "psx").symlink_to(drive)
        assert is_inside_folder(str(drive / "game.chd"), str(tmp_path / "psx")) is True


class TestIsSafeRomPath:
    def test_path_inside_roms_dir_is_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        safe = str(tmp_path / "retrodeck" / "roms" / "n64" / "game.z64")
        assert is_safe_rom_path(safe, roms_base) is True

    def test_path_outside_roms_dir_is_not_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        outside = str(tmp_path / "evil" / "game.z64")
        assert is_safe_rom_path(outside, roms_base) is False

    def test_roms_base_itself_is_not_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        # Only 1 level deep — must be at least 2
        base = str(tmp_path / "retrodeck" / "roms" / "n64")
        assert is_safe_rom_path(base, roms_base) is False

    def test_etc_passwd_is_not_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        assert is_safe_rom_path("/etc/passwd", roms_base) is False

    def test_deeper_than_two_levels_is_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        deep = str(tmp_path / "retrodeck" / "roms" / "gb" / "sub" / "file.zip")
        assert is_safe_rom_path(deep, roms_base) is True

    def test_exactly_two_levels_is_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        two_levels = str(tmp_path / "retrodeck" / "roms" / "gb" / "file.zip")
        assert is_safe_rom_path(two_levels, roms_base) is True

    def test_one_level_deep_is_not_safe(self, tmp_path):
        roms_base = str(tmp_path / "retrodeck" / "roms")
        one_level = str(tmp_path / "retrodeck" / "roms" / "file.zip")
        assert is_safe_rom_path(one_level, roms_base) is False

    def test_empty_roms_base_returns_quirky_cwd_match(self):
        # Preserved quirk: empty roms_base resolves to cwd via os.path.realpath("").
        cwd = os.path.realpath(os.getcwd())
        path_two_levels_in_cwd = os.path.join(cwd, "a", "b")
        assert is_safe_rom_path(path_two_levels_in_cwd, "") is True
