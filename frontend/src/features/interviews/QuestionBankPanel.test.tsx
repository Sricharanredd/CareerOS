import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { QuestionBankPanel } from "@/features/interviews/QuestionBankPanel";
import type { Interview, InterviewQuestion } from "@/lib/types";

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

const QUESTIONS: InterviewQuestion[] = [
  {
    id: "q1",
    category: "technical",
    prompt: "Explain database indexes.",
    notes: "Mention B-trees.",
    is_prepared: false,
    interview_id: "i1",
    interview_label: "Round 1 · Backend Engineer — Northstar Labs",
    created_at: "2026-12-01T10:00:00",
    updated_at: "2026-12-01T10:00:00",
  },
  {
    id: "q2",
    category: "behavioral",
    prompt: "Tell me about a conflict.",
    notes: null,
    is_prepared: true,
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
        <QuestionBankPanel />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("QuestionBankPanel", () => {
  it("renders the bank and filters by category and preparation status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = new URL(String(input), "http://localhost");
        if (url.pathname.endsWith("/interview-questions")) {
          const category = url.searchParams.get("category");
          const prepared = url.searchParams.get("prepared");
          const items = QUESTIONS.filter(
            (question) =>
              (!category || question.category === category) &&
              (prepared === null || String(question.is_prepared) === prepared),
          );
          return json(page(items));
        }
        if (url.pathname.endsWith("/interviews")) return json(page([INTERVIEW]));
        return json({ detail: "no" }, 404);
      }),
    );

    renderPanel();
    expect(await screen.findByText("Explain database indexes.")).toBeInTheDocument();
    expect(screen.getByText("Tell me about a conflict.")).toBeInTheDocument();
    expect(screen.getByText(/Linked to Round 1/)).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Category"), "technical");
    expect(await screen.findByText("Explain database indexes.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByText("Tell me about a conflict.")).not.toBeInTheDocument(),
    );

    await userEvent.selectOptions(screen.getByLabelText("Category"), "all");
    await userEvent.selectOptions(screen.getByLabelText("Preparation status"), "prepared");
    expect(await screen.findByText("Tell me about a conflict.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByText("Explain database indexes.")).not.toBeInTheDocument(),
    );
  });

  it("creates and edits a question", async () => {
    const questions = QUESTIONS.map((question) => ({ ...question }));
    const bodies: { method: string; body: string | null }[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(String(input), "http://localhost");
        const method = init?.method ?? "GET";
        if (url.pathname.endsWith("/interview-questions") && method === "POST") {
          const body = JSON.parse(String(init?.body)) as Partial<InterviewQuestion>;
          bodies.push({ method, body: String(init?.body) });
          const created: InterviewQuestion = {
            id: "q3",
            category: body.category ?? "general",
            prompt: body.prompt ?? "",
            notes: body.notes ?? null,
            is_prepared: body.is_prepared ?? false,
            interview_id: null,
            interview_label: null,
            created_at: "2026-12-02T10:00:00",
            updated_at: "2026-12-02T10:00:00",
          };
          questions.push(created);
          return json(created, 201);
        }
        if (url.pathname.match(/\/interview-questions\/q\d+$/) && method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as Partial<InterviewQuestion>;
          bodies.push({ method, body: String(init?.body) });
          const id = url.pathname.split("/").pop();
          const question = questions.find((candidate) => candidate.id === id)!;
          Object.assign(question, body);
          return json(question);
        }
        if (url.pathname.endsWith("/interview-questions")) return json(page(questions));
        if (url.pathname.endsWith("/interviews")) return json(page([INTERVIEW]));
        return json({ detail: "no" }, 404);
      }),
    );

    renderPanel();
    await screen.findByText("Explain database indexes.");

    await userEvent.click(screen.getByRole("button", { name: "Add question" }));
    await userEvent.type(
      screen.getByPlaceholderText("e.g. Explain how you would design a rate limiter."),
      "How would you design a rate limiter?",
    );
    await userEvent.type(
      screen.getByLabelText("Preparation notes or draft answer"),
      "Token bucket, then discuss limits.",
    );
    const addButtons = screen.getAllByRole("button", { name: "Add question" });
    await userEvent.click(addButtons[addButtons.length - 1]);

    expect(
      await screen.findByText("How would you design a rate limiter?"),
    ).toBeInTheDocument();
    const post = bodies.find((body) => body.method === "POST");
    expect(JSON.parse(post!.body!)).toMatchObject({
      prompt: "How would you design a rate limiter?",
      category: "general",
      notes: "Token bucket, then discuss limits.",
    });

    await userEvent.click(
      screen.getByRole("button", { name: "Edit question: Explain database indexes." }),
    );
    const prompt = screen.getByPlaceholderText(
      "e.g. Explain how you would design a rate limiter.",
    );
    await userEvent.clear(prompt);
    await userEvent.type(prompt, "Explain composite indexes.");
    await userEvent.click(screen.getByRole("button", { name: "Save question" }));

    expect(await screen.findByText("Explain composite indexes.")).toBeInTheDocument();
    const patch = bodies.find((body) => body.method === "PATCH");
    expect(JSON.parse(patch!.body!)).toMatchObject({ prompt: "Explain composite indexes." });
  }, 15_000);
});
