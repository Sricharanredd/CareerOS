import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";

const install = vi.hoisted(() => ({
  installed: false,
  canInstall: true,
  isIos: false,
  promptInstall: vi.fn(),
}));

vi.mock("@/pwa/useInstallPrompt", () => ({
  useInstallPrompt: () => install,
}));

import { InstallMenuItem } from "@/pwa/InstallMenuItem";

function renderItem() {
  return render(
    <ToastProvider>
      <InstallMenuItem onDone={() => undefined} />
    </ToastProvider>,
  );
}

beforeEach(() => {
  install.installed = false;
  install.canInstall = true;
  install.isIos = false;
  install.promptInstall.mockReset();
});

describe("InstallMenuItem", () => {
  it("never prompts until the owner clicks install", async () => {
    install.promptInstall.mockResolvedValue("accepted");
    renderItem();

    expect(install.promptInstall).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("menuitem", { name: /install app/i }));
    expect(install.promptInstall).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/installing careeros/i)).toBeInTheDocument();
  });

  it("stays hidden once installed", () => {
    install.installed = true;
    renderItem();
    expect(screen.queryByRole("menuitem", { name: /install app/i })).not.toBeInTheDocument();
  });

  it("offers manual instructions when no install prompt is available (iOS)", async () => {
    install.canInstall = false;
    install.isIos = true;
    install.promptInstall.mockResolvedValue("unavailable");
    renderItem();

    await userEvent.click(screen.getByRole("menuitem", { name: /install app/i }));
    expect(await screen.findByText(/add to home screen/i)).toBeInTheDocument();
  });
});
