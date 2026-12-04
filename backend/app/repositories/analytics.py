"""Analytics aggregates. Every value is derived from stored rows; nothing is mocked."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.orm import Session

from app.db.enums import (
    AnalysisStatus,
    ApplicationStatus,
    EventType,
    FollowUpStatus,
    InterviewOutcome,
    TaskStatus,
)
from app.db.models import (
    AnalysisJob,
    AnalysisResult,
    Application,
    ApplicationEvent,
    FollowUp,
    Interview,
    JobDescription,
    Resume,
    ResumeVersion,
    Task,
    TimeEntry,
)


def by_source(db: Session, owner_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Application.source, func.count(Application.id))
        .where(
            Application.owner_id == owner_id,
            Application.archived_at.is_(None),
            Application.source.is_not(None),
            Application.source != "",
        )
        .group_by(Application.source)
        .order_by(func.count(Application.id).desc(), Application.source.asc())
    ).all()
    return [{"source": str(source), "count": int(count)} for source, count in rows]


def submitted(db: Session, owner_id: str) -> int:
    return int(
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id, Application.applied_on.is_not(None)
            )
        )
        or 0
    )


def follow_up_performance(db: Session, owner_id: str, *, today: date) -> dict[str, int]:
    base = (
        select(func.count(FollowUp.id))
        .join(Application, FollowUp.application_id == Application.id)
        .where(Application.owner_id == owner_id)
    )
    due = base.where(FollowUp.due_on <= today)
    return {
        "total_due": int(db.scalar(due) or 0),
        "completed_on_time": int(
            db.scalar(
                due.where(
                    FollowUp.status == FollowUpStatus.DONE,
                    FollowUp.done_at.is_not(None),
                    func.date(FollowUp.done_at) <= FollowUp.due_on,
                )
            )
            or 0
        ),
        "completed": int(db.scalar(base.where(FollowUp.status == FollowUpStatus.DONE)) or 0),
        "skipped": int(db.scalar(base.where(FollowUp.status == FollowUpStatus.SKIPPED)) or 0),
        "pending": int(db.scalar(base.where(FollowUp.status == FollowUpStatus.PENDING)) or 0),
        "pending_overdue": int(
            db.scalar(
                base.where(FollowUp.status == FollowUpStatus.PENDING, FollowUp.due_on < today)
            )
            or 0
        ),
    }


def tasks_completed(db: Session, owner_id: str, *, since: date) -> list[tuple[date, int]]:
    rows = db.execute(
        select(func.date(Task.completed_at), func.count(Task.id))
        .where(
            Task.owner_id == owner_id,
            Task.status == TaskStatus.DONE,
            Task.completed_at.is_not(None),
            Task.completed_at >= since,
        )
        .group_by(func.date(Task.completed_at))
        .order_by(func.date(Task.completed_at).asc())
    ).all()
    return [(row[0], int(row[1])) for row in rows]


def time_entries_since(
    db: Session, owner_id: str, *, since: datetime
) -> list[tuple[datetime, datetime | None]]:
    rows = db.execute(
        select(TimeEntry.started_at, TimeEntry.ended_at)
        .where(TimeEntry.owner_id == owner_id, TimeEntry.started_at >= since)
        .order_by(TimeEntry.started_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def analysis_history(db: Session, owner_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = db.execute(
        select(
            AnalysisJob.id,
            AnalysisResult.score,
            AnalysisResult.created_at,
            ResumeVersion.id,
            Resume.name,
            ResumeVersion.version_no,
            ResumeVersion.label,
            JobDescription.title,
        )
        .join(AnalysisResult, AnalysisResult.job_id == AnalysisJob.id)
        .join(ResumeVersion, ResumeVersion.id == AnalysisJob.resume_version_id)
        .join(Resume, Resume.id == ResumeVersion.resume_id)
        .outerjoin(JobDescription, JobDescription.id == AnalysisJob.jd_id)
        .where(
            AnalysisJob.owner_id == owner_id,
            AnalysisJob.status == AnalysisStatus.SUCCEEDED,
        )
        .order_by(AnalysisResult.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "job_id": row[0],
            "score": int(row[1]),
            "created_at": row[2],
            "resume_version_id": row[3],
            "resume_name": row[4],
            "version_no": row[5],
            "label": row[6],
            "jd_title": row[7],
        }
        for row in rows
    ]


def average_alignment(db: Session, owner_id: str) -> float | None:
    value = db.scalar(
        select(func.avg(AnalysisResult.score))
        .join(AnalysisJob, AnalysisResult.job_id == AnalysisJob.id)
        .where(
            AnalysisJob.owner_id == owner_id,
            AnalysisJob.status == AnalysisStatus.SUCCEEDED,
        )
    )
    return round(float(value), 1) if value is not None else None


# --- M4 career analytics ---------------------------------------------------

RESPONSE_STATUSES = (
    ApplicationStatus.SCREENING,
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
)
OFFER_STATUSES = (ApplicationStatus.OFFER, ApplicationStatus.ACCEPTED)
COMPLETED_OUTCOMES = (
    InterviewOutcome.COMPLETED,
    InterviewOutcome.PASSED,
    InterviewOutcome.FAILED,
    InterviewOutcome.ON_HOLD,
)


def _submitted_between(start: date | None, end: date | None) -> Any:
    clauses = [
        Application.applied_on.is_not(None),
        Application.status != ApplicationStatus.SAVED,
        Application.archived_at.is_(None),
    ]
    if start is not None:
        clauses.append(Application.applied_on >= start)
    if end is not None:
        clauses.append(Application.applied_on <= end)
    return and_(*clauses)


def earliest_submitted_on(db: Session, owner_id: str) -> date | None:
    return db.scalar(
        select(func.min(Application.applied_on)).where(
            Application.owner_id == owner_id, _submitted_between(None, None)
        )
    )


def archived_count(db: Session, owner_id: str) -> int:
    return int(
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id, Application.archived_at.is_not(None)
            )
        )
        or 0
    )


def submitted_daily(
    db: Session, owner_id: str, *, start: date | None, end: date | None
) -> list[tuple[date, int]]:
    rows = db.execute(
        select(Application.applied_on, func.count(Application.id))
        .where(Application.owner_id == owner_id, _submitted_between(start, end))
        .group_by(Application.applied_on)
        .order_by(Application.applied_on.asc())
    ).all()
    return [(row[0], int(row[1])) for row in rows]


def cohort_status_counts(
    db: Session, owner_id: str, *, start: date | None, end: date | None
) -> dict[str, int]:
    rows = db.execute(
        select(Application.status, func.count(Application.id))
        .where(Application.owner_id == owner_id, _submitted_between(start, end))
        .group_by(Application.status)
    ).all()
    return {str(status): int(count) for status, count in rows}


def cohort_performance(
    db: Session, owner_id: str, *, start: date | None, end: date | None
) -> dict[str, int]:
    interview_exists = exists().where(Interview.application_id == Application.id)
    status_change_exists = exists().where(
        ApplicationEvent.application_id == Application.id,
        ApplicationEvent.type == EventType.STATUS_CHANGE,
    )
    row = db.execute(
        select(
            func.count(Application.id),
            func.coalesce(
                func.sum(case((interview_exists, 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            Application.status.in_(OFFER_STATUSES)
                            | Application.offer_amount.is_not(None),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(case((Application.status == ApplicationStatus.REJECTED, 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            ~Application.status.in_(RESPONSE_STATUSES)
                            & ~Application.status.in_(
                                (ApplicationStatus.WITHDRAWN, ApplicationStatus.GHOSTED)
                            )
                            & ~status_change_exists
                            & ~interview_exists,
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        ).where(Application.owner_id == owner_id, _submitted_between(start, end))
    ).one()
    return {
        "cohort_size": int(row[0]),
        "with_interviews": int(row[1]),
        "with_offers": int(row[2]),
        "rejected": int(row[3]),
        "awaiting_response": int(row[4]),
    }


def _interview_window(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min)


def interview_volume(db: Session, owner_id: str, *, start: date, end: date) -> dict[str, int]:
    window_start, window_end = _interview_window(start, end)
    row = db.execute(
        select(
            func.count(Interview.id),
            func.coalesce(
                func.sum(case((Interview.outcome.in_(COMPLETED_OUTCOMES), 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((Interview.outcome == InterviewOutcome.CANCELLED, 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((Interview.outcome == InterviewOutcome.PENDING, 1), else_=0)), 0
            ),
        )
        .join(Application, Interview.application_id == Application.id)
        .where(
            Application.owner_id == owner_id,
            Application.archived_at.is_(None),
            Interview.scheduled_at >= window_start,
            Interview.scheduled_at < window_end,
        )
    ).one()
    return {
        "total": int(row[0]),
        "completed": int(row[1]),
        "cancelled": int(row[2]),
        "pending": int(row[3]),
    }


def interviews_upcoming(db: Session, owner_id: str, *, now: datetime) -> int:
    return int(
        db.scalar(
            select(func.count(Interview.id))
            .join(Application, Interview.application_id == Application.id)
            .where(
                Application.owner_id == owner_id,
                Application.archived_at.is_(None),
                Interview.outcome == InterviewOutcome.PENDING,
                Interview.scheduled_at >= now,
            )
        )
        or 0
    )


def interview_outcome_counts(
    db: Session, owner_id: str, *, start: date, end: date
) -> dict[str, int]:
    window_start, window_end = _interview_window(start, end)
    rows = db.execute(
        select(Interview.outcome, func.count(Interview.id))
        .join(Application, Interview.application_id == Application.id)
        .where(
            Application.owner_id == owner_id,
            Application.archived_at.is_(None),
            Interview.scheduled_at >= window_start,
            Interview.scheduled_at < window_end,
        )
        .group_by(Interview.outcome)
    ).all()
    return {str(outcome): int(count) for outcome, count in rows}


def interview_daily(
    db: Session, owner_id: str, *, start: date, end: date
) -> list[tuple[date, int]]:
    window_start, window_end = _interview_window(start, end)
    rows = db.execute(
        select(func.date(Interview.scheduled_at), func.count(Interview.id))
        .join(Application, Interview.application_id == Application.id)
        .where(
            Application.owner_id == owner_id,
            Application.archived_at.is_(None),
            Interview.scheduled_at >= window_start,
            Interview.scheduled_at < window_end,
        )
        .group_by(func.date(Interview.scheduled_at))
        .order_by(func.date(Interview.scheduled_at).asc())
    ).all()
    return [(row[0], int(row[1])) for row in rows]


def follow_up_snapshot(db: Session, owner_id: str, *, today: date) -> dict[str, int]:
    base = (
        select(
            func.count(FollowUp.id),
            func.coalesce(
                func.sum(case((FollowUp.status == FollowUpStatus.DONE, 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((FollowUp.status == FollowUpStatus.SKIPPED, 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (FollowUp.status == FollowUpStatus.PENDING)
                            & (FollowUp.due_on < today),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (FollowUp.status == FollowUpStatus.PENDING)
                            & (FollowUp.due_on == today),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (FollowUp.status == FollowUpStatus.PENDING)
                            & (FollowUp.due_on > today),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .select_from(FollowUp)
        .join(Application, FollowUp.application_id == Application.id)
        .where(Application.owner_id == owner_id, Application.archived_at.is_(None))
    )
    row = db.execute(base).one()
    return {
        "total": int(row[0]),
        "completed": int(row[1]),
        "cancelled": int(row[2]),
        "overdue": int(row[3]),
        "due_today": int(row[4]),
        "upcoming": int(row[5]),
    }


def follow_up_overdue_daily(
    db: Session, owner_id: str, *, start: date, end: date, today: date
) -> list[tuple[date, int]]:
    rows = db.execute(
        select(FollowUp.due_on, func.count(FollowUp.id))
        .join(Application, FollowUp.application_id == Application.id)
        .where(
            Application.owner_id == owner_id,
            Application.archived_at.is_(None),
            FollowUp.status == FollowUpStatus.PENDING,
            FollowUp.due_on < today,
            FollowUp.due_on >= start,
            FollowUp.due_on <= end,
        )
        .group_by(FollowUp.due_on)
        .order_by(FollowUp.due_on.asc())
    ).all()
    return [(row[0], int(row[1])) for row in rows]
