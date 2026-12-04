import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AnalyticsPage } from "@/pages/AnalyticsPage";
import type { Analytics, CareerAnalytics } from "@/lib/types";

const BASE_ANALYTICS: Analytics = {
  generated_at: "2026-12-03T10:00:00",
  total_applications: 0,
  active_applications: 0,
  submitted: 0,
  by_status: [],
  by_company: [],
  by_source: [],
  response: { numerator: 0, denominator: 0, rate: null, label: "applications answered" },
  interview_conversion: {
    numerator: 0,
    denominator: 0,
    rate: null,
    label: "applications reaching an interview",
  },
  offer_conversion: {
    numerator: 0,
    denominator: 0,
    rate: null,
    label: "interviews producing an offer",
  },
  applications_weekly: [],
  applications_monthly: [],
  average_days_to_response: null,
  follow_up_performance: {
    total_due: 0,
    completed_on_time: 0,
    completed: 0,
    skipped: 0,
    pending: 0,
    pending_overdue: 0,
    rate: null,
    label: "follow-ups completed on time",
  },
  tasks_completed_weekly: [],
  time_logged_weekly: [],
  analysis_history: [],
  resume_alignment: [],
  average_alignment: null,
};

const BASE_CAREER: CareerAnalytics = {
  generated_at: "2026-12-03T10:00:00",
  range: {
    preset: "30d",
    start: "2026-11-04",
    end: "2026-12-03",
    previous_start: "2026-10-05",
    previous_end: "2026-11-03",
  },
  overview: {
    submitted: { value: 2, previous: 1, delta: 1 },
    interviews_scheduled: { value: 4, previous: 2, delta: 2 },
    interviews_completed: { value: 2, previous: 1, delta: 1 },
    offers: { value: 1, previous: 0, delta: 1 },
  },
  applications: {
    cohort_size: 2,
    archived_count: 1,
    by_status: [
      { status: "saved", count: 0, share: 0 },
      { status: "applied", count: 1, share: 0.5 },
      { status: "screening", count: 0, share: 0 },
      { status: "interviewing", count: 1, share: 0.5 },
      { status: "offer", count: 0, share: 0 },
      { status: "accepted", count: 0, share: 0 },
      { status: "rejected", count: 0, share: 0 },
      { status: "withdrawn", count: 0, share: 0 },
      { status: "ghosted", count: 0, share: 0 },
    ],
    trend_granularity: "week",
    submission_trend: [{ start: "2026-11-30", count: 2 }],
    monthly: [
      { start: "2026-11-01", count: 1 },
      { start: "2026-12-01", count: 1 },
    ],
    performance: {
      with_interviews: 1,
      without_interviews: 1,
      with_offers: 1,
      rejected: 0,
      awaiting_response: 1,
    },
  },
  conversion: {
    numerator: 1,
    denominator: 2,
    rate: 0.5,
    without_interviews: 1,
    label: "applications reaching at least one interview ÷ submitted applications",
    previous_numerator: 1,
    previous_denominator: 1,
    previous_rate: 1,
  },
  interviews: {
    volume: { total: 4, upcoming: 1, completed: 2, cancelled: 1, pending: 1 },
    outcomes: [
      { outcome: "pending", count: 1 },
      { outcome: "completed", count: 1 },
      { outcome: "passed", count: 1 },
      { outcome: "failed", count: 1 },
      { outcome: "on_hold", count: 0 },
      { outcome: "cancelled", count: 1 },
      { outcome: "no_show", count: 0 },
    ],
    success: {
      passed: 1,
      rejected: 1,
      rate: 0.5,
      label: "passed interviews ÷ interviews with a final decision",
    },
    trend_granularity: "week",
    trend: [{ start: "2026-11-30", count: 4 }],
  },
  follow_ups: {
    total: 5,
    completed: 2,
    cancelled: 1,
    overdue: 1,
    due_today: 0,
    upcoming: 1,
    completion_rate: 0.4,
    label: "completed follow-ups ÷ all recorded follow-ups",
    overdue_trend: [{ start: "2026-11-30", count: 1 }],
  },
  weekly_target: {
    target: 10,
    actual: 6,
    remaining: 4,
    achievement: 0.6,
    week_start: "2026-11-30",
    week_end: "2026-12-06",
    week_complete: false,
    trend: [
      { week: "2026-11-23", count: 3, target: 10, met: false, is_current: false },
      { week: "2026-11-30", count: 6, target: 10, met: false, is_current: true },
    ],
  },
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function stubFetch(career: CareerAnalytics | (() => Response | Promise<Response>)) {
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/analytics/career")) {
      return typeof career === "function" ? career() : json(career);
    }
    if (url.endsWith("/analytics")) return json(BASE_ANALYTICS);
    return json({ detail: "not found" }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AnalyticsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AnalyticsPage career analytics", () => {
  it("renders KPIs, sections, formulas and chart bars", async () => {
    stubFetch(BASE_CAREER);
    renderPage();

    expect(await screen.findByText("Applications submitted")).toBeInTheDocument();
    expect(screen.getByText("6 / 10")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 submitted applications · 100% previous")).toBeInTheDocument();
    expect(screen.getByText("Current week in progress · 60% · 4 remaining")).toBeInTheDocument();
    expect(screen.getByText("1 archived application is excluded from this cohort and shown separately.")).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Applications" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Interviews" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Follow-ups" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Weekly performance" })).toBeInTheDocument();

    expect(screen.getByText("2 of 5 follow-ups completed.")).toBeInTheDocument();
    expect(screen.getByText("1 passed of 2 interviews with a final decision.")).toBeInTheDocument();

    const bars = screen.getAllByRole("img");
    expect(
      bars.some((bar) => bar.getAttribute("aria-label")?.includes("applications")),
    ).toBe(true);
    expect(
      bars.some((bar) => bar.getAttribute("aria-label")?.includes("interviews")),
    ).toBe(true);
  });

  it("refetches when the date range changes", async () => {
    const mock = stubFetch(() => json(BASE_CAREER));
    renderPage();

    await screen.findByText("Applications submitted");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "7 days" }));

    await waitFor(() =>
      expect(
        mock.mock.calls.some(([input]) => String(input).includes("range=7d")),
      ).toBe(true),
    );
  });

  it("shows insufficient-data and empty states without inventing rates", async () => {
    const empty: CareerAnalytics = {
      ...BASE_CAREER,
      overview: {
        submitted: { value: 0, previous: 0, delta: 0 },
        interviews_scheduled: { value: 0, previous: 0, delta: 0 },
        interviews_completed: { value: 0, previous: 0, delta: 0 },
        offers: { value: 0, previous: 0, delta: 0 },
      },
      applications: {
        ...BASE_CAREER.applications,
        cohort_size: 0,
        archived_count: 0,
        by_status: BASE_CAREER.applications.by_status.map((row) => ({
          ...row,
          count: 0,
          share: null,
        })),
        submission_trend: [],
        monthly: [],
        performance: {
          with_interviews: 0,
          without_interviews: 0,
          with_offers: 0,
          rejected: 0,
          awaiting_response: 0,
        },
      },
      conversion: {
        ...BASE_CAREER.conversion,
        numerator: 0,
        denominator: 0,
        rate: null,
        without_interviews: 0,
        previous_numerator: null,
        previous_denominator: null,
        previous_rate: null,
      },
      interviews: {
        ...BASE_CAREER.interviews,
        volume: { total: 0, upcoming: 0, completed: 0, cancelled: 0, pending: 0 },
        outcomes: BASE_CAREER.interviews.outcomes.map((row) => ({ ...row, count: 0 })),
        success: { passed: 0, rejected: 0, rate: null, label: "passed ÷ final decision" },
        trend: [],
      },
      follow_ups: {
        ...BASE_CAREER.follow_ups,
        total: 0,
        completed: 0,
        cancelled: 0,
        overdue: 0,
        due_today: 0,
        upcoming: 0,
        completion_rate: null,
        overdue_trend: [],
      },
      weekly_target: {
        ...BASE_CAREER.weekly_target,
        actual: 0,
        remaining: 10,
        achievement: 0,
        trend: [],
      },
    };
    stubFetch(empty);
    renderPage();

    expect(await screen.findByText("No follow-ups recorded yet.")).toBeInTheDocument();
    expect(screen.getAllByText("No submitted applications in this range").length).toBeGreaterThan(0);
    expect(screen.getAllByText("No applications submitted in this range").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Not enough data").length).toBeGreaterThan(0);
  });

  it("shows the loading state, then an error state with retry", async () => {
    let resolveCareer: (response: Response) => void = () => {};
    const pending = new Promise<Response>((resolve) => {
      resolveCareer = resolve;
    });
    stubFetch((() => pending) as () => Promise<Response>);
    renderPage();

    expect(await screen.findByText("Computing career analytics…")).toBeInTheDocument();
    resolveCareer(json(BASE_CAREER, 500));
    expect(await screen.findByText("Career analytics could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
