"""Analytics assembly.

Definitions (also surfaced in the UI):
- response rate: applications with any response / applications submitted
- interview conversion: applications reaching an interview / applications submitted
- offer conversion: offers / applications reaching an interview
- follow-up performance: follow-ups completed on or before their due date / follow-ups due
- every ratio is null when its denominator is zero
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.core.security import utcnow
from app.db.enums import ApplicationStatus, InterviewOutcome
from app.db.models import Owner
from app.repositories import analysis as analysis_repo
from app.repositories import analytics as repo
from app.repositories import dashboard as dashboard_repo
from app.schemas.analysis import ResumeScore
from app.schemas.analytics import (
    AnalysisHistoryPoint,
    AnalyticsRange,
    AnalyticsRangePreset,
    AnalyticsResponse,
    ApplicationAnalytics,
    ApplicationPerformance,
    CareerAnalyticsResponse,
    CareerOverview,
    ConversionAnalytics,
    FollowUpAnalytics,
    FollowUpPerformance,
    InterviewAnalytics,
    InterviewOutcomeCount,
    InterviewSuccess,
    InterviewVolume,
    KpiMetric,
    MonthlyPoint,
    SourceCount,
    StatusShare,
    TrendBucket,
    WeeklyMinutes,
    WeeklyPoint,
    WeeklyTargetPerformance,
    WeeklyTargetPoint,
)
from app.schemas.dashboard import CompanyCount, ConversionMetric, StatusCount

WEEKS = 12


def build(db: Session, owner_id: str) -> AnalyticsResponse:
    today = date.today()
    status_counts = dashboard_repo.status_counts(db, owner_id)
    total, active, _ = dashboard_repo.totals(db, owner_id)
    conversions = dashboard_repo.conversions(db, owner_id)
    first_monday = _week_start(today) - timedelta(weeks=WEEKS - 1)
    daily = dashboard_repo.daily_applications(db, owner_id, since=first_monday)
    monthly_since = _month_start(_add_months(today, -5))
    daily_for_months = dashboard_repo.daily_applications(db, owner_id, since=monthly_since)
    performance = repo.follow_up_performance(db, owner_id, today=today)
    resume_scores = analysis_repo.resume_scores(db, owner_id)
    average_days = dashboard_repo.average_days_to_response(db, owner_id)

    return AnalyticsResponse(
        generated_at=utcnow(),
        total_applications=total,
        active_applications=active,
        submitted=repo.submitted(db, owner_id),
        by_status=[
            StatusCount(status=status, count=status_counts.get(str(status), 0))
            for status in ApplicationStatus
        ],
        by_company=[
            CompanyCount(company_id=cid, company_name=name, count=count)
            for cid, name, count in dashboard_repo.company_counts(db, owner_id, limit=8)
        ],
        by_source=[SourceCount(**row) for row in repo.by_source(db, owner_id)],
        response=_metric(
            conversions["responded"], conversions["submitted"], "applications answered"
        ),
        interview_conversion=_metric(
            conversions["interviewed"],
            conversions["submitted"],
            "applications reaching an interview",
        ),
        offer_conversion=_metric(
            conversions["offered"],
            conversions["interviewed"],
            "interviews producing an offer",
        ),
        applications_weekly=_weekly(daily, first_monday, WEEKS),
        applications_monthly=_monthly(daily_for_months, monthly_since, 6),
        average_days_to_response=round(average_days, 1) if average_days is not None else None,
        follow_up_performance=_follow_ups(performance),
        tasks_completed_weekly=_weeks_of_counts(
            db,
            owner_id,
            first_monday=first_monday,
        ),
        time_logged_weekly=_weeks_of_minutes(
            db,
            owner_id,
            first_monday=first_monday,
            now=utcnow(),
        ),
        analysis_history=[
            AnalysisHistoryPoint(**row) for row in repo.analysis_history(db, owner_id)
        ],
        resume_alignment=[ResumeScore(**row) for row in resume_scores],
        average_alignment=repo.average_alignment(db, owner_id),
    )


def _metric(numerator: int, denominator: int, label: str) -> ConversionMetric:
    rate = round(numerator / denominator, 4) if denominator else None
    return ConversionMetric(numerator=numerator, denominator=denominator, rate=rate, label=label)


def _follow_ups(data: dict[str, int]) -> FollowUpPerformance:
    denominator = data["total_due"]
    numerator = data["completed_on_time"]
    return FollowUpPerformance(
        **data,
        rate=round(numerator / denominator, 4) if denominator else None,
        label="follow-ups completed on time",
    )


def _week_start(value: date) -> date:
    return value - timedelta(days=value.weekday())


def _weeks_of_counts(db: Session, owner_id: str, *, first_monday: date) -> list[WeeklyPoint]:
    counts = dict(repo.tasks_completed(db, owner_id, since=first_monday))
    points: list[WeeklyPoint] = []
    for index in range(WEEKS):
        start = first_monday + timedelta(weeks=index)
        end = start + timedelta(days=6)
        points.append(
            WeeklyPoint(
                week=start, count=sum(value for day, value in counts.items() if start <= day <= end)
            )
        )
    return points


def _weeks_of_minutes(
    db: Session, owner_id: str, *, first_monday: date, now: datetime
) -> list[WeeklyMinutes]:
    entries = repo.time_entries_since(
        db, owner_id, since=datetime.combine(first_monday, datetime.min.time())
    )
    totals = {index: 0.0 for index in range(WEEKS)}
    for started_at, ended_at in entries:
        index = (started_at.date() - first_monday).days // 7
        if index < 0 or index >= WEEKS:
            continue
        finish = ended_at or now
        if finish <= started_at:
            continue
        totals[index] += (finish - started_at).total_seconds() / 60

    return [
        WeeklyMinutes(
            week=first_monday + timedelta(weeks=index),
            minutes=round(totals[index]),
        )
        for index in range(WEEKS)
    ]


def _weekly(daily: list[tuple[date, int]], first_monday: date, weeks: int) -> list[WeeklyPoint]:
    counts = dict(daily)
    points: list[WeeklyPoint] = []
    for index in range(weeks):
        start = first_monday + timedelta(weeks=index)
        end = start + timedelta(days=6)
        points.append(
            WeeklyPoint(
                week=start, count=sum(value for day, value in counts.items() if start <= day <= end)
            )
        )
    return points


def _monthly(daily: list[tuple[date, int]], first_month: date, months: int) -> list[MonthlyPoint]:
    counts = dict(daily)
    points: list[MonthlyPoint] = []
    for index in range(months):
        start = _add_months(first_month, index)
        end = _add_months(start, 1)
        points.append(
            MonthlyPoint(
                month=start,
                count=sum(value for day, value in counts.items() if start <= day < end),
            )
        )
    return points


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, 1)


# --- M4 career analytics ---------------------------------------------------


def build_career(
    db: Session,
    owner: Owner,
    preset: AnalyticsRangePreset,
    date_from: date | None,
    date_to: date | None,
) -> CareerAnalyticsResponse:
    today = date.today()
    start, end, previous_start, previous_end = _resolve_range(
        preset, date_from, date_to, today
    )
    earliest = repo.earliest_submitted_on(db, owner.id)
    effective_start = start if start is not None else (earliest or today)

    cohort = repo.cohort_performance(db, owner.id, start=start, end=end)
    status_counts = repo.cohort_status_counts(db, owner.id, start=start, end=end)
    daily = repo.submitted_daily(db, owner.id, start=start, end=end)
    granularity = _granularity(effective_start, end)

    volume = repo.interview_volume(db, owner.id, start=effective_start, end=end)
    outcomes = repo.interview_outcome_counts(db, owner.id, start=effective_start, end=end)
    outcome_counts = {str(outcome): outcomes.get(str(outcome), 0) for outcome in InterviewOutcome}
    passed = outcome_counts[str(InterviewOutcome.PASSED)]
    rejected = outcome_counts[str(InterviewOutcome.FAILED)]
    final_decisions = passed + rejected

    follow = repo.follow_up_snapshot(db, owner.id, today=today)
    follow_total = (
        follow["completed"]
        + follow["cancelled"]
        + follow["overdue"]
        + follow["due_today"]
        + follow["upcoming"]
    )

    overdue_end = min(end, today)
    overdue_daily = repo.follow_up_overdue_daily(
        db, owner.id, start=effective_start, end=overdue_end, today=today
    )

    target = owner.weekly_application_target or 15
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    week_daily = repo.submitted_daily(db, owner.id, start=week_start, end=today)
    week_actual = sum(count for _, count in week_daily)

    previous = _previous_metrics(db, owner.id, previous_start, previous_end)

    return CareerAnalyticsResponse(
        generated_at=utcnow(),
        range=AnalyticsRange(
            preset=preset,
            start=start,
            end=end,
            previous_start=previous_start,
            previous_end=previous_end,
        ),
        overview=CareerOverview(
            submitted=_kpi(cohort["cohort_size"], previous, "submitted"),
            interviews_scheduled=_kpi(volume["total"], previous, "interviews"),
            interviews_completed=_kpi(volume["completed"], previous, "completed"),
            offers=_kpi(cohort["with_offers"], previous, "offers"),
        ),
        applications=ApplicationAnalytics(
            cohort_size=cohort["cohort_size"],
            archived_count=repo.archived_count(db, owner.id),
            by_status=[
                StatusShare(
                    status=status,
                    count=status_counts.get(str(status), 0),
                    share=(
                        round(status_counts.get(str(status), 0) / cohort["cohort_size"], 4)
                        if cohort["cohort_size"]
                        else None
                    ),
                )
                for status in ApplicationStatus
            ],
            trend_granularity=granularity,
            submission_trend=_buckets(daily, effective_start, end, granularity),
            monthly=_buckets(daily, effective_start, end, "month"),
            performance=ApplicationPerformance(
                with_interviews=cohort["with_interviews"],
                without_interviews=cohort["cohort_size"] - cohort["with_interviews"],
                with_offers=cohort["with_offers"],
                rejected=cohort["rejected"],
                awaiting_response=cohort["awaiting_response"],
            ),
        ),
        conversion=_conversion(cohort, previous),
        interviews=InterviewAnalytics(
            volume=InterviewVolume(
                total=volume["total"],
                upcoming=repo.interviews_upcoming(db, owner.id, now=utcnow()),
                completed=volume["completed"],
                cancelled=volume["cancelled"],
                pending=volume["pending"],
            ),
            outcomes=[
                InterviewOutcomeCount(outcome=outcome, count=outcome_counts[str(outcome)])
                for outcome in InterviewOutcome
            ],
            success=InterviewSuccess(
                passed=passed,
                rejected=rejected,
                rate=round(passed / final_decisions, 4) if final_decisions else None,
                label="passed interviews ÷ interviews with a final decision",
            ),
            trend_granularity=granularity,
            trend=_buckets(
                repo.interview_daily(db, owner.id, start=effective_start, end=end),
                effective_start,
                end,
                granularity,
            ),
        ),
        follow_ups=FollowUpAnalytics(
            total=follow_total,
            completed=follow["completed"],
            cancelled=follow["cancelled"],
            overdue=follow["overdue"],
            due_today=follow["due_today"],
            upcoming=follow["upcoming"],
            completion_rate=(
                round(follow["completed"] / follow_total, 4) if follow_total else None
            ),
            label="completed follow-ups ÷ all recorded follow-ups",
            overdue_trend=(
                _buckets(overdue_daily, effective_start, overdue_end, granularity)
                if overdue_daily
                else []
            ),
        ),
        weekly_target=WeeklyTargetPerformance(
            target=target,
            actual=week_actual,
            remaining=max(0, target - week_actual),
            achievement=round(week_actual / target, 4) if target else None,
            week_start=week_start,
            week_end=week_end,
            week_complete=today.weekday() == 6,
            trend=_weekly_target_trend(
                db,
                owner.id,
                start=effective_start,
                end=end,
                today=today,
                target=target,
            ),
        ),
    )


def _resolve_range(
    preset: AnalyticsRangePreset,
    date_from: date | None,
    date_to: date | None,
    today: date,
) -> tuple[date | None, date, date | None, date | None]:
    if preset is AnalyticsRangePreset.CUSTOM:
        if date_from is None or date_to is None:
            raise UnprocessableError("A custom range needs both a from and a to date.")
        if date_from > date_to:
            raise UnprocessableError("The from date must be on or before the to date.")
        if (date_to - date_from).days > 3650:
            raise UnprocessableError("A custom range cannot exceed 10 years.")
        start, end = date_from, date_to
    elif preset is AnalyticsRangePreset.ALL_TIME:
        return None, today, None, None
    elif preset is AnalyticsRangePreset.LAST_7:
        start, end = today - timedelta(days=6), today
    elif preset is AnalyticsRangePreset.LAST_30:
        start, end = today - timedelta(days=29), today
    elif preset is AnalyticsRangePreset.LAST_90:
        start, end = today - timedelta(days=89), today
    elif preset is AnalyticsRangePreset.LAST_6_MONTHS:
        start, end = _add_months(_month_start(today), -5), today
    else:  # THIS_YEAR
        start, end = date(today.year, 1, 1), today

    span = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=span - 1)
    return start, end, previous_start, previous_end


def _granularity(start: date, end: date) -> str:
    days = (end - start).days + 1
    if days <= 31:
        return "day"
    if days <= 182:
        return "week"
    return "month"


def _buckets(
    daily: list[tuple[date, int]], start: date, end: date, granularity: str
) -> list[TrendBucket]:
    counts = dict(daily)
    points: list[TrendBucket] = []
    if granularity == "day":
        day = start
        while day <= end:
            points.append(TrendBucket(start=day, count=counts.get(day, 0)))
            day += timedelta(days=1)
        return points
    if granularity == "week":
        cursor = start - timedelta(days=start.weekday())
        while cursor <= end:
            points.append(
                TrendBucket(
                    start=cursor,
                    count=_sum_between(
                        counts, max(cursor, start), min(cursor + timedelta(days=6), end)
                    ),
                )
            )
            cursor += timedelta(days=7)
        return points
    cursor = _month_start(start)
    while cursor <= end:
        following = _add_months(cursor, 1)
        points.append(
            TrendBucket(
                start=cursor,
                count=_sum_between(
                    counts, max(cursor, start), min(following - timedelta(days=1), end)
                ),
            )
        )
        cursor = following
    return points


def _sum_between(counts: dict[date, int], start: date, end: date) -> int:
    if end < start:
        return 0
    day = start
    total = 0
    while day <= end:
        total += counts.get(day, 0)
        day += timedelta(days=1)
    return total


def _kpi(value: int, previous: dict[str, int] | None, key: str) -> KpiMetric:
    prior = previous.get(key) if previous is not None else None
    return KpiMetric(
        value=value, previous=prior, delta=value - prior if prior is not None else None
    )


def _previous_metrics(
    db: Session, owner_id: str, start: date | None, end: date | None
) -> dict[str, int] | None:
    if start is None or end is None:
        return None
    performance = repo.cohort_performance(db, owner_id, start=start, end=end)
    volume = repo.interview_volume(db, owner_id, start=start, end=end)
    return {
        "submitted": performance["cohort_size"],
        "interviews": volume["total"],
        "completed": volume["completed"],
        "offers": performance["with_offers"],
        "with_interviews": performance["with_interviews"],
    }


def _conversion(
    cohort: dict[str, int], previous: dict[str, int] | None
) -> ConversionAnalytics:
    numerator = cohort["with_interviews"]
    denominator = cohort["cohort_size"]
    previous_numerator = previous.get("with_interviews") if previous is not None else None
    previous_denominator = previous.get("submitted") if previous is not None else None
    return ConversionAnalytics(
        numerator=numerator,
        denominator=denominator,
        rate=round(numerator / denominator, 4) if denominator else None,
        without_interviews=denominator - numerator,
        label="applications reaching at least one interview ÷ submitted applications",
        previous_numerator=previous_numerator,
        previous_denominator=previous_denominator,
        previous_rate=(
            round(previous_numerator / previous_denominator, 4)
            if previous_numerator is not None and previous_denominator
            else None
        ),
    )


def _weekly_target_trend(
    db: Session,
    owner_id: str,
    *,
    start: date,
    end: date,
    today: date,
    target: int,
) -> list[WeeklyTargetPoint]:
    end_day = min(end, today)
    if end_day < start:
        return []
    first = start - timedelta(days=start.weekday())
    last = end_day - timedelta(days=end_day.weekday())
    if (last - first).days // 7 + 1 > 26:
        first = last - timedelta(weeks=25)

    counts = dict(repo.submitted_daily(db, owner_id, start=start, end=end_day))
    totals: dict[int, int] = {}
    day = max(start, first)
    while day <= end_day:
        index = (day - first).days // 7
        totals[index] = totals.get(index, 0) + counts.get(day, 0)
        day += timedelta(days=1)

    current_week = today - timedelta(days=today.weekday())
    points: list[WeeklyTargetPoint] = []
    cursor = first
    while cursor <= last:
        index = (cursor - first).days // 7
        count = totals.get(index, 0)
        points.append(
            WeeklyTargetPoint(
                week=cursor,
                count=count,
                target=target,
                met=count >= target,
                is_current=cursor == current_week,
            )
        )
        cursor += timedelta(days=7)
    return points
