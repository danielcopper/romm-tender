import { beforeEach, describe, expect, it, vi } from "vitest";

import * as backend from "../api/backend";
import { HostTransportError, onHostConnected } from "../api/host";

async function freshModule(): Promise<typeof import("./startsHeld")> {
  vi.resetModules();
  return import("./startsHeld");
}

const settle = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0));

vi.mock("../api/backend", () => ({ logError: vi.fn(), panelHoldsStarts: vi.fn() }));

describe("the panel's word that it holds Steam's starts", () => {
  beforeEach(() => {
    vi.mocked(onHostConnected).mockReset();
    vi.mocked(backend.panelHoldsStarts).mockReset().mockResolvedValue({ success: true });
    vi.mocked(backend.logError).mockReset();
  });

  it("is given at once, and once however often it is asked for", async () => {
    const { sayPanelHoldsStarts } = await freshModule();

    sayPanelHoldsStarts();
    sayPanelHoldsStarts();

    expect(backend.panelHoldsStarts).toHaveBeenCalledTimes(1);
    expect(onHostConnected).toHaveBeenCalledTimes(1);
  });

  it("is given again on every new connection, for the backend keeps it no longer than one", async () => {
    const { sayPanelHoldsStarts } = await freshModule();
    sayPanelHoldsStarts();
    const reconnected = vi.mocked(onHostConnected).mock.calls[0]![0];

    reconnected();
    reconnected();

    expect(backend.panelHoldsStarts).toHaveBeenCalledTimes(3);
  });

  it("leaves a word lost with its connection to the next one, and logs any other failure", async () => {
    const { sayPanelHoldsStarts } = await freshModule();
    vi.mocked(backend.panelHoldsStarts).mockRejectedValueOnce(new HostTransportError("connection_lost", "gone"));
    sayPanelHoldsStarts();
    await settle();
    expect(backend.logError).not.toHaveBeenCalled();

    vi.mocked(backend.panelHoldsStarts).mockRejectedValueOnce(new Error("broke"));
    vi.mocked(onHostConnected).mock.calls[0]![0]();
    await settle();

    expect(backend.logError).toHaveBeenCalledWith(expect.stringContaining("broke"));
  });
});
