import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

function installEvent(outcome: "accepted" | "dismissed") {
  const event = new Event("beforeinstallprompt");
  const prompt = vi.fn(async () => undefined);
  Object.assign(event, { prompt, userChoice: Promise.resolve({ outcome }) });
  return { event, prompt };
}

describe("useInstallPrompt", () => {
  it("prompts only on an explicit call and does not repeat after a dismissal", async () => {
    const { useInstallPrompt } = await import("@/pwa/useInstallPrompt");
    const { result } = renderHook(() => useInstallPrompt());
    expect(result.current.canInstall).toBe(false);

    const { event, prompt } = installEvent("dismissed");
    act(() => {
      window.dispatchEvent(event);
    });

    expect(result.current.canInstall).toBe(true);
    expect(prompt).not.toHaveBeenCalled();

    let outcome: string | undefined;
    await act(async () => {
      outcome = await result.current.promptInstall();
    });

    expect(outcome).toBe("dismissed");
    expect(prompt).toHaveBeenCalledTimes(1);
    expect(result.current.canInstall).toBe(false);

    await act(async () => {
      outcome = await result.current.promptInstall();
    });
    expect(outcome).toBe("unavailable");
    expect(prompt).toHaveBeenCalledTimes(1);
  });
});
