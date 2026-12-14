"""Tests for domain.rom_files — pure M3U and launch file detection functions."""

import os

import pytest

from domain.rom_files import (
    build_m3u_content,
    detect_launch_file,
    is_multi_file_download,
    lands_as_folder,
    library_folder_name,
    needs_m3u,
    resolve_extract_dir_name,
    resolve_local_file_name,
    synthetic_rom_name,
)


def _with_sizes(paths: list[str]) -> list[tuple[str, int]]:
    """Helper: convert a list of file paths to (path, size) tuples for detect_launch_file."""
    result = []
    for p in paths:
        try:
            size = os.path.getsize(p)
        except OSError:
            size = 0
        result.append((p, size))
    return result


class TestIsMultiFileDownload:
    def test_zero_files_and_no_flag_is_single(self):
        assert is_multi_file_download({"files": []}) is False

    def test_one_file_and_no_flag_is_single(self):
        assert is_multi_file_download({"files": [{"file_name": "game.nsp"}]}) is False

    def test_two_files_is_multi(self):
        rom_detail = {
            "files": [{"file_name": "base.nsp"}, {"file_name": "update/patch.nsp"}],
        }
        assert is_multi_file_download(rom_detail) is True

    def test_three_files_is_multi(self):
        rom_detail = {
            "files": [
                {"file_name": "base.nsp"},
                {"file_name": "update/patch.nsp"},
                {"file_name": "dlc/extra.nsp"},
            ],
        }
        assert is_multi_file_download(rom_detail) is True

    def test_a_listed_single_file_is_no_zip_whatever_the_flag(self):
        # RomM serves a single listed file as itself; the flag stands in only
        # where no files are listed.
        rom_detail = {"has_multiple_files": True, "files": [{"file_name": "game.zip"}]}
        assert is_multi_file_download(rom_detail) is False

    def test_nested_switch_single_top_level_but_many_files_is_multi(self):
        # #855: Switch base/update/DLC folder — exactly one top-level file so
        # has_multiple_files is False, but total file count > 1 → RomM zips it.
        rom_detail = {
            "has_multiple_files": False,
            "has_nested_single_file": True,
            "files": [
                {"file_name": "base.nsp"},
                {"file_name": "update/patch.nsp"},
                {"file_name": "dlc/extra.nsp"},
            ],
        }
        assert is_multi_file_download(rom_detail) is True

    def test_genuine_nested_single_stays_single(self):
        # has_nested_single_file with exactly one file must NOT be treated as multi.
        rom_detail = {
            "has_multiple_files": False,
            "has_nested_single_file": True,
            "files": [{"file_name": "game.chd"}],
        }
        assert is_multi_file_download(rom_detail) is False

    def test_missing_files_key_uses_flag_only(self):
        assert is_multi_file_download({"has_multiple_files": True}) is True
        assert is_multi_file_download({"has_multiple_files": False}) is False

    def test_missing_both_keys_is_single(self):
        assert is_multi_file_download({}) is False

    def test_files_explicitly_none_uses_flag_only(self):
        assert is_multi_file_download({"files": None, "has_multiple_files": True}) is True
        assert is_multi_file_download({"files": None}) is False


class TestNeedsM3u:
    def test_two_disc_files_returns_true(self):
        assert needs_m3u(["disc1.cue", "disc2.cue"], m3u_supported=True) is True

    def test_three_disc_files_returns_true(self):
        assert needs_m3u(["disc1.chd", "disc2.chd", "disc3.chd"], m3u_supported=True) is True

    def test_empty_list_returns_false(self):
        assert needs_m3u([], m3u_supported=True) is False

    def test_single_cue_returns_true(self):
        # Single-disc bin/cue: M3U so the extract dir gets a game-named playlist.
        assert needs_m3u(["disc1.cue"], m3u_supported=True) is True

    def test_single_cue_case_insensitive_returns_true(self):
        assert needs_m3u(["Game.CUE"], m3u_supported=True) is True

    def test_single_chd_returns_false(self):
        # Single-disc chd is a single-file download; iso/chd are out of scope.
        assert needs_m3u(["game.chd"], m3u_supported=True) is False

    def test_single_iso_returns_false(self):
        assert needs_m3u(["game.iso"], m3u_supported=True) is False

    def test_boundary_exactly_two(self):
        assert needs_m3u(["a.iso", "b.iso"], m3u_supported=True) is True

    def test_two_chd_returns_true(self):
        assert needs_m3u(["disc1.chd", "disc2.chd"], m3u_supported=True) is True

    def test_mixed_two_or_more_returns_true(self):
        assert needs_m3u(["disc1.cue", "disc2.chd"], m3u_supported=True) is True

    def test_unsupported_platform_always_false(self):
        # #1111: when the platform does not support .m3u, nothing warrants one —
        # not multi-cue, not multi-iso, not single-cue.
        assert needs_m3u(["disc1.cue", "disc2.cue"], m3u_supported=False) is False
        assert needs_m3u(["a.iso", "b.iso"], m3u_supported=False) is False
        assert needs_m3u(["disc1.cue"], m3u_supported=False) is False
        assert needs_m3u([], m3u_supported=False) is False


class TestBuildM3uContent:
    def test_two_files_sorted(self):
        content = build_m3u_content(["disc2.cue", "disc1.cue"])
        lines = content.strip().split("\n")
        assert lines[0] == "disc1.cue"
        assert lines[1] == "disc2.cue"

    def test_trailing_newline(self):
        content = build_m3u_content(["disc1.cue", "disc2.cue"])
        assert content.endswith("\n")

    def test_single_file(self):
        content = build_m3u_content(["game.cue"])
        assert content.strip() == "game.cue"
        assert content.endswith("\n")

    def test_already_sorted_list_unchanged(self):
        files = ["disc1.cue", "disc2.cue", "disc3.cue"]
        content = build_m3u_content(files)
        lines = content.strip().split("\n")
        assert lines == ["disc1.cue", "disc2.cue", "disc3.cue"]

    def test_special_characters_preserved(self):
        files = ["Game (Disc 1) [Japan].cue", "Game (Disc 2) [Japan].cue"]
        content = build_m3u_content(files)
        lines = content.strip().split("\n")
        assert "Game (Disc 1) [Japan].cue" in lines
        assert "Game (Disc 2) [Japan].cue" in lines

    def test_sorting_is_applied(self):
        files = ["b.cue", "c.cue", "a.cue"]
        content = build_m3u_content(files)
        lines = content.strip().split("\n")
        assert lines == ["a.cue", "b.cue", "c.cue"]

    def test_mixed_formats_sorted_together(self):
        files = ["disc2.chd", "disc1.cue"]
        content = build_m3u_content(files)
        lines = content.strip().split("\n")
        assert len(lines) == 2
        # Both present, sorted alphabetically
        assert "disc1.cue" in lines
        assert "disc2.chd" in lines


class TestDetectLaunchFile:
    def test_empty_list_returns_none(self):
        assert detect_launch_file([], m3u_supported=True) is None

    def test_prefers_m3u_over_cue(self, tmp_path):
        m3u = str(tmp_path / "game.m3u")
        cue = str(tmp_path / "disc1.cue")
        open(m3u, "w").close()
        open(cue, "w").close()
        result = detect_launch_file(_with_sizes([m3u, cue]), m3u_supported=True)
        assert result == m3u

    def test_prefers_cue_over_bin(self, tmp_path):
        cue = str(tmp_path / "disc1.cue")
        binf = str(tmp_path / "disc1.bin")
        open(cue, "w").close()
        with open(binf, "wb") as f:
            f.write(b"\x00" * 1000)
        result = detect_launch_file(_with_sizes([cue, binf]), m3u_supported=True)
        assert result == cue

    def test_rpx_returned_when_no_m3u_or_cue(self, tmp_path):
        rpx = str(tmp_path / "code" / "game.rpx")
        os.makedirs(os.path.dirname(rpx))
        open(rpx, "w").close()
        result = detect_launch_file(_with_sizes([rpx]), m3u_supported=True)
        assert result == rpx

    def test_m3u_beats_rpx(self, tmp_path):
        m3u = str(tmp_path / "game.m3u")
        rpx = str(tmp_path / "code" / "game.rpx")
        os.makedirs(os.path.dirname(rpx))
        open(m3u, "w").close()
        open(rpx, "w").close()
        result = detect_launch_file(_with_sizes([m3u, rpx]), m3u_supported=True)
        assert result == m3u

    def test_wux_disc_image(self, tmp_path):
        wux = str(tmp_path / "game.wux")
        txt = str(tmp_path / "readme.txt")
        with open(wux, "wb") as f:
            f.write(b"\x00" * 1000)
        open(txt, "w").close()
        result = detect_launch_file(_with_sizes([wux, txt]), m3u_supported=True)
        assert result == wux

    def test_wud_disc_image(self, tmp_path):
        wud = str(tmp_path / "game.wud")
        with open(wud, "wb") as f:
            f.write(b"\x00" * 1000)
        result = detect_launch_file(_with_sizes([wud]), m3u_supported=True)
        assert result == wud

    def test_wua_disc_image(self, tmp_path):
        wua = str(tmp_path / "game.wua")
        with open(wua, "wb") as f:
            f.write(b"\x00" * 1000)
        result = detect_launch_file(_with_sizes([wua]), m3u_supported=True)
        assert result == wua

    def test_eboot_bin_ps3(self, tmp_path):
        eboot = str(tmp_path / "PS3_GAME" / "USRDIR" / "EBOOT.BIN")
        os.makedirs(os.path.dirname(eboot))
        with open(eboot, "wb") as f:
            f.write(b"\x00" * 500)
        result = detect_launch_file(_with_sizes([eboot]), m3u_supported=True)
        assert result == eboot

    def test_3ds_preferred_over_cia(self, tmp_path):
        rom_3ds = str(tmp_path / "game.3ds")
        cia = str(tmp_path / "game.cia")
        with open(rom_3ds, "wb") as f:
            f.write(b"\x00" * 100)
        with open(cia, "wb") as f:
            f.write(b"\x00" * 100)
        result = detect_launch_file(_with_sizes([rom_3ds, cia]), m3u_supported=True)
        assert result == rom_3ds

    def test_cia_preferred_over_cxi(self, tmp_path):
        cia = str(tmp_path / "game.cia")
        cxi = str(tmp_path / "game.cxi")
        with open(cia, "wb") as f:
            f.write(b"\x00" * 100)
        with open(cxi, "wb") as f:
            f.write(b"\x00" * 100)
        result = detect_launch_file(_with_sizes([cia, cxi]), m3u_supported=True)
        assert result == cia

    def test_falls_back_to_largest_file(self, tmp_path):
        small = str(tmp_path / "small.bin")
        large = str(tmp_path / "large.bin")
        with open(small, "wb") as f:
            f.write(b"\x00" * 100)
        with open(large, "wb") as f:
            f.write(b"\x00" * 10000)
        result = detect_launch_file(_with_sizes([small, large]), m3u_supported=True)
        assert result == large

    def test_single_file_returned_directly(self, tmp_path):
        f = str(tmp_path / "game.z64")
        with open(f, "wb") as fh:
            fh.write(b"\x00" * 100)
        assert detect_launch_file(_with_sizes([f]), m3u_supported=True) == f

    def test_case_insensitive_extension_matching(self, tmp_path):
        m3u = str(tmp_path / "GAME.M3U")
        open(m3u, "w").close()
        result = detect_launch_file(_with_sizes([m3u]), m3u_supported=True)
        assert result == m3u

    def test_bundled_m3u_skipped_when_unsupported_picks_cue(self, tmp_path):
        # #1111: with m3u unsupported a bundled .m3u is ignored; the .cue wins.
        m3u = str(tmp_path / "game.m3u")
        cue = str(tmp_path / "disc1.cue")
        open(m3u, "w").close()
        open(cue, "w").close()
        result = detect_launch_file(_with_sizes([m3u, cue]), m3u_supported=False)
        assert result == cue

    def test_bundled_m3u_skipped_when_unsupported_falls_to_largest(self, tmp_path):
        # No cue/platform-specific file: the .m3u is skipped and the real game
        # file (largest) is chosen instead of the playlist.
        m3u = str(tmp_path / "game.m3u")
        nsp = str(tmp_path / "game.nsp")
        open(m3u, "w").close()
        with open(nsp, "wb") as f:
            f.write(b"\x00" * 5000)
        result = detect_launch_file(_with_sizes([m3u, nsp]), m3u_supported=False)
        assert result == nsp


class TestLibraryFolderName:
    """A game's own folder in the library is named exactly as RomM's folder (#2223 D42)."""

    def test_a_folder_game_keeps_a_dotted_tail_fs_name_no_ext_cuts_off(self):
        detail = {
            "fs_name": "Game v1.1",
            "fs_name_no_ext": "Game v1",
            "has_simple_single_file": False,
            "has_nested_single_file": False,
            "has_multiple_files": True,
        }
        assert library_folder_name(detail) == "Game v1.1"

    def test_a_folder_game_keeps_a_ps3_suffix_as_romm_names_it(self):
        detail = {"fs_name": "Game.ps3", "fs_name_no_ext": "Game", "has_nested_single_file": True}
        assert library_folder_name(detail) == "Game.ps3"

    def test_an_unpacked_archive_takes_the_archive_name_without_its_extension(self):
        detail = {
            "fs_name": "Game (Disc 1).zip",
            "fs_name_no_ext": "Game (Disc 1)",
            "has_simple_single_file": True,
            "has_nested_single_file": False,
            "has_multiple_files": False,
        }
        assert library_folder_name(detail) == "Game (Disc 1)"

    def test_a_folder_game_without_a_name_falls_back_to_the_synthetic_one(self):
        assert library_folder_name({"id": 7, "has_multiple_files": True}) == "rom_7"


class TestResolveLocalFileName:
    def test_non_nested_returns_fs_name(self):
        assert resolve_local_file_name({"fs_name": "game.zip"}) == ("game.zip", False)

    def test_nested_returns_file_name_from_files_list(self):
        rom_detail = {
            "fs_name": "parent_folder",
            "has_nested_single_file": True,
            "files": [{"file_name": "actual.rom"}],
        }
        assert resolve_local_file_name(rom_detail) == ("actual.rom", False)

    def test_nested_but_empty_files_returns_fs_name_with_inconsistent_flag(self):
        rom_detail = {
            "fs_name": "parent",
            "has_nested_single_file": True,
            "files": [],
        }
        name, inconsistent = resolve_local_file_name(rom_detail)
        assert name == "parent"
        assert inconsistent is True

    def test_nested_with_missing_file_name_falls_back_to_fs_name(self):
        rom_detail = {
            "fs_name": "parent",
            "has_nested_single_file": True,
            "files": [{}],
        }
        assert resolve_local_file_name(rom_detail) == ("parent", False)

    def test_missing_fs_name_uses_id_fallback(self):
        assert resolve_local_file_name({"id": 42}) == ("rom_42", False)

    def test_missing_fs_name_and_id_uses_unknown_fallback(self):
        assert resolve_local_file_name({}) == ("rom_unknown", False)

    def test_files_explicitly_none(self):
        rom_detail = {
            "fs_name": "parent",
            "has_nested_single_file": True,
            "files": None,
        }
        name, inconsistent = resolve_local_file_name(rom_detail)
        assert name == "parent"
        assert inconsistent is True


class TestSyntheticRomName:
    def test_uses_id(self):
        assert synthetic_rom_name({"id": 4778}) == "rom_4778"

    def test_missing_id_uses_unknown(self):
        assert synthetic_rom_name({}) == "rom_unknown"


class TestResolveExtractDirName:
    def test_prefers_fs_name_no_ext(self):
        rom_detail = {"fs_name_no_ext": "Metal Gear Solid 4", "fs_name": "Metal Gear Solid 4.zip"}
        assert resolve_extract_dir_name(rom_detail) == "Metal Gear Solid 4"

    def test_never_uses_files_zero(self):
        """The MGS4 regression: a nested-single folder game's files[0] is an
        arbitrary inner asset — the dir name must come from the ROM identity."""
        rom_detail = {
            "fs_name_no_ext": "Metal Gear Solid 4",
            "fs_name": "Metal Gear Solid 4",
            "has_nested_single_file": True,
            "files": [
                {"file_name": "AttackoftheDwarfGekko.dbm"},
                {"file_name": "PS3_GAME/USRDIR/EBOOT.BIN"},
            ],
        }
        result = resolve_extract_dir_name(rom_detail)
        assert result == "Metal Gear Solid 4"
        assert result != "AttackoftheDwarfGekko"

    def test_falls_back_to_splitext_fs_name(self):
        assert resolve_extract_dir_name({"fs_name": "FF7.zip"}) == "FF7"

    def test_empty_fs_name_no_ext_falls_back(self):
        assert resolve_extract_dir_name({"fs_name_no_ext": "", "fs_name": "FF7.zip"}) == "FF7"

    def test_missing_fs_name_uses_id_fallback(self):
        assert resolve_extract_dir_name({"id": 4778}) == "rom_4778"

    def test_missing_fs_name_and_id_uses_unknown_fallback(self):
        assert resolve_extract_dir_name({}) == "rom_unknown"


class TestATrackSetLaunchesItsDescriptor:
    """A disc made of tracks launches its descriptor, never its largest track (#910 D4)."""

    @pytest.mark.parametrize(
        ("descriptor", "tracks"),
        [
            ("Game.gdi", ["track01.bin", "track02.raw", "track03.bin"]),
            ("Game.ccd", ["Game.img", "Game.sub"]),
            ("Game.toc", ["Game.bin"]),
            ("Game.mds", ["Game.mdf"]),
        ],
    )
    def test_the_descriptor_beats_a_larger_track(self, descriptor, tracks):
        files = [(f"/roms/x/{descriptor}", 10)] + [(f"/roms/x/{track}", 10_000) for track in tracks]

        assert detect_launch_file(files, m3u_supported=False) == f"/roms/x/{descriptor}"

    def test_a_cue_beside_a_ccd_wins(self):
        files = [("/roms/x/Game.ccd", 10), ("/roms/x/Game.cue", 10), ("/roms/x/Game.img", 10_000)]

        assert detect_launch_file(files, m3u_supported=True) == "/roms/x/Game.cue"

    def test_an_m3u_still_beats_a_gdi_where_the_system_reads_one(self):
        files = [("/roms/x/Game.gdi", 10), ("/roms/x/Game.m3u", 10), ("/roms/x/track03.raw", 10_000)]

        assert detect_launch_file(files, m3u_supported=True) == "/roms/x/Game.m3u"


class TestNeedsM3uOverTheNewFormats:
    def test_two_rvz_discs_get_a_playlist(self):
        assert needs_m3u(["Game (Disc 1).rvz", "Game (Disc 2).rvz"], m3u_supported=True) is True

    @pytest.mark.parametrize("disc", ["Game.gdi", "Game.ccd", "Game.toc", "Game.mds", "Game.rvz"])
    def test_one_disc_in_any_format_but_cue_gets_none(self, disc):
        assert needs_m3u([disc], m3u_supported=True) is False


class TestThePlatformRulesComeBeforeTheOtherDescriptors:
    """A ``.toc``, ``.ccd``, ``.mds`` or ``.gdi`` inside a game's own data never outranks its platform's launch file."""

    def test_a_ps3_dump_with_a_toc_in_its_data_launches_its_eboot(self):
        root = "/roms/ps3/Game"
        files = [
            (f"{root}/PS3_DISC.SFB", 1),
            (f"{root}/PS3_GAME/USRDIR/EBOOT.BIN", 100),
            (f"{root}/PS3_GAME/USRDIR/Data/Win32/levels.toc", 10_000),
        ]

        assert detect_launch_file(files, m3u_supported=False) == f"{root}/PS3_GAME/USRDIR/EBOOT.BIN"

    def test_a_3ds_game_beside_a_mds_launches_the_3ds(self):
        files = [("/roms/n3ds/x/Game.3ds", 100), ("/roms/n3ds/x/data.mds", 10_000)]

        assert detect_launch_file(files, m3u_supported=False) == "/roms/n3ds/x/Game.3ds"


class TestTheZipCountsTheFilesFetched:
    """RomM zips only what a download asks for (#2223 D27)."""

    def test_a_switch_game_whose_update_stays_on_the_server_is_one_file(self):
        rom_detail = {
            "has_nested_single_file": True,
            "has_multiple_files": False,
            "files": [
                {"id": 1, "file_name": "game.nsp", "category": "game"},
                {"id": 2, "file_name": "patch.nsp", "category": "update"},
            ],
        }

        assert is_multi_file_download(rom_detail) is False

    def test_two_game_files_beside_a_manual_are_a_zip(self):
        rom_detail = {
            "has_multiple_files": True,
            "files": [
                {"id": 1, "file_name": "Game.cue", "category": "game"},
                {"id": 2, "file_name": "Game.bin", "category": "game"},
                {"id": 3, "file_name": "manual.pdf", "category": "manual"},
            ],
        }

        assert is_multi_file_download(rom_detail) is True


class TestLandsAsFolder:
    """The shape RomM holds a game in decides where it lies (#2223 D31)."""

    @staticmethod
    def _flags(simple: bool, nested: bool, multiple: bool) -> dict[str, bool]:
        return {
            "has_simple_single_file": simple,
            "has_nested_single_file": nested,
            "has_multiple_files": multiple,
        }

    def test_a_game_held_as_one_file_lies_flat(self):
        assert lands_as_folder({**self._flags(True, False, False), "files": [{"file_name": "Game.gba"}]}) is False

    def test_a_folder_with_one_file_is_a_folder(self):
        assert lands_as_folder({**self._flags(False, True, False), "files": [{"file_name": "Game.chd"}]}) is True

    def test_a_folder_with_several_files_is_a_folder(self):
        assert lands_as_folder({**self._flags(False, False, True), "files": [{}, {}]}) is True

    def test_a_folder_with_no_file_directly_in_it_is_a_folder(self):
        # A Wii U dump, or a PS3 dump with no file at its root: RomM sets none
        # of the three flags.
        assert lands_as_folder({**self._flags(False, False, False), "files": [{"file_name": "EBOOT.BIN"}]}) is True

    def test_a_folder_game_fetching_one_file_is_still_a_folder(self):
        rom_detail = {
            **self._flags(False, True, False),
            "files": [
                {"id": 1, "file_name": "Game.rvz", "category": "game"},
                {"id": 2, "file_name": "01.flac", "category": "soundtrack"},
            ],
        }

        assert lands_as_folder(rom_detail) is True

    def test_without_the_flags_more_than_one_file_is_a_folder(self):
        assert lands_as_folder({"files": [{"file_name": "a"}, {"file_name": "b"}]}) is True
        assert lands_as_folder({"files": [{"file_name": "a"}]}) is False

    def test_a_folder_flag_decides_where_the_others_are_not_stated(self):
        assert lands_as_folder({"has_nested_single_file": True, "files": [{"file_name": "Game.chd"}]}) is True


class TestASwitchUpdateBesideTheBaseGame:
    """RomM's own read files a top-level Switch update under ``update`` (RomM 5.4.1 ``utils/switch.py``)."""

    def test_the_base_game_alone_is_served_as_itself(self):
        rom_detail = {
            "has_simple_single_file": False,
            "has_nested_single_file": False,
            "has_multiple_files": True,
            "files": [
                {"id": 1, "file_name": "Game [base].nsp", "category": "game"},
                {"id": 2, "file_name": "Game [update].nsp", "category": "update"},
            ],
        }

        assert is_multi_file_download(rom_detail) is False
        assert lands_as_folder(rom_detail) is True


class TestTheNameOfANestedSingleFile:
    def test_it_is_the_first_file_a_download_fetches(self):
        rom_detail = {
            "fs_name": "Game",
            "has_nested_single_file": True,
            "files": [
                {"id": 1, "file_name": "Game.pdf", "category": "manual"},
                {"id": 2, "file_name": "Game.nsp", "category": "game"},
            ],
        }

        assert resolve_local_file_name(rom_detail) == ("Game.nsp", False)

    def test_it_is_the_fetched_file_at_the_folder_s_root(self):
        # RomM sorts ``files`` by name, so a PS3 dump's inner asset comes before
        # the PS3_DISC.SFB lying directly in the game's folder.
        rom_detail = {
            "fs_name": "Game",
            "full_path": "ps3/Game",
            "has_nested_single_file": True,
            "files": [
                {"id": 1, "file_name": "EBOOT.BIN", "file_path": "ps3/Game/PS3_GAME/USRDIR", "category": None},
                {"id": 2, "file_name": "PS3_DISC.SFB", "file_path": "ps3/Game", "category": "game"},
            ],
        }

        assert resolve_local_file_name(rom_detail) == ("PS3_DISC.SFB", False)
