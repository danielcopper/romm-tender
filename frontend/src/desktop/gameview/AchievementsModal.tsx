import { useMemo, useState, type CSSProperties, type FC, type ReactNode } from "react";
import type { Achievement, AchievementProgress, EarnedAchievement } from "../../types";
import {
  achievementProgressCounts,
  earnedByBadgeId,
  orderEarnedRecentFirst,
  type ProgressFailure,
} from "../../utils/achievements";
import { achievementEmptySentence, achievementProgressUnavailableSentence } from "../../utils/achievementsWording";
import { formatCheevoUnlockDate } from "../../utils/formatters";
import { AchievementRowBody, HardcoreDateTag, POINTS_EARNED_STYLE, POINTS_LOCKED_STYLE } from "./AchievementRowParts";
import { DesktopConnectingRow } from "./DesktopConnectingRow";
import { useDialogFocusAndEscape } from "./dialogs/DesktopDialog";
import { DialogPortal } from "./dialogs/useDialogHost";
import { BACKDROP_BUTTON_STYLE, DIALOG_BOX_BASE_STYLE, MODAL_CONTAINER_STYLE } from "./styles";

interface AchievementsModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  covers: readonly string[];
  achievements: readonly Achievement[];
  progress: AchievementProgress | null;
  loading: boolean;
  isOffline: boolean;
  loadFailed: boolean;
  progressFailure: ProgressFailure | null;
}

const DIALOG_BOX_STYLE: CSSProperties = {
  ...DIALOG_BOX_BASE_STYLE,
  width: "720px",
  display: "flex",
  flexDirection: "column",
  overflow: "hidden",
  padding: 0,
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

const PROGRESS_STATUS_STYLE: CSSProperties = {
  fontSize: "12px",
  color: "#8f98a0",
  marginBottom: "16px",
};

const PROGRESS_LOADING_STYLE: CSSProperties = {
  marginBottom: "16px",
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

const ModalCover: FC<{ sources: readonly string[] }> = ({ sources }) => {
  const [failed, setFailed] = useState(0);
  const src = sources[failed];
  if (!src) return null;
  return <img src={src} alt="" onError={() => setFailed((n) => n + 1)} style={COVER_THUMB_STYLE} />;
};

const ModalAchievementRow: FC<{
  achievement: Achievement;
  earnedData: EarnedAchievement | undefined;
}> = ({ achievement: a, earnedData }) => {
  const isEarned = earnedData !== undefined;
  const isHardcore = Boolean(earnedData?.date_hardcore);
  const unlockDateLabel = earnedData?.date ? `Unlocked ${formatCheevoUnlockDate(earnedData.date)}` : "Unlocked";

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
            <div style={UNLOCK_DATE_STYLE}>{unlockDateLabel}</div>
            {isHardcore && earnedData.date_hardcore && (
              <HardcoreDateTag date={earnedData.date_hardcore} fontSize="10px" />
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
  loadFailed,
  progressFailure,
}) => {
  const [searchQuery, setSearchQuery] = useState("");
  const [closeHovered, setCloseHovered] = useState(false);
  const [searchFocused, setSearchFocused] = useState(false);
  const dialogRef = useDialogFocusAndEscape(onClose);

  const { earned, total, pct } = achievementProgressCounts(achievements, progress);
  const hasProgress = progress !== null;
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
    achievements.length === 0 ? achievementEmptySentence(isOffline, loadFailed) : "No achievements match your search.";

  let progressHeader: ReactNode = null;
  if (hasProgress) {
    progressHeader = (
      <>
        <div style={PROGRESS_HEADER_STYLE}>
          <span>{`${earned} OF ${total} ACHIEVEMENTS EARNED`}</span>
          <span>{`(${Math.round(pct)}%)`}</span>
        </div>
        <div style={PROGRESS_TRACK_STYLE}>
          <div style={{ ...PROGRESS_FILL_BASE_STYLE, width: `${pct}%` }} />
        </div>
      </>
    );
  } else if (achievements.length > 0) {
    progressHeader = (
      <>
        <div style={PROGRESS_HEADER_STYLE}>
          <span>{`${total} ${total === 1 ? "ACHIEVEMENT" : "ACHIEVEMENTS"}`}</span>
        </div>
        {loading ? (
          <div style={PROGRESS_LOADING_STYLE}>
            <DesktopConnectingRow label="Loading achievements" />
          </div>
        ) : (
          <div style={PROGRESS_STATUS_STYLE}>{achievementProgressUnavailableSentence(isOffline, progressFailure)}</div>
        )}
      </>
    );
  }

  return (
    <div className="tender-desktop-achievements-modal" style={MODAL_CONTAINER_STYLE}>
      <button type="button" aria-label="Close achievements dialog" style={BACKDROP_BUTTON_STYLE} onClick={onClose} />
      <dialog
        ref={dialogRef}
        open
        aria-modal="true"
        aria-labelledby="tender-desktop-achievements-title"
        tabIndex={-1}
        style={DIALOG_BOX_STYLE}
      >
        <div style={HEADER_SECTION_STYLE}>
          <div style={TOP_ROW_STYLE}>
            <div style={TITLE_GROUP_STYLE}>
              <ModalCover key={covers.join("|")} sources={covers} />
              <h2 id="tender-desktop-achievements-title" style={MODAL_TITLE_STYLE}>
                {title}
              </h2>
            </div>
            <button
              type="button"
              aria-label="Close"
              onClick={onClose}
              style={closeHovered ? CLOSE_BUTTON_HOVER_STYLE : CLOSE_BUTTON_STYLE}
              onMouseEnter={() => setCloseHovered(true)}
              onMouseLeave={() => setCloseHovered(false)}
            >
              ✕
            </button>
          </div>
          {progressHeader}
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
            <div style={EMPTY_LIST_STYLE}>
              {achievements.length === 0 && loading ? (
                <DesktopConnectingRow label="Loading achievements" centered />
              ) : (
                emptyMessage
              )}
            </div>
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
