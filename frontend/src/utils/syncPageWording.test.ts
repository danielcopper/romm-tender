import { describe, it, expect, afterEach, vi } from "vitest";
import type { SyncStage } from "../types";
import { makeRunRecord, makeRunUnit, makeRunView, makeSyncSummary } from "../test-utils/syncFixtures";
import {
  APPLY_SYNC_LABEL,
  CANCELLING_LABEL,
  CANCEL_PREVIEW_LABEL,
  CANCEL_SYNC_LABEL,
  COLLECTIONS_ROW_NAME,
  COLLECTION_UNIT_NOTE,
  FORCE_FULL_SYNC_CONFIRM,
  FORCE_FULL_SYNC_LABEL,
  FORCE_FULL_SYNC_NOTHING_NOTE,
  FORCE_FULL_SYNC_READY_NOTE,
  FORCE_FULL_SYNC_RUNNING_NOTE,
  FORCE_FULL_SYNC_STATS_FAILED_NOTE,
  FULL_RESYNC_LINE,
  MEMORY_HEADING,
  MEMORY_LAST_RUN_LABEL,
  MEMORY_NOT_RECORDED,
  MEMORY_NOW_LABEL,
  MEMORY_UNAVAILABLE,
  MISSING_BREAKDOWN_LINE,
  NOT_SYNCED_NOTE,
  NO_COUNT,
  OPTIONS_HEADING,
  PAUSE_ADVISORY,
  PLATFORM_COLLECTIONS_ROW_NAME,
  PREVIEW_COLUMN_NAMES,
  PREVIEW_EXPIRED_LINE,
  PREVIEW_HEADING,
  READING_STATS,
  REFRESH_LABEL,
  RUNS_HEADING,
  RUNS_NONE,
  RUNS_READING,
  RUNS_READ_FAILED,
  RUN_COLUMN_NAMES,
  RUN_HEADING,
  SKIP_PREVIEW_DESCRIPTION,
  SKIP_PREVIEW_LABEL,
  TOTAL_ROW_NAME,
  UNIT_DONE,
  UNIT_WAITING,
  collectionChangeLine,
  collectionNames,
  emptyPreviewSentence,
  formatRunStart,
  idleLine,
  noUnitsLine,
  platformCollectionCounts,
  previewDeadlineNote,
  previewEstimateLine,
  previewHint,
  runHistorySubline,
  runProgressNote,
  unitOutcome,
  unitPlan,
  unitStageText,
} from "./syncPageWording";

const summary = makeSyncSummary;
const runView = makeRunView;
const unit = makeRunUnit;
const runRecord = makeRunRecord;

describe("syncPageWording constants", () => {
  it("pins headings, labels, column names, status notes, and confirmation copy", () => {
    expect(PREVIEW_HEADING).toBe("Preview");
    expect(RUN_HEADING).toBe("Sync running");
    expect(OPTIONS_HEADING).toBe("Options");
    expect(MEMORY_HEADING).toBe("Steam memory");
    expect(RUNS_HEADING).toBe("Last runs");

    expect(APPLY_SYNC_LABEL).toBe("Apply Sync");
    expect(REFRESH_LABEL).toBe("Refresh");
    expect(CANCEL_PREVIEW_LABEL).toBe("Cancel");
    expect(FULL_RESYNC_LINE).toBe("Full re-sync — all platforms re-fetched.");
    expect(PREVIEW_EXPIRED_LINE).toBe("This preview is too old to apply. Refresh works out a fresh one.");
    expect(PREVIEW_COLUMN_NAMES).toEqual(["Platform", "New", "Updated", "Removed"]);
    expect(MISSING_BREAKDOWN_LINE).toBe(
      "Your server did not send the per-platform split, so only the totals are shown.",
    );
    expect(NOT_SYNCED_NOTE).toBe("not synced as a platform");
    expect(NO_COUNT).toBe("—");
    expect(COLLECTIONS_ROW_NAME).toBe("Collections");
    expect(PLATFORM_COLLECTIONS_ROW_NAME).toBe("Platform collections");
    expect(TOTAL_ROW_NAME).toBe("Total");
    expect(PAUSE_ADVISORY).toBe(
      "Will likely pause partway to protect Steam's memory — normal for large syncs. Restart Steam when prompted, then resume.",
    );

    expect(CANCEL_SYNC_LABEL).toBe("Cancel Sync");
    expect(CANCELLING_LABEL).toBe("Cancelling…");
    expect(RUN_COLUMN_NAMES).toEqual(["Unit", "Status", "Result"]);
    expect(COLLECTION_UNIT_NOTE).toBe("collection");
    expect(UNIT_DONE).toBe("done");
    expect(UNIT_WAITING).toBe("waiting");

    expect(SKIP_PREVIEW_LABEL).toBe("Skip preview");
    expect(SKIP_PREVIEW_DESCRIPTION).toBe("Start the sync without asking first.");
    expect(FORCE_FULL_SYNC_LABEL).toBe("Force Full Sync");
    expect(READING_STATS).toBe("Reading what has already been synced…");
    expect(FORCE_FULL_SYNC_RUNNING_NOTE).toBe("Not while a run is in flight.");
    expect(FORCE_FULL_SYNC_STATS_FAILED_NOTE).toBe(
      "Could not read what has already been synced — this still clears it.",
    );
    expect(FORCE_FULL_SYNC_NOTHING_NOTE).toBe("No sync progress is recorded, so there is nothing to forget.");
    expect(FORCE_FULL_SYNC_READY_NOTE).toBe("Forgets what was synced and rebuilds everything next run.");
    expect(FORCE_FULL_SYNC_CONFIRM).toEqual({
      title: "Force a full re-sync?",
      description:
        "This forgets what has already been synced, so the next run re-fetches every platform and rewrites every " +
        "shortcut. Your games stay in Steam — only Tender's record of what is already correct is cleared, which is " +
        "also what a resume would have continued from.",
      confirm: "Force Full Sync",
      cancel: "Cancel",
    });

    expect(MEMORY_NOW_LABEL).toBe("Now");
    expect(MEMORY_LAST_RUN_LABEL).toBe("Last run");
    expect(MEMORY_UNAVAILABLE).toBe("unavailable");
    expect(MEMORY_NOT_RECORDED).toBe("not recorded");

    expect(RUNS_READ_FAILED).toBe("Could not read the run history. Open the page again to try.");
    expect(RUNS_READING).toBe("Reading the run history…");
    expect(RUNS_NONE).toBe("No sync has run yet.");
  });
});

describe("idleLine", () => {
  it("quotes the start button name when Skip preview is on, and asks for a preview when off", () => {
    expect(idleLine(true, "Resume Sync")).toBe(
      "Nothing is waiting to be applied. Skip preview is on, so Resume Sync applies changes without showing them first.",
    );
    expect(idleLine(false, "Check for changes")).toBe(
      "Nothing is waiting to be applied. Start a preview to see what would change.",
    );
  });
});

describe("preview wording helpers", () => {
  it("formats the deadline note, or null when no deadline exists", () => {
    expect(previewDeadlineNote(true, 0)).toBe("expired");
    expect(previewDeadlineNote(true, 120)).toBe("expired");
    expect(previewDeadlineNote(false, null)).toBeNull();
    expect(previewDeadlineNote(false, 120)).toBe("expires in 2 min");
  });

  it("appends the sleep caveat at or above 600 seconds only", () => {
    expect(previewHint(599)).toBe("Progress is saved about every 200 games — cancelling is safe.");
    expect(previewHint(600)).toBe(
      "Progress is saved about every 200 games — cancelling is safe. Long syncs pause during sleep; keep the Deck powered.",
    );
  });

  it("combines scope and duration, dropping empty or missing scope counts", () => {
    expect(previewEstimateLine(summary({ sync_platform_count: 3, sync_collection_count: 2 }), 60)).toBe(
      "Syncing 3 platforms · 2 collections · estimated duration 1 min",
    );
    expect(previewEstimateLine(summary({ sync_platform_count: 1, sync_collection_count: 0 }), 60)).toBe(
      "Syncing 1 platform · estimated duration 1 min",
    );
    expect(previewEstimateLine(summary({ sync_platform_count: 0, sync_collection_count: 1 }), 60)).toBe(
      "Syncing 1 collection · estimated duration 1 min",
    );
    expect(previewEstimateLine(summary({}), 60)).toBe("estimated duration 1 min");
  });

  it("picks the empty-preview sentence from hasChanges, cover refreshes, and restamp counts", () => {
    expect(emptyPreviewSentence(summary({ cover_refresh_count: 5 }), false)).toBe("Everything is up to date.");
    expect(emptyPreviewSentence(summary({ cover_refresh_count: 1 }), true)).toBe(
      "No shortcut changes — 1 cover update.",
    );
    expect(emptyPreviewSentence(summary({ cover_refresh_count: 3 }), true)).toBe(
      "No shortcut changes — 3 cover updates.",
    );
    expect(emptyPreviewSentence(summary({ restamp_platform_count: 1 }), true)).toBe(
      "No shortcut changes — recording what RomM has now.",
    );
    expect(emptyPreviewSentence(summary({ restamp_collection_count: 1 }), true)).toBe(
      "No shortcut changes — recording what RomM has now.",
    );
    expect(emptyPreviewSentence(summary({}), true)).toBe("No shortcut changes — there is still something to apply.");
  });

  it("formats collection names, platform collection counts, and the beyond-the-columns line", () => {
    expect(collectionNames(summary())).toBeNull();
    expect(collectionNames(summary({ collection_diff: { has_changes: false, added: [], removed: [] } }))).toBeNull();
    expect(
      collectionNames(summary({ collection_diff: { has_changes: true, added: ["Favs", "RPGs"], removed: [] } })),
    ).toBe("Added: Favs, RPGs");
    expect(collectionNames(summary({ collection_diff: { has_changes: true, added: [], removed: ["Old"] } }))).toBe(
      "Removed: Old",
    );
    expect(
      collectionNames(summary({ collection_diff: { has_changes: true, added: ["Favs"], removed: ["Old"] } })),
    ).toBe("Added: Favs · Removed: Old");

    expect(platformCollectionCounts(summary())).toBeNull();
    expect(
      platformCollectionCounts(
        summary({ platform_collection_diff: { has_changes: false, added_count: 0, removed_count: 0 } }),
      ),
    ).toBeNull();
    expect(
      platformCollectionCounts(
        summary({ platform_collection_diff: { has_changes: true, added_count: 2, removed_count: 0 } }),
      ),
    ).toBe("Added: 2");
    expect(
      platformCollectionCounts(
        summary({ platform_collection_diff: { has_changes: true, added_count: 0, removed_count: 1 } }),
      ),
    ).toBe("Removed: 1");
    expect(
      platformCollectionCounts(
        summary({ platform_collection_diff: { has_changes: true, added_count: 2, removed_count: 1 } }),
      ),
    ).toBe("Added: 2 · Removed: 1");

    expect(collectionChangeLine(summary())).toBeNull();
    expect(
      collectionChangeLine(
        summary({
          collection_diff: { has_changes: true, added: ["A"], removed: ["B", "C"] },
          platform_collection_diff: { has_changes: true, added_count: 1, removed_count: 2 },
        }),
      ),
    ).toBe("plus 1 collection added, 2 collections removed, 3 platform collections changed");
    expect(
      collectionChangeLine(
        summary({
          platform_collection_diff: { has_changes: true, added_count: 1, removed_count: 0 },
        }),
      ),
    ).toBe("plus 1 platform collection changed");
  });
});

describe("running sync wording helpers", () => {
  it("builds the run progress note from step count and ETA", () => {
    expect(runProgressNote(runView({ totalSteps: 16, step: 3, etaText: "about 2 min left" }))).toBe(
      "unit 3 of 16 · about 2 min left",
    );
    expect(runProgressNote(runView({ totalSteps: 4, step: 1 }))).toBe("unit 1 of 4");
    expect(runProgressNote(runView({ etaText: "about 1 min left" }))).toBe("about 1 min left");
    expect(runProgressNote(runView())).toBeNull();
  });

  it("falls back to fine detail when no unit plan exists, and to the default sentence without either", () => {
    expect(noUnitsLine(runView({ hasFineDetail: true, fineDetailText: "SNES: 4 of 9" }))).toBe("SNES: 4 of 9");
    expect(noUnitsLine(runView())).toBe("Per-unit detail is not available for this run.");
  });

  it("maps every sync stage and empty stage to unit-scoped text", () => {
    const expected: Record<SyncStage, string> = {
      discovering: "starting",
      fetching: "fetching",
      applying: "applying shortcuts",
      finalizing: "finishing",
      done: "done",
      cancelled: "stopped",
      error: "stopped",
    };
    const stages: readonly SyncStage[] = [
      "discovering",
      "fetching",
      "applying",
      "finalizing",
      "done",
      "cancelled",
      "error",
    ];
    expect(stages).toHaveLength(Object.keys(expected).length);
    for (const stage of stages) {
      expect(unitStageText(stage)).toBe(expected[stage]);
    }
    expect(unitStageText("")).toBe("working");
  });

  it("formats unit outcomes and waiting plans", () => {
    expect(unitOutcome(unit({ created: 4, updated: 1 }))).toBe("4 added · 1 updated");
    expect(unitOutcome(unit({ created: 2, updated: 0 }))).toBe("2 added");
    expect(unitOutcome(unit({ created: 0, updated: 3 }))).toBe("3 updated");
    expect(unitOutcome(unit({ created: 0, updated: 0 }))).toBe(NO_COUNT);

    expect(unitPlan(unit({ predictedSkip: true, newShortcutCount: 2 }))).toBe("expected to skip");
    expect(unitPlan(unit({ newShortcutCount: 2 }))).toBe("2 new");
    expect(unitPlan(unit({ newShortcutCount: 0, romCount: 1 }))).toBe("1 ROM");
    expect(unitPlan(unit({ romCount: 3 }))).toBe("3 ROMs");
    expect(unitPlan(unit({ romCount: null }))).toBe(NO_COUNT);
  });
});

describe("run history wording helpers", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("formats timestamps relative to today, yesterday, earlier dates, and returns invalid strings as-is", () => {
    vi.useFakeTimers();
    const now = new Date(2026, 5, 15, 14, 30, 0);
    vi.setSystemTime(now);

    const today = new Date(2026, 5, 15, 9, 15, 0);
    const yesterday = new Date(2026, 5, 14, 18, 45, 0);
    const earlier = new Date(2026, 4, 3, 10, 5, 0);
    const priorMonthSameDay = new Date(2026, 4, 15, 10, 5, 0);
    const priorYearSameMonthDay = new Date(2025, 5, 15, 10, 5, 0);

    const fmtTime = (d: Date) => d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    const fmtDate = (d: Date) => d.toLocaleDateString(undefined, { month: "short", day: "numeric" });

    // Pre-compute expected strings before installing spies so test helpers cannot satisfy the spy assertions.
    const expectedToday = `Today ${fmtTime(today)}`;
    const expectedYesterday = `Yesterday ${fmtTime(yesterday)}`;
    const expectedEarlier = `${fmtDate(earlier)} ${fmtTime(earlier)}`;
    const expectedPriorMonth = `${fmtDate(priorMonthSameDay)} ${fmtTime(priorMonthSameDay)}`;
    const expectedPriorYear = `${fmtDate(priorYearSameMonthDay)} ${fmtTime(priorYearSameMonthDay)}`;

    const dateSpy = vi.spyOn(Date.prototype, "toLocaleDateString");
    const timeSpy = vi.spyOn(Date.prototype, "toLocaleTimeString");
    try {
      expect(formatRunStart(today.toISOString())).toBe(expectedToday);
      expect(formatRunStart(yesterday.toISOString())).toBe(expectedYesterday);
      expect(formatRunStart(earlier.toISOString())).toBe(expectedEarlier);
      expect(formatRunStart(priorMonthSameDay.toISOString())).toBe(expectedPriorMonth);
      expect(formatRunStart(priorYearSameMonthDay.toISOString())).toBe(expectedPriorYear);
      expect(formatRunStart("not-a-date")).toBe("not-a-date");

      expect(timeSpy).toHaveBeenCalledTimes(5);
      for (const call of timeSpy.mock.calls) {
        expect(call[0]).toBeUndefined();
        expect(call).toEqual([undefined, { hour: "2-digit", minute: "2-digit" }]);
      }
      expect(dateSpy).toHaveBeenCalledTimes(3);
      for (const call of dateSpy.mock.calls) {
        expect(call[0]).toBeUndefined();
        expect(call).toEqual([undefined, { month: "short", day: "numeric" }]);
      }
    } finally {
      dateSpy.mockRestore();
      timeSpy.mockRestore();
    }
  });

  it("summarizes coverage across completed, partial, collections-only, unrecorded, and errored runs", () => {
    expect(runHistorySubline(runRecord())).toBe("3 platforms");
    expect(runHistorySubline(runRecord({ platforms_planned: 1, platforms_completed: ["a"] }))).toBe("1 platform");
    expect(runHistorySubline(runRecord({ platforms_completed: ["a"] }))).toBe("1 of 3 platforms");
    expect(runHistorySubline(runRecord({ platforms_completed: null }))).toBe("3 platforms planned");
    expect(runHistorySubline(runRecord({ platforms_planned: 0, platforms_completed: null }))).toBe("nothing recorded");
    expect(
      runHistorySubline(runRecord({ platforms_planned: 0, platforms_completed: ["a"], collections_completed: ["c1"] })),
    ).toBe("1 of 0 platforms · 1 collection");
    expect(
      runHistorySubline(
        runRecord({ platforms_planned: 0, platforms_completed: [], collections_completed: ["c1", "c2"] }),
      ),
    ).toBe("2 collections");
    expect(
      runHistorySubline(runRecord({ platforms_planned: 0, platforms_completed: [], collections_completed: [] })),
    ).toBe("nothing completed");
    expect(runHistorySubline(runRecord({ error: "RomM unreachable" }))).toBe("3 platforms · RomM unreachable");
  });
});
