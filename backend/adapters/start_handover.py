"""Hands the command of a start the panel prepared to the shortcut launcher.

The start check writes the command into ``<runtime dir>/start/<appId>`` just
before Steam starts the shortcut; ``bin/tender-rom-launcher`` claims that file,
removes it and runs what it holds (#2221 D15). The runtime directory is in
memory, the user's alone and emptied at logout.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from adapters.start_record import write_record

if TYPE_CHECKING:
    from collections.abc import Sequence


class StartHandoverAdapter:
    """Writes one start's command where the shortcut launcher looks for it."""

    def __init__(self, *, folder: str) -> None:
        self._folder = folder

    def hand_over(self, app_id: int, folder: str, argv: Sequence[str], *, create_folder: bool) -> None:
        """Hand *argv*, started in *folder*, to the launcher for the next start of *app_id*.

        *create_folder* creates *folder* where it is missing. A hand-over left
        from an earlier press is replaced. Raises ``OSError`` where the folder
        or the file cannot be written, and ``ValueError`` for a value the
        record cannot hold.
        """
        write_record(os.path.join(self._folder, str(app_id)), folder, argv, create_folder=create_folder)
