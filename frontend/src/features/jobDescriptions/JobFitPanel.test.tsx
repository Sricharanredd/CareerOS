import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { JobFitPanel } from "@/features/jobDescriptions/JobFitPanel";
import type { Assessment } from "@/lib/types";

const RESUME = {
  id: "r1",
  name: "Backend",
  headline: null,
  archived_at: null,
  created_at: "2026-11-01T10:00:00",
  updated_at: "2026-11-01T10:00:00",
  version_count: 2,
  current_version_no: 2,
  current_file_name: "backend.docx",
};

const RESUME_DETAIL = {
  ...RESUME,
  versions: [
    {
      id: "v2",
      version_no: 2,
      label: "Tailored",
      notes: null,
      created_at: "2026-11-20T10:00:00",
      file_id: "f2",
      extracted_chars: 900,
      is_current: true,
    },
    {
      id: "v1",
      version_no: 1,
      label: null,
      notes: null,
      created_at: "2026-11-01T10:00:00",
      file_id: "f1",
      extracted_chars: 800,
      is_current: false,
    },
  ],
};

const ASSESSMENT: Assessment = {
  job: { id: "jd1", title: "Senior Backend Engineer", company_name: "Acme", location: "Remote" },
  resume: { id: "v2", resume_id: "r1", resume_name: "Backend", version_no: 2, label: "Tailored" },
  requirements: {
    source: "sections",
    required: [{ skill: "Python", evidence: "Required: Python" }],
    preferred: [{ skill: "Kubernetes", evidence: "Preferred: Kubernetes" }],
    experience_years: 5,
    experience_evidence: "5+ years",
    education_level: "bachelor",
    education_evidence: "Bachelor's degree",
    education_mentioned: true,
    certifications: [],
    location: "Remote",
    work_mode: "remote",
    salary_mentions: [],
    responsibilities: [],
  },
  job_fit: {
    score: 62,
    status: "ok",
    categories: [
      {
        key: "required_skills",
        label: "Required skills",
        weight: 0.55,
        status: "scored",
        score: 0.75,
        detail: "1 strong, 0 partial, 1 missing of 2 required skills.",
      },
    ],
    matches: [
      {
        skill: "Python",
        requirement: "required",
        strength: "strong",
        evidence: "Built Python services on AWS.",
        source_section: "experience",
      },
      {
        skill: "Kubernetes",
        requirement: "preferred",
        strength: "missing",
        evidence: null,
        source_section: null,
      },
    ],
    eligibility: [
      { kind: "experience", status: "needs_review", detail: "Posting asks for 5+ years." },
    ],
    recommendation: "Reasonable fit. Close the gaps before applying.",
    explanation: "Required skills partially match.",
    missing_data: [],
  },
  resume_match: {
    score: 58,
    status: "ok",
    required_coverage: 0.75,
    preferred_coverage: null,
    matches: [],
    missing_keywords: ["Kubernetes"],
    sections_to_improve: [
      { title: "Add evidence", detail: "Describe where you used Kubernetes, if true." },
    ],
    explanation: "Required coverage 75%.",
    missing_data: [],
  },
  analyzer: {
    analysis_id: "a1",
    status: "succeeded",
    score: 70,
    is_stale: true,
    created_at: "2026-11-25T10:00:00",
  },
  disclaimer: "Deterministic keyword and evidence matching. It is not a prediction.",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function stubFetch(assessment: () => Response, urls: string[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      urls.push(url);
      if (url.includes("/job-descriptions/jd1/assessment")) return assessment();
      if (/\/resumes\/r1$/.test(url)) return json(RESUME_DETAIL);
      if (url.includes("/resumes")) {
        return json({ items: [RESUME], total: 1, page: 1, page_size: 100, pages: 1 });
      }
      return json({ detail: "not found" }, 404);
    }),
  );
}

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <JobFitPanel jobDescriptionId="jd1" />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("JobFitPanel", () => {
  it("renders the transparent fit score, evidence, missing skills and stale analyzer", async () => {
    stubFetch(() => json(ASSESSMENT), []);
    renderPanel();

    expect(await screen.findByText("Job fit")).toBeInTheDocument();
    expect(await screen.findByText("62")).toBeInTheDocument();
    expect(screen.getByText("Resume match 58")).toBeInTheDocument();
    expect(screen.getAllByText("Required skills").length).toBeGreaterThan(0);
    expect(screen.getByText("“Built Python services on AWS.”")).toBeInTheDocument();
    expect(screen.getAllByText("Kubernetes").length).toBeGreaterThan(0);
    expect(screen.getByText("Missing keywords")).toBeInTheDocument();
    expect(screen.getByText("5+ years")).toBeInTheDocument();
    expect(screen.getByText(/posting text changed/)).toBeInTheDocument();
    expect(screen.getByText(/weight 55%/)).toBeInTheDocument();
  });

  it("recalculates when another resume version is selected", async () => {
    const urls: string[] = [];
    stubFetch(() => json(ASSESSMENT), urls);
    renderPanel();

    const select = await screen.findByLabelText("Resume version for fit analysis");
    expect(select).toHaveValue("v2");
    await userEvent.selectOptions(select, "v1");

    await waitFor(() =>
      expect(urls.some((url) => url.includes("resume_version_id=v1"))).toBe(true),
    );
  });

  it("uses the application's linked resume version when provided", async () => {
    const urls: string[] = [];
    stubFetch(() => json(ASSESSMENT), urls);
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <JobFitPanel jobDescriptionId="jd1" initialResumeVersionId="v1" />
      </QueryClientProvider>,
    );

    const select = await screen.findByLabelText("Resume version for fit analysis");
    expect(select).toHaveValue("v1");
    await waitFor(() =>
      expect(urls.some((url) => url.includes("resume_version_id=v1"))).toBe(true),
    );
  });

  it("shows the empty state when no resume exists", async () => {
    const urls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        urls.push(url);
        if (url.includes("/resumes")) {
          return json({ items: [], total: 0, page: 1, page_size: 100, pages: 0 });
        }
        return json({ detail: "not found" }, 404);
      }),
    );
    renderPanel();

    expect(await screen.findByText("Add a resume")).toBeInTheDocument();
    expect(urls.some((url) => url.includes("/assessment"))).toBe(false);
  });

  it("shows an error when the assessment fails", async () => {
    stubFetch(() => json({ detail: "boom" }, 500), []);
    renderPanel();
    expect(await screen.findByText("Fit analysis could not be calculated.")).toBeInTheDocument();
  });
});
