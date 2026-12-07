import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { CHOOSE_GAME_FIRST } from "../../utils/artworkTabWording";
import { GameOptionsGroup, PlayStateButton } from "./PlayStateButton";

const baseProps = (
  overrides: Partial<Parameters<typeof PlayStateButton>[0]> = {},
): Parameters<typeof PlayStateButton>[0] => ({
  pressState: null,
  refusal: null,
  checkFailed: false,
  refreshArtworkDisabled: false,
  onPlay: vi.fn(),
  onRefreshArtwork: vi.fn(),
  onRefreshMetadata: vi.fn(),
  onUninstall: vi.fn(),
  ...overrides,
});

const renderButton = (props: Partial<Parameters<typeof PlayStateButton>[0]> = {}) =>
  render(<PlayStateButton {...baseProps(props)} />);

describe("PlayStateButton", () => {
  it("presses PLAY, and opens the game's menu from the chevron with Refresh Artwork, Refresh Metadata, and Uninstall in order", () => {
    const onPlay = vi.fn();
    const onRefreshArtwork = vi.fn();
    const onRefreshMetadata = vi.fn();
    const onUninstall = vi.fn();
    renderButton({ onPlay, onRefreshArtwork, onRefreshMetadata, onUninstall });

    fireEvent.click(screen.getByRole("button", { name: "PLAY" }));
    expect(onPlay).toHaveBeenCalledTimes(1);

    const toggle = screen.getByRole("button", { name: "Game Options" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAttribute("title", "Game Options");
    expect(toggle).toHaveStyle({ cursor: "pointer" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(document.querySelectorAll("style")).toHaveLength(0);

    const items = screen.getAllByRole("menuitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent(/^Refresh Artwork$/);
    expect(items[0]).not.toHaveTextContent(CHOOSE_GAME_FIRST);
    expect(items[1]).toHaveTextContent("Refresh Metadata");
    expect(items[2]).toHaveTextContent("Uninstall");
    expect(items[0]).toHaveStyle({ color: "#c7d5e0", cursor: "pointer" });
    expect(items[1]).toHaveStyle({ color: "#c7d5e0", cursor: "pointer" });
    expect(items[2]).toHaveStyle({ color: "#ff6b6b", cursor: "pointer" });
    expect(items[0]?.querySelector("svg")).toHaveStyle({ flexShrink: "0" });
    expect(items[2]).not.toHaveAttribute("title");

    fireEvent.click(items[0]!);
    expect(onRefreshArtwork).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("menuitem", { name: "Refresh Metadata" }));
    expect(onRefreshMetadata).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("menuitem", { name: "Uninstall" }));
    expect(onUninstall).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("greys Refresh Artwork with CHOOSE_GAME_FIRST when told the ROM has no SteamGridDB game", () => {
    const onRefreshArtwork = vi.fn();
    const onRefreshMetadata = vi.fn();
    renderButton({ refreshArtworkDisabled: true, onRefreshArtwork, onRefreshMetadata });

    fireEvent.click(screen.getByRole("button", { name: "Game Options" }));
    const refresh = screen.getByRole("menuitem", { name: /Refresh Artwork/ });
    expect(refresh).toBeDisabled();
    expect(refresh).toHaveStyle({ opacity: "0.6", cursor: "default" });
    expect(refresh).toHaveTextContent(CHOOSE_GAME_FIRST);

    fireEvent.click(refresh);
    expect(onRefreshArtwork).not.toHaveBeenCalled();

    expect(screen.getByRole("menuitem", { name: "Refresh Metadata" })).toBeEnabled();
    expect(screen.getByRole("menuitem", { name: "Uninstall" })).toBeEnabled();
  });

  it("closes the menu on a second press of the chevron, a click outside it, or a press of PLAY", () => {
    renderButton();
    const toggle = screen.getByRole("button", { name: "Game Options" });

    fireEvent.click(toggle);
    fireEvent.click(toggle);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "PLAY" }));
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("raises its group above the page while the menu is open", () => {
    const { container } = renderButton();
    const group = container.querySelector(".tender-desktop-play-btn-group");
    expect(group).toHaveStyle({ zIndex: "20" });

    fireEvent.click(screen.getByRole("button", { name: "Game Options" }));
    expect(group).toHaveStyle({ zIndex: "1000" });
  });

  it.each([
    ["checking", "PREPARING..."],
    ["syncing", "SYNCING SAVES..."],
    ["launching", "LAUNCHING..."],
  ] as const)("reads %s's label, disables the main button, and offers no menu", (pressState, label) => {
    renderButton({ pressState });

    expect(screen.getByRole("button", { name: label })).toBeDisabled();
    const toggle = screen.getByRole("button", { name: "Game Options" });
    expect(toggle).toBeDisabled();
    expect(toggle).toHaveStyle({ cursor: "default" });
    fireEvent.click(toggle);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("disables the chevron while a version switch is under way, and closes an open menu when one starts", () => {
    const { rerender } = renderButton();
    fireEvent.click(screen.getByRole("button", { name: "Game Options" }));
    expect(screen.getByRole("menu")).toBeInTheDocument();

    rerender(<PlayStateButton {...baseProps({ switching: true })} />);

    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "Game Options" });
    expect(toggle).toBeDisabled();
    expect(toggle).toHaveStyle({ cursor: "default" });
    expect(toggle).toHaveAttribute("title", "Game Options");
  });

  it("keeps the chevron openable and disables only Uninstall, saying why, while another version is being uninstalled", () => {
    const onRefreshArtwork = vi.fn();
    const onRefreshMetadata = vi.fn();
    const onUninstall = vi.fn();
    renderButton({ uninstallElsewhere: true, onRefreshArtwork, onRefreshMetadata, onUninstall });

    const toggle = screen.getByRole("button", { name: "Game Options" });
    expect(toggle).toBeEnabled();
    expect(toggle).toHaveAttribute("title", "Game Options");

    fireEvent.click(toggle);
    const uninstall = screen.getByRole("menuitem", { name: "Uninstall" });
    expect(uninstall).toBeDisabled();
    expect(uninstall).toHaveAttribute("title", "Another version of this game is being uninstalled");
    expect(uninstall).toHaveStyle({ opacity: "0.6", cursor: "default" });
    fireEvent.click(uninstall);
    expect(onUninstall).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("menuitem", { name: "Refresh Artwork" }));
    expect(onRefreshArtwork).toHaveBeenCalledTimes(1);

    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("menuitem", { name: "Refresh Metadata" }));
    expect(onRefreshMetadata).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["a version switch", { switching: true }],
    ["a press", { pressState: "checking" as const }],
  ])("leaves a menu that %s closed shut once it ends", (_, refusing) => {
    const props = baseProps();
    const { rerender } = render(<PlayStateButton {...props} />);
    fireEvent.click(screen.getByRole("button", { name: "Game Options" }));
    expect(screen.getByRole("menu")).toBeInTheDocument();

    rerender(<PlayStateButton {...props} {...refusing} />);
    rerender(<PlayStateButton {...props} />);

    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Game Options" })).toHaveAttribute("aria-expanded", "false");
  });

  it("omits Uninstall from GameOptionsGroup when onUninstall is not provided", () => {
    const onRefreshArtwork = vi.fn();
    const onRefreshMetadata = vi.fn();
    render(
      <GameOptionsGroup
        menuDisabled={false}
        refreshArtworkDisabled={false}
        onRefreshArtwork={onRefreshArtwork}
        onRefreshMetadata={onRefreshMetadata}
        renderAction={(closeMenu) => (
          <button type="button" onClick={closeMenu}>
            DOWNLOAD
          </button>
        )}
      />,
    );

    const toggle = screen.getByRole("button", { name: "Game Options" });
    fireEvent.click(toggle);
    expect(screen.getAllByRole("menuitem").map((el) => el.textContent)).toEqual([
      "Refresh Artwork",
      "Refresh Metadata",
    ]);
    expect(screen.queryByRole("menuitem", { name: "Uninstall" })).not.toBeInTheDocument();

    for (const [label, spy] of [
      ["Refresh Artwork", onRefreshArtwork],
      ["Refresh Metadata", onRefreshMetadata],
    ] as const) {
      if (!screen.queryByRole("menu")) fireEvent.click(toggle);
      fireEvent.click(screen.getByRole("menuitem", { name: label }));
      expect(spy).toHaveBeenCalledTimes(1);
      expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    }
  });
});
