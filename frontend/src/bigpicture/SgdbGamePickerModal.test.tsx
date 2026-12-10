import { describe, it, expect, beforeEach, vi } from "vitest";
import { render, act, fireEvent } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { HostTransportError, toaster } from "../api/host";
import * as backend from "../api/backend";
import * as artwork from "../utils/artwork";
import { mountPruneLeaseOwner, PruneLeaseAdmissionCancelled, releasePruneLeasesByOwner } from "../utils/pruneLease";
import { SgdbGamePickerModalContent } from "./SgdbGamePickerModal";

// Per-file @decky/ui mock so ConfirmModal renders strTitle and strOKButtonText
// (the shared test-setup stub drops them) while preserving the Focusable,
// TextField, and DialogButton behaviour this suite drives.
vi.mock("@decky/ui", async () => {
  type AnyProps = Record<string, unknown> & { children?: unknown };
  const { createElement: ce } = await import("react");
  return {
    ConfirmModal: (p: AnyProps & { strTitle?: unknown; strOKButtonText?: unknown; onOK?: () => void }) =>
      ce(
        "div",
        { "data-testid": "confirm-modal" },
        ce("h1", { "data-testid": "confirm-modal-title" }, p.strTitle as never),
        p.children as never,
        ce("button", { "data-testid": "confirm-modal-ok", onClick: p.onOK }, p.strOKButtonText as never),
      ),
    DialogButton: ({ children, onClick, onFocus, disabled }: AnyProps & { disabled?: boolean }) =>
      ce("button", { onClick, onFocus, disabled }, children as never),
    Focusable: ({ children, onButtonDown }: AnyProps & { onButtonDown?: (evt: unknown) => void }) =>
      ce(
        "div",
        {
          "data-testid": "focusable",
          ref: (el: HTMLDivElement | null) => {
            if (!el) return;
            const prev = (el as unknown as { _deckyButtonDown?: EventListener })._deckyButtonDown;
            if (prev) el.removeEventListener("decky-button-down", prev);
            if (!onButtonDown) return;
            const listener = ((e: Event) => onButtonDown(e)) as EventListener;
            (el as unknown as { _deckyButtonDown?: EventListener })._deckyButtonDown = listener;
            el.addEventListener("decky-button-down", listener);
          },
        },
        children as ReactNode,
      ),
    GamepadButton: {
      OK: 1,
      CANCEL: 2,
      SECONDARY: 3,
      BUMPER_LEFT: 5,
      BUMPER_RIGHT: 6,
      TRIGGER_LEFT: 7,
      TRIGGER_RIGHT: 8,
      DIR_UP: 9,
      DIR_DOWN: 10,
    },
    TextField: (
      p: AnyProps & {
        value?: string;
        label?: unknown;
        onChange?: (e: unknown) => void;
        onKeyDown?: (e: unknown) => void;
      },
    ) =>
      ce("input", {
        "data-testid": "text-field",
        "data-label": typeof p.label === "string" ? p.label : undefined,
        value: p.value ?? "",
        onChange: (e: unknown) => p.onChange?.(e),
        onKeyDown: (e: unknown) => p.onKeyDown?.(e),
      }),
  };
});

// applyAutomaticArtwork is mocked so the modal's apply path is observable without
// reaching into SteamClient / getSgdbArtworkBase64 plumbing.
vi.mock("../utils/artwork", () => ({
  applyAutomaticArtwork: vi.fn(),
  applySteamGridDbCover: vi.fn(),
}));

// Find a <button> whose text content contains `text`.
function buttonContaining(container: HTMLElement, text: string): HTMLButtonElement {
  const btn = Array.from(container.querySelectorAll("button")).find((b) => b.textContent.includes(text));
  if (!btn) throw new Error(`button containing "${text}" not found`);
  return btn as HTMLButtonElement;
}

const flushAsync = () =>
  act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });

describe("SgdbGamePickerModal", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(4);
    vi.mocked(artwork.applySteamGridDbCover).mockResolvedValue(false);
    vi.mocked(backend.applySgdbGameId).mockResolvedValue({ success: true });
    vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: true, games: [] });
    vi.mocked(backend.debugLog).mockResolvedValue(undefined);
    // The game page under the picker holds its prune-lease owner while it is open.
    mountPruneLeaseOwner("game-detail:6000");
  });

  // ----- needs_pick / candidate entry point -----

  describe("candidates", () => {
    it("renders initial candidates and selecting one applies (2-arg)", async () => {
      const onApplied = vi.fn();
      const closeModal = vi.fn();
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [{ id: 1, name: "Super Mario", release_year: 1985, thumb_url: "https://x/m.png" }],
          onApplied,
          closeModal,
        }),
      );
      expect(container.textContent).toContain("Super Mario");
      expect(container.textContent).toContain("1985");
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(backend.applySgdbGameId)).toHaveBeenCalledWith(88, 1);
      expect(vi.mocked(artwork.applyAutomaticArtwork)).toHaveBeenCalledWith(88, 6000);
      expect(onApplied).toHaveBeenCalledWith(4);
      expect(closeModal).toHaveBeenCalledTimes(1);
    });

    it("hands Steam the SteamGridDB cover Tender picked under the new game (#2381 D12, D27)", async () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [{ id: 1, name: "Super Mario", release_year: 1985, thumb_url: "https://x/m.png" }],
          onApplied: vi.fn(),
          closeModal: vi.fn(),
        }),
      );
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(artwork.applySteamGridDbCover)).toHaveBeenCalledWith(88, 6000);
      const [slots] = vi.mocked(artwork.applyAutomaticArtwork).mock.invocationCallOrder;
      const [cover] = vi.mocked(artwork.applySteamGridDbCover).mock.invocationCallOrder;
      expect(slots).toBeLessThan(cover ?? 0);
    });

    it("says before a change that the images the user chose go back to automatic", () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          discardsChoices: true,
          onApplied: vi.fn(),
        }),
      );
      expect(container.textContent).toContain(
        "Changing the game sets every image you chose for this game back to automatic; an image set through Steam stays.",
      );
    });

    it("says nothing of the kind without such images", () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, { romId: 88, appId: 6000, romName: "Mario", onApplied: vi.fn() }),
      );
      expect(container.textContent).not.toContain("back to automatic");
    });

    it("shows the 'why shown' explanation under the rom name", () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [],
          onApplied: vi.fn(),
          closeModal: vi.fn(),
        }),
      );
      expect(container.textContent).toContain("No SteamGridDB match was found automatically");
    });

    it("does not render the 'top 6' note when there are no results", () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [],
          onApplied: vi.fn(),
          closeModal: vi.fn(),
        }),
      );
      expect(container.textContent).not.toContain("Showing the top 6 matches");
    });

    it("renders the 'top 6' note when results are present", () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [{ id: 1, name: "Super Mario", release_year: 1985, thumb_url: null }],
          onApplied: vi.fn(),
          closeModal: vi.fn(),
        }),
      );
      expect(container.textContent).toContain("Showing the top 6 matches");
    });

    it("renders a placeholder when a candidate thumb_url is null", () => {
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [{ id: 1, name: "Super Mario", release_year: null, thumb_url: null }],
          onApplied: vi.fn(),
          closeModal: vi.fn(),
        }),
      );
      expect(container.textContent).toContain("No preview");
    });
  });

  // ----- search flow -----

  describe("search", () => {
    function renderPicker(candidates?: backend.SgdbCandidate[]) {
      const onApplied = vi.fn();
      const closeModal = vi.fn();
      const ui = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 99,
          appId: 7000,
          romName: "Zelda",
          ...(candidates !== undefined ? { candidates } : {}),
          onApplied,
          closeModal,
        }),
      );
      return { ...ui, onApplied, closeModal };
    }

    it("renders modal title, close button, and search field label from the picker wording", () => {
      const { container } = renderPicker();
      expect(container.querySelector('[data-testid="confirm-modal-title"]')?.textContent).toBe(
        "Choose SteamGridDB Game",
      );
      expect(container.querySelector('[data-testid="confirm-modal-ok"]')?.textContent).toBe("Close");
      expect(buttonContaining(container, "Search").textContent).toBe("Search");
      const input = container.querySelector('input[data-testid="text-field"]') as HTMLInputElement;
      expect(input.getAttribute("data-label")).toBe("Search SteamGridDB");
    });

    it("prefills the search field with the rom name", () => {
      const { container } = renderPicker();
      const input = container.querySelector('input[data-testid="text-field"]') as HTMLInputElement;
      expect(input.value).toBe("Zelda");
    });

    it("Search button calls searchSgdbGames and renders results", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: true,
        games: [{ id: 7, name: "Link's Awakening", release_year: 1993, thumb_url: null }],
      });
      const { container } = renderPicker();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      expect(vi.mocked(backend.searchSgdbGames)).toHaveBeenCalledWith("Zelda");
      expect(container.textContent).toContain("Link's Awakening");
      expect(container.textContent).not.toContain("No matches found.");
    });

    it("shows the throbber while the search is out, and none once it answered", async () => {
      let answer: (v: { success: true; games: never[] }) => void = () => {};
      vi.mocked(backend.searchSgdbGames).mockReturnValue(
        new Promise((resolve) => {
          answer = resolve;
        }),
      );
      const { container } = renderPicker();
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      expect(container.querySelector('[data-testid="spinner"]')).not.toBeNull();

      await act(async () => answer({ success: true, games: [] }));
      await flushAsync();
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
    });

    it("Enter in the search field runs a search (on-screen keyboard)", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: true,
        games: [{ id: 7, name: "Link's Awakening", release_year: 1993, thumb_url: null }],
      });
      const { container } = renderPicker();
      const input = container.querySelector('input[data-testid="text-field"]') as HTMLInputElement;
      await act(async () => {
        fireEvent.keyDown(input, { key: "Enter" });
      });
      await flushAsync();
      // Enter runs the search (not a close) — same as the Search button.
      expect(vi.mocked(backend.searchSgdbGames)).toHaveBeenCalledWith("Zelda");
      expect(container.textContent).toContain("Link's Awakening");
      expect(container.textContent).not.toContain("No matches found.");
    });

    it("selecting a search result applies (2-arg)", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: true,
        games: [{ id: 7, name: "Link's Awakening", release_year: 1993, thumb_url: null }],
      });
      const { container } = renderPicker();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Link's Awakening"));
      });
      await flushAsync();
      expect(vi.mocked(backend.applySgdbGameId)).toHaveBeenCalledWith(99, 7);
    });

    it("empty search results surface a 'No matches found.' message", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: true, games: [] });
      const { container } = renderPicker();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      expect(container.textContent).toContain("No matches found.");
    });

    it("search rejection surfaces an error message + debugLogs (non-vacuous catch)", async () => {
      vi.mocked(backend.searchSgdbGames).mockRejectedValue(new Error("net"));
      const { container } = renderPicker();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      // Catch's observable effects: the inline error + the debugLog.
      expect(container.textContent).toContain("Search failed");
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledExactlyOnceWith(
        "SgdbGamePickerModal: searchSgdbGames rejected: Error: net",
      );
    });

    it("R2 (TRIGGER_RIGHT) on the body fires a search", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: true,
        games: [{ id: 7, name: "Link's Awakening", release_year: 1993, thumb_url: null }],
      });
      const { container } = renderPicker();
      // The outer body Focusable is the first one in the tree; it carries the
      // onButtonDown handler (wired by the test mock to a "decky-button-down"
      // DOM event). GamepadButton.TRIGGER_RIGHT === 8.
      const body = container.querySelector('[data-testid="focusable"]') as HTMLElement;
      await act(async () => {
        fireEvent(body, new CustomEvent("decky-button-down", { detail: { button: 8 } }));
      });
      await flushAsync();
      expect(vi.mocked(backend.searchSgdbGames)).toHaveBeenCalledWith("Zelda");
      expect(container.textContent).toContain("Link's Awakening");
      expect(container.textContent).not.toContain("No matches found.");
    });

    it("a non-R2 button on the body does NOT fire a search", async () => {
      const { container } = renderPicker();
      const body = container.querySelector('[data-testid="focusable"]') as HTMLElement;
      await act(async () => {
        // GamepadButton.DIR_DOWN === 10 — navigation, not search.
        fireEvent(body, new CustomEvent("decky-button-down", { detail: { button: 10 } }));
      });
      await flushAsync();
      expect(vi.mocked(backend.searchSgdbGames)).not.toHaveBeenCalled();
    });

    it("unsuccessful (success:false) search surfaces an error message", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: false,
        reason: "server_unreachable",
        message: "Could not reach SteamGridDB",
      });
      const { container } = renderPicker();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      expect(container.textContent).toContain("Could not reach SteamGridDB");
    });

    it.each([
      ["no_api_key", "No SteamGridDB API key configured"],
      ["auth_failed", "Invalid API key"],
    ] as const)("a %s search shows the search's own message", async (reason, message) => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: false, reason, message });
      const { container } = renderPicker();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      expect(container.textContent).toContain(message);
      expect(container.textContent).not.toContain("Search failed");
    });

    it("clears previously shown candidates when a follow-up search returns no matches", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({ success: true, games: [] });
      const { container } = renderPicker([{ id: 1, name: "Super Mario", release_year: 1985, thumb_url: null }]);
      expect(container.textContent).toContain("Super Mario");
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      expect(container.textContent).not.toContain("Super Mario");
      expect(container.textContent).toContain("No matches found.");
    });

    it("clears previously shown candidates when a follow-up search fails", async () => {
      vi.mocked(backend.searchSgdbGames).mockResolvedValue({
        success: false,
        reason: "server_unreachable",
        message: "Could not reach SteamGridDB",
      });
      const { container } = renderPicker([{ id: 1, name: "Super Mario", release_year: 1985, thumb_url: null }]);
      expect(container.textContent).toContain("Super Mario");
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Search"));
      });
      await flushAsync();
      expect(container.textContent).not.toContain("Super Mario");
      expect(container.textContent).toContain("Could not reach SteamGridDB");
    });
  });

  // ----- apply failure paths -----

  describe("apply failures", () => {
    function renderCandidate() {
      const onApplied = vi.fn();
      const closeModal = vi.fn();
      const ui = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [{ id: 1, name: "Super Mario", release_year: null, thumb_url: null }],
          onApplied,
          closeModal,
        }),
      );
      return { ...ui, onApplied, closeModal };
    }

    it("a refused applySgdbGameId toasts the refusal's message, no applyAutomaticArtwork, no close", async () => {
      const message = "A removed-game cleanup is in progress; wait for it to finish before changing local game data.";
      vi.mocked(backend.applySgdbGameId).mockResolvedValue({ success: false, reason: "prune_active", message });
      const { container, onApplied, closeModal } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body: message }));
      expect(vi.mocked(artwork.applyAutomaticArtwork)).not.toHaveBeenCalled();
      expect(onApplied).not.toHaveBeenCalled();
      expect(closeModal).not.toHaveBeenCalled();
    });

    it("puts the throbber on the chosen tile while its game is applied, on no other, and takes it away after", async () => {
      let answer: (v: Awaited<ReturnType<typeof backend.applySgdbGameId>>) => void = () => {};
      vi.mocked(backend.applySgdbGameId).mockReturnValue(
        new Promise((resolve) => {
          answer = resolve;
        }),
      );
      const { container } = render(
        createElement(SgdbGamePickerModalContent, {
          romId: 88,
          appId: 6000,
          romName: "Mario",
          candidates: [
            { id: 1, name: "Super Mario", release_year: null, thumb_url: null },
            { id: 2, name: "Mario Kart", release_year: null, thumb_url: null },
          ],
          onApplied: vi.fn(),
          closeModal: vi.fn(),
        }),
      );
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Mario Kart"));
      });

      expect(container.querySelectorAll('[data-testid="spinner"]')).toHaveLength(1);
      expect(buttonContaining(container, "Mario Kart").querySelector('[data-testid="spinner"]')).not.toBeNull();

      await act(async () => answer({ success: false, reason: "prune_active", message: "busy" }));
      await flushAsync();
      expect(container.querySelector('[data-testid="spinner"]')).toBeNull();
    });

    it("applySgdbGameId rejection → 'Failed to apply artwork selection' + debugLogs (non-vacuous catch)", async () => {
      vi.mocked(backend.applySgdbGameId).mockRejectedValue(new Error("net"));
      const { container } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to apply artwork selection" }),
      );
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledExactlyOnceWith(
        "SgdbGamePickerModal: applySgdbGameId rejected: Error: net",
      );
    });

    it("applyAutomaticArtwork returning -1 → key toast", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(-1);
      const { container } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Set a SteamGridDB API key in Settings first" }),
      );
    });

    it("applyAutomaticArtwork returning 0 → 'No artwork available for this game'", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockResolvedValue(0);
      const { container } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "No artwork available for this game" }),
      );
    });

    it.each([
      ["an error of its own", new Error("io"), "Failed to apply artwork"],
      ["an endpoint that raised", new HostTransportError("backend_exception", "KeyError"), "Failed to apply artwork"],
      [
        "a stranded panel",
        new HostTransportError("stranded_panel", "Tender was restarted — restart Steam to use it again."),
        "Tender was restarted — restart Steam to use it again.",
      ],
    ])(
      "an apply that throws %s says it failed, never 'No artwork available' (#2776 D9)",
      async (_kind, error, body) => {
        vi.mocked(artwork.applyAutomaticArtwork).mockRejectedValue(error);
        const { container, onApplied } = renderCandidate();
        await act(async () => {
          fireEvent.click(buttonContaining(container, "Super Mario"));
        });
        await flushAsync();
        expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(expect.objectContaining({ body }));
        expect(vi.mocked(toaster.toast)).not.toHaveBeenCalledWith(
          expect.objectContaining({ body: "No artwork available for this game" }),
        );
        expect(vi.mocked(backend.debugLog)).toHaveBeenCalledExactlyOnceWith(
          `SgdbGamePickerModal: applyAutomaticArtwork rejected: ${error}`,
        );
        expect(onApplied).toHaveBeenCalledWith(0);
      },
    );

    it("an apply cancelled by leaving the game page says nothing and closes (#2776)", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockRejectedValue(new PruneLeaseAdmissionCancelled("cancelled"));
      const { container, onApplied, closeModal } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).not.toHaveBeenCalled();
      expect(onApplied).not.toHaveBeenCalled();
      expect(closeModal).toHaveBeenCalled();
      expect(vi.mocked(artwork.applySteamGridDbCover)).not.toHaveBeenCalled();
      expect(vi.mocked(backend.debugLog)).toHaveBeenCalledExactlyOnceWith(
        "SgdbGamePickerModal: the artwork apply was cancelled: Error: cancelled",
      );
    });

    it("an apply that fails after the game page was left says nothing (#2776)", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockImplementation(async () => {
        await releasePruneLeasesByOwner("game-detail:6000");
        throw new Error("io");
      });
      const { container, onApplied } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).not.toHaveBeenCalled();
      expect(onApplied).not.toHaveBeenCalled();
      expect(vi.mocked(artwork.applySteamGridDbCover)).not.toHaveBeenCalled();
    });

    it("a lost connection while applying says so instead of 'No artwork available' (#2776 D3)", async () => {
      vi.mocked(artwork.applyAutomaticArtwork).mockRejectedValue(new HostTransportError("connection_lost", "closed"));
      const { container } = renderCandidate();
      await act(async () => {
        fireEvent.click(buttonContaining(container, "Super Mario"));
      });
      await flushAsync();
      expect(vi.mocked(toaster.toast)).toHaveBeenCalledWith(
        expect.objectContaining({ body: "Failed to apply artwork: the connection to Tender's backend was lost." }),
      );
      expect(vi.mocked(toaster.toast)).not.toHaveBeenCalledWith(
        expect.objectContaining({ body: "No artwork available for this game" }),
      );
    });
  });
});
