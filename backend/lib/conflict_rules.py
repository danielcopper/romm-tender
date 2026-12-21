"""The conflict rules a use case checks at its entry (GLOSSARY.md → Conflict rules), and the refusals they raise.

A use case names the endpoint it serves as the label, so the prune conflicts
name the holder in their log lines. The rule-coverage tests
(``tests/_conflict_rules.py``) read each ``hold`` and ``hold_start`` call's label
and rule keywords from the source, so both are written as literals.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from lib.errors import Refused

if TYPE_CHECKING:
    import asyncio
    from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping

    from lib.prune_conflicts import PruneConflicts

# Public because the sync engine raises these two refusals too.
UPDATE_MESSAGE = "Tender is installing an update and will restart in a moment."
MIGRATION_MESSAGE = "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss."
_SYNC_MESSAGE = "A library sync is in progress — wait for it to finish or cancel it first."
_PRUNE_ACTIVE_MESSAGE = "A removed-game cleanup is in progress; wait for it to finish before changing local game data."


class ConflictRuleSet:
    """Checks the conflict rules a use case names, in their pinned order, and takes and gives back its leases."""

    def __init__(
        self,
        *,
        prune_conflicts: PruneConflicts,
        update_in_progress: Callable[[], bool],
        folder_rule_refusal: Callable[[], Refused | None],
        migration_pending: Callable[[], bool],
        sync_in_flight: Callable[[], bool],
    ) -> None:
        self._prune_conflicts = prune_conflicts
        self._update_in_progress = update_in_progress
        self._folder_rule_refusal = folder_rule_refusal
        self._migration_pending = migration_pending
        self._sync_in_flight = sync_in_flight

    @contextlib.asynccontextmanager
    async def hold(
        self,
        label: str,
        *,
        update: bool = False,
        folder: bool = False,
        migration: bool = False,
        sync: bool = False,
        prune: bool = False,
        refusal_details: Mapping[str, Any] | None = None,
    ) -> AsyncGenerator[None]:
        """Check the named rules for *label* and hold what they need for the block.

        Raises the ``Refused`` of the first named rule that holds, so the block
        does not run, and a refused call registers nothing. Every refusal it
        raises carries *refusal_details*, so a caller whose own refusals carry
        details — a save sync's, ``.claude/rules/endpoints.md`` names them —
        answers these with them too. With ``prune`` the block runs under an
        operation named *label*, registered in the same lock hold as the check
        and released when the block ends, however it ends. The update and the
        folder rule are asked once more after the registration: an install
        pressed while it waited for the lock saw no operation, and would
        otherwise stop this process under the block; a change of the folder's
        place that began meanwhile would leave the block writing into either
        folder.
        """
        details = dict(refusal_details or {})
        self._refuse_on_first_rule(update=update, folder=folder, migration=migration, sync=sync, details=details)
        if not prune:
            yield
            return
        registration = await self._prune_conflicts.hold_operation(label)
        if registration is None:
            raise Refused("prune_active", _PRUNE_ACTIVE_MESSAGE, **details)
        try:
            self._refuse_on_first_rule(update=update, folder=folder, migration=False, sync=False, details=details)
        except BaseException:
            await self._prune_conflicts.release_operation(registration)
            raise
        try:
            yield
        finally:
            await self._prune_conflicts.release_operation(registration)

    @contextlib.asynccontextmanager
    async def hold_start(
        self,
        label: str,
        *,
        update: bool = False,
        folder: bool = False,
        migration: bool = False,
        sync: bool = False,
    ) -> AsyncGenerator[None]:
        """Reserve a cleanup's exclusive start for *label*, then check the named rules, and hold the reservation.

        Raises the ``Refused`` of the first rule that holds, so the block does
        not run. The reservation is taken first: it refuses every conflicting
        endpoint from that moment on, so a sync cannot start between the sync
        rule's answer and the reservation. A reservation refused while an
        operation or a lease is held raises ``operation_active``; an update,
        folder, migration or sync refusal, like anything else a rule raises, gives the
        reservation back before it propagates, so a refused start leaves no
        claim. Otherwise the reservation is given back when the block ends,
        however it ends.
        """
        message = await self._prune_conflicts.reserve_start(label)
        if message is not None:
            raise Refused("operation_active", message)
        try:
            self._refuse_on_first_rule(update=update, folder=folder, migration=migration, sync=sync, details={})
        except BaseException:
            self._prune_conflicts.release_reservation()
            raise
        try:
            yield
        finally:
            self._prune_conflicts.release_reservation()

    def _refuse_on_first_rule(
        self, *, update: bool, folder: bool, migration: bool, sync: bool, details: dict[str, Any]
    ) -> None:
        if update and self._update_in_progress():
            raise Refused("blocked_by_update", UPDATE_MESSAGE, **details)
        if folder:
            refusal = self._folder_rule_refusal()
            if refusal is not None:
                if details:
                    # The folder reading builds a fresh refusal on every call
                    # (TenderFolderService.folder_rule_refusal), so rebinding
                    # its details reaches no other caller.
                    refusal.details = {**refusal.details, **details}
                raise refusal
        if migration and self._migration_pending():
            raise Refused("blocked_by_migration", MIGRATION_MESSAGE, **details)
        if sync and self._sync_in_flight():
            raise Refused("sync_active", _SYNC_MESSAGE, **details)

    async def hold_until_done(self, task: asyncio.Task[Any], label: str) -> None:
        """Hold an operation named *label* until *task* ends — detached work a use case started.

        Checks no rule: call it inside the ``hold(..., prune=True)`` block that
        started *task*, so the operation is registered before that block's own
        is released and no cleanup can start in between.
        """
        await self._prune_conflicts.hold_until_done(task, label)

    async def acquire_lease(self, key: str) -> str:
        """Take a lease under *key* for Steam writes the frontend makes after the call or the event; answer its token.

        Checks no rule, so call it where no cleanup can start before the lease
        is held: inside the ``hold(..., prune=True)`` block of the call whose
        answer carries the token, or, for an event, while something else still
        refuses a cleanup's start — the library sync emits ``sync_complete``
        and ``sync_stale`` before its run ends, and the sync rule refuses
        ``start_prune`` until then.
        """
        return await self._prune_conflicts.acquire_lease(key)

    async def release_lease(self, token: str) -> None:
        """Release the lease *token* names; an unknown or expired token changes nothing."""
        await self._prune_conflicts.release_lease(token)

    async def renew_lease(self, token: str) -> bool:
        """Extend the live lease *token* names; ``False`` when it is unknown or has expired."""
        return await self._prune_conflicts.renew_lease(token)

    async def wait_for_lease_end(self, token: str) -> None:
        """Return once the lease *token* names is released, disowned or past its deadline; at once if it is gone."""
        await self._prune_conflicts.wait_for_lease_end(token)

    async def release_orphaned_leases(self) -> int:
        """Drop every lease a frontend holds, and answer how many there were."""
        return await self._prune_conflicts.release_orphaned_leases()

    async def emit_under_lease(self, key: str, emit_with: Callable[[str], Awaitable[bool]]) -> bool:
        """Take a lease under *key* and emit through *emit_with*, which puts its token in ``prune_lease_token``.

        For an event whose Steam writes the frontend makes after the backend's
        part is over. Checks no rule, like :meth:`acquire_lease`, so the caller
        keeps a cleanup from starting across it: by calling it while something
        else still refuses a cleanup's start, or by being stopped before a
        cleanup reserves its start, as the shortcut artwork job is. *emit_with* is
        the emit itself, written at the call site as a literal
        ``self._emit("<event>", …)`` so ``scripts/check_event_parity.py`` sees
        the event. Answers whether anybody heard it; the lease is released
        again when the emit raises or nobody heard the event, since no frontend
        holds its token then to release it.
        """
        token = await self.acquire_lease(key)
        try:
            heard = await emit_with(token)
        except BaseException:
            await self.release_lease(token)
            raise
        if not heard:
            await self.release_lease(token)
        return heard
