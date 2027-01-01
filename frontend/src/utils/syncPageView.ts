/**
 * Pure view-model derivations for the Sync page — data shapes and state flags
 * shared across surfaces without JSX or styling.
 */

import type { SyncPreview, SyncPreviewSummary, SyncProgress, SyncStats } from "../types";
import { previewHasChanges } from "./previewState";
import type { RunUnit } from "./runUnitsStore";
import {
  COLLECTIONS_ROW_NAME,
  FORCE_FULL_SYNC_NOTHING_NOTE,
  FORCE_FULL_SYNC_READY_NOTE,
  FORCE_FULL_SYNC_RUNNING_NOTE,
  FORCE_FULL_SYNC_STATS_FAILED_NOTE,
  NOT_SYNCED_NOTE,
  PLATFORM_COLLECTIONS_ROW_NAME,
  READING_STATS,
  RUNS_NONE,
  RUNS_READING,
  RUNS_READ_FAILED,
  TOTAL_ROW_NAME,
  UNIT_DONE,
  UNIT_WAITING,
  collectionChangeLine,
  collectionNames,
  emptyPreviewSentence,
  platformCollectionCounts,
  unitOutcome,
  unitPlan,
  unitStageText,
} from "./syncPageWording";
import type { SyncPageState } from "./useSyncPage";

/**
 * True when every platform in the run is re-stamped and the run carries
 * shortcut updates (`changed_count > 0`) — the Force Full Sync signal. The
 * `changed_count > 0` leg separates a forced re-sync from a fresh install,
 * which is also all-unstamped but pure `new_count`.
 */
export function isFullResync(s: SyncPreviewSummary): boolean {
  const platforms = s.sync_platform_count ?? 0;
  return platforms > 0 && (s.restamp_platform_count ?? 0) === platforms && s.changed_count > 0;
}

export interface PreviewRowModel {
  key: string;
  name: string;
  inlineNote?: string | undefined;
  subline?: string | undefined;
  /** New, updated, removed game counts; absent on collection rows. */
  counts?: [number, number, number] | undefined;
}

type PreviewBody =
  | {
      kind: "table";
      /** `null` when the backend sent no per-platform split; only totals stand. */
      platformRows: PreviewRowModel[] | null;
      collectionRows: PreviewRowModel[];
      total: PreviewRowModel & { counts: [number, number, number] };
      beyondTheColumns: string | null;
    }
  | { kind: "empty"; sentence: string };

/**
 * Build either the preview table rows or the empty-preview sentence. Totals
 * always come from `preview.summary` rather than summing rows; collection rows
 * carry their detail on a subline, and `beyondTheColumns` states collection
 * changes that the three game-count columns cannot carry.
 */
export function previewBody(preview: SyncPreview): PreviewBody {
  const summary = preview.summary;
  const names = collectionNames(summary);
  const totals: [number, number, number] = [summary.new_count, summary.changed_count, summary.remove_count];
  const collectionRows: PreviewRowModel[] = [];
  if (names !== null) collectionRows.push({ key: "collections", name: COLLECTIONS_ROW_NAME, subline: names });
  // Keyed on the backend's `has_changes` — the same field `previewHasChanges`
  // reads for Apply Sync — so the row cannot drift from the button.
  if (summary.platform_collection_diff?.has_changes === true) {
    collectionRows.push({
      key: "platform-collections",
      name: PLATFORM_COLLECTIONS_ROW_NAME,
      subline: platformCollectionCounts(summary) ?? undefined,
    });
  }
  const showTable = totals[0] + totals[1] + totals[2] > 0 || collectionRows.length > 0;
  if (!showTable) {
    return { kind: "empty", sentence: emptyPreviewSentence(summary, previewHasChanges(preview)) };
  }
  const breakdown = summary.platform_breakdown;
  return {
    kind: "table",
    platformRows:
      breakdown === undefined
        ? null
        : breakdown.map((row) => ({
            key: `platform:${row.fs_slug}`,
            name: row.name,
            inlineNote: row.synced ? undefined : NOT_SYNCED_NOTE,
            counts: [row.new_count, row.changed_count, row.remove_count],
          })),
    collectionRows,
    total: { key: "total", name: TOTAL_ROW_NAME, counts: totals },
    beyondTheColumns: collectionChangeLine(summary),
  };
}

interface RunUnitRowModel {
  state: RunUnit["state"];
  status: string;
  result: string;
}

/**
 * Derive a unit row's status and result cells. `stage` comes from the single
 * live run frame rather than being mirrored onto every unit in the store.
 */
export function runUnitRow(unit: RunUnit, stage: SyncProgress["stage"]): RunUnitRowModel {
  if (unit.state === "done") return { state: "done", status: UNIT_DONE, result: unitOutcome(unit) };
  if (unit.state === "running") return { state: "running", status: unitStageText(stage), result: unitOutcome(unit) };
  return { state: "waiting", status: UNIT_WAITING, result: unitPlan(unit) };
}

interface NoticeLine {
  text: string;
  busy: boolean;
}

/**
 * True when stats show nothing Force Full Sync would clear (neither completion
 * stamps nor applied shortcuts — run history is intentionally preserved).
 */
function nothingToClear(stats: SyncStats): boolean {
  return !stats.has_completion_stamp && stats.resumable_games === 0;
}

/**
 * While stats are still loading (`stats === null && !statsFailed`), the button
 * stays blocked; once the stats read fails it stays enabled rather than leaving
 * an unexplainable disabled control.
 */
export function forceFullSyncBlocked(state: SyncPageState): boolean {
  return (
    state.run.running ||
    state.fullSyncCleared !== null ||
    (state.stats === null ? !state.statsFailed : nothingToClear(state.stats))
  );
}

/** Explains the current Force Full Sync state, ordered by what blocks the press. */
export function forceFullSyncNote(state: SyncPageState): NoticeLine {
  if (state.run.running) return { text: FORCE_FULL_SYNC_RUNNING_NOTE, busy: false };
  if (state.fullSyncCleared !== null) return { text: `${state.fullSyncCleared}.`, busy: false };
  if (state.stats === null) {
    return state.statsFailed
      ? { text: FORCE_FULL_SYNC_STATS_FAILED_NOTE, busy: false }
      : { text: READING_STATS, busy: true };
  }
  if (nothingToClear(state.stats)) return { text: FORCE_FULL_SYNC_NOTHING_NOTE, busy: false };
  return { text: FORCE_FULL_SYNC_READY_NOTE, busy: false };
}

/**
 * Notice shown above run-history rows, or `null`. A failed read is reported
 * even when previously fetched rows remain visible so they are not cleared into
 * an empty-history state.
 */
export function runHistoryNotice(state: SyncPageState): NoticeLine | null {
  if (state.runsFailed) return { text: RUNS_READ_FAILED, busy: false };
  if (state.runs.length > 0) return null;
  return state.runsLoading ? { text: RUNS_READING, busy: true } : { text: RUNS_NONE, busy: false };
}
