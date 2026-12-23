/**
 * The words for an emulator a game or a platform cannot start with, and for a
 * stored pick whose label no longer exists (#2195 D5, D7, D23), and for an entry
 * the resolver gives no complete start command for (#2221 D2, D20). One home
 * for each sentence: the game page, the emulator menu, the platform page and a
 * refused start — the Play button's and Steam's own — say the same words.
 */

import { getPlatformCoreInfo, logError } from "../api/backend";
import type {
  AnsweringSource,
  CoreInfo,
  EmulatorDataReason,
  EmulatorOption,
  EmulatorStart,
  GameLaunch,
  SourceDefault,
  StartCommandReason,
  StartCommandVerdict,
  StartRemark,
  VanishedPick,
} from "../types";
import { installationSentence, isNotEstablished, notEstablishedCause } from "./emulatorInstallation";
import { chooseAnotherPointer, launchRefusal, type PickPointer } from "./gameLaunch";
import { cannotStartSentence, sourceName } from "./emulatorSourceWording";
import { LOCAL_CALL_LIMIT_MS } from "./launchGate";
import { withTimeout } from "./withTimeout";

/**
 * Whether the emulator menu offers *entry* as a pick: every entry but one the
 * resolver states not installed (#2195 D9, D23), whether Tender can start a game with it or not.
 */
export function isChoosable(entry: EmulatorOption): boolean {
  return entry.reason !== "not_installed";
}

/**
 * Whether an entry can be picked other than the one in effect — what a
 * sentence may point the reader at.
 */
export function canPickAnother(emulators: readonly EmulatorOption[], activeLabel: string | null): boolean {
  return emulators.some((entry) => isChoosable(entry) && entry.label !== activeLabel);
}

/**
 * {@link canPickAnother} for the emulator menu, which opens on a game's page
 * only when more than one emulator is listed.
 */
function gameCanPickAnother(emulators: readonly EmulatorOption[], activeLabel: string | null): boolean {
  return emulators.length > 1 && canPickAnother(emulators, activeLabel);
}

/** Which surface asks how a start refusal points at choosing another emulator. */
export type PickSurface = "menu" | "page";

/** Whether and how a start refusal on *surface* points at choosing another emulator ({@link PickPointer}). */
export function pickPointerFor(
  surface: PickSurface,
  emulators: readonly EmulatorOption[],
  activeLabel: string | null,
): PickPointer {
  if (surface === "page") return canPickAnother(emulators, activeLabel) ? "page" : false;
  return gameCanPickAnother(emulators, activeLabel);
}

/**
 * What a start refusal names beside its reason: the source that answered and the game's platform as its page names
 * it, `null` where the caller does not know them.
 */
export interface StartContext {
  source: AnsweringSource | null;
  platform: string | null;
}

const NO_CONTEXT: StartContext = { source: null, platform: null };

/**
 * Why the resolver gives no complete command for an entry, as the words after "Tender cannot start <entry> yet: ".
 * A reason this map does not hold reads as the command not being read.
 */
const COMMAND_REFUSED_BECAUSE: Record<
  Exclude<StartCommandReason, "entry_unknown">,
  (context: StartContext) => string
> = {
  command_unread: () => "how ES-DE starts it could not be read",
  desktop_file: () => "it starts through a .desktop file",
  injected_file_unread: () => "a file its command reads in could not be read",
  no_program: () => "its command names no program",
  rom_root_unknown: () => "where its games are kept could not be established",
  command_too_long: () => "its command is longer than can be read",
  frontend_build_unread: () => "which ES-DE build the source ships could not be read",
  environment_unread: () => "what it needs from RetroDECK's start could not be read",
  environment_unknown: () => "what it needs from RetroDECK's start is not known yet",
  folder_unplaced: () => "the folder it starts in could not be placed",
  systems_several: ({ source, platform }) =>
    `${source === null ? "the emulator source" : sourceName(source.kind)} has several systems for ${platform ?? "this game's platform"} and names none of them`,
  system_unknown: () => "the source does not list this game's system",
};

/** The words for a launch-command refusal: its own, else that the command could not be read. */
function commandRefusedBecause(reason: string, context: StartContext): string {
  return reason in COMMAND_REFUSED_BECAUSE
    ? COMMAND_REFUSED_BECAUSE[reason as keyof typeof COMMAND_REFUSED_BECAUSE](context)
    : COMMAND_REFUSED_BECAUSE.command_unread(context);
}

/** Whether `reason` is one of the resolver's launch-command refusals rather than the entry's installation. */
function isCommandReason(reason: string | null): boolean {
  return reason !== null && (reason in COMMAND_REFUSED_BECAUSE || reason === "entry_unknown");
}

/** The reason a start is refused where the answering source is one Tender starts no game through yet (#2221 D21). */
const SOURCE_STARTS_NO_GAMES = "source_starts_no_games";

/** Whether `reason` refuses the start for the entry's command or its installation — what is said beside the file's
 *  own refusal rather than instead of it (#2221 D20, #2698 D8). */
function isEntryStartReason(reason: string | null): boolean {
  return isCommandReason(reason) || isNotEstablished(reason);
}

/**
 * What the emulator menu says under an entry about the resolver's command for the game, or `null`, and whether
 * Tender can start the game with it: a refusal for the answering source names that source (#2221 D21), one for the
 * entry's installation says nothing beside the row's own note, any other one says why (#2221 D20).
 */
export function startVerdictLine(
  verdict: StartCommandVerdict | null,
  context: StartContext = NO_CONTEXT,
): { tenderStarts: boolean; line: string | null } {
  if (verdict === null || verdict.starts || verdict.reason === null || verdict.reason === "not_installed") {
    return { tenderStarts: true, line: null };
  }
  if (verdict.reason === SOURCE_STARTS_NO_GAMES)
    return { tenderStarts: false, line: cannotStartSentence(verdict.source ?? "") };
  if (isNotEstablished(verdict.reason)) return { tenderStarts: false, line: null };
  return { tenderStarts: false, line: commandRefusalLine(verdict.reason, context) };
}

/** Why the resolver gives no complete command for `entry`, as one sentence (#2221 D2). */
function commandRefusalSentence(reason: string, entry: string, context: StartContext = NO_CONTEXT): string {
  if (reason === "entry_unknown") return `Your choice '${entry}' no longer exists in its emulator source.`;
  return `Tender cannot start ${entry} yet: ${commandRefusedBecause(reason, context)}.`;
}

/** The emulator menu's short line for an entry the resolver gives no complete command for (#2221 D20). */
export function commandRefusalLine(reason: string, context: StartContext = NO_CONTEXT): string {
  if (reason === "entry_unknown") return "no longer exists in its emulator source";
  return `Tender cannot start it yet: ${commandRefusedBecause(reason, context)}`;
}

/** What is said beside a start the resolver's command lets go ahead, one sentence each (#2708 D1). */
export function startRemarkSentences(remarks: readonly StartRemark[] | undefined): string[] {
  return (remarks ?? []).map((remark) =>
    remark.placeholder === null
      ? "ES-DE leaves a placeholder unfilled in this command."
      : `ES-DE leaves ${remark.placeholder} unfilled in this command.`,
  );
}

/**
 * Why a `cannot_start` or `choose` answer refuses a start (`subject` is "this
 * game" or "these games" where the reason names it), or `null` for `starts`
 * and `no_entry` (handled by {@link startRefusal}). `canPick`
 * ({@link PickPointer}) appends the pointer when another entry is choosable.
 */
export function emulatorStartRefusal(
  start: EmulatorStart,
  subject: string,
  canPick: PickPointer,
  context: StartContext = NO_CONTEXT,
): string | null {
  const entry = start.entry ?? "The emulator";
  if (start.state === "cannot_start") {
    return cannotStartRefusal(start, entry, subject, chooseAnotherPointer(canPick), context);
  }
  if (start.state === "choose") return noDefaultRefusal(start.reason, entry, canPick);
  return null;
}

/** {@link emulatorStartRefusal} for a `cannot_start` answer, `pointer` ending the sentence where one is said. */
function cannotStartRefusal(
  start: EmulatorStart,
  entry: string,
  subject: string,
  pointer: string,
  context: StartContext,
): string {
  const reason = start.reason;
  if (reason === "not_installed") return `${entry} is not installed, so ${subject} cannot start.${pointer}`;
  if (reason === SOURCE_STARTS_NO_GAMES) return cannotStartSentence(start.source ?? "");
  if (reason !== null && isNotEstablished(reason)) return `${installationSentence(entry, reason)}${pointer}`;
  if (reason !== null && isCommandReason(reason)) return `${commandRefusalSentence(reason, entry, context)}${pointer}`;
  return `${entry} cannot start ${subject}.${pointer}`;
}

function chooseAnEmulatorPointer(canPick: PickPointer): string {
  if (!canPick) return "";
  if (canPick === "page") return " Choose an emulator.";
  return " Choose an emulator in the emulator menu.";
}

/** {@link emulatorStartRefusal} for a `choose` answer: no default, the shipped entry's installation not established. */
function noDefaultRefusal(reason: string | null, entry: string, canPick: PickPointer): string {
  const cause = notEstablishedCause(reason);
  const why = cause === null ? "" : ` (${cause})`;
  return `No emulator is the default, because whether ${entry} is installed could not be established${why}.${chooseAnEmulatorPointer(canPick)}`;
}

/** Whether this answer refuses a start. */
export function startRefused(start: EmulatorStart): boolean {
  return start.state === "cannot_start" || start.state === "choose";
}

/** The sentence for a stored pick whose label no longer exists in its source, naming what is used instead. */
export function vanishedPickSentence(vanished: VanishedPick): string {
  const source = vanished.source === null ? "its emulator source" : sourceName(vanished.source);
  let instead: string;
  if (vanished.used === null) instead = "there is no default to use instead";
  else if (vanished.used_layer === "platform") instead = `your platform choice '${vanished.used}' is used`;
  else instead = `the default '${vanished.used}' is used`;
  return `Your choice '${vanished.label}' no longer exists in ${source}; ${instead}.`;
}

/**
 * The platform page's lines for the emulators the user chose inside ES-DE, one
 * per source in *sources* that has such a choice, the source named where more
 * than one is listed (#2195 D25).
 */
export function frontendChoiceLines(sources: readonly SourceDefault[]): string[] {
  const named = sources.length > 1;
  return sources.flatMap((entry) => {
    if (entry.chosen_in_frontend === null) return [];
    const line = `${entry.chosen_in_frontend} chosen in ES-DE`;
    return [named ? `${sourceName(entry.kind)}: ${line}` : line];
  });
}

/**
 * The game page's line where the user chose an emulator for the game inside
 * ES-DE that is not the one Tender starts it with, or `null`. What is set in
 * ES-DE is ES-DE's; Tender's own choice is made in its emulator menu (`"menu"`)
 * or on the page itself (`"page"`, #2195 D7).
 */
export function frontendChoiceSentence(
  emulators: readonly EmulatorOption[],
  activeLabel: string | null,
  surface: "menu" | "page" = "menu",
): string | null {
  const chosen = emulators.find((entry) => entry.chosen_in_frontend);
  if (chosen === undefined || chosen.label === activeLabel) return null;
  const where = surface === "page" ? "here" : "in its emulator menu";
  return `${chosen.label} is chosen in ES-DE; Tender starts this game with the emulator chosen ${where}.`;
}

/** The sentence for a game no emulator starts: no entry is in effect, or its system lists none (#2221 D20). */
export const NO_EMULATOR_STARTS = "No emulator starts this game.";

/**
 * Why a game cannot start, or `null`: its emulator's refusal first, then its
 * file's (#2195 D2) — except where the resolver gives no complete command for
 * the entry: then both are said, the file's first (#2221 D20, #2698 D8). A game
 * no emulator starts says so, but for one whose platform's systems list
 * different emulators (`dataReason`): there is no list, which is not that no
 * emulator starts it, and the page says why beside it (#2938 D2). The one
 * composition the game page and a refused start both say.
 */
export function startRefusal(
  start: EmulatorStart,
  launch: GameLaunch | null,
  canPick: PickPointer,
  source: AnsweringSource | null = null,
  dataReason: EmulatorDataReason | null = null,
): string | null {
  if (start.state === "no_entry") return dataReason === "platform_systems_several" ? null : NO_EMULATOR_STARTS;
  const context = { source, platform: launch?.platform_name ?? null };
  const emulator = emulatorStartRefusal(start, "this game", canPick, context);
  const file = launchRefusal(launch, canPick);
  if (isEntryStartReason(start.reason) && file !== null && emulator !== null) return `${file} ${emulator}`;
  return emulator ?? file;
}

/**
 * Why a game cannot start, from its core read ({@link startRefusal}), or `null`.
 * `canPick` says whether and how the sentence points at choosing another
 * emulator; absent, it defaults to the emulator menu when another entry is
 * choosable.
 */
export function gameStartRefusal(
  info: CoreInfo,
  canPick: PickPointer = pickPointerFor("menu", info.emulators, info.active_core_label),
): string | null {
  return startRefusal(info.start, info.launch ?? null, canPick, info.emulator_source, info.emulator_data_reason);
}

/**
 * Why the ROM `romId` cannot start — with its emulator, or its file with that
 * emulator (#2195 D2) — read fresh for Steam's own Play on the shortcut, or
 * `null`. A read that fails or gets no answer in time refuses nothing: a check
 * of this kind never traps a game.
 */
export async function emulatorRefusalForRom(romId: number, context: string): Promise<string | null> {
  try {
    return gameStartRefusal(await withTimeout(getPlatformCoreInfo(romId), LOCAL_CALL_LIMIT_MS));
  } catch (e) {
    logError(`${context}: emulator check failed (allowing launch): ${e}`);
    return null;
  }
}
