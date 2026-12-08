import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { ApplicationFormModal } from "@/features/applications/ApplicationFormModal";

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
