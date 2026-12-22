/**
 * The build produces two panel bundles that differ in one thing, and this asserts
 * that they still do.
 *
 * `dist/index.js` carries `@decky/ui` inside it, so it loads where Decky Loader
 * is not running, which is the normal case. `dist/index-coexistence.js` takes the
 * package from a running Decky's already-loaded copy through the `DFL` global; why
 * a second copy never goes in beside one is on
 * `docs/architecture/frontend-bundles.md`, "Two panel bundles".
 *
 * **Neither failure is a build error, which is why this exists.** A standalone
 * bundle that lost the package has `DFL.` reads and nothing to answer them: it
 * throws on the first one, on a machine without Decky, and the build that
 * produced it said nothing. A coexistence bundle that gained the package builds
 * and loads, and is the pairing the injector exists to keep out.
 *
 * It asserts the ARTEFACT rather than a bundler setting, deliberately:
 * `@decky/ui` declares `"sideEffects": false` and then searches Steam's modules
 * at import. A setting is right for one version of Rollup and one version of the
 * package; this check is right for whatever they do next.
 */

import { globSync, readFileSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";

const DIST = new URL("../../dist/", import.meta.url);

/**
 * Strings that exist only inside `@decky/ui`'s own implementation: its logger's
 * and the search predicates its components carry.
 *
 * **None of them is written in any of this project's own `src/**` TypeScript**,
 * comments included — which is what makes them evidence, and is asserted below
 * rather than claimed. A string this project also writes would be found in both
 * bundles and prove nothing about either; that a comment stays out of the artefact
 * rests on a compiler option.
 */
const DECKY_UI_COMPONENTS = [
  "background: #16a085; color: black;",
  "%c @decky/ui %c",
  "shift-children-below",
  "Either closeModal or onCancel should be passed to GenericDialog",
  "bUpdateDisabled",
  "props.bDisableBackgroundDismiss",
  "#ProgressBar_ValueUnknown",
];

/** The same, from its walk over Steam's modules, which only `globals.js` calls. */
const DECKY_UI_WALK = ["Module System Init", "Ignoring module error for", "Ignoring CommonJS module import error for"];

/** How many times *needle* occurs in *text*. */
const count = (text, needle) => text.split(needle).length - 1;

/**
 * Which bundle a bundle says it is, read off the artefact.
 *
 * `rollup.config.js` serves `virtual:tender-bundle-kind` once per panel build
 * with that build's own answer inside, and `src/boot/searchingCopy.ts` turns the
 * answer into the sentence the fallback page prints — our copy of
 * `@decky/ui` searched and missed, or Decky Loader's did. The stamp is asserted
 * here because rollup answers an unresolved import with a WARNING and an
 * external import: a build that lost the plugin would emit a bundle that throws
 * on a device, having said nothing worse than a line nobody reads. A stamp that
 * is simply the wrong one says nothing at all until a user is sent after the
 * wrong program.
 */
const stampedKind = (text) => /const BUNDLE_KIND\w* = "(standalone|coexistence)";/.exec(text)?.[1] ?? null;

/**
 * Whether a panel bundle says the desktop surface is in it, read off the
 * artefact: `true`, `false`, or `null` for a bundle that carries no such stamp.
 *
 * `rollup.config.js` serves `virtual:tender-desktop-surface` per panel build,
 * and the start-up checks ask after what only the desktop surface reaches — its
 * Steam internals and its `ReactClient` search — only where it says `true`
 * (#2509 D12). A release bundle stamped
 * `true` would tell every user about a surface their build does not have.
 */
const stampedDesktopSurface = (text) => {
  const found = /const DESKTOP_SURFACE\w* = (true|false);/.exec(text)?.[1];
  return found === undefined ? null : found === "true";
};

/**
 * What only the desktop surface's own search over Steam's modules spells
 * (`src/desktop/desktopWindow.ts`, the module for `createRoot`): a release
 * bundle carrying it ships the search the stamp is there to leave out.
 */
const DESKTOP_SEARCH = "createRoot";

/** The desktop surface's stamp and search in one release panel bundle, as findings. */
function desktopSurfaceFindings(name, source) {
  const stamp = stampedDesktopSurface(source);
  const found = [];
  if (stamp !== false) {
    found.push(
      `${name} ${stamp === null ? "carries no desktop-surface stamp" : "says the desktop surface is in it"}. ` +
        "A release build carries no desktop surface, so the start-up check would ask after what only that " +
        "surface reaches and tell the user about a surface their build does not have.",
    );
  }
  if (source.includes(DESKTOP_SEARCH)) {
    found.push(
      `${name} carries the desktop surface's search for \`${DESKTOP_SEARCH}\`, which only \`pnpm build:desktop\` ` +
        "may ship.",
    );
  }
  return { stamp, found };
}

/** How a wrong stamp reads in a finding — a stamp naming the other bundle, or none at all. */
const stampSays = (kind) => (kind === null ? "carries no bundle stamp at all" : `says it is the ${kind} bundle`);

/**
 * Does the standalone panel take Steam's modules before anything searches them?
 *
 * Read off the artefact, where a bundle's modules stand in the order they are
 * evaluated: the call that takes the maps has to stand before the first
 * module-scope search, or that search reads an empty map and answers `undefined`
 * for good.
 */
function takesBeforeItSearches(source) {
  const taken = source.search(/^takeSteamModules\(\);$/m);
  const searched = source.search(/^(?:const|let|var) [^=\n]*= (?:find[A-Z]\w*|createVarMapping)\(/m);
  if (taken < 0) return "never takes the modules globals.js left on the window";
  if (searched < 0) return "holds no module-scope search this check can find, so the order it asserts proves nothing";
  return taken < searched ? null : "searches Steam's modules before it has taken them";
}

/** How many of the implementation strings are in *text*. */
const implementationHits = (text) =>
  [...DECKY_UI_COMPONENTS, ...DECKY_UI_WALK].filter((needle) => text.includes(needle));

function read(name) {
  const path = new URL(name, DIST);
  try {
    statSync(path);
  } catch {
    throw new Error(`${name} is missing from dist/ — run the build first; this checks what the build produced.`);
  }
  return readFileSync(path, "utf8");
}

const findings = [];
const report = [];

// The probe list's own premise, asserted rather than trusted.
//
// Each string is evidence only while this project writes none of it: one we also
// write would be in BOTH bundles, so the coexistence bundle's "0 of N" would be a
// finding about our own source rather than about `@decky/ui`. Comments count,
// because a probe that survives only through
// `removeComments` rests on a compiler option instead of on a fact.
//
// What is swept is `src/**/*.{ts,tsx}`, which is what the bundles are built from
// and is therefore the whole of what could contaminate one. It is stated rather
// than rounded up to "under src/": there is one non-TS file there today,
// `boot/decky-globals-block.txt`, and it is upstream Decky source that no bundle
// can reach — so the gap is harmless, and saying so is cheaper than a reader
// discovering the sweep is narrower than the sentence.
{
  const sources = globSync("src/**/*.{ts,tsx}", { cwd: fileURLToPath(new URL("..", import.meta.url)) });
  if (sources.length === 0) {
    findings.push("found no sources under src/ to check the probe strings against — the sweep proves nothing empty.");
  }
  const probes = [...DECKY_UI_COMPONENTS, ...DECKY_UI_WALK];
  const contaminated = new Map();
  for (const relative of sources) {
    const normalized = relative.replace(/\\/g, "/");
    const text = readFileSync(new URL(`../${normalized}`, import.meta.url), "utf8");
    for (const needle of probes) {
      if (text.includes(needle)) contaminated.set(needle, relative);
    }
  }
  // Reported AFTER the loop and from what it found: pushed before it, the line
  // said "none written" two lines above a finding naming one.
  report.push(
    `probe strings: ${probes.length}, ${contaminated.size} also written in ` +
      `src/**/*.{ts,tsx} (${sources.length} files swept)`,
  );
  for (const [needle, where] of contaminated) {
    findings.push(
      `${JSON.stringify(needle)} is a probe string AND is written at ${where}. It would then be found in both ` +
        `bundles, so it is evidence about nothing. Drop it from the list and pick one @decky/ui alone writes.`,
    );
  }
}

// The React bootstrap. It imports `@decky/ui/dist/module-system` and nothing else
// from the package, so it must carry the walk and none of the components — and it
// must never reach for `DFL`, since the whole point of it is the case where
// Decky has not run.
{
  const source = read("globals.js");
  const dfl = count(source, "DFL.");
  const absent = DECKY_UI_WALK.filter((needle) => !source.includes(needle));
  report.push(
    `globals.js: ${Buffer.byteLength(source)} B, ${DECKY_UI_WALK.length - absent.length}/${DECKY_UI_WALK.length} strings of the walk over Steam's modules, ${dfl} DFL.`,
  );
  if (absent.length > 0) {
    findings.push(
      `globals.js is missing ${absent.map((needle) => JSON.stringify(needle)).join(", ")} of @decky/ui's walk over ` +
        "Steam's modules — every search would answer undefined.",
    );
  }
  // It is neither of the two panel bundles, so it has no answer to give and is
  // built without the plugin that serves one.
  if (stampedKind(source) !== null) {
    findings.push(
      `globals.js ${stampSays(stampedKind(source))}. It is the React bootstrap and carries no panel, so a stamp ` +
        "there is an answer to a question nothing in it asks.",
    );
  }
  if (dfl > 0) {
    findings.push(`globals.js reads DFL ${dfl} times — it runs where Decky has not, so nothing would answer.`);
  }
}

// STANDALONE.
{
  const source = read("index.js");
  const absent = DECKY_UI_COMPONENTS.filter((needle) => !source.includes(needle));
  const dfl = count(source, "DFL.");
  const kind = stampedKind(source);
  const desktop = desktopSurfaceFindings("index.js", source);
  findings.push(...desktop.found);
  report.push(
    `index.js (standalone): ${Buffer.byteLength(source)} B, ${DECKY_UI_COMPONENTS.length - absent.length}/${DECKY_UI_COMPONENTS.length} strings of @decky/ui's components, ${dfl} DFL., stamped ${kind ?? "NOTHING"}, desktop surface ${desktop.stamp ?? "UNSTAMPED"}`,
  );
  if (kind !== "standalone") {
    findings.push(
      `index.js ${stampSays(kind)}. It carries its own @decky/ui, so its fallback page must send the user ` +
        "after Tender; stamped the other way it names Decky Loader, whose copy ran none of these searches, and " +
        "unstamped it carries a bare import of a module no browser can resolve and never loads at all.",
    );
  }
  const order = takesBeforeItSearches(source);
  if (order !== null) {
    findings.push(`index.js ${order}: every component would be undefined and the panel would never mount.`);
  }
  if (absent.length > 0) {
    findings.push(
      `index.js is missing ${absent.length} of @decky/ui's implementation strings, so the package is not fully ` +
        `bundled: ${absent.map((needle) => JSON.stringify(needle)).join(", ")}`,
    );
  }
  if (dfl > 0) {
    findings.push(
      `index.js reads DFL ${dfl} times. It is the bundle for a machine with no Decky Loader, so the global that ` +
        `would answer does not exist and the first read throws.`,
    );
  }
}

// COEXISTENCE.
{
  const source = read("index-coexistence.js");
  const hits = implementationHits(source);
  const dfl = count(source, "DFL.");
  const kind = stampedKind(source);
  const desktop = desktopSurfaceFindings("index-coexistence.js", source);
  findings.push(...desktop.found);
  report.push(
    `index-coexistence.js: ${Buffer.byteLength(source)} B, ${hits.length} strings of @decky/ui's, ${dfl} DFL., stamped ${kind ?? "NOTHING"}, desktop surface ${desktop.stamp ?? "UNSTAMPED"}`,
  );
  if (kind !== "coexistence") {
    findings.push(
      `index-coexistence.js ${stampSays(kind)}. Its searches are run by Decky Loader's copy of @decky/ui, so ` +
        "stamped the other way its fallback page sends the user after Tender for a fault in Decky — which " +
        "is breaking Decky's own interface and its other plugins at the same moment.",
    );
  }
  if (hits.length > 0) {
    findings.push(
      `index-coexistence.js carries ${hits.length} of @decky/ui's implementation strings, so a second copy of the ` +
        `package is bundled into it: ${hits.map((needle) => JSON.stringify(needle)).join(", ")}. Beside a running ` +
        `Decky the panel takes the package from Decky's own copy.`,
    );
  }
  if (dfl === 0) {
    findings.push(
      "index-coexistence.js never reads DFL, so it is not taking @decky/ui from Decky's copy — which is the only " +
        "thing that distinguishes it from the standalone bundle.",
    );
  }
}

// The licence that has to travel with the bundled package. Bundling `@decky/ui`
// makes this project a distributor of LGPL-2.1 code, and the text is emitted by
// the standalone build alone — the coexistence bundle distributes none of it.
{
  let licence = "";
  try {
    licence = read("LICENSE-@decky-ui.txt");
  } catch {
    licence = "";
  }
  report.push(`LICENSE-@decky-ui.txt: ${Buffer.byteLength(licence)} B`);
  if (!licence.includes("GNU LESSER GENERAL PUBLIC LICENSE")) {
    findings.push(
      "LICENSE-@decky-ui.txt is missing or is not the LGPL text. dist/index.js carries @decky/ui's code, which " +
        "makes this a distribution of it, and the licence travels with the work.",
    );
  }
}

for (const line of report) console.log(line);

if (findings.length > 0) {
  console.error("\nERROR: the two panel bundles are not the two bundles they are supposed to be.\n");
  for (const finding of findings) console.error(`  - ${finding}`);
  process.exit(1);
}

console.log("OK: the standalone bundle carries @decky/ui, the coexistence bundle takes it from DFL.");
