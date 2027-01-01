"""The built backend — every wired service, and what the process does with them as a whole.

Contract: :func:`build_application` composes :func:`bootstrap` and
:func:`wire_services` into an :class:`Application`, and runs nothing. What runs,
and when, is the entry point's to decide: the start-up repairs before the port
is bound, :meth:`Application.shutdown` at the end. The endpoints are not here —
they are ``main.py``'s, and reach the services through
:attr:`Application.services`.

The failure recorder is handed to :meth:`Application.run_startup_repairs` as a
callable rather than as the host's status record, because ``bootstrap/`` may not
import ``host/``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.identity import MIN_ROMM_VERSION
from lib.background_tasks import BackgroundTasks
from services.controller_focus import ControllerFocusSeams

from .adapters import RuntimeBundle, bootstrap
from .services import WiringConfig, wire_services
from .startup import StartupSteps

if TYPE_CHECKING:
    import asyncio
    import logging
    from collections.abc import Callable

    from domain.app_directories import AppDirectories
    from domain.update_release import UpdateSource
    from services.protocols import (
        EventEmitter,
        PanelConnectedFn,
        PanelStarts,
        SteamInterfaceReader,
        SteamUrlControl,
    )

    from .adapters import FocusWatchAdapters
    from .services import ServicesBundle


class Application:
    """Every wired service, the start-up repairs, and the process's shutdown."""

    def __init__(
        self,
        services: ServicesBundle,
        *,
        logger: logging.Logger,
        user_agent: str,
    ) -> None:
        self.services = services
        self.user_agent = user_agent
        self._logger = logger
        # The tasks the start-up repairs start without holding start-up up.
        self._tasks = BackgroundTasks(logger=logger)

    def run_startup_repairs(self, report_failure: Callable[[str], None]) -> None:
        """Run the start-up repairs, each one reporting a failure rather than raising it.

        Everything here must be through before the port is bound, which is what
        makes the port file mean "ready".
        """
        steps = StartupSteps(self._logger, report_failure)
        services = self.services
        steps.run("note_update_outcome", services.update_outcome_service.note_start)
        steps.run("create_tender_folder", services.tender_folder_service.create_at_start)
        # The one edge between steps; why it exists is bootstrap/startup.py's.
        if steps.run("detect_retrodeck_path_change", services.migration_service.detect_retrodeck_path_change):
            steps.run("report_missing_installs", services.startup_healing_service.report_missing_installs)
        steps.run("name_ps3_folders", services.ps3_folder_naming_service.name_ps3_folders)
        steps.run("reconcile_orphaned_sync_runs", services.startup_healing_service.reconcile_orphaned_sync_runs)
        # No save-sync orphan prune: roms rows are permanent identity anchors
        # and saves/playtime survive a ROM leaving RomM (ADR-0007).
        steps.run("prune_orphaned_artwork_cache", services.sgdb_service.prune_orphaned_artwork_cache)
        steps.run("prune_orphaned_staging_artwork", services.artwork_service.prune_orphaned_staging_artwork)
        steps.run("prune_orphaned_cover_cache", services.artwork_service.prune_orphaned_cover_cache)
        steps.run("cleanup_leftover_tmp_files", services.leftover_tmp_cleanup_service.cleanup_leftover_tmp_files)
        steps.run("remove_update_leftovers", services.update_install_service.remove_leftovers)
        steps.run("note_update_attempt", services.update_install_service.note_start)
        steps.run("record_save_directories", self._start_save_directory_backfill)
        steps.run("run_due_update_checks", self._start_due_update_checks)
        steps.run("shortcut_artwork", self._start_shortcut_artwork)
        steps.run("controller_focus", self._start_controller_focus)
        steps.run("start_requests", self._start_answering_launchers)

    async def shutdown(self) -> None:
        """Stop the background tasks that are still running, then shut the services down."""
        await self._tasks.shutdown()
        services = self.services
        await services.start_requests_service.shutdown()
        await services.shortcut_artwork_service.shutdown()
        await services.update_install_service.shutdown()
        await services.sync_service.shutdown()
        await services.prune_service.shutdown()
        await services.download_service.shutdown()
        await services.migration_service.shutdown()
        await services.session_lifecycle_service.shutdown()
        await services.playtime_service.shutdown()

    def _start_save_directory_backfill(self) -> None:
        """Start the one-time save-directory backfill without holding up start-up.

        It asks the resolver once per installed ROM, which on a large library
        takes a while.
        """
        self._tasks.spawn(self.services.save_sync_service.record_save_directories_once(), "record_save_directories")

    def _start_due_update_checks(self) -> None:
        """Start asking the release check whenever it may be due, for as long as the backend runs."""
        self._tasks.spawn(self.services.update_check_service.run_due_checks(), "run_due_update_checks")

    def _start_shortcut_artwork(self) -> None:
        """Run the shortcut artwork job once a panel is connected to hear what it hands over."""
        self._tasks.spawn(self.services.shortcut_artwork_service.run_when_a_panel_connects(), "shortcut_artwork")

    def _start_controller_focus(self) -> None:
        """Start the focus watcher, for as long as the backend runs; switched off, it ends at once."""
        self._tasks.spawn(self.services.controller_focus_service.run(), "controller_focus")

    def _start_answering_launchers(self) -> None:
        """Answer launchers no start was handed over to, for as long as the backend runs."""
        self._tasks.spawn(self.services.start_requests_service.run(), "start_requests")


def build_application(
    *,
    directories: AppDirectories,
    update_source: UpdateSource,
    installer_environment: tuple[tuple[str, str], ...],
    user_home: str,
    logger: logging.Logger,
    loop: asyncio.AbstractEventLoop,
    emit: EventEmitter,
    steam: SteamInterfaceReader,
    panel_connected: PanelConnectedFn,
    panel_starts: PanelStarts,
    focus_watcher: bool = False,
    steam_urls: SteamUrlControl | None = None,
) -> Application:
    """Build every adapter and wire every service into an :class:`Application`.

    Runs none of the start-up repairs; the caller does, once it has somewhere
    to record a failure. Settings are loaded and migrated inside
    :func:`bootstrap`, so every adapter that binds the live settings dict binds
    the migrated one. *focus_watcher* is the focus watcher's switch and
    *steam_urls* the host's way of handing Steam a URL; the watcher runs only
    with both, and left out it is off.
    """
    result = bootstrap(
        directories=directories,
        update_source=update_source,
        user_home=user_home,
        logger=logger,
    )
    services = wire_services(
        WiringConfig(
            adapters=result.adapters,
            stores=result.stores,
            runtime=RuntimeBundle(
                loop=loop,
                logger=logger,
                emit=emit,
                clock=result.runtime_adapters.clock,
                uuid_gen=result.runtime_adapters.uuid_gen,
                sleeper=result.runtime_adapters.sleeper,
                hostname_provider=result.runtime_adapters.hostname_provider,
                machine_id_provider=result.runtime_adapters.machine_id_provider,
                steam=steam,
                panel_connected=panel_connected,
                panel_starts=panel_starts,
            ),
            callbacks=result.callbacks,
            min_required_version=MIN_ROMM_VERSION,
            directories=directories,
            launcher=result.launcher,
            update_source=update_source,
            installer_environment=installer_environment,
            focus_watcher=_focus_watcher(result.focus_watch, focus_watcher, steam_urls),
        )
    )
    return Application(services, logger=logger, user_agent=result.user_agent)


def _focus_watcher(
    readers: FocusWatchAdapters, watch: bool, steam_urls: SteamUrlControl | None
) -> ControllerFocusSeams | None:
    """The focus watcher's seams where it is switched on and has a way to Steam, else ``None``."""
    if not watch or steam_urls is None:
        return None
    return ControllerFocusSeams(
        running_steam=readers.running_steam,
        focused_window=readers.focused_window,
        steam_launch=readers.steam_launch,
        steam_urls=steam_urls,
    )
