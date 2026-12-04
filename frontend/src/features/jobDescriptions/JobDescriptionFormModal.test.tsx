import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { JobDescriptionFormModal } from "@/features/jobDescriptions/JobDescriptionFormModal";

const EXTRACTION = {
  location: "Remote — India",
  work_mode: "remote",
  employment_type: "full_time",
  experience_years: 5,
  experience_evidence: "5+ years of professional experience.",
  education_level: "bachelor",
  education: "Bachelor's degree in Computer Science.",
  certifications: [],
  required_skills: ["Python", "SQL"],
  preferred_skills: ["Kubernetes"],
  responsibilities: ["Design and operate Python services"],
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderModal() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/job-descriptions/extract")) return json(EXTRACTION);
      if (url.includes("/companies/options")) return json([]);
      return json({ error: { code: "not_found", message: "not found" } }, 404);
    }),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <JobDescriptionFormModal open onClose={() => undefined} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("JobDescriptionFormModal extraction", () => {
  it("fills empty fields but keeps the user's own skills", async () => {
    renderModal();
    const text = screen.getByLabelText(/job description text/i);
    await userEvent.type(text, "Senior backend role with 5+ years.");
    const required = screen.getByLabelText(/required skills/i);
    await userEvent.type(required, "Rust");

    await userEvent.click(screen.getByRole("button", { name: /extract details/i }));

    await waitFor(() => expect(required).toHaveValue("Rust"));
    expect(screen.getByLabelText(/preferred skills/i)).toHaveValue("Kubernetes");
    expect(screen.getByLabelText(/location/i)).toHaveValue("Remote — India");
    expect(await screen.findByText("5+ years")).toBeInTheDocument();
  });

  it("replaces user edits only after an explicit second action", async () => {
    renderModal();
    await userEvent.type(screen.getByLabelText(/job description text/i), "Backend role.");
    const required = screen.getByLabelText(/required skills/i);
    await userEvent.type(required, "Rust");

    await userEvent.click(screen.getByRole("button", { name: /extract details/i }));
    await waitFor(() => expect(required).toHaveValue("Rust"));

    await userEvent.click(screen.getByRole("button", { name: /replace my edits/i }));
    await waitFor(() => expect(required).toHaveValue("Python, SQL"));
  });
});
