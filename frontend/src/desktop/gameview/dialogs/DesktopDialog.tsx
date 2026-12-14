/**
 * The frame every desktop prompt dialog is drawn in — the backdrop, the box and
 * the title — and the text and button styles its dialogs share. Besides a
 * dialog's own buttons, Escape or a click on the backdrop leaves it, reported as
 * `onDismiss`. A dialog passes no `onDismiss` while it must not be left (a
 * request of its own in flight).
 */

import { useEffect, useRef, type CSSProperties, type FC, type ReactNode, type RefObject } from "react";
import { CANCEL_LABEL } from "../../../utils/launchPromptWording";
import { BACKDROP_BUTTON_STYLE, BUTTON_STYLE, DIALOG_BOX_BASE_STYLE, MODAL_CONTAINER_STYLE } from "../styles";

interface DesktopDialogProps {
  /** Unique per dialog kind; ties the box's accessible name to its heading. */
  titleId: string;
  title: string;
  onDismiss?: (() => void) | undefined;
  children: ReactNode;
}

const DIALOG_BOX_STYLE: CSSProperties = {
  ...DIALOG_BOX_BASE_STYLE,
  width: "520px",
  overflowY: "auto",
  padding: "20px 24px",
  boxSizing: "border-box",
};

const TITLE_STYLE: CSSProperties = {
  margin: "0 0 6px 0",
  fontSize: "18px",
  fontWeight: 700,
  color: "#ffffff",
};

export const DIALOG_TEXT_STYLE: CSSProperties = {
  fontSize: "13px",
  color: "#c7d5e0",
  lineHeight: 1.45,
  marginBottom: "12px",
};

export const DIALOG_MUTED_STYLE: CSSProperties = { fontSize: "12px", color: "#8f98a0", lineHeight: 1.4 };

export const DIALOG_VALUE_STYLE: CSSProperties = { fontSize: "13px", color: "#ffffff" };

export const DIALOG_ACTIONS_STYLE: CSSProperties = { display: "flex", flexDirection: "column", gap: "8px" };

const DIALOG_FOOTER_STYLE: CSSProperties = { display: "flex", justifyContent: "flex-end", gap: "8px" };

interface DesktopDialogFooterProps {
  onDismiss: () => void;
  cancelLabel?: string;
  dismissDisabled?: boolean;
  marginTop?: string;
  children?: ReactNode;
}

export const DesktopDialogFooter: FC<DesktopDialogFooterProps> = ({
  onDismiss,
  cancelLabel = CANCEL_LABEL,
  dismissDisabled = false,
  marginTop,
  children,
}) => (
  <div style={marginTop ? { ...DIALOG_FOOTER_STYLE, marginTop } : DIALOG_FOOTER_STYLE}>
    <button
      type="button"
      style={dialogButtonStyle("quiet", dismissDisabled)}
      disabled={dismissDisabled}
      onClick={onDismiss}
    >
      {cancelLabel}
    </button>
    {children}
  </div>
);

export function dialogInputStyle(overrides?: CSSProperties): CSSProperties {
  return {
    backgroundColor: "rgba(0, 0, 0, 0.4)",
    border: "1px solid rgba(255, 255, 255, 0.2)",
    borderRadius: "3px",
    color: "#ffffff",
    outline: "none",
    ...overrides,
  };
}

const DIALOG_BUTTON_BASE: CSSProperties = {
  ...BUTTON_STYLE,
  padding: "8px 14px",
  fontSize: "13px",
  textAlign: "left",
};

type DialogButtonTone = "primary" | "secondary" | "danger" | "quiet";

// Longhands only: `BUTTON_STYLE` sets `backgroundColor`, and a `background`
// shorthand beside it is one React cannot update cleanly between renders.
const TONE_STYLE: Record<DialogButtonTone, CSSProperties> = {
  primary: {
    backgroundImage: "linear-gradient(90deg, #1a9fff 0%, #0078d4 100%)",
    border: "1px solid rgba(26, 159, 255, 0.6)",
  },
  secondary: { backgroundImage: "none" },
  danger: {
    backgroundImage: "linear-gradient(90deg, #c83c3c 0%, #a02828 100%)",
    border: "1px solid rgba(255, 107, 107, 0.5)",
  },
  quiet: { backgroundImage: "none", backgroundColor: "transparent", color: "#8f98a0" },
};

/** The style of a dialog button of one tone, dimmed when it cannot be pressed. */
export function dialogButtonStyle(tone: DialogButtonTone, disabled = false): CSSProperties {
  return {
    ...DIALOG_BUTTON_BASE,
    ...TONE_STYLE[tone],
    ...(disabled ? { opacity: 0.5, cursor: "not-allowed" } : {}),
  };
}

/** Focus a desktop `<dialog>` on mount and bind Escape on its own window without listener churn. */
export function useDialogFocusAndEscape(onDismiss?: () => void): RefObject<HTMLDialogElement | null> {
  const boxRef = useRef<HTMLDialogElement>(null);
  const onDismissRef = useRef(onDismiss);
  useEffect(() => {
    onDismissRef.current = onDismiss;
  });

  useEffect(() => {
    boxRef.current?.focus();
  }, []);

  // The listener goes on the window that owns the box, not the global one: this
  // code runs in SharedJSContext while the box lives in the desktop client's own
  // document, and a key pressed there never reaches SharedJSContext's window.
  useEffect(() => {
    const view = boxRef.current?.ownerDocument.defaultView;
    if (!view) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !onDismissRef.current) return;
      e.preventDefault();
      onDismissRef.current();
    };
    view.addEventListener("keydown", onKeyDown);
    return () => view.removeEventListener("keydown", onKeyDown);
  }, []);

  return boxRef;
}

export const DesktopDialog: FC<DesktopDialogProps> = ({ titleId, title, onDismiss, children }) => {
  const boxRef = useDialogFocusAndEscape(onDismiss);

  return (
    <div className="tender-desktop-dialog" style={MODAL_CONTAINER_STYLE}>
      <button
        type="button"
        aria-label="Close dialog"
        className="tender-desktop-dialog-backdrop"
        style={BACKDROP_BUTTON_STYLE}
        onClick={() => onDismiss?.()}
      />
      <dialog
        ref={boxRef}
        open
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="tender-desktop-dialog-box"
        style={DIALOG_BOX_STYLE}
      >
        <h2 id={titleId} style={TITLE_STYLE}>
          {title}
        </h2>
        {children}
      </dialog>
    </div>
  );
};
