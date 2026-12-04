import type { FC } from "react";
import { DELETE_LOCAL_SAVES_DESCRIPTION, DELETE_LOCAL_SAVES_TITLE } from "../../../utils/saveSlotWording";
import { DIALOG_TEXT_STYLE, DesktopDialog, DesktopDialogFooter, dialogButtonStyle } from "./DesktopDialog";

interface DesktopDeleteLocalSavesDialogProps {
  onDismiss: () => void;
  onConfirm: () => void;
}

export const DesktopDeleteLocalSavesDialog: FC<DesktopDeleteLocalSavesDialogProps> = ({ onDismiss, onConfirm }) => (
  <DesktopDialog
    titleId="tender-desktop-delete-local-saves-title"
    title={DELETE_LOCAL_SAVES_TITLE}
    onDismiss={onDismiss}
  >
    <div style={DIALOG_TEXT_STYLE}>{DELETE_LOCAL_SAVES_DESCRIPTION}</div>

    <DesktopDialogFooter onDismiss={onDismiss}>
      <button type="button" style={dialogButtonStyle("danger")} onClick={onConfirm}>
        Delete
      </button>
    </DesktopDialogFooter>
  </DesktopDialog>
);
