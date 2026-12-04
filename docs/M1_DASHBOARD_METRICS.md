# M1 — Dashboard metric definitions

This document is the contract for every number on the dashboard. If a query disagrees with this
file, the query is wrong. Written before implementation (M1, 2026-12-02).

## Calendar conventions

- All dates are **calendar dates in the server's local timezone**, via `date.today()`. This matches
  the existing application, task and follow-up code. Stored timestamps are naive UTC.
- A **week starts on Monday** and runs through Sunday (`today - timedelta(days=today.weekday())`).
- A **month starts on day 1**.
- "Today" means `applied_on == today`, not "in the last 24 hours".

## Submission definition

An application counts as **submitted** when all of these hold:

1. `applied_on IS NOT NULL`;
2. `status != 'saved'` (a saved/draft record is never a submission);
3. `archived_at IS NULL` on the application.

This applies to every submitted/received/interview/offer metric below. Withdrawn and ghosted
applications still count as submissions because they were submitted; only archiving removes a
record from dashboard metrics.

Duplicate records are not de-duplicated. Two rows are two submissions. The existing duplicate
warning at creation time is the only duplicate control, and it is advisory.

## Archived applications

Archived applications are excluded from **all** dashboard metrics except `total_applications`
and `archived_applications`, which exist to show the archive itself. That includes pipeline,
conversions, submission windows, follow-up reminders, upcoming interviews, recent activity and
upcoming activities. Restoring an application brings it back into every metric.

The application drawer still lists the follow-ups and interviews of that application; the
exclusion is a dashboard aggregation rule, not a data-access rule.

## Metric table

| Field | Definition |
|---|---|
| `total_applications` | All application rows for the owner, archived included. |
| `active_applications` | Applications with `archived_at IS NULL`. |
| `archived_applications` | `total_applications - active_applications`. |
| `by_status` | Active applications grouped by current status. One application appears once. |
| `applied_today` | Submitted applications with `applied_on == today`. |
| `applied_this_week` | Submitted applications with `applied_on >= Monday of this week`. |
| `applied_this_month` | Submitted applications with `applied_on >= first day of this month`. |
| `weekly_target` | Owner preference `weekly_application_target` (default 15). |
| `weekly_target_progress` | `applied_this_week / weekly_target`, rounded to 4 decimals; `0.0` when target is 0 (cannot happen: minimum 1). May exceed 1. |
| `weekly_target_remaining` | `max(0, weekly_target - applied_this_week)`. |
| `response.rate` | Submitted applications with any response status or any status-change event ÷ submitted applications. |
| `interview_conversion` | Submitted applications with **at least one interview record or** a current status of interviewing/offer/accepted ÷ submitted applications. Numerator counts applications, not interviews. A past interview keeps an application in this numerator. |
| `offer_conversion` | Submitted applications with an offer status or an offer amount ÷ applications in the interview numerator. |
| `interviews_scheduled` | Interview **records** with `outcome == pending` and `scheduled_at >= now` on non-archived applications. Two interviews for one application count twice. |
| `interviews_upcoming_applications` | Distinct applications behind those records. This is the number to compare with the pipeline. |
| `follow_ups.due_today` | Pending follow-ups with `due_on == today` on non-archived applications. |
| `follow_ups.overdue` | Pending follow-ups with `due_on < today`. |
| `follow_ups.upcoming` | Pending follow-ups with `due_on > today`. |
| `follow_ups.completed` | Follow-ups with status `done` (all time), non-archived applications. |
| `tasks.due_today` | Open tasks (`status != done`) with `due_on == today`. |
| `tasks.overdue` | Open tasks with `due_on < today`. |
| `tasks.pending` | Open tasks, any due date. |
| `tasks.completed_this_week` | Done tasks whose `completed_at` falls on or after Monday. |

## Known consistency question (answered, not forced)

The old dashboard could show `interviews_scheduled = 0` next to "1 application interviewing", and
the pipeline could show 1 interviewing while conversion showed 2 applications reaching an
interview. Both are correct under different definitions:

- `interviews_scheduled` counts future pending interview **records**.
- The pipeline "interviewing" row counts applications whose **current status** is interviewing.
- Interview conversion counts applications with **ever** having an interview record or a status at
  or beyond interviewing.

The labels now say which is which, and tests pin the three definitions independently. The numbers
are not forced to match.

## Upcoming activities

A merged, urgent-first list of:

- pending follow-ups (`due_on`), including overdue;
- pending interviews with `scheduled_at >= now`;
- open tasks with `due_on` set, including overdue.

Sorted ascending by due date/time (most overdue first), capped at 12. Each item states its kind,
so a follow-up is never mistaken for a task. Tasks are owner-level: a task linked to an archived
application is still listed, because archiving an application does not delete the owner's tasks.

## Recent activity

`application_event` rows plus derived events from existing records:

- `interview_scheduled` from an interview's `created_at`;
- `follow_up_scheduled` from a pending/skipped follow-up's `created_at`;
- `follow_up_completed` from a done follow-up's `done_at`.

Merged, newest first, capped at 10. No new event table and no event sourcing: the source rows
already exist.

## Follow-up lifecycle

The `follow_up` table is authoritative. `application.follow_up_on` is a legacy display field and
is **not** used by any dashboard metric.

- Stored status: `pending`, `done`, `skipped`.
- Derived state (`FollowUpView.state`):
  - `done` → **completed**
  - `skipped` → **cancelled**
  - `pending` and `due_on < today` → **overdue**
  - `pending` and `due_on == today` → **due_today**
  - `pending` and `due_on > today` → **upcoming**
- Completed and cancelled follow-ups never appear in due/overdue/upcoming counts.
- Application status is independent: an application can stay `applied` while a follow-up is
  overdue.

## Assessments

There is no assessment model in the schema, so no assessment metric is produced. Nothing is
inferred from application status.

## Implementation status (2026-12-02)

- Adds `owner.weekly_application_target` (default 15, 1–200), editable in Settings.
- Adds `applied_today`, `interviews_upcoming_applications`, `upcoming_activities` and the
  weekly target fields to `GET /api/v1/dashboard`.
- Adds derived `state` to every follow-up view; no schema change on `follow_up`.
- Quick actions deep-link into the existing forms: `/applications?new=1`,
  `/job-descriptions?new=1`, `/interviews?new=1`; tasks and follow-ups reuse the existing pages
  and drawer.
- Deliberately excluded (no backing model or column): pending assessments and a recruiter
  contact field. The follow-up template is generated on the client from application data only.
- Automated coverage: `backend/tests/test_dashboard_m1.py` and
  `frontend/src/pages/DashboardPage.test.tsx`, `frontend/src/lib/queries.test.tsx`.

