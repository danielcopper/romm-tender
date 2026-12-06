import {
  searchSgdbGames,
  applySgdbGameId,
  debugLog,
  isEndpointFailure,
  type EndpointFailure,
  type SgdbCandidate,
} from "../api/backend";
import { applyAutomaticArtwork, applySteamGridDbCover } from "./artwork";
import { artworkApplyMessage } from "./artworkApplyMessage";
import { capturePruneLeaseAdmission, isPruneLeaseCancellation } from "./pruneLease";
import { showToast } from "./toast";
import { transportFailureSentence } from "./transportFailureWording";
import { detach } from "./detach";
import {
  SGDB_PICKER_NO_MATCHES,
  SGDB_PICKER_GENERIC_SEARCH_ERROR,
  SGDB_PICKER_APPLY_FAILED,
  SGDB_PICKER_APPLY_ARTWORK_FAILED,
} from "./sgdbPickerWording";

type SgdbCandidateSearchResult = { success: true; games: SgdbCandidate[] } | { success: false; error: string };

interface SgdbSelectionApplyOptions {
  romId: number;
  appId: number;
  selectedId: number;
  leaseOwner: string;
  tag: string;
}

type SgdbSelectionApplyOutcome =
  { status: "applied"; applied: number | EndpointFailure } | { status: "cancelled" } | { status: "failed" };

export async function executeSgdbCandidateSearch(term: string, tag: string): Promise<SgdbCandidateSearchResult> {
  const res = await searchSgdbGames(term).catch((e): null => {
    detach(debugLog(`${tag}: searchSgdbGames rejected: ${e}`));
    return null;
  });
  if (res?.success) {
    if (res.games.length === 0) {
      return { success: false, error: SGDB_PICKER_NO_MATCHES };
    }
    return { success: true, games: res.games };
  }
  return {
    success: false,
    error: res?.message ?? SGDB_PICKER_GENERIC_SEARCH_ERROR,
  };
}

/**
 * `leaseOwner` must be an owner the caller has mounted with `mountPruneLeaseOwner`; under one that is not mounted,
 * `isPruneLeaseAdmissionCurrent` is false, so every failure that reaches its `catch` (transport loss included) is
 * logged as a cancelled apply and returns `{ status: "cancelled" }` without toasting.
 */
export async function executeSgdbSelectionApply(
  options: SgdbSelectionApplyOptions,
): Promise<SgdbSelectionApplyOutcome> {
  const { romId, appId, selectedId, leaseOwner, tag } = options;
  const result = await applySgdbGameId(romId, selectedId).catch((e): null => {
    detach(debugLog(`${tag}: applySgdbGameId rejected: ${e}`));
    return null;
  });
  if (!result) {
    showToast(SGDB_PICKER_APPLY_FAILED);
    return { status: "failed" };
  }
  if (isEndpointFailure(result)) {
    showToast(result.message);
    return { status: "failed" };
  }
  const admission = capturePruneLeaseAdmission(leaseOwner);
  let applied: number | EndpointFailure = 0;
  let failure: string | null = null;
  try {
    applied = await applyAutomaticArtwork(romId, appId);
  } catch (e) {
    // Leaving the game page cancels the apply mid-way: teardown, not a failure to report.
    if (isPruneLeaseCancellation(e, admission)) {
      detach(debugLog(`${tag}: the artwork apply was cancelled: ${e}`));
      return { status: "cancelled" };
    }
    detach(debugLog(`${tag}: applyAutomaticArtwork rejected: ${e}`));
    failure = transportFailureSentence(SGDB_PICKER_APPLY_ARTWORK_FAILED, e) ?? SGDB_PICKER_APPLY_ARTWORK_FAILED;
  }
  await applySteamGridDbCover(romId, appId).catch((e: unknown) => {
    detach(debugLog(`${tag}: applySteamGridDbCover rejected: ${e}`));
  });
  showToast(failure ?? artworkApplyMessage(applied));
  return { status: "applied", applied };
}
