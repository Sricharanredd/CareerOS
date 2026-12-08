import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { ApplicationFormModal } from "@/features/applications/ApplicationFormModal";
import type { ApplicationDetail } from "@/lib/types";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderModal(postResponse?: () => Response) {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/companies/options")) {
        return json([{ id: "c1", name: "Acme", archived_at: null }]);
      }
      if (url.includes("/job-descriptions/options")) return json([]);
      if (url.includes("/resumes")) {
        return json({ items: [], total: 0, page: 1, page_size: 100, pages: 0 });
      }
      if (url.endsWith("/applications") && init?.method === "POST") {
        bodies.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        return postResponse ? postResponse() : json({ id: "a1" }, 201);
      }
      return json({});
    }),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ApplicationFormModal open onClose={() => undefined} />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return bodies;
}

afterEach(() => vi.unstubAllGlobals());

const existingApplication: ApplicationDetail = {
  id: "a1",
  title: "Backend Engineer",
  status: "interviewing",
  location: null,
  work_mode: null,
  employment_type: null,
  job_url: null,
  applied_on: "2026-11-01",
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  salary_period: null,
  source: null,
  follow_up_on: null,
  archived_at: null,
  created_at: "2026-11-01T10:00:00",
  updated_at: "2026-11-01T10:00:00",
  company: { id: "c1", name: "Acme" },
  job_description: null,
  resume_version: null,
  notes: null,
  rejection_reason: null,
  offer_amount: null,
  offer_deadline: null,
  jd_id: null,
  resume_version_id: null,
  events: [],
};

function renderEditModal(application: ApplicationDetail) {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/companies/options")) {
        return json([{ id: "c1", name: "Acme", archived_at: null }]);
      }
      if (url.includes("/job-descriptions/options")) return json([]);
      if (url.endsWith("/applications/a1") && init?.method === "PATCH") {
        bodies.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        return json({ id: "a1" });
      }
      return json({});
    }),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ApplicationFormModal open onClose={() => undefined} application={application} />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return bodies;
}

describe("ApplicationFormModal edit", () => {
  it("sends the outcome details the user edited", async () => {
    const bodies = renderEditModal(existingApplication);

    fireEvent.click(screen.getByRole("button", { name: /outcome details/i }));
    fireEvent.change(screen.getByLabelText(/rejection reason/i), {
      target: { value: "Role was re-scoped" },
    });
    fireEvent.change(screen.getByLabelText(/offer amount/i), { target: { value: "120000" } });
    fireEvent.change(screen.getByLabelText(/offer deadline/i), {
      target: { value: "2026-01-31" },
    });

    fireEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      rejection_reason: "Role was re-scoped",
      offer_amount: "120000",
      offer_deadline: "2026-01-31",
    });
    expect(bodies[0]).not.toHaveProperty("status");
    expect(bodies[0]).not.toHaveProperty("new_job_description");
    expect(bodies[0]).not.toHaveProperty("duplicate_override");
  });

  it("clears an outcome field by sending null", async () => {
    const bodies = renderEditModal({
      ...existingApplication,
      rejection_reason: "Old reason",
    });

    const rejection = screen.getByLabelText(/rejection reason/i);
    expect(rejection).toHaveValue("Old reason");
    fireEvent.change(rejection, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0].rejection_reason).toBeNull();
  });
});

describe("ApplicationFormModal new JD", () => {
  it("sends the pasted JD with the application instead of creating it separately", async () => {
    const bodies = renderModal();

    const company = screen.getByLabelText(/^Company/);
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Acme" })).toBeInTheDocument(),
    );
    await userEvent.selectOptions(company, "c1");

    await userEvent.type(screen.getByLabelText(/^Role title/), "Backend Engineer");
    await userEvent.click(screen.getByLabelText(/paste a new job description/i));
    await userEvent.type(screen.getByLabelText(/new jd role title/i), "Senior Backend");
    await userEvent.type(
      screen.getByLabelText(/job description text/i),
      "Five years of Python and SQL experience.",
    );

    await userEvent.click(screen.getByRole("button", { name: /add application/i }));

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0].jd_id).toBeNull();
    expect(bodies[0].new_job_description).toEqual({
      title: "Senior Backend",
      raw_text: "Five years of Python and SQL experience.",
    });
  });

  it("keeps typed values after a failed save and only resubmits on request", async () => {
    const bodies = renderModal(() =>
      json(
        {
          error: {
            code: "server_error",
            message: "Something went wrong on the server.",
          },
        },
        500,
      ),
    );

    const company = screen.getByLabelText(/^Company/);
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Acme" })).toBeInTheDocument(),
    );
    await userEvent.selectOptions(company, "c1");

    const title = screen.getByLabelText(/^Role title/);
    await userEvent.type(title, "Data Engineer");
    await userEvent.click(screen.getByRole("button", { name: /add application/i }));

    expect(await screen.findByText("Something went wrong on the server.")).toBeInTheDocument();
    expect(title).toHaveValue("Data Engineer");
    expect(bodies).toHaveLength(1);

    await userEvent.click(screen.getByRole("button", { name: /add application/i }));
    await waitFor(() => expect(bodies).toHaveLength(2));
  });
});
