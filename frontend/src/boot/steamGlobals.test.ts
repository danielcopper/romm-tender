/**
 * The drift lock between Tender's React globals and Decky Loader's.
 *
 * On a machine carrying both, one program's interface can render through what the
 * other installed; which way round is on `decky-globals-block.txt`. That makes
 * this a cross-project invariant with no diff that shows both halves:
 * `steamGlobals.ts` is ours, `decky-globals-block.txt` is upstream's, and nothing
 * but this file holds them against each other.
 *
 * What it compares is the SEARCH PREDICATES, because they are the shape: two
 * searches reading different properties answer with different modules, and a
 * different React is what breaks Decky's interface. Everything else in the two
 * files — the wait, the logging, the report — may differ freely and does.
 *
 * **Both sides are read as TEXT, including ours.** Reading our own predicates
 * back through `Function.prototype.toString` would compare whatever the test
 * transform emitted rather than what a reviewer sees. Reading the file keeps the
 * two sides symmetric: one extractor, applied twice.
 *
 * A failure here is not a test to fix. It means one of the two has moved, and
 * which one is the question to answer before anything is edited.
 */

import { readFileSync } from "node:fs";

import { afterEach, describe, expect, it, vi } from "vitest";

// The finder and the maps are the package's own; only the walk over Steam's
// module scripts is replaced, by one that hands the maps what a test names.
vi.mock("@decky/ui/dist/module-system", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@decky/ui/dist/module-system")>()),
  initModules: vi.fn(),
}));

// The Vitest root, which is this package's directory. `import.meta.url` is not a
// `file:` URL under the happy-dom environment, so `fileURLToPath` throws on it —
// the same reason `test-utils/componentSources.ts` resolves its root this way.
const BOOT_DIR = `${process.cwd()}/src/boot`;

/**
 * A source file with its comments removed, so the lock reads what the compiler
 * reads.
 *
 * Without this the extractors below search prose: a comment that spells out the
 * shape it is describing — and the one above the JSX stand-in does exactly that,
 * because the hole it warns about is worth naming — is found before the code and
 * compared as if it were the code. That is not a hypothetical; it is what this
 * helper was added for.
 *
 * The rule is narrow and stated because a general JavaScript comment stripper is
 * not: block comments, plus lines whose first non-space characters are `//`.
 * Both files satisfy it — every `//` comment in either starts its own line, and
 * the only `//` that does not (`https://` in the pinned file's provenance
 * header) is outside the markers.
 */
const withoutComments = (source: string): string =>
  source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^[ \t]*\/\/.*$/gm, "");

const PINNED = withoutComments(readFileSync(`${BOOT_DIR}/decky-globals-block.txt`, "utf8"));
const OURS = withoutComments(readFileSync(`${BOOT_DIR}/steamGlobals.ts`, "utf8"));

const BEGIN = "--- BEGIN decky-loader frontend/src/index.ts (globals block) ---";
const END = "--- END decky-loader frontend/src/index.ts (globals block) ---";

/** Decky's block, exactly as pinned — the text between the two markers. */
function pinnedBlock(): string {
  const from = PINNED.indexOf(BEGIN);
  const to = PINNED.indexOf(END);
  if (from < 0 || to < 0) throw new Error("decky-globals-block.txt has lost its markers");
  return PINNED.slice(from + BEGIN.length, to);
}

/**
 * Every module-search argument in *source*, in order.
 *
 * Parentheses are balanced rather than matched by a regex: the JSX predicate
 * contains three nested pairs of its own, so a lazy regex stops inside the first
 * of them and a greedy one swallows the next call whole.
 *
 * The marker has no leading dot, which is what lets one extractor read both
 * files: Decky calls the finder off its namespace import and we call it bare.
 */
function searchPredicates(source: string): string[] {
  const found: string[] = [];
  const marker = "findModule(";
  for (let at = source.indexOf(marker); at >= 0; at = source.indexOf(marker, at + 1)) {
    let depth = 1;
    let cursor = at + marker.length;
    const start = cursor;
    while (cursor < source.length && depth > 0) {
      if (source[cursor] === "(") depth += 1;
      else if (source[cursor] === ")") depth -= 1;
      cursor += 1;
    }
    if (depth !== 0) throw new Error(`unbalanced module search at index ${at}`);
    found.push(source.slice(start, cursor - 1));
  }
  return found;
}

/**
 * Two predicates spelled the same way, whatever whitespace each carries.
 *
 * Collapsing whitespace is the ONLY licence taken, and it is needed because each
 * file is Prettier's wrapping of a different line length. Nothing else is
 * normalised: a renamed parameter, a reordered clause, or a `&&` turned into a
 * `?.` is drift, and is meant to fail.
 */
const canonical = (text: string): string => text.replace(/\s+/g, " ").trim();

describe("the React globals Tender installs", () => {
  it("searches for the same four things as Decky Loader, in the same order", () => {
    // Asserted as whole arrays rather than entry by entry, because the ORDER is
    // part of the claim: Decky's second ReactDOM search is a fallback behind the
    // first, and a build where they swapped would answer with the other module.
    expect(searchPredicates(OURS).map(canonical)).toEqual(searchPredicates(pinnedBlock()).map(canonical));
  });

  it("finds four searches in each file, so an extraction that stopped working cannot pass", () => {
    // Without this, a marker block or a call spelling that stopped matching
    // would yield two empty lists, the comparison above would pass, and the lock
    // would retire itself in silence.
    expect(searchPredicates(pinnedBlock())).toHaveLength(4);
    expect(searchPredicates(OURS)).toHaveLength(4);
  });

  it("assigns each search's answer to the same global Decky assigns it to", () => {
    // The predicates being identical is not enough on its own: a bundle that
    // searched the same way and put ReactDOM's answer on `SP_REACT` would pass
    // the comparison above and hand Decky the wrong module.
    // The trailing `[^=]` is what keeps a comparison out: `??=` and `=` are
    // assignments, `==` and `===` are not, and the two spellings differ only in
    // what follows.
    const assignments = (source: string) =>
      [...source.matchAll(/(SP_(?:REACTDOM|REACT|JSX))\s*\?{0,2}=[^=]/g)].map((match) => match[1]);
    expect(new Set(assignments(pinnedBlock()))).toEqual(new Set(["SP_REACT", "SP_REACTDOM", "SP_JSX"]));
    expect(new Set(assignments(OURS))).toEqual(new Set(assignments(pinnedBlock())));
  });

  it("builds the JSX stand-in out of the same keys, aliased the same way", () => {
    // When ours runs first, this object IS what Decky's own components are
    // compiled against, so its shape is as load-bearing as the predicates.
    // Two things are stripped before comparing, and neither is part of the
    // shape: optional chaining, which says what happens when the search MISSED
    // and is the start-up check's question rather than this object's; and
    // whatever each file calls the window, since ours reaches it through a
    // locally-typed view and Decky's through the global.
    const standIn = (source: string): Record<string, string> => {
      const match = /\{\s*jsx:[\s\S]*?\}/.exec(source);
      if (!match) throw new Error("no JSX stand-in found in the source");
      const body = canonical(match[0])
        .slice(1, -1)
        .replace(/\?\./g, ".")
        .replace(/\b(?:window|w)\.(?=SP_)/g, "");
      return Object.fromEntries(
        body
          .split(",")
          .map((entry) => entry.trim())
          .filter(Boolean)
          .map((entry) => [entry.slice(0, entry.indexOf(":")).trim(), entry.slice(entry.indexOf(":") + 1).trim()]),
      );
    };
    const theirs = standIn(pinnedBlock());
    expect(Object.keys(theirs).sort()).toEqual(["Fragment", "jsx", "jsxs"]);
    // The aliasing itself, stated rather than assumed: `jsxs` takes `jsx`'s
    // value, which is the whole reason the stand-in exists.
    expect(theirs.jsxs).toBe(theirs.jsx);
    expect(standIn(OURS)).toEqual(theirs);
  });
});

/**
 * What `installGlobals` actually DOES, as against what its source says.
 *
 * The lock above compares text, which is the only way to compare against a file
 * that is not ours. These run the function, and OUR predicates with it, over the
 * modules a test names.
 */
describe("installing the globals", () => {
  /** Everything this module reads off or writes to the window. */
  const TOUCHED = [
    "SP_REACT",
    "SP_REACTDOM",
    "SP_JSX",
    "DFL",
    "__TENDER_INSTALL_GLOBALS",
    "__TENDER_STEAM_MODULES",
  ] as const;
  const win = () => window as unknown as Record<string, unknown>;
  const read = (name: string) => win()[name];

  const REACT = { Component: 1, PureComponent: 1, useLayoutEffect: 1, Fragment: "the-fragment", version: "19.1.1" };
  const REACT_DOM = { createPortal: 1, createRoot: 1 };
  const JSX = { jsx: "the-jsx", jsxs: "the-jsxs" };

  const resolveScope = vi.fn(async (_declared: unknown, file?: string) => ({ object: { from: file } }));

  /**
   * Load a fresh copy of the module with `window` carrying exactly `state` and
   * Steam holding exactly `steamModules`, one file each.
   */
  async function install(
    state: Record<string, unknown>,
    steamModules: Record<string, unknown>[],
    walked: readonly string[] = [],
  ) {
    for (const key of TOUCHED) delete win()[key];
    Object.assign(window, state);
    vi.resetModules();
    const system = await import("@decky/ui/dist/module-system");
    // `vi.resetModules` keeps the original behind the mock, and its maps with it.
    system.modules.clear();
    system.moduleScopes.clear();
    system.processedModules.length = 0;
    vi.mocked(system.initModules).mockImplementation(async (resolve) => {
      system.processedModules.push(...walked);
      for (const [at, module] of steamModules.entries()) {
        const file = `chunk-${at}.js`;
        system.modules.set(file, module);
        system.moduleScopes.set(file, (await resolve(module, file))?.object);
      }
    });
    const module = await import("./steamGlobals");
    return module.installGlobals(resolveScope, () => ["chunk-9.js"]);
  }

  afterEach(() => {
    for (const key of TOUCHED) delete win()[key];
  });

  it("leaves all three alone when they are already set, and says Decky set them", async () => {
    const theirs = { SP_REACT: { version: "19.1.1" }, SP_REACTDOM: {}, SP_JSX: {} };
    const report = await install({ ...theirs, DFL: {} }, [REACT, REACT_DOM, JSX]);
    expect(report.alreadyPresent).toBe(true);
    expect(report.source).toBe("decky");
    expect(report.reactVersion).toBe("19.1.1");
    expect(win().SP_REACT).toBe(theirs.SP_REACT);
    expect(win().SP_REACTDOM).toBe(theirs.SP_REACTDOM);
    expect(win().SP_JSX).toBe(theirs.SP_JSX);
  });

  it("does not name Decky when Decky's own namespace is absent", async () => {
    const report = await install({ SP_REACT: {}, SP_REACTDOM: {}, SP_JSX: {} }, []);
    expect(report.source).toBe("unknown");
  });

  it("finds all three among Steam's modules on a client without webpackChunksteamui", async () => {
    expect("webpackChunksteamui" in window).toBe(false);
    const report = await install({}, [{ unrelated: 1 }, REACT, REACT_DOM, JSX]);

    expect(win().SP_REACT).toBe(REACT);
    expect(win().SP_REACTDOM).toBe(REACT_DOM);
    // A module that already carries `jsxs` is used as it stands — no stand-in.
    expect(win().SP_JSX).toBe(JSX);
    expect(report).toMatchObject({
      alreadyPresent: false,
      source: "tender",
      installed: { SP_REACT: true, SP_REACTDOM: true, SP_JSX: true },
      reactVersion: "19.1.1",
    });
  });

  it.each([
    ["installs them", {}],
    ["finds them set", { SP_REACT: {}, SP_REACTDOM: {}, SP_JSX: {} }],
  ])("leaves the panel Steam's modules and their scopes where it %s", async (_which, globals) => {
    await install(globals, [REACT, REACT_DOM]);

    const left = read("__TENDER_STEAM_MODULES") as Record<"modules" | "moduleScopes", Map<string, unknown>> & {
      unreadFiles: string[];
    };
    expect(left.unreadFiles).toEqual(["chunk-9.js"]);
    expect([...left.modules]).toEqual([
      ["chunk-0.js", REACT],
      ["chunk-1.js", REACT_DOM],
    ]);
    expect([...left.moduleScopes]).toEqual([
      ["chunk-0.js", { from: "chunk-0.js" }],
      ["chunk-1.js", { from: "chunk-1.js" }],
    ]);
  });

  it("names the modules whose import failed to its caller, and not to the panel", async () => {
    const walked = ["https://steamloopback.host/chunk-0.js", "https://steamloopback.host/lost.js"];
    const report = await install({}, [REACT, REACT_DOM, JSX], walked);

    expect(report.notImported).toEqual(["https://steamloopback.host/lost.js"]);
    expect(read("__TENDER_STEAM_MODULES")).toMatchObject({ unreadFiles: ["chunk-9.js"] });
  });

  it("falls back to the second ReactDOM search when the first finds nothing", async () => {
    // React 19 moved `createRoot` off the module the first predicate matches, so
    // this is the branch that answers on a current Steam rather than a spare one.
    const reactDom = { createPortal: 1, __DOM_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE: 1 };
    await install({}, [REACT, reactDom, JSX]);
    expect(win().SP_REACTDOM).toBe(reactDom);
  });

  it("aliases jsx into jsxs when Steam's JSX module carries only the one", async () => {
    // The stand-in Decky builds, built the same way: one program's interface can
    // render through what the other installed.
    await install({}, [REACT, REACT_DOM, { jsx: "the-only-one" }]);
    expect(win().SP_JSX).toEqual({ jsx: "the-only-one", jsxs: "the-only-one", Fragment: "the-fragment" });
  });

  it("leaves SP_JSX unset when the search finds nothing, rather than a hollow stand-in", async () => {
    // A stand-in built from a module that was never found is a perfectly truthy
    // object, so the report the injector gates on would say SP_JSX was installed.
    const report = await install({}, [REACT, REACT_DOM]);

    expect(read("SP_JSX")).toBeUndefined();
    expect(report.installed).toEqual({ SP_REACT: true, SP_REACTDOM: true, SP_JSX: false });
  });
});
