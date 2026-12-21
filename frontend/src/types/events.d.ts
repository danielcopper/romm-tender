/**
 * Typed surface for Tender's custom DOM events. Augments WindowEventMap
 * so addEventListener/dispatchEvent calls infer the right CustomEvent shape
 * without per-call `as CustomEvent<X>` casts.
 *
 * Add new event names + payloads here; consumers gain typed `detail` access
 * automatically. The discriminated union for `romm_data_changed` is the
 * source of truth — dispatch sites must match a variant, and switch-on-type
 * narrowing in handlers comes for free.
 */

import type { SaveStatus } from "./saves";

export type RommDataChangedDetail =
  | { type: "save_sync"; rom_id?: number; save_status?: SaveStatus; has_conflict?: boolean }
  | { type: "save_sync_settings"; save_sync_enabled: boolean }
  | { type: "metadata"; rom_id: number }
  // `platform_fs_slug` names the platform whose firmware changed, and no page
  // reads it: pages match on the slug (docs/architecture/qam-panel.md, § Library).
  | { type: "bios"; platform_slug: string; platform_fs_slug: string }
  // `null` where the game whose emulator changed has no fs_slug from RomM.
  | { type: "core_changed"; platform_fs_slug: string | null }
  | { type: "emulator_sources" }
  | { type: "tender_folder" }
  | { type: "cover_refreshed"; rom_id: number }
  | { type: "rom_adopted"; rom_id: number }
  | { type: "version_switched"; app_id: number; rom_id: number }
  | { type: "rom_pruned"; app_ids: number[]; rom_ids: number[] };

export interface RommRomUninstalledDetail {
  rom_id: number;
}

export interface RommTabSwitchDetail {
  tab: string;
}

/**
 * A RomM play session started or ended (#1313). Dispatched by `sessionManager`
 * on game start/stop and on reload-adoption so surfaces like `CustomPlayButton`
 * can flip to (or away from) the state-aware Resume button without polling.
 */
export interface RommSessionChangedDetail {
  running: boolean;
  appId: number;
  romId: number;
}

/**
 * A shortcut's playtime in Steam's app overview was rewritten. Dispatched by
 * `updatePlaytimeDisplay` (`utils/metadataPatches.ts`).
 */
export interface RommPlaytimeChangedDetail {
  appId: number;
  /** Whether this write also set the overview's `rt_last_time_played` to now,
   *  as a session's end does. */
  lastPlayedWritten: boolean;
}

/**
 * Achievement counts read by the desktop Achievements card
 * (`docs/architecture/desktop-dom-architecture.md`).
 */
export interface RommAchievementsUpdatedDetail {
  romId: number;
  /** Earned count, or `null` when achievement progress is unavailable. */
  earned: number | null;
  total: number;
}

/**
 * Request to open the desktop Achievements modal for a ROM (dispatched by
 * `requestOpenAchievementsModal` in `desktop/gameview/achievementsModalRequest.ts`).
 */
export interface RommOpenAchievementsModalDetail {
  romId: number;
}

declare global {
  interface WindowEventMap {
    romm_data_changed: CustomEvent<RommDataChangedDetail>;
    romm_rom_uninstalled: CustomEvent<RommRomUninstalledDetail>;
    romm_tab_switch: CustomEvent<RommTabSwitchDetail>;
    romm_session_changed: CustomEvent<RommSessionChangedDetail>;
    romm_playtime_changed: CustomEvent<RommPlaytimeChangedDetail>;
    romm_achievements_updated: CustomEvent<RommAchievementsUpdatedDetail>;
    romm_open_achievements_modal: CustomEvent<RommOpenAchievementsModalDetail>;
  }
}
