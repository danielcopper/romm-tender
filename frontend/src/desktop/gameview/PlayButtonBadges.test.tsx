import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { PlayButtonBadges } from "./PlayButtonBadges";
import * as achievementsModalRequest from "./achievementsModalRequest";
import * as backend from "../../api/backend";
import { BIOS_MISSING_RED } from "../../utils/biosColor";
import { clearMigration, setMigrationStatus } from "../../utils/migrationStore";
import * as playtimeReconcile from "../../utils/playtimeReconcile";
import type { GameDetailState } from "../../utils/gameDetailStore";
import type { SaveSetupInfo, SaveStatus, SaveSyncAvailability } from "../../types";

vi.mock("./achievementsModalRequest", () => ({
  requestOpenAchievementsModal: vi.fn(),
}));

vi.mock("../../api/backend", () => ({
  getSaveSetupInfo: vi.fn(),
  getSaveSyncAvailability: vi.fn(),
  isSaveTrackingConfigured: vi.fn(),
  logWarn: vi.fn(),
}));

vi.mock("../../utils/playtimeReconcile", () => ({
  useGamePlaytime: vi.fn(),
}));

const APP_ID = 123;
const ROM_ID = 100;

type DetailWithoutSaveStatus = Omit<GameDetailState, "saveStatus">;

function detail(overrides: Partial<DetailWithoutSaveStatus> = {}): DetailWithoutSaveStatus {
  return {
    romId: ROM_ID,
    installed: true,
    downloadSizeBytes: null,
    raId: null,
    achievementEarned: 0,
    achievementTotal: 0,
    saveSyncEnabled: false,
    saveSyncStatus: null,
    saveSyncLabel: "",
    saveSyncCheckedAt: null,
    biosRequiredMissing: false,
    biosLabel: "",
    ...overrides,
  } as DetailWithoutSaveStatus;
}

const SETUP_TO_CHOOSE: SaveSetupInfo = {
  has_local_saves: true,
  local_files: [],
  server_slots: [],
  default_slot: "default",
  slot_confirmed: false,
  active_slot: null,
  recommended_action: "show_wizard",
};

const SYNCS: SaveSyncAvailability = { available: true, installed: true, established: true, emulator_label: null };

const REFUSED: SaveSyncAvailability = {
  ...SYNCS,
  available: false,
  reason: "save_shape_unsupported",
  message: "Save sync is unavailable: this emulator keeps one save card that all games share.",
  short_message: "Shared save",
};

function draw(d: DetailWithoutSaveStatus, { saveStatus = null as SaveStatus | null, isOffline = false } = {}) {
  return <PlayButtonBadges appId={APP_ID} detail={d} saveStatus={saveStatus} isOffline={isOffline} />;
}

function dataChanged(romId?: number): void {
  const eventDetail = romId === undefined ? { type: "save_sync" } : { type: "save_sync", rom_id: romId };
  act(() => {
    globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: eventDetail }));
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  clearMigration();
  vi.mocked(playtimeReconcile.useGamePlaytime).mockReturnValue({
    lastPlayed: "Yesterday",
    playtime: "2h 30m",
    steamPlaytime: "2.5 hours",
  });
  vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue({
    configured: true,
    active_slot: "slot1",
    setup_needed: false,
  });
  vi.mocked(backend.getSaveSetupInfo).mockResolvedValue(SETUP_TO_CHOOSE);
  vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(SYNCS);
});

describe("PlayButtonBadges", () => {
  describe("playtime", () => {
    it("asks for this app's and this ROM's and draws both", () => {
      render(draw(detail()));

      expect(playtimeReconcile.useGamePlaytime).toHaveBeenCalledWith(APP_ID, ROM_ID, "DesktopPlayButtonBadges");
      expect(screen.getByText("LAST PLAYED")).toBeInTheDocument();
      expect(screen.getByText("Yesterday")).toBeInTheDocument();
      expect(screen.getByText("PLAY TIME")).toBeInTheDocument();
      expect(screen.getByText("2.5 hours")).toBeInTheDocument();
    });

    it("draws no play time at none, whatever Big Picture's words say", () => {
      vi.mocked(playtimeReconcile.useGamePlaytime).mockReturnValue({
        lastPlayed: "Yesterday",
        playtime: "None",
        steamPlaytime: "",
      });
      render(draw(detail()));

      expect(screen.queryByText("PLAY TIME")).not.toBeInTheDocument();
      expect(screen.queryByText("None")).not.toBeInTheDocument();
    });

    it("draws neither where it has no words", () => {
      vi.mocked(playtimeReconcile.useGamePlaytime).mockReturnValue({ lastPlayed: "", playtime: "", steamPlaytime: "" });
      render(draw(detail()));

      expect(screen.queryByText("LAST PLAYED")).not.toBeInTheDocument();
      expect(screen.queryByText("PLAY TIME")).not.toBeInTheDocument();
    });
  });

  describe("space required", () => {
    const SIZE = 1024 * 1024 * 50;

    it("is drawn for a game not on this device", () => {
      render(draw(detail({ installed: false, downloadSizeBytes: SIZE })));

      expect(screen.getByText("SPACE REQUIRED")).toBeInTheDocument();
      expect(screen.getByText("50.0 MB")).toBeInTheDocument();
    });

    it("is not drawn once the game is on this device", () => {
      render(draw(detail({ installed: true, downloadSizeBytes: SIZE })));
      expect(screen.queryByText("SPACE REQUIRED")).not.toBeInTheDocument();
    });

    it.each([null, 0])("is not drawn for a size of %s", (downloadSizeBytes) => {
      render(draw(detail({ installed: false, downloadSizeBytes })));
      expect(screen.queryByText("SPACE REQUIRED")).not.toBeInTheDocument();
    });
  });

  describe("save sync", () => {
    it("draws its label and dot in the helper's tone", async () => {
      render(draw(detail({ saveSyncEnabled: true, saveSyncStatus: "conflict", saveSyncLabel: "Conflict" })));
      await act(async () => {});

      const badge = screen.getByText("SAVE SYNC").closest(".tender-desktop-save-sync")!;
      expect(screen.getByText("Save conflict")).toBeInTheDocument();
      expect(badge.querySelector(".tender-desktop-badge-dot")).toHaveStyle({ backgroundColor: "#d4a72c" });
    });

    it("says it is off with save sync off", () => {
      render(draw(detail()));

      expect(screen.getByText("Disabled")).toBeInTheDocument();
    });

    it("judges by the save status it is handed, never the one left in the detail", async () => {
      const anotherVersions = { rom_id: 99, files: [], conflicts: [{}] } as unknown as SaveStatus;
      render(draw({ ...detail({ saveSyncEnabled: true }), saveStatus: anotherVersions } as GameDetailState));
      await act(async () => {});

      expect(screen.getByText("Not checked")).toBeInTheDocument();
    });

    it("dispatches romm_tab_switch for saves when pressed", async () => {
      const events: unknown[] = [];
      const onSwitch = (e: Event) => events.push((e as CustomEvent).detail);
      globalThis.addEventListener("romm_tab_switch", onSwitch);
      try {
        render(draw(detail()));
        await act(async () => {});

        screen.getByRole("button", { name: /SAVE SYNC/ }).click();

        expect(events).toEqual([{ tab: "saves" }]);
      } finally {
        globalThis.removeEventListener("romm_tab_switch", onSwitch);
      }
    });
  });

  describe("whether the game's saves sync", () => {
    const ENABLED = detail({ saveSyncEnabled: true, saveSyncStatus: "none", saveSyncLabel: "No saves" });

    it("says why they do not, in grey", async () => {
      vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(REFUSED);
      render(draw(ENABLED));

      expect(await screen.findByText("Shared save")).toBeInTheDocument();
      const badge = screen.getByText("SAVE SYNC").closest(".tender-desktop-save-sync")!;
      expect(badge.querySelector(".tender-desktop-badge-dot")).toHaveStyle({ backgroundColor: "#8f98a0" });
    });

    it("leaves the store's verdict where they do", async () => {
      render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledWith(ROM_ID));
      await act(async () => {});

      expect(screen.getByText("No saves")).toBeInTheDocument();
    });

    it.each([
      ["with save sync off", detail(), false],
      ["for a game not on this device", detail({ saveSyncEnabled: true, installed: false }), false],
      ["while RomM is offline", ENABLED, true],
    ])("is not asked %s", (_name, d, isOffline) => {
      render(draw(d, { isOffline }));

      expect(backend.getSaveSyncAvailability).not.toHaveBeenCalled();
    });

    it("is asked once a download finishes or RomM comes back online", async () => {
      const { rerender } = render(draw(detail({ saveSyncEnabled: true, installed: false })));
      expect(backend.getSaveSyncAvailability).not.toHaveBeenCalled();

      rerender(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(1));

      rerender(draw(ENABLED, { isOffline: true }));
      rerender(draw(ENABLED, { isOffline: false }));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(2));
    });

    it.each([
      ["the emulator sources changing", { type: "emulator_sources" }],
      ["a platform's core changing", { type: "core_changed", platform_fs_slug: "psx" }],
      ["this ROM's save sync", { type: "save_sync", rom_id: ROM_ID }],
      ["a save sync that names no ROM", { type: "save_sync" }],
    ])("is asked again on %s", async (_name, eventDetail) => {
      render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(1));

      act(() => {
        globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: eventDetail }));
      });

      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(2));
    });

    it("is not asked again on another ROM's save sync, or on another change", async () => {
      render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(1));

      dataChanged(ROM_ID + 1);
      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", { detail: { type: "metadata", rom_id: ROM_ID } }),
        );
      });
      await act(async () => {});

      expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(1);
    });

    it("does not stand for a game since uninstalled, or after a reinstall before the new read lands", async () => {
      vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(REFUSED);
      const { rerender } = render(draw(ENABLED));
      await screen.findByText("Shared save");

      rerender(draw({ ...ENABLED, installed: false }));

      expect(screen.queryByText("Shared save")).not.toBeInTheDocument();
      expect(screen.getByText("No saves")).toBeInTheDocument();

      vi.mocked(backend.getSaveSyncAvailability).mockReturnValue(new Promise<SaveSyncAvailability>(() => undefined));
      rerender(draw(ENABLED));
      await act(async () => {});

      expect(screen.queryByText("Shared save")).not.toBeInTheDocument();
      expect(screen.getByText("No saves")).toBeInTheDocument();
    });

    it("does not stand for the next version once the page has switched", async () => {
      vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(REFUSED);
      const { rerender } = render(draw(ENABLED));
      await screen.findByText("Shared save");

      vi.mocked(backend.getSaveSyncAvailability).mockReturnValue(new Promise<SaveSyncAvailability>(() => undefined));
      rerender(draw({ ...ENABLED, romId: ROM_ID + 1 }));
      await act(async () => {});

      expect(screen.queryByText("Shared save")).not.toBeInTheDocument();
      expect(screen.getByText("No saves")).toBeInTheDocument();
    });

    it("drops an answer that lands after the page switched version", async () => {
      let answerTheOldVersion: (info: SaveSyncAvailability) => void = () => undefined;
      vi.mocked(backend.getSaveSyncAvailability).mockReturnValueOnce(
        new Promise<SaveSyncAvailability>((resolve) => {
          answerTheOldVersion = resolve;
        }),
      );
      const { rerender } = render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledWith(ROM_ID));

      vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(SYNCS);
      rerender(draw({ ...ENABLED, romId: ROM_ID + 1 }));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledWith(ROM_ID + 1));
      await act(async () => {
        answerTheOldVersion(REFUSED);
      });

      expect(screen.queryByText("Shared save")).not.toBeInTheDocument();
    });

    it("leaves the next version's answer standing when the old version's lands", async () => {
      let answerTheOldVersion: (info: SaveSyncAvailability) => void = () => undefined;
      vi.mocked(backend.getSaveSyncAvailability).mockReturnValueOnce(
        new Promise<SaveSyncAvailability>((resolve) => {
          answerTheOldVersion = resolve;
        }),
      );
      const { rerender } = render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledWith(ROM_ID));

      vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(REFUSED);
      rerender(draw({ ...ENABLED, romId: ROM_ID + 1 }));
      await screen.findByText("Shared save");
      await act(async () => {
        answerTheOldVersion(SYNCS);
      });

      expect(screen.getByText("Shared save")).toBeInTheDocument();
    });

    it("keeps to the newer of two reads for one ROM", async () => {
      let answerTheFirst: (info: SaveSyncAvailability) => void = () => undefined;
      vi.mocked(backend.getSaveSyncAvailability)
        .mockReturnValueOnce(
          new Promise<SaveSyncAvailability>((resolve) => {
            answerTheFirst = resolve;
          }),
        )
        .mockResolvedValue(SYNCS);
      render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(1));

      dataChanged(ROM_ID);
      await waitFor(() => expect(backend.getSaveSyncAvailability).toHaveBeenCalledTimes(2));
      await act(async () => {
        answerTheFirst(REFUSED);
      });

      expect(screen.getByText("No saves")).toBeInTheDocument();
      expect(screen.queryByText("Shared save")).not.toBeInTheDocument();
    });

    it("logs a read that failed and makes no claim", async () => {
      vi.mocked(backend.getSaveSyncAvailability).mockRejectedValue(new Error("gone"));
      render(draw(ENABLED));

      await waitFor(() =>
        expect(backend.logWarn).toHaveBeenCalledWith(
          "DesktopPlayButtonBadges: save sync availability read for romId=100 failed: Error: gone",
        ),
      );
      expect(screen.getByText("No saves")).toBeInTheDocument();
    });

    it("holds no answer once a re-read fails, rather than the one from before", async () => {
      vi.mocked(backend.getSaveSyncAvailability).mockResolvedValue(REFUSED);
      render(draw(ENABLED));
      await screen.findByText("Shared save");

      vi.mocked(backend.getSaveSyncAvailability).mockRejectedValue(new Error("gone"));
      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", { detail: { type: "core_changed", platform_fs_slug: "psx" } }),
        );
      });

      expect(await screen.findByText("No saves")).toBeInTheDocument();
      expect(screen.queryByText("Shared save")).not.toBeInTheDocument();
    });
  });

  describe("how long ago a sync was", () => {
    afterEach(() => {
      vi.useRealTimers();
    });

    it("moves on while the page stays open", async () => {
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      vi.setSystemTime(new Date("2026-11-06T12:00:00Z"));
      render(
        draw(
          detail({
            saveSyncEnabled: true,
            saveSyncStatus: "synced",
            saveSyncLabel: "5m ago",
            saveSyncCheckedAt: "2026-11-06T11:55:00Z",
          }),
        ),
      );
      await act(async () => {});
      expect(screen.getByText("Synced 5m ago")).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(60_000);
      });

      expect(screen.getByText("Synced 6m ago")).toBeInTheDocument();
    });

    it("moves on while RomM is offline, over the save status's own time", () => {
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      vi.setSystemTime(new Date("2026-11-06T12:00:00Z"));
      const saveStatus = {
        rom_id: ROM_ID,
        files: [{ local_path: "/saves/game.srm", last_sync_at: "2026-11-06T11:55:00Z" }],
      } as unknown as SaveStatus;
      render(
        draw(detail({ saveSyncEnabled: true, saveSyncStatus: "none", saveSyncLabel: "Server unreachable" }), {
          saveStatus,
          isOffline: true,
        }),
      );
      expect(screen.getByText("Synced 5m ago")).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(60_000);
      });

      expect(screen.getByText("Synced 6m ago")).toBeInTheDocument();
    });

    it("keeps no timer with save sync off", () => {
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      render(draw(detail({ saveSyncEnabled: false })));

      expect(vi.getTimerCount()).toBe(0);
    });

    it("stops its timer once save sync goes off", async () => {
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      const { rerender } = render(draw(detail({ saveSyncEnabled: true })));
      await act(async () => {});
      expect(vi.getTimerCount()).toBe(1);

      rerender(draw(detail({ saveSyncEnabled: false })));

      expect(vi.getTimerCount()).toBe(0);
    });

    it("stops its timer once the row is gone", async () => {
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      const { unmount } = render(draw(detail({ saveSyncEnabled: true })));
      await act(async () => {});
      expect(vi.getTimerCount()).toBe(1);

      unmount();

      expect(vi.getTimerCount()).toBe(0);
    });

    it("keeps the store's label, in amber, where its time cannot be read", async () => {
      render(
        draw(
          detail({
            saveSyncEnabled: true,
            saveSyncStatus: "synced",
            saveSyncLabel: "Not synced",
            saveSyncCheckedAt: "not a time",
          }),
        ),
      );
      await act(async () => {});

      const badge = screen.getByText("SAVE SYNC").closest(".tender-desktop-save-sync")!;
      expect(badge).toHaveTextContent(/^SAVE SYNCNot synced$/);
      expect(badge.querySelector(".tender-desktop-badge-dot")).toHaveStyle({ backgroundColor: "#d4a72c" });
    });

    it("keeps a label the store was told, with no time behind it", async () => {
      render(
        draw(
          detail({
            saveSyncEnabled: true,
            saveSyncStatus: "synced",
            saveSyncLabel: "Not synced",
            saveSyncCheckedAt: null,
          }),
        ),
      );
      await act(async () => {});

      expect(screen.getByText("Not synced")).toBeInTheDocument();
    });
  });

  describe("the slot setup", () => {
    const ENABLED = detail({ saveSyncEnabled: true });

    it("is said once the backend says one is needed", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue({
        configured: false,
        active_slot: null,
        setup_needed: true,
      });
      render(draw(ENABLED));

      expect(await screen.findByText("Slot not confirmed")).toBeInTheDocument();
      expect(backend.getSaveSetupInfo).toHaveBeenCalledWith(ROM_ID);
    });

    it("does not ask RomM where none is needed", async () => {
      render(draw(ENABLED));

      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledWith(ROM_ID));
      await act(async () => {});
      expect(backend.getSaveSetupInfo).not.toHaveBeenCalled();
    });

    it.each([
      ["with save sync off", detail(), false],
      ["for a game not on this device", detail({ saveSyncEnabled: true, installed: false }), false],
      ["while RomM is offline", ENABLED, true],
    ])("is not asked %s", (_name, d, isOffline) => {
      render(draw(d, { isOffline }));

      expect(backend.isSaveTrackingConfigured).not.toHaveBeenCalled();
    });

    it("is asked once a download finishes or RomM comes back online", async () => {
      const { rerender } = render(draw(detail({ saveSyncEnabled: true, installed: false })));
      expect(backend.isSaveTrackingConfigured).not.toHaveBeenCalled();

      rerender(draw(ENABLED));
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1));

      rerender(draw(ENABLED, { isOffline: true }));
      rerender(draw(ENABLED, { isOffline: false }));
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(2));
    });

    it("does not lend its local-save answer to the offline badge once RomM goes offline, or when back online before the new read lands", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue({
        configured: false,
        active_slot: null,
        setup_needed: true,
      });
      const { rerender } = render(draw(ENABLED));
      await screen.findByText("Slot not confirmed");

      rerender(draw(ENABLED, { isOffline: true }));

      expect(screen.getByText("RomM unavailable")).toBeInTheDocument();

      vi.mocked(backend.isSaveTrackingConfigured).mockReturnValue(
        new Promise<{ configured: boolean; active_slot: string | null; setup_needed: boolean }>(() => undefined),
      );
      rerender(draw(ENABLED, { isOffline: false }));
      await act(async () => {});

      expect(screen.queryByText("Slot not confirmed")).not.toBeInTheDocument();
      expect(screen.getByText("Not checked")).toBeInTheDocument();
    });

    it("is asked again on this ROM's save sync, and on one that names no ROM", async () => {
      render(draw(ENABLED));
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1));

      dataChanged(ROM_ID);
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(2));

      dataChanged();
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(3));
    });

    it.each([
      ["the emulator sources changing", { type: "emulator_sources" }],
      ["a platform's core changing", { type: "core_changed", platform_fs_slug: "psx" }],
    ])("is asked again on %s", async (_name, eventDetail) => {
      render(draw(ENABLED));
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1));

      act(() => {
        globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: eventDetail }));
      });

      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(2));
    });

    it("is not asked again on another ROM's save sync, or on another change", async () => {
      render(draw(ENABLED));
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1));

      dataChanged(ROM_ID + 1);
      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_data_changed", { detail: { type: "metadata", rom_id: ROM_ID } }),
        );
      });
      await act(async () => {});

      expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1);
    });

    it("no longer listens once unmounted", async () => {
      const { unmount } = render(draw(ENABLED));
      await waitFor(() => expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1));
      unmount();

      dataChanged(ROM_ID);

      expect(backend.isSaveTrackingConfigured).toHaveBeenCalledTimes(1);
    });

    const SETUP_NEEDED = { configured: false, active_slot: null, setup_needed: true };

    it("does not stand for the next version once the page has switched", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      const { rerender } = render(draw(ENABLED));
      await screen.findByText("Slot not confirmed");

      vi.mocked(backend.getSaveSetupInfo).mockReturnValue(new Promise<SaveSetupInfo>(() => undefined));
      rerender(draw(detail({ saveSyncEnabled: true, romId: ROM_ID + 1 })));
      await act(async () => {});

      expect(screen.getByText("Not checked")).toBeInTheDocument();
    });

    it("drops an answer that lands after the page switched version", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      let answerTheOldVersion: (info: SaveSetupInfo) => void = () => undefined;
      vi.mocked(backend.getSaveSetupInfo).mockReturnValueOnce(
        new Promise<SaveSetupInfo>((resolve) => {
          answerTheOldVersion = resolve;
        }),
      );
      const { rerender } = render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledWith(ROM_ID));

      vi.mocked(backend.getSaveSetupInfo).mockResolvedValue({ ...SETUP_TO_CHOOSE, slot_confirmed: true });
      rerender(draw(detail({ saveSyncEnabled: true, romId: ROM_ID + 1 })));
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledWith(ROM_ID + 1));
      await act(async () => {
        answerTheOldVersion(SETUP_TO_CHOOSE);
      });

      expect(screen.queryByText("Slot not confirmed")).not.toBeInTheDocument();
    });

    it("leaves the next version's answer standing when the old version's lands", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      let answerTheOldVersion: (info: SaveSetupInfo) => void = () => undefined;
      vi.mocked(backend.getSaveSetupInfo).mockReturnValueOnce(
        new Promise<SaveSetupInfo>((resolve) => {
          answerTheOldVersion = resolve;
        }),
      );
      const { rerender } = render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledWith(ROM_ID));

      vi.mocked(backend.getSaveSetupInfo).mockResolvedValue(SETUP_TO_CHOOSE);
      rerender(draw(detail({ saveSyncEnabled: true, romId: ROM_ID + 1 })));
      await screen.findByText("Slot not confirmed");
      await act(async () => {
        answerTheOldVersion({ ...SETUP_TO_CHOOSE, slot_confirmed: true });
      });

      expect(screen.getByText("Slot not confirmed")).toBeInTheDocument();
    });

    it("keeps to the newer of two reads for one ROM", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      let answerTheFirst: (info: SaveSetupInfo) => void = () => undefined;
      vi.mocked(backend.getSaveSetupInfo)
        .mockReturnValueOnce(
          new Promise<SaveSetupInfo>((resolve) => {
            answerTheFirst = resolve;
          }),
        )
        .mockResolvedValue({ ...SETUP_TO_CHOOSE, slot_confirmed: true });
      render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledTimes(1));

      dataChanged(ROM_ID);
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledTimes(2));
      await act(async () => {
        answerTheFirst(SETUP_TO_CHOOSE);
      });

      expect(screen.getByText("Not checked")).toBeInTheDocument();
      expect(screen.queryByText("Slot not confirmed")).not.toBeInTheDocument();
    });

    it("logs a read that failed and says nothing about a slot", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockRejectedValue(new Error("gone"));
      render(draw(ENABLED));

      await waitFor(() =>
        expect(backend.logWarn).toHaveBeenCalledWith(
          "DesktopPlayButtonBadges: save setup read for romId=100 failed: Error: gone",
        ),
      );
      expect(screen.getByText("Not checked")).toBeInTheDocument();
    });

    it("holds no answer once a re-read fails, rather than the one from before", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      render(draw(ENABLED));
      await screen.findByText("Slot not confirmed");

      vi.mocked(backend.getSaveSetupInfo).mockRejectedValue(new Error("gone"));
      dataChanged(ROM_ID);

      expect(await screen.findByText("Not checked")).toBeInTheDocument();
    });

    it("takes nothing back for a failure that lands after a newer read answered", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      let failTheFirst: (reason: Error) => void = () => undefined;
      vi.mocked(backend.getSaveSetupInfo)
        .mockReturnValueOnce(
          new Promise<SaveSetupInfo>((_resolve, reject) => {
            failTheFirst = reject;
          }),
        )
        .mockResolvedValue(SETUP_TO_CHOOSE);
      render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledTimes(1));

      dataChanged(ROM_ID);
      await screen.findByText("Slot not confirmed");
      await act(async () => {
        failTheFirst(new Error("gone"));
      });

      expect(screen.getByText("Slot not confirmed")).toBeInTheDocument();
    });

    it("takes nothing from the next version for a failure from before the switch", async () => {
      vi.mocked(backend.isSaveTrackingConfigured).mockResolvedValue(SETUP_NEEDED);
      let failTheOldVersion: (reason: Error) => void = () => undefined;
      vi.mocked(backend.getSaveSetupInfo).mockReturnValueOnce(
        new Promise<SaveSetupInfo>((_resolve, reject) => {
          failTheOldVersion = reject;
        }),
      );
      const { rerender } = render(draw(ENABLED));
      await waitFor(() => expect(backend.getSaveSetupInfo).toHaveBeenCalledWith(ROM_ID));

      vi.mocked(backend.getSaveSetupInfo).mockResolvedValue(SETUP_TO_CHOOSE);
      rerender(draw(detail({ saveSyncEnabled: true, romId: ROM_ID + 1 })));
      await screen.findByText("Slot not confirmed");
      await act(async () => {
        failTheOldVersion(new Error("gone"));
      });

      expect(screen.getByText("Slot not confirmed")).toBeInTheDocument();
    });
  });

  describe("BIOS", () => {
    it("draws the label with the red dot where required firmware is missing", () => {
      render(draw(detail({ biosRequiredMissing: true, biosLabel: "1/3 required" })));

      expect(screen.getByText("BIOS")).toBeInTheDocument();
      expect(screen.getByText("1/3 required")).toBeInTheDocument();
      const badge = screen.getByText("BIOS").closest(".tender-desktop-bios")!;
      expect(badge.querySelector(".tender-desktop-badge-dot")).toHaveStyle({ backgroundColor: BIOS_MISSING_RED });
    });

    it("is not drawn otherwise", () => {
      render(draw(detail({ biosRequiredMissing: false, biosLabel: "OK" })));

      expect(screen.queryByText("BIOS")).not.toBeInTheDocument();
    });

    it("dispatches romm_tab_switch for bios when pressed", () => {
      const events: unknown[] = [];
      const onSwitch = (e: Event) => events.push((e as CustomEvent).detail);
      globalThis.addEventListener("romm_tab_switch", onSwitch);
      try {
        render(draw(detail({ biosRequiredMissing: true, biosLabel: "Missing" })));

        screen.getByRole("button", { name: /BIOS/ }).click();

        expect(events).toEqual([{ tab: "bios" }]);
      } finally {
        globalThis.removeEventListener("romm_tab_switch", onSwitch);
      }
    });
  });

  describe("achievements", () => {
    it("draws ACHIEVEMENTS with trophy and gameDetailStore counts when raId is set, and hides when null", () => {
      const { rerender } = render(draw(detail({ raId: 1234, achievementEarned: 5, achievementTotal: 10 })));

      expect(screen.getByText("ACHIEVEMENTS")).toBeInTheDocument();
      expect(screen.getByText("\uD83C\uDFC6")).toBeInTheDocument();
      expect(screen.getByText("5/10")).toBeInTheDocument();

      rerender(draw(detail({ raId: null, achievementEarned: 5, achievementTotal: 10 })));
      expect(screen.queryByText("ACHIEVEMENTS")).not.toBeInTheDocument();
    });

    it("draws only the earned count when total is 0", () => {
      render(draw(detail({ raId: 1234, achievementEarned: 3, achievementTotal: 0 })));

      expect(screen.getByText("3")).toBeInTheDocument();
      expect(screen.queryByText("3/0")).not.toBeInTheDocument();
    });

    it("updates counts on romm_achievements_updated for this ROM, ignores other ROMs, and resets on version switch", () => {
      const { rerender } = render(draw(detail({ raId: 1234, achievementEarned: 1, achievementTotal: 10 })));
      expect(screen.getByText("1/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID + 1, earned: 9, total: 9 } }),
        );
      });
      expect(screen.getByText("1/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 7, total: 24 } }),
        );
      });
      expect(screen.getByText("7/24")).toBeInTheDocument();

      rerender(draw(detail({ romId: ROM_ID + 1, raId: 1234, achievementEarned: 2, achievementTotal: 8 })));
      expect(screen.getByText("2/8")).toBeInTheDocument();

      // Switching back before the other version broadcasts must not resurrect the old override.
      rerender(draw(detail({ romId: ROM_ID, raId: 1234, achievementEarned: 1, achievementTotal: 10 })));
      expect(screen.getByText("1/10")).toBeInTheDocument();

      rerender(draw(detail({ romId: ROM_ID + 1, raId: 1234, achievementEarned: 2, achievementTotal: 8 })));
      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID + 1, earned: 5, total: 8 } }),
        );
      });
      expect(screen.getByText("5/8")).toBeInTheDocument();
    });

    it("subscribes to romm_achievements_updated only when romId and raId are present and unsubscribes on unmount", () => {
      const addSpy = vi.spyOn(globalThis, "addEventListener");
      const removeSpy = vi.spyOn(globalThis, "removeEventListener");
      try {
        const { rerender, unmount } = render(draw(detail({ romId: null, raId: 1234 })));
        expect(addSpy.mock.calls.filter(([t]) => t === "romm_achievements_updated")).toHaveLength(0);

        rerender(draw(detail({ romId: ROM_ID, raId: null })));
        expect(addSpy.mock.calls.filter(([t]) => t === "romm_achievements_updated")).toHaveLength(0);

        rerender(draw(detail({ romId: ROM_ID, raId: 1234, achievementEarned: 1, achievementTotal: 10 })));
        const added = addSpy.mock.calls.filter(([t]) => t === "romm_achievements_updated");
        expect(added).toHaveLength(1);
        const listener = added[0]![1];

        act(() => {
          globalThis.dispatchEvent(
            new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 6, total: 10 } }),
          );
        });
        expect(screen.getByText("6/10")).toBeInTheDocument();

        unmount();
        expect(removeSpy).toHaveBeenCalledWith("romm_achievements_updated", listener);
      } finally {
        addSpy.mockRestore();
        removeSpy.mockRestore();
      }
    });

    it("falls back to detail.achievementTotal when override reports total 0, and clears override when raId becomes null", () => {
      const { rerender } = render(draw(detail({ raId: 1234, achievementEarned: 1, achievementTotal: 10 })));

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 4, total: 0 } }),
        );
      });
      expect(screen.getByText("4/10")).toBeInTheDocument();

      rerender(draw(detail({ raId: null, achievementEarned: 1, achievementTotal: 10 })));
      rerender(draw(detail({ raId: 1234, achievementEarned: 1, achievementTotal: 10 })));
      expect(screen.getByText("1/10")).toBeInTheDocument();
    });

    it("draws total or em-dash instead of bare 0 when no counts are cached or romm_achievements_updated reports earned: null", () => {
      const { rerender } = render(draw(detail({ raId: 1234, achievementEarned: 0, achievementTotal: 0 })));
      expect(screen.getByText("\u2014")).toBeInTheDocument();
      expect(screen.queryByText("0")).not.toBeInTheDocument();

      rerender(draw(detail({ raId: 1234, achievementEarned: 0, achievementTotal: 0 }), { isOffline: true }));
      expect(screen.getByText("\u2014")).toBeInTheDocument();
      expect(screen.queryByText("0")).not.toBeInTheDocument();

      rerender(draw(detail({ raId: 1234, achievementEarned: 0, achievementTotal: 0 }), { isOffline: false }));
      expect(screen.getByText("\u2014")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: null, total: 5 } }),
        );
      });
      expect(screen.getByText("5")).toBeInTheDocument();
      expect(screen.queryByText("0")).not.toBeInTheDocument();
      expect(screen.queryByText("0/5")).not.toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: null, total: 0 } }),
        );
      });
      expect(screen.getByText("\u2014")).toBeInTheDocument();
      expect(screen.queryByText("0")).not.toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 2, total: 5 } }),
        );
      });
      expect(screen.getByText("2/5")).toBeInTheDocument();
    });

    it("preserves cached detail counts when offline or when romm_achievements_updated reports earned: null", () => {
      const { rerender } = render(
        draw(detail({ raId: 1234, achievementEarned: 0, achievementTotal: 10 }), { isOffline: true }),
      );
      expect(screen.getByText("0/10")).toBeInTheDocument();

      rerender(draw(detail({ raId: 1234, achievementEarned: 5, achievementTotal: 10 }), { isOffline: true }));
      expect(screen.getByText("5/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: null, total: 0 } }),
        );
      });
      expect(screen.getByText("5/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: null, total: 10 } }),
        );
      });
      expect(screen.getByText("5/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: null, total: 12 } }),
        );
      });
      expect(screen.getByText("5/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 8, total: 10 } }),
        );
      });
      expect(screen.getByText("8/10")).toBeInTheDocument();
    });

    it("calls requestOpenAchievementsModal with romId when pressed, and does nothing when romId is null", () => {
      const { rerender } = render(draw(detail({ raId: 1234, achievementEarned: 1, achievementTotal: 10 })));

      screen.getByRole("button", { name: /ACHIEVEMENTS/ }).click();
      expect(achievementsModalRequest.requestOpenAchievementsModal).toHaveBeenCalledExactlyOnceWith(ROM_ID);

      vi.mocked(achievementsModalRequest.requestOpenAchievementsModal).mockClear();
      rerender(draw(detail({ romId: null, raId: 1234, achievementEarned: 1, achievementTotal: 10 })));
      screen.getByRole("button", { name: /ACHIEVEMENTS/ }).click();
      expect(achievementsModalRequest.requestOpenAchievementsModal).not.toHaveBeenCalled();
    });

    it("hides ACHIEVEMENTS and clears live overrides while a RetroDECK migration is pending", () => {
      render(draw(detail({ raId: 1234, achievementEarned: 5, achievementTotal: 10 })));
      expect(screen.getByText("5/10")).toBeInTheDocument();

      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 7, total: 24 } }),
        );
      });
      expect(screen.getByText("7/24")).toBeInTheDocument();

      act(() => setMigrationStatus({ pending: true }));
      expect(screen.queryByText("ACHIEVEMENTS")).not.toBeInTheDocument();

      // Updates arriving while migration is pending must be ignored.
      act(() => {
        globalThis.dispatchEvent(
          new CustomEvent("romm_achievements_updated", { detail: { romId: ROM_ID, earned: 9, total: 24 } }),
        );
      });

      act(() => clearMigration());
      expect(screen.getByRole("button", { name: /ACHIEVEMENTS/ })).toBeInTheDocument();
      expect(screen.getByText("5/10")).toBeInTheDocument();
    });
  });

  describe("the row", () => {
    function row(container: HTMLElement): HTMLElement {
      return container.querySelector<HTMLElement>(".tender-desktop-badges")!;
    }

    it("stands in one order, whichever badges are drawn", async () => {
      const { container } = render(
        draw(
          detail({
            installed: false,
            downloadSizeBytes: 1024,
            biosRequiredMissing: true,
            biosLabel: "Missing",
            raId: 1234,
          }),
        ),
      );
      await act(async () => {});

      expect(Array.from(row(container).children, (cell) => cell.classList[1])).toEqual([
        "tender-desktop-space-required",
        "tender-desktop-last-played",
        "tender-desktop-playtime",
        "tender-desktop-save-sync",
        "tender-desktop-bios",
        "tender-desktop-achievements",
      ]);
    });

    it("wraps inside a clipped box, so what does not fit leaves from the end", () => {
      const { container } = render(draw(detail()));

      expect(row(container).style.flexWrap).toBe("wrap");
      expect(row(container).style.overflow).toBe("hidden");
      expect(row(container).style.height).toBe("46px");
      expect(row(container).style.minWidth).toMatch(/^0(px)?$/);
    });

    it("never squeezes a badge: one that does not fit leaves whole", () => {
      const { container } = render(draw(detail()));

      for (const cell of row(container).children) expect((cell as HTMLElement).style.flexShrink).toBe("0");
    });

    it("draws a plain value in Steam's colour, and Save Sync and BIOS in their own", () => {
      render(draw(detail({ biosRequiredMissing: true, biosLabel: "Missing" })));

      expect(screen.getByText("Yesterday")).toHaveStyle({ color: "rgba(255, 255, 255, 0.32)" });
      expect(screen.getByText("Disabled").parentElement).toHaveStyle({ color: "#8f98a0" });
      expect(screen.getByText("Missing").parentElement).toHaveStyle({ color: BIOS_MISSING_RED });
    });
  });

  function assertOnlyInteractiveBadges(container: HTMLElement, expectedCount: number, interactiveClasses: string[]) {
    expect(container.querySelectorAll(".tender-desktop-badge-item")).toHaveLength(expectedCount);
    const controls = container.querySelectorAll(
      "[tabindex],[role='button'],button,a[href],input,select,textarea,summary",
    );
    const expectedButtons = interactiveClasses.map((cls) => container.querySelector(`.${cls}`));
    expect(Array.from(controls)).toEqual(expectedButtons);
    const buttonSet = new Set(expectedButtons);
    for (const element of container.querySelectorAll("*")) {
      if (buttonSet.has(element)) continue;
      const propsKey = Object.keys(element).find((key) => key.startsWith("__reactProps"));
      expect(propsKey).toBeDefined();
      const props = (element as unknown as Record<string, object>)[propsKey!]!;
      expect(Object.keys(props).filter((name) => /^on[A-Z]/.test(name))).toEqual([]);
    }
  }

  it.each([
    [
      "SAVE SYNC and BIOS alone when achievements are absent",
      null,
      5,
      ["tender-desktop-save-sync", "tender-desktop-bios"],
    ],
    [
      "SAVE SYNC, BIOS, and ACHIEVEMENTS alone when raId is set",
      1234,
      6,
      ["tender-desktop-save-sync", "tender-desktop-bios", "tender-desktop-achievements"],
    ],
  ])(
    "offers a press on %s: no other badge has a button, tab stop, or React handler",
    async (_label, raId, count, interactive) => {
      const { container } = render(
        draw(
          detail({
            installed: false,
            downloadSizeBytes: 1024,
            saveSyncEnabled: true,
            biosRequiredMissing: true,
            biosLabel: "Missing",
            raId,
          }),
        ),
      );
      await act(async () => {});
      assertOnlyInteractiveBadges(container, count, interactive);
    },
  );
});
