import { expect, vi } from "vitest";
import type { Achievement } from "../types";

export function stubNewYorkLocaleDate(): void {
  vi.stubEnv("TZ", "America/New_York");
  const realToLocaleDateString = Date.prototype.toLocaleDateString;
  vi.spyOn(Date.prototype, "toLocaleDateString").mockImplementation(function (this: Date, locales, options) {
    expect(locales).toBeUndefined();
    return realToLocaleDateString.call(this, "en-US", options);
  });
}

export function makeAchievement(
  raId: number,
  title: string,
  description: string,
  points: number,
  displayOrder: number,
  numAwarded: number,
): Achievement {
  return {
    ra_id: raId,
    badge_id: `badge_${raId}`,
    title,
    description,
    points,
    badge_url: `https://retroachievements.org/Badge/${raId}.png`,
    badge_url_lock: `https://retroachievements.org/Badge/${raId}_lock.png`,
    display_order: displayOrder,
    type: "",
    num_awarded: numAwarded,
    num_awarded_hardcore: 0,
  };
}

export const CORE_ACHIEVEMENTS: readonly Achievement[] = [
  makeAchievement(101, "You Will Get The Power!", "Hit Klepto", 5, 1, 575),
  makeAchievement(102, "Smoking Joe", "Beat Joe in singles and unlock him as a playable character", 10, 2, 900),
];
