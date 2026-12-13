import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import * as backend from "../api/backend";
import { HostTransportError } from "../api/host";
import * as artwork from "./artwork";
import { mountPruneLeaseOwner, PruneLeaseAdmissionCancelled, releasePruneLeasesByOwner } from "./pruneLease";
import * as toast from "./toast";
import { executeSgdbCandidateSearch, executeSgdbSelectionApply } from "./sgdbGamePicker";
import {
  SGDB_PICKER_GENERIC_SEARCH_ERROR,
  SGDB_PICKER_APPLY_FAILED,
  SGDB_PICKER_APPLY_ARTWORK_FAILED,
} from "./sgdbPickerWording";

vi.mock("./artwork", () => ({
  applyAutomaticArtwork: vi.fn(),
  applySteamGridDbCover: vi.fn(),
}));

vi.mock("./toast", () => ({
  showToast: vi.fn(),
}));

const LEASE_OWNER = "picker-owner:1000";

const BASE_APPLY_OPTS = {
  romId: 42,
  appId: 1000,
  selectedId: 777,
  leaseOwner: LEASE_OWNER,
  tag: "PickerTest",
};

describe("sgdbGamePicker", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mountPruneLeaseOwner(LEASE_OWNER);
    vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(4);
    vi.mocked(artwork.applySteamGridDbCover).mockResolvedValue(true);
    vi.mocked(backend.applySgdbGameId).mockResolvedValue({ success: true });
    vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: true, games: [] });
    vi.mocked(backend.debugLog).mockResolvedValue(undefined);
  });

  afterEach(async () => {
    await releasePruneLeasesByOwner(LEASE_OWNER);
  });

  describe("executeSgdbCandidateSearch", () => {
    it("returns candidate games on successful search with results", async () => {
      const candidates: backend.SgdbCandidate[] = [
        { id: 1, name: "Super Mario Bros.", release_year: 1985, thumb_url: "https://x/mario.png" },
      ];
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: true, games: candidates });

      const result = await executeSgdbCandidateSearch("Mario", "PickerTest");
      expect(result).toEqual({ success: true, games: candidates });
      expect(backend.searchSgdbGames).toHaveBeenCalledExactlyOnceWith("Mario");
      expect(backend.debugLog).not.toHaveBeenCalled();
    });

    it("returns an empty candidate list when search succeeds with zero games", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: true, games: [] });

      const result = await executeSgdbCandidateSearch("Nonexistent", "PickerTest");
      expect(result).toEqual({ success: true, games: [] });
      expect(backend.searchSgdbGames).toHaveBeenCalledExactlyOnceWith("Nonexistent");
    });

    it("returns endpoint failure message when search response is unsuccessful", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: false,
        reason: "server_unreachable",
        message: "Could not reach SteamGridDB",
      });

      const result = await executeSgdbCandidateSearch("Zelda", "PickerTest");
      expect(result).toEqual({ success: false, error: "Could not reach SteamGridDB" });
    });

    it("catches search rejection, logs with caller tag, and returns generic error", async () => {
      vi.mocked(backend.searchSgdbGames).mockRejectedValue(new Error("network failure"));

      const result = await executeSgdbCandidateSearch("Metroid", "CustomTag");
      expect(result).toEqual({ success: false, error: SGDB_PICKER_GENERIC_SEARCH_ERROR });
      expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
        "CustomTag: searchSgdbGames rejected: Error: network failure",
      );
    });
  });

  describe("executeSgdbSelectionApply", () => {
    it("persists game ID, applies artwork before cover, toasts count, and returns applied outcome", async () => {
      const outcome = await executeSgdbSelectionApply(BASE_APPLY_OPTS);

      expect(backend.applySgdbGameId).toHaveBeenCalledExactlyOnceWith(42, 777);
      expect(artwork.applyAutomaticArtwork).toHaveBeenCalledExactlyOnceWith(42, 1000);
      expect(artwork.applySteamGridDbCover).toHaveBeenCalledExactlyOnceWith(42, 1000);
      const [slotsOrder] = vi.mocked(artwork.applyAutomaticArtwork).mock.invocationCallOrder;
      const [coverOrder] = vi.mocked(artwork.applySteamGridDbCover).mock.invocationCallOrder;
      expect(slotsOrder).toBeLessThan(coverOrder ?? 0);
      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith("Artwork refreshed (4/4 images applied)");
      expect(backend.debugLog).not.toHaveBeenCalled();
      expect(outcome).toEqual({ status: "applied", applied: 4 });
    });

    it("logs a rejected SteamGridDB cover with caller tag and still returns applied outcome", async () => {
      vi.mocked(artwork.applySteamGridDbCover).mockRejectedValue(new Error("cover error"));

      const outcome = await executeSgdbSelectionApply({ ...BASE_APPLY_OPTS, tag: "TestTag" });

      expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
        "TestTag: applySteamGridDbCover rejected: Error: cover error",
      );
      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith("Artwork refreshed (4/4 images applied)");
      expect(outcome).toEqual({ status: "applied", applied: 4 });
    });

    it("toasts endpoint failure message and stops when applySgdbGameId returns endpoint failure", async () => {
      vi.mocked(backend.applySgdbGameId).mockResolvedValue({
        success: false,
        reason: "prune_active",
        message: "Cleanup in progress",
      });

      const outcome = await executeSgdbSelectionApply(BASE_APPLY_OPTS);

      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith("Cleanup in progress");
      expect(artwork.applyAutomaticArtwork).not.toHaveBeenCalled();
      expect(artwork.applySteamGridDbCover).not.toHaveBeenCalled();
      expect(backend.debugLog).not.toHaveBeenCalled();
      expect(outcome).toEqual({ status: "failed" });
    });

    it("catches applySgdbGameId rejection, logs with caller tag, toasts failure, and stops", async () => {
      vi.mocked(backend.applySgdbGameId).mockRejectedValue(new Error("disk error"));

      const outcome = await executeSgdbSelectionApply({ ...BASE_APPLY_OPTS, tag: "TestTag" });

      expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith("TestTag: applySgdbGameId rejected: Error: disk error");
      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith(SGDB_PICKER_APPLY_FAILED);
      expect(artwork.applyAutomaticArtwork).not.toHaveBeenCalled();
      expect(artwork.applySteamGridDbCover).not.toHaveBeenCalled();
      expect(outcome).toEqual({ status: "failed" });
    });

    it.each([
      ["a generic error", new Error("artwork error"), SGDB_PICKER_APPLY_ARTWORK_FAILED],
      [
        "a backend exception",
        new HostTransportError("backend_exception", "KeyError"),
        SGDB_PICKER_APPLY_ARTWORK_FAILED,
      ],
      [
        "a lost connection",
        new HostTransportError("connection_lost", "closed"),
        `${SGDB_PICKER_APPLY_ARTWORK_FAILED}: the connection to Tender's backend was lost.`,
      ],
      [
        "a stranded panel",
        new HostTransportError("stranded_panel", "Tender was restarted — restart Steam to use it again."),
        "Tender was restarted — restart Steam to use it again.",
      ],
    ])(
      "catches applyAutomaticArtwork rejection (%s), logs with tag, still runs cover, and toasts failure",
      async (_label, error, expectedToast) => {
        vi.mocked(artwork.applyAutomaticArtwork).mockRejectedValue(error);

        const outcome = await executeSgdbSelectionApply({ ...BASE_APPLY_OPTS, tag: "TestTag" });

        expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(`TestTag: applyAutomaticArtwork rejected: ${error}`);
        expect(artwork.applySteamGridDbCover).toHaveBeenCalledExactlyOnceWith(42, 1000);
        expect(toast.showToast).toHaveBeenCalledExactlyOnceWith(expectedToast);
        expect(outcome).toEqual({ status: "applied", applied: 0, failure: expectedToast });
      },
    );

    it.each([
      [
        "PruneLeaseAdmissionCancelled",
        () => {
          vi.mocked(artwork.applyAutomaticArtwork).mockRejectedValueOnce(new PruneLeaseAdmissionCancelled("cancelled"));
        },
        BASE_APPLY_OPTS.leaseOwner,
        "TestTag: the artwork apply was cancelled: Error: cancelled",
      ],
      [
        "mid-apply leaseOwner release",
        () => {
          vi.mocked(artwork.applyAutomaticArtwork).mockImplementationOnce(async () => {
            await releasePruneLeasesByOwner(LEASE_OWNER);
            throw new Error("io");
          });
        },
        BASE_APPLY_OPTS.leaseOwner,
        "TestTag: the artwork apply was cancelled: Error: io",
      ],
      [
        "unmounted leaseOwner while another owner is mounted",
        () => {
          vi.mocked(artwork.applyAutomaticArtwork).mockRejectedValueOnce(new Error("boom"));
        },
        "unmounted-owner:1000",
        "TestTag: the artwork apply was cancelled: Error: boom",
      ],
    ])("cancels silently and skips cover on %s", async (_label, arrange, leaseOwner, expectedLog) => {
      arrange();

      const outcome = await executeSgdbSelectionApply({ ...BASE_APPLY_OPTS, leaseOwner, tag: "TestTag" });

      expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(expectedLog);
      expect(artwork.applySteamGridDbCover).not.toHaveBeenCalled();
      expect(toast.showToast).not.toHaveBeenCalled();
      expect(outcome).toEqual({ status: "cancelled" });
    });

    it("handles applyAutomaticArtwork returning -1 (missing API key toast)", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(-1);

      const outcome = await executeSgdbSelectionApply(BASE_APPLY_OPTS);

      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith("Set a SteamGridDB API key in Settings first");
      expect(outcome).toEqual({ status: "applied", applied: -1 });
    });

    it("handles applyAutomaticArtwork returning 0 (no artwork available toast)", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(0);

      const outcome = await executeSgdbSelectionApply(BASE_APPLY_OPTS);

      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith("No artwork available for this game");
      expect(outcome).toEqual({ status: "applied", applied: 0 });
      expect("failure" in outcome).toBe(false);
    });

    it("handles applyAutomaticArtwork returning an EndpointFailure", async () => {
      const failure: backend.EndpointFailure = {
        success: false,
        reason: "prune_active",
        message: "Cleanup in progress",
      };
      vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(failure);

      const outcome = await executeSgdbSelectionApply(BASE_APPLY_OPTS);

      expect(toast.showToast).toHaveBeenCalledExactlyOnceWith("Cleanup in progress");
      expect(outcome).toEqual({ status: "applied", applied: failure });
    });
  });
});
