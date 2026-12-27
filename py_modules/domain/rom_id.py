from __future__ import annotations

from typing import TypeGuard


def is_rom_id(value: object) -> TypeGuard[int]:
    """Whether *value* is a whole number above zero; a boolean and a number sent as text are none."""
    return type(value) is int and value > 0
