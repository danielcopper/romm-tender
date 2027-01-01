"""Contract-test harness — the real ``Endpoints`` over the real ``bootstrap()``.

This tier drives the actual ``main.py`` endpoints the way the frontend
does. Anything that builds, wires, or seeds the real application for a
contract test belongs here; the per-endpoint contract assertions live in
the sibling ``test_*.py`` modules.

What stays real vs. what is faked
=================================

The harness calls the **real** :func:`bootstrap` (real settings dict,
real SQLite database + migrations, real file-store adapters) rooted under
a pytest ``tmp_path`` and wires the **real** services via the real
:func:`wire_services`. Only the outermost edges are swapped:

* ``romm_api`` → :class:`FakeRommApi` (the network transport — so tests
  seed library/saves/server state and inject failures without HTTP).
* ``sgdb_adapter`` → :class:`FakeSteamGridDbApi` (the SteamGridDB
  network transport).
* ``latest_release`` → :class:`FakeLatestRelease` (the GitHub releases read
  behind the update check).
* ``clock`` / ``uuid_gen`` / ``sleeper`` → the deterministic fakes from
  ``tests.fakes.system_time`` so timestamped responses are assertable.
* ``http_adapter.with_retry`` → a single-attempt pass-through so a
  failure-injection test does not pay the real exponential backoff
  ``time.sleep`` (1s, 3s …). Everything else on the real
  ``RommHttpAdapter`` (settings binding) stays real.
* ``source_platform_systems`` → :class:`FakeSourcePlatformSystems`, so a
  platform is its own system unless a test says otherwise. A test that wants
  the real resolver's answer over its tree sets the fake's ``real`` to
  ``real_platform_systems``; the real resolver answers only the systems a
  test's seeded ``es_systems.xml`` holds, and with none seeded it answers
  none. The kept platforms and their live read in ``PlatformSystemService``
  stay real.
* ``emit`` → an ``AsyncMock`` so tests assert emissions.

The SQLite database, the file stores, and the settings file all write
into ``tmp_path``; that is intended and isolated per test (pytest hands
each test a fresh ``tmp_path``).
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock

from fakes.fake_game_process_control import FakeGameProcessControlAdapter
from fakes.fake_journal import FakeJournal
from fakes.fake_latest_release import FakeLatestRelease
from fakes.fake_panel_starts import FakePanelStarts
from fakes.fake_release_download import FakeReleaseDownload
from fakes.fake_renderer_gc import FakeRendererGc
from fakes.fake_renderer_rss import FakeRendererRss
from fakes.fake_romm_api import FakeRommApi
from fakes.fake_save_location_reader import FakeSaveLocationReader
from fakes.fake_source_platform_systems import FakeSourcePlatformSystems
from fakes.fake_steam_interface import FakeSteamInterface
from fakes.fake_steamgrid_db_api import FakeSteamGridDbApi
from fakes.fake_transient_units import FakeTransientUnits
from fakes.system_time import FakeClock, FakeSleeper, FakeUuidGen

from adapters.start_requests import StartRequestsAdapter
from adapters.tender_folder import TenderFolderAdapter
from bootstrap import (
    Application,
    RuntimeBundle,
    WiringConfig,
    bootstrap,
    wire_services,
)
from domain.app_directories import START_REQUESTS_FOLDER, AppDirectories
from domain.identity import MIN_ROMM_VERSION, PACKAGE_NAME
from domain.sync_run_kind import SyncRunKind
from domain.sync_state import SyncState
from domain.update_release import UpdateSource

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from lib.prune_conflicts import PruneConflicts
    from main import Endpoints
    from services.protocols import SourcePlatformSystems


@dataclass
class ContractHarness:
    """What a contract test reaches for: the wired endpoints + the fake edges.

    ``endpoints`` is the real :class:`main.Endpoints` over ``app``, the real
    :class:`bootstrap.Application` with every service wired; a test reaches a
    service through ``app.services``. ``settings`` is the live settings dict
    every service shares. ``romm`` is the :class:`FakeRommApi` the services
    talk to — tests seed library/saves/server state on it and arm its failure
    seams.
    ``sgdb`` is the :class:`FakeSteamGridDbApi`. ``releases`` is the
    :class:`FakeLatestRelease` standing in for GitHub. ``emit`` is the
    ``AsyncMock`` the runtime emits through. ``clock`` is the deterministic
    :class:`FakeClock`. ``tmp_path`` is the per-test root every real adapter
    writes under.
    """

    endpoints: Endpoints
    app: Application
    settings: dict[str, Any]
    romm: FakeRommApi
    sgdb: FakeSteamGridDbApi
    releases: FakeLatestRelease
    emit: AsyncMock
    clock: FakeClock
    tmp_path: Any
    # The real SQLite Unit-of-Work factory the wired services use. Tests open it
    # to seed relational state (roms / rom_installs / rom_save_sync_states / kv_config)
    # exactly as the services read it — same database, same connection contract.
    uow_factory: Any
    # Where a RetroDECK seeded through ``_seed.seed_retrodeck_marker`` keeps its
    # home, ROMs and saves — the folders the real resolver answers once it is
    # seeded, and nothing before: without a seeded RetroDECK the services are
    # told no folder at all. A migration test swaps a controllable fake onto
    # ``app.services.migration_service._retrodeck_folders`` to drive
    # RetroDECK-home changes through detection.
    retrodeck_home: str
    roms_root: str
    saves_root: str
    # The in-memory process table behind the stop-game ladder. Tests seed ``pids``
    # (and ``survive_stop`` / ``alive``) to stage what the kill should find.
    game_process: FakeGameProcessControlAdapter
    # The four directories a contract test ever has to look in, read back off
    # what the run was TOLD rather than composed here: ``settings.json`` under
    # the config root, the database under the data root, everything
    # re-derivable from the server — covers, artwork — under the cache root, and
    # the launcher every shortcut runs through in the bin root. The cache/data
    # split is not filing tidiness: a system that clears caches must be able to
    # clear one and not the other.
    settings_dir: str
    data_dir: str
    cache_dir: str
    bin_dir: str
    # The record of every claim that conflicts with a removed-game cleanup, as the
    # composition root built it. ``Endpoints`` holds none: the services it calls do.
    prune_conflicts: PruneConflicts
    # The four edges an install from the panel reaches past this process: the
    # host's reading of Steam, the release download, the unit the installer
    # would be started as, and the journal its output is read back from — none
    # of which a test may reach for real.
    steam: FakeSteamInterface
    downloads: FakeReleaseDownload
    units: FakeTransientUnits
    journal: FakeJournal
    # What a platform's system answers; a test sets ``answers`` on it, or
    # ``real`` to ``real_platform_systems`` for the real resolver's answer.
    platform_systems: FakeSourcePlatformSystems
    real_platform_systems: SourcePlatformSystems
    # Where the drives a place for Tender's folder may lie on are mounted, and
    # which paths count as mounts: a folder cannot be mounted in a test, so a
    # test adds a drive's folder to ``mounts`` to connect it.
    drives_root: str
    mounts: set[str]
    # Whether a panel says it holds Steam's starts, and the runtime directory
    # the real shortcut launcher asks this backend in while none does.
    panel_starts: FakePanelStarts
    session_runtime_dir: Path


def _single_attempt_pass_through(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run ``fn`` exactly once, no retry/backoff — replaces ``http_adapter.with_retry``.

    The real ``with_retry`` sleeps with exponential backoff on retryable
    transport errors; a failure-injection contract test would otherwise pay
    real wall-clock seconds. The single-attempt pass-through preserves the
    contract (the wrapped call's value or exception propagates verbatim).
    """
    return fn(*args, **kwargs)


# The real ``bin/tender-rom-launcher`` is a bash exec wrapper; what the installer does
# with it is byte-for-byte, so the contents only have to be stable.
_SHIPPED_LAUNCHER = b'#!/bin/bash\nexec "$@"\n'


# Replaced by a fake below before anything can call it; the address answers
# nothing either way. Not the installed program, as a test run never is.
_UPDATE_SOURCE = UpdateSource(release_api="http://127.0.0.1:9/releases/latest", installed_program=False)


def build_contract_harness(tmp_path: Any, *, installed_program: bool = False) -> ContractHarness:
    """Build the real ``Endpoints`` over the real ``bootstrap()``, faking only the edges.

    Composes what ``build_application`` composes, with the edges swapped in
    between ``bootstrap()`` and ``wire_services()``, and runs none of the
    start-up repairs or the shutdown.
    """
    from main import Endpoints

    logger = logging.getLogger("contract")

    # The launcher the release ships, staged where a real install has it: the
    # start-up install copies it to the bin root, and without it every contract
    # test would run against the one state a real device never has — a program
    # package with no launcher in it.
    shipped_launcher = tmp_path / "code" / "bin" / "tender-rom-launcher"
    shipped_launcher.parent.mkdir(parents=True, exist_ok=True)
    shipped_launcher.write_bytes(_SHIPPED_LAUNCHER)

    # 1. Real bootstrap — real settings dict, real SQLite + migrations, real
    #    file-store adapters, all rooted under tmp_path.
    result = bootstrap(
        directories=AppDirectories(
            config_dir=str(tmp_path / "config"),
            data_dir=str(tmp_path / "data"),
            cache_dir=str(tmp_path / "cache"),
            state_dir=str(tmp_path / "state"),
            runtime_dir=str(tmp_path / "run"),
            code_dir=str(tmp_path / "code"),
            bin_dir=str(tmp_path / "home" / ".local" / "bin"),
        ),
        update_source=_UPDATE_SOURCE,
        user_home=str(tmp_path / "home"),
        logger=logger,
    )

    # 2. Swap only the network edges in the returned AdapterBundle. The bundle
    #    is frozen, so rebuild it with dataclasses.replace. The real
    #    http_adapter is kept but its with_retry is neutralised so
    #    failure-injection tests don't sleep.
    retrodeck_home = os.path.realpath(tmp_path / "home" / "retrodeck")
    fake_romm = FakeRommApi()
    fake_sgdb = FakeSteamGridDbApi()
    real_http = result.adapters.http_adapter
    real_http.with_retry = _single_attempt_pass_through  # type: ignore[method-assign]
    # The session-budget seams read real /proc + localhost:8080 CDP; on a real
    # Steam Deck (the dev box) that would sample the live renderer and force a GC
    # on the actual Steam client mid-test. Swap in fakes: RSS unavailable + no-op
    # GC leave the budget gate inert, so contract sync tests stay deterministic.
    # The game-process seam is faked for the same reason and then some: the real
    # adapter reads the dev box's process table and would SIGTERM the
    # developer's actually-running game.
    fake_game_process = FakeGameProcessControlAdapter()
    # The save-location seam is swapped for the same reason, and it is the one
    # edge no seeding can stand in for: the vendored resolver LOADS a core's own
    # .so to ask what it writes, so a fabricated tree answers ``core-unqueryable``
    # and every save in this tier would classify as "nothing established" — a
    # refusal, which is exactly what these tests are not about. What the fake
    # states is the plain per-game file set under the content-sorted saves root,
    # and the unsorted states root for savestates;
    # that the real adapter refuses on a machine it cannot read is pinned in
    # ``tests/adapters/test_atlas_saves.py``.
    # The only edge aimed at a server neither the user nor this repo runs: left
    # real, every test that opens the update check would reach github.com and
    # spend a share of an IP-wide hourly budget.
    fake_releases = FakeLatestRelease()
    fake_platform_systems = FakeSourcePlatformSystems()
    fake_downloads = FakeReleaseDownload()
    fake_units = FakeTransientUnits()
    fake_journal = FakeJournal()
    fake_steam = FakeSteamInterface()
    fake_panel_starts = FakePanelStarts()
    session_runtime_dir = tmp_path / "session-runtime"
    drives_root = str(tmp_path / "media")
    mounts: set[str] = set()
    patched_adapters = dataclasses.replace(
        result.adapters,
        romm_api=fake_romm,
        sgdb_adapter=fake_sgdb,
        renderer_rss=FakeRendererRss(),
        renderer_gc=FakeRendererGc(),
        game_process=fake_game_process,
        save_locations=FakeSaveLocationReader(
            saves_root=os.path.join(retrodeck_home, "saves"), states_root=os.path.join(retrodeck_home, "states")
        ),
        source_platform_systems=fake_platform_systems,
        latest_release=fake_releases,
        download_release_asset=fake_downloads,
        transient_units=fake_units,
        journal=fake_journal,
        start_requests=StartRequestsAdapter(
            folder=str(session_runtime_dir / PACKAGE_NAME / START_REQUESTS_FOLDER), logger=logger
        ),
        tender_folder=TenderFolderAdapter(
            settings=result.stores.settings,
            user_home=str(tmp_path / "home"),
            drives_root=drives_root,
            is_mount=lambda path: path in mounts or os.path.ismount(path),
            devices=str(tmp_path / "sys-dev-block"),
        ),
    )

    # Deterministic time/uuid/sleep seams so timestamped responses assert cleanly.
    fake_clock = FakeClock()
    fake_uuid = FakeUuidGen()
    fake_sleeper = FakeSleeper()

    emit = AsyncMock()
    # The running loop the test executes in. The harness is built from inside an
    # async fixture so this is the *same* loop the endpoints will await on —
    # binding the loop captured at module import (a different loop) would make
    # ``run_in_executor`` raise "got Future attached to a different loop".
    loop = asyncio.get_running_loop()

    # 3. Wire the real services with the patched bundle.
    cfg = WiringConfig(
        adapters=patched_adapters,
        stores=result.stores,
        runtime=RuntimeBundle(
            loop=loop,
            logger=logger,
            emit=emit,
            clock=fake_clock,
            uuid_gen=fake_uuid,
            sleeper=fake_sleeper,
            hostname_provider=result.runtime_adapters.hostname_provider,
            machine_id_provider=result.runtime_adapters.machine_id_provider,
            steam=fake_steam,
            panel_connected=lambda: False,
            panel_starts=fake_panel_starts,
        ),
        callbacks=result.callbacks,
        min_required_version=MIN_ROMM_VERSION,
        directories=result.directories,
        launcher=result.launcher,
        update_source=dataclasses.replace(_UPDATE_SOURCE, installed_program=installed_program),
        installer_environment=(),
    )
    services = wire_services(cfg)

    # 4. The real Application and Endpoints over the wired services, as the
    # entry point builds them.
    app = Application(services, logger=logger, user_agent=result.user_agent)

    return ContractHarness(
        endpoints=Endpoints(app),
        app=app,
        settings=result.stores.settings,
        romm=fake_romm,
        sgdb=fake_sgdb,
        releases=fake_releases,
        emit=emit,
        clock=fake_clock,
        tmp_path=tmp_path,
        uow_factory=result.callbacks.uow_factory,
        retrodeck_home=retrodeck_home,
        roms_root=os.path.join(retrodeck_home, "roms"),
        saves_root=os.path.join(retrodeck_home, "saves"),
        game_process=fake_game_process,
        settings_dir=result.directories.config_dir,
        data_dir=result.directories.data_dir,
        cache_dir=result.directories.cache_dir,
        bin_dir=result.directories.bin_dir,
        prune_conflicts=services.prune_conflicts,
        steam=fake_steam,
        downloads=fake_downloads,
        units=fake_units,
        journal=fake_journal,
        platform_systems=fake_platform_systems,
        real_platform_systems=result.adapters.source_platform_systems,
        drives_root=drives_root,
        mounts=mounts,
        panel_starts=fake_panel_starts,
        session_runtime_dir=session_runtime_dir,
    )


# The conditions a conflict rule refuses on. A test that needs one to meet a
# rule reaches it through the helper here, so moving where a condition lives
# changes one helper rather than every test that needs the condition. Only the
# cleanup's claim has a release, for a test that probes what a refusal left
# behind once the claim is gone; the other three hold until the test ends, and
# each test gets a fresh harness.


def hold_migration_pending(harness: ContractHarness) -> None:
    """Leave a RetroDECK home migration pending.

    Written where a detected home change writes it: the previous-home marker in
    ``kv_config`` that ``MigrationService.is_retrodeck_migration_pending`` reads.
    """
    with harness.uow_factory() as uow:
        uow.kv_config.set("retrodeck_home_path_previous", str(harness.tmp_path / "previous-retrodeck-home"))


def hold_sync_in_flight(harness: ContractHarness, state: SyncState = SyncState.RUNNING) -> None:
    """Leave a library sync in flight, RUNNING or CANCELLING.

    Claimed through the run-lifecycle box's own verbs rather than by starting a
    run: a real run over the fake server finishes on its own schedule, so the
    state would not hold still for the endpoint under test.
    """
    assert state in (SyncState.RUNNING, SyncState.CANCELLING), state
    box = harness.app.services.sync_service._box
    assert box.try_begin_run("held-sync-run", kind=SyncRunKind.APPLY)
    if state is SyncState.CANCELLING:
        box.request_cancel("held-sync-run")


def hold_update_in_progress(harness: ContractHarness) -> None:
    """Leave an update holding the update rule, as a press that passed its checks leaves it.

    Set on the install service's own flag rather than by pressing: a real
    attempt runs on by itself to the installer and fails there, which gives the
    rule back, so the state would not hold still for the endpoint under test.
    """
    harness.app.services.update_install_service._holding = True


_HELD_PRUNE_RUN = "held-prune-run"


def hold_prune_active(harness: ContractHarness) -> None:
    """Leave a removed-game cleanup holding its run claim.

    Registered on the prune conflicts the way the prune service registers a
    run it starts, without starting one: holding a real run open takes a seeded
    candidate, a preview and a run parked on a Steam action it waits for the
    frontend to claim.
    """
    harness.prune_conflicts.register_run(_HELD_PRUNE_RUN)


def release_prune_active(harness: ContractHarness) -> None:
    """Let go of the run claim ``hold_prune_active`` registered, the way a run's end releases it."""
    harness.prune_conflicts.release_run(_HELD_PRUNE_RUN)


async def drain_background_tasks() -> None:
    for _ in range(6):
        pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
        if not pending:
            return
        await asyncio.gather(*pending, return_exceptions=True)
