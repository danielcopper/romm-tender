import { describe, it, expect } from "vitest";
import {
  HIGH_HEAP_KB,
  RESTART_BLOCKED_BY_GAME,
  RESTART_STEAM_LABEL,
  formatGb,
  formatSignedGb,
  memoryLevel,
  sessionBudgetCard,
  type SessionBudgetCardInput,
} from "./sessionBudget";

describe("sessionBudget constants", () => {
  it("pins the advisory threshold and restart wording", () => {
    expect(HIGH_HEAP_KB).toBe(1_800_000);
    expect(RESTART_STEAM_LABEL).toBe("Restart Steam now");
    expect(RESTART_BLOCKED_BY_GAME).toBe("Close your running game first — restarting Steam would close it.");
  });
});

describe("formatGb", () => {
  it("renders KB as one-decimal decimal-GB", () => {
    expect(formatGb(2252712)).toBe("2.3 GB");
    expect(formatGb(1900000)).toBe("1.9 GB");
    expect(formatGb(440000)).toBe("0.4 GB");
  });
});

describe("formatSignedGb", () => {
  it("prefixes an explicit sign and drops the unit", () => {
    expect(formatSignedGb(800000)).toBe("+0.8");
    expect(formatSignedGb(-300000)).toBe("-0.3");
    expect(formatSignedGb(0)).toBe("+0.0");
  });
});

describe("memoryLevel", () => {
  const WARN = 1_800_000;
  const CEIL = 2_200_000;

  it("is fine up to the warn floor, high strictly above it, and full at or above the ceiling", () => {
    expect(memoryLevel(WARN - 1, WARN, CEIL)).toBe("fine");
    expect(memoryLevel(WARN, WARN, CEIL)).toBe("fine");
    expect(memoryLevel(WARN + 1, WARN, CEIL)).toBe("high");
    expect(memoryLevel(CEIL - 1, WARN, CEIL)).toBe("high");
    expect(memoryLevel(CEIL, WARN, CEIL)).toBe("full");
    expect(memoryLevel(CEIL + 1, WARN, CEIL)).toBe("full");
  });
});

describe("sessionBudgetCard", () => {
  const paused = (over: Partial<SessionBudgetCardInput> = {}): SessionBudgetCardInput => ({
    lastAttemptStatus: "paused",
    syncButton: { label: "Resume Sync", resumes: true },
    rssKb: 2_199_000,
    ...over,
  });

  it("returns the paused card offering a restart while memory is full", () => {
    expect(sessionBudgetCard(paused())).toEqual({
      kind: "paused",
      title: "Sync paused",
      body: "Steam memory is full (2.2 GB). Restart Steam, then Resume Sync.",
      offersRestart: true,
    });
  });

  it("drops the live reading when rssKb is null on a paused run", () => {
    expect(sessionBudgetCard(paused({ rssKb: null }))).toEqual({
      kind: "paused",
      title: "Sync paused",
      body: "Steam memory is full. Restart Steam, then Resume Sync.",
      offersRestart: true,
    });
  });

  it("includes progress when resuming with positive total items, and drops it otherwise", () => {
    expect(sessionBudgetCard(paused({ runDoneItems: 1200, runTotalItems: 2001 }))?.body).toBe(
      "Steam memory is full (2.2 GB). 1200 of 2001 games done. Restart Steam, then Resume Sync.",
    );
    expect(sessionBudgetCard(paused({ runDoneItems: 0, runTotalItems: 0 }))?.body).toBe(
      "Steam memory is full (2.2 GB). Restart Steam, then Resume Sync.",
    );
    expect(sessionBudgetCard(paused({ runDoneItems: null, runTotalItems: 2001 }))?.body).toBe(
      "Steam memory is full (2.2 GB). Restart Steam, then Resume Sync.",
    );
    expect(sessionBudgetCard(paused({ runDoneItems: 1200, runTotalItems: null }))?.body).toBe(
      "Steam memory is full (2.2 GB). Restart Steam, then Resume Sync.",
    );
    expect(
      sessionBudgetCard(
        paused({
          syncButton: { label: "Sync Library", resumes: false },
          runDoneItems: 1200,
          runTotalItems: 2001,
        }),
      )?.body,
    ).toBe("Steam memory is full (2.2 GB). Restart Steam, then Sync Library.");
  });

  it("withdraws the restart and names the live button once memory is free for a resume", () => {
    expect(sessionBudgetCard(paused({ resumeReady: true, runDoneItems: 50, runTotalItems: 100 }))).toEqual({
      kind: "paused",
      title: "Sync paused",
      body: "Steam memory is free again (2.2 GB). 50 of 100 games done. Press Resume Sync to continue.",
      offersRestart: false,
    });
    expect(
      sessionBudgetCard(
        paused({
          resumeReady: true,
          syncButton: { label: "Check for changes", resumes: false },
          runDoneItems: 50,
          runTotalItems: 100,
        }),
      ),
    ).toEqual({
      kind: "paused",
      title: "Sync paused",
      body: "Steam memory is free again (2.2 GB). Press Check for changes to start over.",
      offersRestart: false,
    });
  });

  it("returns the high-heap card strictly above HIGH_HEAP_KB when not paused, and null at or below", () => {
    const after = (rssKb: number | null, lastAttemptStatus: string | undefined = "completed") =>
      sessionBudgetCard({
        lastAttemptStatus,
        syncButton: { label: "Sync Library", resumes: false },
        rssKb,
      });

    expect(after(HIGH_HEAP_KB + 1)).toEqual({
      kind: "high-heap",
      title: "Steam memory is high",
      body: "Steam memory is high: 1.8 GB of 2.4 GB — restart Steam before further large syncs.",
      offersRestart: true,
    });
    expect(after(HIGH_HEAP_KB)).toBeNull();
    expect(after(Number.NaN)).toBeNull();
    expect(after(null)).toBeNull();
    expect(after(HIGH_HEAP_KB, undefined)).toBeNull();
  });
});
