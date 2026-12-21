/**
 * What the patch handler does to a tab array — the half of the entry a test can
 * reach.
 *
 * `syncEntry` is what every render pass of Steam's Quick Access menu calls, and
 * it is the whole of the handler's effect: everything above it is `@decky/ui`
 * walking Steam's live React tree to find the array, which exists nowhere in
 * this environment. So these cases drive it with arrays of their own, and what
 * they establish is what a render pass does to a tab array — added once, added
 * again to a replacement array, and put above Decky's entries or last on every
 * pass, as the setting and the array say.
 *
 * **What they cannot establish** is that the handler is ever called: that the
 * renderers are found, patched, and hand back a tree the resolver can walk was
 * measured on the device in #1897 and is on this cut's device list. A suite that
 * faked those out would be asserting against a tree it wrote itself.
 */

import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { buildEntry, syncEntry, TENDER_TAB_KEY, type QuickAccessTabEntry } from "./quickAccessEntry";
import { PanelErrorBoundary } from "../shared/PanelErrorBoundary";
import { panelFailureCard } from "./PanelFailureCard";
import type { PanelDefinition } from "../api/host";

// The class map comes from `@decky/ui`, so the suite-wide `@decky/ui` stub answers
// `undefined` for it. A getter lets one case hand the entry a map and the next
// take it away again, which a plain value fixed at mock time could not.
const probe = vi.hoisted(() => ({ classes: undefined as Record<string, string> | undefined }));
vi.mock("../utils/deckyUiInternals", () => ({
  get quickAccessMenuClasses() {
    return probe.classes;
  },
}));

/** An entry shaped the way the installer builds it, with stand-ins for its three nodes: `syncEntry` renders none. */
const tenderEntry = (): QuickAccessTabEntry => ({
  key: TENDER_TAB_KEY,
  title: "Tender",
  tab: null,
  panel: null,
  tender: true,
});

/** Steam's own entry, or another provider's: no marker Tender reads. */
const foreign = (key: string | number) => ({ key, title: String(key), tab: null, panel: null });

/** An entry the way Decky Loader's tabs hook pushes one: a numeric key and the `decky` marker. */
const decky = (key: number | string = 999) => ({ key, title: "Decky", tab: null, panel: null, decky: true });

const keys = (tabs: unknown[]) => tabs.map((tab) => (tab as { key: string | number }).key);

describe("syncEntry", () => {
  it("adds the entry once, directly above Decky's, under above_decky", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("notifications"), foreign("friends"), decky()];

    syncEntry(tabs, entry, "above_decky");

    expect(keys(tabs)).toEqual(["notifications", "friends", TENDER_TAB_KEY, 999]);
  });

  it("goes above the first of several entries Decky marked, so all of them stay below", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("notifications"), decky(999), foreign("friends"), decky("another")];

    syncEntry(tabs, entry, "above_decky");

    expect(keys(tabs)).toEqual(["notifications", TENDER_TAB_KEY, 999, "friends", "another"]);
  });

  it("goes last under above_decky when no entry carries Decky's marker", () => {
    // An entry KEYED like Decky's but unmarked is not Decky's: the marker is
    // what its own guard counts by, and the only thing read here.
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("notifications"), foreign(999), foreign("friends")];

    syncEntry(tabs, entry, "above_decky");

    expect(keys(tabs)).toEqual(["notifications", 999, "friends", TENDER_TAB_KEY]);
  });

  it("goes last below Decky's entry when asked to", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("notifications"), decky(), foreign("friends")];

    syncEntry(tabs, entry, "below_decky");

    expect(keys(tabs)).toEqual(["notifications", 999, "friends", TENDER_TAB_KEY]);
  });

  it("goes last below with no Decky entry too", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("notifications"), foreign("friends")];

    syncEntry(tabs, entry, "below_decky");

    expect(keys(tabs)).toEqual(["notifications", "friends", TENDER_TAB_KEY]);
  });

  it("moves the entry back above Decky's when a later pass finds it elsewhere", () => {
    // Whoever patches last pushes last, and anything else may move an entry
    // between passes; the placement is re-asserted on every pass.
    const entry = tenderEntry();
    const below: unknown[] = [foreign("notifications"), decky(), foreign("friends"), entry];
    const top: unknown[] = [entry, foreign("notifications"), decky(), foreign("friends")];

    syncEntry(below, entry, "above_decky");
    syncEntry(top, entry, "above_decky");

    expect(keys(below)).toEqual(["notifications", TENDER_TAB_KEY, 999, "friends"]);
    expect(keys(top)).toEqual(["notifications", TENDER_TAB_KEY, 999, "friends"]);
  });

  it("moves the entry back to the end when a later pass finds it higher up and the setting is below", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [entry, decky(), foreign("friends")];

    syncEntry(tabs, entry, "below_decky");

    expect(keys(tabs)).toEqual([999, "friends", TENDER_TAB_KEY]);
  });

  it("follows a changed setting at the next pass over the same array", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("notifications"), decky()];

    syncEntry(tabs, entry, "above_decky");
    syncEntry(tabs, entry, "below_decky");

    expect(keys(tabs)).toEqual(["notifications", 999, TENDER_TAB_KEY]);
  });

  it("adds nothing on a second pass over the same array", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [decky()];

    syncEntry(tabs, entry, "above_decky");
    syncEntry(tabs, entry, "above_decky");
    syncEntry(tabs, entry, "above_decky");

    expect(keys(tabs)).toEqual([TENDER_TAB_KEY, 999]);
  });

  it("recognises an entry it did not put there, by the marker alone", () => {
    // What a re-injection leaves behind: an entry marked as ours, in an array
    // this module has no memory of. The marker is the whole of the idempotence,
    // so it has to answer for an entry that is not the one in hand.
    const tabs: unknown[] = [decky(), tenderEntry()];

    syncEntry(tabs, tenderEntry(), "above_decky");

    expect(tabs.filter((tab) => (tab as { tender?: boolean }).tender)).toHaveLength(1);
  });

  it("puts the entry in a replacement array too", () => {
    // Every Quick Access remount builds a new tabs array. The first one is not
    // held anywhere, so the pass over the second has to add the entry again.
    const entry = tenderEntry();
    const first: unknown[] = [decky()];
    syncEntry(first, entry, "above_decky");

    const second: unknown[] = [decky()];
    syncEntry(second, entry, "above_decky");

    expect(keys(second)).toEqual([TENDER_TAB_KEY, 999]);
    expect(keys(first)).toEqual([TENDER_TAB_KEY, 999]);
  });

  it("leaves the order of everyone else's entries alone", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [foreign("a"), entry, foreign("b"), decky(), foreign("c")];

    syncEntry(tabs, entry, "above_decky");

    expect(keys(tabs)).toEqual(["a", "b", TENDER_TAB_KEY, 999, "c"]);
  });

  it("survives a pass over an array holding nothing at all", () => {
    const entry = tenderEntry();
    const tabs: unknown[] = [];

    syncEntry(tabs, entry, "above_decky");

    expect(keys(tabs)).toEqual([TENDER_TAB_KEY]);
  });

  it("is unbothered by a hole or a primitive in the array", () => {
    // The array is Steam's, read off a prop of a tree we do not own, so the
    // marker tests have to answer for whatever is in it rather than assume objects.
    const entry = tenderEntry();
    const tabs: unknown[] = [entry, null, undefined, 0, "decky", decky()];

    syncEntry(tabs, entry, "above_decky");

    expect(tabs[4]).toBe(entry);
    expect(tabs).toHaveLength(6);
  });
});

describe("buildEntry", () => {
  const definition = (over: Partial<PanelDefinition> = {}): PanelDefinition => ({
    name: "Tender",
    icon: "the-glyph" as unknown as PanelDefinition["icon"],
    content: "the-panel" as unknown as PanelDefinition["content"],
    ...over,
  });

  it("files the entry under Tender's own key and marks it as ours", () => {
    const entry = buildEntry(definition());

    expect(entry.key).toBe(TENDER_TAB_KEY);
    // The marker, not the key, is what a later pass recognises it by.
    expect((entry as unknown as Record<string, unknown>)[TENDER_TAB_KEY]).toBe(true);
  });

  describe("heading", () => {
    afterEach(() => {
      probe.classes = undefined;
    });

    it("draws the definition's name in an element carrying Steam's own heading class", () => {
      // A bare string lands in the panel at body size; Steam's own tabs head
      // theirs larger and bolder through this class. The two readings are in
      // `docs/architecture/qam-panel.md`, The entry.
      probe.classes = { Title: "Title_hash" };

      render(buildEntry(definition({ name: "Another Name" })).title as ReactElement);

      expect(screen.getByText("Another Name")).toHaveClass("Title_hash");
    });

    it("still draws the name when the class map is missing", () => {
      render(buildEntry(definition()).title as ReactElement);

      expect(screen.getByText("Tender")).not.toHaveAttribute("class");
    });
  });

  it("draws the glyph the definition declares rather than one of its own", () => {
    // The start-up-failure branch answers with a different icon, so an entry
    // that chose its own would draw the wrong one on exactly the start-up
    // nothing here can test.
    const icon = "a-different-glyph" as unknown as PanelDefinition["icon"];

    expect(buildEntry(definition({ icon })).tab).toBe(icon);
  });

  it("puts the boundary around the panel and nothing around the glyph", () => {
    const entry = buildEntry(definition());

    expect((entry.panel as { type: unknown }).type).toBe(PanelErrorBoundary);
    expect(entry.tab).toBe("the-glyph");
  });

  it("hands the boundary the Quick Access card, with Reload, as what it draws on a throw", () => {
    const entry = buildEntry(definition());

    expect((entry.panel as { props: { fallback: unknown } }).props.fallback).toBe(panelFailureCard);
  });
});
