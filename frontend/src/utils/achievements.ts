/**
 * RetroAchievements loading and shaping for a ROM, shared across surfaces.
 *
 * The hook binds what it holds to the ROM it was read for, and shows it only while
 * that ROM is the one asked about (`docs/architecture/invariants/panel.md`, the entry on
 * per-rom detail state) so a caller that a version switch does not remount never
 * shows a previous version's achievements.
 */

import { useState, useEffect, useRef } from "react";
import { getAchievements, getAchievementProgress } from "../api/backend";
import type { Achievement, AchievementProgress, EarnedAchievement } from "../types";
import { logFailure } from "./backendLog";
import {
  beginServerLoad,
  reportServerReachable,
  setServerRetryProgress,
  settleServerLoad,
  useRommConnectionState,
} from "./connectionState";
import { detach } from "./detach";

export type ProgressFailure = "no_ra_username" | "offline" | "error";

export interface AchievementsLoad {
  achievements: Achievement[];
  progress: AchievementProgress | null;
  loading: boolean;
  isOffline: boolean;
  loadFailed: boolean;
  progressFailure: ProgressFailure | null;
}

/** One ROM's answers, tagged with the ROM they were read for. */
interface LoadedAchievements {
  romId: number;
  achievements: Achievement[];
  progress: AchievementProgress | null;
  loadFailed: boolean;
  progressFailure: ProgressFailure | null;
}

const NO_ACHIEVEMENTS: Achievement[] = [];

function classifyProgressFailure(result: Awaited<ReturnType<typeof getAchievementProgress>>): ProgressFailure | null {
  if (result.success) return null;
  if (result.reason === "no_ra_username") return "no_ra_username";
  if (result.reason === "server_unreachable") return "offline";
  return "error";
}

function mergeLoadedAchievements(
  prev: LoadedAchievements | null,
  romId: number,
  nextList: Achievement[] | null,
  nextProgress: AchievementProgress | null,
  listFailed: boolean,
  progressFailure: ProgressFailure | null,
): LoadedAchievements {
  const kept = prev?.romId === romId ? prev : null;
  const achievements = nextList ?? kept?.achievements ?? NO_ACHIEVEMENTS;
  const progress = nextProgress ?? kept?.progress ?? null;
  return {
    romId,
    achievements,
    progress,
    loadFailed: listFailed && achievements.length === 0,
    progressFailure: progress === null ? progressFailure : null,
  };
}

/** Load `romId`'s achievement list and progress the first time `isActive` is
 *  true with a `raId` while RomM is not known offline, and keep them while
 *  `isActive` goes false again. A load torn down mid-flight or one that throws
 *  is tried again on the next activation or reconnect, and one answered
 *  unreachable once RomM reconnects; any other answer stands. It holds one ROM's
 *  answers at a time and answers them only while that ROM is `romId`: a switch
 *  to another ROM loads that one, and a switch back loads the first again. */
export function useAchievements(romId: number | null, raId: number | null, isActive: boolean): AchievementsLoad {
  const isOffline = useRommConnectionState() === "offline";
  const [loaded, setLoaded] = useState<LoadedAchievements | null>(null);
  const [loadingFor, setLoadingFor] = useState<number | null>(null);
  // The ROM whose load has answered or is running.
  const loadedRef = useRef<number | null>(null);

  // Mirrors the offline handling of the game page's save-slot load
  // (`useSaveSlotsLoad` in `frontend/src/bigpicture/panelSlotsLoad.ts`): a
  // known-offline fast path (no ladder hang), a reachability feed, a reload on
  // reconnect, and a mid-flight-teardown guard.
  useEffect(() => {
    if (!isActive || !raId || romId === null) return;
    if (loadedRef.current === romId) return;

    // Known-offline fast path: the server fetch runs the retry ladder, so on a
    // known-unreachable server it would hang the load for tens of seconds. Skip
    // it — `isOffline` lets the caller show a short degraded line, and any
    // last-known list stays. The gate stays open, so a flip back to
    // connected re-runs this effect (isOffline dep) and loads.
    if (isOffline) return;
    loadedRef.current = romId;

    const load = beginServerLoad();
    let cancelled = false;
    let settled = false;

    async function loadAchievements(forRom: number) {
      // Drop stale retry progress from a prior load, so a caller's retry-progress
      // display (`useServerRetryProgress`) starts without an attempt count.
      setServerRetryProgress(null);
      setLoadingFor(forRom);
      try {
        const [listResult, progressResult] = await Promise.all([
          getAchievements(forRom),
          getAchievementProgress(forRom),
        ]);
        if (cancelled) return;
        settled = true;
        // Conservative reachability feed: report offline only on a genuine
        // unreachable verdict from either call. Treat a resolved
        // non-stale success as a connected signal — this can be cache-served
        // (get_achievements / get_achievement_progress answer from a warm cache
        // without touching the server), so it is not a hard reachability proof,
        // but that is acceptable: the 30s heartbeat is the reachability authority
        // and self-corrects a wrong "connected". A "no_ra_username" config gap and
        // a stale-cache fallback are neither verdict — leave the store untouched.
        const unreachable =
          (!listResult.success && listResult.reason === "server_unreachable") ||
          (!progressResult.success && progressResult.reason === "server_unreachable");
        if (unreachable) {
          reportServerReachable(false);
          // Release the gate on an unreachable answer only, so the reconnect
          // loads again; unlike the save-slot load, any other failed answer stands.
          loadedRef.current = null;
        } else if ((listResult.success && !listResult.stale) || (progressResult.success && !progressResult.stale)) {
          reportServerReachable(true);
        }
        // A failed answer keeps the last-known list or progress rather than
        // emptying it on a transient blip.
        setLoaded((prev) =>
          mergeLoadedAchievements(
            prev,
            forRom,
            listResult.success ? listResult.achievements : null,
            progressResult.success ? progressResult : null,
            !listResult.success && !unreachable,
            classifyProgressFailure(progressResult),
          ),
        );
        setLoadingFor(null);
      } catch (e) {
        logFailure("useAchievements", "load achievements for", forRom, e);
        if (!cancelled) {
          settled = true;
          loadedRef.current = null;
          setLoaded((prev) => mergeLoadedAchievements(prev, forRom, null, null, true, "error"));
          setLoadingFor(null);
        }
      } finally {
        settleServerLoad(load);
      }
    }

    detach(loadAchievements(romId));
    return () => {
      cancelled = true;
      // Torn down mid-flight (e.g. a concurrent call flipped the store offline):
      // release the gate so the re-run or reconnect loads again, and clear
      // `loading`, which the dropped answer never will.
      if (!settled) {
        loadedRef.current = null;
        setLoadingFor(null);
      }
    };
  }, [isActive, raId, romId, isOffline]);

  const shown = loaded?.romId === romId ? loaded : null;
  return {
    achievements: shown?.achievements ?? NO_ACHIEVEMENTS,
    progress: shown?.progress ?? null,
    loading: loadingFor !== null && loadingFor === romId,
    isOffline,
    loadFailed: shown?.loadFailed ?? false,
    progressFailure: shown?.progressFailure ?? null,
  };
}

/** Each earned achievement by its badge id (`EarnedAchievement.id`). */
export function earnedByBadgeId(progress: AchievementProgress | null): Map<string, EarnedAchievement> {
  const earnedMap = new Map<string, EarnedAchievement>();
  for (const ea of progress?.earned_achievements ?? []) {
    earnedMap.set(ea.id, ea);
  }
  return earnedMap;
}

type EarnedMap = ReadonlyMap<string, EarnedAchievement>;

function sortAchievements(
  achievements: readonly Achievement[],
  earnedMap: EarnedMap,
  compareEarned?: (a: EarnedAchievement, b: EarnedAchievement) => number,
): Achievement[] {
  return [...achievements].sort((a, b) => {
    const aData = earnedMap.get(a.badge_id);
    const bData = earnedMap.get(b.badge_id);
    if (Boolean(aData) !== Boolean(bData)) return aData ? -1 : 1;
    if (compareEarned && aData && bData) {
      const byEarned = compareEarned(aData, bData);
      if (byEarned !== 0) return byEarned;
    }
    return (a.display_order || 0) - (b.display_order || 0);
  });
}

function compareUnlockDateDesc(a: EarnedAchievement, b: EarnedAchievement): number {
  return b.date.localeCompare(a.date);
}

/** A copy of `achievements`, earned first, then by `display_order`. */
export const orderEarnedFirst = (achievements: readonly Achievement[], earnedMap: EarnedMap): Achievement[] =>
  sortAchievements(achievements, earnedMap);

/**
 * A copy of `achievements`, earned first ordered by unlock date descending
 * (dated unlocks before undated, equal dates broken by `display_order`), then
 * locked ordered by `display_order`.
 */
export const orderEarnedRecentFirst = (achievements: readonly Achievement[], earnedMap: EarnedMap): Achievement[] =>
  sortAchievements(achievements, earnedMap, compareUnlockDateDesc);

interface AchievementProgressCounts {
  earned: number;
  total: number;
  earnedHardcore: number;
  pct: number;
}

export function achievementBadgeSrc(achievement: Achievement, isEarned: boolean): string {
  return isEarned ? achievement.badge_url : achievement.badge_url_lock || achievement.badge_url;
}

/**
 * Summary counts and clamped completion percentage (`0..100`) from an
 * achievement list and its progress answer. Falls back to `achievements.length`
 * when progress is absent or reports `total: 0`.
 */
export function achievementProgressCounts(
  achievements: readonly Achievement[],
  progress: AchievementProgress | null,
): AchievementProgressCounts {
  const earned = progress?.earned ?? 0;
  const total = progress && progress.total > 0 ? progress.total : achievements.length;
  const earnedHardcore = progress?.earned_hardcore ?? 0;
  const pct = total > 0 ? Math.min(100, Math.max(0, (earned / total) * 100)) : 0;
  return { earned, total, earnedHardcore, pct };
}
