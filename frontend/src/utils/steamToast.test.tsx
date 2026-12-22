// happy-dom lays nothing out and loads none of Steam's stylesheets, so how a toast
// looks in its window, and whether a controller reaches the tab entry, are
// questions for the device.

import "@testing-library/jest-dom/vitest";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

import type { ToastData } from "../api/host";
import type { ToastClasses } from "./deckyUiInternals";
import {
  SteamToast,
  TOAST_LOCATION_BIG_PICTURE_POPUP,
  TOAST_LOCATION_DESKTOP_POPUP,
  TOAST_LOCATION_NOTIFICATION_TAB,
} from "./steamToast";

// Stand-ins for Steam's minified hashes: one per name, and distinct, so an
// element carrying the wrong one is a failure rather than a coincidence.
const CLASSES: ToastClasses = {
  ShortTemplate: "c-short",
  TwoLine: "c-twoline",
  StandardTemplateContainer: "c-container",
  StandardTemplate: "c-standard",
  Content: "c-content",
  Header: "c-header",
  Title: "c-title",
  Timestamp: "c-timestamp",
  StandardNotificationDescription: "c-description",
  StandardNotificationSubText: "c-subtext",
  NewIndicator: "c-new",
};

const TOAST: ToastData = { title: "Tender", body: "Sync finished" };
const CREATED_MS = Date.UTC(2026, 0, 2, 14, 35);

const draw = (toast: ToastData, location: number | undefined, newIndicator = false) =>
  render(
    <SteamToast
      toast={toast}
      location={location}
      createdMs={CREATED_MS}
      newIndicator={newIndicator}
      classes={CLASSES}
    />,
  );

const classesOf = (text: string): string => screen.getByText(text).className;

const { renderToStaticMarkup } = await vi.importActual<{ renderToStaticMarkup: (node: ReactNode) => string }>(
  "react-dom/server",
);

type Styles = Readonly<Record<string, string>>;

// happy-dom drops every `-webkit-` declaration from an element's style, so a
// popup's styles are read from the markup React writes.
const popupStyles = (toast: ToastData, location: number) => {
  const popup = document.createElement("div");
  popup.innerHTML = renderToStaticMarkup(
    <SteamToast toast={toast} location={location} createdMs={CREATED_MS} newIndicator={false} classes={{}} />,
  );
  const elements = [...popup.querySelectorAll("div")];
  const stylesOf = (element: Element | null | undefined): Styles =>
    Object.fromEntries(
      (element?.getAttribute("style") ?? "").split(";").map((declaration) => declaration.split(":", 2)),
    );
  const holding = (text: string) =>
    elements.find((element) => element.textContent === text && !element.children.length);
  return {
    of: (text: string) => stylesOf(holding(text)),
    header: () => stylesOf(holding("Tender")?.parentElement),
    content: () => stylesOf(holding("Sync finished")?.parentElement),
    template: () => stylesOf(popup.firstElementChild),
  };
};

const TWO_LINES = {
  display: "-webkit-box",
  "-webkit-box-orient": "vertical",
  "-webkit-line-clamp": "2",
  "white-space": "normal",
  overflow: "hidden",
};
const ONE_LINE = { "white-space": "nowrap", "text-overflow": "ellipsis", overflow: "hidden" };

describe("the Big Picture popup layout", () => {
  it("draws its box with Steam's short two-line template", () => {
    const { container } = draw(TOAST, TOAST_LOCATION_BIG_PICTURE_POPUP);
    expect(container.querySelector(".c-short.c-twoline")).not.toBeNull();
  });

  it("lays its text out without any of Steam's classes", () => {
    const styles = popupStyles(TOAST, TOAST_LOCATION_BIG_PICTURE_POPUP);
    expect(styles.of("Tender")).toMatchObject({
      ...ONE_LINE,
      color: "#fff",
      "font-size": "11px",
      "font-weight": "500",
    });
    expect(styles.of("Sync finished")).toMatchObject({
      color: "#b8bcbf",
      "font-size": "12px",
      "line-height": "16px",
    });
    expect(styles.header()).toMatchObject({ height: "14px", "line-height": "14px" });
    expect(styles.content()).toMatchObject({ margin: "5px 12px", "min-width": "0" });
  });

  it("ends a long body after two lines", () => {
    expect(popupStyles(TOAST, TOAST_LOCATION_BIG_PICTURE_POPUP).of("Sync finished")).toMatchObject(TWO_LINES);
  });

  it("leaves the subtext out, because the popup window is fixed and clips it", () => {
    draw({ ...TOAST, subtext: "14 games" }, TOAST_LOCATION_BIG_PICTURE_POPUP);
    expect(screen.queryByText("14 games")).toBeNull();
  });

  it("carries neither the standard container nor a timestamp, which belong to the tab entry", () => {
    const { container } = draw(TOAST, TOAST_LOCATION_BIG_PICTURE_POPUP);
    expect(container.querySelector(".c-container")).toBeNull();
    expect(container.querySelector(".c-timestamp")).toBeNull();
  });
});

describe("the desktop-client popup layout", () => {
  const WITH_SUBTEXT: ToastData = { ...TOAST, subtext: "14 games" };

  it("lays its text out without any of Steam's classes", () => {
    const styles = popupStyles(WITH_SUBTEXT, TOAST_LOCATION_DESKTOP_POPUP);
    expect(styles.template()).toMatchObject({ display: "flex", "align-items": "center", padding: "10px" });
    expect(styles.of("Tender")).toMatchObject({
      ...ONE_LINE,
      color: "#8b929a",
      "font-size": "11px",
      "font-weight": "500",
    });
    expect(styles.of("Sync finished")).toMatchObject({ color: "#fff", "font-size": "12px" });
    expect(styles.of("14 games")).toMatchObject({ color: "#8b929a", "font-size": "11px" });
  });

  it("takes no class of Steam's", () => {
    const { container } = draw(WITH_SUBTEXT, TOAST_LOCATION_DESKTOP_POPUP);
    expect(container.querySelector("[class]")).toBeNull();
  });

  it("ends a long body after two lines where there is no subtext", () => {
    expect(popupStyles(TOAST, TOAST_LOCATION_DESKTOP_POPUP).of("Sync finished")).toMatchObject(TWO_LINES);
  });

  it("gives body and subtext one line each where there is a subtext", () => {
    const styles = popupStyles(WITH_SUBTEXT, TOAST_LOCATION_DESKTOP_POPUP);
    expect(styles.of("Sync finished")).toMatchObject(ONE_LINE);
    expect(styles.of("14 games")).toMatchObject(ONE_LINE);
  });

  it.each([
    ["with a subtext", WITH_SUBTEXT, ["Tender", "Sync finished", "14 games"]],
    ["without one", TOAST, ["Tender", "Sync finished"]],
  ])("fits its lines into Steam's 70 px window %s", (_name, toast, texts) => {
    const styles = popupStyles(toast, TOAST_LOCATION_DESKTOP_POPUP);
    const heights = texts.map((text) => {
      const style = styles.of(text);
      return Number(style["-webkit-line-clamp"] ?? 1) * Number.parseInt(style["line-height"]!, 10);
    });
    const { height, padding } = styles.template();
    expect(heights.reduce((sum, each) => sum + each)).toBeLessThanOrEqual(Number.parseInt(height!, 10));
    expect(Number.parseInt(height!, 10) + 2 * Number.parseInt(padding!, 10)).toBe(70);
  });

  it("is drawn above Steam's watermark, which the wrapper positions over it", () => {
    expect(popupStyles(TOAST, TOAST_LOCATION_DESKTOP_POPUP).template()).toMatchObject({ position: "relative" });
  });

  it("shows no new indicator — that mark belongs to the tab, where an entry stays", () => {
    const { container } = draw(TOAST, TOAST_LOCATION_DESKTOP_POPUP, true);
    expect(container.querySelector("svg")).toBeNull();
  });
});

describe("the Quick Access notification-tab layout", () => {
  it("draws the standard template with the title, the time, the body and the subtext", () => {
    const { container } = draw({ ...TOAST, subtext: "14 games" }, TOAST_LOCATION_NOTIFICATION_TAB);
    expect(container.querySelector(".c-container > .c-standard")).not.toBeNull();
    expect(classesOf("Tender")).toBe("c-title");
    expect(classesOf("Sync finished")).toBe("c-description");
    expect(classesOf("14 games")).toBe("c-subtext");
    expect(container.querySelector(".c-timestamp")?.textContent).toBe(
      new Date(CREATED_MS).toLocaleTimeString(undefined, { timeStyle: "short" }),
    );
  });

  it("lets the subtext wrap as far as it runs, where Steam's own rule would end it in an ellipsis", () => {
    const { container } = draw(
      { ...TOAST, subtext: "a reason longer than two lines" },
      TOAST_LOCATION_NOTIFICATION_TAB,
    );
    const subtext = container.querySelector<HTMLElement>(".c-subtext");
    expect(subtext?.style.whiteSpace).toBe("normal");
    expect(subtext?.style.overflow).toBe("visible");
    // ...and the entry grows with it, from Steam's own height as the floor.
    const entry = container.querySelector<HTMLElement>(".c-standard");
    expect(entry?.style.height).toBe("auto");
    expect(entry?.style.minHeight).toBe("50px");
  });

  it("is a focus stop, so a reader can reach it and Steam can scroll it into view", () => {
    // A region there scrolls only by moving focus. The stub renders a
    // Focusable that carries an activate handler as `tabindex="0"`, which is
    // the one thing a test can see about it — see test-setup.ts.
    const { container } = draw(TOAST, TOAST_LOCATION_NOTIFICATION_TAB);
    expect(container.querySelector('[data-testid="focusable"][tabindex="0"]')).not.toBeNull();
  });

  it("marks the entry as new when the notification says so, and not otherwise", () => {
    const shown = draw(TOAST, TOAST_LOCATION_NOTIFICATION_TAB, true);
    expect(shown.container.querySelector(".c-new")).not.toBeNull();
    const quiet = draw(TOAST, TOAST_LOCATION_NOTIFICATION_TAB, false);
    expect(quiet.container.querySelector(".c-new")).toBeNull();
  });
});

describe("a location this code does not know", () => {
  it.each([[undefined], [0], [4], [5], [99]])("falls back to the tab layout for %s", (location) => {
    // The only one of the three that is right to render anywhere: it carries
    // every field a toast can have and imposes no size of its own.
    const { container } = draw({ ...TOAST, subtext: "14 games" }, location);
    expect(container.querySelector(".c-container > .c-standard")).not.toBeNull();
    expect(screen.getByText("14 games")).toBeInTheDocument();
  });
});

describe("a class map Steam no longer answers for", () => {
  it("still says everything the toast says, in an unstyled box", () => {
    // What makes the class map cost appearance and not the panel: every read
    // is optional, so a miss leaves the elements in place without their names.
    render(
      <SteamToast
        toast={{ ...TOAST, subtext: "14 games" }}
        location={TOAST_LOCATION_NOTIFICATION_TAB}
        createdMs={CREATED_MS}
        newIndicator
        classes={{}}
      />,
    );
    expect(screen.getByText("Tender")).toBeInTheDocument();
    expect(screen.getByText("Sync finished")).toBeInTheDocument();
    expect(screen.getByText("14 games")).toBeInTheDocument();
  });
});
