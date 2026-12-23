// CATCH-REJECTION ASSERTION RULE (applies to all orchestration shell tests):
// Every catch block with a setX(...) side effect MUST have its side effect
// asserted in the test (toast captured via vi.mocked(toaster.toast),
// debugLog spy, captured prop on a child, etc.). Only truly-`/* ignore */`
// catches (no state change, no log call) are exempt — and even then, prefer
// dropping the test over keeping one with zero expects.
//
// The module-scope `artworkApplied` map in utils/autoArtwork.ts and the
// per-appId entries in utils/gameDetailStore.ts both persist across tests
// within this file. To avoid that state bleeding between tests we use a unique
// `testAppId` per test (incremented in `beforeEach`) — Option A in the playbook.

import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { render, act, fireEvent, waitFor } from "@testing-library/react";
import { createElement, type ComponentProps, type ReactElement } from "react";
import { RomMPlaySection } from "./RomMPlaySection";
import * as backend from "../api/backend";
import type { ArtworkSlots } from "../api/backend";
import { _resetArtworkSlotsForTests } from "../utils/artworkSlotsStore";
import { _resetSharedReadsForTests } from "../api/sharedReads";
import { showContextMenu, showModal } from "@decky/ui";
import { EmulatorStepScope, useStepOnTriggers } from "./emulatorStepping";
import { TabStepScope, useFocusPlayRow, useStepTabsOnBumpers } from "./tabStepping";
import { scrollToTop } from "../utils/scrollHelpers";
import { HostTransportError, toaster } from "../api/host";
import { setStrandedAnswer } from "../test-utils/stranded-panel";
import {
  installDomEventListenerSpy,
  uninstallDomEventListenerSpy,
  domListenerCount,
} from "../test-utils/dom-event-listener-spy";
import { emitHostEvent, hostEventListenerCount } from "../test-utils/host-event-bus";
import type {
  AnsweringSource,
  DownloadCompleteEvent,
  EmulatorDataReason,
  EmulatorStart,
  GameLaunch,
  SaveStatus,
  SyncProgress,
} from "../types";
import { emulatorDataReasonSentence } from "../utils/emulatorSourceWording";
import { stubAppStore } from "../test-utils/steamStubs";
import * as cachedStore from "../utils/cachedGameDetailStore";
import * as connectionState from "../utils/connectionState";
import * as sectionRefresh from "../utils/sectionRefresh";
import * as playSectionUtils from "../utils/playSection";
import * as saveStatusUtils from "../utils/saveStatus";
import * as formatters from "../utils/formatters";
import { getGameDetail } from "../utils/gameDetailStore";
import { resetBoundAvailability } from "../utils/vanishedBinding";
import { libretroEmu, standaloneEmu } from "../test-utils/coreFixtures";
import { makeConflict } from "../test-utils/saveFixtures";
import { BIOS_MISSING_RED } from "../utils/biosColor";
import { useVersionError } from "../utils/connectionState";
import { useMigrationStatus } from "../utils/migrationStore";

// Type-only import — vi.mock("./CustomPlayButton", ...) below replaces the
// runtime impl, but pinning the captured-props shape to the real component
// keeps assertions in sync as the child's prop interface evolves.
import type { CustomPlayButton } from "./CustomPlayButton";

// ----- Sibling hook mocks -----
vi.mock("../utils/connectionState", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../utils/connectionState")>()),
  useVersionError: vi.fn(() => null),
}));
// Only the hook is replaced — the store's writers stay real, so anything else
// in the tree that reads migration state still sees a consistent module.
vi.mock("../utils/migrationStore", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../utils/migrationStore")>()),
  useMigrationStatus: vi.fn(() => ({ pending: false })),
}));

// ----- CustomPlayButton — capture props per render -----
type CapturedPlayButton = ComponentProps<typeof CustomPlayButton>;
const capturedPlayButton: CapturedPlayButton[] = [];
vi.mock("./CustomPlayButton", () => ({
  CustomPlayButton: (props: CapturedPlayButton) => {
    capturedPlayButton.push(props);
    return createElement("div", {
      "data-testid": "play-button",
      "data-appid": props.appId,
    });
  },
}));

// ----- Utils mocks (we own playSection helpers by mock so we don't have to
// reason about formatTimeAgo or hasAnySaveConflict transitively) -----
vi.mock("../utils/saveStatus", () => ({
  hasAnySaveConflict: vi.fn(() => false),
}));
vi.mock("../utils/scrollHelpers", () => ({ scrollToTop: vi.fn() }));
vi.mock("../utils/events", () => ({
  getEventTarget: vi.fn((e: { target?: unknown } | null) => e?.target ?? null),
}));
vi.mock("../utils/formatters", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../utils/formatters")>();
  return {
    formatLastPlayed: vi.fn((rt: number) => (rt ? "2024-01-15" : "")),
    formatPlaytime: vi.fn((m: number) => (m ? "1h 30m" : "")),
    formatSteamPlaytime: actual.formatSteamPlaytime,
    // Deterministic echo so the SPACE REQUIRED cell's rendered value is
    // recognizable in assertions; null (unknown size) yields "" per the real impl.
    formatBytes: vi.fn((b: number | null) => (b == null ? "" : `${b}bytes`)),
    // The real preference rule, so the LAST PLAYED tests below run it rather
    // than a copy. It formats through the real formatLastPlayed.
    resolveLastPlayed: actual.resolveLastPlayed,
  };
});
const realFormatters = await vi.importActual<typeof import("../utils/formatters")>("../utils/formatters");
vi.mock("../utils/playSection", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../utils/playSection")>();
  return {
    applySaveSyncDisplay: vi.fn(() => ({ status: null, label: "" })),
    // Must stay in sync with the beforeEach re-stub (resetAllMocks wipes this impl) —
    // a fixed return folds a BIOS need into every mount that resolves a rom.
    extractBiosInfo: vi.fn((status: unknown) =>
      status
        ? { biosNeeded: true, biosLabel: "OK", biosRequiredMissing: false }
        : { biosNeeded: false, biosLabel: "", biosRequiredMissing: false },
    ),
    extractCoreInfo: vi.fn(
      (c: {
        active_core_label?: string | null;
        platform_core_label?: string | null;
        has_game_override?: boolean;
        emulator_data_available?: boolean;
        emulators?: unknown[];
      }) => ({
        activeCoreLabel: c.active_core_label ?? null,
        activeCoreIsDefault: true,
        emulators: c.emulators ?? [],
        emulatorDataAvailable: c.emulator_data_available ?? true,
        platformCoreLabel: c.platform_core_label ?? null,
        hasGameOverride: c.has_game_override ?? false,
      }),
    ),
    formatAchievementCount: actual.formatAchievementCount,
    resolveSaveSyncLabel: vi.fn(() => "synced label"),
    // timeoutMs returns a Promise that never resolves — Promise.race with
    // testConnection always wins. Tests can override per-case to drive the
    // timeout branch.
    timeoutMs: vi.fn(() => new Promise(() => {})),
  };
});
vi.mock("../utils/sectionRefresh", () => ({
  refreshAchievementsInBackground: vi.fn(),
  refreshBiosInBackground: vi.fn(),
  refreshCoreInfoInBackground: vi.fn(),
}));
// The REAL in-memory connection store is used so useRommConnectionState drives
// the offline badge live (#1345); tests read getRommConnectionState()/
// getVersionError() to assert the verdict and reset the store in beforeEach.
// The connection heartbeat owns a real setInterval; stub its registration so
// the component's mount effect is inert in these unit tests.
vi.mock("../utils/connectionHeartbeat", () => ({
  registerConnectionHeartbeat: vi.fn(() => () => {}),
}));

// ----- cachedGameDetailStore — getCachedGameDetail / invalidateCachedGameDetail
// are re-exported through backend.ts but their canonical home is utils. Mock
// the store so all consumers route through the same vi.fn. -----
vi.mock("../utils/cachedGameDetailStore", () => ({
  getCachedGameDetail: vi.fn(),
  invalidateCachedGameDetail: vi.fn(),
}));

// ----- steamShortcuts — no core action writes a shortcut's launch options any
// more (#2221 D10); mocked so a test can assert none is written, without
// touching the real RegisterForAppDetails poll. -----
vi.mock("../utils/steamShortcuts", () => ({
  setLaunchOptionsConfirmed: vi.fn(),
}));
import { setLaunchOptionsConfirmed } from "../utils/steamShortcuts";

// ----- metadataPatches.updatePlaytimeDisplay — the overview write-chokepoint.
// Mock it so the reconcile-on-view test can assert the reconciled total is
// pushed through, and so we control whether the romm_playtime_changed signal
// fires (the section's reactive PLAYTIME effect listens for it). -----
vi.mock("../utils/metadataPatches", () => ({
  updatePlaytimeDisplay: vi.fn(),
}));
import { updatePlaytimeDisplay } from "../utils/metadataPatches";
import { coreInfo as coreInfoFixture } from "../test-utils/coreFixtures";

// ----- @decky/ui — global stub from test-setup.ts covers Focusable,
// DialogButton (with disabled), Menu, MenuItem, showContextMenu, showModal,
// ConfirmModal. It does NOT export MenuSeparator. Local re-mock adds the
// missing piece and tweaks Menu/MenuItem to expose props for context-menu
// assertions. (Vitest mock hoisting means this file's mock wins over the
// global one.) -----
type AnyProps = Record<string, unknown> & { children?: unknown };
vi.mock("@decky/ui", async () => {
  const { createElement: ce } = await import("react");
  return {
    basicAppDetailsSectionStylerClasses: { PlaySection: "play-section-cls" },
    // deckyUiInternals re-exports these @decky/ui internals; they must exist on
    // the mock even when this suite doesn't assert on them.
    appActionButtonClasses: undefined,
    appDetailsClasses: undefined,
    playSectionClasses: undefined,
    quickAccessMenuClasses: undefined,
    Tabs: undefined,
    ScrollPanel: undefined,
    toastClasses: undefined,
    findVar: vi.fn(() => undefined),
    moduleScopes: new Map(),
    ErrorBoundary: undefined,
    findSP: vi.fn(() => undefined),
    ConfirmModal: (p: AnyProps) => ce("div", { "data-testid": "confirm-modal" }, p.children as never),
    DialogButton: ({
      children,
      onClick,
      disabled,
      title,
    }: AnyProps & {
      onClick?: (e: unknown) => void;
      disabled?: boolean;
      title?: string;
    }) =>
      ce(
        "button",
        {
          onClick: (e: unknown) => onClick?.(e),
          disabled,
          title,
          "data-testid": "dialog-button",
        },
        children as never,
      ),
    GamepadButton: { BUMPER_LEFT: 5, BUMPER_RIGHT: 6, TRIGGER_LEFT: 7, TRIGGER_RIGHT: 8 },
    // `onButtonDown` is Steam's, not the DOM's: it rides a "decky-button-down"
    // listener, as in the global stub, rather than reaching the div as a prop.
    // A caller's `ref` reaches the div, as Steam's own Focusable forwards it.
    Focusable: ({
      onButtonDown,
      ref,
      ...p
    }: AnyProps & { onButtonDown?: (e: Event) => void; ref?: (el: HTMLDivElement | null) => void }) =>
      ce(
        "div",
        {
          ...p,
          ref: (el: HTMLDivElement | null) => {
            ref?.(el);
            if (el && onButtonDown) el.addEventListener("decky-button-down", onButtonDown);
          },
        },
        p.children as never,
      ),
    Menu: (p: AnyProps & { label?: string }) =>
      ce("div", { "data-testid": "menu", "data-menu-label": p.label }, p.children as never),
    MenuItem: ({
      children,
      onClick,
      disabled,
      tone,
    }: AnyProps & {
      onClick?: () => void;
      disabled?: boolean;
      tone?: string;
    }) =>
      ce(
        "button",
        {
          onClick,
          disabled,
          "data-tone": tone,
          "data-testid": "menu-item",
        },
        children as never,
      ),
    MenuSeparator: () => ce("hr", { "data-testid": "menu-separator" }),
    showContextMenu: vi.fn(),
    showModal: vi.fn(),
  };
});

// ----- Helpers -----
const flushAsync = () =>
  act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });

type ConnectionResult = Awaited<ReturnType<typeof backend.testConnection>>;

// Hold testConnection open so a test can land its verdict at a chosen moment —
// the late-answer case #1670 turns on. The returned `resolve` reads the captured
// one at call time, since the mock body only runs once the component renders.
function deferredConnection(): { resolve: (r: ConnectionResult) => void } {
  let settle: (r: ConnectionResult) => void = () => {};
  vi.mocked(backend.testConnection).mockImplementation(
    () =>
      new Promise<ConnectionResult>((res) => {
        settle = res;
      }),
  );
  return {
    resolve: (r) => {
      settle(r);
    },
  };
}

// Inspect the most recent showContextMenu(menuElement, target) call.
function lastContextMenuElement(): ReactElement | null {
  const calls = vi.mocked(showContextMenu).mock.calls;
  if (calls.length === 0) return null;
  const el = calls[calls.length - 1]?.[0] as ReactElement | undefined;
  return el ?? null;
}

// Pull MenuItem children out of the context-menu element by index. We
// reconstruct via React.Children to avoid coupling to the runtime shape.
type MenuItemProps = {
  children?: unknown;
  onClick?: (...args: never[]) => unknown;
  disabled?: boolean;
  tone?: string;
};
type MenuItemElement = ReactElement<MenuItemProps>;
function getMenuItemsFromElement(el: ReactElement): MenuItemElement[] {
  const children = (el.props as { children?: unknown }).children;
  const arr = Array.isArray(children) ? children.flat(Infinity) : [children];
  return arr.filter((c): c is MenuItemElement => typeof c === "object" && c !== null && "props" in (c as object));
}

// Render the modal element captured by `showModal` so we can drive its
// `onOK` / `onCancel` props end-to-end. We don't need to interact with
// the DOM — the captured props are enough.
function lastShowModalProps<T = Record<string, unknown>>(): T | null {
  const calls = vi.mocked(showModal).mock.calls;
  if (calls.length === 0) return null;
  const el = calls[calls.length - 1]?.[0] as ReactElement<T> | undefined;
  return el?.props ?? null;
}

let testAppId = 1000;

const ALL_AUTOMATIC: ArtworkSlots = {
  success: true,
  has_api_key: true,
  game: { sgdb_id: 42, source: "romm", name: "Test Game" },
  slots: (["cover", "grid", "hero", "logo", "icon"] as const).map((slot) => ({
    slot,
    state: "automatic" as const,
    source: slot === "cover" ? ("romm" as const) : ("tender" as const),
    image_id: null,
    has_choice: false,
    signature: "",
  })),
};

describe("RomMPlaySection", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    capturedPlayButton.length = 0;
    testAppId++;
    installDomEventListenerSpy();
    // The load lane's BIOS and core-info reads go through the shared seam, and a
    // shared request releases itself only by settling — a test that left one
    // open would hand it to the next test reading the same rom.
    _resetSharedReadsForTests();

    // Reset the shared connection store (real module) so each test starts from a
    // neutral verdict and no version error leaks across tests (#1345).
    connectionState.setRommConnectionState("checking");
    connectionState.setVersionError(null);

    // resetAllMocks wipes module-mock impls — re-stub below.
    // Default sibling-hook stubs — no version error, no migration pending.
    vi.mocked(useVersionError).mockReturnValue(null);
    vi.mocked(useMigrationStatus).mockReturnValue({ pending: false });

    // Re-stub the playSection helpers (they were reset by resetAllMocks).
    vi.mocked(playSectionUtils.applySaveSyncDisplay).mockReturnValue({
      status: "synced",
      label: "synced label",
    });
    // MUST honour the answer it is handed, the way the real helper does: the
    // answer that no BIOS is needed (`needs_bios: false`) and the "unknown"
    // level yield the cleared shape, while a payload carrying no answer — the
    // flag with no level, or neither a status nor the flag — yields null and the
    // caller writes nothing. The store folds the result in, so a fixed return
    // here would fold a BIOS need into EVERY mount — including the cached
    // details below that carry no `bios_status` — and every test in this file
    // that renders one would then be asserting against a row state production
    // never produces.
    vi.mocked(playSectionUtils.extractBiosInfo).mockImplementation((answer) => {
      const cleared = { biosNeeded: false, biosLabel: "", biosRequiredMissing: false };
      if (answer.bios_status_unknown) return answer.bios_level === "unknown" ? cleared : null;
      if (!answer.bios_status) return null;
      if (answer.bios_status.needs_bios === false) return cleared;
      return { biosNeeded: true, biosLabel: "OK", biosRequiredMissing: false };
    });
    vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
      activeCoreLabel: null,
      activeCoreIsDefault: true,
      emulatorDataAvailable: true,
      emulatorDataReason: null,
      emulatorDataSystem: null,
      emulatorSource: { kind: "retrodeck", starts_games: true },
      emulatorPlatformSystem: null,
      emulators: [],
      platformCoreLabel: null,
      hasGameOverride: false,
      emulatorStart: null,
      vanishedPick: null,
    });
    // refreshCoreInfoInBackground (mocked) merges the current extractCoreInfo
    // mock result into state so the core button / menu render as in production,
    // where the dedicated core-info path (#923) populates these fields. The
    // extractCoreInfo mock ignores its argument, so the dummy CoreInfo is fine.
    vi.mocked(sectionRefresh.refreshCoreInfoInBackground).mockImplementation((_romId, cancelled, setter) => {
      if (cancelled()) return;
      const coreFields = playSectionUtils.extractCoreInfo(
        coreInfoFixture({
          emulator_data_available: true,
          emulator_data_reason: null,
          emulator_data_system: null,
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: null,
          emulators: [],
          active_core: null,
          active_core_label: null,
          platform_core_label: null,
          has_game_override: false,
        }),
      );
      act(() => {
        setter((prev) => ({ ...prev, ...coreFields }));
      });
    });
    vi.mocked(playSectionUtils.resolveSaveSyncLabel).mockReturnValue("synced label");
    vi.mocked(playSectionUtils.timeoutMs).mockImplementation(() => new Promise(() => {}));
    // Default: a confirm-set would succeed; no core action reaches it.
    vi.mocked(setLaunchOptionsConfirmed).mockResolvedValue(true);
    // Default core-info path — empty cores. Tests opt into specific shapes.
    vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(
      coreInfoFixture({
        emulator_data_available: true,
        emulator_data_reason: null,
        emulator_data_system: null,
        emulator_source: { kind: "retrodeck", starts_games: true },
        platform_system: null,
        emulators: [],
        active_core: null,
        active_core_label: null,
        platform_core_label: null,
        has_game_override: false,
      }),
    );

    // Steam globals — appStore for the synchronous overview read.
    stubAppStore({ [testAppId]: {} });
    vi.stubGlobal("SteamClient", {
      Apps: {
        SetCustomArtworkForApp: vi.fn().mockResolvedValue(undefined),
        SetShortcutIcon: vi.fn(),
        OpenAppSettingsDialog: vi.fn(),
      },
    });

    // Defaults — cached detail "not found", testConnection success but
    // tests opt into specific shapes per case.
    vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
      found: false,
    });
    vi.mocked(backend.testConnection).mockResolvedValue({
      success: true,
      message: "Connected",
    });
    // Fast offline-badge probe defaults to "online" — a positive probe is not
    // acted on, so it defers to testConnection. Tests opt into {online:false}.
    vi.mocked(backend.probeReachability).mockResolvedValue({ online: true });
    vi.mocked(backend.debugLog).mockResolvedValue(undefined);
    // reconcilePlaytime defaults to a server-unreachable no-op so the
    // connection effect's fire-and-forget reconcile doesn't push playtime or
    // spew debugLogs into unrelated tests. Tests opt into the success shape.
    vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
      total_seconds: 0,
      session_count: 0,
      last_played: null,
      server_query_failed: true,
    });
    // refreshCoverArtwork defaults to success so the artwork-refresh action
    // doesn't spew "refreshCoverArtwork failed" debugLogs into unrelated tests.
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: true,
      message: "Cover refreshed",
      cover_path: "/grid/p.png",
    });
    vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
    // The ARTWORK tab's read defaults to a ROM with a SteamGridDB game and every
    // slot on automatic, the state the Refresh Artwork cases below assume.
    vi.mocked(backend.getArtworkSlots).mockResolvedValue(ALL_AUTOMATIC);
    _resetArtworkSlotsForTests();
  });

  afterEach(() => {
    uninstallDomEventListenerSpy();
  });

  // ------------------------------------------------------------------
  // A. Top-level render gating
  // ------------------------------------------------------------------

  describe("top-level render gating", () => {
    it("returns null when useVersionError surfaces a string", async () => {
      vi.mocked(useVersionError).mockReturnValue("server too old");
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.firstChild).toBeNull();
    });

    it("returns null when migration is pending", async () => {
      vi.mocked(useMigrationStatus).mockReturnValue({ pending: true });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.firstChild).toBeNull();
    });

    it("renders the play-section row with CustomPlayButton when neither gate fires", async () => {
      const { queryByTestId } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(queryByTestId("play-button")).not.toBeNull();
      expect(capturedPlayButton[0]?.appId).toBe(testAppId);
    });

    it("hands L2 and R2 from the play row to the BIOS tab's emulator selector", async () => {
      const step = vi.fn();
      const Selector = () => {
        useStepOnTriggers(step);
        return null;
      };
      const { container } = render(
        <EmulatorStepScope>
          {() => (
            <>
              <Selector />
              <RomMPlaySection appId={testAppId} />
            </>
          )}
        </EmulatorStepScope>,
      );
      await flushAsync();
      const row = container.querySelector(".romm-play-section-row") as HTMLElement;
      fireEvent(row, new CustomEvent("decky-button-down", { detail: { button: 7 }, bubbles: true }));
      expect(step).toHaveBeenCalledWith(-1);
    });

    it("hands L1 and R1 from the play row to the game page's tabs", async () => {
      const step = vi.fn();
      const Tabs = () => {
        useStepTabsOnBumpers(step);
        return null;
      };
      const { container } = render(
        <TabStepScope>
          <Tabs />
          <RomMPlaySection appId={testAppId} />
        </TabStepScope>,
      );
      await flushAsync();
      const row = container.querySelector(".romm-play-section-row") as HTMLElement;
      fireEvent(row, new CustomEvent("decky-button-down", { detail: { button: 6 }, bubbles: true }));
      expect(step).toHaveBeenLastCalledWith(1);
      fireEvent(row, new CustomEvent("decky-button-down", { detail: { button: 5 }, bubbles: true }));
      expect(step).toHaveBeenLastCalledWith(-1);
    });

    it("is what B on the game page's tab row puts focus on", async () => {
      let focusPlayRow: (() => boolean) | null = null;
      const Tabs = () => {
        focusPlayRow = useFocusPlayRow();
        return null;
      };
      const { container } = render(
        <TabStepScope>
          <Tabs />
          <RomMPlaySection appId={testAppId} />
        </TabStepScope>,
      );
      await flushAsync();
      const row = container.querySelector(".romm-play-section-row") as HTMLElement;
      expect(focusPlayRow!()).toBe(true);
      expect(row.contains(container.ownerDocument.activeElement)).toBe(true);
    });

    it("lets B on the play row go on to Steam, which leaves the game page", async () => {
      const { container } = render(
        <TabStepScope>
          <RomMPlaySection appId={testAppId} />
        </TabStepScope>,
      );
      await flushAsync();
      let reachedSteam = false;
      const listener = () => {
        reachedSteam = true;
      };
      container.ownerDocument.body.addEventListener("decky-button-down", listener);
      const row = container.querySelector(".romm-play-section-row") as HTMLElement;
      fireEvent(row, new CustomEvent("decky-button-down", { detail: { button: 2 }, bubbles: true }));
      container.ownerDocument.body.removeEventListener("decky-button-down", listener);
      expect(reachedSteam).toBe(true);
    });

    it("scrolls the game page back to its top when focus comes to the play row", async () => {
      vi.mocked(scrollToTop).mockClear();
      const { queryByTestId } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      fireEvent.focusIn(queryByTestId("play-button") as HTMLElement);
      expect(scrollToTop).toHaveBeenCalled();
    });
  });

  // ------------------------------------------------------------------
  // B. Initial render from appStore
  // ------------------------------------------------------------------

  describe("initial render from appStore", () => {
    it("forwards rt_last_time_played + minutes_playtime_forever through the formatters", async () => {
      stubAppStore({
        [testAppId]: {
          rt_last_time_played: 1234567890,
          minutes_playtime_forever: 90,
        },
      });
      const formatters = await import("../utils/formatters");
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(formatters.formatLastPlayed).toHaveBeenCalledWith(1234567890);
      expect(formatters.formatPlaytime).toHaveBeenCalledWith(90);
    });

    it("falls back to 0 when the overview lacks the fields", async () => {
      stubAppStore({ [testAppId]: {} });
      const formatters = await import("../utils/formatters");
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(formatters.formatLastPlayed).toHaveBeenCalledWith(0);
      expect(formatters.formatPlaytime).toHaveBeenCalledWith(0);
    });
  });

  // ------------------------------------------------------------------
  // C. loadCached flow
  // ------------------------------------------------------------------

  describe("cache-first mount flow", () => {
    it("does nothing when cached.found is false", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: false,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(backend.getSaveStatus).not.toHaveBeenCalled();
      expect(sectionRefresh.refreshAchievementsInBackground).not.toHaveBeenCalled();
      expect(sectionRefresh.refreshBiosInBackground).not.toHaveBeenCalled();
    });

    it("applies cached fields and dispatches save-status/achievements/BIOS/core background refreshes", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 99,
        rom_name: "Test ROM",
        platform_slug: "snes",
        rom_file: "test.sfc",
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "label", last_sync_check_at: null },
        ra_id: 7,
        achievement_summary: { earned: 3, total: 50, earned_hardcore: 0 },
        stale_fields: ["metadata", "achievements", "bios"],
        bios_status: {
          platform_slug: "snes",
          server_count: 1,
          local_count: 1,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "OK",
      });
      vi.mocked(backend.getRomMetadata).mockResolvedValue({} as never);

      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      // The live save status is what carries the active slot, the content-dir
      // flag and the conflicts — the store reads it once for the whole page
      // rather than each surface reading its own copy (#993).
      expect(backend.getSaveStatus).toHaveBeenCalledWith(99);
      expect(backend.getRomMetadata).toHaveBeenCalledWith(99);
      expect(sectionRefresh.refreshAchievementsInBackground).toHaveBeenCalledWith(
        99,
        expect.any(Function),
        expect.any(Function),
      );
      expect(sectionRefresh.refreshBiosInBackground).toHaveBeenCalledWith(
        99,
        expect.any(Function),
        expect.any(Function),
      );
      // Core info is fetched from its own path (#923), keyed on the rom_id so
      // the active core reflects a per-game DB override (epic #945), independent
      // of the BIOS refresh.
      expect(sectionRefresh.refreshCoreInfoInBackground).toHaveBeenCalledWith(
        99,
        expect.any(Function),
        expect.any(Function),
        expect.any(Function),
      );
      // Assert exact arg shape: the WHOLE BIOS answer, not three hand-picked
      // fields. The requirement drives the clear (#1690) and the level/label
      // stay pre-computed by the backend (#923) — and `bios_status_unknown`
      // rides on the same payload, so a call site that unpacked the answer
      // itself could leave it behind (#1693).
      expect(playSectionUtils.extractBiosInfo).toHaveBeenCalledWith(
        expect.objectContaining({
          bios_status: expect.objectContaining({ platform_slug: "snes" }),
          bios_level: "ok",
          bios_label: "OK",
        }),
      );
      // resolveSaveSyncLabel is called with the cached save_sync_display.
      expect(playSectionUtils.resolveSaveSyncLabel).toHaveBeenCalledWith(
        expect.objectContaining({ status: "synced", label: "label" }),
      );
    });

    it("fills the empty artwork slots (5 slot fetches, the icon last) on first visit when not already applied", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 50,
      });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "none" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.getSgdbSlotArtwork).mock.calls).toEqual([
        [50, testAppId, "hero"],
        [50, testAppId, "logo"],
        [50, testAppId, "grid"],
        [50, testAppId, "cover"],
        [50, testAppId, "icon"],
      ]);
      expect(backend.getSgdbArtworkBase64).not.toHaveBeenCalled();
    });

    it("replaces nothing on a first visit whose slots are already filled", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 50 });
      // The backend answers "skip" for a slot that is filled: a file in Steam's
      // grid directory, or, for the icon, a path in shortcuts.vdf other than
      // Tender's stand-ins.
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "skip" });
      const setArtwork = vi.fn().mockResolvedValue(undefined);
      const setIcon = vi.fn();
      vi.stubGlobal("SteamClient", {
        Apps: { SetCustomArtworkForApp: setArtwork, SetShortcutIcon: setIcon, OpenAppSettingsDialog: vi.fn() },
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      await flushAsync();
      expect(vi.mocked(backend.getSgdbSlotArtwork)).toHaveBeenCalledTimes(5);
      expect(setArtwork).not.toHaveBeenCalled();
      // The icon follows the same rules: a skipped icon is neither written nor set.
      expect(backend.saveShortcutIcon).not.toHaveBeenCalled();
      expect(setIcon).not.toHaveBeenCalled();
      expect(backend.getSgdbArtworkBase64).not.toHaveBeenCalled();
    });

    it("skips metadata background fetch when 'metadata' is not in stale_fields", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 50,
        stale_fields: [],
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(backend.getRomMetadata).not.toHaveBeenCalled();
    });

    it("skips achievements refresh when ra_id is null even if stale", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 50,
        ra_id: null,
        stale_fields: ["achievements"],
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(sectionRefresh.refreshAchievementsInBackground).not.toHaveBeenCalled();
    });

    it("logs via logError when getCachedGameDetail rejects", async () => {
      const logErrorSpy = vi.spyOn(backend, "logError").mockImplementation(() => {});
      try {
        vi.mocked(cachedStore.getCachedGameDetail).mockRejectedValue(new Error("boom"));
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();
        // A failed cache load leaves the play section stale — warn-level, not debug.
        expect(logErrorSpy).toHaveBeenCalledWith(expect.stringContaining("load error"));
      } finally {
        logErrorSpy.mockRestore();
      }
    });

    it("logs 'Auto-artwork error' via debugLog when the icon's save rejects on the first-visit fill", async () => {
      // A rejected SetCustomArtworkForApp is reported as refused rather than
      // thrown, so what still reaches the outer `.catch((e) => debugLog(...))`
      // at the fillEmptyArtwork(...).then(...).catch(...) site is the icon's
      // save rejecting.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 50,
      });
      vi.mocked(backend.getSgdbSlotArtwork).mockImplementation(async (_romId, _appId, slot) =>
        slot === "icon" ? { status: "ready" } : { status: "skip" },
      );
      vi.mocked(backend.saveShortcutIcon).mockRejectedValue(new Error("boom"));
      vi.stubGlobal("SteamClient", {
        Apps: {
          SetCustomArtworkForApp: vi.fn().mockResolvedValue(undefined),
          SetShortcutIcon: vi.fn(),
          OpenAppSettingsDialog: vi.fn(),
        },
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      await flushAsync();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("Auto-artwork error"));
    });

    it("logs 'Background metadata fetch error' via debugLog when background getRomMetadata rejects", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 99,
        stale_fields: ["metadata"],
      });
      vi.mocked(backend.getRomMetadata).mockRejectedValue(new Error("net"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      await flushAsync();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(
        expect.stringContaining("Background metadata fetch error"),
      );
    });
  });

  // ------------------------------------------------------------------
  // C2. Version control (#1297) — the verbose VERSION info-row is retired and the
  // Region/Languages DISPLAY moved to RomMGameInfoPanel's GAME INFO tab. The
  // version SWITCHER is a compact trigger next to the disc picker (below).
  // ------------------------------------------------------------------

  describe("version control (play section)", () => {
    it("never renders the verbose VERSION info-row in the play section", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 12,
        regions: ["USA", "Europe"],
        languages: ["En", "Fr"],
        revision: "1",
        tags: ["Demo"],
      });
      // Single-version group → the compact switcher is absent too.
      vi.mocked(backend.getVersionList).mockResolvedValue({ multi_version: false, bound_vanished: false });

      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).not.toContain("VERSION");
    });

    it("renders the compact version trigger next to the disc picker for a multi-version group", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 12 });
      vi.mocked(backend.getVersionList).mockResolvedValue({
        multi_version: true,
        server_query_failed: false,
        bound_vanished: false,
        versions: [
          {
            rom_id: 1,
            name: "Game (USA)",
            label: "Game (USA)",
            regions: ["USA"],
            languages: ["En"],
            revision: "",
            tags: [],
            synced: true,
            installed: false,
            active: true,
            is_default: true,
            switchable: true,
            vanished: false,
          },
          {
            rom_id: 2,
            name: "Game (Japan)",
            label: "Game (Japan)",
            regions: ["Japan"],
            languages: ["Ja"],
            revision: "",
            tags: [],
            synced: true,
            installed: false,
            active: false,
            is_default: false,
            switchable: true,
            vanished: false,
          },
        ],
      });
      vi.mocked(backend.fetchCoverBase64).mockResolvedValue({ base64: null });

      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      // Gamepad-safe: the picker is a single DialogButton (a real <button>, the
      // proven DiscSelector structure) living in the play-section Focusable row —
      // not a button nested inside another button. waitFor because the picker's
      // own getVersionList resolves after the section's mount chain. (The local
      // @decky/ui stub forwards the trigger's `title`, so query on that.)
      await waitFor(() => {
        expect(container.querySelector('[title="Version"]')).not.toBeNull();
      });
      const trigger = container.querySelector('[title="Version"]');
      expect(trigger?.tagName).toBe("BUTTON");
    });

    it("renders no version trigger for a single-version group", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 12 });
      vi.mocked(backend.getVersionList).mockResolvedValue({ multi_version: false, bound_vanished: false });

      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.querySelector('[title="Version"]')).toBeNull();
    });
  });

  // ------------------------------------------------------------------
  // C2b. The banner for a bound version gone from RomM (#2407 D5/D6) — fed by
  // the version picker's own answer, the one liveness read the page makes.
  // ------------------------------------------------------------------

  describe("the banner for a bound version gone from RomM", () => {
    const version = (romId: number, overrides: Partial<backend.VersionInfo>): backend.VersionInfo => ({
      rom_id: romId,
      name: `Game ${romId}`,
      label: `Game ${romId}`,
      regions: [],
      languages: [],
      revision: "",
      tags: [],
      synced: true,
      installed: false,
      active: false,
      is_default: false,
      switchable: true,
      vanished: false,
      ...overrides,
    });
    const GONE = "This version is no longer available on RomM.";
    const CLEANUP =
      "To remove it from this device, use Data Management › Gone from RomM, which can keep a recovery bundle.";
    const SWITCH_FIRST =
      "To delete its file, switch to another version first, then use Data Management › Gone from RomM, which can keep a recovery bundle.";
    const EFFECTS = [
      "Its saves no longer sync, and a launch with a local save asks first.",
      "It cannot be downloaded again.",
      "Its saves stay on this device and do not follow a switch to another version.",
      "Its playtime still counts here, but RomM no longer adds it to this game.",
      "Its cover and details no longer update.",
    ];

    const renderWith = async (list: backend.VersionList, installed: boolean) => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 1, installed });
      vi.mocked(backend.getVersionList).mockResolvedValue(list);
      vi.mocked(backend.fetchCoverBase64).mockResolvedValue({ base64: null });
      const view = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return view;
    };

    beforeEach(() => resetBoundAvailability());

    it("tells a version that is not installed to choose another version", async () => {
      const { container } = await renderWith(
        {
          multi_version: true,
          bound_vanished: true,
          server_query_failed: false,
          versions: [version(1, { active: true, vanished: true }), version(2, {})],
        },
        false,
      );

      await waitFor(() => expect(container.textContent).toContain(`${GONE} Choose another version to play.`));
      expect(container.textContent).not.toContain("Data Management");
      expect(container.querySelectorAll("li")).toHaveLength(0);
    });

    it("says an installed version still plays and what no longer works", async () => {
      const { container } = await renderWith(
        {
          multi_version: true,
          bound_vanished: true,
          server_query_failed: false,
          versions: [version(1, { active: true, vanished: true, installed: true }), version(2, {})],
        },
        true,
      );

      await waitFor(() => expect(container.textContent).toContain(`${GONE} Your downloaded copy still plays.`));
      expect([...container.querySelectorAll("li")].map((item) => item.textContent)).toEqual(EFFECTS);
      expect(container.textContent).toContain(SWITCH_FIRST);
      expect(container.textContent).not.toContain(CLEANUP);
    });

    it.each([
      ["not installed", false, []],
      ["installed", true, EFFECTS.filter((effect) => !effect.includes("switch to another version"))],
    ])("says a game whose every version is gone is gone, %s", async (_label, installed, effects) => {
      const { container } = await renderWith(
        {
          multi_version: true,
          bound_vanished: true,
          server_query_failed: false,
          versions: [version(1, { active: true, vanished: true, installed }), version(2, { vanished: true })],
        },
        installed,
      );

      await waitFor(() => expect(container.textContent).toContain("This game is no longer available on RomM."));
      expect(container.textContent).not.toContain(GONE);
      expect([...container.querySelectorAll("li")].map((item) => item.textContent)).toEqual(effects);
      expect(container.textContent).toContain(CLEANUP);
    });

    it("says a single-version game is gone", async () => {
      const { container } = await renderWith(
        {
          multi_version: false,
          bound_vanished: true,
          server_query_failed: false,
          bound_version: version(1, { active: true, vanished: true }),
        },
        false,
      );

      await waitFor(() => expect(container.textContent).toContain("This game is no longer available on RomM."));
    });

    it.each([
      ["the bound version is live", { multi_version: true, bound_vanished: false, server_query_failed: false }],
      ["RomM could not be asked", { multi_version: false, bound_vanished: false, server_query_failed: true }],
    ])("shows nothing while %s", async (_label, list) => {
      const { container } = await renderWith(
        { ...list, versions: [version(1, { active: true }), version(2, {})] } as backend.VersionList,
        true,
      );
      await waitFor(() => expect(backend.getVersionList).toHaveBeenCalled());
      await flushAsync();

      expect(container.textContent).not.toContain("no longer available on RomM");
      expect(container.textContent).not.toContain(CLEANUP);
    });

    const LIVE: backend.VersionList = {
      multi_version: true,
      bound_vanished: false,
      server_query_failed: false,
      versions: [version(1, { active: true }), version(2, {})],
    };
    const VANISHED: backend.VersionList = {
      multi_version: true,
      bound_vanished: true,
      server_query_failed: false,
      versions: [version(1, { active: true, vanished: true }), version(2, {})],
    };
    const emitFrame = (frame: Partial<SyncProgress>) =>
      act(async () => {
        emitHostEvent<SyncProgress>("sync_progress", frame as SyncProgress);
        await flushAsync();
      });
    const runEnded = (stage: "done" | "cancelled" | "error") => emitFrame({ running: false, stage });

    it.each(["done", "cancelled", "error"] as const)(
      "appears once a sync run that found the version gone ends (%s), without reopening the page",
      async (stage) => {
        const { container } = await renderWith(LIVE, false);
        await waitFor(() => expect(backend.getVersionList).toHaveBeenCalledTimes(1));
        expect(container.textContent).not.toContain(GONE);

        vi.mocked(backend.getVersionList).mockResolvedValue(VANISHED);
        await runEnded(stage);

        await waitFor(() => expect(container.textContent).toContain(`${GONE} Choose another version to play.`));
      },
    );

    it("goes away once a sync run ends with the version back", async () => {
      const { container } = await renderWith(VANISHED, false);
      await waitFor(() => expect(container.textContent).toContain(GONE));

      vi.mocked(backend.getVersionList).mockResolvedValue(LIVE);
      await runEnded("done");

      await waitFor(() => expect(container.textContent).not.toContain(GONE));
    });

    it("does not ask again while the run is still going", async () => {
      await renderWith(LIVE, false);
      await waitFor(() => expect(backend.getVersionList).toHaveBeenCalledTimes(1));

      await emitFrame({ running: true, stage: "applying" });

      expect(backend.getVersionList).toHaveBeenCalledTimes(1);
    });
  });

  // ------------------------------------------------------------------
  // C3. Version switch reactivity (#1298) — the play section re-reads the cached
  // detail and re-applies the tile artwork when the bound version changes.
  // ------------------------------------------------------------------

  describe("version switch reactivity (#1298)", () => {
    const dispatchSwitch = (appId: number, romId: number) =>
      globalThis.dispatchEvent(
        new CustomEvent("romm_data_changed", {
          detail: { type: "version_switched", app_id: appId, rom_id: romId },
        }),
      );

    it("re-reads the cached detail and replaces every slot on a matching switch, filled ones included", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 50 });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "none" });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({ base64: null, no_api_key: false });

      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      await flushAsync();

      // Baseline: the first visit filled the empty slots. Clear so the
      // post-switch calls measure only the switch's apply, and let every slot
      // be filled by now — the fill-only fetch would answer "skip" for each.
      vi.mocked(cachedStore.getCachedGameDetail).mockClear();
      vi.mocked(backend.getSgdbArtworkBase64).mockClear();
      vi.mocked(backend.getSgdbSlotArtwork).mockClear();
      vi.mocked(backend.getSgdbSlotArtwork).mockImplementation(async (_romId, _appId, _slot, replace) =>
        replace ? { status: "ready" } : { status: "skip" },
      );
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({ base64: "NEW=", no_api_key: false });
      vi.mocked(backend.saveShortcutIcon).mockResolvedValue({
        success: true,
        icon_path: "/grid/icon.png",
        image_id: 31,
        sha256: "sha-icon",
        sgdb_id: 9999,
      });
      const setArtwork = vi.fn().mockResolvedValue(undefined);
      const setIcon = vi.fn();
      vi.stubGlobal("SteamClient", {
        Apps: { SetCustomArtworkForApp: setArtwork, SetShortcutIcon: setIcon, OpenAppSettingsDialog: vi.fn() },
      });
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 51 });

      await act(async () => {
        dispatchSwitch(testAppId, 51);
        await Promise.resolve();
      });
      await flushAsync();
      await flushAsync();

      // Cache re-read for the newly-bound rom_id, and the switch replaces hero,
      // logo and wide grid through the replacing fetch, as Refresh Artwork does,
      // and the icon through the per-slot fetch past its filled check and its record.
      expect(vi.mocked(cachedStore.getCachedGameDetail)).toHaveBeenCalledWith(testAppId);
      expect(vi.mocked(backend.getSgdbArtworkBase64).mock.calls).toEqual([
        [51, 1],
        [51, 2],
        [51, 3],
      ]);
      expect(vi.mocked(backend.getSgdbSlotArtwork).mock.calls).toEqual([[51, testAppId, "icon", true]]);
      expect(setArtwork.mock.calls).toEqual([
        [testAppId, "NEW=", "png", 1],
        [testAppId, "NEW=", "png", 2],
        [testAppId, "NEW=", "png", 3],
      ]);
      expect(backend.saveShortcutIcon).toHaveBeenCalledWith(testAppId, 51);
      expect(setIcon).toHaveBeenCalledWith(testAppId, "/grid/icon.png");
    });

    it("ignores a version_switched event for a different appId", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 50 });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      await flushAsync();

      vi.mocked(cachedStore.getCachedGameDetail).mockClear();

      await act(async () => {
        dispatchSwitch(testAppId + 12345, 51);
        await Promise.resolve();
      });
      await flushAsync();

      expect(vi.mocked(cachedStore.getCachedGameDetail)).not.toHaveBeenCalled();
    });

    it("logs at warn level when the re-derive after a switch fails", async () => {
      const logErrorSpy = vi.spyOn(backend, "logError").mockImplementation(() => {});
      try {
        vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 50 });
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();
        await flushAsync();
        logErrorSpy.mockClear();

        // The switch re-derive re-reads the cache — make that read reject.
        vi.mocked(cachedStore.getCachedGameDetail).mockRejectedValue(new Error("boom"));
        await act(async () => {
          dispatchSwitch(testAppId, 51);
          await Promise.resolve();
        });
        await flushAsync();

        expect(logErrorSpy).toHaveBeenCalledWith(expect.stringContaining("load error"));
      } finally {
        logErrorSpy.mockRestore();
      }
    });

    it("keeps the header trophy count when a switch re-derive lacks the achievement summary (offline) (#1345 F1)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 50,
        ra_id: 42,
        achievement_summary: { earned: 7, total: 70, earned_hardcore: 0 },
        stale_fields: [],
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      await flushAsync();
      expect(container.textContent).toContain("7/70");

      // A switch during an offline window re-derives from a cache whose
      // achievement summary is cold (backend progress cache expired / server
      // unreachable). The shown count must NOT reset to 0 — keep the last value.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 51,
        ra_id: 42,
        stale_fields: [],
      });
      await act(async () => {
        dispatchSwitch(testAppId, 51);
        await Promise.resolve();
      });
      await flushAsync();
      expect(container.textContent).toContain("7/70");
    });
  });

  // ------------------------------------------------------------------
  // D. handleRefreshArtwork — getSgdbResolution-driven SGDB step
  // ------------------------------------------------------------------

  describe("handleRefreshArtwork SGDB resolution flow", () => {
    async function setupForArtworkAction(romId = 77) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: romId,
        rom_name: "Test ROM",
      });
      // Default the artwork fetches to nothing found, so the mount's apply is
      // inert and the action drives the test.
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: false,
      });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "none" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return openRomMMenuAndGetItems(testAppId);
    }

    it("decision=no_api_key → 'Set a SteamGridDB API key' toast, no applyArtwork", async () => {
      const items = await setupForArtworkAction();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "no_api_key" });
      vi.mocked(showModal).mockClear();
      vi.mocked(backend.getSgdbArtworkBase64).mockClear();
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(backend.getSgdbResolution)).toHaveBeenCalledWith(77);
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Set a SteamGridDB API key in Settings first" }),
      );
      // No artwork apply, no picker modal.
      expect(vi.mocked(backend.getSgdbArtworkBase64)).not.toHaveBeenCalled();
      expect(vi.mocked(showModal)).not.toHaveBeenCalled();
    });

    it("decision=resolved → applyArtwork runs, toasts 'Artwork refreshed (N/4 images applied)'", async () => {
      const items = await setupForArtworkAction();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.getSgdbArtworkBase64)
        .mockResolvedValueOnce({ base64: "AA==", no_api_key: false })
        .mockResolvedValueOnce({ base64: "BB==", no_api_key: false })
        .mockResolvedValueOnce({ base64: "CC==", no_api_key: false });
      // The icon is written, so it counts toward the 4/4 total.
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "ready" });
      vi.mocked(backend.saveShortcutIcon).mockResolvedValue({
        success: true,
        icon_path: "/grid/icon.png",
        image_id: 31,
        sha256: "sha-icon",
        sgdb_id: 9999,
      });
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(SteamClient.Apps.SetCustomArtworkForApp)).toHaveBeenCalledTimes(3);
      expect(vi.mocked(backend.getSgdbSlotArtwork)).toHaveBeenCalledWith(77, testAppId, "icon", true);
      expect(vi.mocked(backend.saveShortcutIcon)).toHaveBeenCalledWith(testAppId, 77);
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Artwork refreshed (4/4 images applied)" }),
      );
    });

    it("decision=resolved with all-null artwork → toasts 'No artwork available for this game'", async () => {
      const items = await setupForArtworkAction();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: false,
      });
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "No artwork available for this game" }),
      );
    });

    it("decision=resolved but applyArtwork sees no_api_key → key toast", async () => {
      const items = await setupForArtworkAction();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: true,
      });
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Set a SteamGridDB API key in Settings first" }),
      );
    });

    it("decision=needs_pick → says to choose the game in the ARTWORK tab, opens no picker", async () => {
      const items = await setupForArtworkAction();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({
        decision: "needs_pick",
        candidates: [{ id: 1, name: "Game A", release_year: 1999, thumb_url: null }],
      });
      vi.mocked(showModal).mockClear();
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Choose a SteamGridDB game in the ARTWORK tab first." }),
      );
      expect(vi.mocked(showModal)).not.toHaveBeenCalled();
    });

    it("getSgdbResolution rejection → 'Failed to refresh artwork' toast + debugLog (non-vacuous catch)", async () => {
      const items = await setupForArtworkAction();
      vi.mocked(backend.getSgdbResolution).mockRejectedValue(new Error("net"));
      vi.mocked(showModal).mockClear();
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.debugLog).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      // Catch's observable effects: the failure toast + the debugLog message.
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to refresh artwork" }),
      );
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("getSgdbResolution rejected"));
      // No modal opened on failure.
      expect(vi.mocked(showModal)).not.toHaveBeenCalled();
    });
  });

  // ------------------------------------------------------------------
  // E. Connection check useEffect
  // ------------------------------------------------------------------

  describe("connection check useEffect", () => {
    it("on testConnection success → the shared store is 'connected'", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({
        success: true,
        message: "ok",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("connected");
    });

    it("on testConnection success=false → 'offline'", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({
        success: false,
        message: "",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("offline");
    });

    it("on reason=version_error → calls setVersionError and stays offline", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({
        success: false,
        message: "Update required",
        reason: "version_error",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getVersionError()).toBe("Update required");
      expect(connectionState.getRommConnectionState()).toBe("offline");
    });

    it("on testConnection throw → catch sets 'offline'", async () => {
      vi.mocked(backend.testConnection).mockRejectedValue(new Error("net"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("offline");
    });

    it("fast probeReachability=offline flips the badge offline even while testConnection hangs", async () => {
      // The fast probe resolves offline immediately; testConnection NEVER
      // resolves (slow/retrying path). The offline badge must NOT wait on it.
      vi.mocked(backend.probeReachability).mockResolvedValue({ online: false });
      vi.mocked(backend.testConnection).mockImplementation(() => new Promise(() => {}));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.probeReachability)).toHaveBeenCalled();
      expect(connectionState.getRommConnectionState()).toBe("offline");
    });

    it("fast probeReachability=online defers to testConnection (no premature offline flip)", async () => {
      // A positive fast probe is NOT acted on — the precise verdict comes from
      // testConnection (so a pending version error never flashes 'connected').
      vi.mocked(backend.probeReachability).mockResolvedValue({ online: true });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // The fast probe never forced an offline badge on a reachable server.
      expect(connectionState.getRommConnectionState()).toBe("connected");
    });

    it("fast probeReachability throws → defers (no premature offline flip)", async () => {
      // A thrown probe is "no signal" — it must NOT guess offline; the precise
      // verdict comes from testConnection. (testConnection hangs here, so the
      // only thing that could flip offline is the fast probe — which defers.)
      vi.mocked(backend.probeReachability).mockRejectedValue(new Error("bridge error"));
      vi.mocked(backend.testConnection).mockImplementation(() => new Promise(() => {}));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.probeReachability)).toHaveBeenCalled();
      expect(connectionState.getRommConnectionState()).not.toBe("offline");
    });

    // -----------------------------------------------------------------
    // #1670 — the check ran twice per mount (the save-sync flag flipping
    // re-keyed its effect), and the second run's 5s deadline was reported as a
    // verdict even though the server answered seconds later.
    // -----------------------------------------------------------------

    it("#1670 — issues exactly ONE testConnection per mount, even though save-sync flips mid-mount", async () => {
      // save_sync_enabled starts false in the store and flips true when the
      // cached detail lands — the flip that used to re-run the connection check.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1670,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: 1670,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // Non-vacuous: the flip really happened, so a check keyed on it WOULD have
      // re-run. One call is then proof the check is no longer keyed on it.
      expect(getGameDetail(testAppId).saveSyncEnabled).toBe(true);
      expect(vi.mocked(backend.testConnection)).toHaveBeenCalledTimes(1);
      expect(connectionState.getRommConnectionState()).toBe("connected");
    });

    it("#1670 — a check that misses the deadline stays 'checking' and shows no offline badge", async () => {
      vi.mocked(playSectionUtils.timeoutMs).mockReturnValue(Promise.reject(new Error("timeout")));
      // testConnection has not answered yet — the race goes to timeoutMs.
      vi.mocked(backend.testConnection).mockImplementation(() => new Promise(() => {}));
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // A deadline is not a verdict: unknown, not unreachable.
      expect(connectionState.getRommConnectionState()).toBe("checking");
      expect(container.textContent).not.toContain("RomM offline");
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("connection check unanswered"));
    });

    it("#1670 — the verdict that lands AFTER the deadline still settles the badge", async () => {
      vi.mocked(playSectionUtils.timeoutMs).mockReturnValue(Promise.reject(new Error("timeout")));
      const late = deferredConnection();
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("checking");

      // The server answers 2.5s past the deadline, as it did in the recorded
      // session — that answer is the verdict, not the deadline.
      await act(async () => {
        late.resolve({ success: true, message: "ok" });
        await flushAsync();
      });
      expect(connectionState.getRommConnectionState()).toBe("connected");
      expect(container.textContent).not.toContain("RomM offline");
    });

    it("#1670 — a late verdict for an UNMOUNTED page is dropped", async () => {
      vi.mocked(playSectionUtils.timeoutMs).mockReturnValue(Promise.reject(new Error("timeout")));
      const late = deferredConnection();
      const { unmount } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      unmount();
      // A page nobody is looking at must not write the shared badge.
      await act(async () => {
        late.resolve({ success: false, message: "" });
        await flushAsync();
      });
      expect(connectionState.getRommConnectionState()).toBe("checking");
    });

    it("#1670 — a late verdict does not clobber the state a NEWER check already settled", async () => {
      vi.mocked(playSectionUtils.timeoutMs).mockReturnValue(Promise.reject(new Error("timeout")));
      const stale = deferredConnection();
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("checking");

      // A second game page opens and gets its answer inside the deadline.
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      render(<RomMPlaySection appId={testAppId + 1} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("connected");

      // The first page's answer arrives afterwards. It is the answer to an older
      // question and must not replace the newer one's.
      await act(async () => {
        stale.resolve({ success: false, message: "" });
        await flushAsync();
      });
      expect(connectionState.getRommConnectionState()).toBe("connected");
    });

    it("#1670 — a newer check ABANDONED before it answered does not silence the open page's verdict", async () => {
      vi.mocked(playSectionUtils.timeoutMs).mockReturnValue(Promise.reject(new Error("timeout")));
      const stillOpen = deferredConnection();
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      // A second page opens over it and closes again before the server answers
      // it — so it never writes a verdict of its own.
      deferredConnection();
      const { unmount } = render(<RomMPlaySection appId={testAppId + 1} />);
      await flushAsync();
      unmount();

      // The first page is still on screen, and its answer is now the only one
      // anybody is going to get. Ordering on the newest ANSWER rather than the
      // newest question is what keeps it from being discarded here.
      await act(async () => {
        stillOpen.resolve({ success: false, message: "" });
        await flushAsync();
      });
      expect(connectionState.getRommConnectionState()).toBe("offline");
    });

    it("#1670 — a testConnection that throws SYNCHRONOUSLY still settles the badge and logs", async () => {
      // A synchronous throw out of the endpoint call must not vanish into the
      // fire-and-forget check.
      vi.mocked(backend.testConnection).mockImplementation(() => {
        throw new Error("bridge gone");
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("offline");
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("connection check failed"));
    });

    it("#1670 — the save-status check runs on the ROM identity, NOT on the connection verdict", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1671,
        save_sync_enabled: true,
      });
      // The verdict is negative — a check gated on "connected" would skip.
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: 1671,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
      });
      vi.mocked(saveStatusUtils.hasAnySaveConflict).mockReturnValue(true);
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();
        // Non-vacuous on two counts: the verdict really was negative, and
        // has_conflict is carried by THIS component's dispatch alone — the
        // store's own save-status read emits nothing.
        expect(connectionState.getRommConnectionState()).toBe("offline");
        const saveSyncEv = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .find((e) => e.detail.type === "save_sync");
        expect(saveSyncEv?.detail).toMatchObject({ type: "save_sync", rom_id: 1671, has_conflict: true });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("#1670 — a rejected testConnection is still a reachability signal → 'offline'", async () => {
      // Distinct from the deadline above: the CALL failed, which is a verdict.
      vi.mocked(playSectionUtils.timeoutMs).mockReturnValue(Promise.reject(new Error("timeout")));
      vi.mocked(backend.testConnection).mockRejectedValue(new Error("net"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(connectionState.getRommConnectionState()).toBe("offline");
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("connection check failed"));
    });

    it("#1670 — every state transition is logged with its previous state, next state and reason", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(
        "connectionState: checking -> offline (authoritative verdict)",
      );
    });

    it("dispatches romm_data_changed with has_conflict when connected + save_sync_enabled", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 88,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      vi.mocked(backend.testConnection).mockResolvedValue({
        success: true,
        message: "ok",
      });
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: 88,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
      });
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();
        // Find the save_sync dispatch
        const saveSyncEv = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .find((e) => e.detail.type === "save_sync");
        expect(saveSyncEv).toBeDefined();
        expect(saveSyncEv?.detail).toMatchObject({
          type: "save_sync",
          rom_id: 88,
        });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    // Every listener for this event answers a payload-less notification by
    // reading the status itself, so the status travels with it (#1758).
    it("carries the save status it just read on the notification", async () => {
      const status = {
        rom_id: 88,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
      };
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 88,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.getSaveStatus).mockResolvedValue(status);
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();
        const saveSyncEv = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .find((e) => e.detail.type === "save_sync");
        expect(saveSyncEv?.detail.save_status).toEqual(status);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("costs ONE get_save_status read per page open", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 88,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: 88,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
      });

      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      // The mount check really does move the verdict checking -> connected, so
      // the transition the reconnect lane subscribes to genuinely fires here.
      // The read count does NOT pin that lane's predicate, though: the verdict
      // flips in the same tick the mount read is issued, so a predicate-free
      // lane would be handed the store's in-flight promise and still show one
      // read. The predicate is pinned by "issues no read on reconnect when the
      // answer on hand already carries its server half"; the page-open cost of a
      // verdict-keyed lane, by "still costs ONE read on a page open whose
      // verdict settles after the status did".
      expect(connectionState.getRommConnectionState()).toBe("connected");
      // The store's load reads it; the notification this section then sends
      // carries that answer, so the store's own save_sync handler folds it
      // instead of reading a second time.
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledExactlyOnceWith(88);
    });

    it("debugLog fires when the background save-status read throws", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 88,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      vi.mocked(backend.testConnection).mockResolvedValue({
        success: true,
        message: "ok",
      });
      vi.mocked(backend.getSaveStatus).mockRejectedValue(new Error("savesfail"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("background save check error"));
    });
  });

  // ------------------------------------------------------------------
  // D2. Save-status repair on reconnect (#1758)
  // ------------------------------------------------------------------

  // The achievements tab and the panel's slot load both read the connection
  // verdict, so they repair themselves when the server comes back with the page
  // still open. The save status had no such reader and nothing dispatches a
  // save_sync event on reconnect, so its degraded answer — server half nulled,
  // `server_query_failed` set — stood until the page was closed and reopened.
  describe("save-status repair on reconnect (#1758)", () => {
    const makeSaveStatus = (overrides: Partial<SaveStatus> = {}): SaveStatus => ({
      rom_id: 88,
      files: [],
      playtime: {
        total_seconds: 0,
        session_count: 0,
        last_session_start: null,
        last_session_duration_sec: null,
        last_played: null,
      },
      device_id: "d",
      last_sync_check_at: null,
      ...overrides,
    });

    /** Mount the row on a save-sync ROM and wait for the mount's own
     *  save-status read to have landed in the store, so every transition driven
     *  below is judged against a real answer rather than an absent one. */
    async function mountWithSaveSync(): Promise<void> {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 88,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      render(<RomMPlaySection appId={testAppId} />);
      await waitFor(() => {
        expect(getGameDetail(testAppId).saveStatus).not.toBeNull();
      });
      await flushAsync();
    }

    async function transitionTo(next: connectionState.RommConnectionState): Promise<void> {
      act(() => {
        connectionState.setRommConnectionState(next, "test");
      });
      await flushAsync();
    }

    it("still costs ONE read on a page open whose verdict settles after the status did", async () => {
      // The page-open guard, in the ordering that can actually expose a second
      // read: the store's in-flight sharing collapses a duplicate issued while
      // the mount read is still open, so the verdict is held back until after
      // that read has settled. A lane keyed on the rendered verdict — the naive
      // `useRommConnectionState()` in the dep array — re-runs the read here,
      // which is the duplication ce68b560 removed.
      vi.mocked(backend.getSaveStatus).mockResolvedValue(makeSaveStatus());
      const connection = deferredConnection();

      await mountWithSaveSync();
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledExactlyOnceWith(88);

      act(() => {
        connection.resolve({ success: true, message: "ok" });
      });
      await flushAsync();

      expect(connectionState.getRommConnectionState()).toBe("connected");
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledExactlyOnceWith(88);
    });

    it("re-reads on reconnect when the answer on hand is missing its server half", async () => {
      const degraded = makeSaveStatus({ server_query_failed: true, server_query_reason: "server_unreachable" });
      const repaired = makeSaveStatus({ last_sync_check_at: "2026-02-01T10:00:00Z" });
      vi.mocked(backend.getSaveStatus).mockResolvedValueOnce(degraded).mockResolvedValueOnce(repaired);
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await mountWithSaveSync();
        expect(connectionState.getRommConnectionState()).toBe("offline");
        expect(getGameDetail(testAppId).saveStatus).toBe(degraded);

        await transitionTo("connected");

        expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(2);
        // The repaired answer travels on the broadcast, so the other save-sync
        // surfaces fold the server half without a read of their own.
        const broadcasts = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .filter((e) => e.detail.type === "save_sync");
        expect(broadcasts[broadcasts.length - 1]?.detail.save_status).toBe(repaired);
        expect(getGameDetail(testAppId).saveStatus).toBe(repaired);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("issues no read on reconnect when the answer on hand already carries its server half", async () => {
      vi.mocked(backend.getSaveStatus).mockResolvedValue(makeSaveStatus());
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });

      await mountWithSaveSync();
      expect(connectionState.getRommConnectionState()).toBe("offline");
      // Non-vacuous: the transition below really is one into a reachable server,
      // so the unrepaired-answer predicate is the only thing refusing the read.
      expect(getGameDetail(testAppId).saveStatus?.server_query_failed).toBeFalsy();

      await transitionTo("connected");

      expect(connectionState.getRommConnectionState()).toBe("connected");
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(1);
    });

    it("issues no read when the server goes away", async () => {
      vi.mocked(backend.getSaveStatus).mockResolvedValue(makeSaveStatus({ server_query_failed: true }));
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });

      await mountWithSaveSync();
      await transitionTo("connected");
      // The reconnect above repaired nothing (the mock still answers degraded),
      // so the answer on hand is STILL unrepaired — the direction of the
      // transition below is the only thing left to refuse the read.
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(2);
      expect(getGameDetail(testAppId).saveStatus?.server_query_failed).toBe(true);

      await transitionTo("offline");

      expect(connectionState.getRommConnectionState()).toBe("offline");
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(2);
    });

    it("issues no read on reconnect once save sync has been switched off", async () => {
      vi.mocked(backend.getSaveStatus).mockResolvedValue(makeSaveStatus({ server_query_failed: true }));
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });

      await mountWithSaveSync();

      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync_settings", save_sync_enabled: false },
          }),
        );
        await Promise.resolve();
      });
      await flushAsync();

      // Switching sync off clears the shown display but leaves the last status
      // standing, so the unrepaired-answer predicate on its own still admits a
      // read here — the save-sync flag is the only thing refusing it.
      expect(getGameDetail(testAppId).saveSyncEnabled).toBe(false);
      expect(getGameDetail(testAppId).saveStatus?.server_query_failed).toBe(true);

      await transitionTo("connected");

      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(1);
      // And nothing puts a sync display back on a game whose sync is off.
      expect(getGameDetail(testAppId).saveSyncStatus).toBeNull();
    });

    it("suppresses a reconnect broadcast for a ROM the page has switched away from", async () => {
      const romOldStatus = makeSaveStatus({ server_query_failed: true });
      vi.mocked(backend.getSaveStatus).mockResolvedValueOnce(romOldStatus);
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      await mountWithSaveSync();

      // Hold the reconnect read open so the version switch below lands while it
      // is still in flight. This is the window the reconnect lane cannot close
      // with `cancelled`: keyed on the appId alone, a switch never tears it down.
      let settleReconnectRead: (status: SaveStatus) => void = () => {};
      vi.mocked(backend.getSaveStatus).mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            settleReconnectRead = resolve;
          }),
      );
      await transitionTo("connected");
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(2);

      // The page re-binds to another ROM while that read is open.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 99,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
      vi.mocked(backend.getSaveStatus).mockResolvedValue(makeSaveStatus({ rom_id: 99 }));
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "version_switched", app_id: testAppId, rom_id: 99 },
          }),
        );
        await Promise.resolve();
      });
      await flushAsync();
      expect(getGameDetail(testAppId).romId).toBe(99);

      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          settleReconnectRead(romOldStatus);
          await Promise.resolve();
        });
        await flushAsync();

        // Broadcasting it would put the ROM the page has left on the page of the
        // one it moved to — the saves surfaces fold what this event carries.
        const staleBroadcasts = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .filter((e) => e.detail.type === "save_sync" && e.detail.rom_id === 88);
        expect(staleBroadcasts).toHaveLength(0);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });
  });

  // ------------------------------------------------------------------
  // D3. Save verdict after an emulator source change
  // ------------------------------------------------------------------

  // A switch or a move of an emulator source can change the save's shape, and
  // the play button learns the conflict verdict only from this section's
  // save_sync notification.
  describe("save verdict after an emulator source change", () => {
    const statusLabelled = (label: string): SaveStatus => ({
      rom_id: 88,
      files: [],
      playtime: {
        total_seconds: 0,
        session_count: 0,
        last_session_start: null,
        last_session_duration_sec: null,
        last_played: null,
      },
      device_id: "d",
      last_sync_check_at: null,
      save_sync_display: { status: "synced", label, last_sync_check_at: null },
    });
    const beforeTheSwitch = statusLabelled("before the switch");
    const afterTheSwitch = statusLabelled("after the switch");

    const dispatchSourcesChanged = () =>
      globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: { type: "emulator_sources" } }));

    const announcements = (listener: ReturnType<typeof vi.fn>) =>
      listener.mock.calls.map((c) => (c[0] as CustomEvent).detail).filter((detail) => detail.type === "save_sync");

    beforeEach(() => {
      vi.mocked(saveStatusUtils.hasAnySaveConflict).mockImplementation((status) => status === afterTheSwitch);
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 88,
        save_sync_enabled: true,
        save_sync_display: { status: "synced", label: "ok", last_sync_check_at: null },
      });
    });

    it("announces the verdict of a read issued after the change", async () => {
      vi.mocked(backend.getSaveStatus).mockResolvedValueOnce(beforeTheSwitch).mockResolvedValueOnce(afterTheSwitch);
      render(<RomMPlaySection appId={testAppId} />);
      await waitFor(() => {
        expect(getGameDetail(testAppId).saveStatus).toBe(beforeTheSwitch);
      });
      await flushAsync();
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          dispatchSourcesChanged();
          await Promise.resolve();
        });
        await flushAsync();

        // One read serves the store's fold and this announcement alike.
        expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(2);
        const announced = announcements(listener);
        expect(announced[announced.length - 1]).toMatchObject({
          rom_id: 88,
          save_status: afterTheSwitch,
          has_conflict: true,
        });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("never announces the verdict of a read the change overtook", async () => {
      let settleOpening: (status: SaveStatus) => void = () => {};
      vi.mocked(backend.getSaveStatus)
        .mockReturnValueOnce(
          new Promise<SaveStatus>((resolve) => {
            settleOpening = resolve;
          }),
        )
        .mockResolvedValueOnce(afterTheSwitch);
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();
        expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledTimes(1);

        await act(async () => {
          dispatchSourcesChanged();
          await Promise.resolve();
        });
        await flushAsync();
        await act(async () => {
          settleOpening(beforeTheSwitch);
          await Promise.resolve();
        });
        await flushAsync();

        const announced = announcements(listener);
        expect(announced.length).toBeGreaterThan(0);
        expect(announced.map((detail) => detail.save_status)).not.toContain(beforeTheSwitch);
        expect(announced[announced.length - 1]).toMatchObject({ save_status: afterTheSwitch, has_conflict: true });
        expect(getGameDetail(testAppId).saveStatus).toBe(afterTheSwitch);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });
  });

  // ------------------------------------------------------------------
  // E2. Playtime reconcile-on-view (#868) + reactive PLAYTIME display (#869)
  // ------------------------------------------------------------------

  describe("playtime reconcile-on-view (#868) and reactive display (#869)", () => {
    // formatPlaytime maps minutes 1:1 to "<n>m" so stale vs fresh totals are
    // distinguishable in the rendered text (the default mock collapses every
    // non-zero value to "1h 30m").
    function useDistinctPlaytimeFormatter(): void {
      vi.mocked(formatters.formatPlaytime).mockImplementation((m: number) => (m > 0 ? `${m}m` : "None"));
    }

    it("fires reconcilePlaytime on enter when connected, then pushes the total via updatePlaytimeDisplay", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 314,
        save_sync_enabled: false,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        total_seconds: 7200,
        session_count: 4,
        last_played: null,
        server_query_failed: false,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.reconcilePlaytime)).toHaveBeenCalledWith(314);
      // Reconciled total pushed to the overview write-chokepoint, updateLastPlayed=false.
      expect(vi.mocked(updatePlaytimeDisplay)).toHaveBeenCalledWith(testAppId, 7200, false);
    });

    it("is NOT gated on saveSyncEnabled — reconcile fires even when save-sync is OFF", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 271,
        save_sync_enabled: false, // save-sync OFF
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        total_seconds: 3600,
        session_count: 1,
        last_played: null,
        server_query_failed: false,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // getSaveStatus stays untouched (save-sync gate held) but reconcile still ran.
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.reconcilePlaytime)).toHaveBeenCalledWith(271);
      expect(vi.mocked(updatePlaytimeDisplay)).toHaveBeenCalledWith(testAppId, 3600, false);
    });

    it("reconciles even when offline — playtime is local, not gated on connectivity (#1345)", async () => {
      // Reconcile-on-view no longer sits behind the connection verdict: it runs
      // even when testConnection reports offline, because reconcile returns the
      // LOCAL total and that is what re-injects real playtime into a rebuilt or
      // rebound Steam overview instead of leaving it at "PLAYTIME None".
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 99,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        total_seconds: 600,
        session_count: 2,
        last_played: null,
        server_query_failed: true,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.reconcilePlaytime)).toHaveBeenCalledWith(99);
      // The local total re-injects even offline (updateLastPlayed=false).
      expect(vi.mocked(updatePlaytimeDisplay)).toHaveBeenCalledWith(testAppId, 600, false);
    });

    it("server_query_failed=true → still re-injects the LOCAL total (offline PLAYTIME fix #1345)", async () => {
      // The reconcile GET failed but its result carries the local row's total.
      // That total must still push to the overview so an offline page shows real
      // playtime; the server-derived last_played restore is skipped (no push of
      // cross-device data on a failed read).
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        total_seconds: 1800,
        session_count: 3,
        last_played: null,
        server_query_failed: true,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.reconcilePlaytime)).toHaveBeenCalledWith(42);
      expect(vi.mocked(updatePlaytimeDisplay)).toHaveBeenCalledWith(testAppId, 1800, false);
    });

    it("debugLog fires when reconcilePlaytime rejects (catch is non-vacuous)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 77,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.reconcilePlaytime).mockRejectedValue(new Error("boom"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("playtime reconcile error"));
      expect(vi.mocked(updatePlaytimeDisplay)).not.toHaveBeenCalled();
    });

    it("a resolved prune refusal never writes a playtime payload", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 78 });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: "Cleanup is active.",
      });

      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(vi.mocked(updatePlaytimeDisplay)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("playtime reconcile deferred"));
    });

    it("#869 — a romm_playtime_changed event refreshes PLAYTIME on the same mount (no remount)", async () => {
      useDistinctPlaytimeFormatter();
      // Mount with a stale local total of 10 minutes.
      stubAppStore({ [testAppId]: { minutes_playtime_forever: 10 } });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("10m"); // stale value visible

      // A later write (session end OR reconcile) raised the overview to 95 min
      // and fired the chokepoint signal. The section must re-read and refresh.
      stubAppStore({ [testAppId]: { minutes_playtime_forever: 95 } });
      act(() => {
        globalThis.dispatchEvent(new CustomEvent("romm_playtime_changed", { detail: { appId: testAppId } }));
      });
      expect(container.textContent).toContain("95m"); // fresh value, same mount
      expect(container.textContent).not.toContain("10m");
    });

    it("#869 — ignores romm_playtime_changed for a different appId", async () => {
      useDistinctPlaytimeFormatter();
      stubAppStore({ [testAppId]: { minutes_playtime_forever: 10 } });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("10m");

      // Event for a different app — overview lookup for testAppId still returns
      // 10 min; the mismatched-appId guard must no-op (no re-read, no change).
      act(() => {
        globalThis.dispatchEvent(new CustomEvent("romm_playtime_changed", { detail: { appId: testAppId + 9999 } }));
      });
      expect(container.textContent).toContain("10m");
    });

    it("#869 — reconcile result reaches the display end-to-end via the chokepoint signal", async () => {
      useDistinctPlaytimeFormatter();
      // Mount stale at 5 minutes.
      stubAppStore({ [testAppId]: { minutes_playtime_forever: 5 } });
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 868,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        total_seconds: 7200, // 120 min
        session_count: 4,
        last_played: null,
        server_query_failed: false,
      });
      // Simulate the real chokepoint: when the section pushes the reconciled
      // total, raise the overview and emit the signal the section listens for.
      vi.mocked(updatePlaytimeDisplay).mockImplementation((id: number, totalSeconds: number) => {
        stubAppStore({ [testAppId]: { minutes_playtime_forever: Math.floor(totalSeconds / 60) } });
        globalThis.dispatchEvent(new CustomEvent("romm_playtime_changed", { detail: { appId: id } }));
        return true;
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(updatePlaytimeDisplay)).toHaveBeenCalledWith(testAppId, 7200, false);
      expect(container.textContent).toContain("120m"); // reconciled total live, no remount
      expect(container.textContent).not.toContain("5m");
    });

    it("#869 — registers + removes the romm_playtime_changed listener across mount/unmount", async () => {
      const before = domListenerCount("romm_playtime_changed");
      const { unmount } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(domListenerCount("romm_playtime_changed")).toBe(before + 1);
      unmount();
      expect(domListenerCount("romm_playtime_changed")).toBe(before);
    });
  });

  // ------------------------------------------------------------------
  // E3. LAST PLAYED source (#1294) — the restored cross-device last_played
  //     from reconcile_playtime wins over Steam's device-local
  //     rt_last_time_played, which Steam synthesizes to "now" after a cutover.
  // ------------------------------------------------------------------

  describe("LAST PLAYED source (#1294)", () => {
    // The real resolveLastPlayed formats through the real formatLastPlayed, so
    // each value is told apart by what that formatter shows for it.
    const shown = (secs: number): string => realFormatters.formatLastPlayed(secs);

    function mountReconciled(lastPlayed: string | null, steamRt: number) {
      stubAppStore({ [testAppId]: { rt_last_time_played: steamRt, minutes_playtime_forever: 60 } });
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1294,
        save_sync_enabled: false,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      vi.mocked(backend.reconcilePlaytime).mockResolvedValue({
        total_seconds: 3600,
        session_count: 1,
        last_played: lastPlayed,
        server_query_failed: false,
      });
      return render(<RomMPlaySection appId={testAppId} />);
    }

    it("renders OUR restored last_played over Steam's rt_last_time_played", async () => {
      const iso = "2023-06-15T10:00:00.000Z";
      const ourSecs = Math.floor(Date.parse(iso) / 1000);
      const { container } = mountReconciled(iso, 1111111111);
      await flushAsync();
      expect(container.textContent).toContain("LAST PLAYED");
      expect(container.textContent).toContain(shown(ourSecs));
      expect(container.textContent).not.toContain(shown(1111111111));
    });

    it("falls back to Steam's rt_last_time_played when last_played is null (no regression)", async () => {
      const { container } = mountReconciled(null, 1111111111);
      await flushAsync();
      expect(container.textContent).toContain(shown(1111111111));
    });

    it("falls back safely to Steam's value when last_played is unparseable (no crash)", async () => {
      const { container } = mountReconciled("not-a-real-date", 1111111111);
      await flushAsync();
      // Unparseable restored value → Steam device-local value shown, no throw.
      expect(container.textContent).toContain(shown(1111111111));
    });

    it("keeps OUR restored last_played across a later romm_playtime_changed signal (onPlaytimeChanged branch)", async () => {
      const iso = "2023-06-15T10:00:00.000Z";
      const ourSecs = Math.floor(Date.parse(iso) / 1000);
      const { container } = mountReconciled(iso, 1111111111);
      await flushAsync();
      // Restored value adopted on reconcile.
      expect(container.textContent).toContain(shown(ourSecs));

      // A later playtime signal from a write that did not set Steam's
      // last-played time itself (a bulk write, not a session's end) comes with
      // Steam's device-local rt at a DIFFERENT value. The reactive handler must
      // keep the restored value — Steam's synthesized rt must NOT win.
      stubAppStore({ [testAppId]: { rt_last_time_played: 1222222222, minutes_playtime_forever: 120 } });
      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_playtime_changed", { detail: { appId: testAppId, lastPlayedWritten: false } }),
        );
      });
      expect(container.textContent).toContain(shown(ourSecs));
      expect(container.textContent).not.toContain(shown(1222222222));
    });
  });
  // ------------------------------------------------------------------
  // F. romm_data_changed DOM event handler
  // ------------------------------------------------------------------

  describe("romm_data_changed DOM event handler", () => {
    it("registers a listener on mount and removes it on unmount", async () => {
      const before = domListenerCount("romm_data_changed");
      const { unmount } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // Four listeners: the game-detail store's, opened by this section's
      // subscription, + the child VersionPicker's (it also refreshes on
      // version_switched, #1297) + the child DiscSelector's (it reads the bound
      // ROM's discs again on version_switched) + this section's own, which
      // announces the save verdict after an emulator source change. All are
      // removed on unmount.
      expect(domListenerCount("romm_data_changed")).toBe(before + 4);
      unmount();
      expect(domListenerCount("romm_data_changed")).toBe(before);
    });

    it("save_sync_settings: enabled=true with rom_id → calls getSaveStatus and updates display", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 55,
      });
      const fetchedSaveStatus = {
        rom_id: 55,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
        save_sync_display: { status: "synced" as const, label: "from-fetch", last_sync_check_at: null },
      };
      vi.mocked(backend.getSaveStatus).mockResolvedValue(fetchedSaveStatus);
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      vi.mocked(backend.getSaveStatus).mockClear();
      vi.mocked(playSectionUtils.applySaveSyncDisplay).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync_settings", save_sync_enabled: true },
          }),
        );
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledWith(55);
      // Assert exact arg shape: (saveStatus.save_sync_display, saveStatus).
      // Bare .toHaveBeenCalled() would pass even with the wrong arguments.
      expect(vi.mocked(playSectionUtils.applySaveSyncDisplay)).toHaveBeenCalledWith(
        expect.objectContaining({ status: "synced", label: "from-fetch" }),
        fetchedSaveStatus,
      );
    });

    it("save_sync_settings: prune-active status leaves the existing display untouched", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 55 });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(playSectionUtils.applySaveSyncDisplay).mockClear();
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: "Cleanup is active.",
      });

      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync_settings", save_sync_enabled: true },
          }),
        );
        await Promise.resolve();
        await Promise.resolve();
      });

      expect(backend.getSaveStatus).toHaveBeenCalledWith(55);
      expect(playSectionUtils.applySaveSyncDisplay).not.toHaveBeenCalled();
    });

    it("save_sync_settings: enabled=true with no rom_id → skips getSaveStatus", async () => {
      // cached.found=false → romIdRef stays null
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSaveStatus).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync_settings", save_sync_enabled: true },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
    });

    it("save_sync_settings: enabled=false → resets saveSync state (no fetch)", async () => {
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSaveStatus).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync_settings", save_sync_enabled: false },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
    });

    it("core_changed: reads core data from getPlatformCoreInfo (not BIOS) + BIOS level from getBiosStatus", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 60,
        platform_fs_slug: "snes",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      // Core data comes from the dedicated path (#923), keyed on the rom_id so
      // the active core reflects a per-game DB override (epic #945).
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(
        coreInfoFixture({
          active_core: "blastem.so",
          active_core_label: "BlastEm",
          platform_core_label: null,
          has_game_override: false,
          emulator_data_available: true,
          emulator_data_reason: null,
          emulator_data_system: null,
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: null,
          emulators: [
            {
              label: "Snes9x",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "snes9x.so",
              emulator: "snes9x.so",
              is_default: true,
              reason: null,
            },
            {
              label: "BlastEm",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "blastem.so",
              emulator: "blastem.so",
              is_default: false,
              reason: null,
            },
          ],
        }),
      );
      // BIOS level/label come from the (now core-free) BIOS status.
      vi.mocked(backend.getBiosStatus).mockResolvedValue({
        bios_status: {
          platform_slug: "snes",
          server_count: 0,
          local_count: 0,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "All BIOS present",
      });

      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "core_changed", platform_fs_slug: "snes" },
          }),
        );
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      // Keyed on rom_id (#945), not the event slug + filename.
      expect(vi.mocked(backend.getPlatformCoreInfo)).toHaveBeenCalledWith(60);
      expect(vi.mocked(backend.getBiosStatus)).toHaveBeenCalledWith(60);
    });

    it("core_changed: no-BIOS → needs-BIOS switch surfaces the missing-BIOS badge (#923)", async () => {
      // Mount with a cached detail that carries no BIOS answer, so the badge
      // starts hidden (biosNeeded=false).
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 60,
        platform_slug: "snes",
        platform_fs_slug: "snes",
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).not.toContain("BIOS");

      // Switch to a core whose BIOS is missing — getBiosStatus now returns a
      // populated bios_status + missing level. The badge must appear: biosNeeded
      // is re-derived from the refreshed status, not the (stale) mount value.
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(
        coreInfoFixture({
          active_core: "blastem.so",
          active_core_label: "BlastEm",
          platform_core_label: null,
          has_game_override: false,
          emulator_data_available: true,
          emulator_data_reason: null,
          emulator_data_system: null,
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: null,
          emulators: [
            {
              label: "Snes9x",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "snes9x.so",
              emulator: "snes9x.so",
              is_default: true,
              reason: null,
            },
            {
              label: "BlastEm",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "blastem.so",
              emulator: "blastem.so",
              is_default: false,
              reason: null,
            },
          ],
        }),
      );
      vi.mocked(backend.getBiosStatus).mockResolvedValue({
        bios_status: {
          platform_slug: "snes",
          server_count: 3,
          local_count: 0,
          all_downloaded: false,
        },
        bios_level: "missing",
        bios_label: "0/3",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "0/3",
        biosRequiredMissing: true,
      });

      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "core_changed", platform_fs_slug: "snes" },
          }),
        );
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(container.textContent).toContain("BIOS");
      expect(container.textContent).toContain("0/3");
    });

    it("core_changed: an unanswerable platform does NOT surface a play-section BIOS row (#1520)", async () => {
      // A platform with server firmware no installed emulator could answer for
      // reports bios_level "unknown", and nothing there is known to be required.
      // The badge asks one question — is a file the active core requires absent —
      // so this state cannot raise it, and it is not suppressed by a special
      // case for the level either. It lives in the BIOS tab.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 61,
        platform_slug: "psvita",
        platform_fs_slug: "psvita",
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).not.toContain("BIOS");

      vi.mocked(backend.getBiosStatus).mockResolvedValue({
        bios_status: {
          platform_slug: "psvita",
          server_count: 2,
          local_count: 0,
          all_downloaded: false,
        },
        bios_level: "unknown",
        bios_label: "Unknown",
      });
      // biosNeeded is true (server firmware exists) and the level is renderable;
      // only the required-file question keeps the row away. If the gate
      // regressed to keying off the verdict, "Unknown" would render.
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "Unknown",
        biosRequiredMissing: false,
      });

      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "core_changed", platform_fs_slug: "psvita" },
          }),
        );
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(container.textContent).not.toContain("Not managed");
      expect(container.textContent).not.toContain("BIOS");
    });

    it("core_changed: skips when no romId", async () => {
      // cached.found=false → no romId
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getBiosStatus).mockClear();
      vi.mocked(backend.getPlatformCoreInfo).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "core_changed", platform_fs_slug: "snes" },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getBiosStatus)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.getPlatformCoreInfo)).not.toHaveBeenCalled();
    });

    it("save_sync: matching rom_id → fetches save status (when detail.save_status not provided)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 33,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: 33,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
      });
      vi.mocked(backend.getSaveStatus).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync", rom_id: 33 },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledWith(33);
    });

    it("save_sync: mismatching rom_id → early return", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 33,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSaveStatus).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync", rom_id: 999 },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
    });

    // #975 — the cross-game bleed. While the cached detail is still in flight
    // this section has no rom_id of its own; a save_sync for ANOTHER game used
    // to be adopted anyway and its status shown here.
    it("save_sync: a foreign rom_id arriving before the detail resolves leaves the display untouched", async () => {
      // Hold the cached-detail read open so the identity stays unresolved.
      vi.mocked(cachedStore.getCachedGameDetail).mockReturnValue(new Promise(() => {}));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      const foreignSaveStatus = {
        rom_id: 999,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
        save_sync_display: { status: "none" as const, label: "foreign-label", last_sync_check_at: null },
      };
      vi.mocked(backend.getSaveStatus).mockResolvedValue(foreignSaveStatus);

      await act(async () => {
        globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: { type: "save_sync", rom_id: 999 } }));
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync", rom_id: 999, save_status: foreignSaveStatus },
          }),
        );
        await Promise.resolve();
      });
      await flushAsync();

      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
    });

    it("save_sync: uses detail.save_status when present (no fetch)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 33,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSaveStatus).mockClear();
      vi.mocked(playSectionUtils.applySaveSyncDisplay).mockClear();
      const inlineSaveStatus = {
        rom_id: 33,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
        save_sync_display: { status: "synced" as const, label: "inline-label", last_sync_check_at: null },
      };
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: {
              type: "save_sync",
              rom_id: 33,
              save_status: inlineSaveStatus,
            },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
      // applySaveSyncDisplay receives the inline save_status — not a fetched one.
      // Catches a wiring regression that would route through getSaveStatus instead.
      expect(vi.mocked(playSectionUtils.applySaveSyncDisplay)).toHaveBeenCalledWith(
        expect.objectContaining({ status: "synced", label: "inline-label" }),
        inlineSaveStatus,
      );
    });

    it("unknown detail.type → no-op (no fetch, no throw)", async () => {
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSaveStatus).mockClear();
      vi.mocked(backend.getBiosStatus).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "definitely_not_a_real_event" },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.getBiosStatus)).not.toHaveBeenCalled();
    });

    it("dispatch handler throw → onDataChanged outer try/catch fires debugLog", async () => {
      // Drive the outer try/catch in onDataChanged by routing through the
      // core_changed branch (no inline .catch on getPlatformCoreInfo) and making
      // getPlatformCoreInfo reject. The throw escapes handleCoreChange,
      // propagates to onDataChanged's catch, and surfaces via debugLog. The
      // sibling BIOS read has its own catch (#1693), so it cannot drive this.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 33,
        platform_fs_slug: "snes",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getPlatformCoreInfo).mockRejectedValue(new Error("handler-boom"));
      vi.mocked(backend.debugLog).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "core_changed", platform_fs_slug: "snes" },
          }),
        );
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("onDataChanged error"));
    });

    it("save_sync rom_id absent and no romIdRef → early return", async () => {
      // cached.found=false → romIdRef remains null AND detail.rom_id absent → early return
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSaveStatus).mockClear();
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", {
            detail: { type: "save_sync" },
          }),
        );
        await Promise.resolve();
      });
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
    });
  });

  // ------------------------------------------------------------------
  // G. handleRefreshArtwork (covered partly above; rest of paths below)
  // ------------------------------------------------------------------

  describe("handleRefreshArtwork branches", () => {
    it("toasts 'ROM info not loaded yet' when romId is null", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: false,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "ROM info not loaded yet" }),
      );
      // No backend call when romId is null
      expect(vi.mocked(backend.refreshCoverArtwork)).not.toHaveBeenCalled();
    });

    it("calls refreshCoverArtwork BEFORE getSgdbResolution and dispatches 'cover_refreshed' on success", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 77,
      });
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: true,
        message: "Cover refreshed",
        cover_path: "/grid/999p.png",
      });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: false,
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "no_api_key" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(backend.refreshCoverArtwork).mockClear();
      vi.mocked(backend.getSgdbResolution).mockClear();

      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await items[0]!.props.onClick?.();
        });

        // refreshCoverArtwork called once with the rom_id
        expect(vi.mocked(backend.refreshCoverArtwork)).toHaveBeenCalledWith(77);

        // Order: refreshCoverArtwork before getSgdbResolution
        const refreshOrder = vi.mocked(backend.refreshCoverArtwork).mock.invocationCallOrder[0]!;
        const resolutionOrder = vi.mocked(backend.getSgdbResolution).mock.invocationCallOrder[0]!;
        expect(refreshOrder).toBeLessThan(resolutionOrder);

        // cover_refreshed event dispatched with the rom_id
        const ev = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .find((e) => e.detail?.type === "cover_refreshed");
        expect(ev?.detail).toEqual({ type: "cover_refreshed", rom_id: 77 });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("on refreshCoverArtwork {success: false}, logs and STILL runs the SGDB resolution step", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 77,
      });
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "not_synced",
        message: "ROM is not synced to Steam",
      });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: false,
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(backend.getSgdbResolution).mockClear();
      vi.mocked(backend.debugLog).mockClear();
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await items[0]!.props.onClick?.();
        });
        // SGDB resolution step still runs (graceful fall-through)
        expect(vi.mocked(backend.getSgdbResolution)).toHaveBeenCalledWith(77);
        // debugLog surfaced the failure reason + message
        expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("not_synced"));
        // No cover_refreshed event on failure
        const ev = listener.mock.calls
          .map((c) => c[0] as CustomEvent)
          .find((e) => e.detail?.type === "cover_refreshed");
        expect(ev).toBeUndefined();
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("on refreshCoverArtwork rejection, debugLogs the rejection and continues to the SGDB resolution step", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 77,
      });
      vi.mocked(backend.refreshCoverArtwork).mockRejectedValue(new Error("network down"));
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: false,
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(backend.getSgdbResolution).mockClear();
      vi.mocked(backend.debugLog).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      // Non-vacuous catch assertion: debugLog observed the rejection.
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("refreshCoverArtwork rejected"));
      // SGDB resolution step still runs
      expect(vi.mocked(backend.getSgdbResolution)).toHaveBeenCalledWith(77);
    });

    it("toasts 'Failed to refresh artwork' when applyArtwork's SetCustomArtworkForApp throws (resolved decision)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 77,
      });
      // Mount auto-apply with all-null base64 (no SteamClient calls), then
      // the manual refresh resolves and re-runs applyArtwork which throws.
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: null,
        no_api_key: false,
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      // Now SGDB returns base64 and SteamClient throws on apply.
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        base64: "AA==",
        no_api_key: false,
      });
      vi.stubGlobal("SteamClient", {
        Apps: {
          SetCustomArtworkForApp: vi.fn().mockRejectedValue(new Error("io")),
          OpenAppSettingsDialog: vi.fn(),
        },
      });
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to refresh artwork" }),
      );
    });
  });

  // ------------------------------------------------------------------
  // H. handleRefreshMetadata
  // ------------------------------------------------------------------

  describe("handleRefreshMetadata", () => {
    it("happy path: getRomMetadata + 'Metadata refreshed' toast + dispatches metadata event", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
      });
      vi.mocked(backend.getRomMetadata).mockResolvedValue({} as never);
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await items[1]!.props.onClick?.();
        });
        expect(vi.mocked(backend.getRomMetadata)).toHaveBeenCalledWith(42);
        expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Metadata refreshed" }));
        const ev = listener.mock.calls.map((c) => c[0] as CustomEvent).find((e) => e.detail.type === "metadata");
        expect(ev?.detail).toEqual({ type: "metadata", rom_id: 42 });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("rejection: toasts 'Failed to refresh metadata'", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
      });
      vi.mocked(backend.getRomMetadata).mockRejectedValue(new Error("net"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[1]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to refresh metadata" }),
      );
    });
  });

  // ------------------------------------------------------------------
  // I. handleSyncSaves
  // ------------------------------------------------------------------

  describe("handleSyncSaves", () => {
    async function setupSavesAction(romId = 42) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: romId,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return openRomMMenuAndGetItems(testAppId);
    }

    it("success upload-only → directional 'Saves uploaded to RomM' via the shared helper", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "ok",
        synced: 2,
        uploaded: 2,
        downloaded: 0,
        conflicts: [],
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Saves uploaded to RomM" }),
      );
    });

    it("success download-only → directional 'Saves downloaded from RomM'", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "",
        synced: 3,
        uploaded: 0,
        downloaded: 3,
        conflicts: [],
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Saves downloaded from RomM" }),
      );
    });

    it("success both directions → directional 'Saves synced with RomM (1 up, 2 down)'", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "",
        synced: 3,
        uploaded: 1,
        downloaded: 2,
        conflicts: [],
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Saves synced with RomM (1 up, 2 down)" }),
      );
    });

    it("success with nothing moved and no conflicts → 'Saves already up to date' acknowledgement (manual surface, #1486)", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "",
        synced: 0,
        uploaded: 0,
        downloaded: 0,
        conflicts: [],
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      // Exactly the up-to-date acknowledgement — no directional toast alongside it.
      const bodies = vi.mocked(toaster.toast).mock.calls.map((c) => c[0].body);
      expect(bodies).toEqual(["Saves already up to date"]);
    });

    // Conflicts pending → the "up to date" acknowledgement is gated off (it would
    // contradict them); only the conflict toast fires (#1486).
    it("success with conflicts but nothing moved → conflict toast only (signal preserved)", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "",
        synced: 0,
        uploaded: 0,
        downloaded: 0,
        conflicts: [{ filename: "x" } as never, { filename: "y" } as never],
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      const bodies = vi.mocked(toaster.toast).mock.calls.map((c) => c[0].body);
      expect(bodies).toEqual(["2 conflict(s) need resolution"]);
    });

    it("success with transfers + conflicts → directional toast plus additive conflict toast", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "",
        synced: 3,
        uploaded: 3,
        downloaded: 0,
        conflicts: [{ filename: "x" } as never, { filename: "y" } as never],
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      const bodies = vi.mocked(toaster.toast).mock.calls.map((c) => c[0].body);
      expect(bodies).toContain("Saves uploaded to RomM");
      expect(bodies).toContain("2 conflict(s) need resolution");
    });

    it("success with a conflict → the save display shows the conflict, not 'Just now'", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: true,
        message: "",
        synced: 1,
        uploaded: 1,
        downloaded: 0,
        conflicts: [makeConflict()],
      });
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      await flushAsync();

      // The label resolver is stubbed in this file, so the label is pinned by what it was handed.
      expect(getGameDetail(testAppId).saveSyncStatus).toBe("conflict");
      expect(playSectionUtils.resolveSaveSyncLabel).toHaveBeenLastCalledWith({
        status: "conflict",
        label: "Conflict",
        last_sync_check_at: null,
      });
    });

    it("failure → surfaces result.message", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: false,
        message: "Server refused",
        synced: 0,
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Server refused" }));
    });

    it("failure with empty message → falls back to 'Save sync failed'", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockResolvedValue({
        success: false,
        message: "",
        synced: 0,
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Save sync failed" }));
    });

    it("throw → toasts 'Save sync failed'", async () => {
      const items = await setupSavesAction();
      vi.mocked(backend.syncRomSaves).mockRejectedValue(new Error("crash"));
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[2]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Save sync failed" }));
    });

    // The display write lands after the sync's await, so a version switch
    // arriving in that window would record "Just now" on the ROM the page moved
    // TO — a display it never earned (#1673).
    it("a version switch landing before the sync answers leaves the switched-to rom's display alone", async () => {
      const items = await setupSavesAction();
      let settleSync: (result: Awaited<ReturnType<typeof backend.syncRomSaves>>) => void = () => {};
      vi.mocked(backend.syncRomSaves).mockReturnValue(
        new Promise((resolve) => {
          settleSync = resolve;
        }),
      );
      act(() => {
        items[2]!.props.onClick?.();
      });

      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 43 });
      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", { detail: { type: "version_switched", app_id: testAppId, rom_id: 43 } }),
        );
        await Promise.resolve();
      });
      await flushAsync();
      expect(getGameDetail(testAppId).romId).toBe(43);

      settleSync({ success: true, message: "", synced: 1, uploaded: 1, downloaded: 0, conflicts: [] });
      await flushAsync();

      expect(getGameDetail(testAppId)).toMatchObject({ saveSyncStatus: null, saveSyncLabel: "" });
    });
  });

  // ------------------------------------------------------------------
  // J. BIOS — the BIOS tab's own buttons, not the gear
  // ------------------------------------------------------------------

  describe("the gear's BIOS entry", () => {
    it("offers no Download BIOS", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        platform_slug: "ps1",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      expect(items.map((item) => item.props.children)).not.toContain("Download BIOS");
      expect(items.length).toBeGreaterThan(0);
    });
  });

  // ------------------------------------------------------------------
  // K. handleUninstall (separator is at index 3, so uninstall is at index 5)
  // ------------------------------------------------------------------

  describe("handleUninstall", () => {
    // The menu item detaches handleUninstall, so onClick resolves long before the
    // handler's finally-block setActionPending and before the romm_rom_uninstalled
    // listener's loadCached re-run. Await this INSIDE the caller's act(...): a
    // second, separate act would leave a microtask gap between the two for those
    // updates to escape through.
    const settleDetachedUninstall = () => new Promise((r) => setTimeout(r, 0));

    async function setupUninstallAction(romName = "Some ROM") {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        rom_name: romName,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return openRomMMenuAndGetItems(testAppId);
    }

    it("happy path: dispatches romm_rom_uninstalled + toast", async () => {
      const items = await setupUninstallAction("Mario");
      vi.mocked(backend.removeRom).mockResolvedValue({ success: true, message: "removed" });
      vi.mocked(setLaunchOptionsConfirmed).mockClear();
      vi.mocked(toaster.toast).mockClear();
      const listener = vi.fn();
      globalThis.addEventListener("romm_rom_uninstalled", listener);
      try {
        await act(async () => {
          // The last MenuItem: the order is [refresh-artwork, refresh-metadata,
          // sync-saves, separator, delete-saves, uninstall], and with the
          // separator filtered out uninstall is at index 4.
          const uninstall = items[items.length - 1]!;
          await uninstall.props.onClick?.();
          await settleDetachedUninstall();
        });
        expect(vi.mocked(backend.removeRom)).toHaveBeenCalledWith(42);
        // The kept shortcut carries its appId, installed or not.
        expect(setLaunchOptionsConfirmed).not.toHaveBeenCalled();
        const ev = listener.mock.calls[0]?.[0] as CustomEvent;
        expect(ev.detail).toEqual({ rom_id: 42 });
        expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Mario uninstalled" }));
      } finally {
        globalThis.removeEventListener("romm_rom_uninstalled", listener);
      }
    });

    it("uses 'ROM' as fallback display name when rom_name empty", async () => {
      const items = await setupUninstallAction("");
      vi.mocked(backend.removeRom).mockResolvedValue({
        success: true,
        message: "ok",
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[items.length - 1]!.props.onClick?.();
        await settleDetachedUninstall();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "ROM uninstalled" }));
    });

    it("failure → surfaces result.message", async () => {
      const items = await setupUninstallAction();
      vi.mocked(backend.removeRom).mockResolvedValue({
        success: false,
        message: "locked",
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[items.length - 1]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "locked" }));
    });

    it("failure with empty message → falls back to 'Uninstall failed'", async () => {
      const items = await setupUninstallAction();
      vi.mocked(backend.removeRom).mockResolvedValue({
        success: false,
        message: "",
      });
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[items.length - 1]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Uninstall failed" }));
    });

    it("throw → toasts 'Uninstall failed'", async () => {
      const items = await setupUninstallAction();
      vi.mocked(backend.removeRom).mockRejectedValue(new Error("io"));
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[items.length - 1]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Uninstall failed" }));
    });

    interface Removal {
      resolve: (result: backend.BackendResult) => void;
      reject: (error: unknown) => void;
    }

    /**
     * Press Uninstall, then leave the game page while the removal is in flight;
     * the returned function answers the removal with *settle*.
     */
    async function uninstallThenLeave(): Promise<(settle: (removal: Removal) => void) => Promise<void>> {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        rom_name: "Mario",
      });
      const view = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);

      let removal!: Removal;
      vi.mocked(backend.removeRom).mockReturnValue(
        new Promise((resolve, reject) => {
          removal = { resolve, reject };
        }),
      );
      // The click's synchronous state update belongs inside act; the returned
      // promise stays pending until the removal is answered.
      let uninstall: unknown;
      await act(async () => {
        uninstall = items[items.length - 1]!.props.onClick?.();
      });
      await flushAsync();

      view.unmount();
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.debugLog).mockClear();
      return async (settle) => {
        await act(async () => {
          settle(removal);
          await uninstall;
          for (let i = 0; i < 6; i++) await Promise.resolve();
        });
      };
    }

    it("a removal that lands after the page was left → no toast, debug-logged instead (non-vacuous catch)", async () => {
      const answer = await uninstallThenLeave();

      await answer((removal) => removal.resolve({ success: true, message: "", prune_lease_token: "uninstall-lease" }));

      expect(vi.mocked(toaster.toast)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(
        expect.stringContaining("handleUninstall: continuation was cancelled"),
      );
    });

    it("a removal that fails after the page was left → toasts 'Uninstall failed'", async () => {
      const answer = await uninstallThenLeave();

      await answer((removal) => removal.reject(new Error("connection_lost")));

      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Uninstall failed" }));
      expect(vi.mocked(backend.debugLog)).not.toHaveBeenCalledWith(
        expect.stringContaining("continuation was cancelled"),
      );
    });
  });

  // ------------------------------------------------------------------
  // L. handleDeleteSaves — opens ConfirmModal
  // ------------------------------------------------------------------

  describe("handleDeleteSaves", () => {
    async function openDeleteSavesModal() {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      // delete-saves: items.length - 2 (uninstall is last; delete-saves is
      // the one before).
      const deleteSaves = items[items.length - 2]!;
      act(() => {
        deleteSaves.props.onClick?.();
      });
      return lastShowModalProps<{
        strTitle?: string;
        strDescription?: string;
        onOK?: () => Promise<void>;
      }>();
    }

    it("opens a ConfirmModal with the right copy", async () => {
      const props = await openDeleteSavesModal();
      expect(props?.strTitle).toBe("Delete Local Saves");
      expect(props?.strDescription).toContain("local save files");
    });

    it("OK happy path: deleteLocalSaves + dispatches save_sync + setInfo + toast", async () => {
      vi.mocked(backend.deleteLocalSaves).mockResolvedValue({
        success: true,
        deleted_count: 4,
        message: "Deleted 4",
      });
      const props = await openDeleteSavesModal();
      vi.mocked(toaster.toast).mockClear();
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await props?.onOK?.();
        });
        expect(vi.mocked(backend.deleteLocalSaves)).toHaveBeenCalledWith(42);
        expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Deleted 4" }));
        expect(getGameDetail(testAppId).saveSyncStatus).toBe("none");
        const ev = listener.mock.calls.map((c) => c[0] as CustomEvent).find((e) => e.detail.type === "save_sync");
        expect(ev?.detail).toEqual({ type: "save_sync", rom_id: 42 });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("OK failure → toasts result.message", async () => {
      vi.mocked(backend.deleteLocalSaves).mockResolvedValue({
        success: false,
        deleted_count: 0,
        message: "perm denied",
      });
      const props = await openDeleteSavesModal();
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await props?.onOK?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "perm denied" }));
    });

    it("OK failure with empty message → 'Failed to delete saves'", async () => {
      vi.mocked(backend.deleteLocalSaves).mockResolvedValue({
        success: false,
        deleted_count: 0,
        message: "",
      });
      const props = await openDeleteSavesModal();
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await props?.onOK?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to delete saves" }),
      );
    });

    it("OK throw → 'Failed to delete saves'", async () => {
      vi.mocked(backend.deleteLocalSaves).mockRejectedValue(new Error("io"));
      const props = await openDeleteSavesModal();
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await props?.onOK?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to delete saves" }),
      );
    });
  });

  // ------------------------------------------------------------------
  // M. handleChangeGameCore (via Core context menu)
  // ------------------------------------------------------------------

  describe("handleChangeGameCore", () => {
    async function setupCoreAction() {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        platform_slug: "snes",
        platform_fs_slug: "snes",
        rom_file: "mario.sfc",
        bios_status: {
          platform_slug: "snes",
          server_count: 0,
          local_count: 0,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "OK",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "OK",
        biosRequiredMissing: false,
      });
      // Core data is sourced from the dedicated get_platform_core_info path (#923),
      // which feeds extractCoreInfo. The core button gates on availableCores > 1.
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(
        coreInfoFixture({
          active_core: "snes9x.so",
          active_core_label: "Snes9x",
          platform_core_label: null,
          has_game_override: false,
          emulator_data_available: true,
          emulator_data_reason: null,
          emulator_data_system: null,
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: null,
          emulators: [
            {
              label: "Snes9x",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "snes9x.so",
              emulator: "snes9x.so",
              is_default: true,
              reason: null,
            },
            {
              label: "BlastEm",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "blastem.so",
              emulator: "blastem.so",
              is_default: false,
              reason: null,
            },
          ],
        }),
      );
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "Snes9x",
        activeCoreIsDefault: true,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: null,
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
    }

    // Core menu after the #211 reset-item re-introduction: [compat(disabled),
    // Use System Override, Snes9x (default), BlastEm] — the two separators are
    // filtered out by isMenuItem. Every core (including the default) now PINS;
    // the dedicated "Use System Override" item at index 1 is the clear path.
    const BLASTEM_IDX = 3;

    it("happy path: setGameCore(rom_id, label) → toasts, invalidates + dispatches core_changed, writes nothing to the shortcut", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockResolvedValue({ success: true });
      vi.mocked(backend.getBiosStatus).mockResolvedValue({
        bios_status: null,
        bios_level: null,
        bios_label: null,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.getPlatformCoreInfo).mockClear();
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await coreItems[BLASTEM_IDX]!.props.onClick?.();
        });
        // Keyed by rom_id + label (#945) — no platform_slug/romPath args.
        expect(vi.mocked(backend.setGameCore)).toHaveBeenCalledWith(42, "BlastEm");
        // The shortcut carries its appId; the next start asks with the pin.
        expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
        // Core display refreshed via the dedicated rom_id path (#923/#945).
        expect(vi.mocked(backend.getPlatformCoreInfo)).toHaveBeenCalledWith(42);
        expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Core set to BlastEm" }));
        expect(vi.mocked(cachedStore.invalidateCachedGameDetail)).toHaveBeenCalledWith(testAppId);
        const ev = listener.mock.calls.map((c) => c[0] as CustomEvent).find((e) => e.detail.type === "core_changed");
        expect(ev?.detail).toMatchObject({
          type: "core_changed",
          platform_fs_slug: "snes",
        });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    async function coreChangedFor(platformFsSlug: string | null): Promise<unknown> {
      await setupCoreAction();
      const cached = await cachedStore.getCachedGameDetail(testAppId);
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ ...cached, platform_fs_slug: platformFsSlug });
      vi.mocked(backend.setGameCore).mockResolvedValue({ success: true });
      vi.mocked(backend.getBiosStatus).mockResolvedValue({ bios_status: null, bios_level: null, bios_label: null });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await coreItems[BLASTEM_IDX]!.props.onClick?.();
        });
        return listener.mock.calls.map((c) => (c[0] as CustomEvent).detail).filter((d) => d.type === "core_changed");
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    }

    it("names the platform's folder, not its slug, in the core change it announces (#2452 D16)", async () => {
      expect(await coreChangedFor("snes-hacks")).toEqual([{ type: "core_changed", platform_fs_slug: "snes-hacks" }]);
    });

    it("announces a core change of a game RomM gives no folder as null, not as an empty folder", async () => {
      expect(await coreChangedFor(null)).toEqual([{ type: "core_changed", platform_fs_slug: null }]);
    });

    // Setting a core writes nothing to Steam: the next start asks with the new
    // entry (#2221 D10). The backend persists the pin and the toast names it.
    it("uninstalled/unbound: success without launch_options/app_id → success toast, no confirm-set", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockResolvedValue({ success: true });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[BLASTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Core set to BlastEm" }));
    });

    it("stores the chosen entry's label, two labels that run one command being two entries, and names it in its toast", async () => {
      await setupCoreAction();
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "Snes9x",
        activeCoreIsDefault: true,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          libretroEmu("snes9x", "Snes9x", true),
          libretroEmu("blastem", "BlastEm"),
          libretroEmu("blastem", "BlastEm Next"),
        ],
        platformCoreLabel: null,
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      vi.mocked(backend.setGameCore).mockResolvedValue({ success: true });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[BLASTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(backend.setGameCore)).toHaveBeenCalledWith(expect.anything(), "BlastEm");
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Core set to BlastEm" }));
    });

    it("core_unavailable: {success:false} → toasts result.message", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockResolvedValue({
        success: false,
        reason: "core_unavailable",
        message: "Core BlastEm not available for snes",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[BLASTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Core BlastEm not available for snes" }),
      );
    });

    it("setGameCore failure with empty message → 'Failed to set core'", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockResolvedValue({
        success: false,
        reason: "core_unavailable",
        message: "",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[BLASTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Failed to set core" }));
    });

    it("setGameCore throw → 'Failed to set core'", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockRejectedValue(new Error("boom"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[BLASTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Failed to set core" }));
    });

    // Regression guard (#945): a successful set with a valid rom_id must NOT
    // silently no-op — it must reach the confirm + success toast.
    it("does NOT silently no-op: a valid rom_id drives the pin + success toast", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockResolvedValue({ success: true });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[BLASTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(backend.setGameCore)).toHaveBeenCalledWith(42, "BlastEm");
      expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Core set to BlastEm" }));
    });

    it("missing romId or platformSlug → no-op", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        platform_slug: "",
        rom_file: "",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // Can't open the core menu because availableCores is empty → core button doesn't render.
      // Verify setGameCore is never called via direct dispatch.
      expect(vi.mocked(backend.setGameCore)).not.toHaveBeenCalled();
    });
  });

  // ------------------------------------------------------------------
  // M2. handleResetGameCore — triggered by the dedicated "Use System Override"
  // item. Picking a core (incl. the default) PINS it; the reset item is the
  // only clear path (#211).
  // ------------------------------------------------------------------

  describe("handleResetGameCore (Use System Override item)", () => {
    async function setupCoreAction() {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        platform_slug: "snes",
        platform_fs_slug: "snes",
        rom_file: "mario.sfc",
        bios_status: {
          platform_slug: "snes",
          server_count: 0,
          local_count: 0,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "OK",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "OK",
        biosRequiredMissing: false,
      });
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(
        coreInfoFixture({
          active_core: "blastem.so",
          active_core_label: "BlastEm",
          platform_core_label: null,
          has_game_override: true,
          emulator_data_available: true,
          emulator_data_reason: null,
          emulator_data_system: null,
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: null,
          emulators: [
            {
              label: "Snes9x",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "snes9x.so",
              emulator: "snes9x.so",
              is_default: true,
              reason: null,
            },
            {
              label: "BlastEm",
              declared_index: null,
              chosen_in_frontend: false,
              kind: "core",
              core_so: "blastem.so",
              emulator: "blastem.so",
              is_default: false,
              reason: null,
            },
          ],
        }),
      );
      // A per-game core (BlastEm) is pinned (hasGameOverride=true), so the
      // "Use System Override" item carries no ✓ but still clears the pin.
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "BlastEm",
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: null,
        hasGameOverride: true,
        emulatorStart: null,
        vanishedPick: null,
      });
    }

    // Menu (#211): [compat(disabled), Use System Override, Snes9x (default),
    // BlastEm] — separators filtered out by isMenuItem.
    const FOLLOW_SYSTEM_IDX = 1;
    const DEFAULT_CORE_IDX = 2;

    it("the Use System Override item calls clearGameCore(rom_id) + toasts 'Now following the system core'", async () => {
      await setupCoreAction();
      vi.mocked(backend.clearGameCore).mockResolvedValue({ success: true });
      vi.mocked(backend.getBiosStatus).mockResolvedValue({
        bios_status: null,
        bios_level: null,
        bios_label: null,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      // The reset item is the dedicated clear path. A per-game core is pinned
      // (hasGameOverride=true), so the item carries NO ✓; the fallback label is
      // the shipped default (Snes9x) since no per-platform override is set.
      expect(coreItems[FOLLOW_SYSTEM_IDX]!.props.children).toBe("Use System Override (Snes9x)");
      vi.mocked(toaster.toast).mockClear();
      vi.mocked(backend.getPlatformCoreInfo).mockClear();
      const listener = vi.fn();
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        await act(async () => {
          await coreItems[FOLLOW_SYSTEM_IDX]!.props.onClick?.();
        });
        expect(vi.mocked(backend.clearGameCore)).toHaveBeenCalledWith(42);
        // The reset item must NOT pin a core.
        expect(vi.mocked(backend.setGameCore)).not.toHaveBeenCalled();
        expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
        expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
          expect.objectContaining({ body: "Now following the system core" }),
        );
        expect(vi.mocked(backend.getPlatformCoreInfo)).toHaveBeenCalledWith(42);
        expect(vi.mocked(cachedStore.invalidateCachedGameDetail)).toHaveBeenCalledWith(testAppId);
        const ev = listener.mock.calls.map((c) => c[0] as CustomEvent).find((e) => e.detail.type === "core_changed");
        expect(ev?.detail).toMatchObject({ type: "core_changed", platform_fs_slug: "snes" });
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("picking the default-marked core PINS it via setGameCore (no longer clears) (#211)", async () => {
      await setupCoreAction();
      vi.mocked(backend.setGameCore).mockResolvedValue({
        success: true,
      });
      vi.mocked(backend.getBiosStatus).mockResolvedValue({
        bios_status: null,
        bios_level: null,
        bios_label: null,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      expect(coreItems[DEFAULT_CORE_IDX]!.props.children).toBe("Snes9x (default)");
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[DEFAULT_CORE_IDX]!.props.onClick?.();
      });
      // The default core now PINS via setGameCore — the clear path is the
      // dedicated reset item only.
      expect(vi.mocked(backend.setGameCore)).toHaveBeenCalledWith(42, "Snes9x");
      expect(vi.mocked(backend.clearGameCore)).not.toHaveBeenCalled();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Core set to Snes9x" }));
    });

    it("reset-item uninstalled/unbound: success without launch_options/app_id → success toast, no confirm-set", async () => {
      await setupCoreAction();
      vi.mocked(backend.clearGameCore).mockResolvedValue({ success: true });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[FOLLOW_SYSTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Now following the system core" }),
      );
    });

    it("reset-item {success:false} → toasts result.message", async () => {
      await setupCoreAction();
      vi.mocked(backend.clearGameCore).mockResolvedValue({
        success: false,
        reason: "not_found",
        message: "clear failed",
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[FOLLOW_SYSTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "clear failed" }));
    });

    it("reset-item throw → 'Failed to reset core'", async () => {
      await setupCoreAction();
      vi.mocked(backend.clearGameCore).mockRejectedValue(new Error("boom"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const coreItems = await openCoreMenuAndGetItems(testAppId);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await coreItems[FOLLOW_SYSTEM_IDX]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: "Failed to reset core" }));
    });
  });

  // ------------------------------------------------------------------
  // N. Context menus structure (RomM / Core / Steam)
  // ------------------------------------------------------------------

  describe("a download whose file is missing (#2242)", () => {
    const MISSING = "/run/media/deck/SD/retrodeck/roms/psx/FF7";
    const twoEmulators = (): ReturnType<typeof playSectionUtils.extractCoreInfo> => ({
      activeCoreLabel: "Snes9x",
      activeCoreIsDefault: true,
      emulatorDataAvailable: true,
      emulatorDataReason: null,
      emulatorDataSystem: null,
      emulatorSource: { kind: "retrodeck", starts_games: true },
      emulatorPlatformSystem: null,
      emulators: [
        {
          label: "Snes9x",
          declared_index: null,
          chosen_in_frontend: false,
          kind: "core",
          core_so: "snes9x.so",
          emulator: "snes9x.so",
          is_default: true,
          reason: null,
        },
        {
          label: "BlastEm",
          declared_index: null,
          chosen_in_frontend: false,
          kind: "core",
          core_so: "blastem.so",
          emulator: "blastem.so",
          is_default: false,
          reason: null,
        },
      ],
      platformCoreLabel: null,
      hasGameOverride: false,
      emulatorStart: null,
      vanishedPick: null,
    });

    const renderWith = async (fileMissingAt: string | null) => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        installed: true,
        platform_slug: "snes",
        file_missing_at: fileMissingAt,
      });
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue(twoEmulators());
      vi.mocked(backend.getDiscSelection).mockReset();
      vi.mocked(backend.getDiscSelection).mockResolvedValue({
        multi_disc: true,
        discs: [
          { filename: "ff7 (Disc 1).cue", label: "Disc 1", index: 1 },
          { filename: "ff7 (Disc 2).cue", label: "Disc 2", index: 2 },
        ],
        selected: null,
        default: { kind: "m3u", label: "All discs (m3u)", filename: "ff7.m3u" },
      });
      const utils = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return utils;
    };

    const labels = (items: MenuItemElement[]) => items.map((item) => item.props.children);
    // This file's DialogButton stub keeps only `title`, and the disc picker's
    // trigger is the one button in the row without one (the play button is
    // stubbed, every gear and the version picker carry a title).
    const discPickers = (container: HTMLElement) =>
      [...container.querySelectorAll("button")].filter((button) => !button.title);

    it("offers no Uninstall, no emulator picker and no disc picker while the file is missing", async () => {
      const { container } = await renderWith(MISSING);

      expect(labels(await openRomMMenuAndGetItems(testAppId))).not.toContain("Uninstall");
      expect(container.querySelector('button[title="Emulator Core"]')).toBeNull();
      expect(discPickers(container)).toHaveLength(0);
    });

    it("offers all three while the file is there", async () => {
      const { container } = await renderWith(null);

      expect(labels(await openRomMMenuAndGetItems(testAppId))).toContain("Uninstall");
      expect(container.querySelector('button[title="Emulator Core"]')).not.toBeNull();
      await waitFor(() => {
        expect(discPickers(container)).toHaveLength(1);
      });
    });
  });

  describe("a stranded panel's play row", () => {
    const TWO_VERSIONS = {
      multi_version: true,
      server_query_failed: false,
      bound_vanished: false,
      versions: [1, 2].map((rom_id) => ({
        rom_id,
        name: `Game ${rom_id}`,
        label: `Game ${rom_id}`,
        regions: [],
        languages: [],
        revision: "",
        tags: [],
        synced: true,
        installed: false,
        active: rom_id === 1,
        is_default: rom_id === 1,
        switchable: true,
        vanished: false,
      })),
    };

    /** A row with every control it can carry: two emulators, two discs, two versions. */
    const renderFullRow = async () => {
      stubAppStore({ [testAppId]: { rt_last_time_played: 1234, minutes_playtime_forever: 90 } });
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        installed: true,
        platform_slug: "snes",
      });
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "Snes9x",
        activeCoreIsDefault: true,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        platformCoreLabel: null,
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      vi.mocked(backend.getDiscSelection).mockReset();
      vi.mocked(backend.getDiscSelection).mockResolvedValue({
        multi_disc: true,
        discs: [
          { filename: "ff7 (Disc 1).cue", label: "Disc 1", index: 1 },
          { filename: "ff7 (Disc 2).cue", label: "Disc 2", index: 2 },
        ],
        selected: null,
        default: { kind: "m3u", label: "All discs (m3u)", filename: "ff7.m3u" },
      });
      vi.mocked(backend.getVersionList).mockResolvedValue(TWO_VERSIONS);
      vi.mocked(backend.fetchCoverBase64).mockResolvedValue({ base64: null });
      const utils = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // Every control is on screen before the strand: three gears, the disc
      // picker (the one untitled button) and the version trigger.
      await waitFor(() => {
        expect(utils.container.querySelectorAll("button")).toHaveLength(5);
      });
      return utils;
    };

    it("offers none of its controls once the answer arrives, and keeps the play button and Steam's own facts", async () => {
      const { container } = await renderFullRow();

      act(() => setStrandedAnswer("reloads"));

      expect(container.querySelectorAll("button")).toHaveLength(0);
      expect(container.querySelector('[data-testid="play-button"]')).not.toBeNull();
      expect(container.textContent).toContain("Tender restarted");
      expect(container.textContent).toContain("LAST PLAYED");
      expect(container.textContent).toContain("PLAYTIME");
    });

    it("drops the Achievements and BIOS badges, whose tabs the card replaced, and keeps Space Required", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        installed: false,
        ra_id: 12345,
        achievement_summary: { earned: 3, total: 50, earned_hardcore: 0 },
        bios_status: { platform_slug: "snes", server_count: 1, local_count: 0, all_downloaded: false },
        bios_level: "missing",
        bios_label: "0/3",
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "0/3",
        biosRequiredMissing: true,
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("ACHIEVEMENTS");
      expect(container.textContent).toContain("BIOS");

      act(() => setStrandedAnswer("reloads"));

      expect(container.textContent).not.toContain("ACHIEVEMENTS");
      expect(container.textContent).not.toContain("BIOS");
      expect(container.textContent).toContain("SPACE REQUIRED");
    });

    it.each([
      ["a version error", () => vi.mocked(useVersionError).mockReturnValue("server too old")],
      ["a pending migration", () => vi.mocked(useMigrationStatus).mockReturnValue({ pending: true })],
    ])("stays hidden under %s, as it is otherwise", async (_label, arrange) => {
      arrange();
      setStrandedAnswer("restart_steam");

      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.firstChild).toBeNull();
    });
  });

  describe("context menus", () => {
    it("showRomMMenu yields 5 MenuItems + 1 separator (Refresh artwork/metadata/saves + delete-saves + uninstall)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
      });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      expect(items).toHaveLength(5);
      // tone="destructive" on the delete-saves + uninstall ones.
      const destructive = items.filter((i) => i.props.tone === "destructive");
      expect(destructive).toHaveLength(2);
    });

    async function setupCoreMenuStructure(extractCore: ReturnType<typeof playSectionUtils.extractCoreInfo>) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        platform_slug: "snes",
        rom_file: "mario.sfc",
        bios_status: {
          platform_slug: "snes",
          server_count: 0,
          local_count: 0,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "OK",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "OK",
        biosRequiredMissing: false,
      });
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue(extractCore);
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return openCoreMenuAndGetItems(testAppId);
    }

    it("showCoreMenu yields compat note + Use System Override item + 1 MenuItem per core; ✓ on the active default core (#945/#211)", async () => {
      // Default core active, no per-game override → following the system, so the
      // ✓ sits on BOTH the reset item and the active default core (#211).
      const items = await setupCoreMenuStructure({
        activeCoreLabel: "Snes9x",
        activeCoreIsDefault: true,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: null,
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      // 1 disabled compat note + Use System Override + 2 core items (both
      // separators filtered out by isMenuItem).
      expect(items).toHaveLength(4);
      // The obsolete RetroDECK-bug warning MenuItem is gone — only ONE disabled item.
      expect(items.filter((i) => i.props.disabled === true)).toHaveLength(1);
      expect(items[0]!.props.disabled).toBe(true);
      // The reset item carries the ✓ (no per-game override) and the fallback
      // label is the shipped default (no per-platform override set).
      expect(itemText(items[1]!)).toBe("Use System Override (Snes9x) ✓");
      // The active default core ALSO carries the ✓ (in effect).
      expect(itemText(items[2]!)).toBe("Snes9x (default) ✓");
      expect(itemText(items[3]!)).toBe("BlastEm");
    });

    it("showCoreMenu marks the pinned non-default core with ✓ (not the default entry, not the reset item) (#945/#211)", async () => {
      const items = await setupCoreMenuStructure({
        activeCoreLabel: "BlastEm",
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: null,
        hasGameOverride: true,
        emulatorStart: null,
        vanishedPick: null,
      });
      expect(items).toHaveLength(4);
      // A per-game core is pinned → the reset item has NO ✓ …
      expect(itemText(items[1]!)).toBe("Use System Override (Snes9x)");
      // … the default entry has no ✓ …
      expect(itemText(items[2]!)).toBe("Snes9x (default)");
      // … and only the pinned core carries it.
      expect(itemText(items[3]!)).toBe("BlastEm ✓");
    });

    it("showCoreMenu marks the per-platform override core with (system), and only that core (#954)", async () => {
      // BlastEm is the per-platform override set on the platform detail; the active
      // core is the default Snes9x. The (system) marker sits on BlastEm only —
      // Snes9x carries (default) ✓ but NOT (system).
      const items = await setupCoreMenuStructure({
        activeCoreLabel: "Snes9x",
        activeCoreIsDefault: true,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: "BlastEm",
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      expect(items).toHaveLength(4);
      // The per-platform override core carries (system); a different core does not.
      expect(itemText(items[3]!)).toBe("BlastEm (system)");
      expect(itemText(items[2]!)).toBe("Snes9x (default) ✓");
      expect(itemText(items[2]!)).not.toContain("(system)");
    });

    it("Use System Override fallback label is the per-platform override when one is set (#211)", async () => {
      // A per-platform override (BlastEm) is set → the reset item's fallback
      // label is the per-platform core, NOT the shipped default. No per-game
      // override → the reset item carries the ✓.
      const items = await setupCoreMenuStructure({
        activeCoreLabel: "BlastEm",
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: "BlastEm",
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      expect(itemText(items[1]!)).toBe("Use System Override (BlastEm) ✓");
    });

    it("following the system: BOTH the reset item AND the resolved active core carry ✓ (#211)", async () => {
      // No per-game override, per-platform override (BlastEm) is the active core
      // → the game follows the system, so the ✓ appears on the reset item and on
      // the resolved active core (BlastEm), but NOT on the default Snes9x.
      const items = await setupCoreMenuStructure({
        activeCoreLabel: "BlastEm",
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: "BlastEm",
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      expect(itemText(items[1]!)).toContain("✓");
      expect(itemText(items[1]!)).toBe("Use System Override (BlastEm) ✓");
      // The resolved active core carries (system) + ✓.
      expect(itemText(items[3]!)).toBe("BlastEm (system) ✓");
      // The default (not active) carries neither.
      expect(itemText(items[2]!)).toBe("Snes9x (default)");
    });

    it("per-game core pinned: only the pinned core carries ✓, the reset item does not (#211)", async () => {
      // A per-game override pins BlastEm (also the per-platform override). Only
      // BlastEm carries the ✓; the reset item does NOT (hasGameOverride=true).
      const items = await setupCoreMenuStructure({
        activeCoreLabel: "BlastEm",
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "Snes9x",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "snes9x.so",
            emulator: "snes9x.so",
            is_default: true,
            reason: null,
          },
          {
            label: "BlastEm",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "blastem.so",
            emulator: "blastem.so",
            is_default: false,
            reason: null,
          },
        ],
        platformCoreLabel: "BlastEm",
        hasGameOverride: true,
        emulatorStart: null,
        vanishedPick: null,
      });
      expect(itemText(items[1]!)).not.toContain("✓");
      expect(itemText(items[1]!)).toBe("Use System Override (BlastEm)");
      expect(itemText(items[3]!)).toBe("BlastEm (system) ✓");
    });

    it("showSteamMenu Properties → SteamClient.Apps.OpenAppSettingsDialog(appId, 'general')", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: false,
      });
      const { getAllByTitle } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const steamBtn = getAllByTitle("Steam Properties")[0]!;
      vi.mocked(showContextMenu).mockClear();
      act(() => {
        steamBtn.click();
      });
      const menuEl = lastContextMenuElement();
      expect(menuEl).not.toBeNull();
      const items = getMenuItemsFromElement(menuEl!);
      // Properties is the only item.
      expect(items).toHaveLength(1);
      act(() => {
        items[0]!.props.onClick?.();
      });
      expect(vi.mocked(SteamClient.Apps.OpenAppSettingsDialog)).toHaveBeenCalledWith(testAppId, "general");
    });
  });

  // ------------------------------------------------------------------
  // O. Conditional info items
  // ------------------------------------------------------------------

  describe("conditional info items", () => {
    it("offline indicator renders when connectionState is offline", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({
        success: false,
        message: "",
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("RomM offline");
    });

    it("offline badge appears live when the store flips offline — no remount (#1345)", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({ success: true, message: "ok" });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).not.toContain("RomM offline");
      act(() => {
        connectionState.setRommConnectionState("offline");
      });
      expect(container.textContent).toContain("RomM offline");
    });

    it("offline badge clears live when the store flips back to connected (#1345)", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("RomM offline");
      act(() => {
        connectionState.setRommConnectionState("connected");
      });
      expect(container.textContent).not.toContain("RomM offline");
    });

    it("a stranded panel reads 'Tender restarted', and its refused check writes no verdict on RomM", async () => {
      setStrandedAnswer("reloads");
      vi.mocked(backend.testConnection).mockRejectedValue(
        new HostTransportError(
          "stranded_panel",
          "Tender was restarted — it reloads Steam's interface once no game is running.",
        ),
      );
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("Tender restarted");
      expect(container.textContent).not.toContain("RomM offline");
      expect(connectionState.getRommConnectionState()).toBe("checking");
    });

    it("a panel stranded after a real offline verdict reads 'Tender restarted' in its place — no remount", async () => {
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("RomM offline");
      act(() => setStrandedAnswer("restart_steam"));
      expect(container.textContent).toContain("Tender restarted");
      expect(container.textContent).not.toContain("RomM offline");
    });

    it("a check that failed for any other reason still reads 'RomM offline', never 'Tender restarted'", async () => {
      vi.mocked(backend.testConnection).mockRejectedValue(new HostTransportError("connection_lost", "socket closed"));
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("RomM offline");
      expect(container.textContent).not.toContain("Tender restarted");
      expect(connectionState.getRommConnectionState()).toBe("offline");
    });

    it("lastPlayed item renders when info.lastPlayed is truthy", async () => {
      stubAppStore({
        [testAppId]: { rt_last_time_played: 1234, minutes_playtime_forever: 0 },
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("LAST PLAYED");
      expect(container.textContent).toContain("2024-01-15");
    });

    it("playtime item renders when info.playtime is truthy", async () => {
      stubAppStore({
        [testAppId]: { rt_last_time_played: 0, minutes_playtime_forever: 90 },
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("PLAYTIME");
      expect(container.textContent).toContain("1h 30m");
    });

    it("achievements item renders when raId is set; clicking dispatches romm_tab_switch with tab=achievements", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        ra_id: 12345,
        achievement_summary: { earned: 3, total: 50, earned_hardcore: 0 },
      });
      const { container, getByText } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("ACHIEVEMENTS");
      const listener = vi.fn();
      globalThis.addEventListener("romm_tab_switch", listener);
      try {
        act(() => {
          getByText("ACHIEVEMENTS").click();
        });
        const ev = listener.mock.calls[0]?.[0] as CustomEvent;
        expect(ev.detail).toEqual({ tab: "achievements" });
      } finally {
        globalThis.removeEventListener("romm_tab_switch", listener);
      }
    });

    it("BIOS warning shows when a required file is missing; click dispatches romm_tab_switch with tab=bios", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        bios_status: {
          platform_slug: "snes",
          server_count: 1,
          local_count: 0,
          all_downloaded: false,
        },
        bios_level: "missing",
        bios_label: "0/3",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "0/3",
        biosRequiredMissing: true,
      });
      const { container, getByText } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("BIOS");
      const listener = vi.fn();
      globalThis.addEventListener("romm_tab_switch", listener);
      try {
        act(() => {
          getByText("BIOS").click();
        });
        const ev = listener.mock.calls[0]?.[0] as CustomEvent;
        expect(ev.detail).toEqual({ tab: "bios" });
      } finally {
        globalThis.removeEventListener("romm_tab_switch", listener);
      }
    });

    it("BIOS warning suppressed when no file the active core requires is missing", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        bios_status: {
          platform_slug: "snes",
          server_count: 1,
          local_count: 1,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "OK",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "OK",
        biosRequiredMissing: false,
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // Render row exists but no BIOS info item.
      expect(container.textContent).not.toContain("BIOS");
    });

    it("BIOS warning is red whatever the readiness verdict says", async () => {
      // The badge has one appearance. It shows only for a state that is never
      // anything but bad, so "1 of 3 required present" is red like every other
      // missing-required case — amber would suggest a degree the game does not
      // get to enjoy. The four-valued verdict lives on the BIOS tab.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        bios_status: {
          platform_slug: "snes",
          server_count: 3,
          local_count: 1,
          all_downloaded: false,
          required_count: 3,
          required_downloaded: 1,
        },
        bios_level: "partial",
        bios_label: "1/3 required",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "1/3 required",
        biosRequiredMissing: true,
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("BIOS");
      expect(container.textContent).toContain("1/3 required");
      expect(container.innerHTML).toContain(BIOS_MISSING_RED);
      // The amber a "partial" verdict would have coloured it.
      expect(container.innerHTML).not.toContain("#d4a72c");
    });

    it("offers no core button where the established emulator list holds a single emulator", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        platform_slug: "snes",
        bios_status: {
          platform_slug: "snes",
          server_count: 0,
          local_count: 0,
          all_downloaded: true,
        },
        bios_level: "ok",
        bios_label: "OK",
      });
      vi.mocked(playSectionUtils.extractBiosInfo).mockReturnValue({
        biosNeeded: true,
        biosLabel: "OK",
        biosRequiredMissing: false,
      });
      // Single core from the dedicated path → button hidden.
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "OnlyOne",
        activeCoreIsDefault: true,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [
          {
            label: "OnlyOne",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core",
            core_so: "x.so",
            emulator: "x.so",
            is_default: true,
            reason: null,
          },
        ],
        platformCoreLabel: null,
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
      });
      const { queryByTitle } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(queryByTitle("Emulator Core")).toBeNull();
    });

    const noList = (
      reason: EmulatorDataReason,
      source: AnsweringSource | null,
    ): ReturnType<typeof playSectionUtils.extractCoreInfo> => ({
      activeCoreLabel: null,
      activeCoreIsDefault: true,
      emulatorDataAvailable: false,
      emulatorDataReason: reason,
      emulatorDataSystem: null,
      emulatorSource: source,
      emulatorPlatformSystem: null,
      emulators: [],
      platformCoreLabel: null,
      hasGameOverride: false,
      emulatorStart: null,
      vanishedPick: null,
    });

    it.each<[EmulatorDataReason, AnsweringSource | null]>([
      ["switched_off", null],
      ["no_source", null],
      ["sealed", { kind: "emudeck", starts_games: false }],
      ["catalogue_invalid", { kind: "retrodeck", starts_games: true }],
      ["not_set_up", { kind: "retrodeck", starts_games: true }],
      ["unavailable", { kind: "emudeck", starts_games: false }],
    ])(
      "keeps the core button where the emulator list is not established (%s), and its menu says why",
      async (reason, source) => {
        vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
          found: true,
          rom_id: 42,
          platform_slug: "snes",
        });
        vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue(noList(reason, source));
        render(<RomMPlaySection appId={testAppId} />);
        await flushAsync();

        const items = await openCoreMenuAndGetItems(testAppId);

        expect(items.map((item) => [item.props.children, item.props.disabled])).toEqual([
          [emulatorDataReasonSentence(reason, source), true],
        ]);
      },
    );

    it("offers no core button for a missing file even where the emulator list is not established", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        installed: true,
        platform_slug: "snes",
        file_missing_at: "/roms/snes/gone.sfc",
      });
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue(noList("switched_off", null));
      const { queryByTitle } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(queryByTitle("Emulator Core")).toBeNull();
    });
  });

  describe("an emulator whose installation could not be established", () => {
    function coreWithActive(reason: string | null) {
      return coreInfoFixture({
        active_core: "genesis_plus_gx_expanded_libretro",
        active_core_label: "Paprium",
        platform_core_label: null,
        has_game_override: true,
        emulator_data_available: true,
        emulator_data_reason: null,
        emulator_data_system: null,
        emulator_source: { kind: "retrodeck" as const, starts_games: true },
        platform_system: null,
        emulators: [
          {
            label: "Genesis Plus GX",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core" as const,
            core_so: "genesis_plus_gx_libretro",
            emulator: "genesis_plus_gx_libretro.so",
            is_default: true,
            reason: null,
          },
          {
            label: "Paprium",
            declared_index: null,
            chosen_in_frontend: false,
            kind: "core" as const,
            core_so: "genesis_plus_gx_expanded_libretro",
            emulator: "genesis_plus_gx_expanded_libretro.so",
            is_default: false,
            reason,
          },
        ],
      });
    }

    async function mountWith(reason: string | null, emulatorStart: EmulatorStart | null = null) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 60,
        platform_slug: "megadrive",
        rom_file: "paprium.bin",
      });
      const core = coreWithActive(reason);
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(core);
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: core.active_core_label,
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: core.emulator_source,
        emulatorPlatformSystem: null,
        emulators: core.emulators,
        platformCoreLabel: null,
        hasGameOverride: true,
        emulatorStart,
        vanishedPick: null,
      });
      const view = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return view;
    }

    it("says it once where the start is refused for the same reason", async () => {
      const { container } = await mountWith("path_unseen", {
        state: "cannot_start",
        reason: "path_unseen",
        entry: "Paprium",
      });
      const sentence =
        "Whether Paprium is installed could not be established: ES-DE looks for it where Tender cannot see.";
      expect(container.textContent).toContain(sentence);
      expect(container.textContent!.split(sentence).length - 1).toBe(1);
    });

    it("says so under the play row, with the cause, when the game launches with it", async () => {
      const { container } = await mountWith("path_unseen");
      expect(container.textContent).toContain(
        "Whether Paprium is installed could not be established: ES-DE looks for it where Tender cannot see.",
      );
    });

    it("says nothing where the emulator the game launches with is not one of those", async () => {
      const { container } = await mountWith(null);
      // The row is there, so the absence is the note's own.
      expect(container.querySelector('[title="Emulator Core"]')).not.toBeNull();
      expect(container.textContent).not.toContain("could not be established");
    });
  });

  describe("whether the game's file starts with its emulator (#2195 D2, D22)", () => {
    const LAUNCH: GameLaunch = {
      state: "starts",
      entry: "RPCS3 Directory (Standalone)",
      system: "ps3",
      platform_name: "PlayStation 3",
      file: "Puppeteer.pkg",
      extension: ".pkg",
      starts_from: [],
      other_entries: [],
      install_in: null,
      reason: null,
      contents_unread: false,
      format_unestablished: false,
    };
    const TWO = [standaloneEmu("RPCS3 Shortcut (Standalone)", true), standaloneEmu("RPCS3 Directory (Standalone)")];

    async function mountWith(fields: Partial<ReturnType<typeof playSectionUtils.extractCoreInfo>>, installed = true) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 61,
        installed,
        platform_slug: "ps3",
        rom_file: "game",
      });
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(coreInfoFixture({}));
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "RPCS3 Directory (Standalone)",
        activeCoreIsDefault: false,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: TWO,
        platformCoreLabel: null,
        hasGameOverride: true,
        emulatorStart: { state: "starts", reason: null, entry: "RPCS3 Directory (Standalone)" },
        vanishedPick: null,
        ...fields,
      });
      const view = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return view;
    }

    it("a verdict that refuses the start disables Play with its sentence under the row", async () => {
      const { container } = await mountWith({
        gameLaunch: { ...LAUNCH, state: "needs_installing", install_in: ["RPCS3 Game Serial (Standalone)"] },
      });
      const sentence = "This game has to be installed in RPCS3 Game Serial (Standalone) first.";

      const refusal = container.querySelector<HTMLElement>('.romm-play-section-row [data-testid="emulator-refusal"]');
      expect(refusal?.textContent).toBe(sentence);
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBe(sentence);
      expect(container.querySelector('[data-testid="start-note"]')).toBeNull();
    });

    it("the emulator's own refusal is said before the file's", async () => {
      const { container } = await mountWith({
        emulatorStart: {
          state: "cannot_start",
          reason: "not_installed",
          entry: "RPCS3 Directory (Standalone)",
        },
        gameLaunch: { ...LAUNCH, state: "needs_installing", install_in: [] },
      });

      const refusal = container.querySelector<HTMLElement>('[data-testid="emulator-refusal"]');
      expect(refusal?.textContent).toContain("RPCS3 Directory (Standalone) is not installed");
      expect(container.textContent).not.toContain("This game has to be installed first.");
    });

    it("a verdict not established leaves Play on and says why under the row", async () => {
      const { container } = await mountWith({
        gameLaunch: { ...LAUNCH, state: "not_established", reason: "catalogue_unread" },
        emulatorSource: { kind: "retrodeck", starts_games: true },
      });

      const note = container.querySelector<HTMLElement>('.romm-play-section-row [data-testid="start-note"]');
      expect(note?.textContent).toBe(
        "Whether Puppeteer.pkg starts cannot be established: RetroDECK's list of emulators could not be read.",
      );
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBeNull();
    });

    it("lists every statement beside a start under the row, each in its own words (#2698 D8)", async () => {
      const { container } = await mountWith({
        gameLaunch: {
          ...LAUNCH,
          entry: "SwanStation",
          file: "Game.m3u",
          extension: ".m3u",
          reason: "goes_on_file_missing",
          reason_file: "Disc 2.cue",
          statements: [
            { reason: "goes_on_file_missing", file: "Disc 2.cue" },
            { reason: "opened_format_unread", file: "Disc 3.chd" },
          ],
        },
      });

      const notes = [...container.querySelectorAll<HTMLElement>('.romm-play-section-row [data-testid="start-note"]')];
      expect(notes.map((note) => note.textContent)).toEqual([
        "SwanStation can start this game, but goes on without Disc 2.cue: it is missing.",
        "Whether SwanStation starts this game cannot be established: how it opens Disc 3.chd was not checked.",
      ]);
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBeNull();
    });

    it("says under the row what ES-DE leaves unfilled in the command of a start that goes ahead (#2708 D1)", async () => {
      const { container } = await mountWith({
        emulatorStart: {
          state: "starts",
          reason: null,
          entry: "RPCS3 Game Serial (Standalone)",
          remarks: [{ reason: "placeholder_unfilled", placeholder: "%RPCS3_GAMEID%" }],
        },
      });

      const notes = [...container.querySelectorAll<HTMLElement>('.romm-play-section-row [data-testid="start-note"]')];
      expect(notes.map((note) => note.textContent)).toContain("ES-DE leaves %RPCS3_GAMEID% unfilled in this command.");
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBeNull();
    });

    describe("a platform several of the source's systems answer (#2225 D8)", () => {
      const SEVERAL = {
        state: "several",
        source: "retrodeck",
        systems: ["mark3", "mastersystem"],
        landing_system: null,
        platform: "Master System",
        slug: "sms",
        folder: "sms",
      } as const;
      const NO_ENTRY = { state: "no_entry", reason: null, entry: null } as const;
      const NOTE =
        "RetroDECK has several systems for Master System (mark3, mastersystem), and Tender links its games into none of them.";

      it("says under the row why the game is linked into no frontend folder", async () => {
        const { container } = await mountWith({
          emulatorPlatformSystem: { ...SEVERAL, systems: [...SEVERAL.systems] },
        });

        const notes = [...container.querySelectorAll<HTMLElement>('.romm-play-section-row [data-testid="start-note"]')];
        expect(notes.map((note) => note.textContent)).toContain(NOTE);
      });

      it("where the systems list different emulators, says so too and never that no emulator starts the game", async () => {
        const { container } = await mountWith({
          emulatorPlatformSystem: { ...SEVERAL, systems: [...SEVERAL.systems] },
          emulatorDataAvailable: false,
          emulatorDataReason: "platform_systems_several",
          emulatorDataSystem: null,
          emulators: [],
          emulatorStart: NO_ENTRY,
        });

        const notes = [...container.querySelectorAll<HTMLElement>('.romm-play-section-row [data-testid="start-note"]')];
        expect(notes.map((note) => note.textContent)).toEqual([NOTE]);
        expect(container.querySelector('[data-testid="emulator-refusal"]')).toBeNull();
      });

      it("where a download has a system but they list different emulators, says that those are not established", async () => {
        const { container } = await mountWith({
          emulatorPlatformSystem: { ...SEVERAL, systems: [...SEVERAL.systems], landing_system: "mastersystem" },
          emulatorDataAvailable: false,
          emulatorDataReason: "platform_systems_several",
          emulatorDataSystem: null,
          emulators: [],
          emulatorStart: NO_ENTRY,
        });

        const notes = [...container.querySelectorAll<HTMLElement>('.romm-play-section-row [data-testid="start-note"]')];
        expect(notes.map((note) => note.textContent)).toEqual([
          "RetroDECK has several systems for Master System (mark3, mastersystem), so its emulators are not established.",
        ]);
        expect(container.querySelector('[data-testid="emulator-refusal"]')).toBeNull();
      });

      it("says nothing of it where a download has a system to land in", async () => {
        const { container } = await mountWith({
          emulatorPlatformSystem: { ...SEVERAL, systems: [...SEVERAL.systems], landing_system: "mastersystem" },
        });

        const notes = [...container.querySelectorAll<HTMLElement>('.romm-play-section-row [data-testid="start-note"]')];
        expect(notes.map((note) => note.textContent)).not.toContain(NOTE);
      });
    });

    it("tells Play while the page's check still runs (#2195 D32)", async () => {
      await mountWith({ startCheck: { state: "checking" } });
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.startChecking).toBe(true);
    });

    it("where the check itself went wrong, writes nothing below Play and leaves it pressable (#2195 D33)", async () => {
      const { container } = await mountWith({
        startCheck: { state: "failed", why: "Tender could not check whether this game can start: boom." },
        gameLaunch: { ...LAUNCH, state: "needs_installing", install_in: [] },
      });

      expect(container.querySelector('[data-testid="emulator-refusal"]')).toBeNull();
      expect(container.querySelector('[data-testid="start-note"]')).toBeNull();
      const play = capturedPlayButton[capturedPlayButton.length - 1]!;
      expect(play.startCheckFailed).toBe(true);
      expect(play.emulatorRefusal).toBeNull();
      expect(play.startChecking).toBe(false);
    });

    it("tells Play the check no longer runs once it answered (#2195 D32)", async () => {
      await mountWith({ startCheck: { state: "answered" } });
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.startChecking).toBe(false);
    });

    it.each<{ line: string; gameLaunch: GameLaunch }>([
      {
        line: "emulator-refusal",
        gameLaunch: { ...LAUNCH, state: "needs_installing", install_in: ["RPCS3 Game Serial (Standalone)"] },
      },
      {
        line: "start-note",
        gameLaunch: { ...LAUNCH, state: "not_established", reason: "catalogue_unread" },
      },
    ])(
      "steps through the play row's controls left and right, with the $line line under them no focus stop (#2709 D1)",
      async ({ line, gameLaunch }) => {
        const { container } = await mountWith({ gameLaunch });
        const row = container.querySelector<HTMLElement>(".romm-play-section-row")!;
        const controls = row.querySelector<HTMLElement>('[data-testid="play-row-controls"]')!;
        const warning = row.querySelector<HTMLElement>(`[data-testid="${line}"]`)!;

        expect(row.getAttribute("flow-children")).toBe("column");
        expect(controls.getAttribute("flow-children")).toBe("row");
        for (const stop of [
          '[data-testid="play-button"]',
          'button[title="RomM Actions"]',
          'button[title="Emulator Core"]',
          'button[title="Steam Properties"]',
        ]) {
          expect(controls.querySelector(stop)).not.toBeNull();
        }

        expect(controls.contains(warning)).toBe(false);
        expect(warning.closest("[flow-children]")).toBe(row);
        expect(warning.hasAttribute("tabindex")).toBe(false);
        expect(warning.querySelector("button, [tabindex], [flow-children]")).toBeNull();
      },
    );

    it("the emulator menu of an installed game asks, as it opens, whether each entry can start it", async () => {
      vi.mocked(backend.getEmulatorLaunches).mockResolvedValue([]);
      const { container } = await mountWith({});

      act(() => {
        container.querySelector<HTMLButtonElement>('button[title="Emulator Core"]')!.click();
      });

      expect(vi.mocked(backend.getEmulatorLaunches)).toHaveBeenCalledWith(61);
      expect(lastContextMenuElement()).not.toBeNull();
    });

    it("the emulator menu of a game that is not installed asks nothing", async () => {
      vi.mocked(backend.getEmulatorLaunches).mockClear();
      const { container } = await mountWith({}, false);

      act(() => {
        container.querySelector<HTMLButtonElement>('button[title="Emulator Core"]')!.click();
      });

      expect(vi.mocked(backend.getEmulatorLaunches)).not.toHaveBeenCalled();
    });
  });

  describe("what stands in the way of the game's emulator (#2195 D5, D7, D21)", () => {
    async function mountWith(fields: Partial<ReturnType<typeof playSectionUtils.extractCoreInfo>>) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 61,
        platform_slug: "ps3",
        rom_file: "game",
      });
      vi.mocked(backend.getPlatformCoreInfo).mockResolvedValue(coreInfoFixture({}));
      vi.mocked(playSectionUtils.extractCoreInfo).mockReturnValue({
        activeCoreLabel: "RPCS3 Shortcut (Standalone)",
        activeCoreIsDefault: true,
        emulatorDataAvailable: true,
        emulatorDataReason: null,
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
        emulators: [],
        platformCoreLabel: null,
        hasGameOverride: false,
        emulatorStart: null,
        vanishedPick: null,
        ...fields,
      });
      const view = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return view;
    }

    it("says why the game cannot start under the play row's controls, inside the row, behind the warning sign, and hands Play the same words", async () => {
      const { container } = await mountWith({
        emulators: [standaloneEmu("RPCS3 Shortcut (Standalone)", true), standaloneEmu("RPCS3 Directory (Standalone)")],
        emulatorStart: { state: "starts", reason: null, entry: "RPCS3 Shortcut (Standalone)" },
        gameLaunch: {
          state: "not_this_emulator",
          entry: "RPCS3 Shortcut (Standalone)",
          system: "ps3",
          platform_name: "PlayStation 3",
          file: "Game.ps3",
          extension: ".ps3",
          starts_from: [],
          other_entries: ["RPCS3 Directory (Standalone)"],
          install_in: null,
          reason: "takes_no_folder",
          contents_unread: false,
          format_unestablished: false,
        },
      });
      const sentence =
        "RPCS3 Shortcut (Standalone) cannot start a game installed as a folder. RPCS3 Directory (Standalone) can — choose it in the emulator menu.";
      const refusal = container.querySelector<HTMLElement>('.romm-play-section-row [data-testid="emulator-refusal"]');
      const controls = container.querySelector<HTMLElement>('.romm-play-section-row [data-testid="play-row-controls"]');
      expect(refusal?.textContent).toBe(sentence);
      // On a line of its own after the controls, not among them.
      expect(controls!.contains(refusal)).toBe(false);
      expect(controls!.compareDocumentPosition(refusal!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(refusal!.style.color).toBe("#ffaa00");
      expect(refusal!.querySelector("svg")).not.toBeNull();
      // Said once: in the row, not again under it.
      expect(container.textContent!.split(sentence)).toHaveLength(2);
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBe(sentence);
    });

    it("points at no emulator menu where the page offers none", async () => {
      const { container } = await mountWith({
        emulators: [standaloneEmu("RPCS3 Shortcut (Standalone)", true)],
        emulatorStart: { state: "starts", reason: null, entry: "RPCS3 Shortcut (Standalone)" },
        gameLaunch: {
          state: "not_this_emulator",
          entry: "RPCS3 Shortcut (Standalone)",
          system: "ps3",
          platform_name: "PlayStation 3",
          file: "Game.ps3",
          extension: ".ps3",
          starts_from: [],
          other_entries: ["RPCS3 Directory (Standalone)"],
          install_in: null,
          reason: "takes_no_folder",
          contents_unread: false,
          format_unestablished: false,
        },
      });
      const sentence = "RPCS3 Shortcut (Standalone) cannot start a game installed as a folder.";
      expect(container.textContent).toContain(sentence);
      expect(container.textContent).not.toContain("emulator menu");
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBe(sentence);
    });

    it("points at no emulator menu with one emulator and no default, which the page opens only when more than one is listed", async () => {
      const { container } = await mountWith({
        activeCoreLabel: null,
        emulators: [standaloneEmu("RPCS3 Shortcut (Standalone)", false, { reason: "no_find_rule", declared_index: 0 })],
        emulatorStart: { state: "choose", reason: "no_find_rule", entry: "RPCS3 Shortcut (Standalone)" },
        gameLaunch: null,
      });
      const sentence =
        "No emulator is the default, because whether RPCS3 Shortcut (Standalone) is installed could not be established (ES-DE has no rule for finding it).";
      expect(container.textContent).toContain(sentence);
      expect(container.textContent).not.toContain("emulator menu");
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBe(sentence);
    });

    it("names a pick that no longer exists, and the user's choice in ES-DE that Tender does not start with", async () => {
      const { container } = await mountWith({
        activeCoreLabel: "Genesis Plus GX",
        emulators: [
          { ...libretroEmu("gearsystem_libretro", "Gearsystem"), chosen_in_frontend: true },
          libretroEmu("genesis_plus_gx_libretro", "Genesis Plus GX", true),
        ],
        emulatorStart: { state: "starts", reason: null, entry: "Genesis Plus GX" },
        vanishedPick: {
          label: "Gone",
          source: "retrodeck",
          layer: "game",
          used: "Genesis Plus GX",
          used_layer: "default",
        },
      });
      expect(container.textContent).toContain(
        "Your choice 'Gone' no longer exists in RetroDECK; the default 'Genesis Plus GX' is used.",
      );
      expect(container.textContent).toContain("Gearsystem is chosen in ES-DE");
    });

    it("says nothing and hands Play no refusal where the emulator starts the game", async () => {
      const { container } = await mountWith({
        emulatorStart: { state: "starts", reason: null, entry: "RPCS3 Shortcut (Standalone)" },
      });
      expect(container.textContent).not.toContain("cannot start");
      expect(capturedPlayButton[capturedPlayButton.length - 1]!.emulatorRefusal).toBeNull();
    });
  });

  describe("a game whose saves are written beside the game file (#2149 D2)", () => {
    it("has no card above the play row: its SAVES tab says so", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        save_sync_enabled: true,
      });
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: 42,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
        save_sync_display: { status: "none", label: "No saves", last_sync_check_at: null },
      });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      // The status a card would have read did land, so its absence is the card's.
      expect(vi.mocked(backend.getSaveStatus)).toHaveBeenCalledWith(42);
      expect(container.textContent).not.toContain("No saves");
      expect(container.textContent).not.toContain("Write Saves to Content Directory");
      expect(container.firstElementChild).toBe(container.querySelector(".romm-play-section-row"));
    });
  });

  describe("the play section's save checks", () => {
    function stubSaveStatus(romId: number) {
      vi.mocked(backend.getSaveStatus).mockResolvedValue({
        rom_id: romId,
        files: [],
        playtime: {
          total_seconds: 0,
          session_count: 0,
          last_session_start: null,
          last_session_duration_sec: null,
          last_played: null,
        },
        device_id: "d",
        last_sync_check_at: null,
        save_sync_display: { status: "none", label: "No saves", last_sync_check_at: null },
      });
    }

    it("renders the play row as the section's first child", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        save_sync_enabled: true,
      });
      stubSaveStatus(42);
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      // The play row still renders (game remains playable).
      expect(container.querySelector('[data-testid="play-button"]')).not.toBeNull();
      // And it is the container's own first child: the section must add no
      // wrapper, or the row stops being where the injected panel puts it.
      expect(container.firstElementChild).toBe(container.querySelector(".romm-play-section-row"));
    });

    it("does NOT probe getSaveStatus when save sync is disabled", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        save_sync_enabled: false,
      });
      vi.mocked(backend.testConnection).mockResolvedValue({ success: false, message: "" });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.getSaveStatus)).not.toHaveBeenCalled();
    });

    it("logs via debugLog when the save-status read rejects (non-vacuous catch)", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 42,
        save_sync_enabled: true,
      });
      // Reject from getSaveStatus — the connection check's catch must log.
      vi.mocked(backend.getSaveStatus).mockRejectedValue(new Error("cfgfail"));
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(expect.stringContaining("background save check error"));
    });
  });

  // ------------------------------------------------------------------
  // F. SPACE REQUIRED cell (#1395) — the download footprint, shown next to the
  //    play/download button only while the ROM is NOT installed and its size is
  //    known (mirroring Steam hiding "space required" once a game is on disk).
  //    formatBytes is mocked to the deterministic "<n>bytes" echo above.
  // ------------------------------------------------------------------

  describe("SPACE REQUIRED cell (#1395)", () => {
    // Build a DownloadCompleteEvent for the given rom — its non-size fields are
    // irrelevant to this cell, so they carry filler values.
    const downloadComplete = (romId: number): DownloadCompleteEvent => ({
      rom_id: romId,
      rom_name: "Test ROM",
      platform_name: "SNES",
      file_path: "/roms/test.sfc",
    });

    it("happy: an uninstalled ROM with a known size renders the SPACE REQUIRED cell with the formatted value", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).toContain("SPACE REQUIRED");
      // Non-vacuous: the cell carries the formatBytes-formatted value, and
      // formatBytes was handed the raw byte count from the live read.
      expect(container.textContent).toContain("123456bytes");
      expect(vi.mocked(formatters.formatBytes)).toHaveBeenCalledWith(123456);
    });

    it("hidden when installed: an installed ROM with a known size does NOT render the cell", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: true,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).not.toContain("SPACE REQUIRED");
    });

    it("hidden when size unknown: an uninstalled ROM with a null size does NOT render the cell", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: null });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).not.toContain("SPACE REQUIRED");
    });

    it("hidden when size zero: an uninstalled ROM RomM states 0 bytes for does NOT render the cell", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 0 });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).not.toContain("SPACE REQUIRED");
      expect(container.textContent).not.toContain("0bytes");
    });

    it("shown at the smallest positive size: an uninstalled ROM of 1 byte renders the cell", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 1 });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).toContain("SPACE REQUIRED");
      expect(container.textContent).toContain("1bytes");
    });

    it("hidden when size absent: an uninstalled ROM whose size RomM does not state does NOT render the cell", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: null });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();

      expect(container.textContent).not.toContain("SPACE REQUIRED");
    });

    it("reactivity: the cell disappears on download_complete and reappears on romm_rom_uninstalled for this ROM", async () => {
      // Mount not-installed-with-size → the cell is present.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("SPACE REQUIRED");

      // The ROM finishes downloading → now installed. The re-run reads the fresh
      // cached detail, so the cell must clip out (post-event DOM state, not just
      // a fired call).
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: true,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      await act(async () => {
        emitHostEvent<DownloadCompleteEvent>("download_complete", downloadComplete(1395));
        await Promise.resolve();
      });
      await flushAsync();
      expect(container.textContent).not.toContain("SPACE REQUIRED");

      // The ROM is uninstalled again → back to not-installed-with-size, so the
      // cell must reappear.
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      await act(async () => {
        globalThis.dispatchEvent(new CustomEvent("romm_rom_uninstalled", { detail: { rom_id: 1395 } }));
        await Promise.resolve();
      });
      await flushAsync();
      expect(container.textContent).toContain("SPACE REQUIRED");
    });

    it("reactivity: a download_complete for a DIFFERENT rom_id leaves the cell untouched", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: 1395,
        installed: false,
      });
      vi.mocked(backend.getDownloadSize).mockResolvedValue({ size_bytes: 123456 });
      const { container } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(container.textContent).toContain("SPACE REQUIRED");

      // Event for another ROM → the rom_id guard no-ops; no cache re-read.
      vi.mocked(cachedStore.getCachedGameDetail).mockClear();
      await act(async () => {
        emitHostEvent<DownloadCompleteEvent>("download_complete", downloadComplete(999999));
        await Promise.resolve();
      });
      await flushAsync();
      expect(container.textContent).toContain("SPACE REQUIRED");
      expect(vi.mocked(cachedStore.getCachedGameDetail)).not.toHaveBeenCalled();
    });

    it("registers + removes the download_complete and romm_rom_uninstalled listeners across mount/unmount", async () => {
      // The section renders its real DiscSelector / VersionPicker children, which
      // subscribe to these same events, so the absolute count is > 1. The proof
      // of the section's own useEffect cleanup is the ROUND-TRIP: the count rises
      // above the pre-render baseline on mount and returns exactly to it on
      // unmount — a leaked section listener would leave the count elevated.
      const uninstallBefore = domListenerCount("romm_rom_uninstalled");
      const downloadBefore = hostEventListenerCount("download_complete");

      const { unmount } = render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      expect(hostEventListenerCount("download_complete")).toBeGreaterThan(downloadBefore);
      expect(domListenerCount("romm_rom_uninstalled")).toBeGreaterThan(uninstallBefore);

      unmount();
      expect(hostEventListenerCount("download_complete")).toBe(downloadBefore);
      expect(domListenerCount("romm_rom_uninstalled")).toBe(uninstallBefore);
    });
  });

  describe("Refresh Artwork leaves a chosen image and one set in Steam alone (#2381)", () => {
    const withRows = (
      rows: Partial<Record<backend.ArtworkTabSlot, backend.ArtworkSlotState>>,
      game: ArtworkSlots["game"] = ALL_AUTOMATIC.game,
    ): ArtworkSlots => ({
      ...ALL_AUTOMATIC,
      game,
      slots: ALL_AUTOMATIC.slots.map((row) => ({ ...row, state: rows[row.slot] ?? row.state })),
    });

    async function openMenu(romId = 77) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: romId,
        rom_name: "Test ROM",
      });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "skip" });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({ base64: "AA==", no_api_key: false });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      return openRomMMenuAndGetItems(testAppId);
    }

    it("is disabled and says where to choose the game while the ROM has none", async () => {
      vi.mocked(backend.getArtworkGame).mockResolvedValue({
        success: true,
        has_api_key: true,
        game: { sgdb_id: null, source: null, name: null },
        superseded: null,
      });
      const items = await openMenu();
      const refresh = items[0]!;
      expect(refresh.props.disabled).toBe(true);
      const hint = render(<div>{refresh.props.children as ReactElement}</div>);
      expect(hint.container.textContent).toContain("Refresh Artwork");
      expect(hint.container.textContent).toContain("Choose a SteamGridDB game in the ARTWORK tab first.");
    });

    it("asks which game the artwork comes from on every visit, never the tab's full read", async () => {
      await openMenu();
      expect(vi.mocked(backend.getArtworkGame)).toHaveBeenCalledWith(77);
      expect(vi.mocked(backend.getArtworkSlots)).not.toHaveBeenCalled();
    });

    it("is offered while the ROM has a game", async () => {
      const items = await openMenu();
      expect(items[0]!.props.disabled).toBe(false);
    });

    it("reloads RomM's cover only while the cover is automatic", async () => {
      vi.mocked(backend.getArtworkSlots).mockResolvedValue(withRows({ cover: "chosen" }));
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      const items = await openMenu();
      vi.mocked(backend.refreshCoverArtwork).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(backend.refreshCoverArtwork)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.refreshSgdbArtwork)).toHaveBeenCalledWith(77, 42);
    });

    it("sets only the slots on automatic", async () => {
      vi.mocked(backend.getArtworkSlots).mockResolvedValue(
        withRows({ hero: "set_in_steam", logo: "chosen", icon: "chosen" }),
      );
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      const items = await openMenu();
      vi.mocked(SteamClient.Apps.SetCustomArtworkForApp).mockClear();
      vi.mocked(backend.getSgdbArtworkBase64).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(backend.getSgdbArtworkBase64).mock.calls).toEqual([[77, 3]]);
      expect(vi.mocked(SteamClient.Apps.SetCustomArtworkForApp)).toHaveBeenCalledTimes(1);
      expect(vi.mocked(SteamClient.Apps.SetCustomArtworkForApp)).toHaveBeenCalledWith(testAppId, "AA==", "png", 3);
    });

    it("changes nothing where the slots cannot be read", async () => {
      vi.mocked(backend.getArtworkSlots).mockResolvedValue({ success: false, reason: "no_grid_dir", message: "x" });
      const items = await openMenu();
      vi.mocked(backend.refreshCoverArtwork).mockClear();
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(backend.refreshCoverArtwork)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.getSgdbResolution)).not.toHaveBeenCalled();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to refresh artwork" }),
      );
    });

    it("says the connection was lost where applying the artwork loses it (#2776 D3)", async () => {
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      const items = await openMenu();
      vi.mocked(backend.getArtworkSlots)
        .mockResolvedValueOnce(withRows({ cover: "chosen" }))
        .mockRejectedValueOnce(new HostTransportError("connection_lost", "socket closed"));
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(backend.refreshSgdbArtwork)).toHaveBeenCalledWith(77, 42);
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to refresh artwork: the connection to Tender's backend was lost." }),
      );
    });

    it.each([
      ["an endpoint that raised", new HostTransportError("backend_exception", "KeyError"), "Failed to refresh artwork"],
      [
        "a stranded panel",
        new HostTransportError("stranded_panel", "Tender was restarted — restart Steam to use it again."),
        "Tender was restarted — restart Steam to use it again.",
      ],
    ])("words %s as D9 says and logs what it caught (#2776)", async (_kind, error, body) => {
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      const items = await openMenu();
      vi.mocked(backend.getArtworkSlots)
        .mockResolvedValueOnce(withRows({ cover: "chosen" }))
        .mockRejectedValueOnce(error);
      vi.mocked(toaster.toast).mockClear();
      await act(async () => {
        await items[0]!.props.onClick?.();
      });
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body }));
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledWith(
        expect.stringContaining(`handleRefreshArtwork: the refresh failed: ${String(error)}`),
      );
    });
  });

  describe("Refresh Artwork downloads anew and says what was refused", () => {
    const KEY_REFUSED = "SteamGridDB refused the API key — check it in Settings";
    const RATE_LIMITED = "SteamGridDB is rate-limiting requests — try again in a moment";
    const PRUNE_ACTIVE =
      "A removed-game cleanup is in progress; wait for it to finish before changing local game data.";

    async function openRefresh(romId = 77) {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({
        found: true,
        rom_id: romId,
        rom_name: "Test ROM",
      });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "skip" });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({ base64: null, no_api_key: false });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      const items = await openRomMMenuAndGetItems(testAppId);
      vi.mocked(backend.getSgdbArtworkBase64).mockClear();
      vi.mocked(showModal).mockClear();
      vi.mocked(toaster.toast).mockClear();
      return async () => {
        await act(async () => {
          await items[0]!.props.onClick?.();
        });
      };
    }

    const toasts = () => vi.mocked(toaster.toast).mock.calls.map(([t]) => (t as { body?: unknown }).body);

    it("downloads the four images anew for the resolved id before applying them", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
      await refresh();
      expect(vi.mocked(backend.refreshSgdbArtwork)).toHaveBeenCalledWith(77, 42);
      const refreshed = vi.mocked(backend.refreshSgdbArtwork).mock.invocationCallOrder[0]!;
      const served = vi.mocked(backend.getSgdbArtworkBase64).mock.invocationCallOrder[0]!;
      expect(refreshed).toBeLessThan(served);
      expect(toasts()).toEqual(["No artwork available for this game"]);
    });

    it.each([
      ["auth_failed", KEY_REFUSED],
      ["rate_limited", RATE_LIMITED],
    ] as const)("a %s refusal of the download toasts its message and applies nothing", async (reason, message) => {
      const refresh = await openRefresh();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: false, reason, message });
      await refresh();
      expect(toasts()).toEqual([message]);
      expect(vi.mocked(backend.getSgdbArtworkBase64)).not.toHaveBeenCalled();
      expect(vi.mocked(showModal)).not.toHaveBeenCalled();
    });

    it.each([
      ["auth_failed", KEY_REFUSED],
      ["rate_limited", RATE_LIMITED],
      ["prune_active", PRUNE_ACTIVE],
    ] as const)("a %s refusal of the resolution toasts its message and opens no picker", async (reason, message) => {
      const refresh = await openRefresh();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ success: false, reason, message });
      await refresh();
      expect(toasts()).toEqual([message]);
      expect(vi.mocked(showModal)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.refreshSgdbArtwork)).not.toHaveBeenCalled();
    });

    it("a refused artwork request toasts its message, not 'No artwork available'", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: PRUNE_ACTIVE,
      });
      await refresh();
      expect(toasts()).toEqual([PRUNE_ACTIVE]);
    });

    it("names a failed RomM cover refresh in the same toast as the SteamGridDB result", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({ base64: "AA==", no_api_key: false });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "ready" });
      vi.mocked(backend.saveShortcutIcon).mockResolvedValue({
        success: true,
        icon_path: "/grid/icon.png",
        image_id: 31,
        sha256: "sha-icon",
        sgdb_id: 9999,
      });
      await refresh();
      expect(toasts()).toEqual([
        "Artwork refreshed (4/4 images applied). The RomM cover could not be updated: RomM has no cover artwork",
      ]);
    });

    it("sets Tender's SteamGridDB cover where RomM has none, and names no cover failure", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValue({
        status: "image",
        base64: "CO==",
        image_id: 6,
        sha256: "sha-cover",
        sgdb_id: 42,
        prune_lease_token: "lease-cover",
      });
      vi.mocked(backend.reportSgdbSlotArtwork).mockResolvedValue({ success: true });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
      await refresh();
      expect(vi.mocked(backend.setArtworkSlotAutomatic)).toHaveBeenCalledWith(77, "cover");
      expect(vi.mocked(SteamClient.Apps.SetCustomArtworkForApp)).toHaveBeenCalledWith(testAppId, "CO==", "png", 0);
      expect(vi.mocked(backend.reportSgdbSlotArtwork)).toHaveBeenCalledWith(77, "cover", "set", 42, 6, "sha-cover");
      expect(toasts()).toEqual(["Artwork refreshed (1/5 images applied)"]);
    });

    it("hands Steam the RomM cover it reloaded under the reload's lease, so it shows without a restart", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: true,
        message: "Cover refreshed",
        cover_path: "/covers/77.png",
        prune_lease_token: "lease-romm",
      });
      vi.mocked(backend.getArtworkBase64).mockResolvedValue({ base64: "RC==" });
      vi.mocked(backend.releasePruneConflictLease).mockResolvedValue({ success: true, message: "released" });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "needs_pick", candidates: [] });
      vi.mocked(SteamClient.Apps.SetCustomArtworkForApp).mockClear();
      await refresh();
      expect(vi.mocked(backend.getArtworkBase64)).toHaveBeenCalledWith(77);
      expect(vi.mocked(SteamClient.Apps.SetCustomArtworkForApp)).toHaveBeenCalledWith(testAppId, "RC==", "png", 0);
      const [written] = vi.mocked(SteamClient.Apps.SetCustomArtworkForApp).mock.invocationCallOrder;
      const released = vi.mocked(backend.releasePruneConflictLease).mock.calls.findIndex(([t]) => t === "lease-romm");
      expect(released).toBeGreaterThanOrEqual(0);
      expect(vi.mocked(backend.releasePruneConflictLease).mock.invocationCallOrder[released]).toBeGreaterThan(
        written ?? Infinity,
      );
      expect(toasts()).toEqual(["Choose a SteamGridDB game in the ARTWORK tab first."]);
    });

    it("says so where Steam did not take Tender's SteamGridDB cover", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValue({
        status: "image",
        base64: "CO==",
        image_id: 6,
        sha256: "sha-cover",
        sgdb_id: 42,
        prune_lease_token: "lease-cover",
      });
      vi.mocked(SteamClient.Apps.SetCustomArtworkForApp).mockRejectedValue(new Error("refused"));
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "needs_pick", candidates: [] });
      await refresh();
      expect(toasts()).toEqual([
        "Choose a SteamGridDB game in the ARTWORK tab first. The RomM cover could not be updated: Steam did not take the cover from SteamGridDB",
      ]);
    });

    it("asks SteamGridDB for no cover where RomM's reload failed for another reason", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: PRUNE_ACTIVE,
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "needs_pick", candidates: [] });
      await refresh();
      expect(vi.mocked(backend.setArtworkSlotAutomatic)).not.toHaveBeenCalled();
    });

    it("names a failed RomM cover refresh beside a refused key too", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockRejectedValue(new Error("network down"));
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 42 });
      vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({
        success: false,
        reason: "auth_failed",
        message: KEY_REFUSED,
      });
      await refresh();
      expect(toasts()).toEqual([`${KEY_REFUSED}. The RomM cover could not be updated: the request did not complete`]);
    });

    it("says a message the cover and SteamGridDB share once, ending in one full stop", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: PRUNE_ACTIVE,
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: PRUNE_ACTIVE,
      });
      await refresh();
      expect(toasts()).toEqual([PRUNE_ACTIVE]);
    });

    it("joins a SteamGridDB message that ends in a full stop to the cover failure with one", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: PRUNE_ACTIVE,
      });
      await refresh();
      expect(toasts()).toEqual([`${PRUNE_ACTIVE} The RomM cover could not be updated: RomM has no cover artwork`]);
    });

    it("says a failed RomM cover refresh beside the ARTWORK tab hint", async () => {
      const refresh = await openRefresh();
      vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValue({
        success: false,
        reason: "no_cover",
        message: "RomM has no cover artwork",
      });
      vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "needs_pick", candidates: [] });
      await refresh();
      expect(toasts()).toEqual([
        "Choose a SteamGridDB game in the ARTWORK tab first. The RomM cover could not be updated: RomM has no cover artwork",
      ]);
      expect(vi.mocked(showModal)).not.toHaveBeenCalled();
    });

    it("a version switch does not download anew", async () => {
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 50 });
      vi.mocked(backend.getSgdbSlotArtwork).mockResolvedValue({ status: "skip" });
      vi.mocked(backend.getSgdbArtworkBase64).mockResolvedValue({ base64: null, no_api_key: false });
      render(<RomMPlaySection appId={testAppId} />);
      await flushAsync();
      vi.mocked(backend.getSgdbArtworkBase64).mockClear();
      vi.mocked(backend.getSgdbSlotArtwork).mockClear();
      vi.mocked(cachedStore.getCachedGameDetail).mockResolvedValue({ found: true, rom_id: 51 });

      await act(async () => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", { detail: { type: "version_switched", app_id: testAppId, rom_id: 51 } }),
        );
        await Promise.resolve();
      });
      await flushAsync();
      await flushAsync();

      expect(vi.mocked(backend.getSgdbArtworkBase64).mock.calls.map(([romId]) => romId)).toEqual([51, 51, 51]);
      expect(vi.mocked(backend.getSgdbSlotArtwork).mock.calls).toEqual([[51, testAppId, "icon", true]]);
      expect(vi.mocked(backend.refreshSgdbArtwork)).not.toHaveBeenCalled();
    });
  });
});

// ----- Shared helpers — placed at the bottom of the file so they read like
// declarations. They open a context menu by clicking the corresponding
// DialogButton (RomM Actions / Emulator Core), then return the MenuItem
// children from the captured Menu element. -----

// MenuSeparator filter: the mocked MenuSeparator component has no `children`
// prop and no `onClick`. MenuItems always carry children (label text). Use the
// presence of `children` as the signal — it's stable across both menus.
function isMenuItem(c: MenuItemElement): boolean {
  return c.props.children !== undefined;
}

async function openRomMMenuAndGetItems(_appId: number): Promise<MenuItemElement[]> {
  // Find the RomM Actions button via title attribute.
  const btn = document.querySelector('button[title="RomM Actions"]') as HTMLButtonElement | null;
  if (!btn) throw new Error("RomM Actions button not found");
  vi.mocked(showContextMenu).mockClear();
  act(() => {
    btn.click();
  });
  const calls = vi.mocked(showContextMenu).mock.calls;
  const el = calls[calls.length - 1]?.[0] as ReactElement | undefined;
  if (!el) throw new Error("No context menu shown");
  return getMenuItemsFromElement(el).filter(isMenuItem);
}

/** A menu item's text, read through the coloured span the entry that starts is drawn in. */
function itemText(item: MenuItemElement): unknown {
  const child = item.props.children;
  if (typeof child === "object" && child !== null && "props" in child) {
    return (child as ReactElement<{ children?: unknown }>).props.children;
  }
  return child;
}

async function openCoreMenuAndGetItems(_appId: number): Promise<MenuItemElement[]> {
  const btn = document.querySelector('button[title="Emulator Core"]') as HTMLButtonElement | null;
  if (!btn) throw new Error("Emulator Core button not found");
  vi.mocked(showContextMenu).mockClear();
  act(() => {
    btn.click();
  });
  const calls = vi.mocked(showContextMenu).mock.calls;
  const el = calls[calls.length - 1]?.[0] as ReactElement | undefined;
  if (!el) throw new Error("No context menu shown");
  // Core menu has: 1 disabled compat note + separator + Use System Override
  // MenuItem + separator + N core MenuItems (separators dropped by isMenuItem).
  // (#211)
  return getMenuItemsFromElement(el).filter(isMenuItem);
}
