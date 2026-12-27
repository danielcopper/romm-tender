"""Unit tests for which of RomM's firmware a platform draws on (#2223 D48)."""

from __future__ import annotations

import pytest

from domain.firmware_rows import folder_place, platform_library
from domain.firmware_wants import DECLARED_DIRECTORY, FirmwarePlacement, FirmwareWant


def _file(firmware_id: int, folder: str | None, slug: str = "ngc") -> dict[str, object]:
    row: dict[str, object] = {"id": firmware_id, "file_name": "IPL.bin", "platform_slug": slug}
    if folder is not None:
        row["platform_folder"] = folder
    return row


class TestPlatformLibrary:
    def test_a_file_under_the_platforms_own_folder_is_kept(self):
        own = _file(1, "gc")

        assert platform_library([own], "gc") == [own]

    def test_a_file_under_another_folder_is_dropped_also_where_the_two_share_a_slug(self):
        own, other = _file(1, "gc"), _file(2, "gamecube")

        assert platform_library([own, other], "gc") == [own]

    def test_a_file_without_a_folder_is_in_no_platforms_folder(self):
        assert platform_library([_file(1, None), _file(2, "")], "gc") == []


class TestFolderPlace:
    def _folder(self, place: str | None) -> FirmwarePlacement:
        want = FirmwareWant("pcsx2_libretro.so", True)
        return FirmwarePlacement("bios", None, "", (want,), declared_kind=DECLARED_DIRECTORY, place=place)

    @pytest.mark.parametrize(
        ("file_name", "place"),
        [
            ("SCPH-39001.bin", "/bios/pcsx2/SCPH-39001.bin"),
            ("usa/SCPH-39001.bin", "/bios/pcsx2/usa/SCPH-39001.bin"),
            ("./SCPH-39001.bin", "/bios/pcsx2/SCPH-39001.bin"),
        ],
    )
    def test_a_name_lies_below_the_folder(self, file_name, place):
        assert folder_place(self._folder("/bios/pcsx2"), file_name) == place

    @pytest.mark.parametrize("file_name", ["", ".", "..", "/bios/pcsx2/SCPH-39001.bin"])
    def test_a_name_of_nothing_below_the_folder_has_no_place(self, file_name):
        assert folder_place(self._folder("/bios/pcsx2"), file_name) is None

    def test_a_folder_the_resolver_names_no_place_for_has_none(self):
        assert folder_place(self._folder(None), "SCPH-39001.bin") is None
