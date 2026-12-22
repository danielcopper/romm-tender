"""Loading the panel into Steam, and keeping it there.

Contract: the whole of what this backend does to Steam's renderer — find it,
attach to it, put the panel in it once, put it back when the context is rebuilt,
and stop for good if doing so is taking the interface down. It owns the order and
the timing; the decisions it takes are each answered by a module of its own.

The loop is event-driven once it is attached. Polling is confined to the two
places a question has no event: finding the target while Steam is still naming it,
and waiting for Steam to finish starting. After that the only thing
that brings us back is ``Page.domContentEventFired``, which a device run measured
as arriving 0.19-0.6 s after a JS-context rebuild — and a rebuild is the one
thing that wipes our marker. (Replacing a panel an earlier backend left behind
polls too, for questions that have no event either; that is ``recovery.py``'s.)

**Nothing here writes to Decky's objects or reads its presence from the window.**
Which bundles to load is ``bundles.choose_bundles``, answered from the machine
(``machine.decky_loader_is_serving``); the one window read that mentions Decky is
the readiness wait, which is a wait for something the machine has already said is
coming.

**A Decky Loader too old to run beside is a refusal and not a load.** It draws the
load-failure card and nothing else, so it is no attempt the crash watchdog counts.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import secrets
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from host.inject.bootstrap import (
    MARKER,
    STOP_BINDING,
    STOP_PAYLOAD,
    PanelMarker,
    build_bootstrap,
    build_facts,
    marker_owner_expression,
    marker_present_expression,
    outcome_expression,
    read_panel_marker,
)
from host.inject.bundles import REFUSED, BundleChoice, bundle_digest, choose_bundles
from host.inject.cdp import (
    DEBUGGER_PORT,
    CdpConnection,
    CdpConnectionLost,
    CdpUnavailableError,
    Target,
    find_shared_context,
    list_targets,
    pages_besides,
    unnamed_targets,
)
from host.inject.machine import (
    DECKY_LOADER_PORT,
    DeckyAge,
    decky_loader_is_serving,
    read_decky_age,
    read_steam_build,
)
from host.inject.module_scopes import ModuleScopeReader, say_what_the_page_got
from host.inject.recovery import ListedApp, PanelPresence, StrandedPanelRecovery, read_running_apps
from host.inject.reload_limit import RELOAD_LIMIT_FILENAME, ReloadLimit
from host.inject.watchdog import (
    INJECT_ENV,
    INJECT_FORCE,
    INJECT_OFF,
    WATCHDOG_FILENAME,
    CrashWatchdog,
    Fingerprint,
)
from host.logging_setup import LOG_FILENAME

if TYPE_CHECKING:
    import logging
    from collections.abc import Callable, Mapping

    from host.protocol import ReloadOutlook

# How long to wait before attaching again after the debugger could not be
# reached. Steam not running is the ordinary reason, and it may not be running
# for hours.
RECONNECT_SECONDS = 5.0

# Measured from the debugger port answering: the target appears at +0.20 s with
# an empty title and is renamed ``SharedJSContext`` at +0.6 s, so a missing name
# is a moment rather than an answer. The window is far wider than that reading
# because waiting costs nothing and giving up costs the panel until the next
# attachment.
DISCOVERY_POLL_SECONDS = 0.25
DISCOVERY_WINDOW_SECONDS = 15.0

# How long the page is given to become something the panel can load into.
READY_POLL_SECONDS = 0.25
READY_WINDOW_SECONDS = 60.0

# The panel's own start-up runs inside the import this awaits, so the budget is
# the panel's rather than the protocol's. Every other command is a question the
# debugger answers out of its own state, so it gets the short one.
EVALUATE_TIMEOUT_SECONDS = 60.0
COMMAND_TIMEOUT_SECONDS = 10.0

# How long after an injection the interface is asked whether it is still there.
#
# Derived from the one measurement of the failure it watches for: the
# ``Runtime.evaluate`` returned successfully and the page targets vanished 3.04 s
# later. Ten seconds is a little over three times that; what makes it cheap to be
# generous rather than tight is that waiting longer costs only a record staying
# open a few seconds more, while waiting too little would record a crash as a
# survival and let the next start walk into it again.
ALIVE_AFTER_SECONDS = 10.0


_EVALUATE = "Runtime.evaluate"

_EXECUTE_STEAM_URL = "SteamClient.URL.ExecuteSteamURL({})"

# The two subscriptions one attachment watches, named so a waiter can say which
# of them answered.
_REBUILT = "rebuilt"
_PRESSED = "pressed"


class _Waits:
    """The two queues an attachment watches, each with its getter held open.

    The getters are made once and only the one that answered is renewed, so a
    getter is never cancelled with an item already handed to it — which is what
    a ``Queue.get`` cancelled and remade on every turn of a loop risks.
    """

    def __init__(
        self,
        rebuilt: asyncio.Queue[dict[str, Any] | None],
        pressed: asyncio.Queue[dict[str, Any] | None],
    ) -> None:
        self._queues = {_REBUILT: rebuilt, _PRESSED: pressed}
        self._waiting = {name: asyncio.ensure_future(queue.get()) for name, queue in self._queues.items()}

    async def next(self) -> tuple[str, dict[str, Any] | None]:
        """The next event off either queue, with the name of the queue it came from."""
        done, _ = await asyncio.wait(self._waiting.values(), return_when=asyncio.FIRST_COMPLETED)
        for name, waiting in self._waiting.items():
            if waiting in done:
                self._waiting[name] = asyncio.ensure_future(self._queues[name].get())
                return name, waiting.result()
        raise CdpConnectionLost("waited on two queues and neither answered")

    async def cancel(self) -> None:
        """Drop both getters; the attachment is over."""
        for waiting in self._waiting.values():
            waiting.cancel()
        await asyncio.gather(*self._waiting.values(), return_exceptions=True)


@dataclass(frozen=True)
class InjectionSetup:
    """Everything the injector needs that is known before the port is bound."""

    static_root: str
    state_dir: str
    user_home: str
    version: str
    override: str = ""
    debugger_port: int = DEBUGGER_PORT
    decky_port: int = DECKY_LOADER_PORT

    @property
    def loads_the_panel(self) -> bool:
        """Whether the switch leaves loading the panel into Steam on."""
        return self.override != INJECT_OFF

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str],
        *,
        static_root: str,
        state_dir: str,
        user_home: str,
        version: str,
    ) -> InjectionSetup:
        """Build the setup, reading the one switch this feature has.

        The environment is handed in rather than read here, so every rung is
        checkable against a table — the same shape ``domain/app_directories.py``
        resolves the directories with. A value that is neither of the two words
        is no switch at all: the alternative is refusing to start the backend
        over a typo in a unit file.
        """
        asked = environ.get(INJECT_ENV, "").strip().lower()
        return cls(
            static_root=static_root,
            state_dir=state_dir,
            user_home=user_home,
            version=version,
            override=asked if asked in (INJECT_OFF, INJECT_FORCE) else "",
        )


class PanelInjector:
    """Puts the panel into Steam's renderer and keeps it there for this process."""

    def __init__(
        self,
        *,
        setup: InjectionSetup,
        asset_url: Callable[[str], str],
        token: str,
        panel: PanelPresence,
        terminate_webhelper: Callable[[], int],
        logger: logging.Logger,
    ) -> None:
        self._setup = setup
        self._asset_url = asset_url
        self._token = token
        self._logger = logger
        self._watchdog = CrashWatchdog(os.path.join(setup.state_dir, WATCHDOG_FILENAME), override=setup.override)
        self._log_path = os.path.join(setup.state_dir, LOG_FILENAME)
        self._alive_check: asyncio.Task[None] | None = None
        self._stopped = False
        self._instance = secrets.token_hex(8)
        self._connection: CdpConnection | None = None
        self._takedowns = 0
        self._outcome_owed = False
        self._card_is_up = False
        self._decky_troubles_said: set[str] = set()
        self._reload_limit = ReloadLimit(os.path.join(setup.state_dir, RELOAD_LIMIT_FILENAME))
        self._recovery = StrandedPanelRecovery(
            evaluate=self._evaluate_attached,
            panel=panel,
            terminate_webhelper=terminate_webhelper,
            before_takedown=self._count_a_takedown,
            limit=self._reload_limit,
            logger=logger,
        )

    @property
    def instance(self) -> str:
        """What the marker of a panel this process loaded says about who loaded it."""
        return self._instance

    async def running_apps(self) -> tuple[ListedApp, ...] | None:
        """Steam's running apps, one reading; ``None`` where it could not be taken, logged with why."""
        reading = await read_running_apps(self._evaluate_attached)
        if reading.apps is None:
            self._logger.debug(f"inject: Steam's running apps could not be read: {reading.why}")
        return reading.apps

    async def execute_steam_url(self, url: str) -> bool:
        """Have Steam execute *url* in the context attached right now; answer whether it went out.

        ``False`` where nothing is attached, the connection was lost, or the
        page threw — the caller decides whether to try again. *url* reaches
        the expression only as a JSON string literal.
        """
        try:
            await self._evaluate_attached(_EXECUTE_STEAM_URL.format(json.dumps(url)))
        except (CdpConnectionLost, CdpUnavailableError, TimeoutError):
            return False
        return True

    async def reload_frees_at(self) -> float | None:
        """When Steam's interface may be taken down once more; ``None`` while it may be now.

        The limit is a file, so it is read off the loop.
        """
        return await asyncio.get_running_loop().run_in_executor(None, self._reload_limit.frees_at)

    async def reload_outlook(self) -> ReloadOutlook:
        """Will Steam's interface be reloaded for a panel an earlier backend left there?"""
        return await self._recovery.reload_outlook()

    async def run(self) -> None:
        """Attach, inject, and stay attached until cancelled or stopped for cause."""
        if self._setup.override == INJECT_OFF:
            self._logger.info(f"inject: not loading the panel into Steam, {INJECT_ENV}={INJECT_OFF} is set")
            return
        try:
            while not self._stopped:
                try:
                    await self._attached_once()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # The loop outlives one attachment on purpose: this task is
                    # awaited only at shutdown, so an exception escaping here
                    # would stop the panel being loaded for the rest of the
                    # process with nothing said anywhere.
                    self._logger.exception("inject: unexpected failure; will attach again")
                if self._stopped:
                    return
                await asyncio.sleep(RECONNECT_SECONDS)
        finally:
            await self._recovery.close()
            await self._abandon_alive_check()

    # -- one attachment --------------------------------------------------------

    async def _attached_once(self) -> None:
        """Attach to the renderer and serve it until the connection ends."""
        target = await self._find_target()
        if target is None:
            return

        try:
            connection = await CdpConnection.connect(target.websocket_url, logger=self._logger)
        except CdpUnavailableError as exc:
            self._logger.info(f"inject: cannot attach to {target.title}: {exc}")
            return

        self._logger.info(f"inject: attached to {target.title} ({target.id})")
        # Subscribed before the domains are enabled, so nothing that happens
        # while we are still setting up is missed.
        waits = _Waits(connection.subscribe("Page.domContentEventFired"), connection.subscribe("Runtime.bindingCalled"))
        self._connection = connection
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
                await connection.call("Page.enable")
            while not self._stopped:
                if not await self._serve_the_context(connection, target):
                    return
                if not await self._wait_for_something_to_do(waits):
                    return
        except (CdpConnectionLost, CdpUnavailableError, TimeoutError) as exc:
            self._logger.info(f"inject: the renderer connection failed ({type(exc).__name__}: {exc})")
        finally:
            self._connection = None
            await waits.cancel()
            await connection.close()

    async def _serve_the_context(self, connection: CdpConnection, target: Target) -> bool:
        """Load the panel where there is none; answer whether to stay attached.

        A marker this process did not write is a panel an earlier backend
        loaded, holding a token this server refuses. Loading over it is not
        possible — the marker is what keeps a second panel out — so it is handed
        to the recovery, which replaces it by having Steam rebuild the context.
        A refusal loaded nothing, so an earlier backend's is loaded over.
        """
        marker = await self._marker_on(connection)
        if marker is None or (marker.is_a_refusal and marker.instance != self._instance):
            self._recovery.cleared()
            return await self._inject(connection, target)
        if marker.instance == self._instance:
            self._recovery.cleared()
            await self._take_up_the_earlier_load(connection)
        else:
            self._recovery.seen(marker)
        return True

    async def _wait_for_something_to_do(self, waits: _Waits) -> bool:
        """Wait until there is a reason to act; ``False`` ends this attachment.

        Two things can arrive, and they are read as two subscriptions rather than
        one poll: Steam rebuilt its JS context and wiped the marker, or the user
        pressed the load-failure card's one button. A connection that ends puts
        ``None`` on both, which is the third answer.
        """
        while True:
            name, event = await waits.next()
            if event is None:
                self._logger.info("inject: the renderer connection ended; will attach again")
                return False
            if name == _REBUILT:
                self._logger.info("inject: Steam rebuilt its JS context; loading the panel again")
                return True
            if _is_the_stop_press(event):
                self._logger.warning(
                    "inject: the load-failure card was pressed; loading nothing more into Steam until this backend "
                    f"is restarted. Start it again, or set {INJECT_ENV}={INJECT_OFF} to stop it asking."
                )
                self._stopped = True
                return False

    async def _find_target(self) -> Target | None:
        """Wait for Steam to name ``SharedJSContext``, or answer ``None``.

        A miss here is never "Steam has nothing open" — see
        ``cdp.find_shared_context`` — so the unnamed targets are reported by
        count rather than as an absence.
        """
        targets: tuple[Target, ...] = ()
        try:
            async with asyncio.timeout(DISCOVERY_WINDOW_SECONDS):
                while True:
                    targets = await list_targets(self._setup.debugger_port)
                    found = find_shared_context(targets)
                    if found is not None:
                        return found
                    await asyncio.sleep(DISCOVERY_POLL_SECONDS)
        except CdpUnavailableError as exc:
            self._logger.debug(f"inject: {exc}")
            return None
        except TimeoutError:
            self._logger.info(
                f"inject: the debugger answers but has not named its renderer within "
                f"{DISCOVERY_WINDOW_SECONDS:.0f}s ({len(targets)} target(s), "
                f"{len(unnamed_targets(targets))} still unnamed)"
            )
            return None

    async def _marker_on(self, connection: CdpConnection) -> PanelMarker | None:
        """The marker on this context, or ``None`` where it carries no panel.

        A marker whose owner cannot be read is answered as this process's own:
        the other reading would reload Steam's interface on the strength of a
        question that went unanswered; a question that times out ends the
        attachment like any other.
        """
        async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
            answer = await connection.call(
                _EVALUATE,
                {"expression": marker_present_expression(MARKER), "returnByValue": True},
            )
        if not _value_of(answer):
            return None
        async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
            answer = await connection.call(
                _EVALUATE,
                {"expression": marker_owner_expression(MARKER), "returnByValue": True},
            )
        marker = None if "exceptionDetails" in answer else read_panel_marker(_value_of(answer))
        if marker is None:
            self._logger.warning(
                "inject: Steam carries a panel and would not say which backend loaded it, so it is left alone; if "
                "Tender's panel does not respond, restart Steam"
            )
            return PanelMarker(instance=self._instance, version=self._setup.version)
        return marker

    async def _evaluate_attached(self, expression: str) -> Any:
        """Evaluate *expression* in the context attached right now; answer its value."""
        connection = self._connection
        if connection is None:
            raise CdpConnectionLost("no renderer is attached")
        async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
            answer = await connection.call(_EVALUATE, {"expression": expression, "returnByValue": True})
        if "exceptionDetails" in answer:
            details = answer["exceptionDetails"]
            text = details.get("text") if isinstance(details, dict) else details
            raise CdpUnavailableError(f"the page threw: {text}")
        return _value_of(answer)

    def _count_a_takedown(self) -> None:
        """Note that this process is about to take Steam's interface away itself."""
        self._takedowns += 1

    # -- one injection ---------------------------------------------------------

    async def _inject(self, connection: CdpConnection, target: Target) -> bool:
        """Load the panel into the attached context once; answer whether to stay.

        ``False`` gives this attachment up rather than waiting on it: the caller
        then returns, and the run loop attaches again after its own pause. The
        two ways that happens are a page that never became ready, where
        attaching again is the only thing left to try, and a watchdog that has
        stopped the injection, where there is nothing left to try at all.
        """
        choice = await self._choose()
        missing = await self._wait_until_ready(connection, choice.ready_when)
        if missing:
            # The expression rather than a summary of it: on a machine where
            # something that is not Decky Loader answers on its port, this line
            # naming ``DFL`` is the only thing that says why no panel appears.
            self._logger.warning(
                f"inject: Steam's interface was not ready within {READY_WINDOW_SECONDS:.0f}s "
                f"(waiting for {' and '.join(missing)}); will attach again"
            )
            return False

        if choice.kind == REFUSED:
            await self._refuse(connection, choice)
            return True

        # Before the record is read, never after: this process may hold one it
        # armed and never answered for, and ``judge`` reads an open record as a
        # crash that already happened. A JS-context rebuild inside the alive
        # window is the ordinary way that arrives — it is what a Steam restart
        # produces — and a real crash is unaffected, because the check that saw
        # it marks its reading taken and the record stays open for this call.
        #
        # Below the readiness wait rather than above it, for the same reason in
        # the other direction: that wait can end in a return, and answering
        # above it would throw the last injection's pending verdict away for an
        # injection that never happened.
        await self._abandon_alive_check()

        fingerprint = await self._fingerprint(choice.files)
        verdict = self._watchdog.judge(fingerprint)
        if not verdict.may_inject:
            self._logger.error(f"inject: {verdict.line}")
            self._stopped = True
            return False
        if verdict.line:
            self._logger.warning(f"inject: {verdict.line}")

        witness = len(pages_besides(await self._targets_now(), target.id))
        takedowns = self._takedowns
        self._watchdog.arm(fingerprint)

        self._logger.info(f"inject: loading {', '.join(choice.files)} — {choice.because}")
        await self._bootstrap(connection, choice, fingerprint.steam)
        self._alive_check = asyncio.create_task(self._check_still_alive(target.id, witness, takedowns))
        return True

    async def _choose(self) -> BundleChoice:
        port = self._setup.decky_port
        if not await decky_loader_is_serving(port):
            return choose_bundles(None)
        decky = await read_decky_age(port)
        if decky.age is DeckyAge.UNKNOWN and decky.trouble not in self._decky_troubles_said:
            self._decky_troubles_said.add(decky.trouble)
            self._logger.warning(
                f"inject: cannot tell how old the Decky Loader that is serving is ({decky.why}); waiting for its "
                f"interface as for a current one"
            )
        return choose_bundles(decky.age)

    async def _refuse(self, connection: CdpConnection, choice: BundleChoice) -> None:
        """Tell the user why nothing is loaded; the marker keeps this context from being asked again."""
        self._logger.warning(f"inject: loading nothing — {choice.because}. Update Decky Loader or remove it")
        steam = await asyncio.get_running_loop().run_in_executor(None, read_steam_build, self._setup.user_home)
        await self._bootstrap(connection, choice, steam or "")

    async def _bootstrap(self, connection: CdpConnection, choice: BundleChoice, steam: str) -> None:
        """Evaluate the bootstrap for *choice*, answer what it asks meanwhile, and report how it went."""
        binding = await self._install_the_cards_callback(connection)
        source = build_bootstrap(
            build_facts(
                instance=self._instance,
                kind=choice.kind,
                version=self._setup.version,
                steam_build=steam,
                log_path=self._log_path,
                urls=tuple(self._asset_url(name) for name in choice.files),
                globals_at=choice.globals_at,
                token=self._token,
                binding=binding,
            )
        )
        self._outcome_owed = True
        try:
            async with asyncio.timeout(EVALUATE_TIMEOUT_SECONDS):
                answer = await self._evaluate_answering_scopes(connection, source, choice)
        except (CdpConnectionLost, CdpUnavailableError, TimeoutError) as exc:
            self._logger.warning(
                f"inject: nothing was heard back from the load ({type(exc).__name__}: {exc}), so its outcome is "
                f"unknown; asking for it when Steam is attached to again"
            )
            raise
        await self._settle(connection, answer)

    async def _settle(self, connection: CdpConnection, answer: dict[str, Any]) -> None:
        self._outcome_owed = False
        self._card_is_up = self._report(answer)
        if self._card_is_up:
            await self._listen_for_a_press(connection)

    async def _take_up_the_earlier_load(self, connection: CdpConnection) -> None:
        """Learn how this process's load of this context went, if that is owed, and hear its card on *connection*."""
        if self._outcome_owed:
            await self._install_the_cards_callback(connection)
            try:
                async with asyncio.timeout(EVALUATE_TIMEOUT_SECONDS):
                    answer = await connection.call(
                        _EVALUATE,
                        {"expression": outcome_expression(MARKER), "awaitPromise": True, "returnByValue": True},
                    )
            except (CdpUnavailableError, TimeoutError) as exc:
                self._outcome_owed = False
                self._logger.warning(
                    f"inject: the earlier load did not say how it went ({type(exc).__name__}: {exc}); not asking "
                    f"again. If Tender's panel is missing, restart Steam"
                )
                return
            say_what_the_page_got(self._logger, _ledger_in(answer), {})
            await self._settle(connection, answer)
        elif self._card_is_up:
            await self._install_the_cards_callback(connection)
            await self._listen_for_a_press(connection)

    async def _evaluate_answering_scopes(
        self, connection: CdpConnection, source: str, choice: BundleChoice
    ) -> dict[str, Any]:
        """Evaluate *source*, reading Steam's module scopes for it meanwhile where it installs the globals."""
        loading = asyncio.ensure_future(
            connection.call(_EVALUATE, {"expression": source, "awaitPromise": True, "returnByValue": True})
        )
        # Created second, so the bootstrap is on the wire first: a task writes its
        # command before it first suspends, and tasks start in the order they are made.
        reader = ModuleScopeReader(connection, self._logger)
        reading = asyncio.ensure_future(reader.answer_the_page()) if choice.globals_at is not None else None
        try:
            answer = await loading
            if reading is not None:
                # The page closed its desk before it answered, so this is the tidying up.
                await asyncio.wait({reading}, timeout=COMMAND_TIMEOUT_SECONDS)
            say_what_the_page_got(self._logger, _ledger_in(answer), reader.failures)
            return answer
        finally:
            loading.cancel()
            if reading is not None:
                reading.cancel()
                (ended,) = await asyncio.gather(reading, return_exceptions=True)
                if isinstance(ended, Exception):
                    self._logger.error("inject: reading Steam's module scopes failed unexpectedly", exc_info=ended)

    async def _install_the_cards_callback(self, connection: CdpConnection) -> str:
        """Put the card's one callback on the page; answer its name, or ``""``.

        Installed BEFORE the source that may draw the card is evaluated, so the
        button is wired from the moment it exists — and re-installed on every
        injection rather than once per attachment, because whether a binding
        survives a JS-context rebuild is not established here. Adding one that
        survived costs a round trip; missing one costs the card its only button.
        """
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
                await connection.call("Runtime.addBinding", {"name": STOP_BINDING})
        except (CdpUnavailableError, TimeoutError) as exc:
            self._logger.info(f"inject: the debugger refused the card's callback ({exc}); it will draw no button")
            return ""
        return STOP_BINDING

    async def _listen_for_a_press(self, connection: CdpConnection) -> None:
        """Turn on the domain whose event carries a press — only once a card is up.

        ``Runtime.bindingCalled`` is a Runtime event, so it arrives only while
        that domain is enabled, and enabling it turns on every other Runtime
        event for this connection as well. That cost is paid where it is worth
        paying: after a load that failed, where the card is the only thing left
        to act on, and never on the path where the panel came up.
        """
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
                await connection.call("Runtime.enable")
        except (CdpUnavailableError, TimeoutError) as exc:
            # The one state this design calls worse than no button: it is drawn,
            # because the binding went on, and a press reaches nothing. Taking
            # the button back is POSSIBLE — ``Runtime.evaluate`` needs no enabled
            # domain, which is why every other evaluate here works without one —
            # and it is not worth doing: a second round trip on a connection
            # this very refusal suggests is going, to reach a card that keeps no
            # handle for one to find. So the log says it instead, and names the
            # way out, which is not inside Steam either.
            self._logger.warning(
                f"inject: the load-failure card is up and its button cannot reach this backend ({exc}); pressing it "
                f"will only take the card off the screen. To stop the attempts, restart this backend with "
                f"{INJECT_ENV}={INJECT_OFF}."
            )

    async def _wait_until_ready(self, connection: CdpConnection, conditions: tuple[str, ...]) -> tuple[str, ...]:
        """Poll *conditions* until the page meets them all; answer the ones it did not before the window closed."""
        missing = conditions
        asked = {"expression": f"[{', '.join(conditions)}]", "returnByValue": True}
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(READY_WINDOW_SECONDS):
                while True:
                    met = _value_of(await connection.call(_EVALUATE, asked))
                    if isinstance(met, list) and len(met) == len(conditions):
                        missing = tuple(one for one, holds in zip(conditions, met, strict=True) if holds is not True)
                    if not missing:
                        break
                    await asyncio.sleep(READY_POLL_SECONDS)
        return missing

    async def _fingerprint(self, files: tuple[str, ...]) -> Fingerprint:
        """The three readings whose change lets a stopped injector start again."""
        loop = asyncio.get_running_loop()
        digest = await loop.run_in_executor(None, bundle_digest, self._setup.static_root, files)
        steam = await loop.run_in_executor(None, read_steam_build, self._setup.user_home)
        return Fingerprint(tender=self._setup.version, bundle=digest, steam=steam or "")

    def _report(self, answer: dict[str, Any]) -> bool:
        """Say what the evaluated bootstrap answered; is a card that can stop the loading now on screen?

        Its own failure path draws the card that explains the state to the user,
        so what is wanted here is the sentence for the log — and the bootstrap
        has already taken the token out of it.
        """
        if "exceptionDetails" in answer:
            self._logger.error(f"inject: the bootstrap could not be evaluated: {answer['exceptionDetails']}")
            return False
        value = _value_of(answer)
        if not isinstance(value, dict):
            self._logger.error(f"inject: the bootstrap answered something unreadable: {value!r}")
            return False
        shown = (
            "the load-failure card is up"
            if value.get("shown")
            else "and the load-failure card could not be drawn either"
        )
        if value.get("unreachable"):
            self._logger.error(
                f"inject: the panel is loaded without a Quick Access entry it needs ({shown}): {value.get('reason')}"
            )
            return False
        if value.get("ok"):
            if value.get("already"):
                self._logger.info("inject: this context already carries the panel")
            else:
                self._logger.info("inject: the panel is loaded")
            return False
        self._logger.error(f"inject: the panel did not load ({shown}): {value.get('reason')}")
        return bool(value.get("shown"))

    # -- did the interface survive it? ----------------------------------------

    async def _check_still_alive(self, target_id: str, witness: int, takedowns: int) -> None:
        """After a pause, decide whether the interface survived this injection.

        Three answers, and two of them close the record. The interface is there:
        clear it. The debugger cannot be asked any more, there was nothing to
        lose in the first place, or this process took the interface down itself
        since *takedowns* was read: close it without counting, because the crash
        this guards against is specific — every other page target goes at once
        while the debugger keeps answering — and a run in which that could not be
        observed says nothing. Otherwise the record stays open, and the next
        attempt reads it as the crash it is.
        """
        await asyncio.sleep(ALIVE_AFTER_SECONDS)
        if self._takedowns != takedowns:
            self._logger.info(
                "inject: this backend took Steam's interface down itself after loading the panel; this load is not "
                "counted as a crash"
            )
            self._watchdog.inconclusive()
            return
        try:
            targets = await self._targets_now()
        except CdpUnavailableError:
            self._logger.info("inject: the debugger stopped answering; this injection is not judged")
            self._watchdog.inconclusive()
            return
        if witness == 0:
            self._logger.info(
                "inject: nothing but the renderer was open when the panel was loaded; this injection is not judged"
            )
            self._watchdog.inconclusive()
            return
        if pages_besides(targets, target_id):
            self._watchdog.survived()
            return
        self._watchdog.stays_open()
        self._logger.error(
            f"inject: Steam's interface is gone — {witness} page(s) were open when the panel was loaded and none "
            f"are now. The record stays open; two in a row and Tender stops loading the panel."
        )

    async def _targets_now(self) -> tuple[Target, ...]:
        """The debugger's current target list."""
        return await list_targets(self._setup.debugger_port)

    async def _abandon_alive_check(self) -> None:
        """Drop a pending alive check and close a record nobody answered for.

        The record rather than the task is what decides: an injection can be
        interrupted after the record is armed and before the check that answers
        for it exists, and a record left open there would be read as a crash at
        the next start. Nothing was observed, so nothing is claimed — and a
        reading that was taken is left exactly as it left it.
        """
        check, self._alive_check = self._alive_check, None
        if check is not None and not check.done():
            check.cancel()
            await asyncio.gather(check, return_exceptions=True)
        if self._watchdog.armed:
            self._watchdog.inconclusive()


def _is_the_stop_press(event: dict[str, Any]) -> bool:
    """Is this ``Runtime.bindingCalled`` the card's button and nothing else?

    The connection carries every Runtime event once the domain is on, so the
    name AND the word the button sends are both checked: a page that happened to
    call a function of the same name with something else is not this press.
    """
    params = event.get("params")
    if not isinstance(params, dict):
        return False
    return params.get("name") == STOP_BINDING and params.get("payload") == STOP_PAYLOAD


def _ledger_in(answer: dict[str, Any]) -> object:
    """The desk's count of what the page got, off a bootstrap's *answer*; ``None`` where it carries none."""
    value = _value_of(answer)
    return value.get("scopes") if isinstance(value, dict) else None


def _value_of(answer: dict[str, Any]) -> Any:
    """The value a ``Runtime.evaluate`` answered with, or ``None``."""
    result = answer.get("result")
    return result.get("value") if isinstance(result, dict) else None
