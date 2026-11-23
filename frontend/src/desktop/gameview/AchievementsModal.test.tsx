import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { Window as HappyWindow } from "happy-dom";
import { AchievementsModal } from "./AchievementsModal";
import type { Achievement, AchievementProgress } from "../../types";

const SAMPLE_ACHIEVEMENTS: Achievement[] = [
  {
    ra_id: 101,
    badge_id: "badge_101",
    title: "You Will Get The Power!",
    description: "Hit Klepto",
    points: 5,
    badge_url: "https://retroachievements.org/Badge/101.png",
    badge_url_lock: "https://retroachievements.org/Badge/101_lock.png",
    display_order: 1,
    type: "",
    num_awarded: 575,
    num_awarded_hardcore: 300,
  },
  {
    ra_id: 102,
    badge_id: "badge_102",
    title: "Smoking Joe",
    description: "Beat Joe in singles and unlock him as a playable character",
    points: 10,
    badge_url: "https://retroachievements.org/Badge/102.png",
    badge_url_lock: "https://retroachievements.org/Badge/102_lock.png",
    display_order: 2,
    type: "",
    num_awarded: 900,
    num_awarded_hardcore: 450,
  },
  {
    ra_id: 103,
    badge_id: "badge_103",
    title: "Club Slots Champion",
    description: "Win every Club Slots challenge",
    points: 25,
    badge_url: "https://retroachievements.org/Badge/103.png",
    badge_url_lock: "https://retroachievements.org/Badge/103_lock.png",
    display_order: 3,
    type: "",
    num_awarded: 0,
    num_awarded_hardcore: 0,
  },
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

function renderModal(overrides: Partial<Parameters<typeof AchievementsModal>[0]> = {}) {
  return render(
    <AchievementsModal
      isOpen={true}
      onClose={vi.fn()}
      title="Mario Golf"
      covers={["https://steamloopback.host/customimages/12345p.jpg?v=9&t="]}
      achievements={SAMPLE_ACHIEVEMENTS}
      progress={SAMPLE_PROGRESS}
      loading={false}
      isOffline={false}
      {...overrides}
    />,
  );
}

describe("AchievementsModal", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("does not render when isOpen is false", () => {
    renderModal({ isOpen: false });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("portals the native dialog into ownerDocument.body, focuses it, and renders header, progress, and rows", () => {
    vi.spyOn(Date.prototype, "toLocaleDateString").mockImplementation(function (this: Date, _locales, options) {
      return Intl.DateTimeFormat("en-US", { ...options, timeZone: "UTC" }).format(this);
    });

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

    expect(screen.getByText("Smoking Joe")).toBeInTheDocument();
    expect(screen.getByText("You Will Get The Power!")).toBeInTheDocument();
    expect(screen.getByText("Club Slots Champion")).toBeInTheDocument();
    expect(screen.getByText("575 players have this achievement")).toBeInTheDocument();
    expect(screen.queryByText("0 players have this achievement")).not.toBeInTheDocument();
    expect(screen.getByText("Unlocked Feb 22, 2025, 1:15 PM")).toBeInTheDocument();
    expect(screen.getByText("HC")).toBeInTheDocument();
    expect(screen.getByText("Feb 22, 2025, 1:15 PM")).toBeInTheDocument();
    expect(screen.getByText("5 pts")).toBeInTheDocument();
    expect(screen.getByText("10 pts")).toBeInTheDocument();
    expect(screen.getByText("25 pts")).toBeInTheDocument();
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
    renderModal({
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
  });

  it("filters achievements by title or description and resets search when closed", () => {
    const handleClose = vi.fn();
    renderModal({ onClose: handleClose });

    const searchInput = screen.getByPlaceholderText("Search") as HTMLInputElement;
    fireEvent.focus(searchInput);
    expect(searchInput.style.border).toBe("1px solid rgba(102, 192, 244, 0.6)");
    fireEvent.blur(searchInput);
    expect(searchInput.style.border).toBe("1px solid rgba(255, 255, 255, 0.15)");

    fireEvent.change(searchInput, { target: { value: "klepto" } });
    expect(screen.getByText("You Will Get The Power!")).toBeInTheDocument();
    expect(screen.queryByText("Smoking Joe")).not.toBeInTheDocument();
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
    expect(searchInput.value).toBe("");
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
      const { unmount } = render(
        <AchievementsModal
          isOpen={true}
          onClose={handleClose}
          title="Mario Golf"
          covers={[]}
          achievements={SAMPLE_ACHIEVEMENTS}
          progress={SAMPLE_PROGRESS}
          loading={false}
          isOffline={false}
        />,
        { container: host },
      );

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

  it("renders loading, offline, and empty states when opened with no achievements", () => {
    const { rerender } = renderModal({ achievements: [], progress: null, loading: true, isOffline: false });
    expect(screen.getByText("Loading achievements…")).toBeInTheDocument();

    rerender(
      <AchievementsModal
        isOpen={true}
        onClose={vi.fn()}
        title="Mario Golf"
        covers={[]}
        achievements={[]}
        progress={null}
        loading={false}
        isOffline={true}
      />,
    );
    expect(screen.getByText("RomM offline — achievements unavailable.")).toBeInTheDocument();

    rerender(
      <AchievementsModal
        isOpen={true}
        onClose={vi.fn()}
        title="Mario Golf"
        covers={[]}
        achievements={[]}
        progress={null}
        loading={false}
        isOffline={false}
      />,
    );
    expect(screen.getByText("No achievements found for this game.")).toBeInTheDocument();
  });
});
