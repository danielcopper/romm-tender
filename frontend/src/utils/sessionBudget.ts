/**
 * Session-budget card decisions, wording, memory-level classification, and
 * memory-reading formatters; colour mapping stays with each surface.
 */

import type { SyncButton } from "./syncResume";

/**
 * Live renderer RSS (KB) above which a completed run recommends a Steam restart.
 * Matches backend ``domain.session_budget.POST_RUN_ADVISORY_KB``.
 */
export const HIGH_HEAP_KB = 1_800_000;

/** Format a KB reading as one-decimal decimal GB (1 GB = 1e6 KB). */
export function formatGb(kb: number): string {
  return `${(kb / 1_000_000).toFixed(1)} GB`;
}

/**
 * Format a signed KB delta as a one-decimal, unit-less decimal-GB string with an
 * explicit ``+``/``-`` sign (zero reads ``+0.0``). The GB unit is dropped because
 * callers render it alongside a unit-carrying live reading.
 */
export function formatSignedGb(kb: number): string {
  const gb = kb / 1_000_000;
  return `${gb >= 0 ? "+" : "-"}${Math.abs(gb).toFixed(1)}`;
}

export type MemoryLevel = "full" | "high" | "fine";

/**
 * Classify a live memory reading against backend-supplied thresholds: ``full``
 * at or above the pause ceiling, ``high`` strictly above the advisory floor
 * (matching the high-heap card and backend advisory), else ``fine``.
 */
export function memoryLevel(rssKb: number, warnKb: number, ceilingKb: number): MemoryLevel {
  if (rssKb >= ceilingKb) return "full";
  if (rssKb > warnKb) return "high";
  return "fine";
}

export interface SessionBudgetCardInput {
  /** ``stats.last_attempt?.status`` — ``"paused"`` selects the paused card. */
  lastAttemptStatus?: string | undefined;
  /**
   * The sync button this card points the user at. Required and deliberately not
   * defaulted so the card cannot guess a label that disagrees with the page.
   * Pausedness and resumability are independent — a paused run stays paused after
   * Force Full Sync, with nothing left to resume from — so this does not replace
   * {@link lastAttemptStatus}.
   */
  syncButton: SyncButton;
  /** Live renderer RSS in KB from ``get_session_budget_status``; ``null`` when unreadable. */
  rssKb: number | null;
  /**
   * ``resume_ready`` from ``get_session_budget_status`` — ``true`` once live RSS
   * is low enough that resuming a paused run would proceed (e.g. after a Steam
   * restart), flipping the paused card to ready-to-continue guidance and
   * withdrawing the restart offer.
   */
  resumeReady?: boolean | null | undefined;
  /**
   * ``run_done_items`` from ``get_session_budget_status`` — games completed in the
   * paused run. Absent/``null`` after a backend restart (in-memory counters), which
   * drops the progress sentence.
   */
  runDoneItems?: number | null | undefined;
  /** ``run_total_items`` — denominator of {@link runDoneItems}; the sentence needs both. */
  runTotalItems?: number | null | undefined;
}

export interface SessionBudgetCard {
  kind: "paused" | "high-heap";
  title: string;
  body: string;
  offersRestart: boolean;
}

export const RESTART_STEAM_LABEL = "Restart Steam now";

/** Explanation shown when restarting Steam is blocked by a running game. */
export const RESTART_BLOCKED_BY_GAME = "Close your running game first — restarting Steam would close it.";

/**
 * Decide which session-budget card to show: the paused card while the last run
 * is ``paused``, or the high-heap card when live renderer RSS exceeds
 * {@link HIGH_HEAP_KB} after a non-paused run. A paused run takes precedence.
 * Returns ``null`` when neither applies; when ``rssKb`` is ``null`` the live
 * number is omitted while the paused guidance stays.
 */
export function sessionBudgetCard({
  lastAttemptStatus,
  syncButton,
  rssKb,
  resumeReady,
  runDoneItems,
  runTotalItems,
}: SessionBudgetCardInput): SessionBudgetCard | null {
  if (lastAttemptStatus !== "paused") {
    if (rssKb != null && rssKb > HIGH_HEAP_KB) {
      return {
        kind: "high-heap",
        title: "Steam memory is high",
        body: `Steam memory is high: ${formatGb(rssKb)} of 2.4 GB — restart Steam before further large syncs.`,
        offersRestart: true,
      };
    }
    return null;
  }

  const memoryFreedForResume = resumeReady === true;

  const liveReadingSuffix = rssKb != null ? ` (${formatGb(rssKb)})` : "";
  // Drop the progress sentence when backend in-memory counts were wiped, total
  // is zero, or nothing can be resumed (e.g. after Force Full Sync cleared
  // completion stamps, where claiming games are done would promise a false head
  // start).
  const progressSentence =
    syncButton.resumes && runDoneItems != null && runTotalItems != null && runTotalItems > 0
      ? ` ${runDoneItems} of ${runTotalItems} games done.`
      : "";
  // Both branches quote a pressable button name from the page rather than
  // reconstructing one.
  const pressInstruction = syncButton.resumes
    ? `Press ${syncButton.label} to continue.`
    : `Press ${syncButton.label} to start over.`;
  return {
    kind: "paused",
    title: "Sync paused",
    body: memoryFreedForResume
      ? `Steam memory is free again${liveReadingSuffix}.${progressSentence} ${pressInstruction}`
      : `Steam memory is full${liveReadingSuffix}.${progressSentence} Restart Steam, then ${syncButton.label}.`,
    offersRestart: !memoryFreedForResume,
  };
}
