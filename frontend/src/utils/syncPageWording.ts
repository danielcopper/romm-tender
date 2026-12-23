/**
 * Headings, labels, and text formatters for the Sync page. Action status lines
 * live in `useSyncPage.ts`, session-budget card sentences in `sessionBudget.ts`,
 * and the start button's label in `syncResume.ts`.
 */

import type { SyncPreviewSummary, SyncProgress, SyncRunRecord, SyncStage } from "../types";
import { pluralize } from "./pluralize";
import type { RunUnit } from "./runUnitsStore";
import { formatDuration, formatTimeRemaining } from "./syncEstimate";
import type { SyncRunView } from "./syncRunView";

// ── Section headings ──

export const PREVIEW_HEADING = "Preview";
export const RUN_HEADING = "Sync running";
export const OPTIONS_HEADING = "Options";
export const MEMORY_HEADING = "Steam memory";
export const RUNS_HEADING = "Last runs";

// ── Idle state ──

/** Quotes the live start button name so the line cannot name an absent control. */
export function idleLine(skipPreview: boolean, startLabel: string): string {
  return skipPreview
    ? `Nothing is waiting to be applied. Skip preview is on, so ${startLabel} applies changes without showing them first.`
    : "Nothing is waiting to be applied. Start a preview to see what would change.";
}

// ── Preview ──

export const APPLY_SYNC_LABEL = "Apply Sync";
export const REFRESH_LABEL = "Refresh";
export const CANCEL_PREVIEW_LABEL = "Cancel";

export const FULL_RESYNC_LINE = "Full re-sync — all platforms re-fetched.";
export const PREVIEW_EXPIRED_LINE = "This preview is too old to apply. Refresh works out a fresh one.";
export const PREVIEW_COLUMN_NAMES = ["Platform", "New", "Updated", "Removed"] as const;

/** Shown where per-platform rows would appear when the backend sent no split; totals still come from summary. */
export const MISSING_BREAKDOWN_LINE = "Your server did not send the per-platform split, so only the totals are shown.";

/**
 * Note on a platform row absent from the run's platform list (toggle off,
 * removed from RomM, or reached only through an enabled collection); states
 * what is known without guessing the cause.
 */
export const NOT_SYNCED_NOTE = "not synced as a platform";

/** Placeholder in game-count columns for non-game rows so rows above Total still sum to it. */
export const NO_COUNT = "—";

export const COLLECTIONS_ROW_NAME = "Collections";
export const PLATFORM_COLLECTIONS_ROW_NAME = "Platform collections";
export const TOTAL_ROW_NAME = "Total";

/** Apply duration (seconds) at or above which the preview hint appends the sleep caveat. */
const LONG_SYNC_HINT_THRESHOLD_SEC = 600;

export function previewHint(applySeconds: number): string {
  return (
    "Progress is saved about every 200 games — cancelling is safe." +
    (applySeconds >= LONG_SYNC_HINT_THRESHOLD_SEC ? " Long syncs pause during sleep; keep the Deck powered." : "")
  );
}

export const PAUSE_ADVISORY =
  "Will likely pause partway to protect Steam's memory — normal for large syncs. Restart Steam when prompted, then resume.";

/** Deadline clause for the preview heading, or `null` when the backend sent no deadline. */
export function previewDeadlineNote(expired: boolean, secondsLeft: number | null): string | null {
  if (expired) return "expired";
  if (secondsLeft === null) return null;
  return `expires in ${formatTimeRemaining(secondsLeft)}`;
}

/** Enabled scope counts ("3 platforms · 2 collections"), or empty when both are 0 (older backend). */
function formatSyncScope(s: SyncPreviewSummary): string {
  const parts: string[] = [];
  if ((s.sync_platform_count ?? 0) > 0) parts.push(pluralize(s.sync_platform_count ?? 0, "platform"));
  if ((s.sync_collection_count ?? 0) > 0) parts.push(pluralize(s.sync_collection_count ?? 0, "collection"));
  return parts.join(" · ");
}

export function previewEstimateLine(s: SyncPreviewSummary, applySeconds: number): string {
  const scope = formatSyncScope(s);
  const duration = `estimated duration ${formatDuration(applySeconds)}`;
  return scope ? `Syncing ${scope} · ${duration}` : duration;
}

/**
 * Sentence for a preview with no table rows to draw.
 *
 * `hasChanges` is `previewHasChanges` — the same predicate that enables Apply
 * Sync — so "up to date" is said only when the button is disabled, and any leg
 * without dedicated wording falls through to the generic apply line.
 */
export function emptyPreviewSentence(s: SyncPreviewSummary, hasChanges: boolean): string {
  if (!hasChanges) return "Everything is up to date.";
  const covers = s.cover_refresh_count ?? 0;
  if (covers > 0) return `No shortcut changes — ${pluralize(covers, "cover update")}.`;
  if ((s.restamp_platform_count ?? 0) + (s.restamp_collection_count ?? 0) > 0) {
    return "No shortcut changes — recording what RomM has now.";
  }
  return "No shortcut changes — there is still something to apply.";
}

function addedRemovedLine(added: string | null, removed: string | null): string | null {
  const parts: string[] = [];
  if (added !== null) parts.push(`Added: ${added}`);
  if (removed !== null) parts.push(`Removed: ${removed}`);
  return parts.length > 0 ? parts.join(" · ") : null;
}

export function collectionNames(s: SyncPreviewSummary): string | null {
  const diff = s.collection_diff;
  if (!diff) return null;
  return addedRemovedLine(
    diff.added.length > 0 ? diff.added.join(", ") : null,
    diff.removed.length > 0 ? diff.removed.join(", ") : null,
  );
}

/** Per-platform Steam collection changes; the backend sends counts without names. */
export function platformCollectionCounts(s: SyncPreviewSummary): string | null {
  const diff = s.platform_collection_diff;
  if (!diff) return null;
  return addedRemovedLine(
    diff.added_count > 0 ? String(diff.added_count) : null,
    diff.removed_count > 0 ? String(diff.removed_count) : null,
  );
}

/**
 * Collection changes stated under the totals row, which holds only game counts.
 * Without this, a collection-only preview would read "Total 0 0 0" next to an
 * enabled Apply Sync button.
 */
export function collectionChangeLine(s: SyncPreviewSummary): string | null {
  const parts: string[] = [];
  const added = s.collection_diff?.added.length ?? 0;
  const removed = s.collection_diff?.removed.length ?? 0;
  if (added > 0) parts.push(`${pluralize(added, "collection")} added`);
  if (removed > 0) parts.push(`${pluralize(removed, "collection")} removed`);
  const platform = (s.platform_collection_diff?.added_count ?? 0) + (s.platform_collection_diff?.removed_count ?? 0);
  if (platform > 0) parts.push(`${pluralize(platform, "platform collection")} changed`);
  return parts.length > 0 ? `plus ${parts.join(", ")}` : null;
}

// ── Running sync ──

export const CANCEL_SYNC_LABEL = "Cancel Sync";
export const CANCELLING_LABEL = "Cancelling…";
export const RUN_COLUMN_NAMES = ["Unit", "Status", "Result"] as const;
export const COLLECTION_UNIT_NOTE = "collection";

export function runProgressNote(run: SyncRunView): string | null {
  const stepText = run.totalSteps > 0 ? `unit ${run.step} of ${run.totalSteps}` : "";
  const parts = [stepText, run.etaText ?? ""].filter((part) => part !== "");
  return parts.length > 0 ? parts.join(" · ") : null;
}

/**
 * Fallback when the unit store is empty (the plan arrives once per run, so a
 * JS-context rebuild mid-run leaves the list empty while frames still carry
 * fine-detail text).
 */
export function noUnitsLine(run: SyncRunView): string {
  return run.hasFineDetail ? run.fineDetailText : "Per-unit detail is not available for this run.";
}

/** Unit-scoped stage wording (distinct from `stageLabel`, which describes the whole run). */
const UNIT_STAGE_TEXT: Record<SyncStage, string> = {
  discovering: "starting",
  fetching: "fetching",
  applying: "applying shortcuts",
  finalizing: "finishing",
  done: "done",
  cancelled: "stopped",
  error: "stopped",
};

export function unitStageText(stage: SyncProgress["stage"]): string {
  return stage ? UNIT_STAGE_TEXT[stage] : "working";
}

export const UNIT_DONE = "done";
export const UNIT_WAITING = "waiting";

/** Em dash covers both "nothing yet" and a wholesale incremental skip where no shortcut was written. */
export function unitOutcome(unit: RunUnit): string {
  const parts: string[] = [];
  if (unit.created > 0) parts.push(`${unit.created} added`);
  if (unit.updated > 0) parts.push(`${unit.updated} updated`);
  return parts.length > 0 ? parts.join(" · ") : NO_COUNT;
}

/**
 * Plan-time expectation for a waiting unit. `predictedSkip` is a prediction,
 * never the run's verdict (ADR-0023), so it is worded as an expectation.
 */
export function unitPlan(unit: RunUnit): string {
  if (unit.predictedSkip) return "expected to skip";
  if (unit.newShortcutCount !== null && unit.newShortcutCount > 0) return `${unit.newShortcutCount} new`;
  return unit.romCount === null ? NO_COUNT : pluralize(unit.romCount, "ROM");
}

// ── Options ──

export const SKIP_PREVIEW_LABEL = "Skip preview";
export const SKIP_PREVIEW_DESCRIPTION = "Start the sync without asking first.";
export const FORCE_FULL_SYNC_LABEL = "Force Full Sync";
export const READING_STATS = "Reading what has already been synced…";
export const FORCE_FULL_SYNC_RUNNING_NOTE = "Not while a run is in flight.";
export const FORCE_FULL_SYNC_STATS_FAILED_NOTE = "Could not read what has already been synced — this still clears it.";
export const FORCE_FULL_SYNC_NOTHING_NOTE = "No sync progress is recorded, so there is nothing to forget.";
export const FORCE_FULL_SYNC_READY_NOTE = "Forgets what was synced and rebuilds everything next run.";

export const FORCE_FULL_SYNC_CONFIRM = {
  title: "Force a full re-sync?",
  description:
    "This forgets what has already been synced, so the next run re-fetches every platform and rewrites every " +
    "shortcut. Your games stay in Steam — only Tender's record of what is already correct is cleared, which is " +
    "also what a resume would have continued from.",
  confirm: FORCE_FULL_SYNC_LABEL,
  cancel: "Cancel",
} as const;

// ── Steam memory ──

export const MEMORY_NOW_LABEL = "Now";
export const MEMORY_LAST_RUN_LABEL = "Last run";
export const MEMORY_UNAVAILABLE = "unavailable";
export const MEMORY_NOT_RECORDED = "not recorded";

// ── Last runs ──

export const RUNS_READ_FAILED = "Could not read the run history. Open the page again to try.";
export const RUNS_READING = "Reading the run history…";
export const RUNS_NONE = "No sync has run yet.";

/**
 * Format a run's start timestamp relative to today/yesterday using the local
 * clock on each call so an open page stays current.
 */
export function formatRunStart(iso: string): string {
  const started = new Date(iso);
  if (Number.isNaN(started.getTime())) return iso;
  const time = started.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const now = new Date();
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  if (sameDay(started, now)) return `Today ${time}`;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(started, yesterday)) return `Yesterday ${time}`;
  return `${started.toLocaleDateString(undefined, { month: "short", day: "numeric" })} ${time}`;
}

/**
 * Summarize a run's coverage. A `null` completed list means the run never
 * recorded completion (distinct from an empty list, which recorded completing
 * nothing); platform clauses are omitted when a run neither planned nor
 * completed any platform.
 */
function formatRunCoverage(run: SyncRunRecord): string {
  const platforms = run.platforms_completed;
  if (platforms === null) {
    return run.platforms_planned > 0 ? `${pluralize(run.platforms_planned, "platform")} planned` : "nothing recorded";
  }
  const parts: string[] = [];
  if (run.platforms_planned > 0 || platforms.length > 0) {
    parts.push(
      platforms.length === run.platforms_planned
        ? pluralize(platforms.length, "platform")
        : `${platforms.length} of ${run.platforms_planned} platforms`,
    );
  }
  const collections = run.collections_completed;
  if (collections !== null && collections.length > 0) parts.push(pluralize(collections.length, "collection"));
  return parts.length > 0 ? parts.join(" · ") : "nothing completed";
}

export function runHistorySubline(run: SyncRunRecord): string {
  return run.error === null ? formatRunCoverage(run) : `${formatRunCoverage(run)} · ${run.error}`;
}
