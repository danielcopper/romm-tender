// The Library page's Platforms tab, driven through the page it lives on: what
// the list shows and what pressing a row does, and everything the focused
// platform's detail offers. `PlatformsTab`, `PlatformDetail` and
// `usePlatformsPage` only exist together — the tab renders what the hook holds
// and the detail acts through it — so they are exercised as one here rather
// than against a hand-built state object, which would pin the seam instead of
// the behaviour. The frame around the two tabs is in
// `frontend/src/bigpicture/LibraryPage.test.tsx`, the Collections tab in
// `CollectionsTab.test.tsx` beside this file.
//
// CATCH-REJECTION ASSERTION RULE: every catch with a state side effect is
// asserted through what the user then sees — the reverted toggle, the surfaced
// status line — never merely by the rejecting call having been made.
//
// Focus selects, so a row is selected by firing focusin on it, which is what
// Steam's navigation does; the @decky/ui stub in `frontend/src/test-setup.ts`
// forwards `onFocus` on a Focusable for exactly that reason.

import "@testing-library/jest-dom/vitest";
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { render, fireEvent, act, within } from "@testing-library/react";
import type { ReactElement } from "react";
import * as deckyUi from "@decky/ui";
import { showContextMenu, showModal } from "@decky/ui";
import { LibraryPage } from "../LibraryPage";
import { BiosTabWithState } from "../../test-utils/biosTab";
import * as backend from "../../api/backend";
import { toaster } from "../../api/host";
import { removeShortcut, setLaunchOptionsConfirmed } from "../../utils/steamShortcuts";
import { clearPlatformCollection } from "../../utils/collections";
import { setSyncProgress } from "../../utils/syncProgress";
import { biosColorForLevel } from "../../utils/biosColor";
import type {
  BiosLinkResult,
  CoreInfo,
  FirmwarePlatformExt,
  PlatformSyncSetting,
  SystemCoreInfo,
  WireReason,
} from "../../types";
import { NOTE_FONT, SECONDARY_FONT } from "../layout/pane";
import { lineWithText, throbberIn } from "../../test-utils/throbber";
import {
  coreInfo as coreInfoFixture,
  emulatorStart,
  systemCoreInfo as systemCoreInfoFixture,
} from "../../test-utils/coreFixtures";

// `scrollFocusedToCenter` is the game page tab's, not this page's: one test
// below renders that tab beside the pane to compare what the two say.
vi.mock("../../utils/scrollHelpers", () => ({
  scrollToTop: vi.fn(),
  scrollFocusedToCenter: vi.fn(),
}));
vi.mock("../../utils/steamShortcuts", () => ({
  removeShortcut: vi.fn(),
  setLaunchOptionsConfirmed: vi.fn(),
  getAllNonSteamShortcutAppIds: vi.fn(),
  getLiveRomMShortcutAppIds: vi.fn(),
}));
vi.mock("../../utils/collections", () => ({
  clearPlatformCollection: vi.fn(),
  clearAllRomMCollections: vi.fn(),
}));

const MGBA = {
  label: "mGBA",
  declared_index: null,
  chosen_in_frontend: false,
  kind: "core" as const,
  core_so: "mgba_libretro",
  emulator: "mgba_libretro.so",
  is_default: true,
  reason: null,
};
const VBA = {
  label: "VBA Next",
  declared_index: null,
  chosen_in_frontend: false,
  kind: "core" as const,
  core_so: "vba_next_libretro",
  emulator: "vba_next_libretro.so",
  is_default: false,
  reason: null,
};
// RetroDECK's PlayStation 2 core under the one command it lists twice, as
// LRPS2 and as PCSX2: one picker entry carrying both labels.
const LRPS2_PCSX2 = {
  ...MGBA,
  label: "LRPS2",
  declared_index: null,
  chosen_in_frontend: false,
  core_so: "pcsx2_libretro",
  emulator: "pcsx2_libretro.so",
};

/** What the game page's BIOS tab needs to render beside its sentence — the same
 *  platform the pane below is showing, so the two are answering about one thing. */
const GBA_CORE_INFO: CoreInfo = coreInfoFixture({
  emulators: [MGBA],
  emulator_data_available: true,
  emulator_data_reason: null,
  emulator_data_system: null,
  emulator_source: { kind: "retrodeck", starts_games: true },
  platform_system: null,
  active_core: MGBA.emulator,
  active_core_label: MGBA.label,
  platform_core_label: null,
  has_game_override: false,
});

function coreInfo(overrides: Partial<SystemCoreInfo> = {}): SystemCoreInfo {
  return systemCoreInfoFixture({
    emulators: [MGBA, VBA],
    emulator_data_available: true,
    emulator_data_reason: null,
    emulator_data_system: null,
    emulator_source: { kind: "retrodeck", starts_games: true },
    platform_system: null,
    active_core_label: "mGBA",
    ...overrides,
  });
}

function platform(overrides: Partial<PlatformSyncSetting> = {}): PlatformSyncSetting {
  // RomM's folder is the slug unless a test names another.
  const slug = overrides.slug ?? "gba";
  return { id: 1, name: "Game Boy Advance", slug, fs_slug: slug, rom_count: 12, sync_enabled: true, ...overrides };
}

function firmwareFile(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    file_name: "gba_bios.bin",
    size: 16384,
    md5: "",
    local_path: "/bios/gba_bios.bin",
    downloaded: false,
    description: "GBA BIOS",
    // A libretro core's own `.info`, which is what the description on nearly
    // every row here is — and the only declaration whose prose is shown at all.
    declaration: "read" as const,
    wanted: "needed" as const,
    required_by_active: true,
    on_server: true,
    ...overrides,
  };
}

function firmwarePlatform(
  overrides: Omit<Partial<FirmwarePlatformExt>, "active_core_label"> & { active_core_label?: string | null } = {},
): FirmwarePlatformExt {
  // The backend's shape: a launching emulator that is identified has a label
  // and an entry of its own; a platform with no pick (`active_core_label:
  // null`, as the backend sends it) has neither.
  const { active_core_label: given, ...rest } = overrides;
  const label = given === undefined ? "mGBA" : given;
  return {
    platform_slug: "gba",
    ...(label === null ? {} : { active_core_label: label }),
    emulator_tabs:
      label === null ? [] : [{ emulator: "mgba_libretro.so", label, launching: true, requirements_met: null }],
    files: [firmwareFile()],
    has_games: true,
    bios_level: "missing",
    required_count: 1,
    required_downloaded: 0,
    required_withheld: 0,
    server_count: 1,
    local_count: 0,
    ratio_server_count: 1,
    ratio_local_count: 0,
    deletable_count: 0,
    emulator_data_reason: null,
    emulator_data_system: null,
    emulator_source: { kind: "retrodeck", starts_games: true },
    platform_system: null,
    locating: "by-name",
    ...rest,
  };
}

/**
 * What the backend answers for a platform whose reading did not happen — no
 * system, no installation, a refused or sealed catalogue: no pick, no row, no
 * entry per emulator, and a verdict nothing established.
 */
function unreadPlatform(slug: string): FirmwarePlatformExt {
  return firmwarePlatform({
    platform_slug: slug,
    active_core_label: null,
    files: [],
    has_games: false,
    bios_level: "unknown",
    emulator_read: false,
    locating: "unestablished",
    required_count: 0,
    required_downloaded: 0,
    server_count: 0,
    local_count: 0,
    ratio_server_count: 0,
    ratio_local_count: 0,
  });
}

/**
 * Seed BOTH halves of the page's BIOS read: the overview's `server_offline`,
 * and each platform's own answer from one list of platforms.
 *
 * One fixture, because a test that seeded only the overview would leave every
 * per-platform read unmocked — which is a rejected promise, i.e. a read that
 * failed, and the page words that differently from every state these tests are
 * about. A platform not in the list answers as one whose reading did not
 * happen ({@link unreadPlatform}): no system or emulator source behind it.
 */
function mockFirmware(platforms: FirmwarePlatformExt[], opts: { serverOffline?: boolean } = {}): void {
  vi.mocked(backend.getFirmwareStatus).mockResolvedValue({
    success: true,
    server_offline: opts.serverOffline ?? false,
  });
  vi.mocked(backend.getPlatformFirmwareStatus).mockImplementation(async (slug: string) => ({
    success: true,
    platform: platforms.find((p) => p.platform_slug === slug) ?? unreadPlatform(slug),
  }));
}

/** One per-platform read the page has issued and is waiting on. */
interface PendingRead {
  slug: string;
  answer: (platform: FirmwarePlatformExt) => void;
}

/**
 * Hold every per-platform read open, so a test can see WHICH platform was asked
 * for and WHEN, and decide the order the answers come back in.
 *
 * The page asks one platform at a time and reorders around the reader, so the
 * queue is behaviour rather than plumbing: a test that let the answers resolve
 * on their own would see the finished list and none of the decisions that built
 * it. Returns the live list of outstanding reads, in the order they were issued.
 */
function deferredPlatformReads(): PendingRead[] {
  const pending: PendingRead[] = [];
  vi.mocked(backend.getPlatformFirmwareStatus).mockImplementation(
    (slug: string) =>
      new Promise((resolve) => {
        pending.push({ slug, answer: (platform) => resolve({ success: true, platform }) });
      }),
  );
  return pending;
}

/** Answer the outstanding read for *slug* and let the page settle. */
async function resolveRead(pending: PendingRead[], slug: string, platform: FirmwarePlatformExt): Promise<void> {
  const read = pending.find((p) => p.slug === slug);
  if (!read) throw new Error(`no read outstanding for ${slug}`);
  await act(async () => {
    read.answer(platform);
    for (let i = 0; i < 6; i++) await Promise.resolve();
  });
}

const flushAsync = () =>
  act(async () => {
    for (let i = 0; i < 6; i++) await Promise.resolve();
  });

/** Fire the focus event Steam's navigation fires when a row takes focus.
 *  A list row is the one Focusable that wraps a single toggle — the panes and
 *  the list itself are Focusables too, and each of them holds every toggle. */
async function focusRow(container: HTMLElement, name: string): Promise<void> {
  const row = [...container.querySelectorAll<HTMLElement>('[data-testid="focusable"]')].find(
    (el) => el.textContent.includes(name) && el.querySelectorAll('[data-testid="toggle-input"]').length === 1,
  );
  if (!row) throw new Error(`no list row for ${name}`);
  await act(async () => {
    fireEvent.focusIn(row);
    for (let i = 0; i < 6; i++) await Promise.resolve();
  });
}

/** The core picker's button — an icon in the header line, so it has no text to
 *  find it by. `title` is what Steam's own icon buttons are identified by, and
 *  it is what a mouse user sees on hover. */
/** The header's core chip. Always rendered since the device round — disabled
 *  with the reason in its title where there is nothing to pick — so it is found
 *  by position rather than by the one title it carries when it is live. */
/** The parts of the line under the platform's name, each its own element. */
function factParts(container: HTMLElement): HTMLElement[] {
  const line = container.querySelector('[data-testid="platform-facts"]');
  return line ? [...line.querySelectorAll<HTMLElement>(":scope > span")] : [];
}

/** Each part's text, without the separator it carries in front. */
function factTexts(container: HTMLElement): string[] {
  return factParts(container).map((el) => el.textContent.replace(/^· /, ""));
}

/** The counts line's parts, each without the separator it carries in front. */
function countParts(container: HTMLElement): HTMLElement[] {
  const line = container.querySelector('[data-testid="platform-counts"]');
  return line ? [...line.querySelectorAll<HTMLElement>(":scope > span")] : [];
}

function countTexts(container: HTMLElement): string[] {
  return countParts(container).map((el) => el.textContent.replace(/^· /, ""));
}

function factPart(container: HTMLElement, text: string): HTMLElement | undefined {
  return factParts(container).find((el) => el.textContent.replace(/^· /, "") === text);
}

function coreButton(container: HTMLElement): HTMLButtonElement | null {
  return container.querySelector<HTMLButtonElement>('[data-testid="wide-page-body"] button[title]');
}

function buttonByText(container: HTMLElement, text: string): HTMLButtonElement | undefined {
  return [...container.querySelectorAll("button")].find((b) => b.textContent === text);
}

/** A list row's sync toggle, found the way {@link focusRow} finds the row. */
function rowToggle(container: HTMLElement, name: string): HTMLInputElement {
  const row = [...container.querySelectorAll<HTMLElement>('[data-testid="focusable"]')].find(
    (el) => el.textContent.includes(name) && el.querySelectorAll('[data-testid="toggle-input"]').length === 1,
  );
  if (!row) throw new Error(`no list row for ${name}`);
  return row.querySelector<HTMLInputElement>('[data-testid="toggle-input"]')!;
}

async function press(el: HTMLElement): Promise<void> {
  await act(async () => {
    fireEvent.click(el);
    for (let i = 0; i < 6; i++) await Promise.resolve();
  });
}

type WriteAnswer = { success: boolean; reason?: WireReason; message?: string };

/** A sync write held open until the test answers it. */
function held(): { promise: Promise<WriteAnswer>; answer: (value: WriteAnswer) => Promise<void> } {
  let resolve: (value: WriteAnswer) => void = () => {};
  const promise = new Promise<WriteAnswer>((r) => {
    resolve = r;
  });
  return {
    promise,
    answer: async (value: WriteAnswer) => {
      await act(async () => {
        resolve(value);
        for (let i = 0; i < 6; i++) await Promise.resolve();
      });
    },
  };
}

/** The pane's own On-disk palette, spelled out here so a silent change to one of
 *  the four states the device pass asked for fails rather than passes. */
const GREEN = "#5ba32b";
const RED = "#d94126";
const PALE_GREEN = "#8fc46b";
const GREY = "#8f98a0";
const AMBER = "#d4a72c";
const VIOLET = "#a48fd4";

/** The BIOS table's verdict marks, in row order: the glyph and the colour it is
 *  drawn in. The glyph carries the verdict and the colour carries the need, so a
 *  test that read only one of them would pass on half the encoding. */
function diskMarks(container: HTMLElement): { glyph: string; color: string }[] {
  return [...container.querySelectorAll<HTMLElement>('[data-testid="disk-mark"]')].map((el) => ({
    glyph: el.textContent.trim(),
    color: el.style.color,
  }));
}

/** What each verdict mark SAYS, in row order — the row's tooltip, and the same
 *  string the legend's line for that mark carries. The glyph and colour no
 *  longer identify a mark on their own: red ✗ is both a missing required file
 *  and a console with none of its images. */
function diskMarkTitles(container: HTMLElement): string[] {
  return [...container.querySelectorAll<HTMLElement>('[data-testid="disk-mark"]')].map((el) => el.title);
}

/** The second mark, one per row whose file the RomM library does not hold. Read
 *  separately from the verdict marks on purpose: the two are additive, so a test
 *  that folded them into one list could not tell a replaced mark from an added
 *  one. */
function libraryMarks(container: HTMLElement): { glyph: string; color: string }[] {
  return [...container.querySelectorAll<HTMLElement>('[data-testid="library-mark"]')].map((el) => ({
    glyph: el.textContent.trim(),
    color: el.style.color,
  }));
}

/** The BIOS table's Contents cells, by their exact text.
 *  Exact rather than a substring of the pane: "unknown" is also a word in the
 *  readiness summary above the table, so a substring match would pass on a cell
 *  that says nothing of the kind. */
function contentsCells(container: HTMLElement): string[] {
  const cells = [...container.querySelectorAll("span")].map((s) => s.textContent);
  return cells.filter((text) =>
    /^(—|an image|\d+ images?|no image|not established — .*|right file|wrong file — .*|refused — .*|not comparable — .*|not recognised|could not be read|not checked)$/.test(
      text,
    ),
  );
}

function lastModalProps<T = Record<string, unknown>>(): T | null {
  const calls = vi.mocked(showModal).mock.calls;
  const el = calls[calls.length - 1]?.[0] as ReactElement<T> | undefined;
  return el?.props ?? null;
}

/** Accept the ConfirmModal the last showModal call carried. */
async function confirmLastModal(): Promise<void> {
  const props = lastModalProps<{ onOK?: () => void }>();
  await act(async () => {
    props?.onOK?.();
    for (let i = 0; i < 8; i++) await Promise.resolve();
  });
}

/** Render the Menu the last showContextMenu call carried, and press one entry. */
async function pickFromCoreMenu(label: string): Promise<void> {
  const calls = vi.mocked(showContextMenu).mock.calls;
  const menu = calls[calls.length - 1]?.[0] as ReactElement | undefined;
  if (!menu) throw new Error("no context menu was shown");
  const { container } = render(menu);
  const entry = [...container.querySelectorAll("button")].find((b) => b.textContent.startsWith(label));
  if (!entry) throw new Error(`no menu entry starting with ${label}`);
  await act(async () => {
    fireEvent.click(entry);
    for (let i = 0; i < 10; i++) await Promise.resolve();
  });
}

describe("Library › Platforms", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: [platform()] });
    mockFirmware([firmwarePlatform()]);
    vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
      platforms: [{ slug: "gba", fs_slug: "gba", name: "GBA", count: 9, reachable_count: 9 }],
    });
    vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(coreInfo());
    vi.mocked(backend.countPlatformSaves).mockResolvedValue({ count: 3 });
    vi.mocked(backend.savePlatformSync).mockResolvedValue({ success: true, message: "" });
    vi.mocked(backend.setAllPlatformsSync).mockResolvedValue({ success: true, message: "" });
    vi.mocked(backend.getCollections).mockResolvedValue({ success: true, collections: [] });
    vi.mocked(backend.debugLog).mockResolvedValue(undefined);
    vi.mocked(clearPlatformCollection).mockResolvedValue(undefined);
  });

  afterEach(() => {
    act(() => {
      setSyncProgress({ running: false, stage: "", current: 0, total: 0, message: "", runId: "" });
    });
  });

  // ------------------------------------------------------------------
  // The list
  // ------------------------------------------------------------------
  describe("the list", () => {
    const threePlatforms = [
      platform({ id: 1, name: "Nintendo 64", slug: "n64", sync_enabled: false }),
      platform({ id: 2, name: "Game Boy Advance", slug: "gba", sync_enabled: true }),
      platform({ id: 3, name: "Dreamcast", slug: "dc", sync_enabled: true }),
    ];
    const REFUSED = { success: false, reason: "blocked_by_migration" as const, message: "Migration pending" };

    it("groups Synced above Available, alphabetical inside each", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const text = container.textContent;
      expect(text.indexOf("SYNCED (2)")).toBeLessThan(text.indexOf("Dreamcast"));
      expect(text.indexOf("Dreamcast")).toBeLessThan(text.indexOf("Game Boy Advance"));
      expect(text.indexOf("Game Boy Advance")).toBeLessThan(text.indexOf("AVAILABLE (1)"));
      expect(text.indexOf("AVAILABLE (1)")).toBeLessThan(text.indexOf("Nintendo 64"));
    });

    it("keeps the order frozen when a row is toggled off", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const toggles = container.querySelectorAll<HTMLInputElement>('[data-testid="toggle-input"]');
      await act(async () => {
        fireEvent.click(toggles[0]!);
        await Promise.resolve();
      });

      // Dreamcast is now off and still stands first, under Synced.
      const text = container.textContent;
      expect(text.indexOf("Dreamcast")).toBeLessThan(text.indexOf("AVAILABLE (1)"));
      expect(toggles[0]!.checked).toBe(false);
    });

    it("keeps the BIOS number out of the row and puts it in the row's own words", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      mockFirmware([
        firmwarePlatform({ required_count: 5, required_downloaded: 3, bios_level: "partial" }),
        firmwarePlatform({ platform_slug: "n64", required_count: 0, bios_level: "ok", files: [] }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      // The list carries the dot and the name; the number lives in the detail
      // pane a keypress away, and in the row's title for a mouse — which is the
      // pane's own sentence, so the count arrives inside it rather than as a
      // ratio of the row's own devising.
      const rows = [...container.querySelectorAll<HTMLElement>("[title]")];
      const gba = rows.find((el) => el.textContent.includes("Game Boy Advance"));
      const n64 = rows.find((el) => el.textContent.includes("Nintendo 64"));
      expect(gba?.title).toBe("3 of 5 files mGBA opens by name are in place");
      // The set the count was taken over, named by the pick it was taken for.
      expect(n64?.title).toBe("mGBA marks none of its BIOS files as required");
      expect(gba?.textContent).not.toContain("3 / 5");
      expect(container.querySelector('[data-testid="bios-dot-n64"]')).toBeTruthy();
    });

    it("names the emulator an empty required count is about, where the pick has a name", async () => {
      // The row's words are literally the detail pane's: both read
      // `utils/biosSummary.ts`, so a reader who hovers here and then opens the
      // pane meets one sentence rather than two. The name comes off the same
      // firmware payload the count came off — never off the core read beside
      // it, which is a second resolution of one question.
      mockFirmware([firmwarePlatform({ required_count: 0, bios_level: "ok", active_core_label: "mGBA", files: [] })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const row = [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
        el.textContent.includes("Game Boy Advance"),
      );
      expect(row?.title).toBe("mGBA marks none of its BIOS files as required");
    });

    it("words a payload that carries no level from the counts alone", async () => {
      // `bios_level` is optional on the wire, so the row has to word a payload
      // without one. The module answers it from the comparison the level itself
      // makes rather than defaulting into one of the seven states by fiat —
      // and the row shows whatever that answer is, having none of its own.
      const platform = firmwarePlatform({
        required_count: 2,
        required_downloaded: 2,
        active_core_label: "mGBA",
        files: [],
      });
      delete platform.bios_level;
      mockFirmware([platform]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const row = [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
        el.textContent.includes("Game Boy Advance"),
      );
      expect(row?.title).toBe("All 2 files mGBA opens by name are in place");
    });

    it("says in words what the dot could not say, for a platform the read cannot speak for", async () => {
      // The dot is now the only BIOS signal in the row, so its title has to
      // carry every state the number used to distinguish — including the two
      // the detail pane words apart. This is the narrower of them: the ONE
      // emulator this platform launches with could not be asked, which the
      // shared sentence says and the old short note did not.
      mockFirmware([firmwarePlatform({ bios_level: "unknown", required_count: 0, required_withheld: 0 })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const row = [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
        el.textContent.includes("Game Boy Advance"),
      );
      expect(row?.title).toBe("Nothing could be established about what mGBA needs");
    });

    it("states the ratio once, beside BIOS FILES, in the dot's own colour", async () => {
      // The row used to print the number beside the name and the pane's header
      // line carried a second copy. On the device the row's earned nothing in a
      // line you scan past, and the header's width was what wrapped that line
      // three times — so one statement is left, and it takes the same mapping
      // the dot takes.
      mockFirmware([firmwarePlatform({ required_count: 2, required_downloaded: 0, bios_level: "missing" })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const row = [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
        el.textContent.includes("Game Boy Advance"),
      );
      expect(row?.textContent).not.toContain("0 / 2");
      // The ratio's one home is the pane's coloured note, asserted below. The
      // row's title states the same shortfall in the shared sentence, which is
      // the pane's other half — not a second spelling of the note.
      expect(row?.title).toBe("0 of 2 files mGBA opens by name are in place");
      expect(container.querySelector<HTMLElement>('[data-testid="bios-dot-gba"]')!.style.backgroundColor).toBe(
        biosColorForLevel("missing"),
      );
      // Once on the pane, and never as the header's own badge.
      expect(container.textContent).not.toContain("BIOS 0 / 2");
      const note = [...container.querySelectorAll<HTMLElement>("span")].find(
        (el) => el.textContent === "0 / 2 required",
      );
      expect(note).toBeTruthy();
      expect(note!.style.color).toBe(biosColorForLevel("missing"));
    });

    it("keeps the dot grey rather than dropping it where there is no level", async () => {
      // Drawn on every row: a dot that comes and goes shifts each name beside
      // it, and the list is meant to be scanned down its left edge. Grey is the
      // colour for "no level", which is what the shared mapping answers.
      mockFirmware([]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const dot = container.querySelector<HTMLElement>('[data-testid="bios-dot-gba"]');
      expect(dot).not.toBeNull();
      expect(dot!.style.backgroundColor).toBe(biosColorForLevel(null));
    });

    it("draws a row still waiting for its answer apart from one nothing could be established for", async () => {
      // The distinction this whole lazy read stands on. The waiting row holds no
      // entry yet and the other holds one whose level is unknown, so the level
      // cannot tell them apart — the read state does. If they render alike the
      // reader takes "nothing could be established" off a platform whose turn
      // has not come — which is most of the list, for the first seconds of every
      // visit. A solid dot is an answer; an outline is the absence of one.
      mockFirmware([firmwarePlatform()]);
      const pending = deferredPlatformReads();
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const dot = () => container.querySelector<HTMLElement>('[data-testid="bios-dot-gba"]')!;
      const rowTitle = () =>
        [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
          el.textContent.includes("Game Boy Advance"),
        )?.title;
      expect(dot().style.backgroundColor).toBe("transparent");
      expect(dot().style.border).toContain(biosColorForLevel(null));
      expect(rowTitle()).toBe("Checking this platform's BIOS files…");
      expect(container.textContent).toContain("Checking what this platform needs…");
      expect(container.textContent).not.toContain("Nothing could be established");

      // The same row once a reading that did not happen is in: a solid dot,
      // and words that are an answer rather than a wait.
      await resolveRead(pending, "gba", unreadPlatform("gba"));

      expect(dot().style.backgroundColor).toBe(biosColorForLevel("unknown"));
      expect(dot().style.border).toBe("");
      expect(rowTitle()).toBe("Nothing could be established about what the launching emulator needs");
      expect(container.textContent).not.toContain("Checking what this platform needs…");
    });

    it("puts the throbber beside the line that says the answer is still out", async () => {
      mockFirmware([firmwarePlatform()]);
      const pending = deferredPlatformReads();
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const waiting = () => container.querySelector<HTMLElement>('[data-testid="waiting-line"]');
      expect(waiting()?.textContent).toBe("Checking what this platform needs…");
      expect(waiting()?.querySelector('[data-testid="spinner"]')).not.toBeNull();

      await resolveRead(pending, "gba", unreadPlatform("gba"));

      expect(waiting()).toBeNull();
    });

    it("asks the platform the reader is on before the ones above it", async () => {
      // The answers arrive one at a time, so the order is the only thing that
      // decides how long the open pane waits. The reader is looking at this one.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba" }),
          platform({ id: 2, name: "Nintendo 64", slug: "n64" }),
          platform({ id: 3, name: "Super Nintendo", slug: "snes" }),
        ],
      });
      mockFirmware([
        firmwarePlatform(),
        firmwarePlatform({ platform_slug: "n64" }),
        firmwarePlatform({ platform_slug: "snes" }),
      ]);
      const pending = deferredPlatformReads();
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      // Top-down to start with: nobody has moved, so the first row is the one
      // whose pane is open.
      expect(pending.map((p) => p.slug)).toEqual(["gba"]);

      await focusRow(container, "Super Nintendo");
      await resolveRead(pending, "gba", firmwarePlatform());

      // Not "n64", which is what walking the list in order would have asked.
      expect(pending.map((p) => p.slug)).toEqual(["gba", "snes"]);
    });

    it("stops asking when the reader leaves the page", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba" }),
          platform({ id: 2, name: "Nintendo 64", slug: "n64" }),
        ],
      });
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64" })]);
      const pending = deferredPlatformReads();
      const { unmount } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      expect(pending.map((p) => p.slug)).toEqual(["gba"]);

      unmount();
      await resolveRead(pending, "gba", firmwarePlatform());

      // The answer that was already in flight comes back to nobody, and the
      // platform behind it is never asked for: the walk is not work that
      // outlives the page it is for.
      expect(pending.map((p) => p.slug)).toEqual(["gba"]);
    });

    it("reads every platform the list shows, top to bottom", async () => {
      // The payload's order is not the list's: the list puts Synced above
      // Available and sorts each by name. The walk follows what the reader
      // sees.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Super Nintendo", slug: "snes", sync_enabled: false }),
          platform({ id: 2, name: "Game Boy Advance", slug: "gba", sync_enabled: true }),
          platform({ id: 3, name: "Nintendo 64", slug: "n64", sync_enabled: false }),
          platform({ id: 4, name: "Dreamcast", slug: "dc", sync_enabled: true }),
        ],
      });
      mockFirmware([]);
      const pending = deferredPlatformReads();
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      for (const slug of ["dc", "gba", "n64", "snes"]) {
        await resolveRead(pending, slug, unreadPlatform(slug));
      }

      const shown = [...container.querySelectorAll<HTMLElement>('[data-testid^="bios-dot-"]')].map((dot) =>
        dot.dataset.testid!.replace("bios-dot-", ""),
      );
      expect(shown).toEqual(["dc", "gba", "n64", "snes"]);
      expect(pending.map((p) => p.slug)).toEqual(shown);
    });

    it("shows the selector and the verdict of a platform with no synced game and no BIOS file in the library", async () => {
      // PlayStation 2 as the device has it: games on RomM, none synced, no
      // BIOS file in the library. Its emulator still needs an image, and the
      // page has to say so.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Nintendo 64", slug: "n64", sync_enabled: true }),
          platform({ id: 2, name: "PlayStation 2", slug: "ps2", sync_enabled: false }),
        ],
      });
      const ps2 = firmwarePlatform({
        platform_slug: "ps2",
        has_games: false,
        active_core_label: "PCSX2",
        files: [
          firmwareFile({
            file_name: "scph39001.bin",
            on_server: false,
            declared_by: "PCSX2",
            satisfied: false,
            fetch_for_required: true,
          }),
        ],
        emulator_tabs: [
          { emulator: "PCSX2", label: "PCSX2", launching: true, requirements_met: false },
          { emulator: "pcsx2_libretro.so", label: "LRPS2", launching: false, requirements_met: false, rows: [] },
        ],
        server_count: 0,
        local_count: 0,
        ratio_server_count: 0,
        ratio_local_count: 0,
      });
      mockFirmware([firmwarePlatform({ platform_slug: "n64" }), ps2]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await focusRow(container, "PlayStation 2");

      expect(container.querySelector<HTMLElement>('[data-testid="bios-dot-ps2"]')!.style.backgroundColor).toBe(
        biosColorForLevel("missing"),
      );
      expect(container.querySelector('[data-testid="emulator-selector"]')).not.toBeNull();
      expect(container.textContent).toContain("The one file PCSX2 opens by name is not in place");
      expect(container.textContent).not.toContain("Checking what this platform needs…");
    });

    it("drops an answer from a previous visit rather than writing it over this one's", async () => {
      // Leaving and coming back builds a fresh page whose rows are read again.
      // The first visit's answer is still out, and it is about a state this
      // visit has already re-read — so it is dropped, not written.
      mockFirmware([firmwarePlatform()]);
      const stale = deferredPlatformReads();
      const first = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      first.unmount();

      mockFirmware([firmwarePlatform({ bios_level: "ok", required_count: 1, required_downloaded: 1 })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      expect(container.querySelector<HTMLElement>('[data-testid="bios-dot-gba"]')!.style.backgroundColor).toBe(
        biosColorForLevel("ok"),
      );

      await resolveRead(stale, "gba", firmwarePlatform({ bios_level: "missing" }));

      expect(container.querySelector<HTMLElement>('[data-testid="bios-dot-gba"]')!.style.backgroundColor).toBe(
        biosColorForLevel("ok"),
      );
    });

    it("toggles a platform optimistically through its own folder", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const toggle = container.querySelector<HTMLInputElement>('[data-testid="toggle-input"]')!;
      await act(async () => {
        fireEvent.click(toggle);
        await Promise.resolve();
      });

      expect(vi.mocked(backend.savePlatformSync)).toHaveBeenCalledWith("gba", false);
      expect(toggle.checked).toBe(false);
    });

    it("puts the toggle back when the write is rejected, and says so", async () => {
      vi.mocked(backend.savePlatformSync).mockRejectedValue(new Error("offline"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const toggle = container.querySelector<HTMLInputElement>('[data-testid="toggle-input"]')!;
      await act(async () => {
        fireEvent.click(toggle);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      expect(toggle.checked).toBe(true);
      expect(within(container).getByTestId("status-list").textContent).toBe(
        "Could not save that; the change was undone.",
      );
    });

    it("puts the toggle back and carries the backend's words when the write is refused", async () => {
      // A refusal resolves — the migration rule answers `{success: false, …}`
      // without throwing — so the reverted row is the only thing the reader
      // would otherwise see, and it is what a toggle that never moved looks
      // like.
      vi.mocked(backend.savePlatformSync).mockResolvedValue({
        success: false,
        reason: "blocked_by_migration",
        message: "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss.",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const toggle = container.querySelector<HTMLInputElement>('[data-testid="toggle-input"]')!;
      await act(async () => {
        fireEvent.click(toggle);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      expect(toggle.checked).toBe(true);
      expect(within(container).getByTestId("status-list").textContent).toBe(
        "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss.",
      );
    });

    it("takes the line back on the next write that succeeds", async () => {
      vi.mocked(backend.savePlatformSync).mockResolvedValueOnce({
        success: false,
        reason: "blocked_by_migration",
        message: "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss.",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const toggle = container.querySelector<HTMLInputElement>('[data-testid="toggle-input"]')!;
      await act(async () => {
        fireEvent.click(toggle);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });
      expect(within(container).getByTestId("status-list").textContent).toBe(
        "Pending RetroDECK migration. Open the Tender menu (QAM) to migrate or dismiss.",
      );

      await act(async () => {
        fireEvent.click(toggle);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      expect(container.querySelector('[data-testid="status-list"]')).toBeNull();
      expect(toggle.checked).toBe(false);
    });

    it("enables and disables every platform from above the groups", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Disable all")!);
        await Promise.resolve();
      });
      expect(vi.mocked(backend.setAllPlatformsSync)).toHaveBeenCalledWith(false);
      for (const t of container.querySelectorAll<HTMLInputElement>('[data-testid="toggle-input"]')) {
        expect(t.checked).toBe(false);
      }
    });

    it("restores the previous set when Enable all is rejected, and says so", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      vi.mocked(backend.setAllPlatformsSync).mockRejectedValue(new Error("offline"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Enable all")!);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      const checked = [...container.querySelectorAll<HTMLInputElement>('[data-testid="toggle-input"]')].map(
        (t) => t.checked,
      );
      // Dreamcast, GBA on; Nintendo 64 off — exactly the pre-press set.
      expect(checked).toEqual([true, true, false]);
      expect(within(container).getByTestId("status-list").textContent).toBe(
        "Could not save that; the change was undone.",
      );
    });

    it("restores the previous set and says why when Enable all is refused", async () => {
      // The RomM listing behind this write can fail on its own, and then the
      // endpoint answers `{success: false, …}` rather than throwing — which
      // left every toggle flipped on over a write that never landed. Reverting
      // without the line only trades that for a silent flip back.
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      vi.mocked(backend.setAllPlatformsSync).mockResolvedValue({
        success: false,
        message: "Cannot reach RomM. Check the server address.",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Enable all")!);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      const checked = [...container.querySelectorAll<HTMLInputElement>('[data-testid="toggle-input"]')].map(
        (t) => t.checked,
      );
      expect(checked).toEqual([true, true, false]);
      expect(within(container).getByTestId("status-list").textContent).toBe(
        "Cannot reach RomM. Check the server address.",
      );
    });

    it("says so when the platform list itself cannot be read", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: false, platforms: [] });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Could not read your platforms");
    });

    it("says RomM's platform list could not be read, not the connection, when RomM answered with one it cannot", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: false,
        platforms: [],
        reason: "platform_listing_unreadable",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RomM answered, but its platform list could not be read. Check your platforms in RomM and open the page again.",
      );
      expect(container.textContent).not.toContain("Check the connection to RomM");
    });

    it("says so when the platform read throws", async () => {
      vi.mocked(backend.getPlatforms).mockRejectedValue(new Error("net"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Could not read your platforms");
    });

    describe("a sync write that answers late", () => {
      const listStatus = (c: HTMLElement) => c.querySelector('[data-testid="status-list"]')?.textContent ?? null;

      beforeEach(() => {
        vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      });

      it("shows what is stored after a platform is switched twice and both writes are refused", async () => {
        const on = held();
        const off = held();
        vi.mocked(backend.savePlatformSync).mockReturnValueOnce(on.promise).mockReturnValueOnce(off.promise);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await press(rowToggle(container, "Nintendo 64"));
        await press(rowToggle(container, "Nintendo 64"));

        await on.answer(REFUSED);
        await off.answer(REFUSED);

        expect(rowToggle(container, "Nintendo 64").checked).toBe(false);
      });

      it("keeps a platform's newest value when an older write is refused, and shows it once the newest is stored", async () => {
        const first = held();
        const second = held();
        const third = held();
        vi.mocked(backend.savePlatformSync)
          .mockReturnValueOnce(first.promise)
          .mockReturnValueOnce(second.promise)
          .mockReturnValueOnce(third.promise);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        for (let i = 0; i < 3; i++) await press(rowToggle(container, "Nintendo 64"));

        await first.answer(REFUSED);
        expect(rowToggle(container, "Nintendo 64").checked).toBe(true);
        await second.answer({ success: true });
        await third.answer({ success: true });

        expect(rowToggle(container, "Nintendo 64").checked).toBe(true);
      });

      it("leaves a platform switched on its own since alone when an earlier Enable all is refused", async () => {
        const batch = held();
        vi.mocked(backend.setAllPlatformsSync).mockReturnValueOnce(batch.promise);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await press(buttonByText(container, "Enable all")!);
        // Dreamcast was on before the batch, and is switched off and stored
        // on its own while the batch is out.
        await press(rowToggle(container, "Dreamcast"));

        await batch.answer(REFUSED);

        expect(rowToggle(container, "Dreamcast").checked).toBe(false);
        expect(rowToggle(container, "Game Boy Advance").checked).toBe(true);
        expect(rowToggle(container, "Nintendo 64").checked).toBe(false);
        // The single switch is the later write in the list column, and it was
        // stored, so the batch's refusal has nothing left to say there.
        expect(listStatus(container)).toBeNull();
      });

      it("leaves a platform to its own write still out when an earlier Enable all is refused", async () => {
        const batch = held();
        const single = held();
        vi.mocked(backend.setAllPlatformsSync).mockReturnValueOnce(batch.promise);
        vi.mocked(backend.savePlatformSync).mockReturnValueOnce(single.promise);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await press(buttonByText(container, "Enable all")!);
        // Dreamcast is on in the read, and is switched off on its own while the
        // batch is out; that write has not answered when the batch is refused.
        await press(rowToggle(container, "Dreamcast"));

        await batch.answer(REFUSED);
        expect(rowToggle(container, "Dreamcast").checked).toBe(false);
        expect(rowToggle(container, "Nintendo 64").checked).toBe(false);
        expect(listStatus(container)).toBeNull();

        await single.answer(REFUSED);
        expect(rowToggle(container, "Dreamcast").checked).toBe(true);
        expect(listStatus(container)).toBe("Migration pending");
      });

      it("says nothing in the list column once a later write has succeeded", async () => {
        const first = held();
        vi.mocked(backend.savePlatformSync).mockReturnValueOnce(first.promise).mockResolvedValueOnce({ success: true });
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await press(rowToggle(container, "Nintendo 64"));
        await press(rowToggle(container, "Game Boy Advance"));

        await first.answer({ success: false, message: "Too late" });

        expect(listStatus(container)).toBeNull();
        expect(rowToggle(container, "Nintendo 64").checked).toBe(false);
      });

      it("does not take back a later refusal's line when an earlier write succeeds", async () => {
        const first = held();
        vi.mocked(backend.savePlatformSync)
          .mockReturnValueOnce(first.promise)
          .mockResolvedValueOnce({ success: false, message: "Refused" });
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await press(rowToggle(container, "Nintendo 64"));
        await press(rowToggle(container, "Game Boy Advance"));
        expect(listStatus(container)).toBe("Refused");

        await first.answer({ success: true });

        expect(listStatus(container)).toBe("Refused");
        expect(rowToggle(container, "Nintendo 64").checked).toBe(true);
      });
    });

    describe("a refused write after one that was stored", () => {
      beforeEach(() => {
        vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: threePlatforms });
      });

      it("puts a platform back to what its last stored write set", async () => {
        vi.mocked(backend.savePlatformSync).mockResolvedValueOnce({ success: true }).mockResolvedValueOnce(REFUSED);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        // Nintendo 64 is off in the read; switched on and stored, then off and refused.
        await press(rowToggle(container, "Nintendo 64"));
        await press(rowToggle(container, "Nintendo 64"));

        expect(rowToggle(container, "Nintendo 64").checked).toBe(true);
      });

      it("puts a platform back to what a stored Enable all set", async () => {
        vi.mocked(backend.savePlatformSync).mockResolvedValueOnce(REFUSED);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await press(buttonByText(container, "Enable all")!);
        await press(rowToggle(container, "Nintendo 64"));

        expect(rowToggle(container, "Nintendo 64").checked).toBe(true);
      });
    });
  });

  // ------------------------------------------------------------------
  // Selection and the per-platform core read
  // ------------------------------------------------------------------
  describe("the core read", () => {
    it("reads the core of the platform that opens selected, once", async () => {
      render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(vi.mocked(backend.getSystemCoreInfo)).toHaveBeenCalledTimes(1);
      expect(vi.mocked(backend.getSystemCoreInfo)).toHaveBeenCalledWith("gba", "gba");
    });

    it("reads a platform's core once however often it is selected", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await focusRow(container, "Nintendo 64");
      await focusRow(container, "Game Boy Advance");
      await focusRow(container, "Nintendo 64");

      expect(vi.mocked(backend.getSystemCoreInfo).mock.calls.map((c) => c[0])).toEqual(["gba", "n64"]);
    });

    it("leaves an action's result on the platform it was about", async () => {
      // Walking the list while a failure's line is up must not carry that line
      // onto another platform's pane, nor lose it on the way back. A FAILED
      // download is what puts a line there now: a success says itself by the
      // spinner ending and the rows re-reading.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
        success: false,
        reason: "server_unreachable",
        message: "RomM is unreachable",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
      expect(within(container).getByTestId("status-bios").textContent).toBe("RomM is unreachable");

      await focusRow(container, "Nintendo 64");
      expect(within(container).queryByTestId("status-bios")).toBeNull();

      await focusRow(container, "Game Boy Advance");
      expect(within(container).getByTestId("status-bios").textContent).toBe("RomM is unreachable");
    });

    it("says which platform is working while another pane's buttons are disabled", async () => {
      // Every platform's actions disable while one runs, and the line that would
      // explain the wait is bound to the platform acting — so the pane the
      // reader walks to has to say why its own buttons are dead.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      // The other pane needs buttons of its own to be shown disabled, so both
      // platforms carry a firmware entry and a shortcut count.
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64" })]);
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [
          { slug: "gba", fs_slug: "gba", name: "GBA", count: 9, reachable_count: 9 },
          { slug: "n64", fs_slug: "n64", name: "N64", count: 4, reachable_count: 4 },
        ],
      });
      let finish: (v: { success: true; message: string; downloaded: number }) => void = () => {};
      vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      await focusRow(container, "Nintendo 64");
      expect(container.textContent).toContain("Working on Game Boy Advance");
      expect(buttonByText(container, "Download required for mGBA (1)")?.disabled).toBe(true);

      await act(async () => {
        finish({ success: true, message: "Downloaded 1 required firmware files", downloaded: 1 });
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
      expect(container.textContent).not.toContain("Working on Game Boy Advance");
    });

    it("says the read failed rather than reading forever", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockRejectedValue(new Error("net"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Could not read the emulators for this platform");
    });
  });

  // ------------------------------------------------------------------
  // The detail's header and its core section
  // ------------------------------------------------------------------
  describe("the detail", () => {
    it("puts the core and the counts on a line of their own under the name", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(factTexts(container)).toEqual(["mGBA"]);
      expect(countParts(container).map((el) => el.textContent)).toEqual([
        "12 versions on RomM",
        "· 9 versions in Steam",
      ]);
      const line = container.querySelector<HTMLElement>('[data-testid="platform-counts"]')!;
      expect(line.textContent).not.toContain("Game Boy Advance");
      expect(line.style.fontSize).toBe(NOTE_FONT);
      expect(line.style.flexWrap).toBe("wrap");
    });

    it("keeps every part of that line on one line, so it wraps only between parts", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          platform_system: {
            state: "found",
            source: "retrodeck",
            systems: ["gba"],
            download_system: "gba",
            platform: "GBA",
            slug: "gba",
            folder: "gba",
          },
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const parts = countParts(container);
      expect(parts).toHaveLength(2);
      for (const part of parts) {
        expect(part.style.whiteSpace).toBe("nowrap");
        expect(part.style.overflow).toBe("");
        expect(part.style.textOverflow).toBe("");
      }
    });

    it("sets the facts line, the BIOS notes and each file's description in one small size", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          source_defaults: [{ kind: "retrodeck", default: "mGBA", chosen_in_frontend: "VBA Next", reason: null }],
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const byText = (start: string) =>
        [...container.querySelectorAll<HTMLElement>("div")].find((el) => el.textContent.startsWith(start));
      const facts = container.querySelector<HTMLElement>('[data-testid="platform-facts"]');
      const choices = container.querySelector<HTMLElement>('[data-testid="platform-frontend-choices"]');
      const counts = container.querySelector<HTMLElement>('[data-testid="platform-counts"]');
      const note = byText("The one file mGBA opens by name");
      const description = byText("GBA BIOS");
      expect([
        facts?.style.fontSize,
        choices?.style.fontSize,
        counts?.style.fontSize,
        note?.style.fontSize,
        description?.style.fontSize,
      ]).toEqual([NOTE_FONT, NOTE_FONT, NOTE_FONT, NOTE_FONT, NOTE_FONT]);
      expect(Number.parseFloat(NOTE_FONT)).toBeLessThan(Number.parseFloat(SECONDARY_FONT));
    });

    it("sets a BIOS file's name and the column names clearly above the small print", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const px = (size: string | undefined) => Number.parseFloat(size ?? "");
      const heading = [...container.querySelectorAll<HTMLElement>("span")].find(
        (el) => el.textContent === "BIOS FILES",
      );
      const head = container.querySelector<HTMLElement>('[data-testid="bios-table-header"]');
      const row = container.querySelector<HTMLElement>('[data-testid="bios-file-row"]');
      const marks = container.querySelector<HTMLElement>('[data-testid="disk-mark"]')?.parentElement;
      const description = [...container.querySelectorAll<HTMLElement>("div")].find((el) =>
        el.textContent.startsWith("GBA BIOS"),
      );
      // One pixel apart reads as no difference on the Deck.
      expect(px(row?.style.fontSize) - px(description?.style.fontSize)).toBeGreaterThanOrEqual(2);
      expect(px(head?.style.fontSize)).toBeGreaterThan(px(NOTE_FONT));
      expect(head?.style.fontSize).toBe(row?.style.fontSize);
      expect(px(row?.style.fontSize)).toBeLessThanOrEqual(px(heading?.style.fontSize));
      expect(px(marks?.style.fontSize)).toBeLessThanOrEqual(px(heading?.style.fontSize));
    });

    it("names no system while one is found", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          platform_system: {
            state: "found",
            source: "retrodeck",
            systems: ["gba"],
            download_system: "gba",
            platform: "GBA",
            slug: "gba",
            folder: "gba",
          },
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(factTexts(container)).toEqual(["mGBA"]);
      expect(countTexts(container)).toEqual(["12 versions on RomM", "9 versions in Steam"]);
      expect(container.textContent).not.toContain("system: gba");
    });

    it("says why several systems a download has one of have no emulators to pick, and refuses no download", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "platform_systems_several",
          emulator_data_system: null,
          platform_system: {
            state: "several",
            source: "retrodeck",
            systems: ["mark3", "mastersystem"],
            download_system: "mastersystem",
            platform: "Master System",
            slug: "sms",
            folder: "sms",
          },
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RetroDECK has several systems for Master System (mark3, mastersystem), so its emulators are not established.",
      );
      expect(container.textContent).not.toContain("cannot download its games");
    });

    it("says why a platform with no system has no emulators to pick", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "no_platform_system",
          emulator_data_system: null,
          platform_system: {
            state: "no_system",
            source: "retrodeck",
            systems: [],
            download_system: null,
            platform: "Game Boy Advance",
            slug: "gba",
            folder: "gba",
          },
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RetroDECK has no system for Game Boy Advance, so Tender cannot download its games.",
      );
      expect(container.textContent).not.toContain("RetroDECK system");
    });

    it("says RomM cannot be reached where it could not give the platform's system", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "server_unreachable",
          emulator_data_system: null,
          platform_system: null,
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RomM cannot be reached, so Tender does not know this platform's system yet.",
      );
    });

    it("says RomM did not give its list of platforms where it refused it", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "auth_failed",
          emulator_data_system: null,
          platform_system: null,
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RomM did not give its list of platforms, so Tender does not know this platform's system yet.",
      );
      expect(container.textContent).not.toContain("emulator list is not established");
    });

    it("says which system is switched off", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "platform_system_off",
          emulator_data_system: null,
          platform_system: {
            state: "switched_off",
            source: "retrodeck",
            systems: ["gbaoff"],
            download_system: null,
            platform: "GBA",
            slug: "gba",
            folder: "gba",
          },
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("System gbaoff is switched off in RetroDECK.");
    });

    it("counts ROM files on both sides of the header while Remove keeps counting shortcuts", async () => {
      // Twelve versions behind nine shortcuts: three of them share a game with
      // another, and are reached by switching version on its shortcut. The
      // header is about ROMs and reads 12; the button is about Steam entries
      // and still reads 9.
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [{ slug: "gba", fs_slug: "gba", name: "GBA", count: 9, reachable_count: 12 }],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(countTexts(container)).toEqual(["12 versions on RomM", "12 versions in Steam"]);
      expect(buttonByText(container, "Remove 9 shortcuts")).toBeTruthy();
    });

    it("shows the gap where whole games never reached Steam", async () => {
      // One applied game of four, and the three unapplied ones are behind no
      // shortcut by any route — so the difference is real and must show.
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [{ slug: "gba", fs_slug: "gba", name: "GBA", count: 1, reachable_count: 3 }],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(countTexts(container)).toEqual(["12 versions on RomM", "3 versions in Steam"]);
    });

    it("leaves out the count on RomM where RomM sent no number for it", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: [platform({ rom_count: null })] });
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [{ slug: "gba", fs_slug: "gba", name: "GBA", count: 3, reachable_count: 3 }],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(countParts(container).map((el) => el.textContent)).toEqual(["3 versions in Steam"]);
      expect(container.textContent).not.toContain("on RomM");
    });

    it("counts a single version in the singular", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: [platform({ rom_count: 1 })] });
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [{ slug: "gba", fs_slug: "gba", name: "GBA", count: 1, reachable_count: 1 }],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(countTexts(container)).toEqual(["1 version on RomM", "1 version in Steam"]);
    });

    it("counts a single version in Steam in the singular beside many on RomM", async () => {
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [{ slug: "gba", fs_slug: "gba", name: "GBA", count: 1, reachable_count: 1 }],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(countTexts(container)).toEqual(["12 versions on RomM", "1 version in Steam"]);
    });

    it("names the active core in the header and greys it when it is the default", async () => {
      // "Default" is not one of the names this clause can take: the backend
      // answers with the real label in both ordinary cases and answers null for
      // exactly one thing, which is a platform nothing can launch.
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "mGBA");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(GREY);
      expect(container.textContent).not.toContain("Default");
      expect(coreButton(container)!.querySelector("svg")!.style.color).toBe(GREY);
    });

    it("names a core by the one label it was picked under, gold where it is another row than the default's", async () => {
      const pcsx2 = { ...LRPS2_PCSX2, label: "PCSX2", is_default: false };
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({ emulators: [LRPS2_PCSX2, pcsx2, { ...VBA, is_default: false }], active_core_label: "PCSX2" }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "PCSX2");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(AMBER);
      expect(container.textContent).not.toContain("LRPS2 / PCSX2");
    });

    it("names a default that is not installed, and says these games cannot start, pointing at no menu with nothing to pin", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...LRPS2_PCSX2, reason: "not_installed" }],
          active_core_label: "LRPS2",
          start: emulatorStart({ state: "cannot_start", reason: "not_installed", entry: "LRPS2" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const sentence = "LRPS2 is not installed, so these games cannot start.";
      expect(container.textContent).toContain(sentence);
      expect(container.textContent).not.toContain("emulator menu");
      expect(coreButton(container)!.title).toBe(sentence);
    });

    it("offers the pick where no default stands and the one entry's installation is not established (#2195 D23)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...LRPS2_PCSX2, is_default: false, reason: "lookup_unsupported" }],
          active_core_label: null,
          start: emulatorStart({ state: "choose", reason: "lookup_unsupported", entry: "LRPS2" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(coreButton(container)).not.toBeDisabled();
    });

    it("says no emulator is the default where the default's installation could not be established, and still offers the pick", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...LRPS2_PCSX2, is_default: false, reason: "lookup_unsupported" }],
          active_core_label: null,
          start: emulatorStart({ state: "choose", reason: "lookup_unsupported", entry: "LRPS2" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "No emulator is the default, because whether LRPS2 is installed could not be established " +
          "(Tender cannot follow ES-DE's lookup for it yet). Choose an emulator in the emulator menu.",
      );
      expect(container.textContent).not.toContain("not installed");
      expect(coreButton(container)).not.toBeDisabled();
    });

    it.each([["not installed", "not_installed", "mGBA is not installed, so these games cannot start."]])(
      "keeps the picker open beside a default that is %s",
      async (_shape, reason, sentence) => {
        vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
          coreInfo({
            emulators: [
              { ...MGBA, reason },
              { ...LRPS2_PCSX2, is_default: false, reason: "no_find_rule" },
            ],
            active_core_label: "mGBA",
            start: emulatorStart({
              state: "cannot_start",
              reason,
              entry: "mGBA",
            }),
          }),
        );
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        expect(container.textContent).toContain(sentence);
        expect(coreButton(container)).not.toBeDisabled();
      },
    );

    it("says so under the header where the platform's own pick could not be established", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [MGBA, { ...LRPS2_PCSX2, is_default: false, reason: "path_unseen" }],
          active_core_label: "LRPS2",
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "Whether LRPS2 is installed could not be established: ES-DE looks for it where Tender cannot see.",
      );
    });

    it("colours an overridden core gold, in the header clause and the icon alike", async () => {
      // The same two colours the game page's core button uses, from the same
      // condition, so the label and the icon beside it can never disagree.
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(coreInfo({ active_core_label: "VBA Next" }));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "VBA Next");
      expect(clause!.style.color).toBe(AMBER);
      expect(coreButton(container)!.querySelector("svg")!.style.color).toBe(AMBER);
    });

    it("says no emulator, in red, when ES-DE lists none at all", async () => {
      // The one case where RetroDECK's own fallback fails too: it reads
      // `command[1]` for the system, finds nothing, and exits 1. Reachable for a
      // platform in neither Tender's map nor `es_systems.xml` — `ps5`,
      // `vic-20` and four others on this machine.
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(coreInfo({ emulators: [], active_core_label: null }));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "no emulator");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(RED);
      expect(container.textContent).toContain("RetroDECK lists no emulator for this platform");
      expect(container.textContent).not.toContain("RetroDECK decides");
      expect(container.textContent).not.toContain("Default");
      // Rendered and dead rather than absent, so the header keeps its shape
      // and a reader who lands on it is told why it cannot be pressed.
      expect(coreButton(container)).toBeDisabled();
    });

    it.each([["one option", [{ ...MGBA, reason: "not_installed" }]]])(
      "names a default that is not installed in red, with nothing else to pin (%s)",
      async (_shape, emulators) => {
        vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
          coreInfo({
            emulators,
            active_core_label: "mGBA",
            start: emulatorStart({ state: "cannot_start", reason: "not_installed", entry: "mGBA" }),
          }),
        );
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        const clause = factPart(container, "mGBA");
        expect(clause).toBeTruthy();
        expect(clause!.style.color).toBe(RED);
        expect(container.textContent).toContain("mGBA is not installed, so these games cannot start");
        // Rendered and dead rather than absent, so the header keeps its shape
        // and a reader who lands on it is told why it cannot be pressed.
        expect(coreButton(container)).toBeDisabled();
      },
    );

    it("keeps the picker open beside a default that is not installed where another entry stands", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...MGBA, reason: "not_installed" }, VBA],
          active_core_label: "mGBA",
          start: emulatorStart({ state: "cannot_start", reason: "not_installed", entry: "mGBA" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "mGBA is not installed, so these games cannot start. Choose another emulator in the emulator menu.",
      );
      expect(coreButton(container)).not.toBeDisabled();
    });

    it("names Tender's default and, per source, the choice made in ES-DE, the source named where several are on (#2195 D25)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          source_defaults: [
            { kind: "emudeck", default: "PicoDrive", chosen_in_frontend: "Gearsystem", reason: null },
            { kind: "retrodeck", default: "mGBA", chosen_in_frontend: null, reason: null },
          ],
          tender_default: { kind: "emudeck", label: "PicoDrive" },
          default_elsewhere: true,
          active_core_label: "PicoDrive",
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(factTexts(container)).toEqual(["PicoDrive"]);
      const choices = container.querySelector<HTMLElement>('[data-testid="platform-frontend-choices"]');
      expect([...choices!.children].map((line) => line.textContent)).toEqual(["EmuDeck: Gearsystem chosen in ES-DE"]);
      expect(container.textContent).not.toContain("default:");
    });

    it("says the choice made in ES-DE without a source's name where one source is on, and nothing without one (#2195 D25)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          source_defaults: [{ kind: "retrodeck", default: "mGBA", chosen_in_frontend: "VBA Next", reason: null }],
        }),
      );
      const { container, unmount } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const choices = container.querySelector<HTMLElement>('[data-testid="platform-frontend-choices"]');
      expect([...choices!.children].map((line) => line.textContent)).toEqual(["VBA Next chosen in ES-DE"]);
      unmount();

      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({ source_defaults: [{ kind: "retrodeck", default: "mGBA", chosen_in_frontend: null, reason: null }] }),
      );
      const again = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(again.container.querySelector('[data-testid="platform-frontend-choices"]')).toBeNull();
    });

    it("draws a default from a source games do not start through as the default, with no red (#2195 D24)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...MGBA, is_default: true }, LRPS2_PCSX2],
          source_defaults: [
            { kind: "emudeck", default: "PicoDrive", chosen_in_frontend: null, reason: null },
            { kind: "retrodeck", default: "mGBA", chosen_in_frontend: null, reason: null },
          ],
          tender_default: { kind: "emudeck", label: "PicoDrive" },
          default_elsewhere: true,
          active_core_label: "PicoDrive",
          start: emulatorStart({ entry: "PicoDrive" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "PicoDrive");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(GREY);
      expect(container.textContent).not.toContain("cannot start");
    });

    it("names the other source's default where the starting source lists no emulator, and says nothing of that (#2195 D24)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          source_defaults: [
            { kind: "emudeck", default: "PicoDrive", chosen_in_frontend: null, reason: null },
            { kind: "retrodeck", default: null, chosen_in_frontend: null, reason: "no_entry" },
          ],
          tender_default: { kind: "emudeck", label: "PicoDrive" },
          default_elsewhere: true,
          active_core_label: "PicoDrive",
          start: emulatorStart({ entry: "PicoDrive" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "PicoDrive");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(GREY);
      expect(factPart(container, "no emulator")).toBeUndefined();
      expect(container.textContent).not.toContain("will not launch");
    });

    it("draws a standing pick that cannot start in red with another source first, never gold (#2195 D23, D24)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...VBA, reason: "not_installed" }, MGBA],
          source_defaults: [
            { kind: "emudeck", default: "PicoDrive", chosen_in_frontend: null, reason: null },
            { kind: "retrodeck", default: "mGBA", chosen_in_frontend: null, reason: null },
          ],
          tender_default: { kind: "emudeck", label: "PicoDrive" },
          default_elsewhere: false,
          active_core_label: "VBA Next",
          start: emulatorStart({ state: "cannot_start", reason: "not_installed", entry: "VBA Next" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "VBA Next");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(RED);
      expect(container.textContent).toContain("VBA Next is not installed, so these games cannot start.");
    });

    it("reads nothing off the starting source's rows under another source's default, though a row shares its name (#2195 D24)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [
            { ...MGBA, is_default: true },
            { ...VBA, label: "PicoDrive", is_default: false, reason: "path_unseen" },
          ],
          source_defaults: [
            { kind: "emudeck", default: "PicoDrive", chosen_in_frontend: null, reason: null },
            { kind: "retrodeck", default: "mGBA", chosen_in_frontend: null, reason: null },
          ],
          tender_default: { kind: "emudeck", label: "PicoDrive" },
          default_elsewhere: true,
          active_core_label: "PicoDrive",
          start: emulatorStart({ entry: "PicoDrive" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "PicoDrive");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(GREY);
      expect(container.textContent).not.toContain("could not be established");
      act(() => {
        fireEvent.click(coreButton(container)!);
      });
      const calls = vi.mocked(showContextMenu).mock.calls;
      const menu = render(calls[calls.length - 1]![0] as ReactElement);
      expect(menu.container.textContent).not.toContain("✓");
    });

    it("draws no red where the other source's default could not be established either (#2195 D24)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...MGBA, is_default: true }, LRPS2_PCSX2],
          source_defaults: [
            { kind: "emudeck", default: null, chosen_in_frontend: null, reason: "path_unseen" },
            { kind: "retrodeck", default: "mGBA", chosen_in_frontend: null, reason: null },
          ],
          tender_default: { kind: "emudeck", label: null },
          default_elsewhere: true,
          active_core_label: null,
          start: emulatorStart({ entry: null }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "no default");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(GREY);
    });

    it("says the platform's pick no longer exists and which default is used (#2195 D5)", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          vanished_pick: {
            label: "Gone-o-Tron",
            source: "retrodeck",
            layer: "platform",
            used: "mGBA",
            used_layer: "default",
          },
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "Your choice 'Gone-o-Tron' no longer exists in RetroDECK; the default 'mGBA' is used.",
      );
    });

    it("reads no default, in red, where the default's installation could not be established", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [{ ...MGBA, is_default: false, reason: "no_find_rule" }, VBA],
          active_core_label: null,
          start: emulatorStart({ state: "choose", reason: "no_find_rule", entry: "mGBA" }),
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const clause = factPart(container, "no default");
      expect(clause).toBeTruthy();
      expect(clause!.style.color).toBe(RED);
      expect(coreButton(container)).not.toBeDisabled();
    });

    it("leaves the save-compatibility warning to the picker that carries it", async () => {
      // `buildEmulatorMenu` renders it as the menu's first item, so a copy on
      // the pane was the same sentence on the page that opens the menu.
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).not.toContain("Switching cores may affect save compatibility");
    });

    it("offers nothing to switch when the platform has one emulator", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(coreInfo({ emulators: [MGBA] }));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const chip = coreButton(container);
      expect(chip).toBeDisabled();
      expect(chip?.title).toContain("offers one emulator");
      expect(container.textContent).not.toContain("offers one emulator");
    });

    it("says why there is no emulator list rather than showing an empty picker", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "no_source",
          emulator_data_system: null,
          emulator_source: null,
          platform_system: null,
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "No emulator source was found, so Tender cannot tell which emulators this platform offers.",
      );
      // And the header states no core at all. An unreadable es_systems.xml
      // arrives as `available: false` with an EMPTY list, so a clause keyed on
      // the list's length alone printed a red "no emulator" over a state where
      // nothing was established — beside a sentence saying the opposite. The
      // assertion is on the clause span rather than on the pane's text, so a
      // sentence that names emulators in its own words does not trip it.
      expect(factTexts(container)).toEqual([]);
      expect(countTexts(container)).toEqual(["12 versions on RomM", "9 versions in Steam"]);
    });

    it("says a RetroDECK that is not set up has no emulators established instead of an empty picker", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [],
          emulator_data_available: false,
          emulator_data_reason: "not_set_up",
          emulator_data_system: null,
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: null,
          active_core_label: null,
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RetroDECK has not been set up yet, so its emulators are not established.",
      );
      expect(container.textContent).not.toContain("lists no emulator");
    });

    it("says the shortcut count failed instead of stating two things that are not true", async () => {
      // Read as zero, a failed count prints "0 versions in Steam" in the header and
      // disables the removal — neither of which was established.
      vi.mocked(backend.getRegistryPlatforms).mockRejectedValue(new Error("net"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Could not read how many of these games are in Steam");
      expect(container.textContent).not.toContain("in Steam ·");
      expect(coreButton(container)).not.toBeNull();
      expect(buttonByText(container, "Remove shortcuts")).not.toBeDisabled();
    });

    it("states the library's ratio behind the pane's sentence, the way the game page does", async () => {
      // The pane carried the ratio as a description line of its own, and only in
      // the state that said nothing was required; the shared sentence replaced
      // that line and the ratio went with it, while the game page kept appending
      // it to every sentence. One platform, two surfaces, two different amounts
      // said about it. It rides behind EVERY sentence here now, in the same
      // words, because what it counts is a third set: the files the RomM library
      // holds for the platform, where the sentence counts what the launching
      // emulator requires.
      mockFirmware([
        firmwarePlatform({
          active_core_label: "mGBA",
          server_count: 3,
          local_count: 1,
          ratio_server_count: 3,
          ratio_local_count: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "The one file mGBA opens by name is not in place (1/3 RomM library files)",
      );
    });

    it("states the same ratio on the pane and on the game page from one pair of counts", async () => {
      // The join the two surfaces' own tests cannot make: each pins its own
      // numbers, so nothing compared them until one payload was put through
      // both. The template stood in both components at once and their fallbacks
      // had already come apart — one answered from the rows, the other said
      // nothing — so the amounts agreed only where the backend supplied the
      // pair. It lives in this file because the pane needs the whole page around
      // it and the game page's tab needs three props.
      const counts = { server_count: 3, local_count: 1, ratio_server_count: 3, ratio_local_count: 1 };
      const heldRun = (text: string) => text.match(/\(\d+\/\d+ RomM library files\)/)?.[0] ?? null;

      mockFirmware([firmwarePlatform({ active_core_label: "mGBA", ...counts })]);
      const pane = render(<LibraryPage onBack={vi.fn()} />).container;
      await flushAsync();
      const gamePage = render(
        <BiosTabWithState
          biosStatus={{
            platform_system: null,
            emulator_source: null,
            needs_bios: true,
            locating: "by-name",
            required_count: 1,
            required_downloaded: 0,
            ...counts,
          }}
          biosLevel="missing"
          coreInfo={GBA_CORE_INFO}
        />,
      ).container;

      expect(heldRun(pane.textContent)).toBe("(1/3 RomM library files)");
      expect(heldRun(gamePage.textContent)).toBe(heldRun(pane.textContent));
    });

    it.each([
      ["leaves the rows nothing could establish out of it", 2, "(0/2 RomM library files)"],
      ["states none where no row could be established", 0, null],
    ])("%s, on the pane and on the game page alike", async (_title, established, expected) => {
      // Three rows in the library; the ones that read "could not be established"
      // are no file missing, so the stated ratio counts only the others.
      const counts = { server_count: 3, local_count: 0, ratio_server_count: established, ratio_local_count: 0 };
      const heldRun = (text: string) => text.match(/\(\d+\/\d+ RomM library files\)/)?.[0] ?? null;

      mockFirmware([firmwarePlatform({ active_core_label: "mGBA", ...counts })]);
      const pane = render(<LibraryPage onBack={vi.fn()} />).container;
      await flushAsync();
      const gamePage = render(
        <BiosTabWithState
          biosStatus={{
            platform_system: null,
            emulator_source: null,
            needs_bios: true,
            locating: "by-name",
            required_count: 1,
            required_downloaded: 0,
            ...counts,
          }}
          biosLevel="missing"
          coreInfo={GBA_CORE_INFO}
        />,
      ).container;

      expect(heldRun(pane.textContent)).toBe(expected);
      expect(heldRun(gamePage.textContent)).toBe(expected);
    });

    it("tells a failed BIOS read apart from a platform nothing could be established for", async () => {
      vi.mocked(backend.getPlatformFirmwareStatus).mockRejectedValue(new Error("net"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const row = [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
        el.textContent.includes("Game Boy Advance"),
      );
      // A failed read holds no entry, as a waiting one does not either: the
      // row's words come off the read state, never off the entry being absent.
      expect(row?.title).toBe("Could not read this platform's BIOS state");
      expect(container.textContent).toContain("Could not read the BIOS state");
      expect(container.textContent).not.toContain("Nothing could be established");
    });

    it("reads every platform though the overview did not come back", async () => {
      // The overview says only whether RomM's listing could be read; which
      // platforms get an answer is the list's. So a failed overview leaves
      // every row to its own read rather than taking them all down with it.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba" }),
          platform({ id: 2, name: "Nintendo 64", slug: "n64" }),
        ],
      });
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64", bios_level: "ok" })]);
      vi.mocked(backend.getFirmwareStatus).mockRejectedValue(new Error("net"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).not.toContain("Could not read the BIOS state");
      expect(container.querySelector<HTMLElement>('[data-testid="bios-dot-n64"]')!.style.backgroundColor).toBe(
        biosColorForLevel("ok"),
      );
    });

    it("surfaces a BIOS read that answered a failure rather than dropping it", async () => {
      vi.mocked(backend.getPlatformFirmwareStatus).mockResolvedValue({ success: false, message: "backend said no" });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Could not read the BIOS state");
    });

    it("says a failed re-read on the pane that still shows the old rows", async () => {
      // A failed re-read does not take the answer away, so this pane keeps its
      // pre-change rows. That is where a reader needs telling — the notice used
      // to appear only where there were no rows to be wrong about.
      vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 1 required firmware files",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      expect(container.textContent).toContain("gba_bios.bin");

      vi.mocked(backend.getPlatformFirmwareStatus).mockRejectedValue(new Error("net"));
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });

      // The rows are still there, and now so is the warning that they are stale.
      expect(container.textContent).toContain("gba_bios.bin");
      expect(container.textContent).toContain("what is below may be out of date");
    });

    it("leaves another platform's pane alone when this one's re-read fails", async () => {
      // The read that failed was about ONE platform, so the warning is about one
      // platform. A page-wide notice said "what is below may be out of date"
      // over a pane whose own answer had never been in question.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba", sync_enabled: true }),
          platform({ id: 2, name: "Nintendo 64", slug: "n64", sync_enabled: true }),
        ],
      });
      vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 1 required firmware files",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      vi.mocked(backend.getPlatformFirmwareStatus).mockRejectedValue(new Error("net"));
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });
      expect(container.textContent).toContain("may be out of date");

      await focusRow(container, "Nintendo 64");

      expect(container.textContent).toContain("Nothing could be established about what the launching emulator needs");
      expect(container.textContent).not.toContain("may be out of date");
      expect(container.textContent).not.toContain("Could not read the BIOS state.");
    });

    it("keeps a nothing-established answer after a failed re-read", async () => {
      // "Nothing could be established" is an ANSWER, and a failed re-read does
      // not take it back — it warns beside it. The pane that says nothing could
      // be read is the one holding no answer at all, which is a different pane
      // and a different sentence.
      mockFirmware([]);
      vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      expect(container.textContent).toContain("Nothing could be established about what the launching emulator needs");

      // A core change is what re-reads this platform; this one fails.
      vi.mocked(backend.getPlatformFirmwareStatus).mockRejectedValue(new Error("net"));
      await act(async () => {
        fireEvent.click(coreButton(container)!);
        await Promise.resolve();
      });
      await pickFromCoreMenu("VBA Next");
      await flushAsync();

      expect(container.textContent).toContain("Nothing could be established about what the launching emulator needs");
      expect(container.textContent).toContain("may be out of date");
      expect(container.textContent).not.toContain("Could not read the BIOS state.");
    });

    it("goes back to the spinner while a failed saves count is retried", async () => {
      // Three states, and the failure line is not one of the other two: leaving
      // the previous `null` in place showed "could not be read" for the whole of
      // the second attempt, which is the one moment "not read yet" is true.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba", sync_enabled: true }),
          platform({ id: 2, name: "Dreamcast", slug: "dc", sync_enabled: true }),
        ],
      });
      let answer: (v: { count: number }) => void = () => {};
      vi.mocked(backend.countPlatformSaves)
        .mockRejectedValueOnce(new Error("db"))
        .mockReturnValue(
          new Promise((resolve) => {
            answer = resolve;
          }),
        );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      expect(container.textContent).toContain("Pick the platform again to retry");

      await focusRow(container, "Game Boy Advance");
      await focusRow(container, "Dreamcast");

      // Mid-retry: the spinner is back and the failure line is gone.
      expect(container.querySelector('[data-testid="spinner"]')).toBeTruthy();
      expect(container.textContent).not.toContain("Pick the platform again to retry");

      await act(async () => {
        answer({ count: 2 });
        for (let i = 0; i < 6; i++) await Promise.resolve();
      });
      expect(buttonByText(container, "Delete 2 save files")).toBeTruthy();
    });

    it("retries the saves count when the platform is picked again", async () => {
      // The only failure on this pane a reader can clear without reopening the
      // page, and the line under the button is what tells them so.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba", sync_enabled: true }),
          platform({ id: 2, name: "Dreamcast", slug: "dc", sync_enabled: true }),
        ],
      });
      vi.mocked(backend.countPlatformSaves).mockRejectedValueOnce(new Error("db")).mockResolvedValue({ count: 4 });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Pick the platform again to retry");

      await focusRow(container, "Game Boy Advance");
      await focusRow(container, "Dreamcast");

      expect(buttonByText(container, "Delete 4 save files")).toBeTruthy();
      expect(container.textContent).not.toContain("Pick the platform again to retry");
    });

    it("keeps the removal group and disables what there is nothing to delete", async () => {
      // Never hidden: a platform whose shortcuts are gone but whose saves remain
      // must still offer the button that reaches them, and this is the only page
      // that offers it.
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({ platforms: [] });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(buttonByText(container, "Remove 0 shortcuts")).toBeDisabled();
      expect(buttonByText(container, "Delete 3 save files")).not.toBeDisabled();
    });

    it("spins while the count is unread and disables on a real zero", async () => {
      // Three states, three appearances: unread claims nothing (disabled, a
      // spinner), zero states an emptiness the read established (disabled, the
      // number), and a failure says so rather than showing either.
      let answer: (v: { count: number }) => void = () => {};
      vi.mocked(backend.countPlatformSaves).mockReturnValue(
        new Promise((resolve) => {
          answer = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const pending = buttonByText(container, "Delete save files");
      expect(pending).toBeDisabled();
      expect(pending!.querySelector('[data-testid="spinner"]')).toBeTruthy();

      await act(async () => {
        answer({ count: 0 });
        for (let i = 0; i < 6; i++) await Promise.resolve();
      });
      expect(buttonByText(container, "Delete 0 save files")).toBeDisabled();
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
    });

    it("says the saves count could not be read instead of spinning forever", async () => {
      vi.mocked(backend.countPlatformSaves).mockRejectedValue(new Error("db"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Could not read how many save files this platform holds");
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
      // Not a zero either: the button is pressable, because a failed count is
      // not evidence that there is nothing to delete.
      expect(buttonByText(container, "Delete save files")).not.toBeDisabled();
    });
  });

  // ------------------------------------------------------------------
  // Changing the core
  // ------------------------------------------------------------------
  describe("changing the core", () => {
    beforeEach(() => {
      vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
    });

    async function openCoreMenu(container: HTMLElement): Promise<void> {
      await act(async () => {
        fireEvent.click(coreButton(container)!);
        await Promise.resolve();
      });
    }

    it("stores the label of the row picked, two labels that run one command being two rows", async () => {
      vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(
        coreInfo({
          emulators: [
            MGBA,
            { ...LRPS2_PCSX2, is_default: false },
            { ...LRPS2_PCSX2, label: "PCSX2", is_default: false },
          ],
          active_core_label: "mGBA",
        }),
      );
      let finish: (v: { success: true }) => void = () => {};
      vi.mocked(backend.setSystemCore).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("PCSX2");

      expect(backend.setSystemCore).toHaveBeenCalledWith("gba", "gba", "PCSX2");
      expect(within(container).getByTestId("status-core").textContent).toBe("Switching to PCSX2…");
      await act(async () => {
        finish({ success: true });
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });
    });

    it("keeps the post-change answer over a read still in flight from before it", async () => {
      // The core picker is offered while this platform's BIOS answer is still
      // coming — it needs no BIOS data — so a core change can put a SECOND read
      // in flight for one platform. The first describes the old core's demand.
      // Landing last, and written, it puts the old core's dot back over the new
      // core's answer: a wrong colour, no error, nothing to notice.
      mockFirmware([firmwarePlatform()]);
      const pending = deferredPlatformReads();
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      expect(pending.map((p) => p.slug)).toEqual(["gba"]);

      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");
      expect(pending.map((p) => p.slug)).toEqual(["gba", "gba"]);
      const [beforeChange, afterChange] = pending;
      if (!beforeChange || !afterChange) throw new Error("expected two reads for one platform");

      // The change's own read lands: the new core wants nothing.
      await act(async () => {
        afterChange.answer(firmwarePlatform({ bios_level: "ok", required_downloaded: 1 }));
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
      const dot = () => container.querySelector<HTMLElement>('[data-testid="bios-dot-gba"]')!.style.backgroundColor;
      expect(dot()).toBe(biosColorForLevel("ok"));

      // And now the older one answers, about the core that is no longer picked.
      await act(async () => {
        beforeChange.answer(firmwarePlatform({ bios_level: "missing" }));
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(dot()).toBe(biosColorForLevel("ok"));
    });

    it("pins the picked emulator", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");

      expect(vi.mocked(backend.setSystemCore)).toHaveBeenCalledWith("gba", "gba", "VBA Next");
    });

    it("offers the core picker for a platform with no shortcuts in Steam, and pins the pick", async () => {
      // The per-platform core is a setting read when a game is resolved, so it
      // applies to games synced later; choosing it first is the ordinary case.
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({ platforms: [] });
      vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("0 versions in Steam");
      expect(coreButton(container)).not.toBeDisabled();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");

      expect(vi.mocked(backend.setSystemCore)).toHaveBeenCalledWith("gba", "gba", "VBA Next");
    });

    it("clears the override when the default-marked emulator is picked", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("mGBA");

      expect(vi.mocked(backend.setSystemCore)).toHaveBeenCalledWith("gba", "gba", "");
    });

    it("re-reads the core and the BIOS state, writes nothing to a shortcut, and tells the game page", async () => {
      vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const firmwareReadsBefore = vi.mocked(backend.getPlatformFirmwareStatus).mock.calls.length;
        await openCoreMenu(container);
        await pickFromCoreMenu("VBA Next");
        await flushAsync();

        // Every game following the platform asks with the new pick at its next start.
        expect(vi.mocked(setLaunchOptionsConfirmed)).not.toHaveBeenCalled();
        expect(vi.mocked(backend.getPlatformFirmwareStatus).mock.calls.length).toBeGreaterThan(firmwareReadsBefore);
        expect(vi.mocked(backend.getSystemCoreInfo)).toHaveBeenCalledTimes(2);
        expect(events.map((e) => e.detail.type)).toContain("core_changed");
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("shows a refused switch instead of leaving the old label standing", async () => {
      vi.mocked(backend.setSystemCore).mockResolvedValue({
        success: false,
        reason: "save_failed",
        message: "RetroDECK is not installed",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");

      expect(within(container).getByTestId("status-core").textContent).toBe("RetroDECK is not installed");
      // The header still names the old core, which every shortcut following the
      // platform's pick still launches with.
      expect(factTexts(container)[0]).toBe("mGBA");
    });

    it("shows a switch that threw", async () => {
      vi.mocked(backend.setSystemCore).mockRejectedValue(new Error("bridge closed"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");

      expect(within(container).getByTestId("status-core").textContent).toBe("Could not change the core");
    });

    it("holds the page busy while the switch runs, and gives it back afterwards", async () => {
      // A second pick while the first is still being stored would race it —
      // the page's own busy state is what forbids it, and this action used to
      // skip it.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64" })]);
      // Both panes need a synced platform's own buttons: the chip is disabled
      // on a platform with nothing in Steam for a reason of its own.
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [
          { slug: "gba", fs_slug: "gba", name: "GBA", count: 9, reachable_count: 9 },
          { slug: "n64", fs_slug: "n64", name: "N64", count: 4, reachable_count: 4 },
        ],
      });
      let finish: (v: { success: true }) => void = () => {};
      vi.mocked(backend.setSystemCore).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");

      expect(coreButton(container)).toBeDisabled();
      expect(buttonByText(container, "Download required for mGBA (1)")?.disabled).toBe(true);
      // The acting pane says what it is doing, in the register the removal and
      // the save delete use — a disabled pane with nothing said is what the
      // other two already avoid.
      expect(within(container).getByTestId("status-core").textContent).toBe("Switching to VBA Next…");
      await focusRow(container, "Nintendo 64");
      expect(container.textContent).toContain("Working on Game Boy Advance");

      await act(async () => {
        finish({ success: true });
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });

      expect(container.textContent).not.toContain("Working on Game Boy Advance");
      expect(coreButton(container)).not.toBeDisabled();
      expect(buttonByText(container, "Download required for mGBA (1)")?.disabled).toBe(false);
      await focusRow(container, "Game Boy Advance");
      expect(container.querySelector('[data-testid="status-core"]')).toBeNull();
    });

    it("puts the throbber beside the core line while the switch runs, and none beside its refusal", async () => {
      let finish: (v: Awaited<ReturnType<typeof backend.setSystemCore>>) => void = () => {};
      vi.mocked(backend.setSystemCore).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");
      expect(throbberIn(within(container).getByTestId("status-core"))).not.toBeNull();

      await act(async () => {
        finish({ success: false, reason: "save_failed", message: "RetroDECK is not installed" });
        for (let i = 0; i < 5; i++) await Promise.resolve();
      });
      const refused = within(container).getByTestId("status-core");
      expect(refused.textContent).toBe("RetroDECK is not installed");
      expect(throbberIn(refused)).toBeNull();
    });

    it("takes back a failed switch's line when the next one succeeds", async () => {
      // The clearing half of the scoped clear. Without it the pick's own
      // "Switching to …" line stands under a switch that is over.
      vi.mocked(backend.setSystemCore).mockResolvedValueOnce({
        success: false,
        reason: "save_failed",
        message: "RetroDECK is not installed",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");
      expect(within(container).getByTestId("status-core").textContent).toBe("RetroDECK is not installed");

      vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");
      await flushAsync();

      expect(container.querySelector('[data-testid="status-core"]')).toBeNull();
    });

    it("stays silent when leaving the page cancels the switch's continuation", async () => {
      // Teardown, not a failure: the endpoint call rejects because the page went
      // away, and "Could not change the core" would claim the core did not
      // change on a screen that can no longer show whether it did.
      const logWarnSpy = vi.spyOn(backend, "logWarn").mockImplementation(() => {});
      try {
        let rejectSwitch!: (error: unknown) => void;
        vi.mocked(backend.setSystemCore).mockImplementation(
          () =>
            new Promise((_resolve, reject) => {
              rejectSwitch = reject;
            }),
        );
        const r = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await openCoreMenu(r.container);
        await pickFromCoreMenu("VBA Next");
        r.unmount();

        await act(async () => {
          rejectSwitch(new Error("teardown cancelled the endpoint call"));
          for (let i = 0; i < 6; i++) await Promise.resolve();
        });

        expect(logWarnSpy).toHaveBeenCalledWith(expect.stringContaining("Core switch continuation was cancelled"));
        // And the failure leg did not also run: it is what would have written
        // the line, and its own log is the only trace left once the page is
        // gone.
        const logged = vi.mocked(backend.debugLog).mock.calls.map((c) => c[0]);
        expect(logged.some((m) => m.includes("setSystemCore: error"))).toBe(false);
      } finally {
        logWarnSpy.mockRestore();
      }
    });

    it("gives the page back when the switch is refused", async () => {
      vi.mocked(backend.setSystemCore).mockResolvedValue({
        success: false,
        reason: "save_failed",
        message: "RetroDECK is not installed",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");

      // The early return out of the refusal is inside the same `finally`, so
      // the pane comes back rather than staying dead behind a line that says
      // the switch is over.
      expect(within(container).getByTestId("status-core").textContent).toBe("RetroDECK is not installed");
      expect(coreButton(container)).not.toBeDisabled();
    });

    it("keeps the switch's line on the platform it was picked on", async () => {
      // One status for the whole page, so the line has to carry its slug: an
      // unbound one would report this switch on every pane the reader walks to,
      // where `Working on X` is what belongs.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64" })]);
      let finish: (v: { success: true }) => void = () => {};
      vi.mocked(backend.setSystemCore).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await openCoreMenu(container);
      await pickFromCoreMenu("VBA Next");
      expect(within(container).getByTestId("status-core").textContent).toBe("Switching to VBA Next…");

      await focusRow(container, "Nintendo 64");
      expect(container.querySelector('[data-testid="status-core"]')).toBeNull();
      expect(container.textContent).toContain("Working on Game Boy Advance");

      await act(async () => {
        finish({ success: true });
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });
      await focusRow(container, "Game Boy Advance");
      expect(container.querySelector('[data-testid="status-core"]')).toBeNull();
    });
  });

  // ------------------------------------------------------------------
  // The BIOS table and its buttons
  // ------------------------------------------------------------------
  describe("the BIOS files", () => {
    it("renders the three columns, and a file row's Contents is the em dash (#1803)", async () => {
      // Nothing ASKED about a plain file's contents — the machine-wide reading
      // is deliberately unverified — so the em dash stands for the absence of a
      // question, never for a question answered "nothing".
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      // "File", not "Wanted": the wanted word left the row when colour took over,
      // so a column header naming it would label nothing.
      expect(container.textContent).toContain("File");
      expect(container.textContent).toContain("On disk");
      expect(container.textContent).toContain("Contents");
      expect(container.textContent).toContain("gba_bios.bin");
      expect(contentsCells(container)).toContain("—");
    });

    it("says above the BIOS table why downloads stay in the store for a platform of several systems", async () => {
      mockFirmware([
        firmwarePlatform({
          store_only: "platform_systems_several",
          emulator_source: { kind: "retrodeck", starts_games: true },
          platform_system: {
            state: "several",
            source: "retrodeck",
            systems: ["gba", "gbah"],
            download_system: null,
            platform: "Game Boy Advance",
            slug: "gba",
            folder: "gba",
          },
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "RetroDECK has several systems for Game Boy Advance (gba, gbah). Downloads are kept in Tender's firmware store and linked into none of them.",
      );
    });

    it("says no BIOS is chosen for PCSX2 (Standalone) on the answer it really sends", async () => {
      // A packaged card with no rows and an open verdict reads as not read; the
      // resolver's note names why, and the pane says that rather than "nothing".
      mockFirmware([
        firmwarePlatform({
          bios_level: "unknown",
          required_count: 0,
          required_downloaded: 0,
          files: [],
          server_count: 0,
          ratio_server_count: 0,
          active_core_label: "PCSX2 (Standalone)",
          emulator_read: false,
          locating: "unestablished",
          emulator_declaration: "packaged",
          emulator_notes: [{ kind: "bios-unchosen", setting: "Filenames/BIOS", tied: null, regions: [] }],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "No BIOS is chosen in PCSX2 (Standalone)'s settings, and no game boots until one is",
      );
      expect(container.textContent).not.toContain("Nothing could be established");
      // The setting is what is missing, so the by-hand route is not offered.
      expect(container.textContent).not.toContain("You can still put BIOS files in your BIOS folder by hand");
    });

    it("states each row's need under its name, so a met required file and a met optional one read apart", async () => {
      // Both are a green ✓: only the shade says which is which, and the line
      // under the name is what says it in words.
      mockFirmware([
        firmwarePlatform({
          bios_level: "ok",
          required_count: 1,
          required_downloaded: 1,
          files: [
            firmwareFile({ file_name: "gba_bios.bin", downloaded: true, satisfied: true }),
            firmwareFile({
              id: 2,
              file_name: "extra.bin",
              wanted: "optional",
              required_by_active: false,
              downloaded: true,
              satisfied: true,
            }),
            firmwareFile({ id: 3, file_name: "unclaimed.bin", wanted: "not_needed", required_by_active: false }),
            firmwareFile({ id: 4, file_name: "unanswered.bin", wanted: "unknown", required_by_active: false }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      // The need line sits in the row beside the name cell, whichever wrapper
      // the row is — a row with nothing to press is a focus stop of its own.
      const needOf = (name: string) =>
        [...container.querySelectorAll<HTMLElement>('[data-testid="bios-need"]')].find((need) =>
          need.parentElement?.textContent.includes(name),
        )?.textContent;
      expect(needOf("gba_bios.bin")).toBe("required");
      expect(needOf("extra.bin")).toBe("optional");
      expect(needOf("unclaimed.bin")).toBe("not required");
      expect(needOf("unanswered.bin")).toBe("need not established");
    });

    it("keeps the need in the name's own cell, the two lines the row's button is centred against", async () => {
      mockFirmware([firmwarePlatform({ files: [firmwareFile({ file_name: "gba_bios.bin" })] })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const need = container.querySelector<HTMLElement>('[data-testid="bios-need"]');
      const cell = need?.parentElement as HTMLElement;
      // The File cell is the grid's first item, and the grid centres its items.
      expect(cell.getAttribute("title")).toBe("gba_bios.bin");
      expect(cell.parentElement?.firstElementChild).toBe(cell);
      expect(cell.parentElement?.style.alignItems).toBe("center");
    });

    it("says whose declaration an empty required count is, under the state's own short name", async () => {
      // `required_count: 0` is ONE emulator's declaration: the pick this
      // platform launches with marks none of the files it names required. It
      // says nothing about the console, which is a separate axis — so the
      // SENTENCE names the set it was counted over. The note above it is the
      // state's short form and may read "Nothing required" again now that the
      // subject stands one line below it; a bare note with no sentence anywhere
      // was what got read as the console needing no BIOS at all.
      mockFirmware([
        firmwarePlatform({
          bios_level: "ok",
          required_count: 0,
          required_downloaded: 0,
          server_count: 3,
          local_count: 1,
          ratio_server_count: 3,
          ratio_local_count: 1,
          active_core_label: "SwanStation",
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const note = [...container.querySelectorAll<HTMLElement>("span")].find(
        (el) => el.textContent === "Nothing required",
      );
      expect(note).toBeTruthy();
      expect(container.textContent).toContain("SwanStation marks none of its BIOS files as required");
      // Never the console's own axis: that would be a claim about an unasked
      // question, and it is the wording this one is most easily confused with.
      expect(container.textContent).not.toContain("cannot start this system");
    });

    it("never reads a platform with no pick as needing nothing", async () => {
      // With no emulator to identify the backend sends no pick, no entry and an
      // unknown level: the empty required count is an absence of an answer.
      // The sentence still keeps its subject — an unnamed emulator is not the
      // console.
      mockFirmware([
        firmwarePlatform({
          active_core_label: null,
          bios_level: "unknown",
          emulator_read: false,
          required_count: 0,
          required_downloaded: 0,
          server_count: 0,
          local_count: 0,
          ratio_server_count: 0,
          ratio_local_count: 0,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Nothing could be established about what the launching emulator needs");
      expect(container.textContent).not.toContain("marks none of its BIOS files as required");
      expect(container.textContent).not.toContain("cannot start this system");
    });

    it("marks the four need-and-verdict states apart, and says so in a legend", async () => {
      // The glyph is the VERDICT, the colour is the NEED — two facts, two
      // channels, so neither has to be read off the other. `satisfied` is the
      // verdict, never presence.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({ file_name: "a.bin", required_by_active: true, downloaded: true, satisfied: true }),
            firmwareFile({ file_name: "b.bin", required_by_active: true, downloaded: false, satisfied: false }),
            firmwareFile({
              file_name: "c.bin",
              wanted: "optional",
              required_by_active: false,
              downloaded: true,
              satisfied: true,
            }),
            firmwareFile({
              file_name: "d.bin",
              wanted: "optional",
              required_by_active: false,
              downloaded: false,
              satisfied: false,
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarks(container)).toEqual([
        { glyph: "✓", color: GREEN },
        { glyph: "✗", color: RED },
        { glyph: "✓", color: PALE_GREEN },
        { glyph: "✗", color: GREY },
      ]);
      for (const line of ["required, here", "required, missing", "here, not required", "missing, not required"]) {
        expect(container.textContent).toContain(line);
      }
    });

    it("marks a verdict nothing could establish with ?, and nothing else", async () => {
      // `?` is the VERDICT axis alone. Grey, not red: calling it missing would
      // claim an absence nothing established, and grey is the colour of "not
      // established".
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "folder", declared_kind: "directory", downloaded: true, satisfied: null })],
          bios_level: "unknown",
          required_withheld: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarks(container)).toEqual([{ glyph: "?", color: GREY }]);
      // The row's own note says what the read did not settle; the mark beside it
      // says only that nothing was settled either way.
      expect(container.textContent).toContain("its contents could not be checked");
      expect(container.textContent).not.toContain("required, missing");
    });

    it("still says whether a row nothing could be asked about is on disk", async () => {
      // A row with no placement is `wanted: "unknown"` — nothing could be asked
      // — so its mark is a grey `?`, never the grey `✗` that means
      // "not required". Whether it is there is still established, and a
      // platform nothing could answer for is made entirely of such rows, so the
      // mark's own words and the legend keep saying which are already there.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({ file_name: "here.bin", wanted: "unknown", required_by_active: false, downloaded: true }),
            firmwareFile({ file_name: "gone.bin", wanted: "unknown", required_by_active: false, downloaded: false }),
          ],
          bios_level: "unknown",
          required_count: 0,
          required_withheld: 0,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarks(container)).toEqual([
        { glyph: "?", color: GREY },
        { glyph: "?", color: GREY },
      ]);
      // The legend must not call these unchecked — they were checked. Nor may it
      // say nothing asked for them, which is the `not_needed` claim: what these
      // rows carry is that no installed emulator could be ASKED, and the pane's
      // own summary says exactly that two lines above.
      expect(container.textContent).toContain("here; nothing could say whether this is wanted");
      expect(container.textContent).toContain("missing; nothing could say whether this is wanted");
      expect(container.textContent).not.toContain("nothing could establish this either way");
      expect(container.textContent).not.toContain("nothing asked for it");
      // The rows stand in the library's own section, which says it of each of
      // them; no line under it counts them again.
      expect(container.textContent).not.toContain("nothing installed could answer for");
    });

    it("lists a row nothing could be asked about in the library's section, with no count line", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "one.bin", wanted: "unknown", required_by_active: false })],
          bios_level: "unknown",
          required_count: 0,
          required_withheld: 0,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const heading = [...container.querySelectorAll<HTMLElement>("span, div")].find(
        (el) => el.textContent === "IN YOUR ROMM LIBRARY, ASKED FOR BY NO EMULATOR HERE",
      );
      expect(heading).toBeTruthy();
      expect(container.textContent).toContain("need not established");
      expect(container.textContent).not.toContain("nothing installed could answer for");
    });

    it("never reads a folder's presence as its verdict, even with no verdict at all", async () => {
      // The register's rule (docs/architecture/invariants/firmware.md): a
      // folder's verdict is what it HOLDS. A payload carrying none leaves the
      // row unestablished rather than falling back to
      // `downloaded`, which for the linked pcsx2/bios is always true.
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "bios", declared_kind: "directory", downloaded: true })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarks(container)).toEqual([{ glyph: "?", color: GREY }]);
    });

    it("adds a second mark for what the library does not hold, and never trades the first for it", async () => {
      // Two facts, two marks: a file you have but could not fetch again keeps
      // its green ✓, and a required missing one keeps its red ✗. Folding the
      // library gap into the verdict's colour would collapse required and
      // optional among exactly the rows that cannot be downloaded.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({ file_name: "here.bin", downloaded: true, satisfied: true, on_server: false }),
            firmwareFile({ file_name: "gone.bin", downloaded: false, satisfied: false, on_server: false }),
            firmwareFile({ file_name: "have.bin", downloaded: true, satisfied: true }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarks(container)).toEqual([
        { glyph: "✓", color: GREEN },
        { glyph: "✗", color: RED },
        { glyph: "✓", color: GREEN },
      ]);
      // Two of the three rows, in row order — the third is in the library.
      expect(libraryMarks(container)).toEqual([
        { glyph: "⊘", color: VIOLET },
        { glyph: "⊘", color: VIOLET },
      ]);
      // The sentence the mark replaces is said once, in the legend, and on no
      // row: on the rows it was the same words twice over, wrapped across three
      // lines of a 48px cell.
      expect(container.textContent.match(/not in your RomM library/g)).toHaveLength(1);
      const legend = container.querySelector('[data-testid="bios-legend"]');
      expect(legend?.textContent).toContain("not in your RomM library");
      // One legend line for the mark, not one per verdict it can stand beside.
      expect(container.querySelectorAll('[data-testid="bios-legend"] > span')).toHaveLength(3);
    });

    it("keeps the second mark off a folder declaration, which no library holds", async () => {
      // The backend stamps every folder row `on_server: false` unconditionally —
      // no RomM library holds a folder — so a mark keyed on that field alone
      // says "your library does not hold this" about something nothing could.
      // No other fixture here has that combination, which is why the suite could
      // not have caught it: a directory row with `on_server: true` is a payload
      // the backend never produces.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "bios",
              declared_kind: "directory",
              on_server: false,
              downloaded: true,
              satisfied: true,
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarks(container)).toEqual([{ glyph: "✓", color: GREEN }]);
      expect(libraryMarks(container)).toEqual([]);
      // …and the legend does not gain a line for a state no row is in.
      expect(container.querySelector('[data-testid="bios-legend"]')?.textContent).not.toContain(
        "not in your RomM library",
      );
    });

    it("leaves the second mark off a platform whose library holds everything", async () => {
      // The legend's filter is what keeps it from costing a row per state, and
      // the new mark is inside it like every other entry.
      mockFirmware([
        firmwarePlatform({ files: [firmwareFile({ file_name: "a.bin", downloaded: true, satisfied: true })] }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(libraryMarks(container)).toEqual([]);
      const legend = container.querySelector('[data-testid="bios-legend"]');
      expect(legend?.textContent).not.toContain("not in your RomM library");
      // One entry per line. happy-dom lays nothing out, so the column is the
      // observable — without it the entries flow into one wrapping row.
      expect((legend as HTMLElement | null)?.style.flexDirection).toBe("column");
    });

    describe("a one-of group's options on a row", () => {
      // Beetle PSX's three region images: no emulator marks one of them
      // required, because the group is the requirement — and a muted "missing,
      // not required" under a red headline is what the reader read, correctly,
      // as "not required".
      const option = (file_name: string, region: string, overrides: Record<string, unknown> = {}) =>
        firmwareFile({
          file_name,
          wanted: "optional",
          required_by_active: false,
          one_of: { regions: [region], every_region: false },
          downloaded: false,
          satisfied: false,
          ...overrides,
        });

      const renderPlatform = async (
        files: ReturnType<typeof firmwareFile>[],
        overrides: Partial<FirmwarePlatformExt> = {},
      ) => {
        mockFirmware([
          firmwarePlatform({
            bios_level: "partial",
            required_count: 1,
            required_downloaded: 0,
            required_withheld: 0,
            active_core_label: "Beetle PSX",
            one_of_groups: [
              {
                state: "partial",
                covered: ["ntsc-u"],
                missing: ["ntsc-j", "pal"],
                unchecked: [],
                game_regions: [],
                regions: ["ntsc-j", "ntsc-u", "pal"],
                options: [
                  { file_name: "scph5500.bin", regions: ["ntsc-j"], satisfied: false },
                  { file_name: "scph5501.bin", regions: ["ntsc-u"], satisfied: true },
                  { file_name: "scph5502.bin", regions: ["pal"], satisfied: false },
                ],
              },
            ],
            server_count: files.length,
            files,
            ...overrides,
          }),
        ]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        return container;
      };

      const statusNote = (container: HTMLElement, text: string): HTMLElement | undefined =>
        [...container.querySelectorAll<HTMLElement>("span")].find((el) => el.textContent === text);

      const beetleRows = () => [
        option("scph5500.bin", "ntsc-j"),
        option("scph5501.bin", "ntsc-u", { downloaded: true, satisfied: true }),
        option("scph5502.bin", "pal"),
      ];

      it("marks each option by whether it is in place, strong like a required row", async () => {
        const container = await renderPlatform(beetleRows());

        expect(diskMarks(container)).toEqual([
          { glyph: "✗", color: RED },
          { glyph: "✓", color: GREEN },
          { glyph: "✗", color: RED },
        ]);
        expect(diskMarkTitles(container)).toEqual([
          "one of these, missing",
          "one of these, here",
          "one of these, missing",
        ]);
        expect(container.textContent).not.toContain("missing, not required");
      });

      it("marks an option that is there but not met by what it is, never missing", async () => {
        const container = await renderPlatform([
          option("scph5500.bin", "ntsc-j", { downloaded: true, checked: "mismatch" }),
          option("scph5501.bin", "ntsc-u", { downloaded: true, satisfied: true }),
          option("scph5502.bin", "pal", { downloaded: true, checked: "refused" }),
        ]);

        expect(diskMarkTitles(container)).toEqual([
          "one of these, wrong file",
          "one of these, here",
          "one of these, refused",
        ]);
        // The Contents column says what each file is; nothing calls either missing.
        expect(contentsCells(container).filter((cell) => cell.startsWith("wrong file"))).toHaveLength(1);
        expect(contentsCells(container).filter((cell) => cell.startsWith("refused"))).toHaveLength(1);
        expect(diskMarkTitles(container)).not.toContain("one of these, missing");
        // The legend names the marks the table holds, in the same words.
        const legend = container.querySelector('[data-testid="bios-legend"]')?.textContent ?? "";
        expect(legend).toContain("one of these, wrong file");
        expect(legend).toContain("one of these, refused");
        expect(legend).not.toContain("one of these, missing");
      });

      it("says under each option which region it serves, as its need, and leaves whether it is there to the mark", async () => {
        const container = await renderPlatform(beetleRows());

        const needs = [...container.querySelectorAll('[data-testid="bios-need"]')].map((el) => el.textContent);
        expect(needs).toEqual([
          "one of these · for Japan discs",
          "one of these · for USA discs",
          "one of these · for Europe discs",
        ]);
        expect(container.textContent).not.toContain("✓ in place");
        expect(container.textContent).not.toContain("· ✗");
      });

      it("says every region for the image that serves them all", async () => {
        const container = await renderPlatform(
          [
            option("scph1001.bin", "ntsc-u", {
              one_of: { regions: ["ntsc-j", "ntsc-u", "pal"], every_region: true },
              downloaded: true,
              satisfied: true,
            }),
          ],
          {
            bios_level: "ok",
            required_downloaded: 1,
            active_core_label: "SwanStation",
            one_of_groups: [
              {
                state: "met",
                covered: ["ntsc-j", "ntsc-u", "pal"],
                missing: [],
                unchecked: [],
                game_regions: [],
                regions: ["ntsc-j", "ntsc-u", "pal"],
                options: [{ file_name: "scph1001.bin", regions: ["ntsc-j", "ntsc-u", "pal"], satisfied: true }],
              },
            ],
          },
        );

        expect(container.textContent).toContain("one of these · for every region");
        expect(container.textContent).toContain("SwanStation has a BIOS image for every region");
        expect(statusNote(container, "3 / 3 regions")?.style.color).toBe(biosColorForLevel("ok"));
        expect(container.textContent).not.toContain("/ 1 required");
      });

      it("states a partly covered group with the regions it covers and the ones it does not", async () => {
        const container = await renderPlatform(beetleRows());

        expect(statusNote(container, "1 / 3 regions · USA only")?.style.color).toBe(biosColorForLevel("partial"));
        expect(container.textContent).toContain(
          "Beetle PSX has a BIOS image for USA only — Japan and Europe discs will not start",
        );
      });

      it("counts the plain required files apart from the group's regions", async () => {
        const container = await renderPlatform(
          [
            ...beetleRows(),
            firmwareFile({ file_name: "plain.bin", required_by_active: true, downloaded: true, satisfied: true }),
          ],
          { required_count: 2, required_downloaded: 1 },
        );

        expect(statusNote(container, "1 / 1 required · 1 / 3 regions · USA only")?.style.color).toBe(
          biosColorForLevel("partial"),
        );
      });

      it("counts the regions of a group on any system from the payload alone", async () => {
        // An invented system with two regions and nothing in place.
        const container = await renderPlatform([option("north.rom", "north"), option("south.rom", "south")], {
          bios_level: "missing",
          active_core_label: "Arcadia",
          one_of_groups: [
            {
              state: "unmet",
              covered: [],
              missing: ["north", "south"],
              unchecked: [],
              game_regions: [],
              regions: ["north", "south"],
              options: [
                { file_name: "north.rom", regions: ["north"], satisfied: false },
                { file_name: "south.rom", regions: ["south"], satisfied: false },
              ],
            },
          ],
        });

        expect(statusNote(container, "0 / 2 regions")?.style.color).toBe(biosColorForLevel("missing"));
      });

      it("keeps an unestablished verdict and an unestablished need ahead of it", async () => {
        // The order in `biosDiskMark` is load-bearing: a row nothing could judge is
        // `?` whatever the group says, and so is a row no installed emulator
        // could be asked about — both grey, the colour of "not established".
        const container = await renderPlatform([
          option("unjudged.bin", "ntsc-j", { satisfied: null }),
          option("unasked.bin", "pal", { wanted: "unknown" }),
        ]);

        expect(diskMarks(container)).toEqual([
          { glyph: "?", color: GREY },
          { glyph: "?", color: GREY },
        ]);
        expect(diskMarkTitles(container)).toEqual([
          "nothing could establish this either way",
          "missing; nothing could say whether this is wanted",
        ]);
      });

      it("gives the legend a line of its own beside the mark it shares a colour with", async () => {
        // Two red ✗ on one table, and they mean different things. Keyed on
        // glyph + colour the legend showed one of them and gave the other
        // React's duplicate key; the sentence is the identity, and the suite
        // fails on a duplicate key by way of test-setup's console guard.
        const container = await renderPlatform(
          [option("scph5500.bin", "ntsc-j"), firmwareFile({ file_name: "required.bin" })],
          { required_count: 2, bios_level: "missing" },
        );

        const lines = [...container.querySelectorAll('[data-testid="bios-legend"] > span')].map((el) => el.textContent);
        expect(lines).toEqual(["✗ required, missing", "✗ one of these, missing"]);
      });

      it("leaves the line out of the legend on a platform with no such row", async () => {
        const container = await renderPlatform([firmwareFile({ file_name: "required.bin" })], {
          required_count: 1,
          bios_level: "missing",
          one_of_groups: [],
        });

        const legend = container.querySelector('[data-testid="bios-legend"]');
        expect(legend?.textContent).toContain("required, missing");
        expect(legend?.textContent).not.toContain("one of these");
      });

      it("counts on Download required exactly the rows the download fetches", async () => {
        // The backend's one rule, carried on each row: the options of the
        // regions nothing covers yet, and nothing an emulator merely accepts.
        const container = await renderPlatform([
          option("scph5500.bin", "ntsc-j", { fetch_for_required: true }),
          option("scph5501.bin", "ntsc-u", { downloaded: true, satisfied: true, fetch_for_required: false }),
          option("scph5502.bin", "pal", { fetch_for_required: true }),
          firmwareFile({
            file_name: "ps1_rom.bin",
            wanted: "optional",
            required_by_active: false,
            fetch_for_required: false,
          }),
        ]);

        expect(buttonByText(container, "Download required for Beetle PSX (2)")).toBeTruthy();
      });
    });

    it("puts a row's own note under the row, out of the marks column", async () => {
      // Everything `biosFileNote` says that is NOT the library sentence still
      // has to reach the reader — it just gets the full width instead of a
      // 48px cell. `provided by` is the note that outranks all the others.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "codehandler.bin",
              downloaded: true,
              satisfied: true,
              on_server: false,
              supplied_by: "RetroDECK",
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("provided by RetroDECK");
      // The note is not in the marks cell: that cell holds the two marks only.
      const cell = container.querySelector('[data-testid="disk-mark"]')?.parentElement;
      expect(cell?.textContent).toBe("✓⊘");
    });

    it("says a file name once, in each shape the .info corpus actually has", async () => {
      // The description is the core's own firmwareN_desc, not RomM's, and every
      // one of these is a verbatim pair from the 292 .info files a stock
      // RetroDECK ships. Only the first was caught before, which is why a
      // PlayStation row read "scph5500.bin scph5500.bin (PS1 JP BIOS)".
      mockFirmware([
        firmwarePlatform({
          files: [
            // 35% of the corpus: the description IS the name.
            firmwareFile({ file_name: "macventure.dat", description: "macventure.dat" }),
            // 47%: the name, then prose.
            firmwareFile({ file_name: "scph5500.bin", description: "scph5500.bin (PS1 JP BIOS)" }),
            // 17%: the same, with the name carrying its directory.
            firmwareFile({
              file_name: "dc_boot.bin",
              declared_path: "dc/dc_boot.bin",
              description: "dc/dc_boot.bin (Dreamcast BIOS)",
            }),
            // 1%: no mention of the name — printed whole, it says something real.
            firmwareFile({ file_name: "codehandler.bin", description: "Dolphin 'Sys' folder" }),
            // The two the token rule cannot see: the name itself has a space
            // in it, so its first token is "7800". Both printed the name twice
            // until the anchored prefix rule was added.
            firmwareFile({ file_name: "7800 BIOS (U).rom", description: "7800 BIOS (U).rom (7800 BIOS)" }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const text = container.textContent;
      for (const name of ["macventure.dat", "scph5500.bin", "dc_boot.bin", "codehandler.bin", "7800 BIOS (U).rom"]) {
        expect(text.split(name).length - 1).toBe(1);
      }
      // The prose survives verbatim, parentheses and all; only the name is taken out.
      expect(text).toContain("(PS1 JP BIOS)");
      expect(text).toContain("(Dreamcast BIOS)");
      expect(text).toContain("(7800 BIOS)");
      expect(text).toContain("Dolphin 'Sys' folder");
    });

    it("does not print the PS2 folder's path a second time under its own name", async () => {
      // The one folder declaration in the corpus is described as
      // `'pcsx2/bios' folder`. The name line already shows `pcsx2/bios`, and the
      // quote around the token is what stopped the rule seeing it.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "bios",
              declared_path: "pcsx2/bios",
              declared_kind: "directory",
              description: "'pcsx2/bios' folder",
              on_server: false,
              satisfied: true,
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent.split("pcsx2/bios").length - 1).toBe(1);
    });

    it("says which folder a declared file belongs in, beside its name", async () => {
      // The row's name is a basename, and for 207 of the corpus's 695
      // declarations the emulator asks for a subdirectory. It is the one thing a
      // user placing a file by hand has to know, and no other cell carries it.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({ file_name: "dc_boot.bin", declared_path: "dc/dc_boot.bin", description: "" }),
            firmwareFile({ file_name: "gba_bios.bin", declared_path: "gba_bios.bin", description: "" }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const names = [...container.querySelectorAll<HTMLElement>("span")].map((el) => el.textContent);
      expect(names).toContain("dc/dc_boot.bin");
      // A file at the root of the BIOS directory says no folder at all — a
      // prefix on every row would be noise on the 488 that have none.
      expect(names).toContain("gba_bios.bin");
      expect(container.textContent).not.toContain("/gba_bios.bin");
    });

    it("shows no description under a row a packaged card describes", async () => {
      // The description field carries two kinds of writing, and only one of
      // them is a label: a packaged card explains the requirement in whole
      // sentences, which broke off mid-sentence in this pane's width. Which it
      // is comes from the declaration and is never guessed from the row.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "scph1001.bin",
              description:
                "a PlayStation BIOS image — the console runs it before any disc, and DuckStation starts " +
                "nothing without one — found by the search, not named by any setting",
              declaration: "packaged",
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("scph1001.bin");
      expect(container.textContent).not.toContain("the console runs it before any disc");
    });

    it("puts the description on its own line under the row, not beside the name", async () => {
      // A 50-character parenthesis in a 150px cell was clipped mid-word on every
      // row that had one. Full width under the row is one line where the cell
      // needed three, and it is the same block a row's note already uses.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "BS-X.bin",
              description: "BS-X.bin (BS-X - Sore wa Namae o Nusumareta Machi no Monogatari (Japan) (Rev 1))",
              on_server: false,
              supplied_by: "RetroDECK",
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const nameCell = [...container.querySelectorAll<HTMLElement>("span")].find((el) => el.textContent === "BS-X.bin");
      expect(nameCell).toBeTruthy();
      // The description is not in the name's cell any more…
      expect(nameCell!.parentElement!.textContent).not.toContain("Sore wa Namae");
      // …it is under the row, and so is the row's own note, in that order.
      // The grid of cells, and then the wrapper that holds it and everything
      // rendered under the row.
      const row = nameCell!.closest("div")!.parentElement!;
      const under = [...row.children].map((d) => d.textContent).filter(Boolean);
      const description = under.findIndex((t) => t.includes("Sore wa Namae"));
      const note = under.findIndex((t) => t === "provided by RetroDECK");
      expect(description).toBeGreaterThanOrEqual(0);
      expect(note).toBeGreaterThan(description);
    });

    it("counts a satisfied folder's images in Contents and lists them under the row", async () => {
      const images = ["Japan    v1.00  ROM1", "USA      v2.20  ROM1"];
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "bios",
              declared_kind: "directory",
              downloaded: true,
              satisfied: true,
              images,
            }),
          ],
          required_downloaded: 1,
          bios_level: "ok",
          local_count: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(contentsCells(container)).toContain("2 images");
      // Verbatim, padding and all — that alignment is what makes a line
      // matchable against the emulator's own picker.
      for (const image of images) expect(container.textContent).toContain(image);
    });

    it("says a folder holds no image where the read established that", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "bios", declared_kind: "directory", downloaded: true, satisfied: false })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(contentsCells(container)).toContain("no image");
    });

    it("says a folder's contents are not established where nothing could establish them", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "bios", declared_kind: "directory", downloaded: true, satisfied: null })],
          bios_level: "unknown",
          required_withheld: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(contentsCells(container)).toContain("not established — the resolver could not tell");
      expect(contentsCells(container)).not.toContain("unknown");
    });

    it.each([
      ["verified", "right file"],
      ["mismatch", "wrong file — not the image mGBA expects"],
      ["refused", "refused — mGBA does not accept a file of this size"],
      ["not-comparable", "not comparable — this kind of file changes with the emulator version"],
      ["unrecognised", "not recognised"],
      ["unread", "could not be read"],
      ["unchecked", "not checked"],
      ["unknown", "not established — the resolver could not tell"],
    ] as const)("words a present file's %s check in Contents", async (checked, words) => {
      mockFirmware([
        firmwarePlatform({
          active_core_label: "mGBA",
          files: [firmwareFile({ downloaded: true, checked })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(contentsCells(container)).toEqual([words]);
    });

    it("wraps a Contents cell's words rather than cutting them", async () => {
      mockFirmware([firmwarePlatform({ files: [firmwareFile({ downloaded: true, checked: "unknown" })] })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const cell = [...container.querySelectorAll<HTMLElement>("span")].find(
        (el) => el.textContent === "not established — the resolver could not tell",
      )!;
      expect(cell.style.textOverflow).toBe("");
      expect(cell.style.overflow).not.toBe("hidden");
      expect(cell.style.whiteSpace).toBe("normal");
      // Nothing is taken away, so there is nothing for a title to hand back.
      expect(cell.hasAttribute("title")).toBe(false);
    });

    it("names the launching emulator in its rows by every label the selector gives it", async () => {
      // RetroDECK lists pcsx2_libretro.so as LRPS2 and as PCSX2: one entry,
      // "LRPS2 / PCSX2", whichever label the platform launches with. The rows
      // under it name it the same way, the stale-setting line included, though
      // the answer behind that line carries one label.
      mockFirmware([
        firmwarePlatform({
          active_core_label: "PCSX2",
          emulator_tabs: [
            { emulator: "pcsx2_libretro.so", label: "LRPS2 / PCSX2", launching: true, requirements_met: false },
          ],
          files: [
            firmwareFile({
              file_name: "bios",
              declared_path: "pcsx2/bios",
              declared_kind: "directory",
              downloaded: true,
              satisfied: true,
              images: ["USA     v02.00(14/06/2004)  Console"],
              on_server: false,
              declared_by: "pcsx2_libretro.so",
              caveats: ["firmware-configured-image-missing"],
              missing_configured_image: { emulator_label: "LRPS2", file_name: "scph10000.bin" },
            }),
            firmwareFile({
              file_name: "GameIndex.yaml",
              declared_path: "pcsx2/resources/GameIndex.yaml",
              downloaded: true,
              satisfied: false,
              checked: "mismatch",
              declared_by: "pcsx2_libretro.so",
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "ℹ LRPS2 / PCSX2's settings name scph10000.bin, which is not here — it uses another BIOS from this folder instead.",
      );
      expect(container.textContent).not.toContain("ℹ LRPS2's settings");
      expect(contentsCells(container)).toContain("wrong file — not the image LRPS2 / PCSX2 expects");
    });

    it.each([
      ["mismatch", "wrong file — not the image mGBA expects"],
      ["refused", "refused — mGBA does not accept a file of this size"],
    ] as const)(
      "marks a %s OPTIONAL file with the muted ✗ a missing optional file gets, its Contents saying which",
      async (checked, words) => {
        mockFirmware([
          firmwarePlatform({
            active_core_label: "mGBA",
            bios_level: "ok",
            required_count: 0,
            files: [
              firmwareFile({
                downloaded: true,
                satisfied: false,
                checked,
                wanted: "optional",
                required_by_active: false,
              }),
            ],
          }),
        ]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        expect(diskMarks(container)).toEqual([{ glyph: "✗", color: GREY }]);
        expect(contentsCells(container)).toEqual([words]);
      },
    );

    it("draws each bulk button as wide as its label, never stretched across its row", async () => {
      mockFirmware([firmwarePlatform({ platform_slug: "gba", files: [firmwareFile({ file_name: "gba_bios.bin" })] })]);
      const dialogButton = vi.spyOn(deckyUi, "DialogButton");
      render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      const textOf = (node: unknown): string => {
        if (typeof node === "string") return node;
        if (node && typeof node === "object" && "props" in node) {
          return textOf((node as { props: { children?: unknown } }).props.children);
        }
        return "";
      };
      const bulk = dialogButton.mock.calls
        .map(([props]) => props as { children?: unknown; style?: unknown })
        .filter((props) =>
          ["Download required", "Download all", "Delete downloads"].some((start) =>
            textOf(props.children).startsWith(start),
          ),
        );
      dialogButton.mockRestore();
      const labels = new Set(
        bulk.map((props) =>
          textOf(props.children)
            .replace(/ \(.*$/, "")
            .replace(/ for .*$/, ""),
        ),
      );
      expect([...labels].sort()).toEqual(["Delete downloads", "Download all", "Download required"]);
      for (const props of bulk) expect(props.style).toMatchObject({ width: "auto", flex: "0 1 auto" });
    });

    it("offers no download for a file whose place could not be looked at, and says where", async () => {
      mockFirmware([
        firmwarePlatform({
          platform_slug: "gba",
          bios_level: "unknown",
          required_count: 1,
          required_downloaded: 0,
          files: [
            firmwareFile({
              file_name: "saturn_bios.bin",
              declared_path: "kronos/saturn_bios.bin",
              local_path: "/retrodeck/bios/kronos/saturn_bios.bin",
              satisfied: null,
              caveats: ["firmware-path-inaccessible"],
              fetch_for_required: false,
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "Tender could not look into bios/kronos/, so whether saturn_bios.bin is there is not known",
      );
      expect(diskMarks(container)).toEqual([{ glyph: "?", color: GREY }]);
      expect(buttonByText(container, "Download")).toBeFalsy();
      expect(buttonByText(container, "Download all")).toBeDisabled();
      expect(buttonByText(container, "Download required for mGBA (0)")).toBeDisabled();
    });

    it.each([
      ["mismatch", "required, wrong file"],
      ["refused", "required, refused"],
      [null, "required, missing"],
    ] as const)("marks a required %s file by what it is, as its Contents do", async (checked, title) => {
      mockFirmware([
        firmwarePlatform({
          active_core_label: "mGBA",
          files: [firmwareFile({ downloaded: checked !== null, satisfied: false, checked })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(diskMarkTitles(container)).toEqual([title]);
      expect(container.querySelector('[data-testid="bios-legend"]')?.textContent).toContain(title);
    });

    it.each([
      ["mismatch", "wrong file — not the image mGBA expects"],
      ["refused", "refused — mGBA does not accept a file of this size"],
    ] as const)("says a %s file once — in Contents, not again under the row", async (checked, words) => {
      mockFirmware([
        firmwarePlatform({
          active_core_label: "mGBA",
          files: [firmwareFile({ downloaded: true, satisfied: false, checked })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent.split(words)).toHaveLength(2);
    });

    describe("one emulator shown at a time", () => {
      const saturn = (
        overrides: { kronosRow?: Record<string, unknown>; files?: ReturnType<typeof firmwareFile>[] } = {},
      ) =>
        firmwarePlatform({
          platform_slug: "gba",
          active_core_label: "YabaSanshiro",
          required_count: 1,
          required_downloaded: 0,
          files: overrides.files ?? [
            firmwareFile({
              file_name: "saturn_bios.bin",
              declared_path: "saturn_bios.bin",
              declared_by: "yabasanshiro_libretro.so",
              satisfied: false,
              fetch_for_required: true,
            }),
          ],
          emulator_tabs: [
            { emulator: "yabasanshiro_libretro.so", label: "YabaSanshiro", launching: true, requirements_met: false },
            {
              emulator: "kronos_libretro.so",
              label: "Kronos",
              launching: false,
              requirements_met: true,
              rows: [
                {
                  file_name: "saturn_bios.bin",
                  declared_path: "kronos/saturn_bios.bin",
                  local_path: "",
                  description: "",
                  wanted: "needed",
                  required_by_active: true,
                  downloaded: false,
                  satisfied: false,
                  on_server: true,
                  declared_kind: "file",
                  fetch_for_required: true,
                  declared_by: "kronos_libretro.so",
                  ...overrides.kronosRow,
                },
              ],
            },
          ],
        });
      // A row is found by its On-disk mark: a row with nothing to press is a
      // focus stop, and the stub drops a Focusable's own attributes.
      const rowsOf = (container: HTMLElement) =>
        [...container.querySelectorAll<HTMLElement>('[data-testid="disk-mark"]')].map(
          (mark) => mark.parentElement?.parentElement as HTMLElement,
        );
      const fileNames = (container: HTMLElement) =>
        rowsOf(container).map((grid) => grid.firstElementChild?.getAttribute("title"));
      const entries = (container: HTMLElement) =>
        [...container.querySelectorAll<HTMLElement>('[data-testid="emulator-entry"]')].map((e) => e.textContent);
      const shown = (container: HTMLElement) =>
        `${container.querySelector('[data-testid="emulator-shown"]')?.textContent} ` +
        `${container.querySelector('[data-testid="emulator-position"]')?.textContent}`;
      const chooseKronos = async (container: HTMLElement) => {
        const kronos = [...container.querySelectorAll<HTMLElement>('[data-testid="emulator-entry"]')].find(
          (entry) => entry.textContent === "Kronos",
        );
        await act(async () => {
          fireEvent.click(kronos?.closest("button") as HTMLElement);
        });
      };

      describe("where focus goes after a step", () => {
        const settle = () =>
          act(async () => {
            await new Promise((resolve) => setTimeout(resolve, 80));
          });
        const kronosRow = (file_name: string) => ({
          file_name,
          declared_path: `kronos/${file_name}`,
          local_path: "",
          description: "",
          wanted: "needed" as const,
          required_by_active: true,
          downloaded: false,
          satisfied: false,
          on_server: true,
          declared_kind: "file" as const,
          fetch_for_required: true,
          declared_by: "kronos_libretro.so",
        });
        const withKronosRows = (rows: ReturnType<typeof kronosRow>[]) => {
          const platform = saturn();
          const kronos = platform.emulator_tabs?.[1];
          if (kronos) kronos.rows = rows;
          return platform;
        };
        const rowOf = (container: HTMLElement, path: string) =>
          rowsOf(container).find((grid) => grid.firstElementChild?.getAttribute("title") === path)?.parentElement ??
          undefined;
        const stepFrom = async (container: HTMLElement, from: HTMLElement | null | undefined) => {
          from?.focus();
          await act(async () => {
            fireEvent.click(container.querySelector('button[aria-label="Next emulator"]') as HTMLElement);
          });
          await settle();
        };
        const open = async (platform: ReturnType<typeof saturn>) => {
          mockFirmware([platform]);
          const view = render(<LibraryPage onBack={vi.fn()} />);
          await flushAsync();
          await settle();
          return view.container;
        };

        it("stays on the same file's row where the new emulator lists it", async () => {
          const container = await open(withKronosRows([kronosRow("saturn_bios.bin")]));
          await stepFrom(container, rowOf(container, "saturn_bios.bin")?.querySelector("button"));
          expect(rowOf(container, "kronos/saturn_bios.bin")?.contains(container.ownerDocument.activeElement)).toBe(
            true,
          );
        });

        it("goes to the new list's top row where the new emulator does not list the file", async () => {
          const container = await open(withKronosRows([kronosRow("mpr-a.bin"), kronosRow("mpr-b.bin")]));
          await stepFrom(container, rowOf(container, "saturn_bios.bin")?.querySelector("button"));
          expect(rowOf(container, "kronos/mpr-a.bin")?.contains(container.ownerDocument.activeElement)).toBe(true);
        });

        it("goes to the carousel's shown entry where the new emulator lists no file", async () => {
          const container = await open(withKronosRows([]));
          await stepFrom(container, rowOf(container, "saturn_bios.bin")?.querySelector("button"));
          const active = container.ownerDocument.activeElement as HTMLElement | null;
          expect(active?.querySelector('[data-testid="emulator-entry"]')?.textContent).toBe("Kronos");
        });

        it("leaves focus that was not on a row where it is", async () => {
          const container = await open(withKronosRows([kronosRow("mpr-a.bin")]));
          const arrow = container.querySelector<HTMLElement>('button[aria-label="Next emulator"]');
          await stepFrom(container, arrow);
          expect(container.ownerDocument.activeElement).toBe(arrow);
        });
      });

      it("draws one selector above the table, the launching emulator first and shown", async () => {
        mockFirmware([saturn()]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        expect(shown(container)).toBe("YabaSanshiro 1 / 2");
        expect(entries(container)).toEqual(["YabaSanshiro", "Kronos"]);
        // Each entry carries its own emulator's verdict as a dot.
        const dots = [
          ...container.querySelectorAll<HTMLElement>('[data-testid="emulator-entry"] [data-testid="emulator-dot"]'),
        ];
        expect(dots.map((dot) => dot.style.backgroundColor)).toEqual(["#d94126", "#5ba32b"]);
        const selector = container.querySelector<HTMLElement>('[data-testid="emulator-selector"]');
        // The detail column is its width; only the wide game page holds it narrower.
        expect(selector?.style.maxWidth).toBe("");
        const header = container.querySelector('[data-testid="bios-table-header"]');
        expect(selector?.compareDocumentPosition(header as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
        expect(fileNames(container)).toEqual(["saturn_bios.bin"]);
      });

      it("steps with L2 and R2 from anywhere on the page, the platform list included", async () => {
        const files = [
          firmwareFile({
            file_name: "saturn_bios.bin",
            declared_path: "saturn_bios.bin",
            declared_by: "yabasanshiro_libretro.so",
            satisfied: false,
            fetch_for_required: true,
          }),
          firmwareFile({ id: 9, file_name: "hisaturn.bin", declared_by: null, wanted: "not_needed" }),
        ];
        mockFirmware([saturn({ files })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const pull = async (from: Element, button: number) => {
          await act(async () => {
            fireEvent(from, new CustomEvent("decky-button-down", { detail: { button }, bubbles: true }));
          });
        };

        // The platform's own row in the list on the left.
        await pull(rowToggle(container, "Game Boy Advance"), 8);
        expect(shown(container)).toBe("Kronos 2 / 2");
        // The platform-wide pair and the library's own rows.
        await pull(buttonByText(container, "Download all")!, 8);
        expect(shown(container)).toBe("YabaSanshiro 1 / 2");
        await pull(rowsOf(container)[1] as HTMLElement, 7);
        expect(shown(container)).toBe("Kronos 2 / 2");
        await pull(rowsOf(container)[0] as HTMLElement, 7);
        expect(shown(container)).toBe("YabaSanshiro 1 / 2");
        // A button that is not a trigger steps nothing — L1 is the page's tabs'.
        await pull(rowsOf(container)[0] as HTMLElement, 5);
        await pull(rowsOf(container)[0] as HTMLElement, 10);
        expect(shown(container)).toBe("YabaSanshiro 1 / 2");
      });

      it("leaves L2 and R2 to Steam on a platform with one emulator", async () => {
        const single = saturn();
        single.emulator_tabs = (single.emulator_tabs ?? []).filter((entry) => entry.launching);
        mockFirmware([single]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        let reachedSteam = false;
        const listener = () => {
          reachedSteam = true;
        };
        container.ownerDocument.body.addEventListener("decky-button-down", listener);
        await act(async () => {
          fireEvent(
            rowToggle(container, "Game Boy Advance"),
            new CustomEvent("decky-button-down", { detail: { button: 8 }, bubbles: true }),
          );
        });
        container.ownerDocument.body.removeEventListener("decky-button-down", listener);
        expect(reachedSteam).toBe(true);
        expect(container.querySelector('[data-testid="emulator-selector"]')).toBeNull();
      });

      it("sets not-installed emulators' names in red, and carries no entry for one nothing identifies", async () => {
        const marked = saturn();
        marked.emulator_tabs = (marked.emulator_tabs ?? []).map((entry) => ({ ...entry, installed: false }));
        mockFirmware([marked]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        expect(shown(container)).toBe("YabaSanshiro 1 / 2");
        const colours = [...container.querySelectorAll<HTMLElement>('[data-testid="emulator-entry-name"]')].map(
          (el) => el.style.color,
        );
        // Red wins over the launching accent.
        expect(colours).toEqual(["#d94126", "#d94126"]);
        expect(container.textContent).not.toContain("not installed");
        expect(entries(container)).not.toContain("Emulator");
      });

      it("fetches the launching emulator's files for the platform's own pick", async () => {
        mockFirmware([saturn()]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        await act(async () => {
          fireEvent.click(buttonByText(container, "Download required for YabaSanshiro (1)")!);
        });

        expect(vi.mocked(backend.downloadRequiredFirmware)).toHaveBeenCalledWith("gba", "gba", null, null);
      });

      it("takes the selector's dot and the header from the same fresh answer after a download", async () => {
        const fetched = { success: true as const, message: "Downloaded", downloaded: 1, failed: [] };
        vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue(fetched);
        mockFirmware([saturn()]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const shownDot = () =>
          container.querySelector<HTMLElement>('[data-testid="emulator-shown"] [data-testid="emulator-dot"]')?.style
            .backgroundColor;
        const entryDot = () =>
          container.querySelector<HTMLElement>(
            '[data-testid="emulator-entry"][data-shown="true"] [data-testid="emulator-dot"]',
          )?.style.backgroundColor;
        expect([shownDot(), entryDot()]).toEqual(["#d94126", "#d94126"]);

        // The re-read after the download answers the launching emulator met.
        const met = saturn({
          files: [firmwareFile({ file_name: "saturn_bios.bin", downloaded: true, satisfied: true })],
        });
        met.bios_level = "ok";
        met.required_downloaded = 1;
        met.emulator_tabs = (met.emulator_tabs ?? []).map((entry) =>
          entry.launching ? { ...entry, requirements_met: true } : entry,
        );
        mockFirmware([met]);
        await act(async () => {
          fireEvent.click(buttonByText(container, "Download required for YabaSanshiro (1)")!);
        });
        await flushAsync();

        expect([shownDot(), entryDot()]).toEqual(["#5ba32b", "#5ba32b"]);
        // The header's note beside "BIOS files", in the level's colour.
        const title = [...container.querySelectorAll<HTMLElement>("span")].find(
          (el) => el.textContent === "BIOS FILES",
        );
        expect((title?.nextElementSibling as HTMLElement | null)?.style.color).toBe("#5ba32b");
      });

      it("downloads another emulator's files where that emulator opens them, and keeps what launches", async () => {
        const fetched = { success: true as const, message: "Downloaded", downloaded: 1, failed: [] };
        vi.mocked(backend.downloadPlatformFirmwareFile).mockResolvedValue(fetched);
        vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue(fetched);
        mockFirmware([saturn()]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const summary = container.textContent;

        await chooseKronos(container);

        expect(shown(container)).toBe("Kronos 2 / 2");
        expect(fileNames(container)).toEqual(["kronos/saturn_bios.bin"]);
        // Not muted: another emulator's row reads and acts like any other.
        expect(rowsOf(container)[0]?.parentElement?.style.opacity).toBe("");
        await act(async () => {
          fireEvent.click(buttonByText(container, "Download")!);
        });
        expect(vi.mocked(backend.downloadPlatformFirmwareFile)).toHaveBeenCalledWith(
          "gba",
          "gba",
          "saturn_bios.bin",
          null,
          null,
        );
        await flushAsync();
        await act(async () => {
          fireEvent.click(buttonByText(container, "Download required for Kronos (1)")!);
        });
        expect(vi.mocked(backend.downloadRequiredFirmware)).toHaveBeenCalledWith(
          "gba",
          "gba",
          "kronos_libretro.so",
          null,
        );
        // The header stays the launching emulator's.
        expect(summary).toContain("The one file YabaSanshiro opens by name is not in place");
        expect(container.textContent).toContain("The one file YabaSanshiro opens by name is not in place");
      });

      const requiredButtons = (container: HTMLElement) =>
        [...container.querySelectorAll("button")].filter((b) => b.textContent.startsWith("Download required"));
      const libraryOnly = [
        firmwareFile({
          file_name: "hisaturn.bin",
          declared_path: "hisaturn.bin",
          declared_by: null,
          wanted: "not_needed",
        }),
      ];

      it("opens on the first other emulator and offers its Download required where nothing identifies the launching one", async () => {
        // The backend sends no launching entry for an emulator nothing identifies.
        const { active_core_label: _label, ...unidentified } = saturn({ files: libraryOnly });
        unidentified.emulator_tabs = (unidentified.emulator_tabs ?? []).filter((entry) => !entry.launching);
        mockFirmware([unidentified]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        expect(requiredButtons(container).map((b) => b.textContent)).toEqual(["Download required for Kronos (1)"]);
      });

      it("offers no Download required where no emulator has an entry", async () => {
        const { active_core_label: _label, ...nothing } = saturn({ files: libraryOnly });
        nothing.emulator_tabs = [];
        mockFirmware([nothing]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        expect(requiredButtons(container)).toEqual([]);
        expect(buttonByText(container, "Download all")).toBeTruthy();
      });

      it("offers a delete on another emulator's row Tender downloaded", async () => {
        mockFirmware([saturn({ kronosRow: { downloaded: true, satisfied: true, deletable_count: 1 } })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        await chooseKronos(container);

        expect(buttonByText(container, "Delete")).toBeTruthy();
      });

      it("keeps the platform-wide buttons apart, under the platform's name", async () => {
        mockFirmware([saturn()]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        const heading = [...container.querySelectorAll<HTMLElement>("span, div")].find(
          (el) => el.textContent === "FOR ALL OF GAME BOY ADVANCE",
        );
        expect(heading).toBeTruthy();
        const all = buttonByText(container, "Download all");
        const del = buttonByText(container, "Delete downloads (0)");
        const required = buttonByText(container, "Download required for YabaSanshiro (1)");
        expect(required?.compareDocumentPosition(heading as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
        expect(heading?.compareDocumentPosition(all as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
        expect(heading?.compareDocumentPosition(del as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
      });

      it("sets the platform-wide and the library headings smaller than a section title, as parts of BIOS files", async () => {
        const files = [
          firmwareFile({ file_name: "saturn_bios.bin", declared_by: "yabasanshiro_libretro.so" }),
          firmwareFile({ id: 9, file_name: "hisaturn.bin", declared_by: null, wanted: "not_needed" }),
        ];
        mockFirmware([saturn({ files })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const size = (text: string) => {
          // The innermost element carrying the text is the one its size is set on.
          const all = [...container.querySelectorAll<HTMLElement>("span, div")].filter((e) => e.textContent === text);
          const el = all[all.length - 1];
          return Number.parseFloat(el?.style.fontSize ?? "");
        };

        const title = size("BIOS FILES");
        expect(size("FOR ALL OF GAME BOY ADVANCE")).toBeLessThan(title);
        expect(size("IN YOUR ROMM LIBRARY, ASKED FOR BY NO EMULATOR HERE")).toBeLessThan(title);
      });

      it("lists the library's files no emulator here declares in a section of their own, whichever emulator is shown", async () => {
        const files = [
          firmwareFile({
            file_name: "saturn_bios.bin",
            declared_path: "saturn_bios.bin",
            declared_by: "yabasanshiro_libretro.so",
            satisfied: false,
            fetch_for_required: true,
          }),
          firmwareFile({
            id: 9,
            file_name: "hisaturn.bin",
            declared_path: "hisaturn.bin",
            declared_by: null,
            wanted: "not_needed",
            required_by_active: false,
          }),
        ];
        mockFirmware([saturn({ files })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const section = () =>
          [...container.querySelectorAll<HTMLElement>("span, div")].find(
            (el) => el.textContent === "IN YOUR ROMM LIBRARY, ASKED FOR BY NO EMULATOR HERE",
          );

        expect(fileNames(container)).toEqual(["saturn_bios.bin", "hisaturn.bin"]);
        const hisaturn = rowsOf(container)[1];
        expect(section()?.compareDocumentPosition(hisaturn as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);

        await chooseKronos(container);

        expect(fileNames(container)).toEqual(["kronos/saturn_bios.bin", "hisaturn.bin"]);
        expect(section()).toBeTruthy();
      });
    });

    it("keeps the em dash for a file nothing asked about", async () => {
      mockFirmware([firmwarePlatform({ files: [firmwareFile({ downloaded: false, checked: null })] })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(contentsCells(container)).toEqual(["—"]);
    });

    it("offers a Download on a missing row the library holds (#164)", async () => {
      vi.mocked(backend.downloadPlatformFirmwareFile).mockResolvedValue({
        success: true,
        message: "Downloaded gba_bios.bin",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(vi.mocked(backend.downloadPlatformFirmwareFile)).toHaveBeenCalledWith(
        "gba",
        "gba",
        "gba_bios.bin",
        null,
        null,
      );
      // No notice on success: the spinner ending and the re-read rows are the
      // message, which is what the device pass asked for.
      expect(within(container).queryByTestId("status-bios")).toBeNull();
    });

    it("downloads the library file the row shows, by its id", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              library: {
                firmware_id: 42,
                file_name: "gba_bios.bin",
                platform_slug: "gba",
                matched: "content",
                md5: "a860e8c0b6d573d191e4ec7db1b1e4f6",
                size: 16384,
                no_checksum: false,
              },
            }),
          ],
        }),
      ]);
      vi.mocked(backend.downloadPlatformFirmwareFile).mockResolvedValue({
        success: true,
        message: "Downloaded gba_bios.bin",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(vi.mocked(backend.downloadPlatformFirmwareFile)).toHaveBeenCalledWith(
        "gba",
        "gba",
        "gba_bios.bin",
        42,
        null,
      );
    });

    it("asks and downloads by the folder RomM keeps the platform in, beside its slug", async () => {
      // RomM's built-in `gc` folder holds GameCube games under the slug `ngc`;
      // Tender's firmware store is kept by the folder (#2734).
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [platform({ name: "Nintendo GameCube", slug: "ngc", fs_slug: "gc" })],
      });
      mockFirmware([
        firmwarePlatform({
          platform_slug: "ngc",
          files: [
            firmwareFile({
              file_name: "IPL.bin",
              library: {
                firmware_id: 7,
                file_name: "IPL.bin",
                platform_slug: "ngc",
                matched: "content",
                md5: "a860e8c0b6d573d191e4ec7db1b1e4f6",
                size: 2097152,
                no_checksum: false,
              },
            }),
          ],
        }),
      ]);
      vi.mocked(backend.downloadPlatformFirmwareFile).mockResolvedValue({
        success: true,
        message: "Downloaded IPL.bin",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(vi.mocked(backend.getPlatformFirmwareStatus)).toHaveBeenCalledWith("ngc", "gc");
      expect(vi.mocked(backend.downloadPlatformFirmwareFile)).toHaveBeenCalledWith("ngc", "gc", "IPL.bin", 7, null);
    });

    it("offers no Download for a file already here, nor for one the library does not hold", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({ file_name: "here.bin", downloaded: true }),
            firmwareFile({ file_name: "elsewhere.bin", on_server: false, id: null }),
          ],
          required_downloaded: 1,
          local_count: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(buttonByText(container, "Download")).toBeUndefined();
    });

    it("keeps a row with no button reachable, which is what lets the table scroll", async () => {
      // The register's rule (docs/architecture/invariants/panel.md): a region
      // scrolls only by moving focus, so a row nobody can focus is a row nobody
      // can scroll past. A row with neither
      // button needs the Focusable wrapper, and the wrapper was lost once
      // because the prop it keys on became an always-truthy element. happy-dom
      // has no nav tree, but the `Focusable` mock renders a testid AND surfaces
      // the activate handler — which is what makes the wrapper a focus stop
      // rather than a container that passes focus to children it has none of.
      mockFirmware([
        firmwarePlatform({
          files: [
            // Present, ours to keep, in the library: no Download, no Delete.
            firmwareFile({
              file_name: "settled.bin",
              downloaded: true,
              satisfied: true,
              supplied_by: "RetroDECK",
              deletable_count: 0,
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const nameCell = [...container.querySelectorAll<HTMLElement>("span")].find(
        (el) => el.textContent === "settled.bin",
      );
      expect(nameCell).toBeTruthy();
      // grid cell → grid → the row's wrapper, which must be the Focusable.
      const wrapper = nameCell!.closest("div")!.parentElement!;
      expect(wrapper.dataset.testid).toBe("focusable");
      expect(wrapper.dataset.activate).toBe("true");
    });

    it("offers a per-row Delete only where a download record still holds the file", async () => {
      // The GameCube pane from the device pass, which is the whole point of the
      // field: `codehandler.bin` is RetroDECK's own, present on disk, and no
      // RomM library can hand it back — authorising on `downloaded` deleted
      // exactly that file on a real device. `gc-pal-12.bin` is ours, and only it
      // may offer the button.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "codehandler.bin",
              declared_path: "dolphin-emu/Sys/codehandler.bin",
              downloaded: true,
              satisfied: true,
              on_server: false,
              supplied_by: "RetroDECK",
              deletable_count: 0,
            }),
            firmwareFile({ file_name: "gc-pal-12.bin", downloaded: true, satisfied: true, deletable_count: 1 }),
          ],
          deletable_count: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const deletes = [...container.querySelectorAll("button")].filter((b) => b.textContent === "Delete");
      expect(deletes).toHaveLength(1);
      // …and it belongs to the row that names our own download.
      const row = deletes[0]!.closest("div")!.parentElement!;
      expect(row.textContent).toContain("gc-pal-12.bin");
      expect(row.textContent).not.toContain("codehandler.bin");
    });

    describe("focus stays on the row whose button was pressed", () => {
      // The refocus waits for Steam to settle its own pointer.
      const settle = () =>
        act(async () => {
          await new Promise((resolve) => setTimeout(resolve, 80));
        });
      const rowButton = (container: HTMLElement, name: string) =>
        [...container.querySelectorAll<HTMLElement>('[data-testid="disk-mark"]')]
          .map((mark) => mark.parentElement?.parentElement as HTMLElement)
          .find((grid) => grid.firstElementChild?.getAttribute("title") === name)
          ?.querySelector("button") as HTMLButtonElement | null;
      const present = (file_name: string) =>
        firmwareFile({ file_name, downloaded: true, satisfied: true, deletable_count: 1 });
      /** The pane that scrolls, as the page's ScrollRegion renders it here. */
      const paneOf = (el: HTMLElement) => {
        let node = el.parentElement;
        while (node && node.style.overflow !== "auto") node = node.parentElement;
        return node as HTMLElement;
      };
      const missing = (file_name: string, over: Record<string, unknown> = {}) =>
        firmwareFile({ file_name, downloaded: false, satisfied: false, ...over });

      it("keeps a download's own button enabled and focused while it runs, and it is the Delete afterwards", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadPlatformFirmwareFile).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        mockFirmware([firmwarePlatform({ files: [missing("a.bin", { id: 1 }), missing("b.bin", { id: 2 })] })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        // The page places its own entry focus first; the reader moves on from there.
        await settle();
        const pressed = rowButton(container, "a.bin");
        pressed?.focus();

        await act(async () => {
          fireEvent.click(pressed as HTMLElement);
        });
        expect(pressed?.disabled).toBe(false);
        expect(rowButton(container, "b.bin")?.disabled).toBe(true);

        mockFirmware([firmwarePlatform({ files: [present("a.bin"), missing("b.bin", { id: 2 })] })]);
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
        await settle();

        expect(rowButton(container, "a.bin")).toBe(pressed);
        expect(pressed?.textContent).toBe("Delete");
        expect(container.ownerDocument.activeElement).toBe(pressed);
      });

      it("puts focus back on the row's button once its delete is confirmed", async () => {
        vi.mocked(backend.deleteBiosFile).mockResolvedValue({ success: true, deleted_count: 1, message: "Deleted" });
        mockFirmware([firmwarePlatform({ files: [present("a.bin"), present("b.bin")] })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();

        await act(async () => {
          fireEvent.click(rowButton(container, "a.bin") as HTMLElement);
        });
        // The dialog took the focus, and Steam does not hand it back.
        (container.ownerDocument.activeElement as HTMLElement | null)?.blur();
        mockFirmware([firmwarePlatform({ files: [missing("a.bin"), present("b.bin")] })]);
        await confirmLastModal();
        await flushAsync();
        await settle();

        const button = rowButton(container, "a.bin");
        expect(button?.textContent).toBe("Download");
        expect(container.ownerDocument.activeElement).toBe(button);
      });

      it("keeps the pane where it stood through a row's delete, whatever Steam scrolls on the way", async () => {
        vi.mocked(backend.deleteBiosFile).mockResolvedValue({ success: true, deleted_count: 1, message: "Deleted" });
        mockFirmware([firmwarePlatform({ files: [present("a.bin"), present("b.bin")] })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await settle();
        const button = rowButton(container, "b.bin") as HTMLElement;
        const pane = paneOf(button);
        pane.scrollTop = 120;

        await act(async () => {
          fireEvent.click(button);
        });
        // The dialog took the focus; Steam put it somewhere and scrolled there.
        (container.ownerDocument.activeElement as HTMLElement | null)?.blur();
        pane.scrollTop = 0;
        mockFirmware([firmwarePlatform({ files: [present("a.bin"), missing("b.bin")] })]);
        await confirmLastModal();
        await flushAsync();
        await settle();
        await settle();

        expect(container.ownerDocument.activeElement).toBe(rowButton(container, "b.bin"));
        expect(pane.scrollTop).toBe(120);
      });

      it("focuses the row itself where its delete leaves it nothing to press", async () => {
        vi.mocked(backend.deleteBiosFile).mockResolvedValue({ success: true, deleted_count: 1, message: "Deleted" });
        mockFirmware([firmwarePlatform({ files: [present("a.bin"), present("b.bin")] })]);
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await settle();
        rowButton(container, "a.bin")?.focus();

        await act(async () => {
          fireEvent.click(rowButton(container, "a.bin") as HTMLElement);
        });
        // Not in the library, not on disk: nothing left to fetch or delete.
        mockFirmware([firmwarePlatform({ files: [missing("a.bin", { on_server: false }), present("b.bin")] })]);
        await confirmLastModal();
        await flushAsync();
        await settle();

        expect(rowButton(container, "a.bin")).toBeNull();
        const active = container.ownerDocument.activeElement as HTMLElement | null;
        expect(active?.getAttribute("data-activate")).toBe("true");
        expect(active?.textContent).toContain("a.bin");
      });
    });

    describe("the bulk buttons keep focus", () => {
      const settle = () =>
        act(async () => {
          await new Promise((resolve) => setTimeout(resolve, 80));
        });
      const button = (container: HTMLElement, start: string) =>
        [...container.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent.startsWith(start));
      const required = (file_name: string, id: number) =>
        firmwareFile({ id, file_name, downloaded: false, satisfied: false, fetch_for_required: true });
      const open = async (platform: ReturnType<typeof firmwarePlatform>) => {
        mockFirmware([platform]);
        const view = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await settle();
        return view.container;
      };

      it("keeps Download required enabled and focused while it runs, and on it while it still has work", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        const container = await open(firmwarePlatform({ files: [required("a.bin", 1), required("b.bin", 2)] }));
        const pressed = button(container, "Download required");
        pressed?.focus();

        await act(async () => {
          fireEvent.click(pressed as HTMLElement);
        });
        expect(pressed?.disabled).toBe(false);
        expect(button(container, "Download all")?.disabled).toBe(true);

        mockFirmware([
          firmwarePlatform({
            files: [
              firmwareFile({ id: 1, file_name: "a.bin", downloaded: true, satisfied: true }),
              required("b.bin", 2),
            ],
          }),
        ]);
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
        await settle();

        expect(button(container, "Download required")).toBe(pressed);
        expect(container.ownerDocument.activeElement).toBe(pressed);
      });

      it("keeps the pane where it stood through a bulk download, whatever Steam scrolls on the way", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        const container = await open(firmwarePlatform({ files: [required("a.bin", 1), required("b.bin", 2)] }));
        const pressed = button(container, "Download required") as HTMLElement;
        let pane = pressed.parentElement;
        while (pane && pane.style.overflow !== "auto") pane = pane.parentElement;
        if (!pane) throw new Error("no scrolling pane");
        pane.scrollTop = 80;
        pressed.focus();

        await act(async () => {
          fireEvent.click(pressed);
        });
        pane.scrollTop = 0;
        mockFirmware([
          firmwarePlatform({
            files: [
              firmwareFile({ id: 1, file_name: "a.bin", downloaded: true, satisfied: true }),
              required("b.bin", 2),
            ],
          }),
        ]);
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
        await settle();
        await settle();

        expect(pane.scrollTop).toBe(80);
      });

      it("keeps focus on a button its own work greys", async () => {
        vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
          success: true,
          message: "Downloaded",
          downloaded: 1,
          failed: [],
        });
        const container = await open(firmwarePlatform({ files: [required("a.bin", 1)], deletable_count: 0 }));
        const pressed = button(container, "Download required");
        pressed?.focus();
        mockFirmware([
          firmwarePlatform({
            files: [firmwareFile({ id: 1, file_name: "a.bin", downloaded: true, satisfied: true, deletable_count: 1 })],
            deletable_count: 1,
          }),
        ]);

        await act(async () => {
          fireEvent.click(pressed as HTMLElement);
        });
        await flushAsync();
        await settle();

        // Nothing left to fetch: the button greys out and keeps the focus.
        expect(pressed?.disabled).toBe(true);
        expect(container.ownerDocument.activeElement).toBe(pressed);
      });

      it("does nothing on a press of a button another one's work greys", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        const container = await open(firmwarePlatform({ files: [required("a.bin", 1)] }));
        await act(async () => {
          fireEvent.click(button(container, "Download required") as HTMLElement);
        });

        await act(async () => {
          fireEvent.click(button(container, "Download all") as HTMLElement);
        });

        expect(backend.downloadAllFirmware).not.toHaveBeenCalled();
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
      });

      it("lays no colour of its own over a greyed button, only over one that can be pressed", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        const container = await open(
          firmwarePlatform({
            files: [
              required("a.bin", 1),
              firmwareFile({ id: 2, file_name: "b.bin", downloaded: true, satisfied: true, deletable_count: 1 }),
            ],
            deletable_count: 1,
          }),
        );
        const coloured = (b: HTMLButtonElement | undefined) =>
          b?.querySelector<HTMLElement>("[style*='color']") ?? null;
        const rowDelete = () =>
          [...container.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "Delete");
        expect(coloured(button(container, "Delete downloads"))).not.toBeNull();
        expect(coloured(rowDelete())).not.toBeNull();

        await act(async () => {
          fireEvent.click(button(container, "Download required") as HTMLElement);
        });

        // Steam's own `Disabled` grey is the whole look of a button another one's work greys.
        expect(button(container, "Delete downloads")?.disabled).toBe(true);
        expect(coloured(button(container, "Delete downloads"))).toBeNull();
        expect(rowDelete()?.disabled).toBe(true);
        expect(coloured(rowDelete())).toBeNull();
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
      });

      it("puts the pane back again once Steam's own scroll has run", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        const container = await open(firmwarePlatform({ files: [required("a.bin", 1), required("b.bin", 2)] }));
        const pressed = button(container, "Download required") as HTMLElement;
        let pane = pressed.parentElement;
        while (pane && pane.style.overflow !== "auto") pane = pane.parentElement;
        if (!pane) throw new Error("no scrolling pane");
        // Steam scrolls the pane once more just after it was put back.
        let top = 80;
        let steamScrollsNext = false;
        Object.defineProperty(pane, "scrollTop", {
          configurable: true,
          get: () => top,
          set: (value: number) => {
            top = value;
            if (steamScrollsNext && value === 80) {
              steamScrollsNext = false;
              queueMicrotask(() => {
                top = 0;
              });
            }
          },
        });
        pressed.focus();

        await act(async () => {
          fireEvent.click(pressed);
        });
        steamScrollsNext = true;
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
        await settle();
        await settle();

        expect(steamScrollsNext).toBe(false);
        expect(pane.scrollTop).toBe(80);
      });

      it("leaves the pane alone where the reader walked out of the BIOS part meanwhile", async () => {
        let finish: (value: { success: true; message: string; downloaded: number; failed: [] }) => void = () => {};
        vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
          new Promise((resolve) => {
            finish = resolve;
          }),
        );
        const container = await open(firmwarePlatform({ files: [required("a.bin", 1), required("b.bin", 2)] }));
        const pressed = button(container, "Download required") as HTMLElement;
        let pane = pressed.parentElement;
        while (pane && pane.style.overflow !== "auto") pane = pane.parentElement;
        if (!pane) throw new Error("no scrolling pane");
        pane.scrollTop = 80;
        pressed.focus();

        await act(async () => {
          fireEvent.click(pressed);
        });
        button(container, "‹ Back")?.focus();
        pane.scrollTop = 0;
        await act(async () => {
          finish({ success: true, message: "Downloaded", downloaded: 1, failed: [] });
        });
        await flushAsync();
        await settle();
        await settle();

        expect(container.ownerDocument.activeElement?.textContent).toBe("‹ Back");
        expect(pane.scrollTop).toBe(0);
      });

      it("puts focus back on Delete downloads once its dialog closes", async () => {
        const container = await open(
          firmwarePlatform({
            files: [firmwareFile({ downloaded: true, satisfied: true, deletable_count: 1 })],
            deletable_count: 1,
          }),
        );
        await act(async () => {
          fireEvent.click(button(container, "Delete downloads") as HTMLElement);
        });
        // The dialog took the focus, and Steam does not hand it back.
        (container.ownerDocument.activeElement as HTMLElement | null)?.blur();
        await act(async () => {
          lastModalProps<{ onCancel?: () => void }>()?.onCancel?.();
        });
        await settle();

        expect(container.ownerDocument.activeElement).toBe(button(container, "Delete downloads"));
      });
    });

    it("deletes one BIOS file by name, says so only when it fails, and re-reads after a delete that could not finish", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "gc-pal-12.bin", downloaded: true, satisfied: true, deletable_count: 1 })],
          deletable_count: 1,
        }),
      ]);
      vi.mocked(backend.deleteBiosFile).mockResolvedValue({
        success: false,
        reason: "delete_incomplete",
        deleted_count: 0,
        message: "Could not delete gc-pal-12.bin: permission denied",
      });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const readsBefore = vi.mocked(backend.getPlatformFirmwareStatus).mock.calls.length;

        await act(async () => {
          fireEvent.click([...container.querySelectorAll("button")].find((b) => b.textContent === "Delete")!);
          await Promise.resolve();
        });
        await confirmLastModal();

        expect(vi.mocked(backend.deleteBiosFile)).toHaveBeenCalledWith("gba", "gba", "gc-pal-12.bin");
        expect(within(container).getByTestId("status-bios").textContent).toBe(
          "Could not delete gc-pal-12.bin: permission denied",
        );
        // A `delete_incomplete` is re-read like a success, and one that removed
        // nothing tells no game page.
        const since = vi
          .mocked(backend.getPlatformFirmwareStatus)
          .mock.calls.map(([slug]) => slug)
          .slice(readsBefore);
        expect(since).toEqual(["gba"]);
        expect(events).toHaveLength(0);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("shows a folder row no description, because its verdict is its meaning", async () => {
      // LRPS2 never reads a file name: what the row means is that the folder
      // holds something the core will boot, which the verdict mark and the image
      // lines already say. The corpus's one folder is described as
      // `'pcsx2/bios' folder`, and once the name comes out that leaves the bare
      // word "folder" — a second spelling of `declared_kind`.
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "bios",
              declared_path: "pcsx2/bios",
              declared_kind: "directory",
              description: "'pcsx2/bios' folder",
              on_server: false,
              satisfied: true,
              images: ["USA v02.00(…) Console"],
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("pcsx2/bios");
      expect(container.textContent).toContain("USA v02.00(…) Console");
      expect(container.textContent).not.toContain("folder");
    });

    it("offers a folder row no delete when we downloaded nothing into it", async () => {
      mockFirmware([
        firmwarePlatform({
          files: [
            firmwareFile({
              file_name: "bios",
              declared_path: "pcsx2/bios",
              declared_kind: "directory",
              on_server: false,
              satisfied: true,
              deletable_count: 0,
            }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect([...container.querySelectorAll("button")].some((b) => b.textContent.startsWith("Delete ("))).toBe(false);
    });

    it("keeps the spinner on the pane whose run it is", async () => {
      // `downloadPending` names the button and every pane reads the same state,
      // so without the run's slug the pane a reader walks to mid-download shows
      // a spinner belonging to a run it is not part of. That pane shows disabled
      // buttons and the line naming the busy platform instead.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64" })]);
      vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
        platforms: [
          { slug: "gba", fs_slug: "gba", name: "GBA", count: 9, reachable_count: 9 },
          { slug: "n64", fs_slug: "n64", name: "N64", count: 4, reachable_count: 4 },
        ],
      });
      let finish: (v: { success: true; message: string; downloaded: number }) => void = () => {};
      vi.mocked(backend.downloadRequiredFirmware).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });
      expect(container.querySelector('[data-testid="spinner"]')).toBeTruthy();

      await focusRow(container, "Nintendo 64");

      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
      expect(container.textContent).toContain("Working on Game Boy Advance");
      expect(buttonByText(container, "Download required for mGBA (1)")).toBeDisabled();

      await act(async () => {
        finish({ success: true, message: "", downloaded: 1 });
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
    });

    it("says Failed on the button that failed, then puts everything back", async () => {
      vi.useFakeTimers();
      try {
        vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
          success: false,
          reason: "server_unreachable",
          message: "RomM is unreachable",
        });
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await act(async () => {
          for (let i = 0; i < 10; i++) await Promise.resolve();
        });

        await act(async () => {
          fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
          for (let i = 0; i < 8; i++) await Promise.resolve();
        });

        // The pressed button says it, the others stay disabled, and the line
        // under the section carries the reason — "Failed" says that it did, not
        // why.
        expect(buttonByText(container, "Failed")).toBeTruthy();
        expect(buttonByText(container, "Download all")).toBeDisabled();
        expect(within(container).getByTestId("status-bios").textContent).toBe("RomM is unreachable");

        await act(async () => {
          await vi.advanceTimersByTimeAsync(2000);
        });

        expect(buttonByText(container, "Failed")).toBeUndefined();
        expect(buttonByText(container, "Download all")).not.toBeDisabled();
      } finally {
        vi.useRealTimers();
      }
    });

    it("spins the pressed download button and disables the others", async () => {
      // The notice under the row is gone; the button that was pressed IS the
      // progress, and nothing else on the pane can be pressed while it runs.
      let finish: (v: { success: true; message: string; downloaded: number }) => void = () => {};
      vi.mocked(backend.downloadPlatformFirmwareFile).mockReturnValue(
        new Promise((resolve) => {
          finish = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download")!);
        for (let i = 0; i < 4; i++) await Promise.resolve();
      });

      const rowButton = [...container.querySelectorAll("button")].find((b) =>
        b.querySelector('[data-testid="spinner"]'),
      );
      expect(rowButton).toBeTruthy();
      expect(buttonByText(container, "Download all")).toBeDisabled();
      expect(buttonByText(container, "Delete downloads (0)")).toBeDisabled();
      expect(within(container).queryByTestId("status-bios")).toBeNull();

      await act(async () => {
        finish({ success: true, message: "Downloaded gba_bios.bin", downloaded: 1 });
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
      // Everything comes back, and the success is said by the rows, not a line.
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
      expect(within(container).queryByTestId("status-bios")).toBeNull();
    });

    it("offers no Download for a folder declaration, absent or not", async () => {
      // The emulator LISTS that name, so there is no file to fetch into it —
      // what would satisfy the row is a BIOS image inside the folder, which is a
      // row of its own. Absent is the case a presence check would let through.
      mockFirmware([
        firmwarePlatform({
          files: [firmwareFile({ file_name: "bios", declared_kind: "directory", downloaded: false, satisfied: false })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("bios");
      // The row's own button is genuinely absent — there is nothing to fetch
      // into a folder. The bulk buttons are always rendered and disabled.
      expect(buttonByText(container, "Download")).toBeUndefined();
      expect(buttonByText(container, "Download all")).toBeDisabled();
    });

    it("withdraws every download while RomM is unreachable", async () => {
      mockFirmware([firmwarePlatform()], { serverOffline: true });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(buttonByText(container, "Download")).toBeUndefined();
      expect(buttonByText(container, "Download required for mGBA (1)")).toBeDisabled();
      expect(buttonByText(container, "Download all")).toBeDisabled();
    });

    it("fetches the required files and announces the change", async () => {
      vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 1 required firmware files",
        downloaded: 1,
      });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await act(async () => {
          fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
          for (let i = 0; i < 8; i++) await Promise.resolve();
        });

        expect(vi.mocked(backend.downloadRequiredFirmware)).toHaveBeenCalledWith("gba", "gba", null, null);
        expect(events.map((e) => e.detail.type)).toContain("bios");
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("re-reads the platform it downloaded for, and no other", async () => {
      // The files on disk changed, so this platform's rows are stale — and only
      // this platform's. Re-reading the whole library would pay a live reading
      // per platform for a change that touched one.
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, name: "Game Boy Advance", slug: "gba" }),
          platform({ id: 2, name: "Nintendo 64", slug: "n64" }),
        ],
      });
      mockFirmware([firmwarePlatform(), firmwarePlatform({ platform_slug: "n64" })]);
      vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 1 required firmware files",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      const readsBefore = vi.mocked(backend.getPlatformFirmwareStatus).mock.calls.map(([slug]) => slug);

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      const since = vi
        .mocked(backend.getPlatformFirmwareStatus)
        .mock.calls.map(([slug]) => slug)
        .slice(readsBefore.length);
      expect(since).toEqual(["gba"]);
    });

    it("downloads for the platform's current system, with no game named", async () => {
      vi.mocked(backend.downloadAllFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 0 firmware files",
        downloaded: 0,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download all")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(vi.mocked(backend.downloadAllFirmware)).toHaveBeenCalledWith("gba", "gba", null);
    });

    it("stays silent towards the game page when a run moved no file", async () => {
      vi.mocked(backend.downloadAllFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 0 firmware files",
        downloaded: 0,
      });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await act(async () => {
          fireEvent.click(buttonByText(container, "Download all")!);
          for (let i = 0; i < 8; i++) await Promise.resolve();
        });

        expect(events).toHaveLength(0);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("names the files a batch passed over, and keeps the button for a batch that fetched some", async () => {
      vi.mocked(backend.downloadRequiredFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 1 required firmware files (1 failed: gba_bios.bin)",
        downloaded: 1,
        failed: ["gba_bios.bin"],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(within(container).getByTestId("status-bios").textContent).toBe(
        "Downloaded 1 required firmware files (1 failed: gba_bios.bin)",
      );
      expect(buttonByText(container, "Failed")).toBeUndefined();
      expect(buttonByText(container, "Download required for mGBA (1)")).not.toBeDisabled();
    });

    it("says Failed on the button of a batch in which every file it tried failed", async () => {
      vi.useFakeTimers();
      try {
        vi.mocked(backend.downloadAllFirmware).mockResolvedValue({
          success: true,
          message: "Downloaded 0 firmware files (1 failed: gba_bios.bin)",
          downloaded: 0,
          failed: ["gba_bios.bin"],
        });
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await act(async () => {
          for (let i = 0; i < 10; i++) await Promise.resolve();
        });

        await act(async () => {
          fireEvent.click(buttonByText(container, "Download all")!);
          for (let i = 0; i < 8; i++) await Promise.resolve();
        });

        expect(buttonByText(container, "Failed")).toBeTruthy();
        expect(within(container).getByTestId("status-bios").textContent).toBe(
          "Downloaded 0 firmware files (1 failed: gba_bios.bin)",
        );

        await act(async () => {
          await vi.advanceTimersByTimeAsync(2000);
        });

        expect(buttonByText(container, "Failed")).toBeUndefined();
        expect(buttonByText(container, "Download all")).not.toBeDisabled();
      } finally {
        vi.useRealTimers();
      }
    });

    it("surfaces a download that threw", async () => {
      vi.mocked(backend.downloadRequiredFirmware).mockRejectedValue(new Error("io"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download required for mGBA (1)")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(within(container).getByTestId("status-bios").textContent).toContain("Download failed");
    });

    it("offers no delete when no download record is still on disk", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(buttonByText(container, "Delete downloads (0)")).toBeDisabled();
    });

    it("confirms before deleting, then deletes and announces the change", async () => {
      mockFirmware([firmwarePlatform({ deletable_count: 2 })]);
      vi.mocked(backend.deletePlatformBios).mockResolvedValue({
        success: true,
        deleted_count: 2,
        message: "Deleted 2 BIOS files",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Delete downloads (2)")!);
        await Promise.resolve();
      });
      expect(vi.mocked(backend.deletePlatformBios)).not.toHaveBeenCalled();
      expect(lastModalProps<{ strTitle?: string }>()?.strTitle).toBe(
        "Delete Tender's BIOS downloads for Game Boy Advance?",
      );

      await confirmLastModal();
      expect(vi.mocked(backend.deletePlatformBios)).toHaveBeenCalledWith("gba", "gba");
      expect(within(container).getByTestId("status-bios").textContent).toBe("Deleted 2 BIOS files");
    });

    it("re-reads the platform after a delete that removed only part, and announces what went", async () => {
      mockFirmware([firmwarePlatform({ deletable_count: 2 })]);
      vi.mocked(backend.deletePlatformBios).mockResolvedValue({
        success: false,
        reason: "delete_incomplete",
        deleted_count: 1,
        message: "Deleted 1 file(s), 1 error(s)",
      });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        const readsBefore = vi.mocked(backend.getPlatformFirmwareStatus).mock.calls.length;

        await act(async () => {
          fireEvent.click(buttonByText(container, "Delete downloads (2)")!);
          await Promise.resolve();
        });
        await confirmLastModal();

        expect(within(container).getByTestId("status-bios").textContent).toBe("Deleted 1 file(s), 1 error(s)");
        const since = vi
          .mocked(backend.getPlatformFirmwareStatus)
          .mock.calls.map(([slug]) => slug)
          .slice(readsBefore);
        expect(since).toEqual(["gba"]);
        expect(events.map((e) => e.detail)).toEqual([{ type: "bios", platform_slug: "gba", platform_fs_slug: "gba" }]);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("surfaces a BIOS delete that threw", async () => {
      mockFirmware([firmwarePlatform({ deletable_count: 2 })]);
      vi.mocked(backend.deletePlatformBios).mockRejectedValue(new Error("io"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Delete downloads (2)")!);
        await Promise.resolve();
      });
      await confirmLastModal();

      expect(within(container).getByTestId("status-bios").textContent).toContain("Failed to delete BIOS files");
    });

    it("announces nothing when the BIOS delete refuses", async () => {
      // The event fans out to every open game page and each match pays a live
      // get_bios_status for it, so a delete that moved no file must stay
      // silent rather than send one nothing can act on.
      mockFirmware([firmwarePlatform({ deletable_count: 2 })]);
      vi.mocked(backend.deletePlatformBios).mockResolvedValue({
        success: false,
        reason: "blocked_by_update",
        message: "Tender is installing an update and will restart in a moment.",
      });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await act(async () => {
          fireEvent.click(buttonByText(container, "Delete downloads (2)")!);
          await Promise.resolve();
        });
        await confirmLastModal();

        expect(within(container).getByTestId("status-bios").textContent).toBe(
          "Tender is installing an update and will restart in a moment.",
        );
        expect(events).toHaveLength(0);
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("says why nothing could be established, and keeps every download its library can serve", async () => {
      // The two questions are independent and neither answers the other: what
      // the RESOLVER could establish is the emulator's demand, what is FETCHABLE
      // is what the RomM library holds. Reading the first as a gate on the
      // second took the buttons off PS2, GameCube and PSP the moment a BIOS
      // answer was scoped to the emulator that actually launches — those launch
      // standalone emulators the resolver holds no card for, so the verdict is
      // withheld over a library that still holds their files.
      mockFirmware([
        firmwarePlatform({
          active_core_label: null,
          bios_level: "unknown",
          required_withheld: 0,
          required_count: 0,
          emulator_read: false,
          files: [firmwareFile({ wanted: "unknown", required_by_active: false })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Requirement unknown");
      // The machine fact, then what the reader can do about it — and no claim
      // that Tender is the limitation, which it is not: an emulator that
      // declares firmware for this platform makes the pane answer by itself.
      // With no pick to name (no `active_core_label`, no entry)
      // the sentence names the role, and claims nothing about the other
      // emulators installed.
      expect(container.textContent).toContain("Nothing could be established about what the launching emulator needs");
      expect(container.textContent).toContain("You can still put BIOS files in your BIOS folder by hand");
      expect(container.textContent).not.toContain("not supported for this system yet");
      // The affordance, on both surfaces it has: the row's own button and the
      // bulk one under the table.
      expect(buttonByText(container, "Download")).toBeTruthy();
      expect(buttonByText(container, "Download all")).not.toBeDisabled();
      // No emulator could be asked, so there is no requirement to fetch and no
      // "Download required" at all.
      expect(
        [...container.querySelectorAll("button")].filter((b) => b.textContent.startsWith("Download required")),
      ).toEqual([]);
    });

    it("names the emulator the platform launches with, where the pick has a name", async () => {
      // The decline is about ONE emulator — the one this platform launches with
      // — and every other installed emulator may have answered. Naming it is
      // what keeps the sentence from claiming the wider gap, and the name comes
      // off the firmware payload's own `active_core_label`, the label half of
      // the pick the verdict beside it was scoped to.
      mockFirmware([
        firmwarePlatform({
          bios_level: "unknown",
          required_withheld: 0,
          required_count: 0,
          active_core_label: "PCSX2",
          emulator_read: false,
          files: [firmwareFile({ wanted: "unknown", required_by_active: false })],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Requirement unknown");
      expect(container.textContent).toContain("Nothing could be established about what PCSX2 needs");
      expect(container.textContent).not.toContain("the launching emulator");
      // The route out of the state is unchanged: this says nothing about what
      // the library can still serve.
      expect(container.textContent).toContain("You can still put BIOS files in your BIOS folder by hand");
      expect(buttonByText(container, "Download all")).not.toBeDisabled();
    });

    it("fetches the row it offered, on a platform nothing could be established for", async () => {
      // Rendered is not the same as pressable. The row's button and the bulk
      // ones read one fetchable set, so this asserts the press reaches the
      // backend naming the row — not merely that a button was drawn.
      mockFirmware([
        firmwarePlatform({
          bios_level: "unknown",
          required_withheld: 0,
          required_count: 0,
          files: [firmwareFile({ wanted: "unknown", required_by_active: false })],
        }),
      ]);
      vi.mocked(backend.downloadPlatformFirmwareFile).mockResolvedValue({
        success: true,
        message: "Downloaded gba_bios.bin",
        downloaded: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(vi.mocked(backend.downloadPlatformFirmwareFile)).toHaveBeenCalledWith(
        "gba",
        "gba",
        "gba_bios.bin",
        null,
        null,
      );
    });

    it("says the console does not start without an image where the counts would say nothing is required", async () => {
      // The PlayStation state under SwanStation: every image that core declares
      // is `optional`, so the counts alone answer that the core requires none of
      // them, over a console that will not boot. The resolver's verdict is red,
      // and the sentence says why over the images the emulator knows
      // — no ratio, here or in the list's own words.
      mockFirmware([
        firmwarePlatform({
          bios_level: "missing",
          required_count: 0,
          required_downloaded: 0,
          required_withheld: 0,
          console_needs_image: true,
          server_count: 3,
          files: [
            firmwareFile({ wanted: "optional", required_by_active: false, used_by_active: true, satisfied: false }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Needs a BIOS image");
      const sentence =
        "Game Boy Advance does not start without a BIOS image, and the one image mGBA knows is not in place";
      expect(container.textContent).toContain(sentence);
      expect(container.textContent).not.toContain("marks none of its BIOS files as required");
      const row = [...container.querySelectorAll<HTMLElement>("[title]")].find((el) =>
        el.textContent.includes("Game Boy Advance"),
      );
      // The same string the pane is asserted to show above, and deliberately
      // written out twice: the row and the pane stating one sentence is what
      // keeps them from saying two things, and reading one off the other would
      // be green with the two disagreeing.
      expect(row?.title).toBe(sentence);
      // The rows were answered, so what the library still holds stays fetchable.
      expect(buttonByText(container, "Download all")).not.toBeDisabled();
    });

    it("names the emulator whose images are not in place, where the pick has a name", async () => {
      mockFirmware([
        firmwarePlatform({
          bios_level: "missing",
          required_count: 0,
          required_downloaded: 0,
          required_withheld: 0,
          console_needs_image: true,
          server_count: 3,
          active_core_label: "SwanStation",
          files: [
            firmwareFile({ wanted: "optional", required_by_active: false, used_by_active: true, satisfied: false }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain(
        "Game Boy Advance does not start without a BIOS image, and the one image SwanStation knows is not in place",
      );
      expect(container.textContent).not.toContain("The launching emulator");
    });

    it("says the console needs an image only under a red verdict", async () => {
      // Under a verdict nothing established, the console's need is no reason the
      // reader can act on yet; the sentence that stands is the decline.
      mockFirmware([
        firmwarePlatform({
          bios_level: "unknown",
          required_count: 0,
          required_downloaded: 0,
          required_withheld: 0,
          console_needs_image: true,
          server_count: 3,
          files: [
            firmwareFile({ wanted: "optional", required_by_active: false, used_by_active: true, satisfied: false }),
          ],
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).not.toContain("Needs a BIOS image");
      expect(container.textContent).not.toContain("does not start without a BIOS image");
      expect(buttonByText(container, "Download all")).not.toBeDisabled();
    });

    it("keeps the downloads where the verdict is open over an emulator that was read", async () => {
      // A verdict the resolver left open is a declined VERDICT, not an unanswered
      // platform: the by-hand route is for an emulator nobody read, and the
      // downloads stay because they never read the verdict.
      mockFirmware([
        firmwarePlatform({
          bios_level: "unknown",
          required_count: 0,
          required_downloaded: 0,
          required_withheld: 0,
          emulator_read: true,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).not.toContain("You can still put BIOS files in your BIOS folder by hand");
      expect(buttonByText(container, "Download all")).not.toBeDisabled();
    });

    it("names the unjudged row, not the console, when both ignorances hold at once", async () => {
      // Reachable, and it is the LRPS2 shape: a console that needs an image
      // whose required folder row the read could not judge. The two are not gaps
      // over two different file sets — a `required_by_active` row always carries
      // the active core, so it is always one of the rows the console's
      // disjunction is read over — and the row is the only half of the pair that
      // can name a file. So the page names the row and points at the file list,
      // rather than restating the same list one altitude up with nothing to look
      // at.
      mockFirmware([
        firmwarePlatform({
          bios_level: "unknown",
          required_count: 1,
          required_downloaded: 0,
          required_withheld: 1,
        }),
      ]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("One file mGBA opens by name could not be checked");
      expect(container.textContent).not.toContain("Whether the BIOS image");
      // Both sentences carry the same short form, so it alone cannot say which
      // one the pane chose — assert the sentence, and that the downloads the
      // unsettled case keeps are still here.
      expect(container.textContent).toContain("Readiness unknown");
      expect(buttonByText(container, "Download all")).not.toBeDisabled();
    });

    it("keeps the downloads when only the readiness verdict is withheld", async () => {
      mockFirmware([firmwarePlatform({ bios_level: "unknown", required_withheld: 1 })]);
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(container.textContent).toContain("Readiness unknown");
      expect(container.textContent).toContain("One file mGBA opens by name could not be checked");
      expect(buttonByText(container, "Download required for mGBA (1)")).toBeTruthy();
    });
  });

  // ------------------------------------------------------------------
  // Bringing a platform's BIOS links up to date
  // ------------------------------------------------------------------
  describe("bringing BIOS links up to date", () => {
    const linked = (overrides: Partial<BiosLinkResult> = {}): BiosLinkResult => ({
      success: true,
      placed: 0,
      left_in_place: 0,
      removed: 0,
      link_failures: [],
      ...overrides,
    });

    const reads = (slug: string) =>
      vi.mocked(backend.getPlatformFirmwareStatus).mock.calls.filter(([asked]) => asked === slug).length;

    it("asks once the pane has its answer, and reads the platform again where that placed a link", async () => {
      vi.mocked(backend.updateBiosLinks).mockResolvedValue(linked({ placed: 1 }));
      render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await flushAsync();

      expect(vi.mocked(backend.updateBiosLinks)).toHaveBeenCalledExactlyOnceWith("gba", "gba", null);
      expect(reads("gba")).toBe(2);
    });

    it("downloads nothing, and reads nothing again where no link changed", async () => {
      vi.mocked(backend.updateBiosLinks).mockResolvedValue(linked());
      render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await flushAsync();

      expect(vi.mocked(backend.updateBiosLinks)).toHaveBeenCalledOnce();
      expect(reads("gba")).toBe(1);
      expect(vi.mocked(backend.downloadAllFirmware)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.downloadRequiredFirmware)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.downloadPlatformFirmwareFile)).not.toHaveBeenCalled();
    });

    it("says in the status line what was left in place, and raises no toast", async () => {
      vi.mocked(backend.updateBiosLinks).mockResolvedValue(linked({ placed: 3, left_in_place: 1 }));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await flushAsync();

      expect(within(container).getByTestId("status-bios").textContent).toBe(
        "3 placed, 1 left in place: another file lies there",
      );
      expect(vi.mocked(toaster.toast)).not.toHaveBeenCalled();
    });

    it("brings the links up to date again once the emulator is switched", async () => {
      vi.mocked(backend.updateBiosLinks).mockResolvedValue(linked());
      vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(coreButton(container)!);
        await Promise.resolve();
      });
      await pickFromCoreMenu("VBA Next");
      await flushAsync();
      await flushAsync();

      expect(vi.mocked(backend.updateBiosLinks).mock.calls).toEqual([
        ["gba", "gba", null],
        ["gba", "gba", null],
      ]);
      const [switched] = vi.mocked(backend.setSystemCore).mock.invocationCallOrder;
      const [, afterSwitch] = vi.mocked(backend.updateBiosLinks).mock.invocationCallOrder;
      expect(afterSwitch).toBeGreaterThan(switched ?? Infinity);
      expect(vi.mocked(backend.downloadAllFirmware)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.downloadRequiredFirmware)).not.toHaveBeenCalled();
    });
  });

  // ------------------------------------------------------------------
  // What a delete left and a download moved aside, in the status line
  // ------------------------------------------------------------------
  describe("what a delete left and a download moved aside", () => {
    const KEPT =
      "Left a link in /r/bios: RetroDECK's settings could not be read. Tender removes it once they can be read.";

    beforeEach(() => {
      vi.mocked(backend.updateBiosLinks).mockResolvedValue({
        success: true,
        placed: 0,
        left_in_place: 0,
        removed: 0,
        link_failures: [],
      });
    });

    it("says under the platform's delete which folder kept a link", async () => {
      mockFirmware([firmwarePlatform({ deletable_count: 1 })]);
      vi.mocked(backend.deletePlatformBios).mockResolvedValue({
        success: true,
        deleted_count: 1,
        message: "Deleted 1 BIOS file(s)",
        kept: [{ kind: "link", place: "/r/bios/gba_bios.bin", folder: "/r/bios", source: "retrodeck" }],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Delete downloads (1)")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(within(container).getByTestId("status-bios").textContent).toBe(`Deleted 1 BIOS file(s)\n${KEPT}`);
    });

    it("says after a batch with a failure what it left in place too", async () => {
      vi.mocked(backend.downloadAllFirmware).mockResolvedValue({
        success: true,
        message: "Downloaded 1 firmware files (1 failed: b.bin)",
        downloaded: 1,
        failed: ["b.bin"],
        placed: 2,
        left_in_place: 1,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download all")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(within(container).getByTestId("status-bios").textContent).toBe(
        "Downloaded 1 firmware files (1 failed: b.bin)\n2 placed, 1 left in place: another file lies there",
      );
    });

    it("says after a download which file it moved aside", async () => {
      vi.mocked(backend.downloadPlatformFirmwareFile).mockResolvedValue({
        success: true,
        message: "Downloaded gba_bios.bin",
        downloaded: 1,
        backups: ["/d/backups/bios/2026-10-21_20-00-00/t/bios/gba/gba_bios.bin"],
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Download")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });

      expect(within(container).getByTestId("status-bios").textContent).toBe(
        "A different gba_bios.bin was already in Tender's firmware store. It was moved to /d/backups/bios/2026-10-21_20-00-00/t/bios/gba/gba_bios.bin.",
      );
    });
  });

  describe("the library rows' identification", () => {
    const libraryRow = (name: string, md5: string) =>
      firmwareFile({
        file_name: name,
        local_path: `/r/bios/${name}`,
        declared_by: null,
        wanted: "not_needed",
        library: {
          firmware_id: 1,
          file_name: name,
          platform_slug: "gba",
          matched: "name",
          md5,
          size: 16384,
          no_checksum: false,
        },
      });
    const rowNamed = (container: HTMLElement, name: string) =>
      [...container.querySelectorAll<HTMLElement>('[data-testid="bios-file-row"]')].find((row) =>
        row.textContent.includes(name),
      );

    it("puts the throbber beside Checking… only on the row whose file is being asked about", async () => {
      mockFirmware([
        firmwarePlatform({ files: [libraryRow("one.bin", "1".repeat(32)), libraryRow("two.bin", "2".repeat(32))] }),
      ]);
      let answerFirst: (v: { success: true; known_as: string[] }) => void = () => {};
      vi.mocked(backend.identifyLibraryFirmware)
        .mockReturnValueOnce(
          new Promise((resolve) => {
            answerFirst = resolve;
          }),
        )
        .mockReturnValueOnce(new Promise(() => {}));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(throbberIn(lineWithText(rowNamed(container, "one.bin")!, "Checking…"))).not.toBeNull();
      expect(lineWithText(rowNamed(container, "two.bin")!, "Checking…")).not.toBeUndefined();
      expect(throbberIn(rowNamed(container, "two.bin"))).toBeNull();

      await act(async () => {
        answerFirst({ success: true, known_as: ["gba_bios.bin"] });
        for (let i = 0; i < 5; i++) await Promise.resolve();
      });

      expect(throbberIn(rowNamed(container, "one.bin"))).toBeNull();
      expect(throbberIn(lineWithText(rowNamed(container, "two.bin")!, "Checking…"))).not.toBeNull();
    });
  });

  describe("Replace… on a row", () => {
    const PLACE = "/r/bios/gba_bios.bin";
    const BACKUP = "/d/backups/bios/2026-10-22_10-00-00/r/bios/gba_bios.bin";

    beforeEach(() => {
      vi.mocked(backend.updateBiosLinks).mockResolvedValue({
        success: true,
        placed: 0,
        left_in_place: 0,
        removed: 0,
        link_failures: [],
      });
      vi.mocked(showModal).mockClear();
      mockFirmware([
        firmwarePlatform({
          backup_root: "/d/backups/bios",
          files: [
            firmwareFile({
              local_path: PLACE,
              downloaded: true,
              satisfied: false,
              link: "occupied",
              replace_offered: true,
              library: {
                firmware_id: 7,
                file_name: "gba_bios.bin",
                platform_slug: "gba",
                matched: "content",
                md5: "a860e8c0b6d573d191e4ec7db1b1e4f6",
                size: 16384,
                no_checksum: false,
              },
            }),
            // Another file lies here too, but no library copy is proven right.
            firmwareFile({
              file_name: "gb_bios.bin",
              local_path: "/r/bios/gb_bios.bin",
              downloaded: true,
              satisfied: false,
              link: "occupied",
              replace_offered: false,
            }),
          ],
        }),
      ]);
    });

    const rowsOf = (container: HTMLElement) =>
      [...container.querySelectorAll<HTMLElement>('[data-testid="disk-mark"]')].map(
        (mark) => mark.parentElement?.parentElement as HTMLElement,
      );
    const pressReplace = async (container: HTMLElement) => {
      await act(async () => {
        fireEvent.click(buttonByText(container, "Replace…")!);
        await Promise.resolve();
      });
    };

    it("is offered only on the row the backend offers it on", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      const offered = [...container.querySelectorAll("button")].filter((b) => b.textContent === "Replace…");
      expect(offered).toHaveLength(1);
      const row = rowsOf(container).find((r) => r.textContent.includes("Replace…"));
      expect(row?.textContent).toContain("gba_bios.bin");
      expect(row?.textContent).not.toContain("gb_bios.bin");
    });

    it("asks first, naming the place and where the old file goes, and Cancel replaces nothing", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await pressReplace(container);
      const props = lastModalProps<{ strTitle: string; strDescription: string; onCancel?: () => void }>();
      expect(props?.strTitle).toBe("Replace gba_bios.bin?");
      expect(props?.strDescription).toBe(
        `The file at ${PLACE} goes to /d/backups/bios, and Tender's copy is linked in its place.`,
      );
      expect(vi.mocked(backend.replaceBiosFile)).not.toHaveBeenCalled();

      await act(async () => {
        props?.onCancel?.();
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
      await flushAsync();
      expect(vi.mocked(backend.replaceBiosFile)).not.toHaveBeenCalled();
    });

    it("replaces the file at the row's place for its platform once confirmed, and says where the old one went", async () => {
      vi.mocked(backend.replaceBiosFile).mockResolvedValue({
        success: true,
        placed: 1,
        left_in_place: 0,
        removed: 0,
        link_failures: [],
        backup_path: BACKUP,
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await pressReplace(container);
      await confirmLastModal();
      await flushAsync();

      expect(vi.mocked(backend.replaceBiosFile)).toHaveBeenCalledWith("gba", "gba", PLACE, null);
      expect(container.textContent).toContain(`Replaced. The old file is in ${BACKUP}.`);
    });

    it("says a refusal in the status line", async () => {
      vi.mocked(backend.replaceBiosFile).mockResolvedValue({
        success: false,
        reason: "replace_failed",
        message: "Could not put Tender's copy in place; the old file is back.",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await pressReplace(container);
      await confirmLastModal();
      await flushAsync();

      expect(within(container).getByTestId("status-bios").textContent).toBe(
        "Failed to replace the file: Could not put Tender's copy in place; the old file is back.",
      );
      expect(container.textContent).not.toContain("Replaced. The old file is in");
    });

    it("says a failed call in the status line", async () => {
      vi.mocked(backend.replaceBiosFile).mockRejectedValue(new Error("connection lost"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await pressReplace(container);
      await confirmLastModal();
      await flushAsync();

      expect(within(container).getByTestId("status-bios").textContent).toBe(
        "Failed to replace the file: Error: connection lost",
      );
    });
  });

  // ------------------------------------------------------------------
  // Removing a platform's shortcuts and saves
  // ------------------------------------------------------------------
  describe("removing", () => {
    beforeEach(() => {
      vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
        success: true,
        app_ids: [11, 12],
        rom_ids: [1, 2],
        platform_name: "Game Boy Advance",
      });
      vi.mocked(backend.reportRemovalResults).mockResolvedValue({ success: true, message: "" });
      vi.mocked(removeShortcut).mockResolvedValue(undefined);
    });

    it("confirms, then removes the shortcuts, clears the collection and reports back", async () => {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      expect(vi.mocked(backend.removePlatformShortcuts)).not.toHaveBeenCalled();

      await confirmLastModal();
      await flushAsync();

      expect(vi.mocked(backend.removePlatformShortcuts)).toHaveBeenCalledWith("gba");
      expect(vi.mocked(removeShortcut)).toHaveBeenCalledTimes(2);
      expect(vi.mocked(clearPlatformCollection)).toHaveBeenCalledWith("Game Boy Advance", expect.any(AbortSignal));
      expect(vi.mocked(backend.reportRemovalResults)).toHaveBeenCalledWith([1, 2], null);
    });

    it("surfaces a shortcut removal that threw", async () => {
      vi.mocked(backend.removePlatformShortcuts).mockRejectedValue(new Error("net"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();

      expect(within(container).getByTestId("status-remove").textContent).toBe("Failed to remove shortcuts");
    });

    it("clears the collection under the name the backend answered with", async () => {
      // The backend knows the Steam collection's real name; the row's name is
      // RomM's and can differ, so it is only the fallback — which is why the two
      // names here are deliberately not the same string.
      vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
        success: true,
        app_ids: [11, 12],
        rom_ids: [1, 2],
        platform_name: "Nintendo - Game Boy Advance",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(vi.mocked(clearPlatformCollection)).toHaveBeenCalledWith(
        "Nintendo - Game Boy Advance",
        expect.any(AbortSignal),
      );
    });

    it("falls back to the row's name when the backend names no collection", async () => {
      vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
        success: true,
        app_ids: [11],
        rom_ids: [1],
        platform_name: "",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(vi.mocked(clearPlatformCollection)).toHaveBeenCalledWith("Game Boy Advance", expect.any(AbortSignal));
    });

    it("reports nothing back when the removal freed no rows and holds no lease", async () => {
      vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
        success: true,
        app_ids: [11],
        rom_ids: [],
        platform_name: "Game Boy Advance",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(vi.mocked(removeShortcut)).toHaveBeenCalledTimes(1);
      expect(vi.mocked(backend.reportRemovalResults)).not.toHaveBeenCalled();
      expect(within(container).getByTestId("status-remove").textContent).toBe("Removed 1 Game Boy Advance game");
    });

    it("keeps the removal progress on the platform it is removing", async () => {
      vi.mocked(backend.getPlatforms).mockResolvedValue({
        success: true,
        platforms: [
          platform({ id: 1, slug: "gba", name: "Game Boy Advance" }),
          platform({ id: 2, slug: "n64", name: "Nintendo 64" }),
        ],
      });
      // `removeShortcut` is synchronous, so the removals cannot be paused; the
      // collection clear that follows them can, and the progress line is still
      // up at that point — it is cleared in the continuation's `finally`.
      let releaseClear: () => void = () => {};
      vi.mocked(clearPlatformCollection).mockImplementation(
        () =>
          new Promise<void>((resolve) => {
            releaseClear = resolve;
          }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(container.textContent).toContain("Removing 2 of 2…");

      await focusRow(container, "Nintendo 64");
      expect(container.textContent).not.toContain("Removing 2 of 2…");

      await focusRow(container, "Game Boy Advance");
      expect(container.textContent).toContain("Removing 2 of 2…");

      await act(async () => {
        releaseClear();
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });
    });

    it("puts the removal's throbber on its status line until the count line appears, then on the count alone", async () => {
      let answerRemoval: (v: Awaited<ReturnType<typeof backend.removePlatformShortcuts>>) => void = () => {};
      vi.mocked(backend.removePlatformShortcuts).mockReturnValue(
        new Promise((resolve) => {
          answerRemoval = resolve;
        }),
      );
      let releaseClear: () => void = () => {};
      vi.mocked(clearPlatformCollection).mockImplementation(
        () =>
          new Promise<void>((resolve) => {
            releaseClear = resolve;
          }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      // Before the first shortcut is removed there is no count line yet.
      const before = within(container).getByTestId("status-remove");
      expect(before.textContent).toBe("Removing Game Boy Advance shortcuts…");
      expect(throbberIn(before)).not.toBeNull();
      expect(container.querySelectorAll('[data-testid="spinner"]')).toHaveLength(1);

      await act(async () => {
        answerRemoval({ success: true, app_ids: [11, 12], rom_ids: [1, 2], platform_name: "Game Boy Advance" });
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });

      expect(throbberIn(within(container).getByTestId("status-remove"))).toBeNull();
      expect(throbberIn(lineWithText(container, "Removing 2 of 2…"))).not.toBeNull();
      expect(container.querySelectorAll('[data-testid="spinner"]')).toHaveLength(1);

      await act(async () => {
        releaseClear();
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });
      const done = within(container).getByTestId("status-remove");
      expect(done.textContent).toMatch(/^Removed /);
      expect(throbberIn(done)).toBeNull();
      expect(lineWithText(container, "Removing 2 of 2…")).toBeUndefined();
    });

    it("keeps the removal's throbber on its status line for the whole run when there is no shortcut to count", async () => {
      vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
        success: true,
        app_ids: [],
        rom_ids: [1],
        platform_name: "Game Boy Advance",
      });
      let releaseClear: () => void = () => {};
      vi.mocked(clearPlatformCollection).mockImplementation(
        () =>
          new Promise<void>((resolve) => {
            releaseClear = resolve;
          }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(container.textContent).not.toMatch(/Removing \d+ of \d+…/);
      expect(throbberIn(within(container).getByTestId("status-remove"))).not.toBeNull();
      expect(container.querySelectorAll('[data-testid="spinner"]')).toHaveLength(1);

      await act(async () => {
        releaseClear();
        for (let i = 0; i < 10; i++) await Promise.resolve();
      });
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
    });

    it("surfaces the sync_active refusal and removes nothing", async () => {
      vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
        success: false,
        reason: "sync_active",
        message: "A library sync is in progress — wait for it to finish or cancel it first.",
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Remove 9 shortcuts")!);
        await Promise.resolve();
      });
      await confirmLastModal();

      expect(within(container).getByTestId("status-remove").textContent).toContain("A library sync is in progress");
      expect(vi.mocked(removeShortcut)).not.toHaveBeenCalled();
      expect(vi.mocked(clearPlatformCollection)).not.toHaveBeenCalled();
    });

    it("disables the shortcut removal with its reason while a sync runs", async () => {
      act(() => {
        setSyncProgress({ running: true, stage: "applying", current: 1, total: 5, message: "", runId: "run-1" });
      });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      expect(buttonByText(container, "Remove 9 shortcuts")).toBeDisabled();
      // The sentence names the one button it is about: only the shortcut
      // removal's use case names the sync rule, so an unscoped line would claim
      // a restriction the backend does not impose on the delete beside it.
      expect(container.textContent).toContain("Removing shortcuts: Unavailable while a library sync is running.");
      expect(buttonByText(container, "Delete 3 save files")).not.toBeDisabled();
    });

    it("confirms before deleting saves, then deletes them and tells the save surfaces", async () => {
      vi.mocked(backend.deletePlatformSaves).mockResolvedValue({
        success: true,
        deleted_count: 3,
        message: "Deleted 3 save files",
      });
      const events: CustomEvent[] = [];
      const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
      globalThis.addEventListener("romm_data_changed", listener);
      try {
        const { container } = render(<LibraryPage onBack={vi.fn()} />);
        await flushAsync();
        await act(async () => {
          fireEvent.click(buttonByText(container, "Delete 3 save files")!);
          await Promise.resolve();
        });
        expect(vi.mocked(backend.deletePlatformSaves)).not.toHaveBeenCalled();
        expect(lastModalProps<{ strTitle?: string }>()?.strTitle).toBe("Delete all save files for Game Boy Advance?");

        await confirmLastModal();
        expect(vi.mocked(backend.deletePlatformSaves)).toHaveBeenCalledWith("gba");
        expect(within(container).getByTestId("status-remove").textContent).toBe("Deleted 3 save files");
        expect(events.map((e) => e.detail.type)).toContain("save_sync");
      } finally {
        globalThis.removeEventListener("romm_data_changed", listener);
      }
    });

    it("re-reads the saves count after deleting, so the button stops offering them", async () => {
      vi.mocked(backend.deletePlatformSaves).mockResolvedValue({
        success: true,
        deleted_count: 3,
        message: "Deleted 3 save files",
      });
      vi.mocked(backend.countPlatformSaves).mockResolvedValueOnce({ count: 3 }).mockResolvedValue({ count: 0 });
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();

      await act(async () => {
        fireEvent.click(buttonByText(container, "Delete 3 save files")!);
        await Promise.resolve();
      });
      await confirmLastModal();
      await flushAsync();

      expect(buttonByText(container, "Delete 0 save files")).toBeDisabled();
    });

    it("puts the throbber beside the delete's status line while it runs, and none beside its result", async () => {
      let answer: (v: { success: boolean; deleted_count: number; message: string }) => void = () => {};
      vi.mocked(backend.deletePlatformSaves).mockReturnValue(
        new Promise((resolve) => {
          answer = resolve;
        }),
      );
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Delete 3 save files")!);
        await Promise.resolve();
      });
      await confirmLastModal();

      const waiting = within(container).getByTestId("status-remove");
      expect(waiting.textContent).toBe("Deleting Game Boy Advance saves…");
      expect(throbberIn(waiting)).not.toBeNull();

      await act(async () => {
        answer({ success: true, deleted_count: 3, message: "Deleted 3 save files" });
        for (let i = 0; i < 5; i++) await Promise.resolve();
      });
      const done = within(container).getByTestId("status-remove");
      expect(done.textContent).toBe("Deleted 3 save files");
      expect(throbberIn(done)).toBeNull();
    });

    it("surfaces a save deletion that threw", async () => {
      vi.mocked(backend.deletePlatformSaves).mockRejectedValue(new Error("io"));
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonByText(container, "Delete 3 save files")!);
        await Promise.resolve();
      });
      await confirmLastModal();

      expect(within(container).getByTestId("status-remove").textContent).toBe("Failed to delete saves");
    });
  });
});

// Two RomM platforms that share a slug: each is a row of its own, named as its
// Steam collection is, and every choice and action of a row is that platform's
// alone (#2452 D1, D2, D11).
describe("Library › Platforms › two platforms sharing a slug", () => {
  const SNES = platform({ id: 1, name: "Super Nintendo", slug: "snes", fs_slug: "snes" });
  const HACKS = platform({ id: 2, name: "Super Nintendo (snes-hacks)", slug: "snes", fs_slug: "snes-hacks" });

  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(backend.getPlatforms).mockResolvedValue({ success: true, platforms: [SNES, HACKS] });
    mockFirmware([]);
    vi.mocked(backend.getRegistryPlatforms).mockResolvedValue({
      platforms: [
        { slug: "snes", fs_slug: "snes", name: "Super Nintendo", count: 2, reachable_count: 2 },
        { slug: "snes", fs_slug: "snes-hacks", name: "Super Nintendo (snes-hacks)", count: 3, reachable_count: 3 },
      ],
    });
    vi.mocked(backend.getSystemCoreInfo).mockResolvedValue(coreInfo());
    vi.mocked(backend.setSystemCore).mockResolvedValue({ success: true });
    vi.mocked(backend.countPlatformSaves).mockResolvedValue({ count: 0 });
    vi.mocked(backend.getCollections).mockResolvedValue({ success: true, collections: [] });
    vi.mocked(backend.debugLog).mockResolvedValue(undefined);
    vi.mocked(backend.updateBiosLinks).mockResolvedValue({ success: true, placed: 0, removed: 0 } as BiosLinkResult);
    vi.mocked(backend.removePlatformShortcuts).mockResolvedValue({
      success: true,
      app_ids: [21, 22, 23],
      rom_ids: [21, 22, 23],
      platform_name: "Super Nintendo (snes-hacks)",
    });
    vi.mocked(backend.reportRemovalResults).mockResolvedValue({ success: true, message: "" });
    vi.mocked(removeShortcut).mockResolvedValue(undefined);
    vi.mocked(clearPlatformCollection).mockResolvedValue(undefined);
  });

  async function openTheCoreMenu(container: HTMLElement): Promise<void> {
    await act(async () => {
      fireEvent.click(coreButton(container)!);
      await Promise.resolve();
    });
  }

  it("shows each platform as a row of its own, under its own name", async () => {
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();

    expect(rowToggle(container, "Super Nintendo (snes-hacks)")).toBeTruthy();
    const rows = [...container.querySelectorAll<HTMLElement>('[data-testid="focusable"]')].filter(
      (el) =>
        el.textContent.includes("Super Nintendo") && el.querySelectorAll('[data-testid="toggle-input"]').length === 1,
    );
    expect(rows).toHaveLength(2);
  });

  it("reads and stores a pick for the row's own platform, so the other row keeps its own", async () => {
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();
    await focusRow(container, "Super Nintendo (snes-hacks)");

    await openTheCoreMenu(container);
    await pickFromCoreMenu("VBA Next");

    expect(vi.mocked(backend.getSystemCoreInfo)).toHaveBeenCalledWith("snes", "snes-hacks");
    expect(vi.mocked(backend.setSystemCore)).toHaveBeenCalledWith("snes", "snes-hacks", "VBA Next");
    expect(vi.mocked(backend.setSystemCore)).not.toHaveBeenCalledWith("snes", "snes", expect.anything());
  });

  it("tells the game pages which platform's pick changed", async () => {
    const events: CustomEvent[] = [];
    const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
    globalThis.addEventListener("romm_data_changed", listener);
    try {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await focusRow(container, "Super Nintendo (snes-hacks)");
      await openTheCoreMenu(container);
      await pickFromCoreMenu("VBA Next");
      await flushAsync();

      const changed = events.filter((e) => e.detail.type === "core_changed").map((e) => e.detail);
      expect(changed).toEqual([{ type: "core_changed", platform_fs_slug: "snes-hacks" }]);
    } finally {
      globalThis.removeEventListener("romm_data_changed", listener);
    }
  });

  it("removes one row's shortcuts by its platform and leaves the other row's count", async () => {
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();
    await focusRow(container, "Super Nintendo (snes-hacks)");

    await act(async () => {
      fireEvent.click(buttonByText(container, "Remove 3 shortcuts")!);
      await Promise.resolve();
    });
    await confirmLastModal();
    await flushAsync();

    expect(vi.mocked(backend.removePlatformShortcuts)).toHaveBeenCalledWith("snes-hacks");
    await focusRow(container, "Super Nintendo");
    expect(buttonByText(container, "Remove 2 shortcuts")).toBeTruthy();
  });

  it("counts one row's saves by its platform", async () => {
    vi.mocked(backend.countPlatformSaves).mockResolvedValue({ count: 4 });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();
    await focusRow(container, "Super Nintendo (snes-hacks)");

    expect(vi.mocked(backend.countPlatformSaves)).toHaveBeenCalledWith("snes-hacks");
  });

  /** Each row's own BIOS answer, by the folder it was asked for. */
  function answerByFolder(): void {
    vi.mocked(backend.getPlatformFirmwareStatus).mockImplementation(async (slug: string, folder: string) => ({
      success: true,
      platform: firmwarePlatform({
        platform_slug: slug,
        files: [firmwareFile({ file_name: `${folder}_bios.bin`, local_path: `/bios/${folder}_bios.bin` })],
      }),
    }));
  }

  it("deletes one row's saves by its platform alone", async () => {
    vi.mocked(backend.countPlatformSaves).mockResolvedValue({ count: 4 });
    vi.mocked(backend.deletePlatformSaves).mockResolvedValue({
      success: true,
      deleted_count: 4,
      message: "Deleted 4 save files",
    });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();
    await focusRow(container, "Super Nintendo (snes-hacks)");

    await act(async () => {
      fireEvent.click(buttonByText(container, "Delete 4 save files")!);
      await Promise.resolve();
    });
    await confirmLastModal();
    await flushAsync();

    expect(vi.mocked(backend.deletePlatformSaves).mock.calls).toEqual([["snes-hacks"]]);
  });

  it("keeps each row's own sync toggle", async () => {
    vi.mocked(backend.savePlatformSync).mockResolvedValue({ success: true, message: "" });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();

    await press(rowToggle(container, "Super Nintendo (snes-hacks)"));

    expect(vi.mocked(backend.savePlatformSync)).toHaveBeenCalledWith("snes-hacks", false);
    expect(rowToggle(container, "Super Nintendo (snes-hacks)").checked).toBe(false);
    expect(rowToggle(container, "Super Nintendo").checked).toBe(true);
  });

  it("asks each row's BIOS answer for its own platform and shows it on that row alone", async () => {
    answerByFolder();
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();

    expect(vi.mocked(backend.getPlatformFirmwareStatus)).toHaveBeenCalledWith("snes", "snes");
    expect(vi.mocked(backend.getPlatformFirmwareStatus)).toHaveBeenCalledWith("snes", "snes-hacks");
    await focusRow(container, "Super Nintendo (snes-hacks)");
    expect(container.textContent).toContain("snes-hacks_bios.bin");
    expect(container.textContent).not.toContain("snes_bios.bin");
    expect(vi.mocked(backend.updateBiosLinks)).toHaveBeenCalledWith("snes", "snes-hacks", null);
  });

  /** Every row's BIOS answer, with one file of its own on disk that Tender can delete. */
  function oneDeletableFileEach(): void {
    vi.mocked(backend.getPlatformFirmwareStatus).mockImplementation(async (slug: string, folder: string) => ({
      success: true,
      platform: firmwarePlatform({
        platform_slug: slug,
        deletable_count: 1,
        files: [
          firmwareFile({
            file_name: `${folder}_bios.bin`,
            local_path: `/bios/${folder}_bios.bin`,
            downloaded: true,
            satisfied: true,
            deletable_count: 1,
          }),
        ],
      }),
    }));
  }

  it("deletes one row's BIOS downloads by its own platform", async () => {
    oneDeletableFileEach();
    vi.mocked(backend.deletePlatformBios).mockResolvedValue({ success: true, deleted_count: 1, message: "Deleted" });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();
    await focusRow(container, "Super Nintendo (snes-hacks)");

    await act(async () => {
      fireEvent.click(buttonByText(container, "Delete downloads (1)")!);
      await Promise.resolve();
    });
    await confirmLastModal();
    await flushAsync();

    expect(vi.mocked(backend.deletePlatformBios).mock.calls).toEqual([["snes", "snes-hacks"]]);
  });

  it("deletes one file of a row by its own platform", async () => {
    oneDeletableFileEach();
    vi.mocked(backend.deleteBiosFile).mockResolvedValue({ success: true, deleted_count: 1, message: "Deleted" });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();
    await focusRow(container, "Super Nintendo (snes-hacks)");

    const rowDelete = [...container.querySelectorAll<HTMLElement>('[data-testid="disk-mark"]')]
      .map((mark) => mark.parentElement?.parentElement as HTMLElement)
      .find((grid) => grid.firstElementChild?.getAttribute("title") === "snes-hacks_bios.bin")
      ?.querySelector("button") as HTMLButtonElement;
    await act(async () => {
      fireEvent.click(rowDelete);
    });
    await confirmLastModal();
    await flushAsync();

    expect(vi.mocked(backend.deleteBiosFile).mock.calls).toEqual([["snes", "snes-hacks", "snes-hacks_bios.bin"]]);
  });

  it("says why the core read of a row was refused, in place of the generic sentence", async () => {
    vi.mocked(backend.getSystemCoreInfo).mockResolvedValue({
      success: false,
      reason: "invalid_value",
      message: "'' is not a RomM platform slug",
    });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();

    expect(container.textContent).toContain(
      "RomM lists this platform without a console slug, so Tender cannot tell which emulators it has. Check the platform in RomM.",
    );
    expect(container.textContent).not.toContain("'' is not a RomM platform slug");
    expect(container.textContent).not.toContain("Could not read the emulators for this platform");
  });

  it("says any other refusal of a row's core read in the refusal's own words", async () => {
    vi.mocked(backend.getSystemCoreInfo).mockResolvedValue({
      success: false,
      reason: "blocked_by_migration",
      message: "Tender is moving your RetroDECK folder",
    });
    const { container } = render(<LibraryPage onBack={vi.fn()} />);
    await flushAsync();

    expect(container.textContent).toContain("Tender is moving your RetroDECK folder");
    expect(container.textContent).not.toContain("without a console slug");
  });

  it("runs a BIOS press for its own row, tells the game pages which platform changed, and leaves the other row's line", async () => {
    answerByFolder();
    vi.mocked(backend.downloadAllFirmware).mockResolvedValue({
      success: true,
      message: "Downloaded 1 firmware file",
      downloaded: 1,
      failed: ["x.bin"],
    });
    const events: CustomEvent[] = [];
    const listener = ((e: Event) => events.push(e as CustomEvent)) as EventListener;
    globalThis.addEventListener("romm_data_changed", listener);
    try {
      const { container } = render(<LibraryPage onBack={vi.fn()} />);
      await flushAsync();
      await focusRow(container, "Super Nintendo (snes-hacks)");
      await act(async () => {
        fireEvent.click(buttonByText(container, "Download all")!);
        for (let i = 0; i < 8; i++) await Promise.resolve();
      });
      await flushAsync();

      expect(vi.mocked(backend.downloadAllFirmware).mock.calls).toEqual([["snes", "snes-hacks", null]]);
      expect(events.filter((e) => e.detail.type === "bios").map((e) => e.detail)).toEqual([
        { type: "bios", platform_slug: "snes", platform_fs_slug: "snes-hacks" },
      ]);
      expect(within(container).getByTestId("status-bios").textContent).toContain("Downloaded 1 firmware file");
      await focusRow(container, "Super Nintendo");
      expect(within(container).queryByTestId("status-bios")).toBeNull();
    } finally {
      globalThis.removeEventListener("romm_data_changed", listener);
    }
  });
});
