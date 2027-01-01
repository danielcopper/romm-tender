import type { SyncPreviewSummary, SyncRunRecord } from "../types";
import type { RunUnit } from "../utils/runUnitsStore";
import type { SyncRunView } from "../utils/syncRunView";

export function makeSyncSummary(over: Partial<SyncPreviewSummary> = {}): SyncPreviewSummary {
  return {
    new_count: 0,
    changed_count: 0,
    unchanged_count: 0,
    remove_count: 0,
    disabled_platform_remove_count: 0,
    ...over,
  };
}

export function makeRunView(over: Partial<SyncRunView> = {}): SyncRunView {
  return {
    running: false,
    stage: "",
    runKind: null,
    stageLabel: "",
    step: 0,
    totalSteps: 0,
    withinUnitFraction: 0,
    coarseFraction: undefined,
    hasFineDetail: false,
    fineDetailText: "",
    etaText: null,
    runId: "",
    ...over,
  };
}

export function makeRunUnit(over: Partial<RunUnit> = {}): RunUnit {
  return {
    type: "platform",
    id: "snes",
    name: "SNES",
    state: "waiting",
    created: 0,
    updated: 0,
    romCount: 3,
    boundCount: null,
    newShortcutCount: null,
    predictedSkip: false,
    ...over,
  };
}

export function makeRunRecord(over: Partial<SyncRunRecord> = {}): SyncRunRecord {
  return {
    id: "r1",
    started_at: "2026-06-15T10:00:00Z",
    finished_at: "2026-06-15T10:01:00Z",
    status: "completed",
    platforms_planned: 3,
    roms_planned: 10,
    platforms_completed: ["a", "b", "c"],
    collections_completed: null,
    error: null,
    ...over,
  };
}
