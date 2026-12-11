import type { RommOpenAchievementsModalDetail } from "../../types/events";

let pendingOpenModalRomId: number | null = null;

/**
 * Request opening the desktop Achievements modal for `romId`: delivers to
 * `romId`'s subscribed card; with no card subscribed, holds it for the next
 * card to subscribe, which opens it only for `romId`; a card subscribed for
 * another ROM drops it.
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
