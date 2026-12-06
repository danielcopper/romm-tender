import { useEffect, useLayoutEffect, useMemo, useState, type CSSProperties, type FC } from "react";
import type { Achievement, EarnedAchievement } from "../../types";
import type { RommAchievementsUpdatedDetail, RommOpenAchievementsModalDetail } from "../../types/events";
import {
  achievementProgressCounts,
  earnedByBadgeId,
  orderEarnedRecentFirst,
  useAchievements,
} from "../../utils/achievements";
import { achievementStatusSentence } from "../../utils/achievementsWording";
import { formatCheevoDate } from "../../utils/formatters";
import { useStrandedAnswer } from "../../utils/strandedPanelStore";
import {
  AchievementRowBody,
  AchievementsModal,
  HardcoreDateTag,
  POINTS_EARNED_STYLE,
  POINTS_LOCKED_STYLE,
} from "./AchievementsModal";
import { CARD_STYLE } from "./styles";

interface AchievementsCardProps {
  romId: number | null;
  raId: number | null;
  title: string;
  covers: readonly string[];
}

interface AchievementsCardContentProps {
  romId: number;
  raId: number;
  title: string;
  covers: readonly string[];
}

const PREVIEW_LIMIT = 4;

let pendingOpenModalRomId: number | null = null;

/** Open the Achievements modal for `romId` immediately if mounted, or on next mount. */
export function requestOpenAchievementsModal(romId: number): void {
  pendingOpenModalRomId = romId;
  const detail: RommOpenAchievementsModalDetail = { romId };
  globalThis.dispatchEvent(new CustomEvent("romm_open_achievements_modal", { detail }));
}

function consumeOpenAchievementsModal(romId: number): boolean {
  const matched = pendingOpenModalRomId === romId;
  pendingOpenModalRomId = null;
  return matched;
}

const EMPTY_STATE_TEXT_STYLE: CSSProperties = {
  color: "#8f98a0",
  fontSize: "13px",
};

const HEADER_ROW_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  marginBottom: "12px",
};

const HEADER_LABEL_GROUP_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "baseline",
  gap: "10px",
};

const HEADER_TITLE_STYLE: CSSProperties = {
  fontSize: "11px",
  fontWeight: 700,
  textTransform: "uppercase",
  letterSpacing: "0.08em",
  color: "#8f98a0",
};

const HEADER_SUBTITLE_STYLE: CSSProperties = {
  fontSize: "12px",
  color: "#8f98a0",
};

const SHOW_ALL_BUTTON_STYLE: CSSProperties = {
  background: "transparent",
  border: "none",
  padding: 0,
  margin: 0,
  fontSize: "12px",
  fontWeight: 500,
  color: "#66c0f4",
  cursor: "pointer",
  outline: "none",
  textDecoration: "none",
  transition: "color 0.15s ease",
};

const SHOW_ALL_BUTTON_HOVER_STYLE: CSSProperties = {
  ...SHOW_ALL_BUTTON_STYLE,
  color: "#ffffff",
};

const PROGRESS_TRACK_STYLE: CSSProperties = {
  height: "5px",
  backgroundColor: "rgba(255, 255, 255, 0.08)",
  borderRadius: "3px",
  overflow: "hidden",
  marginBottom: "16px",
};

const PROGRESS_BAR_FILL_STYLE: CSSProperties = {
  height: "100%",
  background: "linear-gradient(to right, #e5a93c, #f1be48)",
  borderRadius: "3px",
  transition: "width 0.4s ease-out",
};

const PREVIEW_LIST_STYLE: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: "4px",
};

const PREVIEW_ROW_BASE_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "14px",
  width: "100%",
  boxSizing: "border-box",
  padding: "10px 12px",
  borderRadius: "4px",
  borderTop: "none",
  borderLeft: "none",
  borderRight: "none",
  borderBottom: "1px solid rgba(255, 255, 255, 0.04)",
  font: "inherit",
  textAlign: "left",
  cursor: "pointer",
  transition: "background-color 0.12s ease",
  userSelect: "none",
};

const ROW_HOVERED_STYLE: CSSProperties = {
  ...PREVIEW_ROW_BASE_STYLE,
  backgroundColor: "rgba(255, 255, 255, 0.08)",
};

const ROW_EARNED_STYLE: CSSProperties = {
  ...PREVIEW_ROW_BASE_STYLE,
  backgroundColor: "rgba(255, 255, 255, 0.03)",
};

const ROW_DEFAULT_STYLE: CSSProperties = {
  ...PREVIEW_ROW_BASE_STYLE,
  backgroundColor: "transparent",
};

const ACHIEVEMENT_TITLE_STYLE: CSSProperties = {
  fontSize: "13px",
  fontWeight: 600,
  color: "#ffffff",
  marginBottom: "2px",
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
};

const ACHIEVEMENT_DESC_STYLE: CSSProperties = {
  fontSize: "12px",
  color: "#8f98a0",
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
  marginBottom: "2px",
};

const RIGHT_COL_STYLE: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  alignItems: "flex-end",
  gap: "3px",
  flexShrink: 0,
};

const DATE_STYLE: CSSProperties = {
  fontSize: "11px",
  color: "#8f98a0",
};

function previewRowStyle(isHovered: boolean, isEarned: boolean): CSSProperties {
  if (isHovered) return ROW_HOVERED_STYLE;
  return isEarned ? ROW_EARNED_STYLE : ROW_DEFAULT_STYLE;
}

const PreviewRow: FC<{
  achievement: Achievement;
  earnedData: EarnedAchievement | undefined;
  isHovered: boolean;
  onHoverChange: (raId: number | null) => void;
  onOpen: () => void;
}> = ({ achievement: a, earnedData, isHovered, onHoverChange, onOpen }) => {
  const isEarned = earnedData !== undefined;
  const isHardcore = Boolean(earnedData?.date_hardcore);

  return (
    <button
      type="button"
      onClick={onOpen}
      onMouseEnter={() => onHoverChange(a.ra_id)}
      onMouseLeave={() => onHoverChange(null)}
      style={previewRowStyle(isHovered, isEarned)}
    >
      <AchievementRowBody
        achievement={a}
        isEarned={isEarned}
        isHardcore={isHardcore}
        badgeSize={44}
        titleStyle={ACHIEVEMENT_TITLE_STYLE}
        descStyle={ACHIEVEMENT_DESC_STYLE}
        raritySuffix="players earned this"
      />
      <div style={RIGHT_COL_STYLE}>
        {isEarned ? (
          <>
            {earnedData.date && <span style={DATE_STYLE}>{formatCheevoDate(earnedData.date)}</span>}
            {isHardcore && earnedData.date_hardcore && (
              <HardcoreDateTag date={formatCheevoDate(earnedData.date_hardcore)} fontSize="11px" />
            )}
            <span style={POINTS_EARNED_STYLE}>{`${a.points} pts`}</span>
          </>
        ) : (
          <span style={POINTS_LOCKED_STYLE}>{`${a.points} pts`}</span>
        )}
      </div>
    </button>
  );
};

const AchievementsCardContent: FC<AchievementsCardContentProps> = ({ romId, raId, title, covers }) => {
  const { achievements, progress, loading, isOffline } = useAchievements(romId, raId, true);
  const [modalOpen, setModalOpen] = useState(() => pendingOpenModalRomId === romId);
  const [hoveredRowId, setHoveredRowId] = useState<number | null>(null);
  const [showAllHovered, setShowAllHovered] = useState(false);

  // `useLayoutEffect` keeps state initialization pure and closes the commit-to-passive-effect window.
  useLayoutEffect(() => {
    const handleOpen = ({ detail }: WindowEventMap["romm_open_achievements_modal"]) => {
      if (detail.romId === romId) {
        setModalOpen(true);
      }
      pendingOpenModalRomId = null;
    };
    globalThis.addEventListener("romm_open_achievements_modal", handleOpen);
    if (consumeOpenAchievementsModal(romId)) {
      const detail: RommOpenAchievementsModalDetail = { romId };
      globalThis.dispatchEvent(new CustomEvent("romm_open_achievements_modal", { detail }));
    }
    return () => globalThis.removeEventListener("romm_open_achievements_modal", handleOpen);
  }, [romId]);

  const { earned, total, earnedHardcore, pct } = achievementProgressCounts(achievements, progress);
  const hasAchievementData = progress !== null || achievements.length > 0;

  useEffect(() => {
    if (!hasAchievementData) return;
    const detail: RommAchievementsUpdatedDetail = { romId, earned, total };
    globalThis.dispatchEvent(new CustomEvent("romm_achievements_updated", { detail }));
  }, [romId, hasAchievementData, earned, total]);

  const earnedMap = useMemo(() => earnedByBadgeId(progress), [progress]);
  const previewItems = useMemo(
    () => orderEarnedRecentFirst(achievements, earnedMap).slice(0, PREVIEW_LIMIT),
    [achievements, earnedMap],
  );

  const openModal = () => setModalOpen(true);
  const summaryText =
    earnedHardcore > 0 ? `${earned} of ${total} · ${earnedHardcore} hardcore` : `${earned} of ${total}`;

  return (
    <>
      <div
        data-testid="desktop-achievements-card"
        className="tender-desktop-achievements-card tender-desktop-info-card"
        style={CARD_STYLE}
      >
        {achievements.length === 0 ? (
          <div style={EMPTY_STATE_TEXT_STYLE}>{achievementStatusSentence(loading, isOffline)}</div>
        ) : (
          <>
            <div style={HEADER_ROW_STYLE}>
              <div style={HEADER_LABEL_GROUP_STYLE}>
                <span style={HEADER_TITLE_STYLE}>Achievements</span>
                <span style={HEADER_SUBTITLE_STYLE}>{summaryText}</span>
              </div>
              <button
                type="button"
                onClick={openModal}
                style={showAllHovered ? SHOW_ALL_BUTTON_HOVER_STYLE : SHOW_ALL_BUTTON_STYLE}
                onMouseEnter={() => setShowAllHovered(true)}
                onMouseLeave={() => setShowAllHovered(false)}
              >
                {`Show all ${total}`}
              </button>
            </div>

            <div style={PROGRESS_TRACK_STYLE}>
              <div style={{ ...PROGRESS_BAR_FILL_STYLE, width: `${pct}%` }} />
            </div>

            <div style={PREVIEW_LIST_STYLE}>
              {previewItems.map((a) => (
                <PreviewRow
                  key={`preview-cheevo-${a.ra_id}`}
                  achievement={a}
                  earnedData={earnedMap.get(a.badge_id)}
                  isHovered={hoveredRowId === a.ra_id}
                  onHoverChange={setHoveredRowId}
                  onOpen={openModal}
                />
              ))}
            </div>
          </>
        )}
      </div>

      <AchievementsModal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        title={title}
        covers={covers}
        achievements={achievements}
        progress={progress}
        loading={loading}
        isOffline={isOffline}
      />
    </>
  );
};

export const AchievementsCard: FC<AchievementsCardProps> = ({ romId, raId, title, covers }) => {
  const stranded = useStrandedAnswer();
  if (stranded !== null || romId === null || !raId) return null;
  return <AchievementsCardContent key={romId} romId={romId} raId={raId} title={title} covers={covers} />;
};
