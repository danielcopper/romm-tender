/**
 * Per-game Refresh Metadata flow: reads cached ROM metadata from the backend,
 * toasts the outcome, and broadcasts `romm_data_changed`.
 */

import { getRomMetadata } from "../api/backend";
import { showToast } from "./toast";

export async function executeRefreshMetadata(romId: number): Promise<void> {
  try {
    await getRomMetadata(romId);
    showToast("Metadata refreshed");
    globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: { type: "metadata", rom_id: romId } }));
  } catch {
    showToast("Failed to refresh metadata");
  }
}
