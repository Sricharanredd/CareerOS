import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useCreateTask } from "@/lib/queries";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("productivity mutations", () => {
  it("invalidates the dashboard cache so follow-up and task counts refresh", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            id: "t1",
            title: "Send a follow-up",
            description: null,
            priority: "medium",
            status: "open",
            due_on: null,
            completed_at: null,
            is_overdue: false,
            application: null,
            created_at: "2026-12-02T10:00:00",
            updated_at: "2026-12-02T10:00:00",
          }),
          { status: 201, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    client.setQueryData(["dashboard"], { total_applications: 0 });

    const { result } = renderHook(() => useCreateTask(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    });

    await act(async () => {
      await result.current.mutateAsync({ title: "Send a follow-up" });
    });

    expect(client.getQueryState(["dashboard"])?.isInvalidated).toBe(true);
  });
});
