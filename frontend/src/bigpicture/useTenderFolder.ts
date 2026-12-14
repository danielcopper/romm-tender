/**
 * Tender's folder as one page holds it: the state read on mount, the changes
 * the settings section and Main's notices make to it — a tile's choice, a
 * switch to a recorded folder, forgetting one — and the state the "Another
 * folder…" window hands over once it has chosen a typed place itself. Each
 * answers the state as it now stands, which replaces the one held; a refusal
 * keeps the state and holds the sentence it is shown with until the next
 * change.
 */

import { useEffect, useRef, useState } from "react";
import {
  chooseTenderPlace,
  forgetTenderFolderRecords,
  getTenderFolder,
  isEndpointFailure,
  logError,
  switchToRecordedTenderFolder,
} from "../api/backend";
import type { TenderFolderForgetRefusal, TenderFolderRefusal, TenderFolderState, TenderPlaceRefusal } from "../types";
import { detach } from "../utils/detach";
import { placeRefusalSentence } from "../utils/tenderFolderWording";
import { showForgetRecordedModal } from "./settings/TenderFolderModals";

export interface TenderFolderView {
  /** `undefined` while the read is in flight, `null` where it failed. */
  state: TenderFolderState | null | undefined;
  /** A change is in flight; a second one is refused until it ends. */
  busy: boolean;
  /** Why the last change was refused, as shown; `null` after one that was not. */
  refusal: string | null;
  chooseDefault: () => void;
  chooseDrive: (mountPoint: string) => void;
  /** A typed place the "Another folder…" window had accepted: the state it answered. */
  acceptTyped: (state: TenderFolderState) => void;
  switchToRecorded: (folder: string) => void;
  forget: (folder: string) => void;
}

type Answer = TenderFolderState | TenderPlaceRefusal | TenderFolderRefusal | TenderFolderForgetRefusal;

export function useTenderFolder(): TenderFolderView {
  const [state, setState] = useState<TenderFolderState | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const heldFolder = useRef<string | null>(null);

  useEffect(() => {
    let alive = true;
    detach(
      getTenderFolder()
        .then((answer) => {
          if (!alive) return;
          heldFolder.current = answer.folder;
          setState(answer);
        })
        .catch((e: unknown) => {
          logError(`Failed to read Tender's folder: ${e}`);
          if (alive) setState(null);
        }),
    );
    return () => {
      alive = false;
    };
  }, []);

  /** Hold *changed*; where it moved the folder, the open game pages read their BIOS state again. */
  const hold = (changed: TenderFolderState) => {
    const moved = heldFolder.current !== changed.folder;
    heldFolder.current = changed.folder;
    setState(changed);
    if (moved) globalThis.dispatchEvent(new CustomEvent("romm_data_changed", { detail: { type: "tender_folder" } }));
  };

  /** Run *change*: its state replaces the one held, its refusal is held to be shown. */
  const run = (change: () => Promise<Answer | null>) => {
    if (busy) return;
    setBusy(true);
    detach(
      (async () => {
        try {
          const answer = await change();
          if (answer === null) return;
          if (isEndpointFailure(answer)) {
            setRefusal(placeRefusalSentence(answer));
          } else {
            setRefusal(null);
            hold(answer);
          }
        } catch (e) {
          logError(`Failed to change Tender's folder: ${e}`);
        } finally {
          setBusy(false);
        }
      })(),
    );
  };

  return {
    state,
    busy,
    refusal,
    chooseDefault: () => run(() => chooseTenderPlace(null)),
    chooseDrive: (mountPoint) => run(() => chooseTenderPlace(mountPoint)),
    acceptTyped: (accepted) => {
      setRefusal(null);
      hold(accepted);
    },
    switchToRecorded: (folder) => run(() => switchToRecordedTenderFolder(folder)),
    forget: (folder) =>
      run(async () => ((await showForgetRecordedModal(folder)) ? forgetTenderFolderRecords(folder) : null)),
  };
}
