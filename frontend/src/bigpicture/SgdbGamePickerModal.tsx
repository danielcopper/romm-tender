/**
 * SgdbGamePickerModal — where the user chooses the SteamGridDB game a ROM's
 * artwork comes from, opened by the ARTWORK tab's "Choose game…" / "Change
 * game…" (#2381 D3). Before a change that discards the images the user chose,
 * it says so in one sentence (D12).
 *
 * A search field (prefilled with the ROM name) lets the user search SGDB and
 * pick any result. Selecting a result applies that game via applySgdbGameId,
 * re-runs the artwork apply for the slots on automatic, then reports what the
 * apply answered and closes.
 *
 * Wrapped in Steam's focus-managed ConfirmModal (same pattern as
 * TextInputModal / NewSlotModal) so the on-screen keyboard and d-pad / left
 * stick navigation behave correctly: focus flows field-row → results grid and
 * back out. The modal's single OK button only dismisses — searching is an
 * explicit in-body Search button (and R2 / TRIGGER_RIGHT shortcut), never the
 * OK action, which would close the modal before the user can pick.
 */

import { FC, useState, KeyboardEvent } from "react";
import { ConfirmModal, DialogButton, Focusable, GamepadButton, TextField, type GamepadEvent } from "@decky/ui";
import type { EndpointFailure, SgdbCandidate } from "../api/backend";
import { executeSgdbCandidateSearch, executeSgdbSelectionApply } from "../utils/sgdbGamePicker";
import {
  SGDB_PICKER_TITLE,
  SGDB_PICKER_EXPLANATION,
  SGDB_PICKER_FIELD_LABEL,
  SGDB_PICKER_SEARCH_BUTTON,
  SGDB_PICKER_CLOSE_BUTTON,
  SGDB_PICKER_RESULTS_NOTE,
  SGDB_PICKER_NO_PREVIEW,
} from "../utils/sgdbPickerWording";
import { GAME_CHANGE_DISCARDS_CHOICES } from "../utils/artworkTabWording";
import { scrollToTop, scrollFocusedToCenter } from "../utils/scrollHelpers";
import { detach } from "../utils/detach";
import { Throbber, ThrobberLabel } from "../shared/Throbber";

export interface SgdbGamePickerModalProps {
  romId: number;
  appId: number;
  romName: string;
  /** Candidates to show before the first search; none, and the picker searches nothing until asked. */
  candidates?: SgdbCandidate[];
  /** The ROM has images the user chose, which the change discards (#2381 D12). */
  discardsChoices?: boolean;
  /** Reports what the apply answered: the count of images applied, -1 for no API key, or its refusal. */
  onApplied: (applied: number | EndpointFailure) => void;
  /** Injected by showModal. */
  closeModal?: () => void;
}

/** Selectable tile showing a thumbnail (or placeholder) plus optional subtitle. */
const Tile: FC<{
  thumbUrl: string | null;
  title: string;
  subtitle?: string | undefined;
  onSelect: () => void;
  onFocus?: (e: { currentTarget: EventTarget | null }) => void;
  disabled?: boolean;
  /** The tile was chosen and its game is being applied. */
  busy?: boolean;
}> = ({ thumbUrl, title, subtitle, onSelect, onFocus, disabled, busy = false }) => (
  <DialogButton
    onClick={onSelect}
    {...(onFocus !== undefined ? { onFocus } : {})}
    {...(disabled !== undefined ? { disabled } : {})}
    style={{
      display: "flex",
      flexDirection: "column",
      alignItems: "center",
      gap: "6px",
      padding: "8px",
      width: "100%",
      height: "auto",
      minWidth: "0",
    }}
  >
    {thumbUrl ? (
      <img
        src={thumbUrl}
        alt={title}
        style={{ width: "120px", height: "68px", objectFit: "cover", borderRadius: "4px" }}
      />
    ) : (
      <div
        style={{
          width: "120px",
          height: "68px",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: "rgba(255,255,255,0.08)",
          borderRadius: "4px",
          fontSize: "11px",
          color: "rgba(255,255,255,0.5)",
        }}
      >
        {SGDB_PICKER_NO_PREVIEW}
      </div>
    )}
    <div style={{ fontSize: "12px", color: "#fff", textAlign: "center", lineHeight: "1.2" }}>
      <ThrobberLabel busy={busy}>{title}</ThrobberLabel>
    </div>
    {subtitle ? <div style={{ fontSize: "11px", color: "rgba(255,255,255,0.55)" }}>{subtitle}</div> : null}
  </DialogButton>
);

export const SgdbGamePickerModalContent: FC<SgdbGamePickerModalProps> = ({
  romId,
  appId,
  romName,
  candidates,
  discardsChoices,
  onApplied,
  closeModal,
}) => {
  const [term, setTerm] = useState(romName);
  const [results, setResults] = useState<SgdbCandidate[]>(candidates ?? []);
  const [searching, setSearching] = useState(false);
  const [applying, setApplying] = useState(false);
  const [chosenId, setChosenId] = useState<number | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);

  const runSearch = async () => {
    if (searching) return;
    setSearching(true);
    setSearchError(null);
    try {
      const outcome = await executeSgdbCandidateSearch(term, "SgdbGamePickerModal");
      if (outcome.success) {
        setResults(outcome.games);
      } else {
        setResults([]);
        setSearchError(outcome.error);
      }
    } finally {
      setSearching(false);
    }
  };

  const applySelection = async (selectedId: number) => {
    if (applying) return;
    setApplying(true);
    setChosenId(selectedId);
    try {
      const outcome = await executeSgdbSelectionApply({
        romId,
        appId,
        selectedId,
        leaseOwner: `game-detail:${appId}`,
        tag: "SgdbGamePickerModal",
      });
      if (outcome.status === "applied") {
        onApplied(outcome.applied);
        closeModal?.();
      } else if (outcome.status === "cancelled") {
        closeModal?.();
      }
    } finally {
      setApplying(false);
    }
  };

  // R2 (TRIGGER_RIGHT) on the focus-managed body triggers a search without
  // leaving the field. The OSK is modal and captures input while open, so this
  // only fires when focus is on the body/field with the keyboard closed —
  // acceptable; the structural nav fix is the primary goal.
  const onBodyButtonDown = (evt: GamepadEvent) => {
    if (evt.detail.button === GamepadButton.TRIGGER_RIGHT) {
      detach(runSearch());
    }
  };

  return (
    <ConfirmModal
      {...(closeModal !== undefined ? { closeModal } : {})}
      onOK={() => closeModal?.()}
      onCancel={() => closeModal?.()}
      strTitle={SGDB_PICKER_TITLE}
      strOKButtonText={SGDB_PICKER_CLOSE_BUTTON}
      bAlertDialog={true}
    >
      <Focusable
        flow-children="column"
        onButtonDown={onBodyButtonDown}
        onOKActionDescription="Select"
        actionDescriptionMap={{ [GamepadButton.TRIGGER_RIGHT]: "Search" }}
        style={{ display: "flex", flexDirection: "column", gap: "12px", width: "100%" }}
      >
        <div style={{ fontSize: "13px", color: "rgba(255,255,255,0.6)" }}>{romName}</div>
        <div style={{ fontSize: "12px", color: "rgba(255,255,255,0.5)" }}>{SGDB_PICKER_EXPLANATION}</div>
        {discardsChoices ? (
          <div style={{ fontSize: "12px", color: "#ffb74d" }}>{GAME_CHANGE_DISCARDS_CHOICES}</div>
        ) : null}

        <Focusable flow-children="row" style={{ display: "flex", gap: "8px", alignItems: "center" }}>
          <div style={{ flex: 1 }}>
            <TextField
              focusOnMount={true}
              label={SGDB_PICKER_FIELD_LABEL}
              value={term}
              onChange={(e: { target: { value: string } }) => setTerm(e.target.value)}
              // Enter (the on-screen keyboard's "Eingabe" key) runs the search,
              // not a close — the modal stays open so the user can pick a result.
              // Mirror the Search button's disabled={searching} guard.
              onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => {
                if (e.key === "Enter" && !searching) detach(runSearch());
              }}
              onFocus={scrollToTop}
            />
          </div>
          <DialogButton
            onClick={() => {
              detach(runSearch());
            }}
            onFocus={scrollToTop}
            disabled={searching}
            style={{ width: "120px", height: "40px" }}
          >
            {SGDB_PICKER_SEARCH_BUTTON}
          </DialogButton>
        </Focusable>

        {searching ? (
          <div style={{ display: "flex", justifyContent: "center", padding: "16px" }}>
            <Throbber size="32px" />
          </div>
        ) : null}

        {searchError ? <div style={{ fontSize: "12px", color: "#ff8800" }}>{searchError}</div> : null}

        {results.length > 0 ? (
          <div style={{ fontSize: "11px", color: "rgba(255,255,255,0.5)" }}>{SGDB_PICKER_RESULTS_NOTE}</div>
        ) : null}

        {results.length > 0 ? (
          <Focusable
            style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "12px" }}
            flow-children="grid"
          >
            {results.map((game) => (
              <Tile
                key={game.id}
                thumbUrl={game.thumb_url}
                title={game.name}
                subtitle={game.release_year == null ? undefined : String(game.release_year)}
                onSelect={() => {
                  detach(applySelection(game.id));
                }}
                onFocus={scrollFocusedToCenter}
                disabled={applying}
                busy={applying && chosenId === game.id}
              />
            ))}
          </Focusable>
        ) : null}
      </Focusable>
    </ConfirmModal>
  );
};
