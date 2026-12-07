/**
 * What a BIOS row says about Tender's own part in it: how its library file
 * fills it, what lies at its place, why no link may go there, and what the last
 * attempt on this page did — one line each, under the row, on both surfaces.
 *
 * The verdict and its causes are `biosFileNote`'s; these lines are about the
 * firmware store and the links into the emulator sources, which the backend
 * states as fields (`library`, `link`, `place_refusal`) and this module only
 * words. What happened on this page — a link that could not be placed, a file
 * replaced or not, a download that arrived damaged — the page hands in as a
 * `RowAttempt`, which it keeps until it is left and never records; which
 * press replaces which line is the page's (`docs/architecture/qam-panel.md`,
 * Library, "BIOS files").
 */

import type {
  AnsweringSource,
  BiosFileStatus,
  BiosStatus,
  BiosKeptLink,
  PlatformSystemAnswer,
  PlaceRefusal,
  PlatformSystemReason,
  StoreOnly,
} from "../types";
import {
  emulatorDataReasonSentence,
  isPlatformSystemReason,
  PLATFORM_SYSTEM_FACTS,
  sourceName,
} from "./emulatorSourceWording";

/** The fields the lines are read off — both surfaces' row shapes carry them. */
export type PlaceRow = Pick<
  BiosFileStatus,
  | "library"
  | "link"
  | "linked_for"
  | "linked_for_name"
  | "place_refusal"
  | "satisfied"
  | "local_path"
  | "store_file"
  | "declared_by"
  | "declared_kind"
>;

/** A row's download that arrived damaged, in the words the backend refuses it with. */
export const DOWNLOAD_DAMAGED = "The download was damaged. Try again.";

/** What this page did to the row in its latest attempt, which the page keeps until it is left. */
export interface RowAttempt {
  /** Why a link could not be placed at the row's place. */
  linkFailure?: string;
  /** Where the file a "Replace…" moved aside went. */
  replacedTo?: string;
  /** Whether the row's download arrived damaged. */
  damaged?: boolean;
}

/**
 * The lines under one requirement row. *emulator* names the emulator the row
 * is shown for, which the missing-folder line asks the reader to start.
 */
export function biosPlaceLines(row: PlaceRow, emulator: string | null, attempt: RowAttempt = {}): string[] {
  const lines: string[] = [];
  // A folder declaration is a row of its own only while nothing lies in it and
  // no library file is recognised for it.
  if (row.declared_kind === "directory") lines.push("No BIOS image here yet");
  const library = row.library ?? null;
  if (library?.no_checksum) {
    lines.push(`RomM states no checksum for ${library.file_name}, so Tender cannot check a download.`);
  }
  if (library?.matched === "archive_name") lines.push("Matched by name: the archive's contents cannot be compared");
  if (library?.matched === "no_checksum_name") lines.push("Matched by name: this file has no known checksum");
  const refusal = row.place_refusal ?? null;
  if (refusal?.reason === "folder_missing") {
    lines.push(`${refusal.folder} does not exist yet. Start ${emulator ?? "the emulator"} once, then try again.`);
  }
  if (refusal?.reason === "root_assumed") {
    const source = sourceName(refusal.source);
    lines.push(`${source}'s settings could not be read, so Tender places nothing in ${refusal.folder}.`);
  }
  if (refusal?.reason === "folder_not_current") {
    lines.push(
      `Tender's copy is recorded under ${refusal.folder}, which the settings do not name as Tender's folder, ` +
        "so Tender links nothing here.",
    );
  }
  if (refusal?.reason === "not_installed") {
    // The only line about the place: Tender places nothing there for an emulator that is not installed, so what lies
    // there — a file, or another platform's link — is not worded.
    lines.push(`${emulator ?? "The emulator"} is not installed here, so Tender links nothing for it.`);
  } else {
    lines.push(...linkLines(row, refusal));
  }
  if (attempt.linkFailure) lines.push(`Could not place a link at ${row.local_path}: ${attempt.linkFailure}`);
  if (attempt.damaged) lines.push(DOWNLOAD_DAMAGED);
  if (attempt.replacedTo) lines.push(`Replaced. The old file is in ${attempt.replacedTo}.`);
  return lines;
}

function linkLines(row: PlaceRow, refusal: PlaceRefusal | null): string[] {
  switch (row.link) {
    case "not_linked":
      // "yet" would be false: a held-back copy is never linked here.
      return refusal?.reason === "folder_not_current" ? [] : ["In Tender's firmware store, not linked here yet"];
    case "linked_elsewhere":
      return [`Linked to Tender's copy for ${row.linked_for_name ?? ""}`];
    case "occupied":
      if (row.satisfied === false) return ["Another file lies here, and the emulator does not accept it"];
      return row.satisfied === null ? ["Another file lies here; it could not be checked"] : [];
    default:
      return [];
  }
}

/** A library row's line while the resolver's identification of its file is still out. */
export const IDENTIFYING = "Checking…";

/** What the resolver's identification said about a library file, as the page holds it. */
export type Identification = "checking" | "unknown" | readonly string[];

/**
 * The lines under one row of the library's own section: what the file's
 * content is, where the identification has answered, and that its store copy
 * is used by no emulator.
 */
export function libraryRowLines(row: PlaceRow, identification: Identification | undefined): string[] {
  const lines: string[] = [];
  if (identification === "checking") lines.push(IDENTIFYING);
  else if (Array.isArray(identification)) {
    lines.push(identification.length > 0 ? `Recognised as ${identification.join(", ")}` : "Not recognised");
  }
  if (row.store_file) lines.push("In Tender's firmware store, used by no emulator");
  return lines;
}

/** What the store-only line names beside its reason: the source that answered and the platform's system there. */
export interface StoreOnlyAnswer {
  source: AnsweringSource | null;
  platformSystem: PlatformSystemAnswer | null;
}

const KEPT = "Downloads are kept in Tender's firmware store and linked";

// The answer a caller that knows neither the source nor the platform system hands over.
const NO_ANSWER: StoreOnlyAnswer = { source: null, platformSystem: null };

/**
 * What a game's store-only line is worded from: the BIOS answer's own platform system and answering source, the core
 * read's standing in for each one the BIOS answer does not carry.
 */
export function storeOnlyAnswerOf(
  bios: Pick<BiosStatus, "emulator_source" | "platform_system">,
  core: StoreOnlyAnswer,
): StoreOnlyAnswer {
  return {
    source: bios.emulator_source ?? core.source,
    platformSystem: bios.platform_system ?? core.platformSystem,
  };
}

// When each reason's files are linked, after the fact it states (PLATFORM_SYSTEM_FACTS): a `Record` so that a reason
// added to {@link PlatformSystemReason} must be worded here.
const LINKED_ONCE: Record<PlatformSystemReason, string> = {
  no_platform_system: "once it has one",
  platform_unmatched: "once it can",
  platform_pairs_contradict: "once they agree",
  platform_system_not_here: "once it is",
  platform_system_off: "once it is switched on",
  platform_systems_several: "into none of them",
};

/**
 * The one sentence above the table where a download lands in the store and is linked nowhere, or `null` where it
 * may be linked: the emulator the resolver does not cover, no emulator source, every source switched off (the files
 * linked once a source is switched on), the platform's own reason where the source that answered has no one system
 * for it, or — where the source that would answer was not asked — that reason's own sentence, then that the files
 * are linked once the platform's system is known.
 */
export function storeOnlySentence(
  storeOnly: StoreOnly | null | undefined,
  emulator: string | null,
  platform: string,
  answer: StoreOnlyAnswer = NO_ANSWER,
): string | null {
  if (storeOnly === "unsupported") {
    return `${emulator ?? "This emulator"} is not supported yet. ${KEPT} once it is.`;
  }
  if (storeOnly === "no_source") {
    return `No emulator source is set up for ${platform}. ${KEPT} once one is.`;
  }
  if (storeOnly === null || storeOnly === undefined) return null;
  if (isPlatformSystemReason(storeOnly)) {
    const fact = answer.platformSystem === null ? null : PLATFORM_SYSTEM_FACTS[storeOnly](answer.platformSystem);
    return fact === null ? null : `${fact}. ${KEPT} ${LINKED_ONCE[storeOnly]}.`;
  }
  if (storeOnly === "switched_off") {
    return `${emulatorDataReasonSentence(storeOnly, null)} ${KEPT} once a source is switched on.`;
  }
  // The backend names no source only for no_source and switched_off above; any other reason needs it.
  if (answer.source === null) return null;
  const why = emulatorDataReasonSentence(storeOnly, answer.source, answer.platformSystem);
  return `${why} ${KEPT} once the platform's system is known.`;
}

/**
 * The delete's lines for what it left: one per folder for the links, which
 * Tender removes by itself once the source's settings can be read, and one per
 * older download, saying why it stayed. A folder the answer does not know is
 * the one the link lies in.
 */
export function keptLines(kept: readonly BiosKeptLink[] | undefined): string[] {
  const links = new Map<string, string>();
  const files: string[] = [];
  for (const entry of kept ?? []) {
    const settings = `${sourceName(entry.source)}'s settings could not be read.`;
    if (entry.kind === "file") {
      files.push(`Left ${entry.file_name ?? entry.place} in ${entry.folder}: ${whyKept(entry, settings)}`);
      continue;
    }
    const folder = entry.folder ?? entry.place.slice(0, Math.max(entry.place.lastIndexOf("/"), 0));
    links.set(
      `${entry.source}|${folder}`,
      `Left a link in ${folder}: ${settings} Tender removes it once they can be read.`,
    );
  }
  return [...links.values(), ...files];
}

function whyKept(entry: BiosKeptLink, settings: string): string {
  switch (entry.why) {
    case "not_installed":
      return `${sourceName(entry.source)} is not installed. Delete it again once it is.`;
    case "no_bios_folder":
      return `${sourceName(entry.source)} names no BIOS folder. Delete it again once it does.`;
    case "outside_bios_folder":
      return (
        `it lies outside ${sourceName(entry.source)}'s BIOS folder, so Tender does not remove it. ` +
        "Delete it yourself if you no longer need it."
      );
    default:
      return `${settings} Delete it again once they can be read.`;
  }
}

/** The download's lines for each file it found in the store without a record and moved aside before fetching. */
export function backupLines(backups: readonly string[] | undefined): string[] {
  return (backups ?? []).map((path) => {
    const name = path.slice(path.lastIndexOf("/") + 1);
    return `A different ${name} was already in Tender's firmware store. It was moved to ${path}.`;
  });
}

/** The status line after a download or a link update, where something stayed in the way; `null` where nothing did. */
export function placedSentence(result: { placed?: number; left_in_place?: number }): string | null {
  const left = result.left_in_place ?? 0;
  if (left === 0) return null;
  return `${result.placed ?? 0} placed, ${left} left in place: another file lies there`;
}
