import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { DashboardPage } from "@/pages/DashboardPage";
import type { Dashboard } from "@/lib/types";

vi.mock("@/auth/AuthProvider", () => ({
  useAuth: () => ({
    owner: { full_name: "Ada Lovelace", email: "ada@example.com" },
  }),
}));

const BASE_DASHBOARD: Dashboard = {
  total_applications: 8,
  active_applications: 6,
  archived_applications: 2,
  by_status: [{ status: "applied", count: 6 }],
  by_company: [],
  offers: 1,
  rejections: 1,
  interviews_scheduled: 2,
  interviews_upcoming_applications: 1,
  response: { rate: 0.5, numerator: 3, denominator: 6, label: "applications answered" },
  interview_conversion: {
    rate: 0.5,
    numerator: 3,
    denominator: 6,
    label: "applications with at least one interview",
  },
  offer_conversion: { rate: 0.33, numerator: 1, denominator: 3, label: "interviews producing an offer" },
  follow_ups: { due_today: 1, overdue: 2, upcoming: 3, completed: 4 },
  tasks: { pending: 3, overdue: 1, due_today: 1, completed_this_week: 2 },
  upcoming_interviews: [],
  upcoming_activities: [
    {
      kind: "follow_up",
      id: "f1",
      application_id: "a1",
      application_title: "Backend role",
      company_name: "Acme",
      title: "Follow up",
      due_on: "2026-12-01",
      due_at: null,
      status: "overdue",
      is_overdue: true,
    },
    {
      kind: "interview",
      id: "i1",
      application_id: "a1",
      application_title: "Backend role",
      company_name: "Acme",
      title: "Round 1 interview",
      due_on: null,
      due_at: "2026-12-05T10:00:00",
      status: "scheduled",
      is_overdue: false,
    },
  ],
  recent_activity: [],
  applications_trend: [{ bucket: "2026-12-01", count: 2 }],
  average_days_to_response: 3.5,
  applied_today: 1,
  applied_this_week: 6,
  applied_this_month: 7,
  weekly_target: 12,
  weekly_target_progress: 0.5,
  weekly_target_remaining: 6,
};

function stubFetch(handler: (url: string) => Response | Promise<Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => handler(String(input))),
  );
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderDashboard() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter>
          <DashboardPage />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("DashboardPage", () => {
  it("renders today's KPIs, weekly target progress and quick actions", async () => {
    stubFetch((url) => {
      if (url.endsWith("/dashboard")) return json(BASE_DASHBOARD);
      return json({ detail: "not found" }, 404);
    });

    renderDashboard();

    expect(await screen.findByText("Today's job search")).toBeInTheDocument();
    expect(screen.getByText("Weekly target: 6 / 12")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByText(/6 applications remaining/)).toBeInTheDocument();

    expect(screen.getByRole("link", { name: /add application/i })).toHaveAttribute(
      "href",
      "/applications?new=1",
    );
    expect(screen.getByRole("link", { name: /schedule interview/i })).toHaveAttribute(
      "href",
      "/interviews?new=1",
    );

    // The KPI hint states the record/application distinction instead of implying equality.
    expect(screen.getByText("1 application with an upcoming interview")).toBeInTheDocument();
  });

  it("shows onboarding and empty activity states without any applications", async () => {
    stubFetch((url) => {
      if (url.endsWith("/dashboard")) {
        return json({
          ...BASE_DASHBOARD,
          total_applications: 0,
          active_applications: 0,
          archived_applications: 0,
          by_status: [],
          upcoming_activities: [],
          applied_today: 0,
          applied_this_week: 0,
          applied_this_month: 0,
          weekly_target_progress: 0,
          weekly_target_remaining: 12,
        });
      }
      return json({ detail: "not found" }, 404);
    });

    renderDashboard();

    expect(
      await screen.findByRole("heading", { name: /set up the workspace around your search/i }),
    ).toBeInTheDocument();
    expect(screen.getByText("Nothing due")).toBeInTheDocument();
    expect(screen.getByText("No activity yet")).toBeInTheDocument();
  });

  it("shows a loading state while the dashboard request is pending", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));

    renderDashboard();

    expect(screen.getByText("Loading dashboard…")).toBeInTheDocument();
  });

  it("shows an error state with a retry action when the request fails", async () => {
    let calls = 0;
    stubFetch((url) => {
      if (!url.endsWith("/dashboard")) return json({ detail: "not found" }, 404);
      calls += 1;
      return calls === 1 ? json({ detail: "boom" }, 500) : json(BASE_DASHBOARD);
    });

    renderDashboard();

    expect(await screen.findByText("The dashboard could not be loaded.")).toBeInTheDocument();
    screen.getByRole("button", { name: /try again/i }).click();
    expect(await screen.findByText("Today's job search")).toBeInTheDocument();
  });
});
