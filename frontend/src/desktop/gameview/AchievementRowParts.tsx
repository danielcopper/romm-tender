import type { CSSProperties, FC } from "react";
import type { Achievement } from "../../types";
import { achievementBadgeSrc } from "../../utils/achievements";
import type { ServerRetryProgress } from "../../utils/connectionState";
import { formatCheevoUnlockDate } from "../../utils/formatters";
import { connectingToRommText } from "../../utils/saveSlotWording";
import { SvgThrobber } from "./SvgThrobber";

const BADGE_BASE_STYLE: CSSProperties = {
  borderRadius: "4px",
  objectFit: "cover",
  backgroundColor: "rgba(0, 0, 0, 0.4)",
  flexShrink: 0,
};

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

const MIDDLE_COL_STYLE: CSSProperties = {
  flex: 1,
  minWidth: 0,
};

const ROW_RARITY_STYLE: CSSProperties = {
  fontSize: "11px",
  color: "#677584",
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

const LOADING_ROW_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "8px",
  fontSize: "13px",
  color: "#8f98a0",
};

const LOADING_ROW_CENTERED_STYLE: CSSProperties = {
  ...LOADING_ROW_STYLE,
  justifyContent: "center",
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

export const HardcoreDateTag: FC<{ date: string; fontSize: string }> = ({ date, fontSize }) => (
  <div style={HC_ROW_STYLE}>
    <span style={HARDCORE_TAG_STYLE}>HC</span>
    <span style={{ fontSize, color: "#8f98a0" }}>{formatCheevoUnlockDate(date)}</span>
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

export const AchievementsLoadingRow: FC<{ retryProgress: ServerRetryProgress | null; centered?: boolean }> = ({
  retryProgress,
  centered = false,
}) => (
  <div style={centered ? LOADING_ROW_CENTERED_STYLE : LOADING_ROW_STYLE}>
    <SvgThrobber style={{ width: "14px", height: "14px" }} />
    <span>{connectingToRommText("Loading achievements", retryProgress)}</span>
  </div>
);
