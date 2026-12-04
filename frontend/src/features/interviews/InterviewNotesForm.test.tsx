import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { InterviewNotesForm } from "@/features/interviews/InterviewNotesForm";
import type { Interview } from "@/lib/types";

const INTERVIEW: Interview = {
  id: "i1",
  application: { id: "a1", title: "Backend Engineer", company_name: "Northstar Labs" },
  round_no: 1,
  type: "technical",
  scheduled_at: "2026-12-05T10:30:00",
  timezone: "Asia/Kolkata",
  interviewer: "Priya",
  location: null,
  link: null,
  prep_notes: "Re-read the system design notes.",
  topics_to_revise: "SQL joins, caching",
  questions_to_ask: "How is the team structured?",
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

function renderForm(mode: "before" | "after") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <InterviewNotesForm interview={INTERVIEW} mode={mode} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("InterviewNotesForm", () => {
  it("saves before-interview notes", async () => {
    const bodies: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (!String(input).includes("/interviews/i1")) return json({ detail: "no" }, 404);
        bodies.push(String(init?.body));
        return json({ ...INTERVIEW, updated_at: "2026-12-02T10:00:00" });
      }),
    );

    renderForm("before");
    expect(screen.getByText("Before the interview")).toBeInTheDocument();
    expect(screen.getByLabelText("Topics to revise")).toHaveValue("SQL joins, caching");

    await userEvent.clear(screen.getByLabelText("Topics to revise"));
    await userEvent.type(screen.getByLabelText("Topics to revise"), "Indexes and joins");
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }));

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(JSON.parse(bodies[0])).toMatchObject({
      prep_notes: "Re-read the system design notes.",
      topics_to_revise: "Indexes and joins",
      questions_to_ask: "How is the team structured?",
    });
  });

  it("records outcome, feedback and self-assessment after the interview", async () => {
    const bodies: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (!String(input).includes("/interviews/i1")) return json({ detail: "no" }, 404);
        bodies.push(String(init?.body));
        return json({ ...INTERVIEW, outcome: "completed" });
      }),
    );

    renderForm("after");
    expect(screen.getByText("After the interview")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Scheduled" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Rejected" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "On hold" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Outcome"), "completed");
    await userEvent.type(
      screen.getByLabelText("Interview experience and notes"),
      "Friendly panel, deep on databases.",
    );
    await userEvent.type(
      screen.getByLabelText("My self-assessment"),
      "Clear on fundamentals, rushed the estimate.",
    );
    await userEvent.type(
      screen.getByLabelText("Next steps or follow-up notes"),
      "Send a thank-you note.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }));

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(JSON.parse(bodies[0])).toMatchObject({
      outcome: "completed",
      feedback: "Friendly panel, deep on databases.",
      self_assessment: "Clear on fundamentals, rushed the estimate.",
      next_steps: "Send a thank-you note.",
    });
  });
});
