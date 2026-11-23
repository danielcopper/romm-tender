/**
 * Full-list RetroAchievements modal for the desktop game view, portalled into
 * the desktop client window's body with search filtering and recent-first
 * ordering.
 */

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type FC } from "react";
import type { Achievement, AchievementProgress, EarnedAchievement } from "../../types";
import { achievementProgressCounts, earnedByBadgeId, orderEarnedRecentFirst } from "../../utils/achievements";
import { formatModalUnlockDate } from "../../utils/formatters";
import { DialogPortal } from "./dialogs/useDialogHost";
import { BACKDROP_BUTTON_STYLE, MODAL_CONTAINER_STYLE } from "./styles";

interface AchievementsModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  covers: readonly string[];
  achievements: readonly Achievement[];
  progress: AchievementProgress | null;
  loading: boolean;
  isOffline: boolean;
}

const DIALOG_BOX_STYLE: CSSProperties = {
  width: "720px",
  maxWidth: "92vw",
  maxHeight: "88vh",
  background: "linear-gradient(180deg, #243547 0%, #17212b 40%, #0e141b 100%)",
  backgroundColor: "#161e27",
  border: "1px solid rgba(255, 255, 255, 0.15)",
  borderRadius: "6px",
  boxShadow: "0 16px 48px rgba(0, 0, 0, 0.85), inset 0 1px 0 rgba(255, 255, 255, 0.12)",
  display: "flex",
  flexDirection: "column",
  position: "relative",
  zIndex: 1,
  color: "#c7d5e0",
  fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
  overflow: "hidden",
  padding: 0,
  outline: "none",
};

const HEADER_SECTION_STYLE: CSSProperties = {
  padding: "20px 24px 16px 24px",
  borderBottom: "1px solid rgba(255, 255, 255, 0.08)",
};

const TOP_ROW_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  marginBottom: "16px",
};

const TITLE_GROUP_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "12px",
  minWidth: 0,
};

const COVER_THUMB_STYLE: CSSProperties = {
  width: "36px",
  height: "36px",
  borderRadius: "4px",
  objectFit: "cover",
  backgroundColor: "rgba(0, 0, 0, 0.3)",
  flexShrink: 0,
};

const MODAL_TITLE_STYLE: CSSProperties = {
  margin: 0,
  fontSize: "20px",
  fontWeight: 700,
  color: "#ffffff",
  letterSpacing: "-0.01em",
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
};

const CLOSE_BUTTON_STYLE: CSSProperties = {
  width: "32px",
  height: "32px",
  borderRadius: "50%",
  backgroundColor: "rgba(255, 255, 255, 0.08)",
  border: "1px solid rgba(255, 255, 255, 0.15)",
  color: "#c7d5e0",
  fontSize: "14px",
  fontWeight: "bold",
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  cursor: "pointer",
  transition: "all 0.15s ease",
  outline: "none",
  flexShrink: 0,
};

const CLOSE_BUTTON_HOVER_STYLE: CSSProperties = {
  ...CLOSE_BUTTON_STYLE,
  backgroundColor: "rgba(255, 255, 255, 0.18)",
  color: "#ffffff",
};

const PROGRESS_HEADER_STYLE: CSSProperties = {
  display: "flex",
  justifyContent: "space-between",
  alignItems: "center",
  fontSize: "12px",
  fontWeight: 700,
  letterSpacing: "0.06em",
  textTransform: "uppercase",
  color: "#8f98a0",
  marginBottom: "6px",
};

const PROGRESS_TRACK_STYLE: CSSProperties = {
  height: "6px",
  backgroundColor: "rgba(255, 255, 255, 0.1)",
  borderRadius: "3px",
  overflow: "hidden",
  marginBottom: "16px",
};

const PROGRESS_FILL_BASE_STYLE: CSSProperties = {
  height: "100%",
  backgroundColor: "#00a2ff",
  boxShadow: "0 0 8px rgba(0, 162, 255, 0.4)",
  borderRadius: "3px",
  transition: "width 0.4s ease-out",
};

const FILTER_BAR_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
};

const SEARCH_INPUT_STYLE: CSSProperties = {
  width: "220px",
  padding: "6px 12px",
  fontSize: "12px",
  backgroundColor: "rgba(0, 0, 0, 0.35)",
  border: "1px solid rgba(255, 255, 255, 0.15)",
  borderRadius: "4px",
  color: "#ffffff",
  outline: "none",
  transition: "border-color 0.15s ease",
};

const SEARCH_INPUT_FOCUSED_STYLE: CSSProperties = {
  ...SEARCH_INPUT_STYLE,
  border: "1px solid rgba(102, 192, 244, 0.6)",
};

const COUNT_LABEL_STYLE: CSSProperties = {
  fontSize: "12px",
  color: "#677584",
};

const LIST_CONTAINER_STYLE: CSSProperties = {
  flex: 1,
  overflowY: "auto",
  padding: "16px 24px",
  display: "flex",
  flexDirection: "column",
  gap: "8px",
};

const EMPTY_LIST_STYLE: CSSProperties = {
  padding: "36px 0",
  textAlign: "center",
  color: "#677584",
  fontSize: "13px",
};

const ROW_BASE_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "16px",
  padding: "12px 16px",
  borderRadius: "4px",
  border: "1px solid rgba(255, 255, 255, 0.06)",
  transition: "background-color 0.15s ease",
};

const ROW_EARNED_STYLE: CSSProperties = {
  ...ROW_BASE_STYLE,
  backgroundColor: "rgba(255, 255, 255, 0.04)",
};

const ROW_LOCKED_STYLE: CSSProperties = {
  ...ROW_BASE_STYLE,
  backgroundColor: "rgba(0, 0, 0, 0.2)",
};

const BADGE_BASE_STYLE: CSSProperties = {
  borderRadius: "4px",
  objectFit: "cover",
  backgroundColor: "rgba(0, 0, 0, 0.4)",
  flexShrink: 0,
};

/** Style for an achievement badge icon at `size` px across earned, hardcore, and locked states. */
function achievementBadgeStyle(size: number, isEarned: boolean, isHardcore: boolean): CSSProperties {
  const dim = `${size}px`;
  if (isHardcore) {
    return {
      ...BADGE_BASE_STYLE,
      width: dim,
      height: dim,
      filter: "none",
      boxShadow: "0 0 6px rgba(255, 215, 0, 0.4), 0 0 12px rgba(255, 215, 0, 0.2)",
      border: "1px solid rgba(255, 215, 0, 0.4)",
    };
  }
  return {
    ...BADGE_BASE_STYLE,
    width: dim,
    height: dim,
    filter: isEarned ? "none" : "grayscale(0.85) opacity(0.4)",
    boxShadow: "none",
    border: "none",
  };
}

function achievementBadgeSrc(a: Achievement, isEarned: boolean): string {
  return isEarned ? a.badge_url : a.badge_url_lock || a.badge_url;
}

const MIDDLE_COL_STYLE: CSSProperties = {
  flex: 1,
  minWidth: 0,
};

const ROW_TITLE_STYLE: CSSProperties = {
  fontSize: "14px",
  fontWeight: 700,
  color: "#ffffff",
  marginBottom: "3px",
};

const ROW_DESC_STYLE: CSSProperties = {
  fontSize: "12px",
  color: "#8f98a0",
  lineHeight: 1.4,
  marginBottom: "4px",
};

const ROW_RARITY_STYLE: CSSProperties = {
  fontSize: "11px",
  color: "#677584",
};

const RIGHT_COL_STYLE: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  alignItems: "flex-end",
  justifyContent: "center",
  minWidth: "150px",
  flexShrink: 0,
};

const UNLOCK_DATE_STYLE: CSSProperties = {
  fontSize: "11px",
  color: "#8f98a0",
  marginBottom: "2px",
  textAlign: "right",
};

const HC_ROW_STYLE: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: "4px",
  marginBottom: "2px",
};

const HARDCORE_TAG_STYLE: CSSProperties = {
  fontSize: "9px",
  fontWeight: 700,
  color: "#ffd700",
  backgroundColor: "rgba(255, 215, 0, 0.15)",
  padding: "1px 4px",
  borderRadius: "2px",
};

export const POINTS_EARNED_STYLE: CSSProperties = {
  fontSize: "12px",
  fontWeight: 600,
  color: "#e5a93c",
};

export const POINTS_LOCKED_STYLE: CSSProperties = {
  fontSize: "12px",
  fontWeight: 500,
  color: "#677584",
};

const MODAL_POINTS_EARNED_STYLE: CSSProperties = {
  ...POINTS_EARNED_STYLE,
  marginBottom: "4px",
};

const EARNED_BAR_STYLE: CSSProperties = {
  width: "100%",
  height: "3px",
  backgroundColor: "#00a2ff",
  borderRadius: "2px",
  boxShadow: "0 0 6px rgba(0, 162, 255, 0.5)",
};

/** Status sentence shown when no achievement list is on hand yet. */
export function achievementStatusSentence(loading: boolean, isOffline: boolean): string {
  if (loading) return "Loading achievements…";
  if (isOffline) return "RomM offline — achievements unavailable.";
  return "No achievements found for this game.";
}

const ModalCover: FC<{ sources: readonly string[] }> = ({ sources }) => {
  const [failed, setFailed] = useState(0);
  const src = sources[failed];
  if (!src) return null;
  return <img src={src} alt="" onError={() => setFailed((n) => n + 1)} style={COVER_THUMB_STYLE} />;
};

export const HardcoreDateTag: FC<{ date: string; fontSize: string }> = ({ date, fontSize }) => (
  <div style={HC_ROW_STYLE}>
    <span style={HARDCORE_TAG_STYLE}>HC</span>
    <span style={{ fontSize, color: "#8f98a0" }}>{date}</span>
  </div>
);

export const AchievementRowBody: FC<{
  achievement: Achievement;
  isEarned: boolean;
  isHardcore: boolean;
  badgeSize: number;
  titleStyle: CSSProperties;
  descStyle: CSSProperties;
  raritySuffix: string;
}> = ({ achievement: a, isEarned, isHardcore, badgeSize, titleStyle, descStyle, raritySuffix }) => (
  <>
    <img src={achievementBadgeSrc(a, isEarned)} alt="" style={achievementBadgeStyle(badgeSize, isEarned, isHardcore)} />
    <div style={MIDDLE_COL_STYLE}>
      <div style={titleStyle}>{a.title}</div>
      <div style={descStyle}>{a.description}</div>
      {a.num_awarded > 0 && <div style={ROW_RARITY_STYLE}>{`${a.num_awarded.toLocaleString()} ${raritySuffix}`}</div>}
    </div>
  </>
);

const ModalAchievementRow: FC<{
  achievement: Achievement;
  earnedData: EarnedAchievement | undefined;
}> = ({ achievement: a, earnedData }) => {
  const isEarned = earnedData !== undefined;
  const isHardcore = Boolean(earnedData?.date_hardcore);

  return (
    <div style={isEarned ? ROW_EARNED_STYLE : ROW_LOCKED_STYLE}>
      <AchievementRowBody
        achievement={a}
        isEarned={isEarned}
        isHardcore={isHardcore}
        badgeSize={52}
        titleStyle={ROW_TITLE_STYLE}
        descStyle={ROW_DESC_STYLE}
        raritySuffix="players have this achievement"
      />
      <div style={RIGHT_COL_STYLE}>
        {isEarned ? (
          <>
            <div style={UNLOCK_DATE_STYLE}>
              {earnedData.date ? `Unlocked ${formatModalUnlockDate(earnedData.date)}` : "Unlocked"}
            </div>
            {isHardcore && earnedData.date_hardcore && (
              <HardcoreDateTag date={formatModalUnlockDate(earnedData.date_hardcore)} fontSize="10px" />
            )}
            <div style={MODAL_POINTS_EARNED_STYLE}>{`${a.points} pts`}</div>
            <div style={EARNED_BAR_STYLE} />
          </>
        ) : (
          <div style={POINTS_LOCKED_STYLE}>{`${a.points} pts`}</div>
        )}
      </div>
    </div>
  );
};

type AchievementsModalContentProps = Omit<AchievementsModalProps, "isOpen">;

const AchievementsModalContent: FC<AchievementsModalContentProps> = ({
  onClose,
  title,
  covers,
  achievements,
  progress,
  loading,
  isOffline,
}) => {
  const [searchQuery, setSearchQuery] = useState("");
  const [closeHovered, setCloseHovered] = useState(false);
  const [searchFocused, setSearchFocused] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);

  const handleClose = useCallback(() => {
    setSearchQuery("");
    onClose();
  }, [onClose]);

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  // Bind Escape on the dialog's own window rather than SharedJSContext's global
  // window (`docs/architecture/desktop-dom-architecture.md`, "Two windows, two realms").
  useEffect(() => {
    const view = dialogRef.current?.ownerDocument.defaultView;
    if (!view) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      handleClose();
    };
    view.addEventListener("keydown", handleKeyDown);
    return () => view.removeEventListener("keydown", handleKeyDown);
  }, [handleClose]);

  const { earned, total, pct } = achievementProgressCounts(achievements, progress);
  const earnedMap = useMemo(() => earnedByBadgeId(progress), [progress]);

  const displayAchievements = useMemo(() => {
    const trimmed = searchQuery.trim().toLowerCase();
    const filtered = trimmed
      ? achievements.filter(
          (a) => a.title.toLowerCase().includes(trimmed) || a.description.toLowerCase().includes(trimmed),
        )
      : achievements;
    return orderEarnedRecentFirst(filtered, earnedMap);
  }, [achievements, earnedMap, searchQuery]);

  const emptyMessage =
    achievements.length === 0 ? achievementStatusSentence(loading, isOffline) : "No achievements match your search.";

  return (
    <div className="tender-desktop-achievements-modal" style={MODAL_CONTAINER_STYLE}>
      <button
        type="button"
        aria-label="Close achievements dialog"
        style={BACKDROP_BUTTON_STYLE}
        onClick={handleClose}
      />
      <dialog
        ref={dialogRef}
        open
        aria-modal="true"
        aria-labelledby="achievements-modal-title"
        tabIndex={-1}
        style={DIALOG_BOX_STYLE}
      >
        <div style={HEADER_SECTION_STYLE}>
          <div style={TOP_ROW_STYLE}>
            <div style={TITLE_GROUP_STYLE}>
              <ModalCover key={covers.join("|")} sources={covers} />
              <h2 id="achievements-modal-title" style={MODAL_TITLE_STYLE}>
                {title}
              </h2>
            </div>
            <button
              type="button"
              aria-label="Close"
              onClick={handleClose}
              style={closeHovered ? CLOSE_BUTTON_HOVER_STYLE : CLOSE_BUTTON_STYLE}
              onMouseEnter={() => setCloseHovered(true)}
              onMouseLeave={() => setCloseHovered(false)}
            >
              ✕
            </button>
          </div>
          <div style={PROGRESS_HEADER_STYLE}>
            <span>{`${earned} OF ${total} ACHIEVEMENTS EARNED`}</span>
            <span>{`(${Math.round(pct)}%)`}</span>
          </div>
          <div style={PROGRESS_TRACK_STYLE}>
            <div style={{ ...PROGRESS_FILL_BASE_STYLE, width: `${pct}%` }} />
          </div>
          <div style={FILTER_BAR_STYLE}>
            <input
              type="text"
              placeholder="Search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={searchFocused ? SEARCH_INPUT_FOCUSED_STYLE : SEARCH_INPUT_STYLE}
              onFocus={() => setSearchFocused(true)}
              onBlur={() => setSearchFocused(false)}
            />
            <span style={COUNT_LABEL_STYLE}>
              {searchQuery.trim() ? `${displayAchievements.length} matching` : `${displayAchievements.length} total`}
            </span>
          </div>
        </div>

        <div style={LIST_CONTAINER_STYLE}>
          {displayAchievements.length === 0 ? (
            <div style={EMPTY_LIST_STYLE}>{emptyMessage}</div>
          ) : (
            displayAchievements.map((a) => (
              <ModalAchievementRow
                key={`modal-cheevo-${a.ra_id}`}
                achievement={a}
                earnedData={earnedMap.get(a.badge_id)}
              />
            ))
          )}
        </div>
      </dialog>
    </div>
  );
};

export const AchievementsModal: FC<AchievementsModalProps> = ({ isOpen, ...contentProps }) => {
  if (!isOpen) return null;
  return (
    <DialogPortal>
      <AchievementsModalContent {...contentProps} />
    </DialogPortal>
  );
};
