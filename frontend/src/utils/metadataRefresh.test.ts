import { describe, it, expect, vi, beforeEach } from "vitest";
import * as backend from "../api/backend";
import type { RomMetadata } from "../types";
import { showToast } from "./toast";
import { executeRefreshMetadata } from "./metadataRefresh";

vi.mock("../api/backend", () => ({
  getRomMetadata: vi.fn(),
}));

vi.mock("./toast", () => ({
  showToast: vi.fn(),
}));

const METADATA: RomMetadata = {
  summary: "A platformer.",
  genres: ["Platform"],
  companies: ["Nintendo"],
  first_release_date: null,
  average_rating: null,
  game_modes: ["Single player"],
  player_count: "1",
  cached_at: 1700000000,
  steam_categories: [],
};

async function runAndCaptureMetadataEvents(romId: number): Promise<CustomEvent[]> {
  const listener = vi.fn();
  globalThis.addEventListener("romm_data_changed", listener);
  try {
    await executeRefreshMetadata(romId);
    return listener.mock.calls.map((c) => c[0] as CustomEvent).filter((e) => e.detail?.type === "metadata");
  } finally {
    globalThis.removeEventListener("romm_data_changed", listener);
  }
}

describe("executeRefreshMetadata", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("happy path: fetches metadata, toasts 'Metadata refreshed', and dispatches romm_data_changed", async () => {
    vi.mocked(backend.getRomMetadata).mockResolvedValue(METADATA);
    const events = await runAndCaptureMetadataEvents(42);

    expect(backend.getRomMetadata).toHaveBeenCalledExactlyOnceWith(42);
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Metadata refreshed");
    expect(events.map((e) => e.detail)).toEqual([{ type: "metadata", rom_id: 42 }]);
  });

  it("rejection: toasts 'Failed to refresh metadata' and does not dispatch romm_data_changed", async () => {
    vi.mocked(backend.getRomMetadata).mockRejectedValue(new Error("network error"));
    const events = await runAndCaptureMetadataEvents(42);

    expect(backend.getRomMetadata).toHaveBeenCalledExactlyOnceWith(42);
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Failed to refresh metadata");
    expect(events).toEqual([]);
  });
});
