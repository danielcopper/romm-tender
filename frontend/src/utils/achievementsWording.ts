const ACHIEVEMENTS_OFFLINE_MESSAGE = "RomM offline — achievements unavailable.";
const ACHIEVEMENTS_EMPTY_MESSAGE = "No achievements found for this game.";
const ACHIEVEMENTS_LOAD_ERROR_MESSAGE = "Couldn't load achievements from RomM.";

export function achievementEmptySentence(isOffline: boolean, loadFailed: boolean): string {
  if (isOffline) return ACHIEVEMENTS_OFFLINE_MESSAGE;
  if (loadFailed) return ACHIEVEMENTS_LOAD_ERROR_MESSAGE;
  return ACHIEVEMENTS_EMPTY_MESSAGE;
}
