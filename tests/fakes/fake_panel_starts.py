"""Fake ``PanelStarts`` — the panel's word that it holds Steam's starts, set by the test."""

from __future__ import annotations


class FakePanelStarts:
    def __init__(self, *, held: bool = False) -> None:
        self.is_held = held

    def note_held(self) -> None:
        self.is_held = True

    def held(self) -> bool:
        return self.is_held
