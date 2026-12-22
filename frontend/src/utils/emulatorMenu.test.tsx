import { describe, it, expect, vi } from "vitest";
import type { ReactElement } from "react";

// The builder is inspected as a React element tree, not rendered, so the
// @decky/ui menu components only need to be distinguishable element types. The
// global stub omits MenuSeparator; a local passthrough mock supplies all three.
vi.mock("@decky/ui", () => ({
  Menu: "Menu",
  MenuItem: "MenuItem",
  MenuSeparator: "MenuSeparator",
}));

import { buildEmulatorMenu, type EmulatorMenuConfig } from "./emulatorMenu";
import { libretroEmu, standaloneEmu } from "../test-utils/coreFixtures";

// The builder returns a <Menu> element; walk its child MenuItem elements without
// rendering (the @decky/ui Menu/MenuItem are stubs). A MenuItem carries its label
// as a string child, or the active entry's inside one coloured span;
// MenuSeparators have no child and are filtered out.
interface Item {
  text: string;
  color: string | undefined;
  disabled: boolean;
  onClick: (() => void) | undefined;
}
function labelOf(child: unknown): { text: string; color: string | undefined } | null {
  if (typeof child === "string") return { text: child, color: undefined };
  const span = child as ReactElement<{ children?: unknown; style?: { color?: string } }> | null;
  if (typeof span?.props.children !== "string") return null;
  return { text: span.props.children, color: span.props.style?.color };
}
function items(menu: unknown): Item[] {
  const el = menu as ReactElement<{ children?: unknown }>;
  const kids = ([] as unknown[])
    .concat(el.props.children as unknown[])
    .flat(Infinity)
    .filter(Boolean);
  return kids
    .map((k) => k as ReactElement<{ children?: unknown; disabled?: boolean; onClick?: () => void }>)
    .flatMap((k) => {
      const label = labelOf(k.props.children);
      return label === null ? [] : [{ ...label, disabled: !!k.props.disabled, onClick: k.props.onClick }];
    });
}

function baseConfig(overrides: Partial<EmulatorMenuConfig> = {}): EmulatorMenuConfig {
  return {
    emulators: [libretroEmu("mgba_libretro", "mGBA", true), libretroEmu("vbam_libretro", "VBA-M")],
    emulatorDataAvailable: true,
    emulatorDataReason: null,
    emulatorDataSystem: null,
    emulatorSource: { kind: "retrodeck", starts_games: true },
    emulatorPlatformSystem: null,
    activeLabel: null,
    activeColor: "#1a9fff",
    platformCoreLabel: null,
    onPick: vi.fn(),
    ...overrides,
  };
}

describe("buildEmulatorMenu", () => {
  it("renders a single disabled notice saying why when emulator data is unavailable", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [],
        emulatorDataAvailable: false,
        emulatorDataReason: "sealed",
        emulatorDataSystem: null,
        emulatorSource: { kind: "emudeck", starts_games: false },
        emulatorPlatformSystem: null,
      }),
    );
    const its = items(menu);
    expect(its).toHaveLength(1);
    expect(its[0]!.disabled).toBe(true);
    expect(its[0]!.text).toBe("EmuDeck's emulator list cannot be read yet.");
  });

  it("says RetroDECK has not been set up yet when that is why there is no list", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [],
        emulatorDataAvailable: false,
        emulatorDataReason: "not_set_up",
        emulatorDataSystem: null,
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
      }),
    );
    const its = items(menu);
    expect(its).toHaveLength(1);
    expect(its[0]!.text).toBe("RetroDECK has not been set up yet, so its emulators are not established.");
  });

  it("says why there is no list for several systems a download has one of, and refuses no download", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [],
        emulatorDataAvailable: false,
        emulatorDataReason: "platform_systems_several",
        emulatorPlatformSystem: {
          state: "several",
          source: "retrodeck",
          systems: ["mark3", "mastersystem"],
          download_system: "mastersystem",
          platform: "Master System",
          slug: "sms",
          folder: "sms",
        },
      }),
    );
    expect(items(menu)[0]!.text).toBe(
      "RetroDECK has several systems for Master System (mark3, mastersystem), so its emulators are not established.",
    );
  });

  it("names the system a game was installed under that the source no longer lists", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [],
        emulatorDataAvailable: false,
        emulatorDataReason: "system_unknown",
        emulatorDataSystem: { system_keys: ["gbretired"], installed: true },
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
      }),
    );
    expect(items(menu)[0]!.text).toBe(
      "RetroDECK does not list the system gbretired this game was installed under, so its emulators are not established.",
    );
  });

  it("names the system a platform's source does not list, with no game installed under it", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [],
        emulatorDataAvailable: false,
        emulatorDataReason: "system_unknown",
        emulatorDataSystem: { system_keys: ["gbaretired"], installed: false },
        emulatorSource: { kind: "retrodeck", starts_games: true },
        emulatorPlatformSystem: null,
      }),
    );
    expect(items(menu)[0]!.text).toBe(
      "RetroDECK does not list the system gbaretired, so its emulators are not established.",
    );
  });

  it("says every source is switched off when that is why there is no list", () => {
    const menu = buildEmulatorMenu(
      baseConfig({ emulators: [], emulatorDataAvailable: false, emulatorDataReason: "switched_off" }),
    );
    expect(items(menu)[0]!.text).toBe("Every emulator source is switched off in Settings › Emulator sources.");
  });

  it("marks the default emulator and dispatches its label on pick", () => {
    const onPick = vi.fn();
    const menu = buildEmulatorMenu(baseConfig({ onPick }));
    const its = items(menu);
    const mgba = its.find((i) => i.text.startsWith("mGBA"))!;
    expect(mgba.text).toContain("(default)");
    expect(mgba.disabled).toBe(false);
    mgba.onClick!();
    expect(onPick).toHaveBeenCalledWith("mGBA");
  });

  it("offers an entry whatever its command, as a plain choosable row (#2221 D20)", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [
          libretroEmu("mgba_libretro", "mGBA", true),
          standaloneEmu("RPCS3 Shortcut (Standalone)", false),
          standaloneEmu("Vita3K (Standalone)", false),
        ],
      }),
    );
    const its = items(menu);
    const shortcut = its.find((i) => i.text.startsWith("RPCS3 Shortcut"))!;
    expect(shortcut.disabled).toBe(false);
    expect(shortcut.text).toBe("RPCS3 Shortcut (Standalone)");
    expect(shortcut.onClick).toBeDefined();
    const inject = its.find((i) => i.text.startsWith("Vita3K"))!;
    expect(inject.disabled).toBe(false);
    expect(inject.text).toBe("Vita3K (Standalone)");
    expect(inject.onClick).toBeDefined();
  });

  it("renders a not-installed standalone emulator as disabled with its reason copy", () => {
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [
          libretroEmu("mgba_libretro", "mGBA", true),
          standaloneEmu("Ryubing (Standalone)", false, { reason: "not_installed" }),
        ],
      }),
    );
    const ryubing = items(menu).find((i) => i.text.startsWith("Ryubing"))!;
    expect(ryubing.disabled).toBe(true);
    expect(ryubing.text).toBe("Ryubing (Standalone) — emulator not installed");
    expect(ryubing.onClick).toBeUndefined();
  });

  it("offers an entry whose installation could not be established, with its cause, never as missing", () => {
    const onPick = vi.fn();
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [
          libretroEmu("mgba_libretro", "mGBA", true),
          { ...libretroEmu("genesis_plus_gx_expanded_libretro", "Paprium"), reason: "path_unseen" },
        ],
        onPick,
      }),
    );
    const paprium = items(menu).find((i) => i.text.startsWith("Paprium"))!;
    expect(paprium.disabled).toBeFalsy();
    expect(paprium.text).toBe("Paprium — installation not established: ES-DE looks for it where Tender cannot see");
    paprium.onClick!();
    expect(onPick).toHaveBeenCalledWith("Paprium");
  });

  it("dispatches a standalone emulator's label on pick", () => {
    const onPick = vi.fn();
    const menu = buildEmulatorMenu(
      baseConfig({
        emulators: [standaloneEmu("RPCS3 Directory (Standalone)", true), standaloneEmu("RPCS3 ISO (Standalone)")],
        onPick,
      }),
    );
    const dir = items(menu).find((i) => i.text.startsWith("RPCS3 Directory"))!;
    expect(dir.disabled).toBe(false);
    dir.onClick!();
    expect(onPick).toHaveBeenCalledWith("RPCS3 Directory (Standalone)");
  });

  it("marks the checkmark on the default when no active override is set", () => {
    const menu = buildEmulatorMenu(baseConfig({ activeLabel: null }));
    const mgba = items(menu).find((i) => i.text.startsWith("mGBA"))!;
    expect(mgba.text).toContain("✓");
  });

  it("moves the checkmark onto the active override when one is set", () => {
    const menu = buildEmulatorMenu(baseConfig({ activeLabel: "VBA-M" }));
    const its = items(menu);
    expect(its.find((i) => i.text.startsWith("VBA-M"))!.text).toContain("✓");
    expect(its.find((i) => i.text.startsWith("mGBA"))!.text).not.toContain("✓");
  });

  it("marks the per-platform override with (system)", () => {
    const menu = buildEmulatorMenu(baseConfig({ platformCoreLabel: "VBA-M" }));
    expect(items(menu).find((i) => i.text.startsWith("VBA-M"))!.text).toContain("(system)");
  });

  it("adds the follow-system reset item (game-detail) and fires it", () => {
    const onFollowSystem = vi.fn();
    const menu = buildEmulatorMenu(baseConfig({ followSystem: { hasGameOverride: true, onFollowSystem } }));
    const follow = items(menu).find((i) => i.text.startsWith("Use System Override"))!;
    expect(follow.text).toBe("Use System Override (mGBA)");
    follow.onClick!();
    expect(onFollowSystem).toHaveBeenCalledOnce();
  });

  it("checkmarks the follow-system item when the game already follows the system", () => {
    const menu = buildEmulatorMenu(baseConfig({ followSystem: { hasGameOverride: false, onFollowSystem: vi.fn() } }));
    expect(items(menu).find((i) => i.text.startsWith("Use System Override"))!.text).toContain("✓");
  });

  it("draws only the entry that starts in the selection colour, the follow-system item left plain", () => {
    const menu = buildEmulatorMenu(
      baseConfig({ activeLabel: "VBA-M", followSystem: { hasGameOverride: false, onFollowSystem: vi.fn() } }),
    );
    const colours = Object.fromEntries(items(menu).map((i) => [i.text, i.color]));
    expect(colours).toEqual({
      "Switching cores may affect save compatibility": undefined,
      "Use System Override (mGBA) ✓": undefined,
      "mGBA (default)": undefined,
      "VBA-M ✓": "#1a9fff",
    });
  });

  it("omits the follow-system item on the platform detail (no followSystem)", () => {
    const menu = buildEmulatorMenu(baseConfig());
    expect(items(menu).some((i) => i.text.startsWith("Use System Override"))).toBe(false);
  });
});

describe("every entry the resolver does not state not installed is choosable (#2195 D7, D9, D23, D31)", () => {
  it("offers an entry whatever its command and dispatches its label", () => {
    const onPick = vi.fn();
    const serial = standaloneEmu("RPCS3 Game Serial (Standalone)", false);
    const row = items(
      buildEmulatorMenu(baseConfig({ emulators: [libretroEmu("mgba_libretro", "mGBA", true), serial], onPick })),
    ).find((i) => i.text.startsWith("RPCS3 Game Serial"))!;
    expect(row.disabled).toBe(false);
    expect(row.text).toBe("RPCS3 Game Serial (Standalone)");
    row.onClick!();
    expect(onPick).toHaveBeenCalledWith("RPCS3 Game Serial (Standalone)");
  });

  it("says why an entry's installation could not be established", () => {
    const unseen = standaloneEmu("RPCS3 Shortcut (Standalone)", false, { reason: "no_find_rule" });
    const row = items(
      buildEmulatorMenu(baseConfig({ emulators: [libretroEmu("mgba_libretro", "mGBA", true), unseen] })),
    ).find((i) => i.text.startsWith("RPCS3 Shortcut"))!;
    expect(row.disabled).toBe(false);
    expect(row.text).toMatch(/^RPCS3 Shortcut \(Standalone\) — [^—]+$/);
    expect(row.text).not.toContain("not installed");
  });
});

describe("two labels that run one command", () => {
  // RetroDECK lists pcsx2_libretro.so under one command as LRPS2 and as PCSX2;
  // ES-DE stores a choice by its label, so each is a row of its own.
  const lrps2 = libretroEmu("pcsx2_libretro", "LRPS2");
  const pcsx2 = libretroEmu("pcsx2_libretro", "PCSX2");
  const standalone = standaloneEmu("PCSX2 (Standalone)", true);
  const config = (overrides: Partial<EmulatorMenuConfig> = {}) =>
    baseConfig({ emulators: [standalone, lrps2, pcsx2], ...overrides });

  it("are two rows, each named by its own label", () => {
    const texts = items(buildEmulatorMenu(config())).map((item) => item.text);

    expect(texts).toContain("LRPS2");
    expect(texts).toContain("PCSX2");
  });

  it("each store their own label when chosen", () => {
    const onPick = vi.fn();
    const entries = items(buildEmulatorMenu(config({ onPick })));

    entries.find((item) => item.text === "PCSX2")!.onClick!();

    expect(onPick).toHaveBeenCalledWith("PCSX2");
  });

  it("mark only the row whose label is stored", () => {
    const texts = items(buildEmulatorMenu(config({ activeLabel: "PCSX2" }))).map((item) => item.text);

    expect(texts).toContain("PCSX2 ✓");
    expect(texts).toContain("LRPS2");
    expect(texts).toContain("PCSX2 (Standalone) (default)");
  });

  it("mark only the stored row as the system's pick", () => {
    const texts = items(
      buildEmulatorMenu(
        config({
          platformCoreLabel: "PCSX2",
          activeLabel: "PCSX2",
          followSystem: { hasGameOverride: false, onFollowSystem: vi.fn() },
        }),
      ),
    ).map((item) => item.text);

    expect(texts).toContain("Use System Override (PCSX2) ✓");
    expect(texts).toContain("PCSX2 (system) ✓");
    expect(texts).toContain("LRPS2");
  });
});

describe("the choice made in ES-DE", () => {
  it("is marked on its row, beside the default the source ships", () => {
    const gearsystem = { ...libretroEmu("gearsystem_libretro", "Gearsystem"), chosen_in_frontend: true };
    const genesis = libretroEmu("genesis_plus_gx_libretro", "Genesis Plus GX", true);
    const texts = items(buildEmulatorMenu(baseConfig({ emulators: [gearsystem, genesis] }))).map((item) => item.text);

    expect(texts).toContain("Gearsystem (chosen in ES-DE)");
    expect(texts).toContain("Genesis Plus GX (default) ✓");
  });

  it("marks a default as the default and choosable, whatever its command", () => {
    const shortcut = standaloneEmu("RPCS3 Shortcut (Standalone)", true);
    const texts = items(buildEmulatorMenu(baseConfig({ emulators: [shortcut] }))).map((item) => item.text);

    expect(texts).toContain("RPCS3 Shortcut (Standalone) (default) ✓");
  });
});

describe("shared emulator row helpers", () => {
  it("formats entry labels, pinned markers, notes, and active state consistently", async () => {
    const { emulatorEntryLabel, emulatorEntryNotes, isEmulatorEntryActive } = await import("./emulatorMenu");
    const def = libretroEmu("mgba_libretro", "mGBA", true);
    const missing = standaloneEmu("Vita3K", false, { reason: "not_installed" });

    expect(emulatorEntryLabel({ ...def, chosen_in_frontend: true }, true, true)).toBe(
      "mGBA (default) (chosen in ES-DE) (system) ✓",
    );
    expect(emulatorEntryLabel({ ...def, chosen_in_frontend: true }, true, true, true)).toBe(
      "mGBA (default) (pinned) (chosen in ES-DE) (system) ✓",
    );
    expect(emulatorEntryNotes(missing)).toBe(" — emulator not installed");
    expect(emulatorEntryNotes(def)).toBe("");
    expect(isEmulatorEntryActive(null, def)).toBe(true);
    expect(isEmulatorEntryActive(null, missing)).toBe(false);
    expect(isEmulatorEntryActive("Vita3K", missing)).toBe(true);
    expect(isEmulatorEntryActive("Vita3K", def)).toBe(false);
    expect(isEmulatorEntryActive(null, def, false)).toBe(false);
  });
});
