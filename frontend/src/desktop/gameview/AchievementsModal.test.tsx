import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { Window as HappyWindow } from "happy-dom";
import { AchievementsModal } from "./AchievementsModal";
import { CORE_ACHIEVEMENTS, makeAchievement, stubNewYorkLocaleDate } from "../../test-utils/achievementFixtures";
import { setServerRetryProgress } from "../../utils/connectionState";
import type { Achievement, AchievementProgress } from "../../types";

const SAMPLE_ACHIEVEMENTS: Achievement[] = [
  ...CORE_ACHIEVEMENTS,
  makeAchievement(103, "Club Slots Champion", "Win every Club Slots challenge", 25, 3, 0),
];

const SAMPLE_PROGRESS: AchievementProgress = {
  success: true,
  earned: 2,
  earned_hardcore: 1,
  total: 3,
  earned_achievements: [
    {
      id: "badge_101",
      date: "2025-02-22 12:48:00",
      date_hardcore: null,
    },
    {
      id: "badge_102",
      date: "2025-02-22 13:15:00",
      date_hardcore: "2025-02-22 13:15:00",
    },
  ],
};

function modalElement(overrides: Partial<Parameters<typeof AchievementsModal>[0]> = {}) {
  return (
    <AchievementsModal
      isOpen={true}
      onClose={vi.fn()}
      title="Mario Golf"
      covers={["https://steamloopback.host/customimages/12345p.jpg?v=9&t="]}
      achievements={SAMPLE_ACHIEVEMENTS}
      progress={SAMPLE_PROGRESS}
      loading={false}
      isOffline={false}
      loadFailed={false}
      progressFailure={null}
      {...overrides}
    />
  );
}

function renderModal(overrides: Partial<Parameters<typeof AchievementsModal>[0]> = {}) {
  return render(modalElement(overrides));
}

describe("AchievementsModal", () => {
  afterEach(() => {
    act(() => {
      setServerRetryProgress(null);
    });
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  it("does not render when isOpen is false", () => {
    renderModal({ isOpen: false });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("portals the native dialog into ownerDocument.body, focuses it, and renders header, progress, and rows", () => {
    stubNewYorkLocaleDate();

    const { container } = renderModal();
    const dialog = screen.getByRole("dialog");

    expect(dialog.tagName).toBe("DIALOG");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveFocus();
    expect(container.contains(dialog)).toBe(false);
    expect(document.body.contains(dialog)).toBe(true);

    expect(screen.getByRole("heading", { name: "Mario Golf" })).toBeInTheDocument();
    expect(screen.getByText("2 OF 3 ACHIEVEMENTS EARNED")).toBeInTheDocument();
    expect(screen.getByText("(67%)")).toBeInTheDocument();
    expect(screen.getByText("3 total")).toBeInTheDocument();

    const imgs = dialog.querySelectorAll("img");
    // imgs[0] is the header cover, imgs[1..3] are hardcore earned (102), normal earned (101), and locked (103)
    expect(imgs).toHaveLength(4);
    expect(imgs[1]).toHaveAttribute("src", "https://retroachievements.org/Badge/102.png");
    expect(imgs[1]).toHaveStyle({ width: "52px", height: "52px", border: "1px solid rgba(255, 215, 0, 0.4)" });
    expect(imgs[2]).toHaveAttribute("src", "https://retroachievements.org/Badge/101.png");
    expect(imgs[2]).toHaveStyle({ width: "52px", height: "52px", filter: "none", border: "none" });
    expect(imgs[3]).toHaveAttribute("src", "https://retroachievements.org/Badge/103_lock.png");
    expect(imgs[3]).toHaveStyle({ width: "52px", height: "52px", filter: "grayscale(0.85) opacity(0.4)" });

    expect(screen.getByText("Smoking Joe")).toBeInTheDocument();
    expect(screen.getByText("Beat Joe in singles and unlock him as a playable character")).toBeInTheDocument();
    expect(screen.getByText("You Will Get The Power!")).toBeInTheDocument();
    expect(screen.getByText("Club Slots Champion")).toBeInTheDocument();
    expect(screen.getByText("575 players have this achievement")).toBeInTheDocument();
    expect(screen.queryByText("0 players have this achievement")).not.toBeInTheDocument();
    expect(screen.getByText("Unlocked Feb 22, 2025, 8:15 AM")).toBeInTheDocument();
    expect(screen.getByText("HC")).toBeInTheDocument();
    expect(screen.getByText("Feb 22, 2025, 8:15 AM")).toBeInTheDocument();
    expect(screen.getByText("5 pts")).toBeInTheDocument();
    expect(screen.getByText("10 pts")).toBeInTheDocument();
    expect(screen.getByText("25 pts")).toBeInTheDocument();
  });

  it("rounds fractional percentages to the nearest whole percent and updates when props change", () => {
    const initialProgress: AchievementProgress = {
      success: true,
      earned: 1,
      earned_hardcore: 0,
      total: 3,
      earned_achievements: [{ id: "badge_101", date: "2025-02-22 12:48:00", date_hardcore: null }],
    };
    const firstClose = vi.fn();
    const secondClose = vi.fn();

    const { rerender } = renderModal({ onClose: firstClose, progress: initialProgress });
    expect(screen.getByText("(33%)")).toBeInTheDocument();
    expect(screen.getByText("1 OF 3 ACHIEVEMENTS EARNED")).toBeInTheDocument();

    const ownView = screen.getByRole("dialog").ownerDocument.defaultView!;
    const addKeySpy = vi.spyOn(ownView, "addEventListener");
    const removeKeySpy = vi.spyOn(ownView, "removeEventListener");

    const extra = makeAchievement(104, "Bonus Star", "Find the star", 15, 4, 12);
    const expandedAchievements = [...SAMPLE_ACHIEVEMENTS, extra];
    rerender(
      modalElement({ onClose: secondClose, covers: [], achievements: expandedAchievements, progress: initialProgress }),
    );
    expect(screen.getByText("Bonus Star")).toBeInTheDocument();

    rerender(
      modalElement({ onClose: secondClose, covers: [], achievements: expandedAchievements, progress: SAMPLE_PROGRESS }),
    );
    const titles = screen.getAllByText(/Smoking Joe|You Will Get The Power!/);
    expect(titles.map((el) => el.textContent)).toEqual(["Smoking Joe", "You Will Get The Power!"]);
    expect(screen.getByText("HC")).toBeInTheDocument();

    expect(addKeySpy.mock.calls.filter(([type]) => type === "keydown")).toHaveLength(0);
    expect(removeKeySpy.mock.calls.filter(([type]) => type === "keydown")).toHaveLength(0);

    ownView.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
    expect(firstClose).not.toHaveBeenCalled();
    expect(secondClose).toHaveBeenCalledTimes(1);
  });

  it("orders recent earned achievements first, then locked by display_order", () => {
    renderModal();

    const titles = screen.getAllByText(/Smoking Joe|You Will Get The Power!|Club Slots Champion/);
    expect(titles.map((el) => el.textContent)).toEqual([
      "Smoking Joe",
      "You Will Get The Power!",
      "Club Slots Champion",
    ]);
  });

  it("renders locked badge fallback to badge_url when badge_url_lock is empty and Unlocked without date when undated", () => {
    const achievements: Achievement[] = [
      { ...SAMPLE_ACHIEVEMENTS[0]!, badge_url_lock: "" },
      { ...SAMPLE_ACHIEVEMENTS[2]!, badge_url_lock: "" },
    ];
    const progress: AchievementProgress = {
      success: true,
      earned: 1,
      total: 2,
      earned_achievements: [{ id: "badge_101", date: "", date_hardcore: null }],
    };

    renderModal({ achievements, progress, covers: [] });

    const imgs = screen.getByRole("dialog").querySelectorAll("img");
    expect(imgs).toHaveLength(2);
    expect(imgs[0]).toHaveAttribute("src", "https://retroachievements.org/Badge/101.png");
    expect(imgs[1]).toHaveAttribute("src", "https://retroachievements.org/Badge/103.png");
    expect(screen.getByText("Unlocked")).toBeInTheDocument();
  });

  it("steps through cover candidates on error and hides the header image once exhausted", () => {
    const { rerender } = renderModal({
      covers: [
        "https://steamloopback.host/customimages/12345p.jpg",
        "https://steamloopback.host/customimages/12345p.png",
      ],
    });

    const header = screen.getByRole("heading", { name: "Mario Golf" }).parentElement!;
    const img = header.querySelector("img")!;
    expect(img).toHaveAttribute("src", "https://steamloopback.host/customimages/12345p.jpg");

    fireEvent.error(img);
    expect(header.querySelector("img")).toHaveAttribute("src", "https://steamloopback.host/customimages/12345p.png");

    fireEvent.error(header.querySelector("img")!);
    expect(header.querySelector("img")).toBeNull();

    rerender(modalElement({ covers: ["https://steamloopback.host/customimages/12345p.jpg?v=2"] }));
    expect(header.querySelector("img")).toHaveAttribute(
      "src",
      "https://steamloopback.host/customimages/12345p.jpg?v=2",
    );
  });

  it("filters achievements by title or description and resets search when closed", () => {
    const handleClose = vi.fn();
    const { rerender } = renderModal({ onClose: handleClose });

    const searchInput = screen.getByPlaceholderText("Search") as HTMLInputElement;
    fireEvent.focus(searchInput);
    expect(searchInput.style.border).toBe("1px solid rgba(102, 192, 244, 0.6)");
    fireEvent.blur(searchInput);
    expect(searchInput.style.border).toBe("1px solid rgba(255, 255, 255, 0.15)");

    fireEvent.change(searchInput, { target: { value: "klepto" } });
    expect(screen.getByText("You Will Get The Power!")).toBeInTheDocument();
    expect(screen.queryByText("Smoking Joe")).not.toBeInTheDocument();
    expect(screen.getByText("1 matching")).toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: "Smoking" } });
    expect(screen.getByText("Smoking Joe")).toBeInTheDocument();
    expect(screen.queryByText("You Will Get The Power!")).not.toBeInTheDocument();
    expect(screen.getByText("1 matching")).toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: "no-match-xyz" } });
    expect(screen.getByText("No achievements match your search.")).toBeInTheDocument();
    expect(screen.getByText("0 matching")).toBeInTheDocument();

    const closeBtn = screen.getByRole("button", { name: "Close" });
    fireEvent.mouseEnter(closeBtn);
    expect(closeBtn.style.color).toBe("#ffffff");
    fireEvent.mouseLeave(closeBtn);
    expect(closeBtn.style.color).toBe("#c7d5e0");

    fireEvent.click(closeBtn);
    expect(handleClose).toHaveBeenCalledTimes(1);

    rerender(modalElement({ isOpen: false, onClose: handleClose, covers: [] }));
    rerender(modalElement({ isOpen: true, onClose: handleClose, covers: [] }));
    expect((screen.getByPlaceholderText("Search") as HTMLInputElement).value).toBe("");
  });

  it("closes when the backdrop button is clicked", () => {
    const handleClose = vi.fn();
    renderModal({ onClose: handleClose });

    fireEvent.click(screen.getByLabelText("Close achievements dialog"));
    expect(handleClose).toHaveBeenCalledTimes(1);
  });

  it("listens for Escape on the dialog's own document window (preventing default) and ignores other keys", () => {
    const handleClose = vi.fn();
    renderModal({ onClose: handleClose });

    const dialog = screen.getByRole("dialog");
    const ownView = dialog.ownerDocument.defaultView!;

    const enterEvent = new KeyboardEvent("keydown", { key: "Enter", cancelable: true });
    ownView.dispatchEvent(enterEvent);
    expect(handleClose).not.toHaveBeenCalled();
    expect(enterEvent.defaultPrevented).toBe(false);

    const escapeEvent = new KeyboardEvent("keydown", { key: "Escape", cancelable: true });
    ownView.dispatchEvent(escapeEvent);
    expect(handleClose).toHaveBeenCalledTimes(1);
    expect(escapeEvent.defaultPrevented).toBe(true);
  });

  it("binds Escape to a separate desktop window rather than the global window", async () => {
    const handleClose = vi.fn();
    const otherWin = new HappyWindow();
    const otherDoc = otherWin.document as unknown as Document;
    const host = otherDoc.createElement("div");
    otherDoc.body.appendChild(host);

    try {
      const { unmount } = render(modalElement({ onClose: handleClose, covers: [] }), { container: host });

      expect(otherDoc.body.querySelector("dialog")).not.toBeNull();
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
      expect(handleClose).not.toHaveBeenCalled();

      const esc = new otherWin.KeyboardEvent("keydown", { key: "Escape", cancelable: true });
      otherWin.dispatchEvent(esc);
      expect(handleClose).toHaveBeenCalledTimes(1);
      expect(esc.defaultPrevented).toBe(true);

      unmount();
      handleClose.mockClear();
      otherWin.dispatchEvent(new otherWin.KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
      expect(handleClose).not.toHaveBeenCalled();
    } finally {
      await otherWin.happyDOM.close();
    }
  });

  it.each([
    ["loading", true, false, false, null, "Loading achievements…"],
    [
      "loading with retry progress",
      true,
      false,
      false,
      { attempt: 2, maxAttempts: 3 },
      "Loading achievements… (attempt 2/3)",
    ],
    ["offline", false, true, false, null, "RomM offline — achievements unavailable."],
    ["offline over load error", false, true, true, null, "RomM offline — achievements unavailable."],
    ["load error", false, false, true, null, "Couldn't load achievements from RomM."],
    ["empty", false, false, false, null, "No achievements found for this game."],
  ])(
    "renders %s state when opened with no achievements",
    (_label, loading, isOffline, loadFailed, retryProgress, expectedText) => {
      setServerRetryProgress(retryProgress);
      renderModal({ achievements: [], progress: null, loading, isOffline, loadFailed, progressFailure: null });
      const dialog = screen.getByRole("dialog");
      expect(screen.getByText(expectedText)).toBeInTheDocument();
      expect(dialog.querySelectorAll("svg")).toHaveLength(loading ? 1 : 0);
      expect(screen.queryByText(/ACHIEVEMENTS EARNED/)).not.toBeInTheDocument();
      expect(screen.queryByText("0 ACHIEVEMENTS")).not.toBeInTheDocument();
      expect(screen.queryByText("Set a RetroAchievements username in RomM to track progress.")).not.toBeInTheDocument();
      expect(screen.queryByText("RomM offline — achievement progress unavailable.")).not.toBeInTheDocument();
      expect(screen.queryByText("Couldn't load achievement progress from RomM.")).not.toBeInTheDocument();
    },
  );

  it.each([
    ["no_ra_username", false, "no_ra_username" as const, "Set a RetroAchievements username in RomM to track progress."],
    [
      "no_ra_username over offline",
      true,
      "no_ra_username" as const,
      "Set a RetroAchievements username in RomM to track progress.",
    ],
    ["offline", true, null, "RomM offline — achievement progress unavailable."],
    ["offline over error", true, "error" as const, "RomM offline — achievement progress unavailable."],
    ["error", false, "error" as const, "Couldn't load achievement progress from RomM."],
  ])(
    "shows achievement count, %s status line, and dimmed locked badges when progress is null",
    (_label, isOffline, progressFailure, expectedStatus) => {
      renderModal({
        covers: [],
        progress: null,
        loading: false,
        isOffline,
        progressFailure,
      });

      const dialog = screen.getByRole("dialog");
      expect(screen.getByText("3 ACHIEVEMENTS")).toBeInTheDocument();
      expect(screen.getByText(expectedStatus)).toBeInTheDocument();
      expect(screen.queryByText(/ACHIEVEMENTS EARNED/)).not.toBeInTheDocument();
      expect(screen.queryByText("(0%)")).not.toBeInTheDocument();

      const imgs = dialog.querySelectorAll("img");
      expect(imgs).toHaveLength(3);
      expect(imgs[0]).toHaveAttribute("src", "https://retroachievements.org/Badge/101_lock.png");
      expect(imgs[0]).toHaveStyle({ filter: "grayscale(0.85) opacity(0.4)" });
      expect(imgs[2]).toHaveAttribute("src", "https://retroachievements.org/Badge/103_lock.png");
      expect(imgs[2]).toHaveStyle({ filter: "grayscale(0.85) opacity(0.4)" });
    },
  );

  it("shows singular count and connecting row when reloading achievements with progress still null", () => {
    renderModal({
      covers: [],
      achievements: [SAMPLE_ACHIEVEMENTS[0]!],
      progress: null,
      loading: true,
      isOffline: false,
      progressFailure: null,
    });

    const dialog = screen.getByRole("dialog");
    expect(screen.getByText("1 ACHIEVEMENT")).toBeInTheDocument();
    expect(screen.getByText("Loading achievements…")).toBeInTheDocument();
    expect(dialog.querySelector("svg")).not.toBeNull();
    expect(screen.queryByText(/ACHIEVEMENTS EARNED/)).not.toBeInTheDocument();
  });
});
