"""Bringing the backend up, in the one order that makes its signals mean anything.

Contract: the start-up sequence of the hosting process, and its shutdown. The
order below is the whole point of this module::

    take the lock (retrying briefly)
      -> schema migration and the start-up routines
      -> bind the port (preferred, then falling back)
      -> write the port file
      -> start loading the panel into Steam

and at stop: the build's one step that needs Steam's debugger, then the
injector let go, then the build's shutdown, the server, the port file and the
lock.

Because the port is bound only after the schema and the start-up routines are
through, **"the port file is there" simply means "the backend is ready"**. A
process that dies at the schema migration has never announced a port, so nothing
has to wait for a readiness signal and no call has to be held pending one. The
draft's waiting mechanism — listen at once, queue calls until a ready flag —
disappears with it.

**What is fatal and what is not are not the same question.** Without the lock,
the schema, the wiring or a port there is no backend, so those end the process.
The start-up routines are repairs, so each runs inside the build through the
reporting wrapper in ``bootstrap/startup.py`` (which says why), and a failure is
counted rather than fatal.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
from dataclasses import dataclass
from typing import TYPE_CHECKING

from host.inject import PanelInjector
from host.inject.machine import ensure_debugger_marker, terminate_steam_webhelper
from host.inject.watchdog import INJECT_OFF
from host.server import DEFAULT_PORT, HostServer
from host.single_instance import PortFile, SingleInstanceLock, someone_listening

if TYPE_CHECKING:
    import logging
    from collections.abc import Awaitable, Callable

    from host.dispatch import CallDispatcher
    from host.events import EventSink
    from host.inject import InjectionSetup
    from host.status import HostStatus


async def _nothing_before_detach() -> None:
    """A build with nothing to send to Steam at stop."""


@dataclass(frozen=True)
class BackendBuild:
    """What building the backend produced that the host itself needs.

    The identity comes from here rather than from the caller because the build
    composes it once for the outgoing User-Agent, and composing it a second time
    in the entry point would be a second spelling of the program's identity,
    free to drift from the one every request to a server off this machine
    already carries.

    *shutdown* is awaited before the process ends — an interrupted shutdown
    would leave the very state the start-up routines exist to repair. It comes
    with the build because it acts on what the build made: a build that never
    finished has nothing to shut down.

    *before_detach* is the one step of the application's that runs while the
    host is still attached to Steam's debugger at stop, before the injector is
    let go and before *shutdown*: what it sends to Steam needs that attachment.
    Nothing else moves into it; everything else stops after the detach, as it
    always has.
    """

    dispatcher: CallDispatcher
    server_identity: str
    shutdown: Callable[[], Awaitable[None]]
    before_detach: Callable[[], Awaitable[None]] = _nothing_before_detach


class AlreadyRunningError(RuntimeError):
    """Raised when another backend holds the lock.

    Carries where that one listens when it could be established, because a
    person who started a second copy wants to be told where the first one is —
    not that a file exists.
    """


async def run_backend(
    *,
    build: Callable[[], Awaitable[BackendBuild]],
    events: EventSink,
    status: HostStatus,
    static_root: str,
    lock_path: str,
    port_file_path: str,
    logger: logging.Logger,
    token: str,
    injection: InjectionSetup | None = None,
    preferred_port: int = DEFAULT_PORT,
) -> None:
    """Start the backend, serve until a termination signal, then shut it down.

    *build* performs the schema migration, the wiring and the start-up routines
    and answers with the dispatcher for the object calls reach, the identity
    this server answers under, and the shutdown of what it built
    (:class:`BackendBuild`). *token* is this process's admission token,
    created by the caller because the logging formatter that keeps it out of the
    log file has to exist before the first line is written. *injection* is what
    the panel is loaded into Steam with, or ``None`` to serve the panel and load
    it nowhere. *preferred_port* is the port asked for first; the bind falls
    back past a port some other program holds.

    Raises :class:`AlreadyRunningError` when another backend holds the lock.
    """
    lock = SingleInstanceLock(lock_path)
    port_file = PortFile(port_file_path)
    if not lock.acquire():
        raise AlreadyRunningError(_where_the_running_one_is(port_file))

    # Before the first start-up step, not after the last: a termination signal
    # arriving during the schema migration would otherwise take the default
    # action and kill the process outright, leaving behind exactly the
    # half-finished state the start-up routines exist to repair.
    stop = _listen_for_termination()
    built: BackendBuild | None = None
    server: HostServer | None = None
    injector: asyncio.Task[None] | None = None
    try:
        built = await build()

        server = HostServer(
            dispatcher=built.dispatcher,
            events=events,
            static_root=static_root,
            logger=logger,
            server_identity=built.server_identity,
            token=token,
            preferred_port=preferred_port,
        )
        live_server = server
        status.panel_starts.attach(held=lambda: live_server.panel_holds_starts)
        status.port = await server.start()
        port_file.write(status.port)

        # Once, at start-up, with the token in it: this is the address the panel
        # is loaded from, and without it the development loop cannot be driven
        # by hand at all. The log file never sees it — that handler's own
        # formatter redacts the token — so this line lives on stderr, which is
        # the terminal for a hand start and the journal for a service.
        logger.info(f"host: load the panel from {server.bundle_url()}")
        if failed := len(status.failed_startup_steps):
            logger.warning(f"host: {failed} start-up step(s) failed; each is logged above with its traceback")

        # After the address is announced, because the injector asks the server
        # for it.
        if injection is not None:
            if injection.override != INJECT_OFF:
                # Before the injector rather than inside it: without this file
                # Steam opens no debugger at all, so there is nothing for the
                # attach loop to find and no amount of retrying would produce
                # one. Not where the panel is not being loaded: a switch that
                # says "leave Steam alone" may not write a file into Steam's
                # directory.
                ensure_debugger_marker(injection.user_home, injection.state_dir, logger)
            panel_injector = PanelInjector(
                setup=injection,
                asset_url=server.asset_url,
                token=token,
                panel=server,
                terminate_webhelper=terminate_steam_webhelper,
                logger=logger,
            )
            status.steam.attach(
                running_apps=panel_injector.running_apps, reload_frees_at=panel_injector.reload_frees_at
            )
            status.steam_urls.attach(execute_steam_url=panel_injector.execute_steam_url)
            server.answer_stranded_panels_from(panel_injector.reload_outlook)
            injector = asyncio.create_task(panel_injector.run())

        await stop.wait()
        logger.info("host: termination signal received")
    finally:
        _stop_listening_for_termination()
        logger.info("host: shutting down")
        # Before the injector is cancelled, which lets go of Steam's debugger.
        if built is not None:
            with contextlib.suppress(Exception):
                await built.before_detach()
        if injector is not None:
            injector.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await injector
        if built is not None:
            with contextlib.suppress(Exception):
                await built.shutdown()
        if server is not None:
            await server.stop()
        port_file.remove()
        lock.release()


_TERMINATION_SIGNALS = (signal.SIGTERM, signal.SIGINT)


def _listen_for_termination() -> asyncio.Event:
    """Arrange for SIGTERM and SIGINT to set an event, and return it.

    The shutdown runs after the wait returns rather than inside the handler,
    because shutting down is asynchronous and a signal handler is not a place to
    await anything.
    """
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for received in _TERMINATION_SIGNALS:
        with contextlib.suppress(NotImplementedError, ValueError):
            loop.add_signal_handler(received, stop.set)
    return stop


def _stop_listening_for_termination() -> None:
    """Hand both signals back to their default disposition."""
    loop = asyncio.get_running_loop()
    for received in _TERMINATION_SIGNALS:
        with contextlib.suppress(NotImplementedError, ValueError, RuntimeError):
            loop.remove_signal_handler(received)


def _where_the_running_one_is(port_file: PortFile) -> str:
    """Describe where the backend already running can be reached.

    The file is a hint and connecting is the proof, so both are reported: a note
    nobody answers on is a leftover from a crash, and saying so is more use than
    naming a port that leads nowhere.
    """
    port = port_file.read()
    if port is None:
        return "another backend holds the lock, and left no port to find it by"
    if someone_listening(port):
        return f"another backend is already running on 127.0.0.1:{port}"
    return f"another backend holds the lock; its note names port {port}, but nothing answers there"
