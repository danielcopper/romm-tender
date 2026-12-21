import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

import commonjs from "@rollup/plugin-commonjs";
import { nodeResolve } from "@rollup/plugin-node-resolve";
import externalGlobals from "rollup-plugin-external-globals";
import ts from "typescript";

import { chunkPackageBytes } from "./scripts/package-budgets.mjs";

// The three globals Steam's own React lives under. They are not Steam's doing —
// Decky's loader installs them, and so does `src/boot/steamGlobals.ts`, which is
// why one of the builds below exists only to produce that bootstrap.
const STEAM_REACT_GLOBALS = {
  react: "SP_REACT",
  "react/jsx-runtime": "SP_JSX",
  "react-dom": "SP_REACTDOM",
};

// Beside a running Decky the package is Decky's, its module system included: the
// package's index re-exports that whole, so one global answers both.
const DECKY_UI_GLOBALS = {
  "@decky/ui": "DFL",
  "@decky/ui/dist/module-system": "DFL",
};

// The build output belongs to the REPOSITORY, not to this package: the backend
// serves it as `<code_dir>/dist` and must not know how the frontend arranges
// itself internally — see `static_root` in `backend/main.py`, whose comment
// refuses that direction in its own words. Emptying it is the `build` script's
// job (`rm -rf ../dist && rollup -c`), not this file's.
const OUT_DIR = "../dist";

// TREE-SHAKING.
//
// `@decky/ui` declares `"sideEffects": false` in its manifest and then runs its
// searches at module scope, over maps the panel's first import fills. A bundler
// that acted on the manifest could move or drop any of it, and the consequence
// would not be a build error: a search answers `undefined`, the panel renders
// holes, and the start-up check reports a Steam client update that never
// happened.
//
// What guards it is an assertion on the ARTEFACT rather than a setting here:
// `frontend/scripts/check-bundle-shape.mjs` fails when a bundle that has to carry
// the package does not, when the coexistence bundle does, and when the standalone
// panel searches before it has taken Steam's modules. It is a step of its own
// (`pnpm check:bundle`, run after `pnpm build` by the gate and by CI) rather than
// part of this build — `pnpm build` is `rm -rf ../dist && rollup -c` and this file
// has no say in what runs next.

/**
 * Ship `@decky/ui`'s licence beside the bundle that carries its code.
 *
 * Bundling the package makes this project a DISTRIBUTOR of it, and it is
 * LGPL-2.1: the licence text travels with the work.
 *
 * **Two of the three builds ship the package's code**, not one: `dist/index.js`
 * carries the components, and `dist/globals.js` carries its module system.
 * The coexistence bundle carries none of it — it takes the package from Decky's
 * own copy — so it is the one build a notice would be a false claim on.
 *
 * The emission hangs off the standalone build for a reason of arrangement
 * rather than of licensing: all three builds write into one `dist/`, so one
 * copy covers the directory whichever of them produced it. Hanging it off a
 * build that ships none of the code would be the mistake; hanging it off one of
 * the two that do is enough while they share an output directory, and that
 * premise is what a later change serving `globals.js` on its own would break.
 *
 * `THIRD-PARTY-NOTICES.md` at the repository root names the package, says where
 * its source is and what the reader may do with it; this is the text itself,
 * verbatim and untouched.
 */
const shipDeckyUiLicence = () => ({
  name: "ship-decky-ui-licence",
  writeBundle() {
    mkdirSync(OUT_DIR, { recursive: true });
    copyFileSync("node_modules/@decky/ui/LICENSE", `${OUT_DIR}/LICENSE-@decky-ui.txt`);
  },
});

const BUNDLE_KIND_MODULE = "virtual:tender-bundle-kind";

/**
 * Tell a panel bundle which of the two it is.
 *
 * `src/boot/searchingCopy.ts` needs the answer to say whose copy of `@decky/ui`
 * ran a search that came back empty — ours in the standalone bundle, Decky
 * Loader's in the coexistence one — and the two repairs are different programs.
 * It is a BUILD fact, so the build states it: a runtime probe would read
 * `typeof DFL !== "undefined"`, which is also true of a standalone bundle loaded
 * on a machine where Decky happens to be running, and the page would then credit
 * Decky's copy with work our own copy did.
 *
 * A virtual module rather than `@rollup/plugin-replace`, which was the other
 * candidate: it is one dependency fewer, and a build that lost this plugin SAYS
 * SO. Measured against rollup 4.63.1, such a build exits 0 and emits the
 * artefact — but it prints `(!) Unresolved dependencies` and leaves the bare
 * `import { BUNDLE_KIND } from "virtual:tender-bundle-kind"` standing at the top
 * of it, where a token left unreplaced is a free identifier nothing says a word
 * about. Both break on a device, and the difference is that one of them is
 * visible before it gets there. The React bootstrap build below deliberately
 * does NOT carry the plugin — it is neither of the two panel bundles, so it has
 * no answer to give, and nothing in its import graph asks for one.
 *
 * `frontend/scripts/check-bundle-shape.mjs` asserts the stamp on each artefact,
 * because a warning rollup prints and an exit code of 0 is not what stops a
 * wrong bundle from shipping.
 */
const stampBundleKind = (kind) => ({
  name: "stamp-bundle-kind",
  resolveId: (id) => (id === BUNDLE_KIND_MODULE ? `\0${BUNDLE_KIND_MODULE}` : null),
  load: (id) => (id === `\0${BUNDLE_KIND_MODULE}` ? `export const BUNDLE_KIND = ${JSON.stringify(kind)};` : null),
});

const DESKTOP_SURFACE_MODULE = "virtual:tender-desktop-surface";

/**
 * Tell a panel bundle whether the desktop surface is in it.
 *
 * The start-up checks ask after what only the desktop surface reaches — its
 * Steam internals and its `ReactClient` search — only in the build that
 * carries that surface (`pnpm build:desktop`); every other build answers
 * `false`, and `frontend/scripts/check-bundle-shape.mjs` holds the release
 * bundles to that. It is a build fact for the reason
 * {@link stampBundleKind} gives.
 */
const stampDesktopSurface = (desktopSurface) => ({
  name: "stamp-desktop-surface",
  resolveId: (id) => (id === DESKTOP_SURFACE_MODULE ? `\0${DESKTOP_SURFACE_MODULE}` : null),
  load: (id) =>
    id === `\0${DESKTOP_SURFACE_MODULE}` ? `export const DESKTOP_SURFACE = ${JSON.stringify(desktopSurface)};` : null,
});

const DESKTOP_SOURCE_DIR = `${path.resolve("src", "desktop")}${path.sep}`;

/**
 * Where the desktop surface is not in the build, its modules are declared free
 * of side effects, so that one the start-up check imports for its dev-build
 * entry (`src/desktop/desktopWindow.ts`, whose search runs at module scope) is
 * left out once the stamp has folded that entry away. Rollup keeps a module
 * whose top level calls anything, used or not, so the stamp alone would ship
 * the search in every release.
 */
const withoutDesktopSideEffects = (id) => !id.startsWith(DESKTOP_SOURCE_DIR);

// Not in `dist/`: docs/architecture/frontend-bundles.md, "Third-party package budgets".
const PACKAGE_RECORD = "bundle-packages.json";

// `rollup -c` evaluates this file once and runs the three builds in turn, so the
// record holds this run's builds only, and each build rewrites it with all of
// them so far.
const packageRecord = {};

/**
 * Record how many bytes each third-party package puts into this build's bundle,
 * with the digest of the bundle as written so that `check-package-budgets.mjs`
 * can refuse a record older than `dist/`.
 */
const recordPackageBytes = () => ({
  name: "record-package-bytes",
  writeBundle({ file }, bundle) {
    const name = path.basename(file);
    packageRecord[name] = {
      sha256: createHash("sha256").update(readFileSync(file)).digest("hex"),
      packages: chunkPackageBytes(bundle[name].modules),
    };
    writeFileSync(PACKAGE_RECORD, `${JSON.stringify(packageRecord, null, 2)}\n`);
  },
});

const DIAGNOSTIC_FORMAT = {
  getCanonicalFileName: (fileName) => fileName,
  getCurrentDirectory: ts.sys.getCurrentDirectory,
  getNewLine: () => ts.sys.newLine,
};

const failOn = (diagnostics) => {
  if (diagnostics.length > 0) throw new Error(ts.formatDiagnostics(diagnostics, DIAGNOSTIC_FORMAT));
};

const readCompilerOptions = () => {
  const tsconfig = path.resolve("tsconfig.json");
  const { config, error } = ts.readConfigFile(tsconfig, ts.sys.readFile);
  failOn(error ? [error] : []);
  const { options, errors } = ts.parseJsonConfigFileContent(config, ts.sys, path.dirname(tsconfig));
  failOn(errors);
  return options;
};

const COMPILER_OPTIONS = readCompilerOptions();

const SOURCE_DIR = path.resolve("src") + path.sep;

const isOurTypeScript = (id) => id.startsWith(SOURCE_DIR) && /\.tsx?$/.test(id) && !id.endsWith(".d.ts");

/**
 * TypeScript to JavaScript one file at a time. What fails the build and what
 * checks types instead: `docs/contributing/development.md`, "Building".
 *
 * `ts.transpileModule` sees only the file it is handed, and that is the point.
 * The obvious alternative, `@rollup/plugin-typescript`, compiles the whole
 * program (parse, check, emit) through a watch program even for a one-shot
 * build, and that compile is nearly all of every bundle's time — for a type
 * check that plugin only prints as a warning.
 *
 * What only the whole program knows is out of its reach, and the one case that
 * matters is not silent: a re-export of a name that is only a type stays in the
 * output, and Rollup refuses it as a missing export. `export type { … }` says
 * what a single file cannot know.
 *
 * Whether to emit a source map is decided here rather than read off
 * `output.sourcemap`, because `transform` runs before any output exists — one
 * build can be written to several outputs.
 */
const transpileTypeScript = ({ sourcemap }) => {
  const compilerOptions = { ...COMPILER_OPTIONS, sourceMap: sourcemap };
  return {
    name: "transpile-typescript",
    resolveId(importee, importer) {
      if (!importer || !isOurTypeScript(importer)) return null;
      const { resolvedModule } = ts.resolveModuleName(importee, importer, compilerOptions, ts.sys);
      const resolved = resolvedModule && path.normalize(resolvedModule.resolvedFileName);
      return resolved && isOurTypeScript(resolved) ? resolved : null;
    },
    transform(code, id) {
      if (!isOurTypeScript(id)) return null;
      const { outputText, sourceMapText, diagnostics } = ts.transpileModule(code, {
        compilerOptions,
        fileName: id,
        reportDiagnostics: true,
      });
      const errors = diagnostics.filter((diagnostic) => diagnostic.category === ts.DiagnosticCategory.Error);
      if (errors.length > 0) {
        const message = errors
          .map((error) => `TS${error.code}: ${ts.flattenDiagnosticMessageText(error.messageText, "\n")}`)
          .join("\n");
        this.error(message, errors[0].start);
      }
      return { code: outputText, map: sourceMapText ? JSON.parse(sourceMapText) : null };
    },
  };
};

const plugins = ({ sourcemap }) => [
  transpileTypeScript({ sourcemap }),
  commonjs(),
  nodeResolve({ browser: true }),
  externalGlobals(STEAM_REACT_GLOBALS),
];

// `context: "window"` is Steam's: a bundle evaluated through `import()` in the
// SharedJSContext has no module `this`, and a dependency reading top-level
// `this` expecting the global object would see `undefined`.
const build = ({ input, file, external, bundleKind, desktopSurface = false, extraPlugins = [], sourcemap }) => ({
  input,
  external,
  context: "window",
  plugins: [
    ...(bundleKind ? [stampBundleKind(bundleKind), stampDesktopSurface(desktopSurface)] : []),
    ...plugins({ sourcemap }),
    ...extraPlugins,
    recordPackageBytes(),
  ],
  ...(desktopSurface ? {} : { treeshake: { moduleSideEffects: withoutDesktopSideEffects } }),
  output: { file: `${OUT_DIR}/${file}`, format: "esm", sourcemap },
});

export const configure = ({ sourcemap, desktopSurface = false }) => [
  // The React bootstrap. Its own bundle, and that is load-bearing rather than
  // tidy: `@decky/ui`'s component half reads React internals while its modules
  // evaluate, so it cannot be in the import graph of the module that creates the
  // globals — ESM evaluates the whole graph before any body runs. It imports only
  // `@decky/ui/dist/module-system`, the machinery without the components.
  build({
    input: "./src/boot/steamGlobals.ts",
    file: "globals.js",
    external: Object.keys(STEAM_REACT_GLOBALS),
    sourcemap,
  }),

  // STANDALONE — `@decky/ui` bundled. The normal case: no Decky Loader running.
  build({
    input: "./src/index.tsx",
    file: "index.js",
    external: Object.keys(STEAM_REACT_GLOBALS),
    bundleKind: "standalone",
    desktopSurface,
    extraPlugins: [shipDeckyUiLicence()],
    sourcemap,
  }),

  // COEXISTENCE — `@decky/ui` taken from Decky's already-loaded copy through the
  // `DFL` global, and with it the modules Decky has already resolved. Why a second
  // copy never goes in beside a running Decky is on
  // `docs/architecture/frontend-bundles.md`, "Two panel bundles".
  //
  // WHICH of the two is loaded is the injector's decision and is not made here;
  // what is made here is the pair, and two file names to tell them apart.
  build({
    input: "./src/index.tsx",
    file: "index-coexistence.js",
    external: [...Object.keys(STEAM_REACT_GLOBALS), ...Object.keys(DECKY_UI_GLOBALS)],
    bundleKind: "coexistence",
    desktopSurface,
    extraPlugins: [externalGlobals(DECKY_UI_GLOBALS)],
    sourcemap,
  }),
];

export default configure({ sourcemap: false });
