import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { InterviewPrepDrawer } from "@/features/interviews/InterviewPrepDrawer";
import type { Interview } from "@/lib/types";

const INTERVIEW: Interview = {
  id: "i1",
  application: { id: "a1", title: "Backend Engineer", company_name: "Northstar Labs" },
  round_no: 1,
  type: "technical",
  scheduled_at: "2026-12-05T10:30:00",
  timezone: "Asia/Kolkata",
  interviewer: null,
  location: null,
  link: null,
  prep_notes: null,
  topics_to_revise: null,
  questions_to_ask: null,
  questions_asked: null,
  questions_unanswered: null,
  improvement_topics: null,
  self_assessment: null,
  next_steps: null,
  outcome: "pending",
  feedback: null,
  is_upcoming: true,
  created_at: "2026-12-01T10:00:00",
  updated_at: "2026-12-01T10:00:00",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function page<T>(items: T[]) {
  return { items, total: items.length, page: 1, page_size: 100 };
}

function renderDrawer() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <InterviewPrepDrawer interviewId="i1" onClose={() => undefined} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("InterviewPrepDrawer", () => {
  it("opens the preparation workspace with its tabs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = new URL(String(input), "http://localhost");
        if (url.pathname.endsWith("/interviews/i1")) return json(INTERVIEW);
        if (url.pathname.endsWith("/interviews/i1/checklist"))
          return json({
            interview_id: "i1",
            items: [],
            completed: 0,
            total: 0,
            progress: 0,
          });
        if (url.pathname.endsWith("/interview-questions")) return json(page([]));
        if (url.pathname.endsWith("/improvement-areas")) return json(page([]));
        if (url.pathname.endsWith("/interviews")) return json(page([INTERVIEW]));
        return json({ detail: "no" }, 404);
      }),
    );

    renderDrawer();

    expect(
      await screen.findByRole("heading", { name: "Round 1 · Northstar Labs" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Preparation checklist")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Debrief" }));
    expect(screen.getByText("After the interview")).toBeInTheDocument();
    expect(screen.getByLabelText("Outcome")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Questions" }));
    expect(await screen.findByText("Question bank")).toBeInTheDocument();
  });

  it("shows an error state when the interview cannot load", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json({ error: { code: "not_found", message: "Missing" } }, 404),
      ),
    );

    renderDrawer();
    expect(
      await screen.findByText("This interview could not be loaded."),
    ).toBeInTheDocument();
  });
});
