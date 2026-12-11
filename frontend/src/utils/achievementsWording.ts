import type { ProgressFailure } from "./achievements";

const ACHIEVEMENTS_OFFLINE_MESSAGE = "RomM offline — achievements unavailable.";
const ACHIEVEMENTS_EMPTY_MESSAGE = "No achievements found for this game.";
const ACHIEVEMENTS_LOAD_ERROR_MESSAGE = "Couldn't load achievements from RomM.";
const PROGRESS_NO_RA_USERNAME_MESSAGE = "Set a RetroAchievements username in RomM to track progress.";
const PROGRESS_OFFLINE_MESSAGE = "RomM offline — achievement progress unavailable.";
const PROGRESS_LOAD_ERROR_MESSAGE = "Couldn't load achievement progress from RomM.";

export function achievementEmptySentence(isOffline: boolean, loadFailed: boolean): string {
  if (isOffline) return ACHIEVEMENTS_OFFLINE_MESSAGE;
  if (loadFailed) return ACHIEVEMENTS_LOAD_ERROR_MESSAGE;
  return ACHIEVEMENTS_EMPTY_MESSAGE;
}

export function achievementProgressUnavailableSentence(
  isOffline: boolean,
  progressFailure: ProgressFailure | null,
): string {
  if (progressFailure === "no_ra_username") return PROGRESS_NO_RA_USERNAME_MESSAGE;
  if (isOffline || progressFailure === "offline") return PROGRESS_OFFLINE_MESSAGE;
  return PROGRESS_LOAD_ERROR_MESSAGE;
}
