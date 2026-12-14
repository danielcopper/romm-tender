import { describe, it, expect } from "vitest";
import type { SyncPreview, SyncPreviewSummary, SyncStats } from "../types";
import { makeRunRecord, makeRunUnit, makeRunView, makeSyncSummary } from "../test-utils/syncFixtures";
import {
  forceFullSyncBlocked,
  forceFullSyncNote,
  isFullResync,
  previewBody,
  runHistoryNotice,
  runUnitRow,
} from "./syncPageView";
import {
  FORCE_FULL_SYNC_NOTHING_NOTE,
  FORCE_FULL_SYNC_READY_NOTE,
  FORCE_FULL_SYNC_RUNNING_NOTE,
  FORCE_FULL_SYNC_STATS_FAILED_NOTE,
  READING_STATS,
  RUNS_NONE,
  RUNS_READING,
  RUNS_READ_FAILED,
} from "./syncPageWording";
import type { SyncPageState } from "./useSyncPage";

const summary = makeSyncSummary;

const preview = (over: Partial<SyncPreviewSummary> = {}, extra: Partial<SyncPreview> = {}): SyncPreview => ({
  success: true,
  preview_id: "p1",
  new_names: [],
  changed_names: [],
  summary: summary(over),
  ...extra,
});

const unit = makeRunUnit;
const runView = makeRunView;
const runRecord = makeRunRecord;

const stats = (over: Partial<SyncStats> = {}): SyncStats => ({
  last_sync: null,
  last_attempt: null,
  platforms: 1,
  collections: 0,
  roms: 10,
  total_shortcuts: 10,
  resumable_games: 0,
  has_completion_stamp: true,
  ...over,
});

const noop = () => {};

const pageState = (over: Partial<SyncPageState> = {}): SyncPageState => ({
  preview: null,
  previewSecondsLeft: null,
  previewExpired: false,
  run: runView(),
  units: [],
  stats: stats(),
  statsFailed: false,
  budget: null,
  resume: { canResume: false, label: "Sync Library", scopeText: null },
  startLabel: "Check for changes",
  primaryAction: { label: "Check for changes", resumes: false },
  busy: false,
  cancelling: false,
  status: null,
  optionsStatus: null,
  skipPreview: false,
  fullSyncCleared: null,
  runs: [],
  runsLoading: false,
  runsFailed: false,
  startPreview: noop,
  applyPreview: noop,
  refreshPreview: noop,
  cancelPreview: noop,
  cancelRun: noop,
  setSkipPreview: noop,
  forceFullSync: noop,
  ...over,
});

describe("previewBody", () => {
  it("builds a row per platform and a total from the summary's own counts", () => {
    const body = previewBody(
      preview({
        new_count: 5,
        changed_count: 1,
        remove_count: 2,
        platform_breakdown: [
          { fs_slug: "snes", name: "SNES", synced: true, new_count: 5, changed_count: 0, remove_count: 0 },
          { fs_slug: "gba", name: "GBA", synced: false, new_count: 0, changed_count: 1, remove_count: 2 },
        ],
      }),
    );
    expect(body).toEqual({
      kind: "table",
      platformRows: [
        { key: "platform:snes", name: "SNES", inlineNote: undefined, counts: [5, 0, 0] },
        { key: "platform:gba", name: "GBA", inlineNote: "not synced as a platform", counts: [0, 1, 2] },
      ],
      collectionRows: [],
      total: { key: "total", name: "Total", counts: [5, 1, 2] },
      beyondTheColumns: null,
    });
  });

  it("returns null platformRows and keeps the total when the backend sent no split", () => {
    expect(previewBody(preview({ new_count: 2 }))).toEqual({
      kind: "table",
      platformRows: null,
      collectionRows: [],
      total: { key: "total", name: "Total", counts: [2, 0, 0] },
      beyondTheColumns: null,
    });
  });

  it("adds collection rows and states them under the total", () => {
    const body = previewBody(
      preview({
        collection_diff: { has_changes: true, added: ["Favourites"], removed: [] },
        platform_collection_diff: { has_changes: true, added_count: 2, removed_count: 0 },
      }),
    );
    expect(body).toEqual({
      kind: "table",
      platformRows: null,
      collectionRows: [
        { key: "collections", name: "Collections", subline: "Added: Favourites" },
        { key: "platform-collections", name: "Platform collections", subline: "Added: 2" },
      ],
      total: { key: "total", name: "Total", counts: [0, 0, 0] },
      beyondTheColumns: "plus 1 collection added, 2 platform collections changed",
    });
  });

  it("includes platform-collections row on has_changes even when both counts are zero, and omits it when false", () => {
    expect(
      previewBody(
        preview({
          platform_collection_diff: { has_changes: true, added_count: 0, removed_count: 0 },
        }),
      ),
    ).toEqual({
      kind: "table",
      platformRows: null,
      collectionRows: [{ key: "platform-collections", name: "Platform collections", subline: undefined }],
      total: { key: "total", name: "Total", counts: [0, 0, 0] },
      beyondTheColumns: null,
    });
    expect(
      previewBody(
        preview({
          platform_collection_diff: { has_changes: false, added_count: 0, removed_count: 0 },
        }),
      ),
    ).toEqual({ kind: "empty", sentence: "Everything is up to date." });
  });

  it("returns an empty body sentence when there are no table rows", () => {
    expect(previewBody(preview())).toEqual({ kind: "empty", sentence: "Everything is up to date." });
    expect(previewBody(preview({ cover_refresh_count: 2 }))).toEqual({
      kind: "empty",
      sentence: "No shortcut changes — 2 cover updates.",
    });
  });
});

describe("isFullResync", () => {
  it("is true only when platforms > 0, all platforms are restamped, and changed_count > 0", () => {
    expect(isFullResync(summary({ sync_platform_count: 2, restamp_platform_count: 2, changed_count: 4 }))).toBe(true);
    expect(isFullResync(summary({ sync_platform_count: 0, restamp_platform_count: 0, changed_count: 4 }))).toBe(false);
    expect(isFullResync(summary({ changed_count: 4 }))).toBe(false);
    expect(isFullResync(summary({ sync_platform_count: 2, restamp_platform_count: 2, new_count: 4 }))).toBe(false);
    expect(isFullResync(summary({ sync_platform_count: 2, restamp_platform_count: 1, changed_count: 4 }))).toBe(false);
    expect(isFullResync(summary({ sync_platform_count: 2, changed_count: 4 }))).toBe(false);
  });
});

describe("runUnitRow", () => {
  it("formats done unit outcomes", () => {
    expect(runUnitRow(unit({ state: "done", created: 4, updated: 1 }), "applying")).toEqual({
      state: "done",
      status: "done",
      result: "4 added · 1 updated",
    });
    expect(runUnitRow(unit({ state: "done", created: 2, updated: 0 }), "applying")).toEqual({
      state: "done",
      status: "done",
      result: "2 added",
    });
    expect(runUnitRow(unit({ state: "done", created: 0, updated: 3 }), "applying")).toEqual({
      state: "done",
      status: "done",
      result: "3 updated",
    });
    expect(runUnitRow(unit({ state: "done", created: 0, updated: 0 }), "applying")).toEqual({
      state: "done",
      status: "done",
      result: "—",
    });
  });

  it("formats running unit stage and in-progress outcome", () => {
    expect(runUnitRow(unit({ state: "running", created: 1 }), "applying")).toEqual({
      state: "running",
      status: "applying shortcuts",
      result: "1 added",
    });
    expect(runUnitRow(unit({ state: "running" }), "")).toEqual({
      state: "running",
      status: "working",
      result: "—",
    });
  });

  it("formats waiting unit plan expectations", () => {
    expect(runUnitRow(unit({ predictedSkip: true, newShortcutCount: 2 }), "fetching")).toEqual({
      state: "waiting",
      status: "waiting",
      result: "expected to skip",
    });
    expect(runUnitRow(unit({ newShortcutCount: 2 }), "fetching")).toEqual({
      state: "waiting",
      status: "waiting",
      result: "2 new",
    });
    expect(runUnitRow(unit({ newShortcutCount: 0, romCount: 1 }), "fetching")).toEqual({
      state: "waiting",
      status: "waiting",
      result: "1 ROM",
    });
    expect(runUnitRow(unit({ romCount: 3 }), "fetching")).toEqual({
      state: "waiting",
      status: "waiting",
      result: "3 ROMs",
    });
    expect(runUnitRow(unit({ romCount: null }), "fetching")).toEqual({
      state: "waiting",
      status: "waiting",
      result: "—",
    });
  });
});

describe("Force Full Sync state and note", () => {
  it("blocks while running, already cleared, waiting for stats, or with nothing recorded", () => {
    expect(forceFullSyncBlocked(pageState())).toBe(false);
    expect(forceFullSyncBlocked(pageState({ stats: stats({ has_completion_stamp: false, resumable_games: 1 }) }))).toBe(
      false,
    );
    expect(forceFullSyncBlocked(pageState({ stats: null, statsFailed: true }))).toBe(false);
    expect(forceFullSyncBlocked(pageState({ stats: null, statsFailed: false }))).toBe(true);
    expect(forceFullSyncBlocked(pageState({ run: runView({ running: true }) }))).toBe(true);
    expect(forceFullSyncBlocked(pageState({ fullSyncCleared: "Cleared" }))).toBe(true);
    expect(forceFullSyncBlocked(pageState({ stats: stats({ has_completion_stamp: false, resumable_games: 0 }) }))).toBe(
      true,
    );
  });

  it("explains the Force Full Sync button state and busy flag in precedence order", () => {
    expect(forceFullSyncNote(pageState({ run: runView({ running: true }), fullSyncCleared: "Cleared" }))).toEqual({
      text: FORCE_FULL_SYNC_RUNNING_NOTE,
      busy: false,
    });
    expect(forceFullSyncNote(pageState({ fullSyncCleared: "Cleared", stats: null }))).toEqual({
      text: "Cleared.",
      busy: false,
    });
    expect(forceFullSyncNote(pageState({ stats: null, statsFailed: false }))).toEqual({
      text: READING_STATS,
      busy: true,
    });
    expect(forceFullSyncNote(pageState({ stats: null, statsFailed: true }))).toEqual({
      text: FORCE_FULL_SYNC_STATS_FAILED_NOTE,
      busy: false,
    });
    expect(forceFullSyncNote(pageState({ stats: stats({ has_completion_stamp: false, resumable_games: 0 }) }))).toEqual(
      {
        text: FORCE_FULL_SYNC_NOTHING_NOTE,
        busy: false,
      },
    );
    expect(forceFullSyncNote(pageState())).toEqual({
      text: FORCE_FULL_SYNC_READY_NOTE,
      busy: false,
    });
  });
});

describe("runHistoryNotice", () => {
  const run = runRecord();

  it("reports a failed read even over existing rows", () => {
    expect(runHistoryNotice(pageState({ runsFailed: true, runs: [run] }))).toEqual({
      text: RUNS_READ_FAILED,
      busy: false,
    });
    expect(runHistoryNotice(pageState({ runsFailed: true, runsLoading: true }))).toEqual({
      text: RUNS_READ_FAILED,
      busy: false,
    });
  });

  it("returns null when rows are present, busy reading while empty and loading, and none when empty", () => {
    expect(runHistoryNotice(pageState({ runs: [run], runsLoading: true }))).toBeNull();
    expect(runHistoryNotice(pageState({ runs: [run], runsLoading: false }))).toBeNull();
    expect(runHistoryNotice(pageState({ runsLoading: true }))).toEqual({ text: RUNS_READING, busy: true });
    expect(runHistoryNotice(pageState({ runsLoading: false }))).toEqual({ text: RUNS_NONE, busy: false });
  });
});
