"""Fixtures for the host tier — a real server on a real port.

Nothing here fakes the transport. The fixture starts a :class:`host.server.HostServer`
on a free loopback port with a small stand-in for ``main.Endpoints``, and the
tests reach it through :mod:`tests.host._client`, which opens a TCP connection.
What is faked is only what the host is not: the object calls land on.

The served root is a ``tmp_path`` directory rather than the repository's real
``dist/``. That directory is git-ignored and is produced by a build pytest does
not run, so a suite pointed at it would pass or fail depending on whether
somebody had run the bundler.
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import logging
import socket
import sys
import warnings
from typing import TYPE_CHECKING, Any

import pytest

from host.connection import note_the_calling_panel_holds_starts
from host.dispatch import CallDispatcher
from host.events import EventSink
from host.route import route
from host.server import HostServer, close_without_abandoning

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

SERVER_IDENTITY = "romm-tender/0.0.0-test"


class FakeEndpoints:
    """Stands in for ``main.Endpoints``: one method per shape a call can take."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.entered = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.released = asyncio.Event()
        self.word_given = asyncio.Event()

    @route
    async def echo(self, value: Any) -> dict[str, Any]:
        self.calls.append(("echo", (value,)))
        return {"echo": value}

    @route
    async def no_arguments(self) -> str:
        self.calls.append(("no_arguments", ()))
        return "answered"

    @route
    async def boom(self) -> None:
        raise ValueError("the backend broke")

    @route
    async def blob(self, size: int) -> dict[str, str]:
        return {"blob": "x" * size}

    @route
    async def unserialisable(self) -> object:
        return object()

    @route
    async def never_returns(self) -> None:
        """Blocks until cancelled — how a call is caught in flight."""
        self.entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise

    @route
    def answers_synchronously(self, value: Any) -> dict[str, Any]:
        """A ``def`` endpoint — nothing about it is awaited."""
        self.calls.append(("answers_synchronously", (value,)))
        return {"synchronously": value}

    @route
    def holds_starts(self) -> None:
        note_the_calling_panel_holds_starts()

    @route
    async def holds_starts_once_released(self) -> None:
        """Gives its word only once released, though its connection went meanwhile."""
        self.entered.set()
        try:
            await self.released.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            await self.released.wait()
        note_the_calling_panel_holds_starts()
        self.word_given.set()

    @route
    async def _private(self) -> None:
        """Marked but underscored, so no caller may reach it."""

    def synchronous(self) -> None:
        """Not marked, so no caller may reach it."""

    async def unmarked_coroutine(self) -> None:
        """Public and ``async``, but not marked, so no caller may reach it."""


def free_port() -> int:
    """A loopback port nothing is listening on right now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def squat_run(count: int) -> tuple[int, list[asyncio.Server]]:
    """Hold *count* consecutive loopback ports, with the one after them free.

    ``free_port`` speaks for one port and says nothing about its neighbours, and
    the ephemeral range it draws from is exactly where other programs are handed
    theirs — so a test that assumed ``first + 1`` was free failed whenever the
    machine happened to be using it. This binds the whole run at once, which is
    what proves every port in it was free, and releases only the last so the
    server under test has somewhere to land.

    Returns the first port and the servers holding the run; the caller closes them.
    """
    for _ in range(64):
        held: list[asyncio.Server] = []
        first = free_port()
        try:
            # Appended one at a time on purpose: a bind that fails part-way through
            # the run must leave the ports already held in ``held``, so the except
            # below can give them back. ``list.extend`` over a comprehension would
            # discard them and leak a listener for the rest of the session.
            for offset in range(count + 1):
                held.append(  # noqa: PERF401
                    await asyncio.start_server(lambda r, w: None, host="127.0.0.1", port=first + offset)
                )
        except OSError:
            for server in held:
                server.close()
                await server.wait_closed()
            continue
        landing = held.pop()
        landing.close()
        await landing.wait_closed()
        return first, held
    raise AssertionError(f"no run of {count + 1} consecutive free loopback ports")


def close_at_once(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """A listener's handler that keeps nothing it accepts, for a test that only needs a port answered."""
    writer.close()


# What the frontends Decky Loader ships spell, by the generation of ``@decky/ui`` in them.
DECKY_3_FRONTEND = 'console.group("[Boot] Setting up Webpack & Steam UI globals")'
DECKY_4_FRONTEND = "window._deckyModuleResolverInternals={}"


async def decky_loader(frontend: str | None) -> tuple[asyncio.Server, int]:
    """A Decky Loader serving *frontend* where Decky serves its own, or a 404 there."""

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await reader.read(4096)
        found = frontend is not None and head.startswith(b"GET /frontend/index.js ")
        body = (frontend or "").encode() if found else b""
        status = "200 OK" if found else "404 Not Found"
        writer.write(f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
        writer.close()

    server = await asyncio.start_server(serve, host="127.0.0.1", port=0)
    return server, server.sockets[0].getsockname()[1]


async def close_listener(server: asyncio.Server) -> None:
    """Close a server something may still be connecting to, and every connection it holds.

    The same order as :meth:`host.server.HostServer.stop`.
    Below 3.13 ``asyncio.Server`` has no ``close_clients()``, so a listener closed here
    holds no connection by then: its handler is :func:`close_at_once`, or it closes
    its own connections first, as ``FakeDebugger.stop`` does.
    """
    await close_without_abandoning(server)
    if sys.version_info >= (3, 13):
        server.close_clients()
    await server.wait_closed()


async def wait_until(predicate, *, timeout: float = 5.0) -> None:
    """Wait for *predicate*, or fail the test saying it never came true."""
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


@contextlib.asynccontextmanager
async def nothing_left_for_the_collector() -> AsyncGenerator[None]:
    """Fail the test if what its body leaves behind reaches the collector as an unraisable or a warning.

    After the body, one yield lets an abandoned accept task let go of its
    transport, and the collection that follows reaches it here, so it is
    reported under this test's name rather than at the end of the session. The
    half-made transport :func:`host.server.close_without_abandoning` describes fails one
    assertion or both.
    """
    # What an earlier test left for the collector goes now, outside the recording.
    gc.collect()
    unraisable: list[sys.UnraisableHookArgs] = []
    previous_hook = sys.unraisablehook
    sys.unraisablehook = unraisable.append
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            yield
            await asyncio.sleep(0)
            gc.collect()
    finally:
        sys.unraisablehook = previous_hook

    assert [repr(entry.exc_value) for entry in unraisable] == []
    assert [f"{entry.category.__name__}: {entry.message}" for entry in caught] == []


async def close_all(servers: list[asyncio.Server]) -> None:
    """Close every server and wait for it, so the next test finds the ports free."""
    for server in servers:
        server.close()
        await server.wait_closed()


class RunningHost:
    """A started server plus the pieces a test needs to make assertions about it."""

    def __init__(self, server: HostServer, endpoints: FakeEndpoints, events: EventSink, static_root: str) -> None:
        self.server = server
        self.endpoints = endpoints
        self.events = events
        self.static_root = static_root

    @property
    def port(self) -> int:
        return self.server.port

    @property
    def token(self) -> str:
        return self.server.token


@pytest.fixture
async def running_host(tmp_path) -> AsyncIterator[RunningHost]:
    """Start a host on a free port serving ``tmp_path/dist``; stop it after the test."""
    logger = logging.getLogger("test_host")
    static_root = tmp_path / "dist"
    static_root.mkdir()
    (static_root / "index.js").write_text("export const panel = 1;\n", encoding="utf-8")

    endpoints = FakeEndpoints()
    events = EventSink(logger)
    server = HostServer(
        dispatcher=CallDispatcher(endpoints, logger),
        events=events,
        static_root=str(static_root),
        logger=logger,
        server_identity=SERVER_IDENTITY,
        preferred_port=free_port(),
    )
    await server.start()
    try:
        yield RunningHost(server, endpoints, events, str(static_root))
    finally:
        await server.stop()
