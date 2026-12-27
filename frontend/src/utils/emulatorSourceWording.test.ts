import { describe, expect, it } from "vitest";
import type { EmulatorDataReason, EmulatorSource, PlatformSystemAnswer } from "../types/emulatorSources";
import {
  NO_SOURCE_BANNER,
  SOURCES_READING,
  SOURCES_UNREAD,
  cannotStartNotice,
  cannotStartSentence,
  emulatorDataReasonSentence,
  findingIsBanner,
  findingSentence,
  mainSourceBanners,
  noPlatformSystemSentence,
  platformSystemOffSentence,
  sourceName,
  sourceRowLines,
  startingSourceOffSentence,
  withFindingSentence,
  withPlatformSystemSentence,
  platformSystemNotes,
  unmatchedPlatformSentence,
} from "./emulatorSourceWording";

const REPAIR = " Repair it with RetroDECK's 'Repair RetroDECK Paths'.";

describe("sourceName", () => {
  it.each([
    ["retrodeck", "RetroDECK"],
    ["emudeck", "EmuDeck"],
    ["bare_retroarch_flatpak", "RetroArch (Flatpak)"],
    ["bare_retroarch_native", "RetroArch (native)"],
  ])("names %s as %s", (kind, name) => {
    expect(sourceName(kind)).toBe(name);
  });

  it("shows a kind it does not know as the kind itself", () => {
    expect(sourceName("standalone_pcsx2")).toBe("standalone_pcsx2");
  });

  it("does not take a name off the object prototype", () => {
    expect(sourceName("constructor")).toBe("constructor");
  });
});

describe("startingSourceOffSentence", () => {
  it("says D1's sentence for RetroDECK, the one source Tender starts games through yet", () => {
    expect(startingSourceOffSentence("retrodeck")).toBe(
      "RetroDECK is switched off in Settings › Emulator sources, and Tender can only start games through RetroDECK yet.",
    );
  });

  it("says only that another source is switched off, claiming nothing about what Tender starts through", () => {
    expect(startingSourceOffSentence("emudeck")).toBe("EmuDeck is switched off in Settings › Emulator sources.");
    expect(startingSourceOffSentence("future_source")).toBe(
      "future_source is switched off in Settings › Emulator sources.",
    );
  });
});

describe("findingSentence", () => {
  it.each([
    ["marker-missing", "EmuDeck: its settings file /h/settings.sh is missing."],
    ["marker-unreadable", "EmuDeck: its settings file /h/settings.sh cannot be read."],
    [
      "marker-invalid",
      "EmuDeck: its settings file /h/settings.sh is damaged, so Tender cannot tell where its folder, BIOS folder and saves folder are.",
    ],
    [
      "root-missing",
      "EmuDeck: its folder /h/settings.sh does not exist. If it is on an SD card or another drive, insert it.",
    ],
    [
      "saves-root-missing",
      "EmuDeck: its saves folder /h/settings.sh does not exist, so saves of its emulators cannot be synced.",
    ],
    [
      "companion-config-missing",
      "EmuDeck: RetroArch's settings file /h/settings.sh cannot be read; EmuDeck's RetroArch may be missing or broken.",
    ],
    ["config-unreadable", "EmuDeck: its settings file /h/settings.sh cannot be read."],
  ])("words %s for a source other than RetroDECK", (code, sentence) => {
    expect(findingSentence("emudeck", { code, data: { path: "/h/settings.sh", status: "denied" } })).toBe(sentence);
  });

  it("says a RetroDECK that is not set up is installed and how to set it up", () => {
    const finding = { code: "not-set-up", data: { path: "/h/retrodeck.json", app_id: "net.retrodeck.retrodeck" } };
    expect(findingSentence("retrodeck", finding)).toBe(
      "RetroDECK is installed but has not been set up yet. Start RetroDECK once and finish its first-run setup.",
    );
  });

  it("adds RetroDECK's repair to a damaged settings file of RetroDECK's", () => {
    expect(findingSentence("retrodeck", { code: "marker-invalid", data: { path: "/r.json", key: "paths" } })).toBe(
      `RetroDECK: its settings file /r.json is damaged, so Tender cannot tell where its folder, BIOS folder and saves folder are.${REPAIR}`,
    );
  });

  it("adds RetroDECK's repair to a missing saves folder of RetroDECK's", () => {
    expect(findingSentence("retrodeck", { code: "saves-root-missing", data: { path: "/sd/saves" } })).toBe(
      `RetroDECK: its saves folder /sd/saves does not exist, so saves of its emulators cannot be synced.${REPAIR}`,
    );
  });

  it("adds no repair to a finding RetroDECK's repair does not fix", () => {
    expect(findingSentence("retrodeck", { code: "root-missing", data: { path: "/sd/retrodeck" } })).not.toContain(
      "Repair",
    );
  });

  it.each([
    ["parse-error", "does not parse as XML"],
    ["missing-systemlist", "has no <systemList>"],
  ])("words a broken systems file (%s) with the source, the file and the reason", (problem, reason) => {
    const finding = { code: "catalogue-invalid", data: { path: "/es/custom_systems/es_systems.xml", problem } };
    expect(findingSentence("retrodeck", finding)).toBe(
      `RetroDECK: ES-DE's systems file /es/custom_systems/es_systems.xml ${reason}. ` +
        "ES-DE shows no systems until it is fixed, and Tender cannot tell which emulators RetroDECK offers.",
    );
  });

  it.each([
    ["missing", "is missing"],
    ["not-a-link", "is not a link"],
    ["diverted", "points elsewhere"],
  ])("words a content tree that does not reach its emulator (%s)", (problem, state) => {
    const finding = {
      code: "content-tree-unwired",
      data: { family: "texture_packs", hub: "/rd/texture_packs", path: "/rd/emu/textures", problem },
    };
    expect(findingSentence("retrodeck", finding)).toBe(
      `RetroDECK: texture packs or mods in /rd/texture_packs do not reach the emulator, because /rd/emu/textures ${state}. ` +
        "Resetting that emulator in RetroDECK fixes it.",
    );
  });

  it.each([
    [
      "bios-root-missing",
      { path: "/sd/retrodeck/bios" },
      "RetroDECK: its BIOS folder /sd/retrodeck/bios does not exist. If it is on an SD card or another drive, insert it.",
    ],
    [
      "roms-root-missing",
      { path: "/sd/retrodeck/roms" },
      "RetroDECK: its ROM folder /sd/retrodeck/roms does not exist. If it is on an SD card or another drive, insert it.",
    ],
    [
      "roms-root-not-absolute",
      { value: "roms" },
      'RetroDECK: ES-DE\'s ROM folder setting "roms" is not a full path, so Tender cannot tell where its games are.',
    ],
    [
      "emulator-config-missing",
      { config: "/rd/config/retroarch/retroarch.cfg" },
      "RetroDECK: RetroArch's settings file /rd/config/retroarch/retroarch.cfg is missing, " +
        "so RetroArch uses its built-in default folders.",
    ],
  ])("words %s from the fact it carries", (code, data, sentence) => {
    expect(findingSentence("retrodeck", { code, data })).toBe(sentence);
  });

  it("names a kind it does not know by the kind", () => {
    expect(findingSentence("standalone_x", { code: "root-missing", data: { path: "/x" } })).toBe(
      "standalone_x: its folder /x does not exist. If it is on an SD card or another drive, insert it.",
    );
  });

  it("words a code it has no sentence for as a problem with the source, never the resolver's message", () => {
    expect(
      findingSentence("emudeck", { code: "brand-new-code", data: { path: "/p", message: "resolver prose" } }),
    ).toBe("Problem with EmuDeck: brand-new-code");
  });

  it.each([
    ["no path", { code: "root-missing", data: {} }],
    ["a path that is not text", { code: "root-missing", data: { path: 3 } }],
    ["an unknown systems-file problem", { code: "catalogue-invalid", data: { path: "/es.xml", problem: "other" } }],
    ["no systems-file problem", { code: "catalogue-invalid", data: { path: "/es.xml" } }],
    ["no hub", { code: "content-tree-unwired", data: { path: "/p", problem: "missing" } }],
    ["an unknown link problem", { code: "content-tree-unwired", data: { path: "/p", hub: "/h", problem: "toString" } }],
    ["no BIOS folder", { code: "bios-root-missing", data: {} }],
    ["no ROM folder", { code: "roms-root-missing", data: {} }],
    ["no setting, only a path", { code: "roms-root-not-absolute", data: { path: "/p" } }],
    ["no settings file, only a path", { code: "emulator-config-missing", data: { path: "/p" } }],
  ])("falls back to the code where a fact the sentence needs is missing: %s", (_label, finding) => {
    expect(findingSentence("retrodeck", finding)).toBe(`Problem with RetroDECK: ${finding.code}`);
  });
});

describe("withFindingSentence", () => {
  const refusal = (finding: unknown) => ({
    success: false,
    reason: "retrodeck_finding",
    message: "Problem with RetroDECK: root-missing",
    finding,
  });

  it.each([
    [
      "not-set-up",
      {},
      "RetroDECK is installed but has not been set up yet. Start RetroDECK once and finish its first-run setup.",
    ],
    [
      "marker-invalid",
      {},
      `RetroDECK: its settings file /m is damaged, so Tender cannot tell where its folder, BIOS folder and saves folder are.${REPAIR}`,
    ],
    [
      "root-missing",
      {},
      "RetroDECK: its folder /m does not exist. If it is on an SD card or another drive, insert it.",
    ],
  ])("words a refusal for %s with the sentence of its banner", (code, extra, sentence) => {
    const answer = withFindingSentence(refusal({ code, data: { path: "/m", ...extra } }));

    expect(answer.message).toBe(sentence);
    expect(answer.reason).toBe("retrodeck_finding");
  });

  it("leaves a refusal whose finding it cannot read as it came", () => {
    const answer = refusal("marker-missing");
    expect(withFindingSentence(answer)).toBe(answer);
  });

  describe("a save refused because its place was not read", () => {
    const saveRefusal = (finding: unknown, source: unknown = "retrodeck", emulator: unknown = "Cemu (Standalone)") => ({
      success: false,
      reason: "save_shape_unsupported",
      message: "Save sync is unavailable: where this emulator keeps saves was not read from its settings.",
      finding,
      source,
      emulator,
    });

    it.each([
      [
        "a source not set up",
        "emudeck",
        { code: "not-set-up", data: { path: "/m" } },
        "EmuDeck is installed but has not been set up yet. Start EmuDeck once and finish its first-run setup.",
      ],
      [
        "RetroArch's own settings file missing",
        "retrodeck",
        { code: "emulator-config-missing", data: { config: "/r/retroarch.cfg" } },
        "RetroDECK: RetroArch's settings file /r/retroarch.cfg is missing, so RetroArch uses its built-in default folders.",
      ],
      [
        "a bare RetroArch's marker",
        "bare_retroarch_native",
        { code: "marker-unreadable", data: { path: "/r/retroarch.cfg" } },
        "RetroArch (native): its settings file /r/retroarch.cfg cannot be read.",
      ],
      [
        "EmuDeck's RetroArch",
        "emudeck",
        { code: "companion-config-missing", data: { path: "/e/retroarch.cfg" } },
        "EmuDeck: RetroArch's settings file /e/retroarch.cfg cannot be read; EmuDeck's RetroArch may be missing or broken.",
      ],
    ])("words %s with Main's sentence for the answer's own source", (_label, source, finding, sentence) => {
      const answer = withFindingSentence(saveRefusal(finding, source));

      expect(answer.message).toBe(sentence);
      expect(answer.reason).toBe("save_shape_unsupported");
    });

    it.each([
      [
        "a standalone emulator's missing file",
        "Cemu (Standalone)",
        { code: "emulator-config-missing", data: { token: "CEMU", config: "/c/settings.xml" } },
        "Cemu (Standalone)'s settings file /c/settings.xml is missing, so Tender cannot tell where it keeps this game's saves.",
      ],
      [
        "a core's own missing file, named bare",
        "MAME",
        { code: "emulator-config-missing", data: { core: "mame", config: "mame.ini" } },
        "MAME's settings file mame.ini is missing, so Tender cannot tell where it keeps this game's saves.",
      ],
      [
        "an emulator's unreadable file",
        "melonDS (Standalone)",
        { code: "emulator-config-unreadable", data: { token: "MELONDS", config: "/m/melonDS.toml", reason: "x" } },
        "melonDS (Standalone)'s settings file /m/melonDS.toml cannot be read, so Tender cannot tell where it keeps this game's saves.",
      ],
    ])("words %s, which Main never shows, after the emulator", (_label, emulator, finding, sentence) => {
      expect(withFindingSentence(saveRefusal(finding, "retrodeck", emulator)).message).toBe(sentence);
    });

    it("words an emulator's file with Main's fallback where the answer names no emulator", () => {
      const finding = { code: "emulator-config-unreadable", data: { token: "XEMU", config: "/x/xemu.toml" } };

      expect(withFindingSentence(saveRefusal(finding, "retrodeck", null)).message).toBe(
        "Problem with RetroDECK: emulator-config-unreadable",
      );
    });

    it.each(["saves_root_missing", "save_shape_unsupported"])(
      "words a missing saves folder refused with %s with Main's sentence",
      (reason) => {
        const finding = { code: "saves-root-missing", data: { path: "/sd/saves" } };
        const answer = withFindingSentence({ ...saveRefusal(finding, "emudeck", "mGBA"), reason });

        expect(answer.message).toBe(
          "EmuDeck: its saves folder /sd/saves does not exist, so saves of its emulators cannot be synced.",
        );
        expect(answer.reason).toBe(reason);
      },
    );

    it("leaves a save refusal that names no source as it came", () => {
      const answer = saveRefusal({ code: "not-set-up", data: { path: "/m" } }, null);

      expect(withFindingSentence(answer)).toBe(answer);
    });

    it("leaves a save refusal with no finding as it came", () => {
      const answer = { success: false, reason: "save_shape_unsupported", message: "one shared card" };

      expect(withFindingSentence(answer)).toBe(answer);
    });
  });

  it.each([
    ["another refusal", { success: false, reason: "no_rom_folder", message: "m", finding: { code: "x", data: {} } }],
    ["a success", { success: true, message: "ROM removed" }],
    ["no object", null],
  ])("hands back %s untouched", (_label, answer) => {
    expect(withFindingSentence(answer)).toBe(answer);
  });
});

describe("findingIsBanner", () => {
  it.each([
    "marker-missing",
    "marker-unreadable",
    "marker-invalid",
    "root-missing",
    "saves-root-missing",
    "companion-config-missing",
    "config-unreadable",
    "catalogue-invalid",
    "bios-root-missing",
    "roms-root-missing",
    "roms-root-not-absolute",
    "emulator-config-missing",
    "brand-new-code",
  ])("shows %s as a banner", (code) => {
    expect(findingIsBanner({ code, data: {} })).toBe(true);
  });

  it("keeps a content tree that does not reach its emulator out of the banners", () => {
    expect(findingIsBanner({ code: "content-tree-unwired", data: {} })).toBe(false);
  });
});

const RETRODECK = { kind: "retrodeck", starts_games: true };
const EMUDECK = { kind: "emudeck", starts_games: false };

describe("emulatorDataReasonSentence", () => {
  it.each([
    ["no_source", null, "No emulator source was found, so Tender cannot tell which emulators this platform offers."],
    ["switched_off", null, "Every emulator source is switched off in Settings › Emulator sources."],
    [
      "catalogue_invalid",
      RETRODECK,
      "RetroDECK: ES-DE's systems file is broken, so its emulators are not established.",
    ],
    ["not_set_up", RETRODECK, "RetroDECK has not been set up yet, so its emulators are not established."],
    ["unavailable", RETRODECK, "RetroDECK's emulator list is not established."],
    ["sealed", EMUDECK, "EmuDeck's emulator list cannot be read yet."],
  ] as const)("words %s", (reason, source, sentence) => {
    expect(emulatorDataReasonSentence(reason, source)).toBe(sentence);
  });

  it("never says there is no emulator", () => {
    for (const reason of [
      "no_source",
      "switched_off",
      "catalogue_invalid",
      "not_set_up",
      "unavailable",
      "sealed",
    ] as const) {
      expect(emulatorDataReasonSentence(reason, RETRODECK)).not.toMatch(/no emulator\b(?! source)/i);
    }
  });

  it("says RomM cannot be reached where it could not give its list of platforms", () => {
    const sentence = "RomM cannot be reached, so Tender does not know this platform's system yet.";
    expect(emulatorDataReasonSentence("server_unreachable", RETRODECK, null)).toBe(sentence);
    expect(emulatorDataReasonSentence("server_unreachable", null, null)).toBe(sentence);
  });

  it.each([
    "auth_failed",
    "not_found",
    "config_error",
    "unsupported",
    "unknown",
    "platform_listing_unreadable",
  ] as const)("says RomM did not give its list of platforms where the read of it failed with %s", (reason) => {
    const sentence = "RomM did not give its list of platforms, so Tender does not know this platform's system yet.";
    expect(emulatorDataReasonSentence(reason, RETRODECK, null)).toBe(sentence);
    expect(emulatorDataReasonSentence(reason, null, null)).toBe(sentence);
  });

  it("names a source of a kind it does not know by its kind", () => {
    expect(emulatorDataReasonSentence("unavailable", { kind: "standalone_x", starts_games: false })).toBe(
      "standalone_x's emulator list is not established.",
    );
  });

  it("reads an answer no source gave as no source found, whatever its reason", () => {
    expect(emulatorDataReasonSentence("unavailable", null)).toBe(
      "No emulator source was found, so Tender cannot tell which emulators this platform offers.",
    );
  });
});

describe("each case of a platform with no system to use says which it is (#2751 D2, #2225 D8)", () => {
  const answer = (
    state: PlatformSystemAnswer["state"],
    systems: string[],
    landingSystem: string | null = null,
  ): PlatformSystemAnswer => ({
    state,
    source: "retrodeck",
    systems,
    landing_system: landingSystem,
    platform: "Sega Master System",
    slug: "sms",
    folder: "megadrive",
  });
  const cases: [EmulatorDataReason, PlatformSystemAnswer, string][] = [
    [
      "platform_unmatched",
      answer("unmatched", []),
      "Tender cannot match Sega Master System to a system yet, so it cannot download its games.",
    ],
    [
      "platform_pairs_contradict",
      answer("contradicted", []),
      'RomM\'s slug "sms" and folder "megadrive" point to different systems, so Tender cannot match Sega Master System to a system.',
    ],
    [
      "no_platform_system",
      answer("no_system", []),
      "RetroDECK has no system for Sega Master System, so Tender cannot download its games.",
    ],
    [
      "platform_system_not_here",
      answer("not_here", ["mastersystem"]),
      "RetroDECK has a system for Sega Master System (mastersystem), but it is not set up on this machine, so Tender cannot download its games.",
    ],
    [
      "platform_system_off",
      answer("switched_off", ["mastersystem"]),
      "System mastersystem is switched off in RetroDECK.",
    ],
    [
      "platform_systems_several",
      answer("several", ["mark3", "mastersystem"]),
      "RetroDECK has several systems for Sega Master System (mark3, mastersystem), so Tender cannot download its games yet.",
    ],
  ];

  it.each(cases)("words %s on the page as its own sentence", (reason, platformSystem, sentence) => {
    expect(emulatorDataReasonSentence(reason, RETRODECK, platformSystem)).toBe(sentence);
  });

  it.each(cases)("rewords a press refused for %s the way the page says it", (reason, platformSystem, sentence) => {
    const { state: _state, landing_system: _landing, ...details } = platformSystem;
    const refused = { success: false, reason, message: "backend's own", ...details };

    expect(withPlatformSystemSentence(refused).message).toBe(sentence);
  });
  it("words a press refused for a catalogue that was refused, naming the source", () => {
    const refused = {
      success: false,
      reason: "platform_system_unasked",
      message: "retrodeck's catalogue was refused (not_set_up), so no system was asked for Game Boy.",
      source: "retrodeck",
      unasked: "not_set_up",
    };
    expect(withPlatformSystemSentence(refused).message).toBe(
      "RetroDECK has not been set up yet, so Tender cannot download its games.",
    );
  });

  it.each([
    ["not_set_up", "RetroDECK has not been set up yet, so Tender cannot download its games."],
    ["catalogue_invalid", "RetroDECK: ES-DE's systems file is broken, so Tender cannot download its games."],
    ["sealed", "RetroDECK's emulator list cannot be read yet, so Tender cannot download its games."],
  ])("words a download refused for a %s catalogue with the download's ending", (unasked, sentence) => {
    const refused = {
      success: false,
      reason: "platform_system_unasked",
      message: "fact",
      source: "retrodeck",
      unasked,
    };
    expect(withPlatformSystemSentence(refused).message).toBe(sentence);
  });

  it("gives every case a sentence of its own", () => {
    expect(new Set(cases.map(([, , sentence]) => sentence)).size).toBe(cases.length);
  });

  it("never says RomM does not know a platform it cannot match (#2751 D2)", () => {
    expect(unmatchedPlatformSentence("Sega Master System")).not.toMatch(/RomM/);
  });

  it("names every switched-off system where several are", () => {
    expect(emulatorDataReasonSentence("platform_system_off", RETRODECK, answer("switched_off", ["mark3", "sms"]))).toBe(
      "System mark3, sms is switched off in RetroDECK.",
    );
  });

  it("says of several systems a download has one of only that the emulators are not established (#2225 D8)", () => {
    const platformSystem = answer("several", ["mark3", "mastersystem"], "mastersystem");

    expect(emulatorDataReasonSentence("platform_systems_several", RETRODECK, platformSystem)).toBe(
      "RetroDECK has several systems for Sega Master System (mark3, mastersystem), so its emulators are not established.",
    );
    expect(platformSystemNotes(platformSystem, "platform_systems_several")).toEqual([
      "RetroDECK has several systems for Sega Master System (mark3, mastersystem), so its emulators are not established.",
    ]);
    expect(platformSystemNotes(platformSystem, null)).toEqual([]);
  });

  it("says on a game's page why a platform of several systems gets no frontend link, and nothing otherwise", () => {
    expect(platformSystemNotes(answer("several", ["mark3", "mastersystem"]), null)).toEqual([
      "RetroDECK has several systems for Sega Master System (mark3, mastersystem), and Tender links its games into none of them.",
    ]);
    expect(platformSystemNotes(answer("found", ["mastersystem"]), null)).toEqual([]);
    expect(platformSystemNotes(null, null)).toEqual([]);
  });
});

describe("a platform with no system to use", () => {
  const NO_SYSTEM: PlatformSystemAnswer = {
    state: "no_system",
    source: "retrodeck",
    systems: [],
    landing_system: null,
    platform: "Commodore VIC-20",
    slug: "vic-20",
    folder: "vic20",
  };
  const SWITCHED_OFF: PlatformSystemAnswer = {
    state: "switched_off",
    source: "emudeck",
    systems: ["xbox360"],
    landing_system: null,
    platform: "Xbox 360",
    slug: "xbox360",
    folder: "xbox360",
  };

  it("says the source has no system for the platform, by the source's and the platform's names", () => {
    expect(noPlatformSystemSentence("retrodeck", "Commodore VIC-20")).toBe(
      "RetroDECK has no system for Commodore VIC-20, so Tender cannot download its games.",
    );
  });

  it("says which system is switched off, and where", () => {
    expect(platformSystemOffSentence("emudeck", "xbox360")).toBe("System xbox360 is switched off in EmuDeck.");
  });

  it("is what the emulator list says for either reason", () => {
    expect(emulatorDataReasonSentence("no_platform_system", RETRODECK, NO_SYSTEM)).toBe(
      "RetroDECK has no system for Commodore VIC-20, so Tender cannot download its games.",
    );
    expect(emulatorDataReasonSentence("platform_system_off", EMUDECK, SWITCHED_OFF)).toBe(
      "System xbox360 is switched off in EmuDeck.",
    );
  });

  it("falls back to the list not being established where the answer carries no system", () => {
    expect(emulatorDataReasonSentence("no_platform_system", RETRODECK)).toBe(
      "RetroDECK's emulator list is not established.",
    );
  });

  it("rewords a refused press the way the page says it", () => {
    const refused = {
      success: false,
      reason: "no_platform_system",
      message: "retrodeck has no system for Commodore VIC-20.",
      source: "retrodeck",
      platform: "Commodore VIC-20",
      systems: [],
      slug: "vic-20",
      folder: "vic20",
    };
    expect(withPlatformSystemSentence(refused)).toEqual({
      ...refused,
      message: "RetroDECK has no system for Commodore VIC-20, so Tender cannot download its games.",
    });
    expect(
      withPlatformSystemSentence({
        ...refused,
        reason: "platform_system_off",
        systems: ["vic20"],
        source: "emudeck",
      }).message,
    ).toBe("System vic20 is switched off in EmuDeck.");
  });

  it("leaves every other answer as it is", () => {
    const other = { success: false, reason: "no_rom_folder", message: "m", source: "retrodeck", platform: "p" };
    expect(withPlatformSystemSentence(other)).toBe(other);
    const unshaped = { success: false, reason: "no_platform_system", message: "m" };
    expect(withPlatformSystemSentence(unshaped)).toBe(unshaped);
    expect(withPlatformSystemSentence(null)).toBeNull();
  });
});

function source(overrides: Partial<EmulatorSource>): EmulatorSource {
  return {
    kind: "retrodeck",
    enabled: true,
    starts_games: true,
    root: "/rd",
    findings: [],
    catalogue: "read",
    ...overrides,
  };
}

describe("sourceRowLines", () => {
  it("says a healthy source RetroDECK starts games through has no problems", () => {
    expect(sourceRowLines(source({}))).toEqual([{ tone: "ok", text: "No problems found." }]);
  });

  it("says EmuDeck's list cannot be read and Tender cannot start games through it", () => {
    expect(sourceRowLines(source({ kind: "emudeck", starts_games: false, catalogue: "sealed" }))).toEqual([
      { tone: "warning", text: "EmuDeck's emulator list cannot be read yet." },
      { tone: "info", text: "Tender cannot start games through EmuDeck yet." },
    ]);
  });

  it("says a RetroArch (Flatpak) without a frontend cannot start games, and nothing else", () => {
    expect(
      sourceRowLines(source({ kind: "bare_retroarch_flatpak", starts_games: false, catalogue: "unavailable" })),
    ).toEqual([{ tone: "info", text: "Tender cannot start games through RetroArch (Flatpak) yet." }]);
  });

  it("says a list it could not read is not established instead of no problems", () => {
    expect(sourceRowLines(source({ catalogue: "unavailable" }))).toEqual([
      { tone: "warning", text: "RetroDECK's emulator list is not established." },
    ]);
  });

  it.each([
    ["content-tree-unwired", { hub: "/rd/mods", path: "/emu/mods", problem: "missing" }],
    ["saves-root-missing", { path: "/rd/saves" }],
    ["root-missing", { path: "/sd" }],
  ])("keeps the not-established line beside %s, which does not say why the list is missing", (code, data) => {
    const finding = { code, data };
    expect(sourceRowLines(source({ findings: [finding], catalogue: "unavailable" }))).toEqual([
      { tone: "warning", text: findingSentence("retrodeck", finding) },
      { tone: "warning", text: "RetroDECK's emulator list is not established." },
    ]);
  });

  it.each([
    ["catalogue-invalid", { path: "/rd/es_systems.xml", problem: "parse-error" }],
    ["not-set-up", { path: "/rd" }],
  ])("leaves the not-established line to %s, which says why the list is missing", (code, data) => {
    const finding = { code, data };
    expect(sourceRowLines(source({ findings: [finding], catalogue: "unavailable" }))).toEqual([
      { tone: "warning", text: findingSentence("retrodeck", finding) },
    ]);
  });

  it("words every finding, the one kept out of the banners too", () => {
    const unwired = {
      code: "content-tree-unwired",
      data: { hub: "/rd/mods", path: "/emu/mods", problem: "missing" },
    };
    expect(sourceRowLines(source({ findings: [{ code: "root-missing", data: { path: "/sd" } }, unwired] }))).toEqual([
      {
        tone: "warning",
        text: "RetroDECK: its folder /sd does not exist. If it is on an SD card or another drive, insert it.",
      },
      {
        tone: "warning",
        text:
          "RetroDECK: texture packs or mods in /rd/mods do not reach the emulator, because /emu/mods is missing. " +
          "Resetting that emulator in RetroDECK fixes it.",
      },
    ]);
  });

  it("says Tender cannot start games through a switched-off source, on its card (#2265 D6)", () => {
    expect(
      sourceRowLines(source({ kind: "emudeck", enabled: false, starts_games: false, catalogue: "sealed" })),
    ).toContainEqual({ tone: "info", text: "Tender cannot start games through EmuDeck yet." });
  });

  it("says a RetroArch without a frontend cannot start games", () => {
    expect(
      sourceRowLines(source({ kind: "bare_retroarch_native", starts_games: false, catalogue: "unavailable" })),
    ).toEqual([{ tone: "info", text: "Tender cannot start games through RetroArch (native) yet." }]);
  });

  it("states the section's own lines (#2188 D33)", () => {
    expect(SOURCES_READING).toBe("Reading the emulator sources…");
    expect(SOURCES_UNREAD).toBe("Could not read the emulator sources. Reopen the page to try again.");
  });
});

const texts = (listing: Parameters<typeof mainSourceBanners>[0]) =>
  mainSourceBanners(listing).map((banner) => banner.text);

describe("mainSourceBanners", () => {
  it("keys two banners with the same sentence apart", () => {
    const twice = { code: "root-missing", data: { path: "/sd" } };
    const banners = mainSourceBanners({ answering: "retrodeck", sources: [source({ findings: [twice, twice] })] });
    expect(banners.map((banner) => banner.text)).toEqual([banners[0]!.text, banners[0]!.text]);
    expect(new Set(banners.map((banner) => banner.key)).size).toBe(2);
  });

  it("says no source was found where none is detected", () => {
    expect(texts({ sources: [], answering: null })).toEqual([NO_SOURCE_BANNER]);
    expect(NO_SOURCE_BANNER).toBe("No emulator source was found.");
  });

  it("puts every banner finding of every source on Main, and not the unwired content tree", () => {
    const listing = {
      answering: "retrodeck",
      sources: [
        source({
          findings: [
            { code: "marker-invalid", data: { path: "/rd.json" } },
            { code: "content-tree-unwired", data: { hub: "/h", path: "/p", problem: "missing" } },
          ],
        }),
        source({
          kind: "emudeck",
          starts_games: false,
          findings: [{ code: "companion-config-missing", data: { path: "/ra.cfg" } }],
        }),
      ],
    };
    expect(texts(listing)).toEqual([
      "RetroDECK: its settings file /rd.json is damaged, so Tender cannot tell where its folder, BIOS folder and saves folder are. " +
        "Repair it with RetroDECK's 'Repair RetroDECK Paths'.",
      "EmuDeck: RetroArch's settings file /ra.cfg cannot be read; EmuDeck's RetroArch may be missing or broken.",
      "EmuDeck is switched on in Settings › Emulator sources, but Tender cannot start games through it yet.",
    ]);
  });

  it("words the BIOS folder, ROM folder, ROM folder setting and RetroArch settings findings on Main, none as a problem with the source", () => {
    const listing = {
      answering: "retrodeck",
      sources: [
        source({
          findings: [
            { code: "bios-root-missing", data: { path: "/sd/bios" } },
            { code: "roms-root-missing", data: { path: "/sd/roms" } },
            { code: "roms-root-not-absolute", data: { value: "roms" } },
            { code: "emulator-config-missing", data: { config: "/rd/retroarch.cfg" } },
          ],
        }),
      ],
    };
    expect(texts(listing)).toEqual([
      "RetroDECK: its BIOS folder /sd/bios does not exist. If it is on an SD card or another drive, insert it.",
      "RetroDECK: its ROM folder /sd/roms does not exist. If it is on an SD card or another drive, insert it.",
      'RetroDECK: ES-DE\'s ROM folder setting "roms" is not a full path, so Tender cannot tell where its games are.',
      "RetroDECK: RetroArch's settings file /rd/retroarch.cfg is missing, so RetroArch uses its built-in default folders.",
    ]);
  });

  it("says the answering source is switched on but cannot start games where that is the case", () => {
    const listing = { answering: "emudeck", sources: [source({ kind: "emudeck", starts_games: false })] };
    expect(texts(listing)).toEqual([cannotStartNotice("emudeck")]);
    expect(cannotStartNotice("emudeck")).toBe(
      "EmuDeck is switched on in Settings › Emulator sources, but Tender cannot start games through it yet.",
    );
  });

  it("leaves the card's own cannot-start line as it was", () => {
    expect(cannotStartSentence("emudeck")).toBe("Tender cannot start games through EmuDeck yet.");
  });

  it("says EmuDeck is switched on but cannot start games while RetroDECK answers beside it", () => {
    const listing = {
      answering: "retrodeck",
      sources: [source({}), source({ kind: "emudeck", starts_games: false })],
    };
    expect(texts(listing)).toEqual([
      "EmuDeck is switched on in Settings › Emulator sources, but Tender cannot start games through it yet.",
    ]);
  });

  it("makes the cannot-start notice the one banner without the warning sign", () => {
    const listing = {
      answering: "retrodeck",
      sources: [
        source({ findings: [{ code: "marker-invalid", data: { path: "/rd.json" } }] }),
        source({ kind: "emudeck", starts_games: false }),
      ],
    };
    expect(mainSourceBanners(listing).map((banner) => banner.tone)).toEqual(["warning", "info"]);
    expect(mainSourceBanners({ sources: [], answering: null }).map((banner) => banner.tone)).toEqual(["warning"]);
  });

  it("keeps a switched-off source's findings off Main", () => {
    const listing = {
      answering: "retrodeck",
      sources: [
        source({}),
        source({
          kind: "emudeck",
          enabled: false,
          starts_games: false,
          findings: [{ code: "companion-config-missing", data: { path: "/ra.cfg" } }],
        }),
      ],
    };
    expect(texts(listing)).toEqual([]);
  });

  it("says nothing about starting games where every source is switched off", () => {
    const listing = { answering: null, sources: [source({ kind: "emudeck", enabled: false, starts_games: false })] };
    expect(texts(listing)).toEqual([]);
  });
});

describe("roots the resolver only assumed", () => {
  const assumed = (roots: string, path = "/h/retrodeck.json") => ({ code: "roots-assumed", data: { path, roots } });

  it.each([
    [
      "bios",
      "RetroDECK: its settings file /h/retrodeck.json does not name its BIOS folder, so Tender does not use it.",
    ],
    [
      "bios,saves",
      "RetroDECK: its settings file /h/retrodeck.json does not name its BIOS folder and saves folder, " +
        "so Tender uses none of them.",
    ],
    [
      "installation,bios,saves",
      "RetroDECK: its settings file /h/retrodeck.json does not name its folder, BIOS folder and saves folder, " +
        "so Tender uses none of them.",
    ],
  ])("names %s in one sentence", (roots, sentence) => {
    expect(findingSentence("retrodeck", assumed(roots))).toBe(sentence);
  });

  it("names EmuDeck's settings file and folders the same way", () => {
    expect(findingSentence("emudeck", assumed("saves", "/h/settings.sh"))).toBe(
      "EmuDeck: its settings file /h/settings.sh does not name its saves folder, so Tender does not use it.",
    );
  });

  it("names no repair", () => {
    expect(findingSentence("retrodeck", assumed("bios"))).not.toContain("Repair");
  });

  it("falls back to the problem line for a root it has no word for, never a half sentence", () => {
    expect(findingSentence("retrodeck", assumed("bios,textures"))).toBe("Problem with RetroDECK: roots-assumed");
  });

  it("shows on Main and on the card", () => {
    const finding = assumed("bios,saves");
    const sentence = findingSentence("retrodeck", finding);

    expect(texts({ answering: "retrodeck", sources: [source({ root: null, findings: [finding] })] })).toEqual([
      sentence,
    ]);
    expect(sourceRowLines(source({ root: null, findings: [finding] }))).toEqual([{ tone: "warning", text: sentence }]);
  });

  it("answers a press refused for an assumed root with the notice's sentence", () => {
    const finding = assumed("bios");
    const answer = withFindingSentence({
      success: false,
      reason: "retrodeck_finding",
      message: "Problem with RetroDECK: roots-assumed",
      finding,
    });

    expect(answer.message).toBe(findingSentence("retrodeck", finding));
  });

  it("words a refused press by the source the refusal names", () => {
    const finding = assumed("bios", "/h/settings.sh");
    const answer = withFindingSentence({
      success: false,
      reason: "retrodeck_finding",
      message: "Problem with RetroDECK: roots-assumed",
      finding,
      source: "emudeck",
    });

    expect(answer.message).toBe(
      "EmuDeck: its settings file /h/settings.sh does not name its BIOS folder, so Tender does not use it.",
    );
  });
});

describe("a settings file whose version alone cannot be read", () => {
  const version = { code: "marker-invalid", data: { path: "/h/retrodeck.json", key: "version" } };
  const sentence =
    "RetroDECK: its settings file /h/retrodeck.json holds no version Tender can read; its folders are still read from it.";

  it("says its folders are still read from it", () => {
    expect(findingSentence("retrodeck", version)).toBe(sentence);
  });

  it("shows on the source's card only, not on Main", () => {
    expect(findingIsBanner(version)).toBe(false);
    expect(texts({ answering: "retrodeck", sources: [source({ findings: [version] })] })).toEqual([]);
    expect(sourceRowLines(source({ findings: [version] }))).toEqual([{ tone: "warning", text: sentence }]);
  });

  it("keeps the damaged-file sentence, and Main's notice, for any other key", () => {
    const paths = { code: "marker-invalid", data: { path: "/h/retrodeck.json", key: "paths.bios_path" } };

    expect(findingIsBanner(paths)).toBe(true);
    expect(findingSentence("retrodeck", paths)).toBe(
      `RetroDECK: its settings file /h/retrodeck.json is damaged, so Tender cannot tell where its folder, BIOS folder and saves folder are.${REPAIR}`,
    );
  });
});
