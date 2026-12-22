"""LeftoverTmpCleanupService — the start-up removal of partial files."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.firmware_store import STORE_FOLDER
from domain.retrodeck_folders import FolderRefused
from domain.rom_files import TMP_EXT

if TYPE_CHECKING:
    import logging

    from services.protocols import DownloadFileStore, RetroDeckFolders, TenderFolderStore


@dataclass(frozen=True)
class LeftoverTmpCleanupServiceConfig:
    """Frozen wiring bundle handed to ``LeftoverTmpCleanupService.__init__``."""

    logger: logging.Logger
    download_file_store: DownloadFileStore
    retrodeck_folders: RetroDeckFolders
    tender_folder: TenderFolderStore


class LeftoverTmpCleanupService:
    def __init__(self, *, config: LeftoverTmpCleanupServiceConfig) -> None:
        self._logger = config.logger
        self._download_file_store = config.download_file_store
        self._retrodeck_folders = config.retrodeck_folders
        self._tender_folder = config.tender_folder

    def _remove_tmp_files(self, paths: list[str]) -> int:
        """Remove each path in *paths*, logging a warning on per-file failure.

        Returns the count of successful removals. The loop and its
        ``logger.warning`` live here rather than in the file store, so each
        failure is logged instead of being swallowed inside the adapter.
        """
        removed = 0
        for path in paths:
            try:
                self._download_file_store.remove_file(path)
                removed += 1
            except OSError as e:
                self._logger.warning(f"Failed to remove partial file {path}: {e}")
        return removed

    def _clean_tmp_files(self, root: str | FolderRefused | None) -> int:
        if root is None or isinstance(root, FolderRefused):
            return 0
        return self._remove_tmp_files(self._download_file_store.walk_files_matching_suffixes(root, (TMP_EXT,)))

    def _clean_rom_tmp_files(self):
        return self._clean_tmp_files(self._retrodeck_folders.rom_root())

    def _clean_bios_tmp_files(self):
        place = self._tender_folder.place()
        if self._tender_folder.condition(place) is not None:
            return 0
        return self._clean_tmp_files(os.path.join(place.folder, STORE_FOLDER))

    def cleanup_leftover_tmp_files(self):
        """Remove leftover partial files from the ROM folder and the firmware store on startup.

        This also deletes the partial file of a download paused before the backend
        stopped, and the zip a download kept after too little space to unpack
        it. The in-memory download queue does not survive a restart either, so a
        paused download could not have been resumed across one regardless; the
        next download starts from scratch.
        """
        cleaned = self._clean_rom_tmp_files() + self._clean_bios_tmp_files()
        if cleaned:
            self._logger.info(f"Cleaned {cleaned} leftover partial file(s)")
