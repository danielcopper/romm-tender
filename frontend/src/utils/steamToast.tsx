/**
 * How one of Tender's toasts is drawn, in each of the three places Steam draws
 * a notification. `utils/steamToaster.tsx` puts this component in front of
 * Steam's own renderer for the groups that are ours; everything here is
 * presentation.
 *
 * Which class names are Steam's and why the popups carry styles of their own:
 * `docs/architecture/frontend-bundles.md`, "Talking to the backend".
 */

import { Focusable } from "@decky/ui";
import type { CSSProperties, FC, ReactNode } from "react";

import type { ToastData } from "../api/host";
import type { ToastClasses } from "./deckyUiInternals";

/**
 * Where Steam is drawing the notification. Where Steam's values are read:
 * `docs/architecture/frontend-bundles.md`, "Talking to the backend".
 */
export const TOAST_LOCATION_BIG_PICTURE_POPUP = 1;
export const TOAST_LOCATION_DESKTOP_POPUP = 2;
export const TOAST_LOCATION_NOTIFICATION_TAB = 3;

export interface SteamToastProps {
  readonly toast: ToastData;
  /** Absent where Steam drew without one, which falls back to the tab layout. */
  readonly location: number | undefined;
  /** Unix milliseconds the notification was created at — the tab entry's time. */
  readonly createdMs: number;
  readonly newIndicator: boolean;
  readonly classes: ToastClasses;
}

const classNames = (...names: (string | undefined | false)[]): string => names.filter(Boolean).join(" ");

const SUBTEXT_UNCLIPPED: CSSProperties = { whiteSpace: "normal", overflow: "visible", textOverflow: "clip" };

/**
 * `StandardTemplate` is 50 px tall in Steam's stylesheet, so an entry whose
 * subtext wraps would run out of its box over the next row: the height follows
 * the content, from Steam's own as the floor.
 */
const ENTRY_GROWS: CSSProperties = { height: "auto", minHeight: "50px" };

const shortTime = (createdMs: number): string =>
  new Date(createdMs).toLocaleTimeString(undefined, { timeStyle: "short" });

const FONT_FAMILY = "Motiva Sans, Arial, Helvetica, sans-serif";

const ONE_LINE: CSSProperties = { whiteSpace: "nowrap", textOverflow: "ellipsis", overflow: "hidden" };

const TWO_LINES: CSSProperties = {
  display: "-webkit-box",
  WebkitBoxOrient: "vertical",
  WebkitLineClamp: 2,
  whiteSpace: "normal",
  overflow: "hidden",
};

const BIG_PICTURE_CONTENT: CSSProperties = { minWidth: 0, margin: "5px 12px", fontFamily: FONT_FAMILY };
const BIG_PICTURE_HEADER: CSSProperties = {
  display: "flex",
  flexDirection: "row",
  height: "14px",
  lineHeight: "14px",
};
const BIG_PICTURE_TITLE: CSSProperties = { ...ONE_LINE, color: "#fff", fontSize: "11px", fontWeight: 500 };
const BIG_PICTURE_BODY: CSSProperties = {
  ...TWO_LINES,
  color: "#b8bcbf",
  fontSize: "12px",
  fontWeight: 400,
  lineHeight: "16px",
  textAlign: "start",
};

/**
 * The Big Picture popup, which is a native window of a fixed size that clips —
 * so a taller layout is not one that scrolls, it is one whose lower half nobody
 * can ever see, and the subtext has no home here. `TwoLine` is Steam's own
 * two-line variant of the same template.
 */
const BigPicturePopup: FC<Pick<SteamToastProps, "toast" | "classes">> = ({ toast, classes }) => (
  <div className={classNames(classes.ShortTemplate, classes.TwoLine)}>
    <div style={BIG_PICTURE_CONTENT}>
      <div style={BIG_PICTURE_HEADER}>
        <div style={BIG_PICTURE_TITLE}>{toast.title}</div>
      </div>
      <div style={BIG_PICTURE_BODY}>{toast.body}</div>
    </div>
  </div>
);

const DESKTOP_TEMPLATE: CSSProperties = {
  // Steam's wrapper positions its watermark and hover tint, which would otherwise be painted over the text.
  position: "relative",
  display: "flex",
  flexDirection: "row",
  alignItems: "center",
  height: "50px",
  padding: "10px",
  fontFamily: FONT_FAMILY,
};
const DESKTOP_CONTENT: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  justifyContent: "center",
  flex: 1,
  minWidth: 0,
};
const DESKTOP_TITLE: CSSProperties = {
  ...ONE_LINE,
  color: "#8b929a",
  fontSize: "11px",
  fontWeight: 500,
  lineHeight: "14px",
};
const DESKTOP_BODY: CSSProperties = { color: "#fff", fontSize: "12px", fontWeight: 400, lineHeight: "15px" };
const DESKTOP_SUBTEXT: CSSProperties = { ...ONE_LINE, color: "#8b929a", fontSize: "11px", lineHeight: "15px" };

const DesktopPopup: FC<Pick<SteamToastProps, "toast">> = ({ toast }) => {
  const bodyLines = toast.subtext === undefined ? TWO_LINES : ONE_LINE;
  return (
    <div style={DESKTOP_TEMPLATE}>
      <div style={DESKTOP_CONTENT}>
        <div style={DESKTOP_TITLE}>{toast.title}</div>
        <div style={{ ...DESKTOP_BODY, ...bodyLines }}>{toast.body}</div>
        {toast.subtext !== undefined && <div style={DESKTOP_SUBTEXT}>{toast.subtext}</div>}
      </div>
    </div>
  );
};

/**
 * The Quick Access notifications tab, where the entry stays until it is
 * dismissed. It is the one layout a reader navigates to, so it is a focus stop:
 * a region there scrolls only by moving focus, and a row nobody can focus is a
 * row nobody can scroll past. There is nothing to activate — a toast of ours
 * names no destination — so the handler is empty and buys the stop alone.
 */
const NotificationTabEntry: FC<Omit<SteamToastProps, "location">> = ({ toast, createdMs, newIndicator, classes }) => (
  <Focusable onActivate={() => {}} className={classes.StandardTemplateContainer}>
    <div className={classes.StandardTemplate} style={ENTRY_GROWS}>
      <div className={classes.Content}>
        <div className={classes.Header}>
          <div className={classes.Title}>{toast.title}</div>
          <div className={classes.Timestamp}>{shortTime(createdMs)}</div>
        </div>
        <div className={classes.StandardNotificationDescription}>{toast.body}</div>
        {toast.subtext !== undefined && (
          <div className={classes.StandardNotificationSubText} style={SUBTEXT_UNCLIPPED}>
            {toast.subtext}
          </div>
        )}
      </div>
      {newIndicator && (
        <div className={classes.NewIndicator}>
          <svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 50 50" aria-hidden="true">
            <circle fill="currentColor" cx="25" cy="25" r="25" />
          </svg>
        </div>
      )}
    </div>
  </Focusable>
);

/**
 * One of Tender's toasts, drawn for the place Steam is drawing it.
 *
 * An unrecognised location falls back to the tab layout, which is the only one
 * of the three that is right to render anywhere: it carries every field a toast
 * can have and imposes no size of its own.
 */
export const SteamToast: FC<SteamToastProps> = ({ location, ...entry }): ReactNode => {
  switch (location) {
    case TOAST_LOCATION_BIG_PICTURE_POPUP:
      return <BigPicturePopup toast={entry.toast} classes={entry.classes} />;
    case TOAST_LOCATION_DESKTOP_POPUP:
      return <DesktopPopup toast={entry.toast} />;
    default:
      return <NotificationTabEntry {...entry} />;
  }
};
