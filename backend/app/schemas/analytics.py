from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from app.db.enums import ApplicationStatus, InterviewOutcome
from app.schemas.analysis import ResumeScore
from app.schemas.dashboard import CompanyCount, ConversionMetric, StatusCount


class AnalyticsRangePreset(StrEnum):
    LAST_7 = "7d"
    LAST_30 = "30d"
    LAST_90 = "90d"
    LAST_6_MONTHS = "6m"
    THIS_YEAR = "year"
    ALL_TIME = "all"
    CUSTOM = "custom"


class SourceCount(BaseModel):
    source: str
    count: int


class WeeklyPoint(BaseModel):
    week: date
    count: int


class MonthlyPoint(BaseModel):
    month: date
    count: int


class WeeklyMinutes(BaseModel):
    week: date
    minutes: int


class FollowUpPerformance(BaseModel):
    total_due: int
    completed_on_time: int
    completed: int
    skipped: int
    pending: int
    pending_overdue: int
    rate: float | None
    label: str


class AnalysisHistoryPoint(BaseModel):
    job_id: str
    score: int
    created_at: datetime
    resume_version_id: str
    resume_name: str
    version_no: int
    label: str | None
    jd_title: str | None


class AnalyticsResponse(BaseModel):
    generated_at: datetime
    total_applications: int
    active_applications: int
    submitted: int
    by_status: list[StatusCount]
    by_company: list[CompanyCount]
    by_source: list[SourceCount]
    response: ConversionMetric
    interview_conversion: ConversionMetric
    offer_conversion: ConversionMetric
    applications_weekly: list[WeeklyPoint]
    applications_monthly: list[MonthlyPoint]
    average_days_to_response: float | None
    follow_up_performance: FollowUpPerformance
    tasks_completed_weekly: list[WeeklyPoint]
    time_logged_weekly: list[WeeklyMinutes]
    analysis_history: list[AnalysisHistoryPoint]
    resume_alignment: list[ResumeScore]
    average_alignment: float | None


# --- M4 career analytics ---------------------------------------------------


class AnalyticsRange(BaseModel):
    preset: AnalyticsRangePreset
    start: date | None
    end: date
    previous_start: date | None
    previous_end: date | None


class KpiMetric(BaseModel):
    value: int
    previous: int | None
    delta: int | None


class StatusShare(BaseModel):
    status: ApplicationStatus
    count: int
    share: float | None


class TrendBucket(BaseModel):
    start: date
    count: int


class ApplicationPerformance(BaseModel):
    with_interviews: int
    without_interviews: int
    with_offers: int
    rejected: int
    awaiting_response: int


class ApplicationAnalytics(BaseModel):
    cohort_size: int
    archived_count: int
    by_status: list[StatusShare]
    trend_granularity: Literal["day", "week", "month"]
    submission_trend: list[TrendBucket]
    monthly: list[TrendBucket]
    performance: ApplicationPerformance


class ConversionAnalytics(BaseModel):
    numerator: int
    denominator: int
    rate: float | None
    without_interviews: int
    label: str
    previous_numerator: int | None
    previous_denominator: int | None
    previous_rate: float | None


class InterviewOutcomeCount(BaseModel):
    outcome: InterviewOutcome
    count: int


class InterviewVolume(BaseModel):
    total: int
    upcoming: int
    completed: int
    cancelled: int
    pending: int


class InterviewSuccess(BaseModel):
    passed: int
    rejected: int
    rate: float | None
    label: str


class InterviewAnalytics(BaseModel):
    volume: InterviewVolume
    outcomes: list[InterviewOutcomeCount]
    success: InterviewSuccess
    trend_granularity: Literal["day", "week", "month"]
    trend: list[TrendBucket]


class FollowUpAnalytics(BaseModel):
    total: int
    completed: int
    cancelled: int
    overdue: int
    due_today: int
    upcoming: int
    completion_rate: float | None
    label: str
    overdue_trend: list[TrendBucket]


class WeeklyTargetPoint(BaseModel):
    week: date
    count: int
    target: int
    met: bool
    is_current: bool


class WeeklyTargetPerformance(BaseModel):
    target: int
    actual: int
    remaining: int
    achievement: float | None
    week_start: date
    week_end: date
    week_complete: bool
    trend: list[WeeklyTargetPoint]


class CareerOverview(BaseModel):
    submitted: KpiMetric
    interviews_scheduled: KpiMetric
    interviews_completed: KpiMetric
    offers: KpiMetric


class CareerAnalyticsResponse(BaseModel):
    generated_at: datetime
    range: AnalyticsRange
    overview: CareerOverview
    applications: ApplicationAnalytics
    conversion: ConversionAnalytics
    interviews: InterviewAnalytics
    follow_ups: FollowUpAnalytics
    weekly_target: WeeklyTargetPerformance
