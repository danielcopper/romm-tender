export const ACHIEVEMENTS_OFFLINE_MESSAGE = "RomM offline — achievements unavailable.";

export function achievementStatusSentence(loading: boolean, isOffline: boolean): string {
  if (loading) return "Loading achievements…";
  if (isOffline) return ACHIEVEMENTS_OFFLINE_MESSAGE;
  return "No achievements found for this game.";
}
