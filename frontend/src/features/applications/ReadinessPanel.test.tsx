import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { ReadinessPanel } from "@/features/applications/ReadinessPanel";
import type { Readiness } from "@/lib/types";

const INITIAL: Readiness = {
  score: 60,
  status: "in_progress",
  items: [
    {
      key: "job_description",
      label: "Job description saved",
      state: "completed",
      mandatory: true,
      editable: false,
      hint: "The posting text is saved.",
      action: "job_description",
    },
    {
      key: "resume_tailored",
      label: "Resume tailored to this role",
      state: "pending",
      mandatory: true,
      editable: true,
      hint: "Adjust the summary and keywords, then confirm.",
      action: null,
    },
    {
      key: "cover_letter",
      label: "Cover letter prepared",
      state: "pending",
      mandatory: false,
      editable: true,
      hint: "Write one or decide it is not needed.",
      action: null,
    },
  ],
  mandatory_missing: ["Resume tailored to this role"],
  explanation: "3 of 5 applicable tasks complete. Blocking: Resume tailored to this role.",
  updated_at: null,
};

const UPDATED: Readiness = {
  ...INITIAL,
  score: 80,
  items: INITIAL.items.map((item) =>
    item.key === "resume_tailored" ? { ...item, state: "completed" } : item,
  ),
  mandatory_missing: [],
  explanation: "4 of 5 applicable tasks complete.",
};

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
        <ReadinessPanel applicationId="app1" />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("ReadinessPanel", () => {
  it("renders checklist states, recalculates after an update and shows the score", async () => {
    const requests: { method: string; body: string | null }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (!url.includes("/applications/app1/readiness")) return json({ detail: "no" }, 404);
        if (init?.method === "PATCH") {
          requests.push({ method: "PATCH", body: String(init.body) });
          return json(UPDATED);
        }
        return json(INITIAL);
      }),
    );

    renderPanel();

    expect(await screen.findByText("60%")).toBeInTheDocument();
    expect(screen.getByText("Blocking preparation tasks")).toBeInTheDocument();
    expect(screen.getByText(/does not change the application status/)).toBeInTheDocument();

    await userEvent.selectOptions(
      screen.getByLabelText("Resume tailored to this role state"),
      "completed",
    );

    expect(await screen.findByText("80%")).toBeInTheDocument();
    await waitFor(() => expect(requests).toHaveLength(1));
    expect(JSON.parse(requests[0].body!)).toEqual({
      item: "resume_tailored",
      state: "completed",
    });
    expect(screen.queryByText("Blocking preparation tasks")).not.toBeInTheDocument();
  });

  it("supports marking an item not applicable", async () => {
    const requests: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (!url.includes("/applications/app1/readiness")) return json({ detail: "no" }, 404);
        if (init?.method === "PATCH") {
          requests.push(String(init.body));
          return json({
            ...INITIAL,
            items: INITIAL.items.map((item) =>
              item.key === "cover_letter"
                ? { ...item, state: "not_applicable" }
                : item,
            ),
          });
        }
        return json(INITIAL);
      }),
    );

    renderPanel();
    await screen.findByText("60%");
    await userEvent.selectOptions(
      screen.getByLabelText("Cover letter prepared state"),
      "not_applicable",
    );

    await waitFor(() => expect(requests).toHaveLength(1));
    expect(JSON.parse(requests[0])).toEqual({
      item: "cover_letter",
      state: "not_applicable",
    });
    expect(screen.getByLabelText("Cover letter prepared state")).toHaveValue("not_applicable");
  });
});
