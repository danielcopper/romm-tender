/**
 * Per-game Refresh Artwork flow: reloads an automatic RomM cover, refreshes
 * automatic SteamGridDB artwork, and toasts the outcome.
 */

import {
  refreshCoverArtwork,
  getSgdbResolution,
  refreshSgdbArtwork,
  setArtworkSlotAutomatic,
  debugLog,
  isEndpointFailure,
} from "../api/backend";
import type { WireReason } from "../types/reasons";
import { applyAutomaticArtwork, applyTabSlotImage } from "./artwork";
import { artworkApplyMessage } from "./artworkApplyMessage";
import { loadArtworkSlots } from "./artworkSlotsStore";
import { CHOOSE_GAME_FIRST } from "./artworkTabWording";
import { capturePruneLeaseAdmission, isPruneLeaseCancellation } from "./pruneLease";
import { showToast } from "./toast";
import { transportFailureSentence } from "./transportFailureWording";
import { detach } from "./detach";

/** What Refresh Artwork says where it failed without a reason of its own. */
const REFRESH_ARTWORK_FAILED = "Failed to refresh artwork";

interface RefreshArtworkOptions {
  romId: number;
  appId: number;
  leaseOwner: string;
  tag: string;
}

/**
 * What reloading the cover came to: why it failed, `null` once reloaded, and whether it is Tender's SteamGridDB pick.
 */
interface CoverReload {
  failure: string | null;
  steamGridDb: boolean;
}

/**
 * Reload RomM's cover for *romId* and hand it to Steam — where RomM has none, Tender's pick from SteamGridDB's covers,
 * downloaded anew and set — and notify mounted views.
 */
async function refreshRommCover(romId: number, appId: number): Promise<CoverReload> {
  // Re-download the RomM cover, rename to {app_id}p.png, and patch
  // cover_path on the registry row so mounted views can render the refreshed
  // image.
  const coverResult = await refreshCoverArtwork(romId).catch(
    (
      e,
    ): {
      success: boolean;
      reason?: WireReason | "exception";
      message: string;
      cover_path?: string;
      prune_lease_token?: string;
    } => {
      detach(debugLog(`refreshCoverArtwork rejected: ${e}`));
      return { success: false, reason: "exception", message: "the request did not complete" };
    },
  );
  let steamGridDb = false;
  if (coverResult.success) {
    await setRommCoverInSteam(romId, appId, coverResult.prune_lease_token);
  } else {
    detach(debugLog(`refreshCoverArtwork failed: ${coverResult.reason} — ${coverResult.message}`));
    if (coverResult.reason !== "no_cover") return { failure: coverResult.message, steamGridDb };
    const failure = await setSteamGridDbCover(romId, appId);
    if (failure !== null) return { failure: failure ?? coverResult.message, steamGridDb };
    steamGridDb = true;
  }
  // Notify mounted views so they can re-render the cover image.
  globalThis.dispatchEvent(
    new CustomEvent("romm_data_changed", {
      detail: { type: "cover_refreshed", rom_id: romId },
    }),
  );
  return { failure: null, steamGridDb };
}

/**
 * Hand Steam the RomM cover the backend just reloaded, under the lease the reload answered with, as the ARTWORK tab's
 * Automatic sets RomM's cover: the grid file alone shows only after Steam restarts. A write that fails is logged; the
 * reload stands.
 */
async function setRommCoverInSteam(romId: number, appId: number, leaseToken: string | undefined): Promise<void> {
  if (!leaseToken) return;
  const outcome = await applyTabSlotImage(
    romId,
    appId,
    "cover",
    { status: "cover", prune_lease_token: leaseToken },
    false,
  ).catch((e: unknown) => {
    detach(debugLog(`Refresh Artwork: RomM's cover for appId ${appId} was not handed to Steam: ${e}`));
    return null;
  });
  if (outcome === "refused") detach(debugLog(`Refresh Artwork: Steam refused RomM's cover for appId ${appId}`));
}

/**
 * Set the cover back to automatic for a game RomM has no cover for, which serves Tender's pick from SteamGridDB, and
 * hand it to Steam. `null` once Steam took it; why not otherwise, `undefined` where no answer came.
 */
async function setSteamGridDbCover(romId: number, appId: number): Promise<string | null | undefined> {
  const answer = await setArtworkSlotAutomatic(romId, "cover").catch((e: unknown) => {
    detach(debugLog(`Refresh Artwork: the SteamGridDB cover for rom ${romId} was not served: ${e}`));
    return null;
  });
  if (!answer) return undefined;
  if (isEndpointFailure(answer)) return answer.message;
  const outcome = await applyTabSlotImage(romId, appId, "cover", answer, false);
  return outcome === "set" ? null : "Steam did not take the cover from SteamGridDB";
}

function toastArtworkResult(sgdbResult: string, coverFailure: string | null): void {
  if (!coverFailure || coverFailure === sgdbResult) {
    showToast(sgdbResult);
    return;
  }
  showToast(`${sgdbResult.replace(/\.$/, "")}. The RomM cover could not be updated: ${coverFailure}`);
}

/**
 * Re-reads the artwork slots in `finally` regardless of outcome, and suppresses
 * the error toast when teardown cancels the continuation under `leaseOwner`.
 */
export async function executeRefreshArtwork(options: RefreshArtworkOptions): Promise<void> {
  const { romId, appId, leaseOwner, tag } = options;
  const admission = capturePruneLeaseAdmission(leaseOwner);
  let coverFailure: string | null = null;
  let coverFromSteamGridDb = false;

  try {
    // What each slot is decides what Refresh Artwork may replace: the cover
    // only on automatic, the SteamGridDB slots only on automatic, never a
    // slot the user chose or one set in Steam.
    const slots = await loadArtworkSlots(appId, romId);
    if (!slots) {
      showToast(REFRESH_ARTWORK_FAILED);
      return;
    }
    if (slots.game.sgdb_id === null) {
      showToast(CHOOSE_GAME_FIRST);
      return;
    }
    if (slots.slots.some((row) => row.slot === "cover" && row.state === "automatic")) {
      const reload = await refreshRommCover(romId, appId);
      coverFailure = reload.failure;
      coverFromSteamGridDb = reload.steamGridDb;
    }

    const resolution = await getSgdbResolution(romId).catch((e): null => {
      detach(debugLog(`getSgdbResolution rejected: ${e}`));
      return null;
    });
    if (!resolution) {
      toastArtworkResult(REFRESH_ARTWORK_FAILED, coverFailure);
      return;
    }
    if (isEndpointFailure(resolution)) {
      toastArtworkResult(resolution.message, coverFailure);
      return;
    }

    switch (resolution.decision) {
      case "no_api_key":
        toastArtworkResult("Set a SteamGridDB API key in Settings first", coverFailure);
        break;
      case "resolved": {
        const refreshed = await refreshSgdbArtwork(romId, resolution.sgdb_id);
        if (isEndpointFailure(refreshed)) {
          toastArtworkResult(refreshed.message, coverFailure);
          break;
        }
        toastArtworkResult(
          artworkApplyMessage(await applyAutomaticArtwork(romId, appId), coverFromSteamGridDb),
          coverFailure,
        );
        break;
      }
      case "needs_pick":
        // The game is chosen in the ARTWORK tab alone.
        toastArtworkResult(CHOOSE_GAME_FIRST, coverFailure);
        break;
    }
  } catch (e) {
    // Leaving the game page cancels the artwork continuation mid-apply — that is
    // teardown, not a refresh failure, so it must not toast at the next surface.
    if (isPruneLeaseCancellation(e, admission)) {
      detach(debugLog(`${tag}: continuation was cancelled: ${e}`));
      return;
    }
    detach(debugLog(`${tag}: the refresh failed: ${e}`));
    toastArtworkResult(transportFailureSentence(REFRESH_ARTWORK_FAILED, e) ?? REFRESH_ARTWORK_FAILED, coverFailure);
  } finally {
    detach(loadArtworkSlots(appId, romId));
  }
}
