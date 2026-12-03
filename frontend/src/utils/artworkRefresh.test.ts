import { describe, it, expect, vi, beforeEach } from "vitest";
import * as backend from "../api/backend";
import type { ArtworkSlotImage, ArtworkSlotRow, ArtworkSlots } from "../api/backend";
import { HostTransportError } from "../api/host";
import { applyAutomaticArtwork, applyTabSlotImage } from "./artwork";
import { loadArtworkSlots } from "./artworkSlotsStore";
import { CHOOSE_GAME_FIRST } from "./artworkTabWording";
import { showToast } from "./toast";
import * as pruneLease from "./pruneLease";
import { executeRefreshArtwork } from "./artworkRefresh";

vi.mock("../api/backend", () => ({
  refreshCoverArtwork: vi.fn(),
  getSgdbResolution: vi.fn(),
  refreshSgdbArtwork: vi.fn(),
  setArtworkSlotAutomatic: vi.fn(),
  debugLog: vi.fn(),
  isEndpointFailure: vi.fn(
    (x: unknown) =>
      typeof x === "object" && x !== null && "success" in x && (x as { success: boolean }).success === false,
  ),
}));

vi.mock("./artwork", () => ({
  applyAutomaticArtwork: vi.fn(),
  applyTabSlotImage: vi.fn(),
}));

vi.mock("./artworkSlotsStore", () => ({
  loadArtworkSlots: vi.fn(),
}));

vi.mock("./toast", () => ({
  showToast: vi.fn(),
}));

const FAKE_ADMISSION: pruneLease.PruneLeaseAdmission = { owner: "game-detail:999", ownerGeneration: 7 };

vi.mock("./pruneLease", () => ({
  capturePruneLeaseAdmission: vi.fn(() => FAKE_ADMISSION),
  isPruneLeaseCancellation: vi.fn(() => false),
}));

const BASE_OPTS = { romId: 42, appId: 999, leaseOwner: "game-detail:999", tag: "handleRefreshArtwork" };

const SGDB_COVER_IMAGE: ArtworkSlotImage = {
  status: "image",
  base64: "CO==",
  image_id: 6,
  sha256: "sha-cover",
  sgdb_id: 101,
  prune_lease_token: "lease-2",
};

function slot(name: ArtworkSlotRow["slot"], state: ArtworkSlotRow["state"] = "automatic"): ArtworkSlotRow {
  return { slot: name, state, source: "tender", image_id: null, has_choice: false, signature: "" };
}

function slots(over: { sgdbId?: number | null; cover?: ArtworkSlotRow["state"] } = {}): ArtworkSlots {
  const sgdbId = over.sgdbId === undefined ? 101 : over.sgdbId;
  return {
    success: true,
    has_api_key: true,
    game:
      sgdbId === null ? { sgdb_id: null, source: null, name: null } : { sgdb_id: sgdbId, source: "romm", name: "Game" },
    slots: [slot("cover", over.cover ?? "automatic"), slot("grid"), slot("hero"), slot("logo"), slot("icon")],
  };
}

function mockResolvedSgdb(applied = 4, sgdbId = 101): void {
  vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: sgdbId });
  vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
  vi.mocked(applyAutomaticArtwork).mockResolvedValue(applied);
}

async function captureCoverRefreshedEvents(run: () => Promise<void>): Promise<CustomEvent[]> {
  const listener = vi.fn();
  globalThis.addEventListener("romm_data_changed", listener);
  try {
    await run();
    return listener.mock.calls.map((c) => c[0] as CustomEvent).filter((e) => e.detail?.type === "cover_refreshed");
  } finally {
    globalThis.removeEventListener("romm_data_changed", listener);
  }
}

describe("executeRefreshArtwork", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(pruneLease.capturePruneLeaseAdmission).mockReturnValue(FAKE_ADMISSION);
    vi.mocked(pruneLease.isPruneLeaseCancellation).mockReturnValue(false);
    vi.mocked(loadArtworkSlots).mockResolvedValue(slots());
    vi.mocked(applyTabSlotImage).mockResolvedValue("set");
  });

  it("reloads the cover on automatic, hands it to Steam, applies the SteamGridDB slots and toasts the count", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: true,
      message: "Cover refreshed",
      cover_path: "/grid/99p.png",
      prune_lease_token: "lease-1",
    });
    mockResolvedSgdb(4);

    const events = await captureCoverRefreshedEvents(() => executeRefreshArtwork(BASE_OPTS));

    expect(pruneLease.capturePruneLeaseAdmission).toHaveBeenCalledExactlyOnceWith("game-detail:999");
    expect(loadArtworkSlots).toHaveBeenNthCalledWith(1, 999, 42);
    expect(backend.refreshCoverArtwork).toHaveBeenCalledExactlyOnceWith(42);
    expect(applyTabSlotImage).toHaveBeenCalledExactlyOnceWith(
      42,
      999,
      "cover",
      { status: "cover", prune_lease_token: "lease-1" },
      false,
    );
    expect(backend.getSgdbResolution).toHaveBeenCalledExactlyOnceWith(42);
    expect(backend.refreshSgdbArtwork).toHaveBeenCalledExactlyOnceWith(42, 101);
    expect(applyAutomaticArtwork).toHaveBeenCalledExactlyOnceWith(42, 999);
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Artwork refreshed (4/4 images applied)");
    expect(backend.debugLog).not.toHaveBeenCalled();
    expect(events.map((e) => e.detail)).toEqual([{ type: "cover_refreshed", rom_id: 42 }]);
  });

  it("skips handing the RomM cover to Steam when refreshCoverArtwork returns no lease token", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: true,
      message: "Cover refreshed",
    });
    mockResolvedSgdb(2);

    const events = await captureCoverRefreshedEvents(() => executeRefreshArtwork(BASE_OPTS));

    expect(applyTabSlotImage).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Artwork refreshed (2/4 images applied)");
    expect(events.map((e) => e.detail)).toEqual([{ type: "cover_refreshed", rom_id: 42 }]);
  });

  it("logs when Steam refuses or rejects handing RomM's cover to Steam, and still dispatches cover_refreshed", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: true,
      message: "Cover refreshed",
      prune_lease_token: "lease-1",
    });
    mockResolvedSgdb(4);

    vi.mocked(applyTabSlotImage).mockResolvedValueOnce("refused");
    const events = await captureCoverRefreshedEvents(async () => {
      await executeRefreshArtwork(BASE_OPTS);
      expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
        "Refresh Artwork: Steam refused RomM's cover for appId 999",
      );

      vi.mocked(backend.debugLog).mockClear();
      vi.mocked(applyTabSlotImage).mockRejectedValueOnce(new Error("steam busy"));
      await executeRefreshArtwork(BASE_OPTS);
      expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
        "Refresh Artwork: RomM's cover for appId 999 was not handed to Steam: Error: steam busy",
      );
    });
    expect(events).toHaveLength(2);
  });

  it("leaves a cover the user chose alone even when other slots are automatic", async () => {
    vi.mocked(loadArtworkSlots).mockResolvedValue(slots({ cover: "chosen" }));
    mockResolvedSgdb(4);

    await executeRefreshArtwork(BASE_OPTS);

    expect(backend.refreshCoverArtwork).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Artwork refreshed (4/4 images applied)");
  });

  it("where RomM has no cover, sets Tender's SteamGridDB cover, dispatches cover_refreshed, and counts it", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: false,
      reason: "no_cover",
      message: "ROM has no cover artwork",
    });
    vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValue(SGDB_COVER_IMAGE);
    mockResolvedSgdb(4);

    const events = await captureCoverRefreshedEvents(() => executeRefreshArtwork(BASE_OPTS));

    expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
      "refreshCoverArtwork failed: no_cover — ROM has no cover artwork",
    );
    expect(backend.setArtworkSlotAutomatic).toHaveBeenCalledExactlyOnceWith(42, "cover");
    expect(applyTabSlotImage).toHaveBeenCalledExactlyOnceWith(42, 999, "cover", SGDB_COVER_IMAGE, false);
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Artwork refreshed (5/5 images applied)");
    expect(events.map((e) => e.detail)).toEqual([{ type: "cover_refreshed", rom_id: 42 }]);
  });

  it("reports SteamGridDB cover fallback failures and does not dispatch cover_refreshed", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: false,
      reason: "no_cover",
      message: "ROM has no cover artwork",
    });
    mockResolvedSgdb(4);

    const events = await captureCoverRefreshedEvents(async () => {
      // 1. setArtworkSlotAutomatic rejects -> falls back to coverResult.message
      vi.mocked(backend.setArtworkSlotAutomatic).mockRejectedValueOnce(new Error("sgdb down"));
      await executeRefreshArtwork(BASE_OPTS);
      expect(backend.debugLog).toHaveBeenCalledWith(
        "Refresh Artwork: the SteamGridDB cover for rom 42 was not served: Error: sgdb down",
      );
      expect(showToast).toHaveBeenLastCalledWith(
        "Artwork refreshed (4/4 images applied). The RomM cover could not be updated: ROM has no cover artwork",
      );

      // 2. setArtworkSlotAutomatic returns EndpointFailure -> uses answer.message
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValueOnce({
        success: false,
        reason: "rate_limited",
        message: "SteamGridDB rate limit",
      });
      await executeRefreshArtwork(BASE_OPTS);
      expect(showToast).toHaveBeenLastCalledWith(
        "Artwork refreshed (4/4 images applied). The RomM cover could not be updated: SteamGridDB rate limit",
      );

      // 3. Steam refuses the served cover -> reports Steam refusal
      vi.mocked(backend.setArtworkSlotAutomatic).mockResolvedValueOnce(SGDB_COVER_IMAGE);
      vi.mocked(applyTabSlotImage).mockResolvedValueOnce("refused");
      await executeRefreshArtwork(BASE_OPTS);
      expect(showToast).toHaveBeenLastCalledWith(
        "Artwork refreshed (4/4 images applied). The RomM cover could not be updated: Steam did not take the cover from SteamGridDB",
      );
    });
    expect(events).toEqual([]);
  });

  it("a cover reload that failed for another reason is said beside the SteamGridDB answer", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockRejectedValue(new Error("network down"));
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 101 });
    vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({
      success: false,
      reason: "auth_failed",
      message: "SteamGridDB refused the API key — check it in Settings",
    });

    await executeRefreshArtwork(BASE_OPTS);

    expect(backend.debugLog).toHaveBeenCalledWith("refreshCoverArtwork rejected: Error: network down");
    expect(backend.debugLog).toHaveBeenCalledWith(
      "refreshCoverArtwork failed: exception — the request did not complete",
    );
    expect(backend.setArtworkSlotAutomatic).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledExactlyOnceWith(
      "SteamGridDB refused the API key — check it in Settings. The RomM cover could not be updated: the request did not complete",
    );
    expect(applyAutomaticArtwork).not.toHaveBeenCalled();
  });

  it("does not repeat the cover failure when the SteamGridDB answer says the same sentence", async () => {
    const shared = "A removed-game cleanup is in progress.";
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: false,
      reason: "prune_active",
      message: shared,
    });
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({
      success: false,
      reason: "prune_active",
      message: shared,
    });

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenCalledExactlyOnceWith(shared);
  });

  it("strips a trailing period on the SteamGridDB answer before appending the cover failure", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({
      success: false,
      reason: "not_synced",
      message: "ROM is not synced",
    });
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "needs_pick", candidates: [] });

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenCalledExactlyOnceWith(
      `${CHOOSE_GAME_FIRST.replace(/\.$/, "")}. The RomM cover could not be updated: ROM is not synced`,
    );
  });

  it("slots that could not be read: toasts 'Failed to refresh artwork' and touches nothing", async () => {
    vi.mocked(loadArtworkSlots).mockResolvedValue(null);

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenCalledExactlyOnceWith("Failed to refresh artwork");
    expect(backend.debugLog).not.toHaveBeenCalled();
    expect(backend.refreshCoverArtwork).not.toHaveBeenCalled();
    expect(backend.getSgdbResolution).not.toHaveBeenCalled();
  });

  it("no SteamGridDB game: toasts CHOOSE_GAME_FIRST and touches nothing", async () => {
    vi.mocked(loadArtworkSlots).mockResolvedValue(slots({ sgdbId: null }));

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenCalledExactlyOnceWith(CHOOSE_GAME_FIRST);
    expect(backend.refreshCoverArtwork).not.toHaveBeenCalled();
    expect(backend.getSgdbResolution).not.toHaveBeenCalled();
  });

  it("decision=needs_pick: chooses nothing and toasts CHOOSE_GAME_FIRST", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({ success: true, message: "ok" });
    const candidates = [{ id: 1, name: "Candidate 1", release_year: 2000, thumb_url: "https://thumb" }];
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "needs_pick", candidates });

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenCalledExactlyOnceWith(CHOOSE_GAME_FIRST);
    expect(backend.refreshSgdbArtwork).not.toHaveBeenCalled();
  });

  it("getSgdbResolution rejection: debugLogs and toasts 'Failed to refresh artwork' (with any cover failure)", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValueOnce({ success: true, message: "ok" });
    vi.mocked(backend.getSgdbResolution).mockRejectedValueOnce(new Error("sgdb down"));

    await executeRefreshArtwork(BASE_OPTS);

    expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith("getSgdbResolution rejected: Error: sgdb down");
    expect(showToast).toHaveBeenLastCalledWith("Failed to refresh artwork");

    vi.mocked(backend.refreshCoverArtwork).mockResolvedValueOnce({
      success: false,
      reason: "not_synced",
      message: "ROM is not synced",
    });
    vi.mocked(backend.getSgdbResolution).mockRejectedValueOnce(new Error("sgdb down"));

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenLastCalledWith(
      "Failed to refresh artwork. The RomM cover could not be updated: ROM is not synced",
    );
  });

  it("getSgdbResolution endpoint failure: toasts the failure message", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({ success: true, message: "ok" });
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({
      success: false,
      reason: "rate_limited",
      message: "SteamGridDB is rate-limiting requests — try again in a moment",
    });

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenCalledExactlyOnceWith("SteamGridDB is rate-limiting requests — try again in a moment");
  });

  it("decision=no_api_key: toasts 'Set a SteamGridDB API key in Settings first' (with any cover failure)", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValueOnce({ success: true, message: "ok" });
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "no_api_key" });

    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenLastCalledWith("Set a SteamGridDB API key in Settings first");

    vi.mocked(backend.refreshCoverArtwork).mockResolvedValueOnce({
      success: false,
      reason: "not_synced",
      message: "ROM is not synced",
    });
    await executeRefreshArtwork(BASE_OPTS);

    expect(showToast).toHaveBeenLastCalledWith(
      "Set a SteamGridDB API key in Settings first. The RomM cover could not be updated: ROM is not synced",
    );
  });

  it("reads the slots again once it ends, whatever it came to", async () => {
    vi.mocked(loadArtworkSlots).mockResolvedValueOnce(slots({ sgdbId: null }));

    await executeRefreshArtwork(BASE_OPTS);

    expect(loadArtworkSlots).toHaveBeenCalledTimes(2);
    expect(loadArtworkSlots).toHaveBeenLastCalledWith(999, 42);
  });

  it("prune lease cancellation: debugLogs cancellation with tag, suppresses toast, and re-reads slots", async () => {
    const err = new Error("lease cancelled");
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({ success: true, message: "ok" });
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 101 });
    vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });
    vi.mocked(applyAutomaticArtwork).mockRejectedValueOnce(err);
    vi.mocked(pruneLease.isPruneLeaseCancellation).mockReturnValue(true);

    await executeRefreshArtwork({ ...BASE_OPTS, tag: "TestTag" });

    expect(pruneLease.isPruneLeaseCancellation).toHaveBeenCalledExactlyOnceWith(err, FAKE_ADMISSION);
    expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
      "TestTag: continuation was cancelled: Error: lease cancelled",
    );
    expect(showToast).not.toHaveBeenCalled();
    expect(loadArtworkSlots).toHaveBeenCalledTimes(2);
    expect(loadArtworkSlots).toHaveBeenLastCalledWith(999, 42);
  });

  it("unexpected error: logs with tag, toasts transport wording or fallback, and re-reads slots", async () => {
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValue({ success: true, message: "ok" });
    vi.mocked(backend.getSgdbResolution).mockResolvedValue({ decision: "resolved", sgdb_id: 101 });
    vi.mocked(backend.refreshSgdbArtwork).mockResolvedValue({ success: true });

    const lost = new HostTransportError("connection_lost", "socket closed");
    vi.mocked(applyAutomaticArtwork).mockRejectedValueOnce(lost);
    await executeRefreshArtwork(BASE_OPTS);
    expect(backend.debugLog).toHaveBeenCalledExactlyOnceWith(
      `handleRefreshArtwork: the refresh failed: ${String(lost)}`,
    );
    expect(showToast).toHaveBeenLastCalledWith(
      "Failed to refresh artwork: the connection to Tender's backend was lost.",
    );
    expect(loadArtworkSlots).toHaveBeenCalledTimes(2);
    expect(loadArtworkSlots).toHaveBeenLastCalledWith(999, 42);

    vi.mocked(backend.debugLog).mockClear();
    vi.mocked(backend.refreshCoverArtwork).mockResolvedValueOnce({
      success: false,
      reason: "not_synced",
      message: "ROM is not synced",
    });
    const generic = new Error("boom");
    vi.mocked(applyAutomaticArtwork).mockRejectedValueOnce(generic);
    await executeRefreshArtwork({ ...BASE_OPTS, tag: "CustomTag" });
    expect(backend.debugLog).toHaveBeenCalledWith("CustomTag: the refresh failed: Error: boom");
    expect(showToast).toHaveBeenLastCalledWith(
      "Failed to refresh artwork. The RomM cover could not be updated: ROM is not synced",
    );
  });
});
