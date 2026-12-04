import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { ImprovementAreasPanel } from "@/features/interviews/ImprovementAreasPanel";
import type { ImprovementArea } from "@/lib/types";

const AREAS: ImprovementArea[] = [
  {
    id: "a1",
    title: "System design",
    status: "in_progress",
    notes: "Practice one design prompt per week.",
    interview_id: "i1",
    interview_label: "Round 1 · Backend Engineer — Northstar Labs",
    created_at: "2026-12-01T10:00:00",
    updated_at: "2026-12-01T10:00:00",
  },
  {
    id: "a2",
    title: "SQL",
    status: "not_started",
    notes: null,
    interview_id: null,
    interview_label: null,
    created_at: "2026-12-01T10:00:00",
    updated_at: "2026-12-01T10:00:00",
  },
];

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function page<T>(items: T[]) {
  return { items, total: items.length, page: 1, page_size: 100 };
}

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ImprovementAreasPanel />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("ImprovementAreasPanel", () => {
  it("renders areas and updates a status inline", async () => {
    const areas = AREAS.map((area) => ({ ...area }));
    const bodies: string[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(String(input), "http://localhost");
        const method = init?.method ?? "GET";
        if (url.pathname.match(/\/improvement-areas\/a\d+$/) && method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as Partial<ImprovementArea>;
          bodies.push(String(init?.body));
          const id = url.pathname.split("/").pop();
          const area = areas.find((candidate) => candidate.id === id)!;
          Object.assign(area, body);
          return json(area);
        }
        if (url.pathname.endsWith("/improvement-areas")) {
          const status = url.searchParams.get("status");
          return json(page(areas.filter((area) => !status || area.status === status)));
        }
        if (url.pathname.endsWith("/interviews")) return json(page([]));
        return json({ detail: "no" }, 404);
      }),
    );

    renderPanel();
    expect(await screen.findByText("System design")).toBeInTheDocument();
    expect(screen.getByText("Practice one design prompt per week.")).toBeInTheDocument();
    expect(screen.getByText(/Linked to Round 1/)).toBeInTheDocument();
    expect(screen.getByText("SQL")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("System design status"), "improved");

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(JSON.parse(bodies[0])).toEqual({ status: "improved" });
    await waitFor(() =>
      expect(screen.getByLabelText("System design status")).toHaveValue("improved"),
    );
  });

  it("filters by status and shows an empty state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = new URL(String(input), "http://localhost");
        if (url.pathname.endsWith("/improvement-areas")) {
          const status = url.searchParams.get("status");
          const items = status ? AREAS.filter((area) => area.status === status) : AREAS;
          return json(page(items));
        }
        if (url.pathname.endsWith("/interviews")) return json(page([]));
        return json({ detail: "no" }, 404);
      }),
    );

    renderPanel();
    await screen.findByText("System design");
    await userEvent.selectOptions(screen.getByLabelText("Status"), "improved");

    expect(await screen.findByText("No areas with this status")).toBeInTheDocument();
  });
});
