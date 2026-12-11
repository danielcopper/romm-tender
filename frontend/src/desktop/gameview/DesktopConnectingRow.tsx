import type { CSSProperties, FC } from "react";
import { useServerRetryProgress } from "../../utils/connectionState";
import { MUTED_COLOR } from "../../utils/saveHelpers";
import { connectingToRommText } from "../../utils/saveSlotWording";
import { SvgThrobber } from "./SvgThrobber";

const ROW_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "8px",
  fontSize: "13px",
  color: MUTED_COLOR,
};

const THROBBER_STYLE: CSSProperties = { width: "14px", height: "14px" };

export const DesktopConnectingRow: FC<{
  label?: string;
  centered?: boolean;
  style?: CSSProperties;
  testId?: string;
}> = ({ label = "Connecting to RomM", centered = false, style, testId }) => {
  const retryProgress = useServerRetryProgress();
  return (
    <div
      data-testid={testId}
      style={{
        ...ROW_STYLE,
        ...(centered ? { justifyContent: "center" } : undefined),
        ...style,
      }}
    >
      <SvgThrobber style={THROBBER_STYLE} />
      <span>{connectingToRommText(label, retryProgress)}</span>
    </div>
  );
};
