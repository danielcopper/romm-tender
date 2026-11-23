import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent, act } from "@testing-library/react";
import { AchievementsCard, requestOpenAchievementsModal } from "./AchievementsCard";
import * as backend from "../../api/backend";
import { reportServerReachable, setRommConnectionState, setServerRetryProgress } from "../../utils/connectionState";
import { setStrandedAnswer } from "../../test-utils/stranded-panel";
import type { Achievement, AchievementProgress } from "../../types";

function makeCardAchievement(
  raId: number,
  title: string,
  description: string,
  points: number,
  displayOrder: number,
  numAwarded: number,
): Achievement {
  return {
    ra_id: raId,
    badge_id: `badge_${raId}`,
    title,
    description,
    points,
    badge_url: `https://retroachievements.org/Badge/${raId}.png`,
    badge_url_lock: `https://retroachievements.org/Badge/${raId}_lock.png`,
    display_order: displayOrder,
    type: "",
    num_awarded: numAwarded,
    num_awarded_hardcore: Math.floor(numAwarded / 2),
  };
}

const SAMPLE_ACHIEVEMENTS: Achievement[] = [
  makeCardAchievement(101, "You Will Get The Power!", "Hit Klepto", 5, 1, 575),
  makeCardAchievement(102, "Smoking Joe", "Beat Joe in singles and unlock him as a playable character", 10, 2, 900),
  makeCardAchievement(103, "Club Slots Champion", "Win every Club Slots challenge", 25, 3, 112),
  makeCardAchievement(104, "Go-Go Gates Master", "Clear Go-Go Gates without a miss", 25, 4, 88),
  makeCardAchievement(105, "Bonus Challenger", "Complete all bonus challenges", 50, 5, 25),
];

const SAMPLE_PROGRESS: AchievementProgress = {
  success: true,
  earned: 2,
  earned_hardcore: 2,
  total: 5,
  earned_achievements: [
    {
      id: "badge_101",
      date: "2025-02-22 12:48:00",
      date_hardcore: "2025-02-22 12:48:00",
    },
    {
      id: "badge_102",
      date: "2025-02-22 13:15:00",
      date_hardcore: "2025-02-22 13:15:00",
    },
  ],
};

describe("AchievementsCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setRommConnectionState("connected");
    setServerRetryProgress(null);
    vi.mocked(backend.getAchievements).mockResolvedValue({
      success: true,
      achievements: SAMPLE_ACHIEVEMENTS,
      total: 5,
    });
    vi.mocked(backend.getAchievementProgress).mockResolvedValue(SAMPLE_PROGRESS);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it.each([
    ["romId is null", null, 999],
    ["raId is null", 42, null],
  ])("renders nothing and issues no backend reads when %s", (_label, romId, raId) => {
    const { container } = render(<AchievementsCard romId={romId} raId={raId} title="Mario Golf" covers={[]} />);
    expect(container).toBeEmptyDOMElement();
    expect(backend.getAchievements).not.toHaveBeenCalled();
    expect(backend.getAchievementProgress).not.toHaveBeenCalled();
  });

  describe("stranded panel", () => {
    it("renders nothing and issues no backend reads while the panel is stranded", () => {
      setStrandedAnswer("reloads");

      const { container } = render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

      expect(container).toBeEmptyDOMElement();
      expect(backend.getAchievements).not.toHaveBeenCalled();
      expect(backend.getAchievementProgress).not.toHaveBeenCalled();
    });
  });

  it("renders header, progress, top 4 recent-first preview rows as buttons, and broadcasts counts", async () => {
    const updates: WindowEventMap["romm_achievements_updated"]["detail"][] = [];
    const onUpdate = ({ detail }: WindowEventMap["romm_achievements_updated"]) => updates.push(detail);
    globalThis.addEventListener("romm_achievements_updated", onUpdate);
    try {
      render(
        <AchievementsCard
          romId={42}
          raId={999}
          title="Mario Golf"
          covers={["https://steamloopback.host/customimages/12345p.jpg"]}
        />,
      );

      await waitFor(() => {
        expect(screen.getByText("Achievements")).toBeInTheDocument();
      });

      expect(screen.getByText("2 of 5 · 2 hardcore")).toBeInTheDocument();
      const showAllBtn = screen.getByRole("button", { name: "Show all 5" });
      expect(showAllBtn).toBeInTheDocument();
      fireEvent.mouseEnter(showAllBtn);
      expect(showAllBtn.style.color).toBe("#ffffff");
      fireEvent.mouseLeave(showAllBtn);
      expect(showAllBtn.style.color).toBe("#66c0f4");

      // Top 4 items: recent earned first (102 before 101), then locked (103, 104); 105 excluded
      const rows = screen.getAllByRole("button").filter((btn) => btn !== showAllBtn);
      expect(rows).toHaveLength(4);
      expect(rows[0]).toHaveTextContent("Smoking Joe");
      expect(rows[1]).toHaveTextContent("You Will Get The Power!");
      expect(rows[2]).toHaveTextContent("Club Slots Champion");
      expect(rows[3]).toHaveTextContent("Go-Go Gates Master");
      expect(screen.queryByText("Bonus Challenger")).not.toBeInTheDocument();

      fireEvent.mouseEnter(rows[0]!);
      expect(rows[0]!.style.backgroundColor).toBe("rgba(255, 255, 255, 0.08)");
      fireEvent.mouseLeave(rows[0]!);
      expect(rows[0]!.style.backgroundColor).toBe("rgba(255, 255, 255, 0.03)");
      expect(rows[2]!.style.backgroundColor).toBe("transparent");

      expect(screen.getAllByText("2025-02-22 13:15")).toHaveLength(2);
      expect(screen.getAllByText("HC")).toHaveLength(2);
      expect(screen.getByText("5 pts")).toBeInTheDocument();
      expect(screen.getByText("10 pts")).toBeInTheDocument();
      expect(screen.getAllByText("25 pts")).toHaveLength(2);
      expect(updates).toEqual([{ romId: 42, earned: 2, total: 5 }]);
    } finally {
      globalThis.removeEventListener("romm_achievements_updated", onUpdate);
    }
  });

  it("omits hardcore count in header when earned_hardcore is 0 and opens modal from Show all or row press", async () => {
    vi.mocked(backend.getAchievementProgress).mockResolvedValue({
      ...SAMPLE_PROGRESS,
      earned_hardcore: 0,
      earned_achievements: [{ id: "badge_101", date: "2025-02-22 12:48:00", date_hardcore: null }],
    });

    render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

    await waitFor(() => {
      expect(screen.getByText("2 of 5")).toBeInTheDocument();
    });
    expect(screen.queryByText(/hardcore/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Show all 5" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Bonus Challenger")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Club Slots Champion").closest("button")!);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("shows loading state without broadcasting zero counts, and still opens modal when requested", () => {
    vi.mocked(backend.getAchievements).mockReturnValue(new Promise(() => {}));
    vi.mocked(backend.getAchievementProgress).mockReturnValue(new Promise(() => {}));
    const updates: unknown[] = [];
    const onUpdate = (e: Event) => updates.push((e as CustomEvent).detail);
    globalThis.addEventListener("romm_achievements_updated", onUpdate);

    try {
      render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

      expect(screen.getByText("Loading achievements…")).toBeInTheDocument();
      expect(updates).toEqual([]);

      act(() => {
        requestOpenAchievementsModal(42);
      });

      const dialog = screen.getByRole("dialog");
      expect(dialog).toBeInTheDocument();
      expect(dialog).toHaveTextContent("Loading achievements…");
    } finally {
      globalThis.removeEventListener("romm_achievements_updated", onUpdate);
    }
  });

  it("shows offline fallback when RomM is offline and opens modal showing offline state on request", () => {
    setRommConnectionState("offline");

    render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

    expect(screen.getByText("RomM offline — achievements unavailable.")).toBeInTheDocument();
    expect(backend.getAchievements).not.toHaveBeenCalled();

    act(() => {
      requestOpenAchievementsModal(42);
    });
    expect(screen.getByRole("dialog")).toHaveTextContent("RomM offline — achievements unavailable.");
  });

  it("shows empty state when game has no achievements", async () => {
    vi.mocked(backend.getAchievements).mockResolvedValue({ success: true, achievements: [], total: 0 });
    vi.mocked(backend.getAchievementProgress).mockResolvedValue({
      success: true,
      earned: 0,
      total: 0,
      earned_achievements: [],
    });

    render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

    await waitFor(() => {
      expect(screen.getByText("No achievements found for this game.")).toBeInTheDocument();
    });
  });

  it("opens modal on romm_open_achievements_modal only for matching romId and honors pre-mount request", async () => {
    const { unmount } = render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

    await waitFor(() => expect(screen.getByText("Achievements")).toBeInTheDocument());

    act(() => {
      globalThis.dispatchEvent(new CustomEvent("romm_open_achievements_modal", { detail: { romId: 99 } }));
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    act(() => {
      globalThis.dispatchEvent(new CustomEvent("romm_open_achievements_modal", { detail: { romId: 42 } }));
    });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    unmount();

    requestOpenAchievementsModal(77);
    render(<AchievementsCard romId={77} raId={999} title="Mario Golf" covers={[]} />);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Achievements")).toBeInTheDocument());
  });

  it("removes its modal-open listener on unmount and broadcasts updates across partial and reconnected loads", async () => {
    const addSpy = vi.spyOn(globalThis, "addEventListener");
    const removeSpy = vi.spyOn(globalThis, "removeEventListener");
    const updates: WindowEventMap["romm_achievements_updated"]["detail"][] = [];
    const onUpdate = ({ detail }: WindowEventMap["romm_achievements_updated"]) => updates.push(detail);
    globalThis.addEventListener("romm_achievements_updated", onUpdate);

    try {
      // First load: list succeeds, progress unreachable (progress stays null, total=5, earned=0)
      vi.mocked(backend.getAchievementProgress).mockResolvedValueOnce({
        success: false,
        reason: "server_unreachable",
        message: "down",
      });

      const { unmount } = render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);
      await waitFor(() => expect(updates).toEqual([{ romId: 42, earned: 0, total: 5 }]));

      // Reconnect 1: earned increases (0 -> 2) while total stays 5
      vi.mocked(backend.getAchievementProgress).mockResolvedValueOnce({
        ...SAMPLE_PROGRESS,
        earned: 2,
        total: 5,
      });
      vi.mocked(backend.getAchievements).mockResolvedValueOnce({
        success: false,
        reason: "server_unreachable",
        message: "down",
      });
      await act(async () => {
        reportServerReachable(true);
      });
      await waitFor(() =>
        expect(updates).toEqual([
          { romId: 42, earned: 0, total: 5 },
          { romId: 42, earned: 2, total: 5 },
        ]),
      );

      // Reconnect 2: total changes (5 -> 6) while earned stays 2
      vi.mocked(backend.getAchievementProgress).mockResolvedValueOnce({
        ...SAMPLE_PROGRESS,
        earned: 2,
        total: 6,
      });
      vi.mocked(backend.getAchievements).mockResolvedValueOnce({
        success: true,
        achievements: SAMPLE_ACHIEVEMENTS,
        total: 6,
      });
      await act(async () => {
        reportServerReachable(true);
      });
      await waitFor(() =>
        expect(updates).toEqual([
          { romId: 42, earned: 0, total: 5 },
          { romId: 42, earned: 2, total: 5 },
          { romId: 42, earned: 2, total: 6 },
        ]),
      );

      const registeredOpen = addSpy.mock.calls.find(([type]) => type === "romm_open_achievements_modal")?.[1];
      expect(registeredOpen).toBeDefined();
      unmount();
      expect(removeSpy).toHaveBeenCalledWith("romm_open_achievements_modal", registeredOpen);
    } finally {
      globalThis.removeEventListener("romm_achievements_updated", onUpdate);
    }
  });

  it("broadcasts zero counts once an empty progress answer settles", async () => {
    const updates: WindowEventMap["romm_achievements_updated"]["detail"][] = [];
    const onUpdate = ({ detail }: WindowEventMap["romm_achievements_updated"]) => updates.push(detail);
    globalThis.addEventListener("romm_achievements_updated", onUpdate);
    try {
      vi.mocked(backend.getAchievements).mockResolvedValue({ success: true, achievements: [], total: 0 });
      vi.mocked(backend.getAchievementProgress).mockResolvedValue({
        success: true,
        earned: 0,
        total: 0,
        earned_achievements: [],
      });

      render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);
      await waitFor(() => expect(updates).toEqual([{ romId: 42, earned: 0, total: 0 }]));
    } finally {
      globalThis.removeEventListener("romm_achievements_updated", onUpdate);
    }
  });

  it("remounts, closes an open modal, and reloads on a version switch (romId 42 -> 99)", async () => {
    const { rerender } = render(<AchievementsCard romId={42} raId={999} title="Mario Golf" covers={[]} />);

    await waitFor(() => expect(screen.getByRole("button", { name: "Show all 5" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Show all 5" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    vi.mocked(backend.getAchievements).mockResolvedValueOnce({
      success: true,
      achievements: [
        {
          ...SAMPLE_ACHIEVEMENTS[0]!,
          ra_id: 201,
          badge_id: "badge_201",
          title: "Version Two Achievement",
        },
      ],
      total: 1,
    });
    vi.mocked(backend.getAchievementProgress).mockResolvedValueOnce({
      success: true,
      earned: 0,
      total: 1,
      earned_achievements: [],
    });

    rerender(<AchievementsCard romId={99} raId={999} title="Mario Golf (Rev 1)" covers={[]} />);

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Version Two Achievement")).toBeInTheDocument());
    expect(backend.getAchievements).toHaveBeenCalledWith(42);
    expect(backend.getAchievements).toHaveBeenCalledWith(99);
    expect(screen.queryByText("Smoking Joe")).not.toBeInTheDocument();
  });
});
