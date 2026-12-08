import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONNECTIVITY_PROBE, useConnectivity } from "@/pwa/useConnectivity";

function setOnline(value: boolean) {
  Object.defineProperty(navigator, "onLine", { configurable: true, get: () => value });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("useConnectivity", () => {
  it("reports offline without probing the server", async () => {
    setOnline(false);
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useConnectivity());

    await waitFor(() => expect(result.current.status).toBe("offline"));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("distinguishes an unreachable backend from an offline browser", async () => {
    setOnline(true);
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("connection refused"))));

    const { result } = renderHook(() => useConnectivity());

    await waitFor(() => expect(result.current.status).toBe("server-unreachable"));
  });

  it("claims online only after the probe succeeds", async () => {
    setOnline(true);
    const fetchMock = vi.fn(
      async () => new Response("{}", { status: 200, headers: { "content-type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useConnectivity());

    await waitFor(() => expect(result.current.status).toBe("online"));
    expect(fetchMock).toHaveBeenCalledWith(
      CONNECTIVITY_PROBE,
      expect.objectContaining({ cache: "no-store" }),
    );
  });
});
