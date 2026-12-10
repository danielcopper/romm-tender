import type { RommOpenAchievementsModalDetail } from "../../types/events";

let pendingOpenModalRomId: number | null = null;

/**
 * Request opening the desktop Achievements modal for `romId`: delivers
 * immediately if `romId`'s card is subscribed, or holds `romId` until the next
 * card subscribes. A request or card mount for another ROM drops any pending
 * request.
 */
export function requestOpenAchievementsModal(romId: number): void {
  pendingOpenModalRomId = romId;
  const detail: RommOpenAchievementsModalDetail = { romId };
  globalThis.dispatchEvent(new CustomEvent("romm_open_achievements_modal", { detail }));
}

/**
 * Subscribe a mounted card for `romId` to modal-open requests, delivering any
 * pending request for `romId` immediately and dropping one for another ROM.
 */
export function subscribeOpenAchievementsModal(romId: number, onOpen: () => void): () => void {
  const handleOpen = ({ detail }: WindowEventMap["romm_open_achievements_modal"]) => {
    if (detail.romId === romId) {
      onOpen();
    }
    pendingOpenModalRomId = null;
  };
  globalThis.addEventListener("romm_open_achievements_modal", handleOpen);
  if (pendingOpenModalRomId === romId) {
    onOpen();
  }
  pendingOpenModalRomId = null;
  return () => globalThis.removeEventListener("romm_open_achievements_modal", handleOpen);
}
