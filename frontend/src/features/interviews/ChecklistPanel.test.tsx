import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { ChecklistPanel } from "@/features/interviews/ChecklistPanel";
import type { ChecklistItem, InterviewChecklist } from "@/lib/types";

const ITEMS: ChecklistItem[] = [
  {
    id: "c1",
    label: "Research company and role",
    position: 1,
    completed: false,
    completed_at: null,
    created_at: "2026-12-01T10:00:00",
    updated_at: "2026-12-01T10:00:00",
  },
  {
    id: "c2",
    label: "Review job description",
    position: 2,
    completed: false,
    completed_at: null,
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

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ChecklistPanel interviewId="i1" />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("ChecklistPanel", () => {
  it("shows progress, toggles an item and adds a custom item", async () => {
    const items = ITEMS.map((item) => ({ ...item }));
    const requests: { method: string; url: string; body: string | null }[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        const isChecklist = url.includes("/interviews/i1/checklist");
        const isItem = url.includes("/interview-checklist/");
        if (!isChecklist && !isItem) return json({ detail: "no" }, 404);

        if (method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as { completed: boolean };
          requests.push({ method, url, body: String(init?.body) });
          const id = url.split("/").pop();
          const item = items.find((candidate) => candidate.id === id)!;
          item.completed = body.completed;
          item.completed_at = body.completed ? "2026-12-02T10:00:00" : null;
          return json(item);
        }
        if (method === "POST") {
          const body = JSON.parse(String(init?.body)) as { label: string };
          requests.push({ method, url, body: String(init?.body) });
          const item: ChecklistItem = {
            id: "c3",
            label: body.label,
            position: 3,
            completed: false,
            completed_at: null,
            created_at: "2026-12-02T10:00:00",
            updated_at: "2026-12-02T10:00:00",
          };
          items.push(item);
          return json(item, 201);
        }

        const completed = items.filter((item) => item.completed).length;
        const body: InterviewChecklist = {
          interview_id: "i1",
          items,
          completed,
          total: items.length,
          progress: Math.round((100 * completed) / items.length),
        };
        return json(body);
      }),
    );

    renderPanel();

    expect(await screen.findByText("0 of 2 complete")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "0");

    await userEvent.click(screen.getByLabelText("Review job description"));

    expect(await screen.findByText("1 of 2 complete")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "50");
    await waitFor(() =>
      expect(requests.some((request) => request.method === "PATCH")).toBe(true),
    );

    await userEvent.type(screen.getByLabelText("Add a checklist item"), "Print portfolio");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByText("Print portfolio")).toBeInTheDocument();
    expect(await screen.findByText("1 of 3 complete")).toBeInTheDocument();
    const post = requests.find((request) => request.method === "POST");
    expect(JSON.parse(post!.body!)).toEqual({ label: "Print portfolio" });
  }, 15_000);

  it("offers the standard checklist when empty and surfaces load errors", async () => {
    let empty = true;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (!url.includes("/interviews/i1/checklist")) return json({ detail: "no" }, 404);
        if (init?.method === "POST") {
          empty = false;
          return json({
            interview_id: "i1",
            items: [
              {
                id: "c1",
                label: "Research company and role",
                position: 1,
                completed: false,
                completed_at: null,
                created_at: "2026-12-01T10:00:00",
                updated_at: "2026-12-01T10:00:00",
              },
            ],
            completed: 0,
            total: 1,
            progress: 0,
          });
        }
        if (!empty) {
          return json({
            interview_id: "i1",
            items: [
              {
                id: "c1",
                label: "Research company and role",
                position: 1,
                completed: false,
                completed_at: null,
                created_at: "2026-12-01T10:00:00",
                updated_at: "2026-12-01T10:00:00",
              },
            ],
            completed: 0,
            total: 1,
            progress: 0,
          });
        }
        return json({
          interview_id: "i1",
          items: [],
          completed: 0,
          total: 0,
          progress: 0,
        });
      }),
    );

    renderPanel();
    expect(await screen.findByText("No checklist items yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add standard checklist" }));
    expect(await screen.findByText("Research company and role")).toBeInTheDocument();
  });

  it("shows an error state when the checklist cannot load", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json({ error: { code: "server_error", message: "Nope" } }, 500),
      ),
    );

    renderPanel();
    expect(
      await screen.findByText("The preparation checklist could not be loaded."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
