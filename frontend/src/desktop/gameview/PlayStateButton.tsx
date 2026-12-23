/**
 * The desktop Play button's PLAY, and the press's progress — PREPARING...,
 * SYNCING SAVES..., LAUNCHING... — in its place, with the chevron that opens the
 * game's menu beside it; `GameOptionsGroup` holds that chevron and menu, which
 * the DOWNLOAD button carries too.
 */

import { useCallback, useRef, useState, type CSSProperties, type FC, type ReactNode } from "react";
import { CHOOSE_GAME_FIRST } from "../../utils/artworkTabWording";
import { useOutsideClick } from "../../utils/useOutsideClick";
import { PLAY_GRADIENT } from "../../utils/playGradient";
import type { PressState } from "./usePlayLaunch";
import {
  BUTTON_GROUP_STYLE,
  BUTTON_BASE_STYLE,
  DANGER_TEXT_RED,
  MENU_ITEM_STYLE,
  MENU_PANEL_STYLE,
  MENU_TEXT_COLOR,
  SIDE_ACTION_STYLE,
} from "./styles";
import { SvgThrobber } from "./SvgThrobber";

const PLAY_BUTTON_STYLE: CSSProperties = {
  ...BUTTON_BASE_STYLE,
  width: "100%",
  background: PLAY_GRADIENT,
};

const MENU_STYLE: CSSProperties = {
  ...MENU_PANEL_STYLE,
  left: 0,
  right: 0,
  boxSizing: "border-box",
};

const MENU_ITEM_BASE_STYLE: CSSProperties = {
  ...MENU_ITEM_STYLE,
  background: "transparent",
  color: MENU_TEXT_COLOR,
  cursor: "pointer",
};

const DISABLED_ITEM_OVERRIDES: CSSProperties = {
  opacity: 0.6,
  cursor: "default",
};

const DISABLED_MENU_ITEM_STYLE: CSSProperties = {
  ...MENU_ITEM_BASE_STYLE,
  ...DISABLED_ITEM_OVERRIDES,
};

const MENU_ITEM_NOTE_STYLE: CSSProperties = {
  display: "block",
  fontSize: "12px",
  opacity: 0.8,
};

const UNINSTALL_ITEM_STYLE: CSSProperties = {
  ...MENU_ITEM_BASE_STYLE,
  color: DANGER_TEXT_RED,
};

const DISABLED_UNINSTALL_ITEM_STYLE: CSSProperties = {
  ...UNINSTALL_ITEM_STYLE,
  ...DISABLED_ITEM_OVERRIDES,
};

const REFUSED_PLAY_BUTTON_STYLE: CSSProperties = {
  ...PLAY_BUTTON_STYLE,
  cursor: "not-allowed",
  opacity: 0.5,
};

// Grey and still pressable, as Big Picture's PLAY is where the page's check of
// whether the game can start went wrong.
const CHECK_FAILED_PLAY_BUTTON_STYLE: CSSProperties = {
  ...PLAY_BUTTON_STYLE,
  background: "linear-gradient(to right, #6b7b6b 0%, #5a6a5a 60%)",
};

const UNINSTALL_ELSEWHERE_TITLE = "Another version of this game is being uninstalled";

const PRESS_LABEL: Record<PressState, string> = {
  checking: "PREPARING...",
  syncing: "SYNCING SAVES...",
  launching: "LAUNCHING...",
};

const MenuIcon: FC<{ children: ReactNode }> = ({ children }) => (
  <svg
    width="12"
    height="12"
    viewBox="0 0 12 12"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.5"
    style={{ flexShrink: 0 }}
    aria-hidden="true"
  >
    {children}
  </svg>
);

interface GameOptionsMenuProps {
  showMenu: boolean;
  disabled: boolean;
  refreshArtworkDisabled: boolean;
  uninstallElsewhere?: boolean;
  onToggleMenu: () => void;
  onCloseMenu: () => void;
  onRefreshArtwork: () => void;
  onRefreshMetadata: () => void;
  onUninstall?: () => void;
}

const GameOptionsMenu: FC<GameOptionsMenuProps> = ({
  showMenu,
  disabled,
  refreshArtworkDisabled,
  uninstallElsewhere = false,
  onToggleMenu,
  onCloseMenu,
  onRefreshArtwork,
  onRefreshMetadata,
  onUninstall,
}) => (
  <>
    <button
      type="button"
      className="tender-desktop-menu-toggle"
      title="Game Options"
      aria-label="Game Options"
      aria-expanded={showMenu}
      disabled={disabled}
      style={disabled ? { ...SIDE_ACTION_STYLE, cursor: "default" } : SIDE_ACTION_STYLE}
      onClick={onToggleMenu}
    >
      <svg width="10" height="6" viewBox="0 0 10 6" fill="none" aria-hidden="true">
        <path d="M1 1L5 5L9 1" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>

    {showMenu && (
      <div className="tender-desktop-play-menu" role="menu" style={MENU_STYLE}>
        <button
          type="button"
          role="menuitem"
          className="tender-desktop-menu-item-refresh-artwork"
          style={refreshArtworkDisabled ? DISABLED_MENU_ITEM_STYLE : MENU_ITEM_BASE_STYLE}
          disabled={refreshArtworkDisabled}
          onClick={() => {
            onCloseMenu();
            onRefreshArtwork();
          }}
        >
          <MenuIcon>
            <rect x="1.5" y="1.5" width="9" height="9" rx="1" />
            <circle cx="4" cy="4" r="1" fill="currentColor" stroke="none" />
            <path d="M2 9.5L5 6.5L7.5 9M6.5 8L8 6.5L10.5 9" strokeLinecap="round" strokeLinejoin="round" />
          </MenuIcon>
          {refreshArtworkDisabled ? (
            <span>
              <span style={{ display: "block" }}>Refresh Artwork</span>
              <span style={MENU_ITEM_NOTE_STYLE}>{CHOOSE_GAME_FIRST}</span>
            </span>
          ) : (
            "Refresh Artwork"
          )}
        </button>
        <button
          type="button"
          role="menuitem"
          className="tender-desktop-menu-item-refresh-metadata"
          style={MENU_ITEM_BASE_STYLE}
          onClick={() => {
            onCloseMenu();
            onRefreshMetadata();
          }}
        >
          <MenuIcon>
            <path d="M2.5 1.5H7.5L9.5 3.5V10.5H2.5V1.5Z" strokeLinejoin="round" />
            <path d="M4.5 5.5H7.5M4.5 7.5H7.5" strokeLinecap="round" />
          </MenuIcon>
          Refresh Metadata
        </button>
        {onUninstall && (
          <button
            type="button"
            role="menuitem"
            className="tender-desktop-menu-item-uninstall"
            disabled={uninstallElsewhere}
            style={uninstallElsewhere ? DISABLED_UNINSTALL_ITEM_STYLE : UNINSTALL_ITEM_STYLE}
            {...(uninstallElsewhere ? { title: UNINSTALL_ELSEWHERE_TITLE } : {})}
            onClick={() => {
              onCloseMenu();
              onUninstall();
            }}
          >
            <MenuIcon>
              <path d="M1.5 3H10.5M4 3V1.5H8V3M4.5 5.5V9.5M7.5 5.5V9.5" strokeLinecap="round" />
              <path d="M2.5 3L3.2 10.2C3.25 10.65 3.65 11 4.1 11H7.9C8.35 11 8.75 10.65 8.8 10.2L9.5 3" />
            </MenuIcon>
            Uninstall
          </button>
        )}
      </div>
    )}
  </>
);

interface GameOptionsGroupProps {
  menuDisabled: boolean;
  refreshArtworkDisabled: boolean;
  uninstallElsewhere?: boolean;
  onRefreshArtwork: () => void;
  onRefreshMetadata: () => void;
  onUninstall?: () => void;
  renderAction: (closeMenu: () => void) => ReactNode;
}

export const GameOptionsGroup: FC<GameOptionsGroupProps> = ({
  menuDisabled,
  refreshArtworkDisabled,
  uninstallElsewhere = false,
  onRefreshArtwork,
  onRefreshMetadata,
  onUninstall,
  renderAction,
}) => {
  const [menuOpen, setMenuOpen] = useState(false);
  const groupRef = useRef<HTMLDivElement>(null);
  const closeMenu = useCallback(() => setMenuOpen(false), []);
  useOutsideClick(groupRef, closeMenu, menuOpen);
  if (menuDisabled && menuOpen) setMenuOpen(false);

  return (
    <div
      ref={groupRef}
      className="tender-desktop-play-btn-group"
      style={{ ...BUTTON_GROUP_STYLE, zIndex: menuOpen ? 1000 : BUTTON_GROUP_STYLE.zIndex }}
    >
      {renderAction(closeMenu)}
      <GameOptionsMenu
        showMenu={menuOpen}
        disabled={menuDisabled}
        refreshArtworkDisabled={refreshArtworkDisabled}
        uninstallElsewhere={uninstallElsewhere}
        onToggleMenu={() => setMenuOpen((prev) => !prev)}
        onCloseMenu={closeMenu}
        onRefreshArtwork={onRefreshArtwork}
        onRefreshMetadata={onRefreshMetadata}
        {...(onUninstall === undefined ? {} : { onUninstall })}
      />
    </div>
  );
};

interface PlayStateButtonProps {
  pressState: PressState | null;
  /** The sentence PLAY is refused with, as its title; `null` where nothing refuses it. */
  refusal: string | null;
  /** Whether the page's check of whether the game can start went wrong. */
  checkFailed: boolean;
  /** Whether a version switch is under way. */
  switching?: boolean;
  /** Whether a removal the page started for another version still runs. */
  uninstallElsewhere?: boolean;
  /** Whether the ROM is known to have no SteamGridDB game. */
  refreshArtworkDisabled: boolean;
  onPlay: () => void;
  onRefreshArtwork: () => void;
  onRefreshMetadata: () => void;
  onUninstall: () => void;
}

function playStyle(refusal: string | null, checkFailed: boolean, switching: boolean): CSSProperties {
  if (refusal !== null) return REFUSED_PLAY_BUTTON_STYLE;
  const style = checkFailed ? CHECK_FAILED_PLAY_BUTTON_STYLE : PLAY_BUTTON_STYLE;
  return switching ? { ...style, cursor: "default" } : style;
}

export const PlayStateButton: FC<PlayStateButtonProps> = ({
  pressState,
  refusal,
  checkFailed,
  switching = false,
  uninstallElsewhere = false,
  refreshArtworkDisabled,
  onPlay,
  onRefreshArtwork,
  onRefreshMetadata,
  onUninstall,
}) => {
  // No menu mid-start or mid-switch; another version's removal disables only Uninstall.
  const menuRefused = pressState !== null || switching;

  return (
    <GameOptionsGroup
      menuDisabled={menuRefused}
      refreshArtworkDisabled={refreshArtworkDisabled}
      uninstallElsewhere={uninstallElsewhere}
      onRefreshArtwork={onRefreshArtwork}
      onRefreshMetadata={onRefreshMetadata}
      onUninstall={onUninstall}
      renderAction={(closeMenu) => (
        <button
          type="button"
          className="tender-desktop-btn-play"
          disabled={pressState !== null || refusal !== null || switching}
          style={{ ...playStyle(refusal, checkFailed, switching), borderRadius: "2px 0 0 2px" }}
          {...(refusal === null ? {} : { title: refusal })}
          onClick={() => {
            closeMenu();
            onPlay();
          }}
        >
          {switching ? (
            <SvgThrobber />
          ) : (
            <svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor" aria-hidden="true">
              <path d="M3 2L12 7L3 12V2Z" />
            </svg>
          )}
          {pressState === null ? "PLAY" : PRESS_LABEL[pressState]}
        </button>
      )}
    />
  );
};
