import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import type { Toaster } from "../api/host";
import * as backend from "../api/backend";
import { updatePlaytimeDisplay } from "./metadataPatches";

// sessionManager talks to the backend endpoint surface and the migration
// stores. Mock both so the test observes only what `handleGameStop` forwards
// to `finalizeGameSession`. The two mocks the assertions read are hoisted, so
// every fresh load of the module below reaches the same spies.
const backendMock = vi.hoisted(() => ({
  recordSessionStart: vi.fn().mockResolvedValue({ success: true }),
  getAppIdRomIdMap: vi.fn(),
  finalizeGameSession: vi.fn(),
  getStartRequestsWithoutPanel: vi.fn().mockResolvedValue({}),
  logInfo: vi.fn(),
  logWarn: vi.fn(),
  logError: vi.fn(),
  debugLog: vi.fn(),
}));
vi.mock("../api/backend", async (importOriginal) => ({
  ...backendMock,
  isEndpointFailure: (await importOriginal<typeof import("../api/backend")>()).isEndpointFailure,
}));

const metadataPatchesMock = vi.hoisted(() => ({ updatePlaytimeDisplay: vi.fn() }));
vi.mock("./migrationStore", () => ({ setMigrationStatus: vi.fn() }));
vi.mock("./metadataPatches", () => metadataPatchesMock);

// The manager keeps its sessions in module state, which only a new JS context
// starts over — so every test starts from a fresh load of the module, and a test
// that simulates a reload loads it afresh again while localStorage stays put.
let toaster: Toaster;
let initSessionManager: typeof import("./sessionManager").initSessionManager;
let isSessionActive: typeof import("./sessionManager").isSessionActive;
let readGameRunning: typeof import("./sessionManager").readGameRunning;
let planAdoption: typeof import("./sessionManager").planAdoption;
let noteAppRom: typeof import("./sessionManager").noteAppRom;
let ADOPTION_POLL_MAX_MS: number;

async function loadSessionManager(): Promise<void> {
  vi.resetModules();
  ({ toaster } = await import("../api/host"));
  ({ initSessionManager, isSessionActive, readGameRunning, planAdoption, noteAppRom, ADOPTION_POLL_MAX_MS } =
    await import("./sessionManager"));
}

beforeEach(loadSessionManager);

type LifetimeUpdate = { bRunning: boolean; unAppID: number };
type LifetimeCb = (update: LifetimeUpdate) => void;

// The map binds Steam app id 100 → RomM rom id 7.
const APP_ID = 100;
const ROM_ID = 7;
// A second RomM shortcut — the concurrent-games case from #1621.
const OTHER_APP_ID = 200;
const OTHER_ROM_ID = 9;
// An app Tender does not own: a regular Steam game or a foreign shortcut.
const UNRELATED_APP_ID = 4242;

const IDLE_FINALIZE = {
  total_seconds: null,
  sync: {
    offline: false,
    success: true,
    synced: 0,
    uploaded: 0,
    downloaded: 0,
    conflicts: [],
    failure_toast: null,
    conflicts_toast: null,
  },
  migration: null,
};

function captureLifetimeCb(): LifetimeCb {
  const calls = vi.mocked(SteamClient.GameSessions.RegisterForAppLifetimeNotifications).mock.calls;
  const cb = calls[calls.length - 1]?.[0];
  if (!cb) throw new Error("RegisterForAppLifetimeNotifications was not called");
  return cb as LifetimeCb;
}

/** Drive a start notification for a specific app through the lifecycle chain. */
async function startApp(cb: LifetimeCb, appId: number): Promise<void> {
  cb({ bRunning: true, unAppID: appId });
  // The start path runs straight off the notification — no timer to advance past,
  // only the chain's microtasks to flush.
  await vi.advanceTimersByTimeAsync(0);
}

/** Drive a stop notification for a specific app and flush the chain. */
async function stopApp(cb: LifetimeCb, appId: number): Promise<void> {
  cb({ bRunning: false, unAppID: appId });
  await vi.advanceTimersByTimeAsync(0);
}

/** Drive a game-start notification through the serialized lifecycle chain. */
async function startGame(cb: LifetimeCb): Promise<void> {
  await startApp(cb, APP_ID);
}

/** Drive a game-stop notification and flush the chain. */
async function stopGame(cb: LifetimeCb): Promise<void> {
  await stopApp(cb, APP_ID);
}

// #1148: adoptOrphanedSession now polls the running-app surfaces for up to 15s
// before deciding. When no running app is present, initSessionManager only settles
// once that poll times out — drain it (using the real source-side constant, so a
// change to the poll window can't silently desync this fast-forward) so the
// immediate-read tests still resolve.
async function initDrainingAdoptionPoll(): Promise<void> {
  const init = initSessionManager();
  await vi.advanceTimersByTimeAsync(ADOPTION_POLL_MAX_MS);
  await init;
}

// Liveness comes from `SteamUIStore.RunningApps` — the one running-app surface
// (#1588). It is a membership set, so a single-entry list seeds a running game
// (its display status Running) and an empty list seeds "the store reports
// nothing", which is exactly what the empty-store adoption window looks like
// on-device.
function stubRunningApp(appid: number, displayName = "Game"): void {
  stubRunningApps([{ appid, display_name: displayName }]);
}

function stubRunningApps(apps: { appid: number; display_name: string }[]): void {
  vi.stubGlobal("SteamUIStore", {
    RunningApps: apps.map((app) => ({ ...app, local_per_client_data: { display_status: 4 } })),
  });
}

function stubNothingRunning(): void {
  vi.stubGlobal("SteamUIStore", { RunningApps: [] });
}

/** The store lists each app with its overview's display status (4 Running, 11 ReadyToLaunch, 1 Launching). */
function stubListedWithStatus(apps: { appid: number; status: number }[]): void {
  vi.stubGlobal("SteamUIStore", {
    RunningApps: apps.map(({ appid, status }) => ({
      appid,
      display_name: `App ${appid}`,
      local_per_client_data: { display_status: status },
    })),
  });
}

// The durable attestation: one versioned localStorage row holding EVERY open
// session. `seedSessions` writes the current (v2) shape; a few tests seed a
// literal v1 row instead, so the in-place upgrade stays covered where it
// actually happens. `readSessions` is the shape assertion most tests want (the
// attested list, or null for "no row"); `readCrumb` exposes the raw row for the
// version itself.
const BREADCRUMB_KEY = "romm-tender:active-session";

function seedSessions(sessions: { appId: number; romId: number; startMs: number }[]): void {
  localStorage.setItem(BREADCRUMB_KEY, JSON.stringify({ v: 2, sessions }));
}

/** A row in the pre-#1624 (v1) shape — one session inline, no `sessions` list. */
function seedV1Session(session: { appId: number; romId: number; startMs: number }): void {
  localStorage.setItem(BREADCRUMB_KEY, JSON.stringify({ v: 1, ...session }));
}

function readCrumb(): unknown {
  const raw = localStorage.getItem(BREADCRUMB_KEY);
  return raw === null ? null : JSON.parse(raw);
}

function readSessions(): unknown[] | null {
  const crumb = readCrumb();
  if (crumb === null) return null;
  const sessions = (crumb as { sessions?: unknown }).sessions;
  return Array.isArray(sessions) ? sessions : null;
}

// The session manager registers only the lifecycle hook — suspend/resume
// tracking was removed (#1148: the Steam hooks never fired on-device; playtime
// now excludes suspend via the backend monotonic clock). Re-stub after the
// global afterEach's vi.unstubAllGlobals wipes SteamClient.
function stubLifecycleSteamClient(): void {
  vi.stubGlobal("SteamClient", {
    GameSessions: {
      RegisterForAppLifetimeNotifications: vi.fn(() => ({ unregister: vi.fn() })),
    },
  });
}

// The reconcile matrix as a pure decision, independent of the poll, the epoch,
// localStorage and the backend. The behavioural tests below drive the same
// matrix end-to-end; these pin each cell of it directly, including the
// combinations that are awkward to stage through the running-app store.
describe("planAdoption — the reload reconcile matrix", () => {
  // The map binds APP_ID → ROM_ID and OTHER_APP_ID → OTHER_ROM_ID; anything else
  // is a foreign app Tender does not own.
  const resolveRomId = (appId: number): number | null =>
    ({ [APP_ID]: ROM_ID, [OTHER_APP_ID]: OTHER_ROM_ID })[appId] ?? null;
  const NOW = 9_000;
  const plan = (
    crumbs: { appId: number; romId: number; startMs: number }[],
    running: number[],
    tracked?: number[],
    askedWithoutPanel: Record<string, number> = {},
  ) => planAdoption(crumbs, running, new Set(tracked ?? []), resolveRomId, NOW, askedWithoutPanel);

  it("decides nothing from nothing", () => {
    expect(plan([], [])).toEqual({ adopted: [], restamped: [], orphans: [] });
  });

  it("adopts an attested session whose app is running, keeping its attested rom and start", () => {
    // The attested romId is trusted over the resolver: the open marker belongs to
    // the rom the START opened, and the binding is not stable over time.
    const crumb = { appId: APP_ID, romId: OTHER_ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [APP_ID])).toEqual({ adopted: [crumb], restamped: [], orphans: [] });
  });

  it("orphans an attested session whose app is not running", () => {
    const crumb = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [])).toEqual({ adopted: [], restamped: [], orphans: [crumb] });
  });

  it("re-stamps a running app of ours that nothing attests", () => {
    expect(plan([], [APP_ID])).toEqual({
      adopted: [],
      restamped: [{ appId: APP_ID, romId: ROM_ID, startMs: NOW }],
      orphans: [],
    });
  });

  it("re-stamps a running app whose attestation is older than what a launcher last asked for without a panel (#2936)", () => {
    const crumb = { appId: APP_ID, romId: OTHER_ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [APP_ID], [], { [APP_ID]: 6_000 })).toEqual({
      adopted: [],
      restamped: [{ appId: APP_ID, romId: ROM_ID, startMs: NOW }],
      orphans: [],
    });
  });

  it("re-stamps such an app on the rom its attestation names where the map lacks it", () => {
    const crumb = { appId: 555, romId: 99, startMs: 5_000 };

    expect(plan([crumb], [555], [], { "555": 6_000 }).restamped).toEqual([{ appId: 555, romId: 99, startMs: NOW }]);
  });

  it("adopts an attestation newer than what a launcher last asked for without a panel, or of another app", () => {
    const crumb = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [APP_ID], [], { [APP_ID]: 4_000, [OTHER_APP_ID]: 6_000 }).adopted).toEqual([crumb]);
  });

  it("orphans such an attestation whose app is not running", () => {
    const crumb = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [], [], { [APP_ID]: 6_000 })).toEqual({ adopted: [], restamped: [], orphans: [crumb] });
  });

  it("ignores a foreign running app entirely, and never orphans over it", () => {
    // The foreign app is at the HEAD, ahead of the attested one — the ordering
    // that used to make adoption drop a live session.
    const crumb = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [UNRELATED_APP_ID, APP_ID])).toEqual({
      adopted: [crumb],
      restamped: [],
      orphans: [],
    });
  });

  it("splits a mixed set: one adopted, one orphaned, one re-stamped", () => {
    const live = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };
    const gone = { appId: 555, romId: 99, startMs: 7_000 };

    expect(plan([live, gone], [APP_ID, OTHER_APP_ID])).toEqual({
      adopted: [live],
      restamped: [{ appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: NOW }],
      orphans: [gone],
    });
  });

  it("skips an app that already holds an open session, in both passes (#1589)", () => {
    // Neither re-adopted (which would reset its start) nor orphaned (which would
    // drop a live attestation) — the running session is simply left alone.
    const crumb = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };

    expect(plan([crumb], [APP_ID, OTHER_APP_ID], [APP_ID, OTHER_APP_ID])).toEqual({
      adopted: [],
      restamped: [],
      orphans: [],
    });
  });
});

describe("sessionManager lifecycle forwarding", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    stubLifecycleSteamClient();
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(APP_ID)]: ROM_ID });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("records the start and finalizes the session on stop", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    vi.setSystemTime(120_000); // 2 min of play
    await stopGame(lifetime);

    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
    // Suspend accounting is a backend concern now — the frontend forwards no
    // suspend duration.
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("logs every listed entry's display status when Steam reports a start", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    stubListedWithStatus([{ appid: APP_ID, status: 1 }]);

    await startGame(lifetime);

    expect(backend.logInfo).toHaveBeenCalledWith(
      `App start reported: appId=${APP_ID}, SteamUIStore.RunningApps=[${APP_ID}:1]`,
    );
  });

  it("updates the playtime display when finalize returns a total", async () => {
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE, total_seconds: 42 });
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    await stopGame(lifetime);

    // appStore mutation stays frontend — the appId is resolved from the map.
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 42);
  });

  it("does not track a non-RomM app", async () => {
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({}); // APP_ID unmapped
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    await stopGame(lifetime);

    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
  });

  // #1624: the start path takes the app id from the notification itself. The
  // running-app store must not be consulted — see the reader's docstring.
  it("opens the session for the app the notification names, not the running-app head", async () => {
    // A DIFFERENT app sits at the head of the store. A start Steam's own Play
    // makes is unshifted to the head, one the reconciler notices is appended at
    // the tail, so the head may name some other running game; trusting it would
    // open a session on the wrong app and leave this one's stop finalizing nothing.
    stubRunningApp(OTHER_APP_ID, "Other");
    await initSessionManager();
    const lifetime = captureLifetimeCb();

    await startApp(lifetime, APP_ID);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);

    vi.setSystemTime(60_000);
    await stopApp(lifetime, APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("records the start without stalling the lifecycle chain on a timer", async () => {
    // The 500ms wait existed only so the running-app head could populate. With
    // that read gone it stalls every queued lifecycle event behind it — advancing
    // no time at all must already have recorded the start.
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    lifetime({ bRunning: true, unAppID: APP_ID });
    await vi.advanceTimersByTimeAsync(0);

    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
  });

  it("dispatches romm_data_changed on stop even when the post-exit sync failed (#1334)", async () => {
    // A failed post-exit sync must still refresh open surfaces so the panel
    // drops any stale green "synced" for a file now pending upload.
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({
      total_seconds: null,
      sync: {
        offline: false,
        success: false,
        synced: 0,
        uploaded: 0,
        downloaded: 0,
        conflicts: [],
        failure_toast: "Access denied — your account lacks permissions for this action",
        conflicts_toast: null,
      },
      migration: null,
    });
    const dataChanged: unknown[] = [];
    const listener = (e: Event) => dataChanged.push((e as CustomEvent).detail);
    globalThis.addEventListener("romm_data_changed", listener);
    try {
      await initDrainingAdoptionPoll();
      const lifetime = captureLifetimeCb();

      await startGame(lifetime);
      await stopGame(lifetime);

      expect(dataChanged).toContainEqual({ type: "save_sync", rom_id: ROM_ID });
    } finally {
      globalThis.removeEventListener("romm_data_changed", listener);
    }
  });
});

// The liveness predicate both launch surfaces read synchronously — the Play
// button to seed and self-heal its Resume overlay, the interceptor to skip its
// cancel-then-gate funnel for an already-running game. It must discriminate by
// rom: answering "yes" for a rom that is not the live one would skip the
// pre-launch sync for a game that is not running.
describe("sessionManager isSessionActive", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    stubLifecycleSteamClient();
    stubNothingRunning();
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("is false with no session open", async () => {
    await initDrainingAdoptionPoll();

    expect(isSessionActive(ROM_ID)).toBe(false);
  });

  it("is true for the live rom and false for any other", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startApp(lifetime, APP_ID);

    expect(isSessionActive(ROM_ID)).toBe(true);
    expect(isSessionActive(OTHER_ROM_ID)).toBe(false);
  });

  it("goes false again once the session's own app stops", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startApp(lifetime, APP_ID);
    await stopApp(lifetime, APP_ID);

    expect(isSessionActive(ROM_ID)).toBe(false);
  });
});

// The one answer to "is this game running"; its rules are on
// save-file-sync-architecture.md, "Is the game running".
describe("sessionManager readGameRunning", () => {
  // A RomM shortcut the map does not hold: its start opens no session, so only
  // the store and the observed stop can answer for it.
  const UNMAPPED_APP_ID = 300;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    stubLifecycleSteamClient();
    stubNothingRunning();
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("is not running once the game's stop was seen, though the store still lists it", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await startApp(lifetime, APP_ID);
    await stopApp(lifetime, APP_ID);
    stubRunningApp(APP_ID);

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(false);
    expect(reading.decidedBy).toBe("stop");
  });

  it("is running when the store lists a game whose start was never seen", async () => {
    await initDrainingAdoptionPoll();
    stubRunningApp(APP_ID);

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(true);
    expect(reading.decidedBy).toBe("store");
  });

  it("lets the store answer again once a new start follows the stop, even one that opens no session", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await stopApp(lifetime, UNMAPPED_APP_ID);
    stubRunningApp(UNMAPPED_APP_ID);
    expect(readGameRunning(UNMAPPED_APP_ID, undefined).running).toBe(false);

    await startApp(lifetime, UNMAPPED_APP_ID);

    const reading = readGameRunning(UNMAPPED_APP_ID, undefined);
    expect(reading.running).toBe(true);
    expect(reading.decidedBy).toBe("store");
  });

  it("is running while the session is live, though the store reports nothing", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await startApp(lifetime, APP_ID);
    stubNothingRunning();

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(true);
    expect(reading.decidedBy).toBe("session");
  });

  it("is not running when neither the session nor the store says so", async () => {
    await initDrainingAdoptionPoll();

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(false);
    expect(reading.decidedBy).toBe("none");
  });

  it("keeps another app's stop from overruling the store for this one", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await stopApp(lifetime, UNRELATED_APP_ID);
    stubRunningApps([
      { appid: APP_ID, display_name: "Game" },
      { appid: UNRELATED_APP_ID, display_name: "Other" },
    ]);

    expect(readGameRunning(APP_ID, ROM_ID).running).toBe(true);
    expect(readGameRunning(UNRELATED_APP_ID, null).running).toBe(false);
  });

  it("sees a stop at once, while the lifecycle chain is still held by another game's finalize", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await startApp(lifetime, OTHER_APP_ID);
    vi.mocked(backend.finalizeGameSession).mockReturnValue(new Promise(() => {}));
    await stopApp(lifetime, OTHER_APP_ID);

    lifetime({ bRunning: false, unAppID: UNMAPPED_APP_ID });
    stubRunningApp(UNMAPPED_APP_ID);

    expect(readGameRunning(UNMAPPED_APP_ID, undefined).decidedBy).toBe("stop");
  });

  it("lets the store answer after a JS-context rebuild, which forgets every stop seen before it", async () => {
    await initDrainingAdoptionPoll();
    await stopApp(captureLifetimeCb(), UNMAPPED_APP_ID);

    await loadSessionManager();
    stubRunningApp(UNMAPPED_APP_ID);
    await initSessionManager();

    expect(readGameRunning(UNMAPPED_APP_ID, undefined).decidedBy).toBe("store");
  });

  it.each([
    ["ReadyToLaunch", 11],
    ["Launching", 1],
  ])("is not running when the store lists the game reading %s", async (_name, status) => {
    await initDrainingAdoptionPoll();
    stubListedWithStatus([{ appid: APP_ID, status }]);

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(false);
    expect(reading.decidedBy).toBe("none");
  });

  it("is running when the store lists the game reading Running", async () => {
    await initDrainingAdoptionPoll();
    stubListedWithStatus([{ appid: APP_ID, status: 4 }]);

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(true);
    expect(reading.decidedBy).toBe("store");
  });

  it("names each listed entry's display status in its diagnostics", async () => {
    await initDrainingAdoptionPoll();
    stubListedWithStatus([
      { appid: APP_ID, status: 11 },
      { appid: OTHER_APP_ID, status: 4 },
    ]);

    expect(readGameRunning(APP_ID, ROM_ID).diagnostics).toBe(
      `decided by none: session=none, stopObserved=no, SteamUIStore.RunningApps=[${APP_ID}:11,${OTHER_APP_ID}:4]`,
    );
  });

  it("is running when the store lists the game with a display status that cannot be read", async () => {
    await initDrainingAdoptionPoll();
    vi.stubGlobal("SteamUIStore", { RunningApps: [{ appid: APP_ID, display_name: "Game" }] });

    const reading = readGameRunning(APP_ID, ROM_ID);

    expect(reading.running).toBe(true);
    expect(reading.decidedBy).toBe("store");
  });

  it("states every signal in its diagnostics, naming the one that decided", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await startApp(lifetime, APP_ID);
    await stopApp(lifetime, APP_ID);
    stubListedWithStatus([{ appid: APP_ID, status: 4 }]);

    expect(readGameRunning(APP_ID, ROM_ID).diagnostics).toBe(
      `decided by stop: session=none, stopObserved=yes, SteamUIStore.RunningApps=[${APP_ID}:4]`,
    );
  });
});

describe("sessionManager post-exit save-sync toast (#1481)", () => {
  // The directional completion toast is rendered frontend-side from the transfer
  // counts via `saveSyncToastBody`; the offline/failure body stays backend-owned
  // (`failure_toast`). These pin both surfaces onto the finalize payload.
  type SyncOverride = Partial<backend.SessionFinalizeResult["sync"]>;

  const finalizeWithSync = (override: SyncOverride) =>
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({
      ...IDLE_FINALIZE,
      sync: { ...IDLE_FINALIZE.sync, ...override },
    });

  const runStop = async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await startGame(lifetime);
    await stopGame(lifetime);
  };

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    stubLifecycleSteamClient();
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(APP_ID)]: ROM_ID });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders the upload-only directional toast from the counts", async () => {
    finalizeWithSync({ success: true, uploaded: 2, downloaded: 0 });
    await runStop();
    expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Tender", body: "Saves uploaded to RomM" }),
    );
  });

  it("renders the both-directions directional toast from the counts", async () => {
    finalizeWithSync({ success: true, uploaded: 1, downloaded: 2 });
    await runStop();
    expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
      expect.objectContaining({ body: "Saves synced with RomM (1 up, 2 down)" }),
    );
  });

  it("renders the backend-owned failure_toast when the sync failed", async () => {
    finalizeWithSync({ success: false, uploaded: 0, downloaded: 0, failure_toast: "Failed to sync saves after exit" });
    await runStop();
    expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Tender", body: "Failed to sync saves after exit" }),
    );
  });

  it("fires no toast when nothing moved and there was no failure (zero-case)", async () => {
    // IDLE_FINALIZE is success=true with zero counts and no failure_toast.
    finalizeWithSync({ success: true, uploaded: 0, downloaded: 0, failure_toast: null });
    await runStop();
    expect(vi.mocked(toaster.toast)).not.toHaveBeenCalled();
  });

  it("does not render the failure_toast on a successful transfer (mutual exclusivity)", async () => {
    // A success result carries failure_toast=null by construction; even if a
    // stray body slipped through, the directional path wins on success.
    finalizeWithSync({ success: true, uploaded: 3, downloaded: 0, failure_toast: null });
    await runStop();
    const bodies = vi.mocked(toaster.toast).mock.calls.map((c) => c[0].body);
    expect(bodies).toContain("Saves uploaded to RomM");
    expect(bodies).not.toContain("Failed to sync saves after exit");
  });

  it("fires the additive conflicts toast alongside the directional toast", async () => {
    finalizeWithSync({
      success: true,
      uploaded: 1,
      downloaded: 0,
      conflicts_toast: "2 save conflicts need resolution",
    });
    await runStop();
    const bodies = vi.mocked(toaster.toast).mock.calls.map((c) => c[0].body);
    expect(bodies).toContain("Saves uploaded to RomM");
    expect(bodies).toContain("2 save conflicts need resolution");
  });

  it("says playtime and saves were not synced when a cleanup refuses the finalize, and logs the refusal", async () => {
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({
      success: false,
      reason: "prune_active",
      message: "A removed-game cleanup is in progress",
    });
    await runStop();
    expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Tender",
        body: "Playtime and saves for this session were not synced — a removed-game cleanup was running",
      }),
    );
    expect(backend.logWarn).toHaveBeenCalledWith(
      `Finalize for romId=${ROM_ID} refused (prune_active): A removed-game cleanup is in progress`,
    );
    expect(backend.logError).not.toHaveBeenCalled();
    expect(updatePlaytimeDisplay).not.toHaveBeenCalled();
  });

  it("shows any other refusal of the finalize in its own words, and logs it", async () => {
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({
      success: false,
      reason: "blocked_by_update",
      message: "An update is being installed",
    });
    await runStop();
    const bodies = vi.mocked(toaster.toast).mock.calls.map((c) => c[0].body);
    expect(bodies).toEqual(["An update is being installed"]);
    expect(backend.logWarn).toHaveBeenCalledWith(
      `Finalize for romId=${ROM_ID} refused (blocked_by_update): An update is being installed`,
    );
    expect(backend.logError).not.toHaveBeenCalled();
    expect(updatePlaytimeDisplay).not.toHaveBeenCalled();
  });
});

describe("sessionManager reload adoption", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    stubLifecycleSteamClient();
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(APP_ID)]: ROM_ID });
    vi.mocked(backend.recordSessionStart).mockResolvedValue({ success: true });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("adopts a matching breadcrumb without re-stamping the marker, then finalizes on stop", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubRunningApp(APP_ID);

    await initSessionManager();

    // Case (a): the durable marker is preserved — no re-stamp.
    expect(backend.recordSessionStart).not.toHaveBeenCalled();

    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);

    // The original rom is finalized on stop.
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
  });

  describe("a game started without a panel (#2936 D5)", () => {
    const OLD = { appId: APP_ID, romId: ROM_ID, startMs: 5_000 };

    beforeEach(() => {
      vi.setSystemTime(60_000);
      seedSessions([OLD]);
      stubRunningApp(APP_ID);
    });

    it("counts from the panel's load, though an older session left its breadcrumb", async () => {
      vi.mocked(backend.getStartRequestsWithoutPanel).mockResolvedValueOnce({ [String(APP_ID)]: 50_000 });

      await initSessionManager();

      expect(backend.recordSessionStart).toHaveBeenCalledExactlyOnceWith(ROM_ID);
      expect(readSessions()).toEqual([{ ...OLD, startMs: 60_000 }]);
    });

    it("is adopted as attested where the panel saw a later start of it", async () => {
      vi.mocked(backend.getStartRequestsWithoutPanel).mockResolvedValueOnce({ [String(APP_ID)]: 4_000 });

      await initSessionManager();

      expect(backend.recordSessionStart).not.toHaveBeenCalled();
      expect(readSessions()).toEqual([OLD]);
    });

    it("is adopted as attested where the backend cannot say, and that is logged", async () => {
      vi.mocked(backend.getStartRequestsWithoutPanel).mockRejectedValueOnce(new Error("broke"));

      await initSessionManager();

      expect(backend.recordSessionStart).not.toHaveBeenCalled();
      expect(readSessions()).toEqual([OLD]);
      expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("broke"));
    });

    it("is adopted as attested where the backend does not answer in time, and that is logged", async () => {
      vi.mocked(backend.getStartRequestsWithoutPanel).mockReturnValueOnce(new Promise(() => undefined));

      const init = initSessionManager();
      await vi.advanceTimersByTimeAsync(4_999);
      expect(backend.logError).not.toHaveBeenCalled();
      await vi.advanceTimersByTimeAsync(1);
      await init;

      expect(readSessions()).toEqual([OLD]);
      expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("timed out after 5000ms"));
    });

    it("is not asked about while no breadcrumb names a running app", async () => {
      localStorage.clear();

      await initSessionManager();

      expect(backend.getStartRequestsWithoutPanel).not.toHaveBeenCalled();
    });
  });

  it("adopts an attested session whose app's display status cannot be read", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    vi.stubGlobal("SteamUIStore", { RunningApps: [{ appid: APP_ID, display_name: "Game" }] });

    await initSessionManager();

    expect(backend.logInfo).not.toHaveBeenCalledWith(expect.stringContaining("orphaned"));
    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("adopts an attested session whose app still reads Launching", async () => {
    // Measured: a game Steam has reported started can read Launching for a while.
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubListedWithStatus([{ appid: APP_ID, status: 1 }]);

    await initDrainingAdoptionPoll();

    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.logInfo).not.toHaveBeenCalledWith(expect.stringContaining("orphaned"));
    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("adopts a game still reading Launching with no breadcrumb and re-stamps the marker", async () => {
    stubListedWithStatus([{ appid: APP_ID, status: 1 }]);

    await initDrainingAdoptionPoll();

    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
    expect(readSessions()).toEqual([expect.objectContaining({ appId: APP_ID, romId: ROM_ID })]);
  });

  it("adopts a running game with no breadcrumb and re-stamps the marker", async () => {
    stubRunningApp(APP_ID);

    await initSessionManager();

    // Case (a′): re-stamp exactly once, then attest with a fresh breadcrumb so
    // a later reload adopts via case (a) instead of re-stamping again.
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
    expect(readSessions()).toEqual([expect.objectContaining({ appId: APP_ID, romId: ROM_ID })]);
  });

  it("adopts and re-stamps the running game while orphaning a breadcrumb for a different app", async () => {
    // Stale breadcrumb for an app that is not running, in the pre-#1624 shape.
    // Its app never surfaces, so the poll spends its whole budget waiting for it.
    seedV1Session({ appId: 555, romId: 99, startMs: 5_000 });
    stubRunningApp(APP_ID);

    await initDrainingAdoptionPoll();

    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
    // The running game is adopted on its own terms; the stale attestation is
    // orphaned rather than transplanted onto it.
    expect(readSessions()).toEqual([expect.objectContaining({ appId: APP_ID, romId: ROM_ID })]);
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("orphaned"));
  });

  it("clears the breadcrumb and does not adopt when nothing is running", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubNothingRunning();

    // Nothing ever runs → the poll times out and the breadcrumb is orphan-cleared.
    await initDrainingAdoptionPoll();

    // Case (b): orphaned — breadcrumb dropped, no adoption, no fabricated end.
    expect(readCrumb()).toBeNull();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();

    const lifetime = captureLifetimeCb();
    // A stop with no adopted session is a no-op — nothing to finalize.
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();

    // The next real start → stop still works normally.
    await startGame(lifetime);
    vi.setSystemTime(30_000);
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("does not adopt when a non-RomM app is running", async () => {
    stubRunningApp(999, "Other");

    await initSessionManager();

    expect(backend.recordSessionStart).not.toHaveBeenCalled();

    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
  });

  it("leaves no breadcrumb after a normal start then stop", async () => {
    stubNothingRunning();
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    // Breadcrumb written during start.
    expect(readCrumb()).not.toBeNull();

    vi.setSystemTime(60_000);
    await stopGame(lifetime);
    // Cleared on stop — no residue.
    expect(readCrumb()).toBeNull();
  });

  it("degrades to re-stamping when localStorage throws", async () => {
    stubRunningApp(APP_ID);
    // happy-dom's localStorage is a Proxy — swap the whole global (restored by
    // the global afterEach's vi.unstubAllGlobals) rather than spying a method.
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("storage blocked");
      },
      setItem: () => {
        throw new Error("storage blocked");
      },
      removeItem: vi.fn(),
      clear: vi.fn(),
    });

    await expect(initSessionManager()).resolves.toBeUndefined();

    // Both read and write throw → no usable breadcrumb, best-effort write
    // swallowed → case (a′): marker re-stamped once, no crash.
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
  });

  it("survives a full reload: start, reload, re-init, stop finalizes the original rom", async () => {
    stubNothingRunning();
    // No game at first load → the adoption poll times out before init settles.
    await initDrainingAdoptionPoll();
    const lifetime1 = captureLifetimeCb();

    // Start after the poll window (times are absolute; the poll drained to 15s).
    vi.setSystemTime(20_000);
    await startGame(lifetime1);
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);

    // Reload: the fresh module holds none of the old one's sessions, but the
    // breadcrumb in localStorage survives it.
    vi.setSystemTime(120_000);
    await loadSessionManager();
    expect(readCrumb()).not.toBeNull();

    // Re-init while the game is still running — the poll sees the running app
    // on its first round and adopts via the surviving breadcrumb.
    stubRunningApp(APP_ID);
    await initSessionManager();
    // Case (a): durable marker preserved — no second record_session_start.
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);

    const lifetime2 = captureLifetimeCb();
    vi.setSystemTime(180_000);
    await stopGame(lifetime2);

    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  // #1624: the durable row is versioned, and the version is branched on BEFORE
  // any field is read. A row written by the PREVIOUS release must upgrade in
  // place — treating it as unusable would silently discard the pre-upgrade span
  // of a session that is still running, on the very first reload after an update.
  it("upgrades a v1 breadcrumb in place: adopted via (a), marker untouched, row rewritten as v2", async () => {
    seedV1Session({ appId: APP_ID, romId: ROM_ID, startMs: 5_000 });
    stubRunningApp(APP_ID);

    await initSessionManager();

    // The pre-upgrade start survives: no re-stamp, and the rewritten row carries
    // the ORIGINAL startMs rather than "now".
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readCrumb()).toEqual({ v: 2, sessions: [{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }] });

    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("keeps the sound entries of a v2 row when one entry is malformed", async () => {
    // Per-entry tolerance: a single corrupt entry must not void its siblings.
    localStorage.setItem(
      BREADCRUMB_KEY,
      JSON.stringify({
        v: 2,
        sessions: [
          { appId: "not-a-number", romId: ROM_ID },
          { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
        ],
      }),
    );
    stubRunningApp(APP_ID);

    await initSessionManager();

    // The good entry still attests the running session — adopted via (a).
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
  });

  it("treats a future-version breadcrumb as unusable and re-stamps (a′)", async () => {
    // A row from a schema this build knows nothing about: its fields cannot be
    // trusted even if they happen to look right.
    localStorage.setItem(BREADCRUMB_KEY, JSON.stringify({ v: 3, sessions: [{ appId: APP_ID, romId: ROM_ID }] }));
    stubRunningApp(APP_ID);

    await initSessionManager();

    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
    // Overwritten with a fresh row in the current shape.
    expect(readCrumb()).toEqual({ v: 2, sessions: [{ appId: APP_ID, romId: ROM_ID, startMs: 0 }] });
  });

  it("treats a v2 row whose sessions are missing or not a list as unusable and re-stamps (a′)", async () => {
    localStorage.setItem(BREADCRUMB_KEY, JSON.stringify({ v: 2 }));
    stubRunningApp(APP_ID);

    await initSessionManager();

    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);

    await loadSessionManager();
    vi.clearAllMocks();
    localStorage.setItem(BREADCRUMB_KEY, JSON.stringify({ v: 2, sessions: { appId: APP_ID } }));

    await initSessionManager();

    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
  });

  it("treats a non-object breadcrumb JSON as unusable and re-stamps (a′)", async () => {
    // Valid JSON but not an object — no version to branch on.
    localStorage.setItem(BREADCRUMB_KEY, JSON.stringify(42));
    stubRunningApp(APP_ID);

    await initSessionManager();

    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(readSessions()).toEqual([expect.objectContaining({ appId: APP_ID, romId: ROM_ID })]);
  });

  it("survives a rejected recordSessionStart during adoption", async () => {
    vi.mocked(backend.recordSessionStart).mockRejectedValueOnce(new Error("network down"));
    stubRunningApp(APP_ID);

    // (a′) awaits recordSessionStart; its rejection is caught, not surfaced.
    await expect(initSessionManager()).resolves.toBeUndefined();
    expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("record session start on adoption"));

    // The breadcrumb is written before the failing call, and the session is
    // still adopted — a subsequent stop finalizes the original rom.
    expect(readSessions()).toEqual([expect.objectContaining({ appId: APP_ID, romId: ROM_ID })]);
    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  // #1624: liveness is a MEMBERSHIP question. Adoption used to read only the head
  // of the running-app list, so a foreign app in the foreground orphaned a RomM
  // game that was still running right behind it — losing its playtime and its
  // post-exit save sync.
  it("adopts a running game listed behind a foreground foreign app", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubRunningApps([
      { appid: 999, display_name: "Other" },
      { appid: APP_ID, display_name: "Game" },
    ]);

    await initSessionManager();

    // Attested and running → adopted as attested, marker untouched, row kept.
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    expect(backend.logInfo).not.toHaveBeenCalledWith(expect.stringContaining("orphaned"));

    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  // #1624: adoption reconciles the whole attested SET against the whole running
  // set, so any number of concurrent games recovers from one reload.
  it("restores two attested sessions when both games are still running", async () => {
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    seedSessions([
      { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
      { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 7_000 },
    ]);
    stubRunningApps([
      { appid: APP_ID, display_name: "Game" },
      { appid: OTHER_APP_ID, display_name: "Other Game" },
    ]);
    const sessionEvents: unknown[] = [];
    const listener = (e: WindowEventMap["romm_session_changed"]) => sessionEvents.push(e.detail);
    globalThis.addEventListener("romm_session_changed", listener);

    try {
      await initSessionManager();

      // Both attested spans survive: neither marker is re-stamped, both rows are
      // kept verbatim, and both surfaces are told their game is live.
      expect(backend.recordSessionStart).not.toHaveBeenCalled();
      expect(readSessions()).toEqual([
        { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
        { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 7_000 },
      ]);
      expect(sessionEvents).toEqual([
        { running: true, appId: APP_ID, romId: ROM_ID },
        { running: true, appId: OTHER_APP_ID, romId: OTHER_ROM_ID },
      ]);

      // Each adopted session finalizes on its own app's exit.
      const lifetime = captureLifetimeCb();
      await stopApp(lifetime, OTHER_APP_ID);
      expect(backend.finalizeGameSession).toHaveBeenCalledTimes(1);
      expect(backend.finalizeGameSession).toHaveBeenCalledWith(OTHER_ROM_ID);
      await stopApp(lifetime, APP_ID);
      expect(backend.finalizeGameSession).toHaveBeenCalledTimes(2);
      expect(backend.finalizeGameSession).toHaveBeenLastCalledWith(ROM_ID);
    } finally {
      globalThis.removeEventListener("romm_session_changed", listener);
    }
  });

  it("waits for a late-surfacing attested app instead of orphaning it", async () => {
    // The store omits apps whose overview has not loaded yet, so a reading that
    // already lists one concurrent game can still be missing its sibling.
    // Settling on the first non-empty reading would orphan the straggler.
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    seedSessions([
      { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
      { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 7_000 },
    ]);
    stubRunningApp(APP_ID);

    const init = initSessionManager();
    await vi.advanceTimersByTimeAsync(1_000); // rounds pass with only one app listed
    stubRunningApps([
      { appid: APP_ID, display_name: "Game" },
      { appid: OTHER_APP_ID, display_name: "Other Game" },
    ]);
    await vi.advanceTimersByTimeAsync(500);
    await init;

    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.logInfo).not.toHaveBeenCalledWith(expect.stringContaining("orphaned"));
    expect(readSessions()).toEqual([
      { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
      { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 7_000 },
    ]);
  });

  it("adopts the attested session that is still running and orphans the one that is not", async () => {
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    seedSessions([
      { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
      { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 7_000 },
    ]);
    stubRunningApp(APP_ID);

    // The second game's app never surfaces — the poll waits out its budget for it.
    await initDrainingAdoptionPoll();

    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining(`orphaned`));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining(`romId=${OTHER_ROM_ID}`));

    // The survivor still finalizes; the orphan's app is no longer tracked.
    const lifetime = captureLifetimeCb();
    await stopApp(lifetime, OTHER_APP_ID);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
    await stopApp(lifetime, APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("adopts an attested game as-is alongside an unattested one it re-stamps", async () => {
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    vi.setSystemTime(9_000);
    stubRunningApps([
      { appid: APP_ID, display_name: "Game" },
      { appid: OTHER_APP_ID, display_name: "Other Game" },
    ]);

    await initSessionManager();

    // Exactly one re-stamp — the attested game keeps its span, the unattested one
    // gets a truthful lower bound from now.
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(OTHER_ROM_ID);
    expect(readSessions()).toEqual([
      { appId: APP_ID, romId: ROM_ID, startMs: 5_000 },
      { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 9_000 },
    ]);
  });

  it("adopts the romId the breadcrumb attests, not the one the map now resolves", async () => {
    // The appId → romId binding is 1:1 at any instant but not stable over time —
    // a version switch moves the shortcut to a different rom row. The durable
    // marker belongs to the rom the START opened, so re-stamping the map's
    // CURRENT rom would open a second marker and leave the original dangling.
    seedSessions([{ appId: APP_ID, romId: OTHER_ROM_ID, startMs: 5_000 }]);
    stubRunningApp(APP_ID); // the map binds APP_ID to ROM_ID, not OTHER_ROM_ID

    await initSessionManager();

    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: OTHER_ROM_ID, startMs: 5_000 }]);

    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(OTHER_ROM_ID);
  });

  it("orphans an attested session when only a foreign app is running", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubRunningApp(999, "Other");

    // The attested app never surfaces, so the poll waits out its budget before
    // concluding the session ended while no panel was loaded to see it stop.
    await initDrainingAdoptionPoll();

    expect(readCrumb()).toBeNull();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("orphaned"));
    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
  });

  it("swallows a localStorage failure while clearing an orphaned breadcrumb", async () => {
    // Live breadcrumb present, nothing running (case b) → clear is attempted,
    // but removeItem throws. The failure must be contained, not surfaced.
    vi.stubGlobal("localStorage", {
      getItem: () => JSON.stringify({ v: 1, appId: APP_ID, romId: ROM_ID, startMs: 5_000 }),
      setItem: vi.fn(),
      removeItem: () => {
        throw new Error("storage blocked");
      },
      clear: vi.fn(),
    });
    stubNothingRunning();

    // Nothing running → the poll times out, then the orphaned-breadcrumb clear
    // hits the throwing removeItem, which must be swallowed.
    const init = initSessionManager();
    await vi.advanceTimersByTimeAsync(ADOPTION_POLL_MAX_MS);
    await expect(init).resolves.toBeUndefined();

    expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("clear session breadcrumb"));
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
  });

  it("tolerates a throwing running-app getter without erroring adoption", async () => {
    // Steam's running-app accessor faulting must not crash init. The reader
    // catches the throw and notes it in the diagnostics, so adoption reaches its
    // normal timeout verdict instead of erroring out (#1148 round 2) — the
    // pre-fix unguarded read let the throw escape to the adoption .catch.
    vi.stubGlobal("SteamUIStore", {
      get RunningApps(): unknown {
        throw new Error("running-app read failed");
      },
    });

    // Nothing readable → the poll times out and init resolves cleanly.
    const init = initSessionManager();
    await vi.advanceTimersByTimeAsync(ADOPTION_POLL_MAX_MS);
    await expect(init).resolves.toBeUndefined();

    // No adoption error surfaced; the timed-out round logged what the store
    // reported, i.e. that it threw.
    expect(backend.logError).not.toHaveBeenCalledWith(expect.stringContaining("Session adoption error"));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("threw:"));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("no running app"));
  });

  it("tolerates an entirely absent running-app store without erroring adoption", async () => {
    // SteamUIStore intentionally not stubbed — on a build/timing where the
    // global is genuinely absent, a bare read would throw ReferenceError out of
    // the poll. Adoption must still reach its ordinary timeout verdict.
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);

    const init = initSessionManager();
    await vi.advanceTimersByTimeAsync(ADOPTION_POLL_MAX_MS);
    await expect(init).resolves.toBeUndefined();

    expect(backend.logError).not.toHaveBeenCalledWith(expect.stringContaining("Session adoption error"));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("no-store"));
    // Case (b): nothing attested as running → the breadcrumb is orphan-cleared.
    expect(readCrumb()).toBeNull();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
  });

  // The store can report an EMPTY running-app list for several seconds while
  // the game is still running (`runningApps.ts` states the measurement), so a
  // one-shot read would orphan a live session. Adoption polls.
  it("adopts a matching breadcrumb once the store reports the app mid-poll, no orphan log", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubNothingRunning();

    const init = initSessionManager();
    // Four polls into the empty-store window, the store is still empty.
    await vi.advanceTimersByTimeAsync(2_000);
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    // Steam finally populates the running app; the next poll sees it.
    stubRunningApp(APP_ID);
    await vi.advanceTimersByTimeAsync(500);
    await init;

    // Case (a): the matching breadcrumb is adopted without a re-stamp, and the
    // session was never logged as orphaned.
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.logInfo).not.toHaveBeenCalledWith(expect.stringContaining("orphaned"));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("running app appeared"));

    // The adopted session finalizes on stop.
    const lifetime = captureLifetimeCb();
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("orphans an attested session whose app Steam lists only as left behind after its exit", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubListedWithStatus([{ appid: APP_ID, status: 11 }]);

    await initDrainingAdoptionPoll();

    expect(readCrumb()).toBeNull();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("orphaned"));
  });

  it("re-stamps no session for an app of ours Steam lists only as left behind after its exit", async () => {
    stubListedWithStatus([{ appid: APP_ID, status: 11 }]);

    await initDrainingAdoptionPoll();

    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readCrumb()).toBeNull();
  });

  it("orphan-clears the breadcrumb after the poll times out with nothing running", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubNothingRunning();

    await initDrainingAdoptionPoll();

    expect(readCrumb()).toBeNull();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("no running app"));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("orphaned"));
  });

  it("stays silent when the poll times out with no breadcrumb", async () => {
    stubNothingRunning();

    await initDrainingAdoptionPoll();

    expect(readCrumb()).toBeNull();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    // No breadcrumb to orphan — the timeout is a no-op beyond the poll log.
    expect(backend.logInfo).not.toHaveBeenCalledWith(expect.stringContaining("orphaned"));
    expect(backend.logInfo).toHaveBeenCalledWith(expect.stringContaining("no running app"));
  });

  it("queues a racing stop behind the poll so it finalizes after adoption", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 1_000 }]);
    stubNothingRunning();

    const init = initSessionManager();
    // Let init register the lifetime hook and enter the poll.
    await vi.advanceTimersByTimeAsync(500);
    const lifetime = captureLifetimeCb();

    // A stop arrives WHILE the poll is still running. It queues on the lifecycle
    // chain behind the in-flight adoption task rather than interleaving with it.
    lifetime({ bRunning: false, unAppID: APP_ID });

    // The game becomes visible; the poll resolves and adoption (a) runs first.
    stubRunningApp(APP_ID);
    await vi.advanceTimersByTimeAsync(500);
    await init;
    await vi.advanceTimersByTimeAsync(0); // flush the queued stop task

    // Ordering proof: the stop finalized the ADOPTED session. Had the stop run
    // before adoption, activeRomId would still be null and handleGameStop a
    // no-op (no finalize).
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
  });
});
// #1313: the state-aware Resume button reacts to session start/stop without
// polling by listening for the romm_session_changed DOM event. These pin that
// sessionManager dispatches it (running:true on start + reload-adoption,
// running:false on stop) with the appId+romId the button matches on.
describe("sessionManager session-changed dispatch (#1313)", () => {
  let sessionEvents: { running: boolean; appId: number; romId: number }[];
  let sessionListener: (e: WindowEventMap["romm_session_changed"]) => void;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    vi.stubGlobal("SteamClient", {
      GameSessions: {
        RegisterForAppLifetimeNotifications: vi.fn(() => ({ unregister: vi.fn() })),
      },
      System: {
        RegisterForOnSuspendRequest: vi.fn(() => ({ unregister: vi.fn() })),
        RegisterForOnResumeFromSuspend: vi.fn(() => ({ unregister: vi.fn() })),
      },
    });
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(APP_ID)]: ROM_ID });
    vi.mocked(backend.recordSessionStart).mockResolvedValue({ success: true });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({
      total_seconds: null,
      sync: {
        offline: false,
        success: true,
        synced: 0,
        uploaded: 0,
        downloaded: 0,
        conflicts: [],
        failure_toast: null,
        conflicts_toast: null,
      },
      migration: null,
    });
    sessionEvents = [];
    sessionListener = (e) => sessionEvents.push(e.detail);
    globalThis.addEventListener("romm_session_changed", sessionListener);
  });

  afterEach(() => {
    globalThis.removeEventListener("romm_session_changed", sessionListener);
    vi.useRealTimers();
  });

  it("dispatches running:true on game start and running:false on stop", async () => {
    stubNothingRunning();
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    expect(sessionEvents).toContainEqual({ running: true, appId: APP_ID, romId: ROM_ID });

    sessionEvents.length = 0;
    vi.setSystemTime(60_000);
    await stopGame(lifetime);
    expect(sessionEvents).toContainEqual({ running: false, appId: APP_ID, romId: ROM_ID });
  });

  it("dispatches running:true when adopting a running session via a matching breadcrumb", async () => {
    // A v1 row, extra keys and all — the lift ignores what it does not know.
    localStorage.setItem(
      BREADCRUMB_KEY,
      JSON.stringify({ v: 1, appId: APP_ID, romId: ROM_ID, startMs: 5_000, pausedMs: 0 }),
    );
    stubRunningApp(APP_ID);

    await initSessionManager();

    expect(sessionEvents).toContainEqual({ running: true, appId: APP_ID, romId: ROM_ID });
  });

  it("dispatches running:true when adopting a running session with no breadcrumb", async () => {
    stubRunningApp(APP_ID);

    await initSessionManager();

    expect(sessionEvents).toContainEqual({ running: true, appId: APP_ID, romId: ROM_ID });
  });

  it("does not dispatch a session event when nothing is running at init", async () => {
    stubNothingRunning();
    await initDrainingAdoptionPoll();
    expect(sessionEvents).toEqual([]);
  });
});

// #1621: RegisterForAppLifetimeNotifications fires for EVERY app Steam tracks,
// so the stop path must finalize only the app that opened the active session.
// Finalizing on a foreign app's exit recorded the wrong playtime AND ran the
// post-exit save sync against a game still holding its save file open.
describe("sessionManager stop scoping (#1621)", () => {
  // finalizeGameSession is the single endpoint behind BOTH the playtime write and
  // the post-exit save sync, so "not called" is the direct assertion that neither
  // ran. total_seconds makes the playtime display write observable too.
  const FINALIZE_WITH_PLAYTIME = { ...IDLE_FINALIZE, total_seconds: 99 };

  let dataChanged: unknown[];
  let dataListener: (e: Event) => void;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    stubLifecycleSteamClient();
    // Two RomM shortcuts in the map; the unrelated app is deliberately absent.
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    vi.mocked(backend.recordSessionStart).mockResolvedValue({ success: true });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...FINALIZE_WITH_PLAYTIME });
    // Nothing in the running-app store, so reload-adoption is inert here and each
    // start is addressable per app via its notification's unAppID.
    stubNothingRunning();
    dataChanged = [];
    dataListener = (e: Event) => dataChanged.push((e as CustomEvent).detail);
    globalThis.addEventListener("romm_data_changed", dataListener);
  });

  afterEach(() => {
    globalThis.removeEventListener("romm_data_changed", dataListener);
    vi.useRealTimers();
  });

  it("finalizes when the active session's own app stops", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    vi.setSystemTime(60_000);
    await stopApp(lifetime, APP_ID);

    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 99);
    expect(dataChanged).toContainEqual({ type: "save_sync", rom_id: ROM_ID });
  });

  it("drops the session and rewrites the row before awaiting the finalize", async () => {
    // Ordering invariant: the stop is OBSERVED the moment it arrives, so the
    // entry and its attestation must be gone before the long finalize await —
    // not after it. Persisting afterwards would leave the row live for the whole
    // post-exit sync, and a reload landing in that window would adopt a session
    // whose stop was already seen, re-opening its marker over a closed span.
    let releaseFinalize!: (result: typeof FINALIZE_WITH_PLAYTIME) => void;
    vi.mocked(backend.finalizeGameSession).mockImplementation(
      () => new Promise((resolve) => (releaseFinalize = resolve)),
    );

    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    vi.setSystemTime(20_000);
    await startGame(lifetime);
    expect(readSessions()).not.toBeNull();

    vi.setSystemTime(60_000);
    await stopApp(lifetime, APP_ID);

    // The finalize is in flight and has NOT resolved yet.
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(updatePlaytimeDisplay).not.toHaveBeenCalled();
    // Already forgotten, both in memory and on disk.
    expect(isSessionActive(ROM_ID)).toBe(false);
    expect(readCrumb()).toBeNull();

    releaseFinalize({ ...FINALIZE_WITH_PLAYTIME });
    await vi.advanceTimersByTimeAsync(0);
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 99);
  });

  it("ignores a stop for an unrelated app and leaves the session open", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    // Times are absolute and the adoption poll already drained to 15s.
    vi.setSystemTime(20_000);
    await startGame(lifetime);
    vi.setSystemTime(30_000);
    await stopApp(lifetime, UNRELATED_APP_ID);

    // No playtime write and no post-exit sync — finalizeGameSession performs both.
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
    expect(updatePlaytimeDisplay).not.toHaveBeenCalled();
    expect(dataChanged).toEqual([]);
    expect(backend.debugLog).toHaveBeenCalledWith(expect.stringContaining("Session stop ignored"));

    // The session is still open: its breadcrumb survives and its own app's stop
    // still finalizes it, at the real end time.
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: ROM_ID, startMs: 20_000 }]);
    vi.setSystemTime(60_000);
    await stopApp(lifetime, APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 99);
  });

  it("ignores a stop for a second RomM game that opened no session", async () => {
    // The stopping app maps to a real rom, so a fresh map lookup would happily
    // resolve one — only its absence from the session map rejects it.
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    await stopApp(lifetime, OTHER_APP_ID);

    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
    expect(dataChanged).toEqual([]);
  });

  // #1624: a second RomM game used to displace the first, which then recorded no
  // playtime and ran no post-exit save sync at all — its stop found a slot that
  // no longer held it. Both now stand on their own.
  it("keeps both sessions when a second RomM game starts, finalizing each on its own app's exit", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    // Times are absolute and the adoption poll already drained to 15s.
    vi.setSystemTime(20_000);
    await startGame(lifetime);
    vi.setSystemTime(30_000);
    await startApp(lifetime, OTHER_APP_ID);

    // Two open markers, two attested sessions, nothing finalized yet.
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(OTHER_ROM_ID);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();
    expect(readSessions()).toEqual([
      { appId: APP_ID, romId: ROM_ID, startMs: 20_000 },
      { appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 30_000 },
    ]);

    // The first game exits: only its rom is finalized, and the sibling session
    // survives — both in memory and in the rewritten row.
    vi.setSystemTime(60_000);
    await stopApp(lifetime, APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledTimes(1);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 99);
    expect(readSessions()).toEqual([{ appId: OTHER_APP_ID, romId: OTHER_ROM_ID, startMs: 30_000 }]);

    // The second game exits: its own rom is finalized, at its own end time.
    vi.setSystemTime(90_000);
    await stopApp(lifetime, OTHER_APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledTimes(2);
    expect(backend.finalizeGameSession).toHaveBeenLastCalledWith(OTHER_ROM_ID);
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(OTHER_APP_ID, 99);
    expect(readCrumb()).toBeNull();
  });

  it("finalizes the live session even when the app map went stale mid-session", async () => {
    // The reason the stop compares the RECORDED appId instead of re-resolving the
    // stopping app through the cached map: the map can go stale while a game runs
    // (a sync that drops or re-keys the shortcut). A fresh lookup would then
    // resolve nothing for the very app that opened the session and drop it —
    // losing its playtime AND skipping its post-exit sync, which turns a
    // mis-attribution bug into a data-loss one. The recorded appId cannot go
    // stale, so the live session still finalizes.
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);

    // The map empties, and an unrelated app's start refreshes the cache to it —
    // that start is a no-op for the session (nothing maps to the app).
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({});
    await startApp(lifetime, UNRELATED_APP_ID);
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(backend.recordSessionStart).toHaveBeenCalledWith(ROM_ID);

    vi.setSystemTime(60_000);
    await stopApp(lifetime, APP_ID);

    // The session finalizes on the stale map: playtime folded, display updated,
    // post-exit sync run, breadcrumb cleared.
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
    expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 99);
    expect(dataChanged).toContainEqual({ type: "save_sync", rom_id: ROM_ID });
    expect(readCrumb()).toBeNull();
  });

  // #1589: `record_session_start` RE-OPENS the durable marker instead of
  // extending it, so a second start for a live session discards the span already
  // played. The observed symptom was a launch landing during the panel load
  // being stamped twice, ~1.3s apart, and measured short by the gap.
  it("does not re-open a live session when the same game reports a second start", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();

    vi.setSystemTime(20_000);
    await startGame(lifetime);
    vi.setSystemTime(50_000);
    await startGame(lifetime);

    // One marker, still stamped at the FIRST start — the 30s in between survives.
    expect(backend.recordSessionStart).toHaveBeenCalledTimes(1);
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: ROM_ID, startMs: 20_000 }]);
    expect(backend.debugLog).toHaveBeenCalledWith(expect.stringContaining("Session start ignored"));
  });

  it("re-announces the live session on a duplicate start so a stale surface self-heals", async () => {
    await initDrainingAdoptionPoll();
    const lifetime = captureLifetimeCb();
    await startGame(lifetime);

    const sessionEvents: unknown[] = [];
    const listener = (e: WindowEventMap["romm_session_changed"]) => sessionEvents.push(e.detail);
    globalThis.addEventListener("romm_session_changed", listener);
    try {
      await startGame(lifetime);
      expect(sessionEvents).toEqual([{ running: true, appId: APP_ID, romId: ROM_ID }]);
    } finally {
      globalThis.removeEventListener("romm_session_changed", listener);
    }
  });

  it("does not re-stamp the marker when the real start notification follows an adoption", async () => {
    // The #1589 device ordering: adoption opens the session at init, then the
    // launch's own notification arrives a second later.
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubRunningApp(APP_ID);

    await initSessionManager();
    const lifetime = captureLifetimeCb();
    expect(backend.recordSessionStart).not.toHaveBeenCalled();

    vi.setSystemTime(20_000);
    await startGame(lifetime);

    // The adopted span is kept and the marker is left alone.
    expect(backend.recordSessionStart).not.toHaveBeenCalled();
    expect(readSessions()).toEqual([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);

    // The session is still the adopted one — its stop finalizes normally.
    vi.setSystemTime(60_000);
    await stopGame(lifetime);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("scopes the stop after adopting a session from a matching breadcrumb", async () => {
    seedSessions([{ appId: APP_ID, romId: ROM_ID, startMs: 5_000 }]);
    stubRunningApp(APP_ID);

    await initSessionManager();
    const lifetime = captureLifetimeCb();

    // The adopted session carries its appId, so a foreign stop is still ignored.
    await stopApp(lifetime, UNRELATED_APP_ID);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();

    await stopApp(lifetime, APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("scopes the stop after adopting a running game with no breadcrumb", async () => {
    stubRunningApp(APP_ID);

    await initSessionManager();
    const lifetime = captureLifetimeCb();

    await stopApp(lifetime, UNRELATED_APP_ID);
    expect(backend.finalizeGameSession).not.toHaveBeenCalled();

    await stopApp(lifetime, APP_ID);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });
});

// A backend that does not answer must not hold the serialized lifecycle chain:
// a start and a stop still flip Tender's button to Resume and back to Play.
describe("sessionManager with a backend that does not answer", () => {
  const never = <T>(): Promise<T> => new Promise<T>(() => {});
  let sessionEvents: { running: boolean; appId: number; romId: number }[];
  let sessionListener: (e: WindowEventMap["romm_session_changed"]) => void;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    stubLifecycleSteamClient();
    stubNothingRunning();
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({
      [String(APP_ID)]: ROM_ID,
      [String(OTHER_APP_ID)]: OTHER_ROM_ID,
    });
    vi.mocked(backend.recordSessionStart).mockResolvedValue({ success: true });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
    sessionEvents = [];
    sessionListener = (e) => sessionEvents.push(e.detail);
    globalThis.addEventListener("romm_session_changed", sessionListener);
  });

  afterEach(() => {
    globalThis.removeEventListener("romm_session_changed", sessionListener);
    vi.useRealTimers();
  });

  it("a start whose map refresh never answers opens the session at the refresh's 5 s limit, and its stop closes it", async () => {
    await initDrainingAdoptionPoll();
    vi.mocked(backend.getAppIdRomIdMap).mockReturnValue(never());
    const lifetime = captureLifetimeCb();

    lifetime({ bRunning: true, unAppID: APP_ID });
    await vi.advanceTimersByTimeAsync(4999);
    expect(sessionEvents).toEqual([]);

    await vi.advanceTimersByTimeAsync(1);
    expect(sessionEvents).toEqual([{ running: true, appId: APP_ID, romId: ROM_ID }]);
    expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("Failed to refresh app ID map"));

    await stopGame(lifetime);
    expect(sessionEvents).toContainEqual({ running: false, appId: APP_ID, romId: ROM_ID });
  });

  it("a stop queued behind a session-start record that never answers is handled at the record's 5 s limit", async () => {
    await initDrainingAdoptionPoll();
    vi.mocked(backend.recordSessionStart).mockReturnValue(never());
    const lifetime = captureLifetimeCb();

    await startGame(lifetime);
    expect(sessionEvents).toEqual([{ running: true, appId: APP_ID, romId: ROM_ID }]);
    lifetime({ bRunning: false, unAppID: APP_ID });
    await vi.advanceTimersByTimeAsync(4999);
    expect(sessionEvents).not.toContainEqual({ running: false, appId: APP_ID, romId: ROM_ID });

    await vi.advanceTimersByTimeAsync(1);
    expect(sessionEvents).toContainEqual({ running: false, appId: APP_ID, romId: ROM_ID });
    expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("Failed to record session start"));
  });

  it("the notification after a finalize that never answers is handled at the finalize's 15 s limit", async () => {
    await initDrainingAdoptionPoll();
    vi.mocked(backend.finalizeGameSession).mockReturnValue(never());
    const lifetime = captureLifetimeCb();
    await startGame(lifetime);
    await stopGame(lifetime);

    lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
    await vi.advanceTimersByTimeAsync(14_999);
    expect(sessionEvents).not.toContainEqual({ running: true, appId: OTHER_APP_ID, romId: OTHER_ROM_ID });

    await vi.advanceTimersByTimeAsync(1);
    expect(sessionEvents).toContainEqual({ running: true, appId: OTHER_APP_ID, romId: OTHER_ROM_ID });
  });

  it("a finalize answered after its limit is still applied, once the chain has moved on", async () => {
    await initDrainingAdoptionPoll();
    let answer!: (result: Awaited<ReturnType<typeof backend.finalizeGameSession>>) => void;
    vi.mocked(backend.finalizeGameSession).mockReturnValue(new Promise((resolve) => (answer = resolve)));
    const refreshes: unknown[] = [];
    const onDataChanged = (e: Event) => refreshes.push((e as CustomEvent).detail);
    globalThis.addEventListener("romm_data_changed", onDataChanged);
    try {
      const lifetime = captureLifetimeCb();
      await startGame(lifetime);
      await stopGame(lifetime);
      lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
      await vi.advanceTimersByTimeAsync(15_000);
      expect(sessionEvents).toContainEqual({ running: true, appId: OTHER_APP_ID, romId: OTHER_ROM_ID });

      const migration = { retrodeck: { pending: true } } as unknown as NonNullable<
        backend.SessionFinalizeResult["migration"]
      >;
      answer({ ...IDLE_FINALIZE, total_seconds: 600, sync: { ...IDLE_FINALIZE.sync, uploaded: 2 }, migration });
      await vi.advanceTimersByTimeAsync(0);

      expect(updatePlaytimeDisplay).toHaveBeenCalledWith(APP_ID, 600);
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Saves uploaded to RomM" }),
      );
      expect(refreshes).toContainEqual({ type: "save_sync", rom_id: ROM_ID });
      const { setMigrationStatus } = await import("./migrationStore");
      expect(setMigrationStatus).toHaveBeenCalledWith({ pending: true });
    } finally {
      globalThis.removeEventListener("romm_data_changed", onDataChanged);
    }
  });
});

// Which ROM a start opens on when Tender's button named one: the map if this
// start's refresh answered, else the name, else the held map — and the name
// alone carries a game the map lacks.
describe("sessionManager with a ROM Tender's button named for the start", () => {
  const never = <T>(): Promise<T> => new Promise<T>(() => {});
  let sessionEvents: { running: boolean; appId: number; romId: number }[];
  let sessionListener: (e: WindowEventMap["romm_session_changed"]) => void;

  beforeEach(async () => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.setSystemTime(0);
    localStorage.clear();
    stubLifecycleSteamClient();
    stubNothingRunning();
    // The map read at init holds only the other game.
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(OTHER_APP_ID)]: OTHER_ROM_ID });
    vi.mocked(backend.recordSessionStart).mockResolvedValue({ success: true });
    vi.mocked(backend.finalizeGameSession).mockResolvedValue({ ...IDLE_FINALIZE });
    sessionEvents = [];
    sessionListener = (e) => sessionEvents.push(e.detail);
    globalThis.addEventListener("romm_session_changed", sessionListener);
    await initDrainingAdoptionPoll();
    vi.mocked(backend.getAppIdRomIdMap).mockReturnValue(never());
  });

  afterEach(() => {
    globalThis.removeEventListener("romm_session_changed", sessionListener);
    vi.useRealTimers();
  });

  /** A start, then its stop, each run to the end of its 5 s refresh limit. */
  async function startAndStop(lifetime: LifetimeCb): Promise<void> {
    lifetime({ bRunning: true, unAppID: APP_ID });
    await vi.advanceTimersByTimeAsync(5000);
    lifetime({ bRunning: false, unAppID: APP_ID });
    await vi.advanceTimersByTimeAsync(0);
  }

  it("a start the map lacks opens the session on the named ROM, and its stop closes it", async () => {
    const lifetime = captureLifetimeCb();
    noteAppRom(APP_ID, ROM_ID);

    await startAndStop(lifetime);

    expect(sessionEvents).toEqual([
      { running: true, appId: APP_ID, romId: ROM_ID },
      { running: false, appId: APP_ID, romId: ROM_ID },
    ]);
    expect(backend.finalizeGameSession).toHaveBeenCalledWith(ROM_ID);
  });

  it("a name is used once: the next start of the same app without one opens nothing", async () => {
    const lifetime = captureLifetimeCb();
    noteAppRom(APP_ID, ROM_ID);
    await startAndStop(lifetime);
    sessionEvents.length = 0;

    await startAndStop(lifetime);

    expect(sessionEvents).toEqual([]);
  });

  it("a name for a start that never came does not name a start after the window", async () => {
    const lifetime = captureLifetimeCb();
    noteAppRom(APP_ID, ROM_ID);
    await vi.advanceTimersByTimeAsync(60_001);

    await startAndStop(lifetime);

    expect(sessionEvents).toEqual([]);
  });

  it("a refresh that answered with the app outranks the name", async () => {
    // This start's refresh answers: the backend's current word.
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(OTHER_APP_ID)]: OTHER_ROM_ID });
    const lifetime = captureLifetimeCb();
    noteAppRom(OTHER_APP_ID, ROM_ID);

    lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
    await vi.advanceTimersByTimeAsync(0);

    expect(sessionEvents).toEqual([{ running: true, appId: OTHER_APP_ID, romId: OTHER_ROM_ID }]);
  });

  it("a refresh that answered without the app opens no session on the name", async () => {
    vi.mocked(backend.getAppIdRomIdMap).mockResolvedValue({ [String(OTHER_APP_ID)]: OTHER_ROM_ID });
    const lifetime = captureLifetimeCb();
    noteAppRom(APP_ID, ROM_ID);

    lifetime({ bRunning: true, unAppID: APP_ID });
    await vi.advanceTimersByTimeAsync(0);

    expect(sessionEvents).toEqual([]);
  });

  it("a refresh that did not answer lets the name outrank the held map", async () => {
    // The held map can be older than the name — a version switch moved the shortcut.
    const lifetime = captureLifetimeCb();
    noteAppRom(OTHER_APP_ID, ROM_ID);

    lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
    await vi.advanceTimersByTimeAsync(5000);

    expect(sessionEvents).toEqual([{ running: true, appId: OTHER_APP_ID, romId: ROM_ID }]);
  });

  it("a refresh that failed lets the name outrank the held map too", async () => {
    vi.mocked(backend.getAppIdRomIdMap).mockRejectedValue(new Error("connection_lost"));
    const lifetime = captureLifetimeCb();
    noteAppRom(OTHER_APP_ID, ROM_ID);

    lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
    await vi.advanceTimersByTimeAsync(0);

    expect(sessionEvents).toEqual([{ running: true, appId: OTHER_APP_ID, romId: ROM_ID }]);
  });

  it("a refresh that did not answer and no name leave the held map's ROM", async () => {
    const lifetime = captureLifetimeCb();

    lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
    await vi.advanceTimersByTimeAsync(5000);

    expect(sessionEvents).toEqual([{ running: true, appId: OTHER_APP_ID, romId: OTHER_ROM_ID }]);
  });

  it("the name is taken when Steam reports the start, not when the held chain reaches it", async () => {
    // Four finalizes that never answer hold the chain for 4 × (5 s + 15 s) before
    // the named start's turn — past the name's 60 s window.
    vi.mocked(backend.finalizeGameSession).mockReturnValue(never());
    const lifetime = captureLifetimeCb();
    for (let round = 0; round < 4; round++) {
      lifetime({ bRunning: true, unAppID: OTHER_APP_ID });
      lifetime({ bRunning: false, unAppID: OTHER_APP_ID });
    }
    noteAppRom(APP_ID, ROM_ID);
    lifetime({ bRunning: true, unAppID: APP_ID });

    await vi.advanceTimersByTimeAsync(90_000);

    expect(sessionEvents).toContainEqual({ running: true, appId: APP_ID, romId: ROM_ID });
  });
});
