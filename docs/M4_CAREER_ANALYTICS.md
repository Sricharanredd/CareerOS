# M4 — Career analytics metric definitions

This file is the contract for every number on the career analytics dashboard. If a query disagrees
with this file, the query is wrong. Implemented 2026-12-03 against the existing MySQL schema; no
migration and no new table were needed.

## Scope

- Single-owner analytics. Every query is filtered by `owner_id`.
- All values come from stored rows through SQLAlchemy aggregates. No AI, no estimates, no external
  analytics service and no client-side derived totals.
- The modern dashboard is exposed at `GET /api/v1/analytics/career`; the pre-M4
  `GET /api/v1/analytics` response is unchanged for backward compatibility.

## Calendar conventions

- Calendar dates use the server's local date (`date.today()`), matching M1/M2/M3.
- Stored timestamps are naive UTC; "now" for upcoming work is `utcnow()`.
- A week starts on Monday and ends on Sunday (`today - timedelta(days=today.weekday())`).
- A month starts on day 1.
- A day range is inclusive at both ends for date fields.
- An interview range covers `scheduled_at >= start 00:00` and `< (end + 1 day) 00:00`.

## Date range

`GET /api/v1/analytics/career?range=<preset>&from=<date>&to=<date>`

| Preset | Window |
| --- | --- |
| `7d` | Today and the previous 6 days |
| `30d` | Today and the previous 29 days (default) |
| `90d` | Today and the previous 89 days |
| `6m` | Start of the month 5 months ago through today |
| `year` | 1 January of the current year through today |
| `all` | No start bound through today; no previous period |
| `custom` | Requires both `from` and `to`; `from` must be on or before `to`; span at most 10 years |

`previous_start` / `previous_end` describe the equally long window immediately before the selected
range. Comparisons are suppressed (`null`) for all-time ranges. A custom range that is missing a
boundary, reversed, or longer than 10 years returns HTTP 422 with the standard error envelope.

## Shared submission definition

An application counts as **submitted** when all of these hold:

1. `applied_on IS NOT NULL`;
2. `status != 'saved'`;
3. `archived_at IS NULL`.

This is the M1 dashboard predicate reused by every application/interview cohort metric. Archived
applications are excluded from cohorts, conversion, status shares, performance counts, interviews
and follow-ups, and are reported separately as `applications.archived_count` (all time, not
range-filtered). Withdrawn and ghosted applications remain submissions because they were submitted.

## Overview KPIs

| KPI | Value | Previous period |
| --- | --- | --- |
| Applications submitted | Submitted applications with `applied_on` inside the range | Same definition in the previous window |
| Interviews scheduled | Interviews scheduled inside the range | Same definition in the previous window |
| Interviews completed | Scheduled interviews whose outcome is `completed`, `passed`, `failed` or `on_hold` | Same definition in the previous window |
| Offers | Submitted applications in the cohort whose status is `offer`/`accepted` **or** whose `offer_amount` is set | Same definition in the previous window |

`delta` is `value - previous`; it is `null` when there is no previous period. A delta of zero is
real and is labelled as "same as the previous period". No growth is invented when the previous
window is unavailable.

## Applications

- **Cohort**: submitted applications whose `applied_on` falls inside the selected range.
- **Pipeline by status**: current status counts for that cohort. `share = status count / cohort
  size`, or `null` when the cohort is empty. `saved` is always zero because saved records are not
  submissions.
- **Submission trend**: counts by `applied_on`. Granularity is daily for ranges up to 31 days,
  weekly up to 182 days, monthly beyond that. Empty buckets are returned with `count = 0`; the
  query never fills missing days with estimates.
- **Monthly counts**: calendar-month buckets over the same range; the current month is partial.
- **Performance counts** (independent, may overlap):
  - `with_interviews`: cohort applications with at least one interview row (`EXISTS`).
  - `without_interviews`: cohort size minus `with_interviews`. This is **not** a rejection count.
  - `with_offers`: cohort applications with offer/accepted status or a stored offer amount.
  - `rejected`: cohort applications currently in `rejected`.
  - `awaiting_response`: cohort applications not in a response status, not withdrawn/ghosted,
    without a status-change event and without any interview. No status is inferred from another.
- **Archived**: excluded from every cohort metric and shown separately.

## Application-to-interview conversion

- Numerator: distinct submitted cohort applications with at least one interview row.
- Denominator: distinct submitted cohort applications.
- Rate: `numerator / denominator`; `null` when the denominator is zero.
- `without_interviews` is reported alongside the rate.
- Cohort membership is by **application submission date**, not interview date. An application that
  was submitted in the range counts even if its interview happened later. Multiple interviews on
  one application count once in the numerator.
- Previous numerator, denominator and rate use the same previous window; each is `null` when the
  previous window has no submissions.

## Interviews

- **Volume**: interviews joined to non-archived applications and scheduled inside the range.
  - `total`: all interviews in the range.
  - `completed`: outcome `completed`, `passed`, `failed` or `on_hold` (the interview took place).
  - `cancelled`: outcome `cancelled`.
  - `pending`: outcome `pending`.
  - `no_show` is not folded into another bucket; `total` may therefore exceed the sum of the
    displayed buckets.
  - `upcoming`: all pending interviews scheduled at or after now, **across all time**, not only the
    selected range. It is a current work snapshot, so it can be larger than `total`.
- **Outcome distribution**: one row per `InterviewOutcome`, including zero counts.
- **Success rate**: `passed / (passed + rejected)` where rejected is `failed`; `null`, labelled as
  insufficient data, when there are no final decisions. Pending, completed-without-decision,
  cancelled, on-hold and no-show interviews never enter the denominator.
- **Trend**: interviews by `scheduled_at`, with the same day/week/month granularity rule as
  applications. Empty buckets are zero.

## Follow-ups

Follow-ups are a **current-state snapshot**, not a range-filtered cohort. This keeps upcoming work
visible when a short range is selected.

- Scope: follow-ups joined to non-archived applications owned by the user.
- Mutually exclusive buckets:
  - `completed`: status `done`;
  - `cancelled`: status `skipped`;
  - `overdue`: status `pending` and `due_on < today`;
  - `due_today`: status `pending` and `due_on == today`;
  - `upcoming`: status `pending` and `due_on > today`.
- `total` is the sum of those five buckets, so every follow-up is in exactly one bucket.
- **Completion rate**: `completed / (completed + cancelled + overdue + due_today + upcoming)`;
  `null` when total is zero. Future follow-ups are never counted as overdue.
- **Overdue backlog trend**: pending follow-ups whose `due_on` was before today, grouped by due
  date and restricted to the selected range ending no later than today.

## Weekly target

- Target: `owner.weekly_application_target` (default 15 when unset).
- Actual: submitted applications whose `applied_on` is between the current Monday and today.
- `remaining = max(0, target - actual)`; `achievement = actual / target`, or `null` if target is
  zero.
- `week_complete` is true only after Sunday ends. While the current week is incomplete, the UI
  labels it as in progress and the trend distinguishes it from finished weeks.
- Weekly trend: Monday-started buckets over the selected range, capped at 26 weeks, each with the
  target, whether it was met, and whether it is the current week. The current partial week is
  included and marked, not silently compared as if complete.

## Null versus zero

- A count of zero is real data and is rendered as `0`.
- A rate is `null` when its denominator is zero. The UI renders "Not enough data" and never shows
  `0%` for an undefined ratio.
- Empty trend buckets are explicit zeros, not gaps.
- An all-time range has no previous period, so delta and previous values are `null`.

## Exclusions and limitations

- Only stored rows are counted; deleted rows, external boards and email inboxes are not observed.
- Archived applications remove their interviews and follow-ups from career analytics.
- Interview success observes recorded outcomes. An interview left `pending` after it happened is
  not counted as completed.
- `awaiting_response` uses the absence of a recorded response/status-change event and the absence
  of an interview; it is not a prediction.
- Offers can be detected from status or a recorded `offer_amount`; either is treated as evidence.
- Follow-up completion is a snapshot, so a long-past range can still show current upcoming work.
- Weekly target achievement during the current week is naturally incomplete.
- Timezone boundaries follow the server's local date, matching M1.

## Backend implementation

- Schema: `backend/app/schemas/analytics.py` (`CareerAnalyticsResponse` and related models).
- Aggregates: `backend/app/repositories/analytics.py` (`_submitted_between`, `cohort_performance`,
  `submitted_daily`, `interview_volume`, `follow_up_snapshot`, …).
- Assembly and range validation: `backend/app/services/analytics.py` (`build_career`,
  `_resolve_range`).
- Endpoint: `backend/app/api/v1/analytics.py` (`GET /analytics/career`).
- No new index or migration: existing owner/date and interview/follow-up indexes cover the queries.

## Verification labels

- Implemented: backend endpoint, aggregates, range validation, frontend sections and date filter.
- Locally tested: backend pytest and frontend Vitest.
- Mock-verified: frontend fetch stubs.
- Browser-verified: not performed.
- Production-verified: not performed.
