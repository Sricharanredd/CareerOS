import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const pwa = vi.hoisted(() => ({
  needRefresh: true,
  setNeedRefresh: vi.fn(),
  updateServiceWorker: vi.fn(),
}));

const connectivity = vi.hoisted(() => ({
  status: "online" as "checking" | "online" | "offline" | "server-unreachable",
  check: vi.fn(),
}));

vi.mock("virtual:pwa-register/react", () => ({
  useRegisterSW: () => ({
    needRefresh: [pwa.needRefresh, pwa.setNeedRefresh],
    offlineReady: [false, vi.fn()],
    updateServiceWorker: pwa.updateServiceWorker,
  }),
}));

vi.mock("@/pwa/useConnectivity", () => ({
  useConnectivity: () => connectivity,
}));

import { ConnectivityBanner, UpdatePrompt } from "@/pwa/PwaNotices";

beforeEach(() => {
  connectivity.status = "online";
  connectivity.check.mockReset();
  pwa.setNeedRefresh.mockReset();
  pwa.updateServiceWorker.mockReset();
  pwa.needRefresh = true;
});

describe("ConnectivityBanner", () => {
  it("stays quiet while the backend is reachable", () => {
    const { container } = render(<ConnectivityBanner />);
    expect(container).toBeEmptyDOMElement();
  });

  it("explains that the shell is cached but data needs a connection when offline", () => {
    connectivity.status = "offline";
    render(<ConnectivityBanner />);
    expect(screen.getByText("You're offline")).toBeInTheDocument();
    expect(screen.getByText(/need a connection/i)).toBeInTheDocument();
  });

  it("separates an unreachable backend from being offline and offers a retry", async () => {
    connectivity.status = "server-unreachable";
    render(<ConnectivityBanner />);
    expect(screen.getByText("CareerOS can't reach the server")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(connectivity.check).toHaveBeenCalledTimes(1);
  });
});

describe("UpdatePrompt", () => {
  it("waits for the owner to reload and reloads on request", async () => {
    render(<UpdatePrompt />);
    expect(screen.getByText(/new version of CareerOS is ready/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /later/i }));
    expect(pwa.setNeedRefresh).toHaveBeenCalledWith(false);

    await userEvent.click(screen.getByRole("button", { name: /reload/i }));
    expect(pwa.updateServiceWorker).toHaveBeenCalledWith(true);
  });
});
