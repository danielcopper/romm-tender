"""Reading the scopes of Steam's modules for the page, over the debugger.

Contract: while the bootstrap runs, answer each function it hands over with the
scope of the module that function was declared in. Steam exports few of its
components, so what the panel searches is what its modules DECLARE, and a page
has no way to read that about itself: V8 shows it to a debugger alone, as a
function's ``[[Scopes]]``. This backend holds a debugger connection already, so
it is the one that asks.

The page cannot call out, so it is asked: :data:`DESK_SOURCE` parks each function
under a key and answers :data:`NEXT_EXPRESSION` with the keys that came in, and the answers
go back by reference, never by value — a scope is thousands of live objects of
Steam's and none of it leaves the page.

**A scope that cannot be read costs that scope alone.** Every way one can fail is
an answer of "none" for its key, and the page has a deadline of its own for the
whole of it, so neither a slow debugger nor this side falling silent can hold the
panel up past :data:`BUDGET_SECONDS`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import TYPE_CHECKING, Any

from host.inject.cdp import CdpConnection, CdpConnectionLost, CdpUnavailableError

if TYPE_CHECKING:
    import logging
    from collections.abc import Mapping

DESK = "__TENDER_MODULE_SCOPES"

# Both run inside the injector's ``EVALUATE_TIMEOUT_SECONDS``, which the panel's
# own start-up shares.
BUDGET_SECONDS = 20.0
ONE_SCOPE_SECONDS = 5.0

# ``@decky/ui`` 5.0.4 (``dist/module-system.js``, ``processScope``) offers a
# module's exported functions one after the other until one has a scope, with no
# end to it. A module where this many had none is given up on.
ATTEMPTS_PER_MODULE = 10

_OBJECT_GROUP = "tender-module-scopes"

# How V8 names the scope of an ES module in a function's ``[[Scopes]]``. The
# others there are its closures and the global one.
_MODULE_SCOPE = "Module"

# V8 hands a scope back to the page as an object holding the variables under
# ``object``, which is the shape ``initModules`` reads one from.
DESK_SOURCE = """
  const openTheDesk = (attemptsPerModule, budgetMs) => {
    const parked = new Map();
    const attempts = new Map();
    const read = new Set();
    let started = null;
    let took = 0;
    let overran = false;
    let arrived = [];
    let asking = null;
    let closed = false;
    let deadline = null;
    let last = 0;
    const answerTheAsker = () => {
      if (asking && (arrived.length > 0 || closed)) {
        asking(arrived.length > 0 ? arrived : null);
        asking = null;
        arrived = [];
      }
    };
    const give = (key, scope) => {
      const waiting = parked.get(key);
      parked.delete(key);
      if (waiting) {
        if (scope) {
          read.add(waiting.file);
        }
        waiting.answer(scope);
      }
    };
    const close = () => {
      if (closed) {
        return;
      }
      closed = true;
      took = started === null ? 0 : Date.now() - started;
      clearTimeout(deadline);
      arrived = [];
      for (const key of [...parked.keys()]) {
        give(key);
      }
      answerTheAsker();
    };
    const runOut = () => {
      overran = true;
      close();
    };
    const resolve = (declared, path) => {
      const file = String(path);
      const tried = attempts.get(file) || 0;
      attempts.set(file, tried + 1);
      if (closed || tried >= attemptsPerModule) {
        return undefined;
      }
      if (started === null) {
        started = Date.now();
        deadline = setTimeout(runOut, budgetMs);
      }
      last += 1;
      const key = String(last);
      return new Promise((answer) => {
        parked.set(key, { declared, file, answer });
        arrived.push({ key, file });
        answerTheAsker();
      });
    };
    const unread = () => [...attempts.keys()].filter((file) => !read.has(file));
    const ledger = () => ({ read: read.size, unreadFiles: unread(), overran, seconds: took / 1000 });
    const next = () => new Promise((answer) => {
      asking = answer;
      answerTheAsker();
    });
    return { resolve, next, give, close, unread, ledger, declared: (key) => parked.get(key)?.declared };
  };
"""


# Answers the keys that came in since the last time, once there are any, and
# ``null`` when there will be none.
NEXT_EXPRESSION = f"window[{json.dumps(DESK)}]?.next() ?? null"


def _declared(key: str) -> str:
    return f"window[{json.dumps(DESK)}]?.declared({json.dumps(key)})"


def _give_nothing(key: str) -> str:
    return f"window[{json.dumps(DESK)}]?.give({json.dumps(key)})"


def _give(key: str) -> str:
    """The function called ON a scope, which hands that scope to the page's waiter."""
    return f"function () {{ window[{json.dumps(DESK)}]?.give({json.dumps(key)}, this); }}"


class ModuleScopeReader:
    """Answers one bootstrap's questions about the scopes of Steam's modules."""

    def __init__(self, connection: CdpConnection, logger: logging.Logger) -> None:
        self._connection = connection
        self._logger = logger
        self._failures: dict[str, str] = {}

    @property
    def failures(self) -> Mapping[str, str]:
        """Why a function gave no scope, by its module's file; the module may have been read through another."""
        return self._failures

    async def answer_the_page(self) -> None:
        """Answer until the page closes its desk; never raises for what the debugger does.

        The bootstrap has to be on the wire before this is entered: a page
        without a desk is one that asks for nothing.
        """
        async with asyncio.TaskGroup() as answering:
            while (asked := await self._next()) is not None:
                for key, file in asked:
                    answering.create_task(self._answer(key, file))
        with contextlib.suppress(CdpConnectionLost, CdpUnavailableError, TimeoutError):
            async with asyncio.timeout(ONE_SCOPE_SECONDS):
                await self._connection.call("Runtime.releaseObjectGroup", {"objectGroup": _OBJECT_GROUP})

    async def _next(self) -> list[tuple[str, str]] | None:
        try:
            answer = await self._connection.call(
                "Runtime.evaluate", {"expression": NEXT_EXPRESSION, "awaitPromise": True, "returnByValue": True}
            )
        except (CdpConnectionLost, CdpUnavailableError) as exc:
            return self._stop_asking(str(exc))
        if "exceptionDetails" in answer:
            return self._stop_asking(f"the page threw: {answer['exceptionDetails']}")
        asked = _object(answer.get("result")).get("value")
        if asked is None:
            return None
        if not isinstance(asked, list):
            return self._stop_asking(f"the page answered {asked!r}")
        return [(str(_object(one).get("key")), str(_object(one).get("file"))) for one in asked]

    def _stop_asking(self, why: str) -> None:
        self._logger.warning(
            f"inject: the page could not be asked which of Steam's modules it needs read ({why}); it goes without the "
            f"scopes it has not been given"
        )

    async def _answer(self, key: str, file: str) -> None:
        """Hand the page the scope *key* stands for, or nothing where it cannot be read."""
        try:
            async with asyncio.timeout(ONE_SCOPE_SECONDS):
                why = await self._hand_over(key)
        except TimeoutError:
            why = f"no answer within {ONE_SCOPE_SECONDS:g}s"
        except CdpUnavailableError as exc:
            why = str(exc)
        except CdpConnectionLost:
            return
        except Exception as exc:
            self._logger.exception(f"inject: reading the scope of {file} failed unexpectedly")
            why = f"an unexpected {type(exc).__name__}"
        if why is None:
            return
        self._failures[file] = why
        with contextlib.suppress(CdpConnectionLost, CdpUnavailableError, TimeoutError):
            async with asyncio.timeout(ONE_SCOPE_SECONDS):
                await self._connection.call("Runtime.evaluate", {"expression": _give_nothing(key)})

    async def _hand_over(self, key: str) -> str | None:
        """Read one scope and give it to the page; answers why there was none."""
        declared = await self._connection.call(
            "Runtime.evaluate", {"expression": _declared(key), "objectGroup": _OBJECT_GROUP}
        )
        function_id = _object(declared.get("result")).get("objectId")
        if not isinstance(function_id, str):
            return "the page no longer holds the function"
        scopes_id = _id_of_value(await self._properties(function_id, "internalProperties"), "[[Scopes]]")
        if scopes_id is None:
            return "the function shows no scopes"
        scope_id = next(
            (
                value["objectId"]
                for row in await self._properties(scopes_id, "result")
                if (value := _object(_object(row).get("value"))).get("description") == _MODULE_SCOPE
                and isinstance(value.get("objectId"), str)
            ),
            None,
        )
        if scope_id is None:
            return "the function was not declared in a module"
        given = await self._connection.call(
            "Runtime.callFunctionOn", {"functionDeclaration": _give(key), "objectId": scope_id}
        )
        return "the page would not take the scope" if "exceptionDetails" in given else None

    async def _properties(self, object_id: str, which: str) -> list[Any]:
        answer = await self._connection.call("Runtime.getProperties", {"objectId": object_id, "ownProperties": True})
        rows = answer.get(which)
        return rows if isinstance(rows, list) else []


def say_what_the_page_got(logger: logging.Logger, ledger: object, failures: Mapping[str, str]) -> None:
    if not isinstance(ledger, dict):
        return
    unread = [str(file) for file in ledger.get("unreadFiles") or ()]
    if ledger.get("read"):
        logger.info(
            f"inject: read the scopes of {ledger['read']} of Steam's modules in {ledger.get('seconds', 0):.1f}s"
        )
    else:
        logger.warning("inject: read the scope of none of Steam's modules, so the panel can find nothing they declare")
    if ledger.get("overran"):
        logger.warning(
            f"inject: the page stopped waiting for Steam's modules after its limit of {BUDGET_SECONDS:g}s; what was "
            f"not read by then is missing"
        )
    if unread:
        otherwise = "the page had stopped waiting for it" if ledger.get("overran") else "no answer reached the page"
        named = "; ".join(f"{file}: {failures.get(file, otherwise)}" for file in sorted(unread))
        logger.warning(
            f"inject: {len(unread)} of Steam's modules went without their scope, so what they declare is missing from "
            f"the panel's searches — {named}"
        )
    not_imported = sorted(str(file) for file in ledger.get("notImported") or ())
    if not_imported:
        logger.warning(
            f"inject: {len(not_imported)} of Steam's modules could not be imported, so what they declare and export is "
            f"missing from the panel's searches — {', '.join(not_imported)}"
        )


def _object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _id_of_value(rows: list[Any], name: str) -> str | None:
    """The object id of the value the row called *name* carries."""
    for row in rows:
        if _object(row).get("name") == name:
            found = _object(_object(row).get("value")).get("objectId")
            return found if isinstance(found, str) else None
    return None
