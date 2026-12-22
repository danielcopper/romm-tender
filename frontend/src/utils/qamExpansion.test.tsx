/**
 * qamExpansion tests — the two levers that widen the QAM panel, and the four
 * paths that have to clear them again.
 *
 * The levers themselves are Steam internals that happy-dom cannot show: no
 * FriendsUI store listens for the message, and no 300 px cap exists to lift. What
 * IS pinnable is everything Tender owns — which message goes out, to which
 * target origin, which selector the injected rule is written against, and that
 * every exit path posts the hide message and drops the stylesheet.
 *
 * `quickAccessMenuClasses` is read once at module scope (the probe answers the
 * same value for the process), so each test loads a fresh copy of the module
 * through `loadQamExpansion` with the probe value it wants, on a client that
 * uses the classes it says.
 */

import { describe, it, expect, vi, beforeEach, afterEach, type MockInstance } from "vitest";
import { render, act } from "@testing-library/react";
import { useRef, useSyncExternalStore, type FC } from "react";

import type { QamWidthInstall } from "./qamWidthPatch";

// --- The QAM's own visibility, backed by a store the tests flip. It keeps its
// own stub rather than taking test-setup.ts's, whose `() => true` cannot drive
// the clear-on-close path. Every first-party import of the module under test
// that reaches Steam is mocked here — this one, installQamWidthPatch,
// deckyUiInternals and steamScopes — so nothing in this graph reaches @decky/ui.
let qamVisible = true;
const visibilityListeners = new Set<() => void>();
const subscribeVisibility = (onChange: () => void) => {
  visibilityListeners.add(onChange);
  return () => {
    visibilityListeners.delete(onChange);
  };
};

vi.mock("./quickAccessVisible", () => ({
  useQuickAccessVisible: () => useSyncExternalStore(subscribeVisibility, () => qamVisible),
}));

// The install of the wrapper on Steam's QAM host reaches Steam's live tree;
// here only what the page does around it is watched.
const installQamWidthPatch = vi.hoisted(() => vi.fn((): QamWidthInstall => "wrapped"));
vi.mock("./installQamWidthPatch", () => ({ installQamWidthPatch }));

const ACTIVE_TAB_CLASS = "ActiveTab_hash";
const TAB_PANEL_CLASS = "TabGroupPanel_hash";
const PROBE_CLASSES = { ActiveTab: ACTIVE_TAB_CLASS, TabGroupPanel: TAB_PANEL_CLASS };

type QamExpansion = typeof import("./qamExpansion");

/**
 * A fresh copy of the module with `classes` as the search's answer.
 * `vi.doMock` rather than a hoisted `vi.mock`: the hoisted factory's result is
 * cached for the file, so both probe outcomes could not be exercised in one run.
 */
async function loadQamExpansion(
  classes: Record<string, string> | undefined,
  inSteam: readonly string[] = Object.values(PROBE_CLASSES),
): Promise<QamExpansion> {
  vi.resetModules();
  vi.doMock("./steamScopes", () => ({
    classInUse: (name: string | undefined) => (name !== undefined && inSteam.includes(name) ? name : undefined),
  }));
  vi.doMock("./deckyUiInternals", () => ({ quickAccessMenuClasses: classes, Tabs: undefined }));
  return await import("./qamExpansion");
}

interface QamFixture {
  host: HTMLElement;
  /** The element the observer has to watch: the parent of the id-bearing panel. */
  panelParent: HTMLElement;
}

/**
 * The QAM shape the hook walks up through: the panel a Quick Access entry
 * renders into, inside the parent Steam marks with `ActiveTab`.
 *
 * `tabPanelClassOn` says which element carries `TabGroupPanel`. On the device it
 * is the panel itself, measured — but `:has()` matches from any ancestor, so a
 * Steam build that moves the class up would leave the CSS working and the DOM
 * walk broken. Both shapes are mounted so the walk is pinned either way.
 */
function mountQamDom(tabPanelClassOn: "panel" | "ancestor" = "panel", doc: Document = document): QamFixture {
  const ancestor = doc.createElement("div");
  const panelParent = doc.createElement("div");
  panelParent.className = ACTIVE_TAB_CLASS;
  const panel = doc.createElement("div");
  panel.id = "quickaccess_content_999";
  const host = doc.createElement("div");

  (tabPanelClassOn === "panel" ? panel : ancestor).className = TAB_PANEL_CLASS;
  panel.appendChild(host);
  panelParent.appendChild(panel);
  ancestor.appendChild(panelParent);
  doc.body.appendChild(ancestor);
  return { host, panelParent };
}

function renderWidePage(mod: QamExpansion, host: HTMLElement) {
  const Page: FC = () => {
    const rootRef = useRef<HTMLDivElement>(null);
    mod.useWideQamPanel(rootRef);
    return <div ref={rootRef} className={mod.WIDE_ROOT_CLASS} />;
  };
  return render(<Page />, { container: host });
}

/** Every stylesheet in `doc` carrying the wide-page rule. */
function wideStyles(markerClass: string, doc: Document = document): HTMLStyleElement[] {
  return [...doc.head.querySelectorAll("style")].filter((el) => el.textContent.includes(markerClass));
}

describe("setQamExpanded", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("names Steam's own expand and hide messages", async () => {
    const { setQamExpanded } = await loadQamExpansion(PROBE_CLASSES);
    const post = vi.spyOn(window, "postMessage").mockImplementation(() => {});

    setQamExpanded(true);
    setQamExpanded(false);

    expect(post.mock.calls).toEqual([
      [{ message: "QamFriendsExpanded" }, window.origin],
      [{ message: "QamFriendsHidden" }, window.origin],
    ]);
  });

  it("passes the window's own origin rather than the literal the spike shipped first", async () => {
    const { setQamExpanded } = await loadQamExpansion(PROBE_CLASSES);

    // The throw below is happy-dom's, not the browser's: Chrome parses a
    // well-formed target origin and then discards the message at delivery when
    // it does not match. So this pins the module against a literal only HERE —
    // on the device the same mistake is silent, and the panel just never widens.
    expect(() => window.postMessage({ message: "QamFriendsExpanded" }, "https://steamloopback.host")).toThrow();
    expect(() => setQamExpanded(true)).not.toThrow();
    expect(() => setQamExpanded(false)).not.toThrow();
  });
});

describe("useWideQamPanel", () => {
  let post: MockInstance<Window["postMessage"]>;

  const lastMessage = () => {
    const { calls } = post.mock;
    return (calls[calls.length - 1]?.[0] as { message: string } | undefined)?.message;
  };

  beforeEach(() => {
    qamVisible = true;
    visibilityListeners.clear();
    installQamWidthPatch.mockReset();
    installQamWidthPatch.mockReturnValue("wrapped");
    post = vi.spyOn(window, "postMessage").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.replaceChildren();
    document.head.replaceChildren();
  });

  it("installs the wrapper on Steam's QAM host on mount and still posts the expand message", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();

    renderWidePage(mod, host);

    expect(installQamWidthPatch).toHaveBeenCalledTimes(1);
    expect(post.mock.calls).toEqual([[{ message: "QamFriendsExpanded" }, window.origin]]);
  });

  it("still posts the expand message and lifts the cap where the install wrapped nothing", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    installQamWidthPatch.mockReturnValue("no-host");
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();

    renderWidePage(mod, host);

    expect(post.mock.calls).toEqual([[{ message: "QamFriendsExpanded" }, window.origin]]);
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(1);
    expect(warn).toHaveBeenCalledTimes(1);
  });

  it("still posts the expand message and lifts the cap where the install throws", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    installQamWidthPatch.mockImplementation(() => {
      throw new Error("no fiber");
    });
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();

    renderWidePage(mod, host);

    expect(post.mock.calls).toEqual([[{ message: "QamFriendsExpanded" }, window.origin]]);
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(1);
    expect((warn.mock.calls[0]?.[1] as Error | undefined)?.message).toBe("no fiber");
  });

  it("tries the install again the next time the page widens after one that wrapped nothing", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    installQamWidthPatch.mockReturnValueOnce("no-host");
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host, panelParent } = mountQamDom();
    renderWidePage(mod, host);

    await act(async () => {
      panelParent.classList.remove(ACTIVE_TAB_CLASS);
    });
    await act(async () => {
      panelParent.classList.add(ACTIVE_TAB_CLASS);
    });

    expect(installQamWidthPatch).toHaveBeenCalledTimes(2);
    expect(lastMessage()).toBe("QamFriendsExpanded");
  });

  it("expands and injects the rule while the page is mounted", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();

    renderWidePage(mod, host);

    expect(lastMessage()).toBe("QamFriendsExpanded");
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(1);
  });

  it("injects the rule into the page's own document, not the one the panel's code runs in", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    // The panel's code runs in the SharedJSContext document; the QAM panel and the wide
    // page's root live in a rendered-UI document. A rule injected into the
    // ambient one would leave the panel expanded and its content still capped,
    // with nothing to show for it.
    const panelDoc = document.implementation.createHTMLDocument("qam");
    const { host } = mountQamDom("panel", panelDoc);

    const { unmount } = renderWidePage(mod, host);

    expect(wideStyles(mod.WIDE_ROOT_CLASS, panelDoc)).toHaveLength(1);
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(0);

    unmount();

    expect(wideStyles(mod.WIDE_ROOT_CLASS, panelDoc)).toHaveLength(0);
  });

  it("watches the parent of the panel's id, not of whatever carries the tab-panel class", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host, panelParent } = mountQamDom("ancestor");

    // Walking to the TabGroupPanel element instead would land a level too high:
    // its parent carries no ActiveTab, so the page would never expand at all.
    renderWidePage(mod, host);

    expect(lastMessage()).toBe("QamFriendsExpanded");

    await act(async () => {
      panelParent.classList.remove(ACTIVE_TAB_CLASS);
    });

    expect(lastMessage()).toBe("QamFriendsHidden");
  });

  it("never expands when the page mounts under an inactive QAM tab", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host, panelParent } = mountQamDom();
    panelParent.classList.remove(ACTIVE_TAB_CLASS);

    // A panel can render on while another QAM tab is active — Steam's tab group
    // decides whether an unselected panel stays mounted — so a wide page can
    // mount here. Expanding and retracting across two renders would flash
    // Steam's own panel open.
    renderWidePage(mod, host);

    expect(post).not.toHaveBeenCalled();
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(0);
  });

  it("clears on unmount", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();
    const { unmount } = renderWidePage(mod, host);

    unmount();

    expect(lastMessage()).toBe("QamFriendsHidden");
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(0);
  });

  it("clears when the QAM tab stops being active, and re-expands when it returns", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host, panelParent } = mountQamDom();
    renderWidePage(mod, host);

    // A QAM tab switch is a class change on the panel's parent, not an unmount:
    // a panel can render on while another QAM tab is active — Steam's tab group
    // decides whether an unselected panel stays mounted — so only the observer
    // sees it.
    await act(async () => {
      panelParent.classList.remove(ACTIVE_TAB_CLASS);
    });

    expect(lastMessage()).toBe("QamFriendsHidden");
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(0);

    await act(async () => {
      panelParent.classList.add(ACTIVE_TAB_CLASS);
    });

    expect(lastMessage()).toBe("QamFriendsExpanded");
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(1);
  });

  it("publishes whether the page's tab is the active one, as a tab switch changes it", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const tab = await import("./owningQamTab");
    const { host, panelParent } = mountQamDom();
    renderWidePage(mod, host);

    expect(tab.getOwningQamTabActive()).toBe(true);

    await act(async () => {
      panelParent.classList.remove(ACTIVE_TAB_CLASS);
    });
    expect(tab.getOwningQamTabActive()).toBe(false);

    await act(async () => {
      panelParent.classList.add(ACTIVE_TAB_CLASS);
    });
    expect(tab.getOwningQamTabActive()).toBe(true);
  });

  it("publishes an inactive tab from the first pass, and the default once the page is gone", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const tab = await import("./owningQamTab");
    const { host, panelParent } = mountQamDom();
    panelParent.classList.remove(ACTIVE_TAB_CLASS);
    const { unmount } = renderWidePage(mod, host);

    expect(tab.getOwningQamTabActive()).toBe(false);

    unmount();

    expect(tab.getOwningQamTabActive()).toBe(true);
  });

  it("clears when the QAM closes", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();
    renderWidePage(mod, host);

    act(() => {
      qamVisible = false;
      for (const listener of visibilityListeners) listener();
    });

    expect(lastMessage()).toBe("QamFriendsHidden");
    expect(wideStyles(mod.WIDE_ROOT_CLASS)).toHaveLength(0);
  });

  it("writes the rule against the probe's tab-panel class when it resolves", async () => {
    const mod = await loadQamExpansion(PROBE_CLASSES);
    const { host } = mountQamDom();
    renderWidePage(mod, host);

    const css = wideStyles(mod.WIDE_ROOT_CLASS)[0]?.textContent ?? "";
    expect(css).toContain(`.${TAB_PANEL_CLASS}:has(.${mod.WIDE_ROOT_CLASS})`);
    expect(css).toContain("max-width: none");
    expect(css).not.toContain("quickaccess_content_");
    // A disabled button is still a focus stop, and Steam's disabled treatment
    // leaves a focus FILL almost nothing to change — so the reader loses their
    // place on a row where one button is disabled. Scoped to a wide page of
    // ours, because it is Steam's own button class.
    expect(css).toContain(`.${mod.WIDE_ROOT_CLASS} button.DialogButton[disabled].gpfocus`);
    expect(css).toContain("outline: outset #fff 2px");
    // A deliberate override of Steam's own styling: its tabbed page reserves
    // 40 px under the content scroller, and that scroller sits inside the box
    // WidePage measured and gave the tab as its height — so the reserve comes
    // out of our page. Scoped to our root, and against the readable class (the
    // reason is on `WIDE_PANEL_CSS`).
    expect(css).toContain(`.${mod.WIDE_ROOT_CLASS} ._TabContentsScroll`);
    expect(css).toContain("padding-bottom: 0");
  });

  it.each([
    ["the package names no class", undefined],
    ["the running client no longer uses the class", PROBE_CLASSES],
  ])("falls back to the panel's id prefix where %s", async (_why, classes) => {
    const mod = await loadQamExpansion(classes, []);
    const { host, panelParent } = mountQamDom();
    panelParent.className = "newer";
    renderWidePage(mod, host);

    const css = wideStyles(mod.WIDE_ROOT_CLASS)[0]?.textContent ?? "";
    expect(css).toContain(`[id^="quickaccess_content_"]:has(.${mod.WIDE_ROOT_CLASS})`);
    expect(css).not.toContain(TAB_PANEL_CLASS);
    // Nothing names the active-tab class either, so the tab question cannot be
    // asked — the page still expands rather than staying permanently narrow.
    expect(lastMessage()).toBe("QamFriendsExpanded");
  });
});
