import pytest

from domain.rom_id import is_rom_id


@pytest.mark.parametrize("value", [1, 4778])
def test_a_whole_number_above_zero_is_a_rom_id(value):
    assert is_rom_id(value) is True


@pytest.mark.parametrize("value", [None, True, False, 0, -1, 1.0, "1", "a/b", [1], {"id": 1}])
def test_anything_else_is_none(value):
    assert is_rom_id(value) is False
