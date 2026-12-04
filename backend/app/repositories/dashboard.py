"""Aggregate queries for the dashboard. Every number originates in MySQL."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import exists, func, literal_column, select, text
from sqlalchemy.orm import Session

from app.db.enums import (
    ApplicationStatus,
    EventType,
    FollowUpStatus,
    InterviewOutcome,
    TaskStatus,
)
from app.db.models import (
    Application,
    ApplicationEvent,
    Company,
    FollowUp,
    Interview,
    Task,
)

RESPONSE_STATUSES = (
    ApplicationStatus.SCREENING,
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
)
INTERVIEW_STATUSES = (
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
    ApplicationStatus.ACCEPTED,
)
OFFER_STATUSES = (ApplicationStatus.OFFER, ApplicationStatus.ACCEPTED)


def _submitted():
    """The one submission definition for every metric. See docs/M1_DASHBOARD_METRICS.md."""
    return (
        Application.applied_on.is_not(None)
        & (Application.status != ApplicationStatus.SAVED)
        & Application.archived_at.is_(None)
    )


def _active():
    return Application.archived_at.is_(None)


def status_counts(db: Session, owner_id: str) -> dict[str, int]:
    rows = db.execute(
        select(Application.status, func.count(Application.id))
        .where(Application.owner_id == owner_id, Application.archived_at.is_(None))
        .group_by(Application.status)
    ).all()
    return {str(status): int(count) for status, count in rows}


def totals(db: Session, owner_id: str) -> tuple[int, int, int]:
    total = (
        db.scalar(select(func.count(Application.id)).where(Application.owner_id == owner_id)) or 0
    )
    active = (
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id, Application.archived_at.is_(None)
            )
        )
        or 0
    )
    return int(total), int(active), int(total) - int(active)


def company_counts(db: Session, owner_id: str, *, limit: int = 6) -> list[tuple[str, str, int]]:
    rows = db.execute(
        select(Company.id, Company.name, func.count(Application.id))
        .join(Application, Application.company_id == Company.id)
        .where(Application.owner_id == owner_id, Application.archived_at.is_(None))
        .group_by(Company.id, Company.name)
        .order_by(func.count(Application.id).desc(), Company.name.asc())
        .limit(limit)
    ).all()
    return [(str(cid), str(name), int(count)) for cid, name, count in rows]


def conversions(db: Session, owner_id: str) -> dict[str, int]:
    submitted = (
        db.scalar(
            select(func.count(Application.id)).where(Application.owner_id == owner_id, _submitted())
        )
        or 0
    )

    change_exists = exists().where(
        ApplicationEvent.application_id == Application.id,
        ApplicationEvent.type == EventType.STATUS_CHANGE,
    )
    responded = (
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id,
                _submitted(),
                Application.status.in_(RESPONSE_STATUSES) | change_exists,
            )
        )
        or 0
    )

    interview_exists = exists().where(Interview.application_id == Application.id)
    interviewed = (
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id,
                _submitted(),
                Application.status.in_(INTERVIEW_STATUSES) | interview_exists,
            )
        )
        or 0
    )

    offered = (
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id,
                _submitted(),
                Application.status.in_(OFFER_STATUSES) | Application.offer_amount.is_not(None),
            )
        )
        or 0
    )

    offered_without_applied_on = (
        db.scalar(
            select(func.count(Application.id)).where(
                Application.owner_id == owner_id,
                Application.applied_on.is_(None),
                _active(),
                Application.status.in_(OFFER_STATUSES) | Application.offer_amount.is_not(None),
            )
        )
        or 0
    )

    return {
        "submitted": int(submitted),
        "responded": int(responded),
        "interviewed": int(interviewed),
        "offered": int(offered),
        "offered_unsubmitted": int(offered_without_applied_on),
    }


def follow_up_summary(db: Session, owner_id: str) -> dict[str, int]:
    today = date.today()
    base = (
        select(func.count(FollowUp.id))
        .join(Application, FollowUp.application_id == Application.id)
        .where(Application.owner_id == owner_id, _active())
    )

    due_today = (
        db.scalar(base.where(FollowUp.status == FollowUpStatus.PENDING, FollowUp.due_on == today))
        or 0
    )
    overdue = (
        db.scalar(base.where(FollowUp.status == FollowUpStatus.PENDING, FollowUp.due_on < today))
        or 0
    )
    upcoming = (
        db.scalar(base.where(FollowUp.status == FollowUpStatus.PENDING, FollowUp.due_on > today))
        or 0
    )
    completed = db.scalar(base.where(FollowUp.status == FollowUpStatus.DONE)) or 0
    return {
        "due_today": int(due_today),
        "overdue": int(overdue),
        "upcoming": int(upcoming),
        "completed": int(completed),
    }


def task_summary(db: Session, owner_id: str) -> dict[str, int]:
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    base = select(func.count(Task.id)).where(Task.owner_id == owner_id)

    pending = db.scalar(base.where(Task.status != TaskStatus.DONE)) or 0
    overdue = db.scalar(base.where(Task.status != TaskStatus.DONE, Task.due_on < today)) or 0
    due_today = db.scalar(base.where(Task.status != TaskStatus.DONE, Task.due_on == today)) or 0
    completed = (
        db.scalar(base.where(Task.status == TaskStatus.DONE, Task.completed_at >= week_start)) or 0
    )
    return {
        "pending": int(pending),
        "overdue": int(overdue),
        "due_today": int(due_today),
        "completed_this_week": int(completed),
    }


def upcoming_interviews(
    db: Session, owner_id: str, *, now: datetime, limit: int = 5
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(
            Interview.id,
            Interview.application_id,
            Application.title,
            Company.name,
            Interview.round_no,
            Interview.type,
            Interview.scheduled_at,
            Interview.timezone,
        )
        .join(Application, Interview.application_id == Application.id)
        .join(Company, Application.company_id == Company.id)
        .where(
            Application.owner_id == owner_id,
            _active(),
            Interview.scheduled_at >= now,
            Interview.outcome == InterviewOutcome.PENDING,
        )
        .order_by(Interview.scheduled_at.asc())
        .limit(limit)
    ).all()
    return [
        {
            "id": row[0],
            "application_id": row[1],
            "application_title": row[2],
            "company_name": row[3],
            "round_no": row[4],
            "type": str(row[5]),
            "scheduled_at": row[6],
            "timezone": row[7],
        }
        for row in rows
    ]


def interviews_scheduled(db: Session, owner_id: str, *, now: datetime) -> int:
    return int(
        db.scalar(
            select(func.count(Interview.id))
            .join(Application, Interview.application_id == Application.id)
            .where(
                Application.owner_id == owner_id,
                _active(),
                Interview.scheduled_at >= now,
                Interview.outcome == InterviewOutcome.PENDING,
            )
        )
        or 0
    )


def interviews_upcoming_applications(db: Session, owner_id: str, *, now: datetime) -> int:
    """Distinct applications behind upcoming interview records. Not the same as the record count."""
    return int(
        db.scalar(
            select(func.count(func.distinct(Interview.application_id)))
            .join(Application, Interview.application_id == Application.id)
            .where(
                Application.owner_id == owner_id,
                _active(),
                Interview.scheduled_at >= now,
                Interview.outcome == InterviewOutcome.PENDING,
            )
        )
        or 0
    )


def recent_activity(db: Session, owner_id: str, *, limit: int = 10) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    event_rows = db.execute(
        select(
            ApplicationEvent.id,
            ApplicationEvent.application_id,
            Application.title,
            Company.name,
            ApplicationEvent.type,
            ApplicationEvent.from_status,
            ApplicationEvent.to_status,
            ApplicationEvent.created_at,
        )
        .join(Application, ApplicationEvent.application_id == Application.id)
        .join(Company, Application.company_id == Company.id)
        .where(Application.owner_id == owner_id, _active())
        .order_by(ApplicationEvent.created_at.desc())
        .limit(limit)
    ).all()
    for row in event_rows:
        items.append(
            {
                "id": row[0],
                "application_id": row[1],
                "application_title": row[2],
                "company_name": row[3],
                "type": str(row[4]),
                "from_status": row[5],
                "to_status": row[6],
                "created_at": row[7],
            }
        )

    interview_rows = db.execute(
        select(
            Interview.id,
            Interview.application_id,
            Application.title,
            Company.name,
            Interview.round_no,
            Interview.created_at,
        )
        .join(Application, Interview.application_id == Application.id)
        .join(Company, Application.company_id == Company.id)
        .where(Application.owner_id == owner_id, _active())
        .order_by(Interview.created_at.desc())
        .limit(limit)
    ).all()
    for row in interview_rows:
        items.append(
            {
                "id": f"interview:{row[0]}",
                "application_id": row[1],
                "application_title": row[2],
                "company_name": row[3],
                "type": "interview_scheduled",
                "from_status": None,
                "to_status": None,
                "created_at": row[5],
                "round_no": row[4],
            }
        )

    follow_up_rows = db.execute(
        select(
            FollowUp.id,
            FollowUp.application_id,
            Application.title,
            Company.name,
            FollowUp.due_on,
            FollowUp.status,
            FollowUp.done_at,
            FollowUp.created_at,
        )
        .join(Application, FollowUp.application_id == Application.id)
        .join(Company, Application.company_id == Company.id)
        .where(Application.owner_id == owner_id, _active())
        .order_by(FollowUp.created_at.desc())
        .limit(limit)
    ).all()
    for row in follow_up_rows:
        completed = str(row[5]) == FollowUpStatus.DONE and row[6] is not None
        items.append(
            {
                "id": f"follow_up:{row[0]}",
                "application_id": row[1],
                "application_title": row[2],
                "company_name": row[3],
                "type": "follow_up_completed" if completed else "follow_up_scheduled",
                "from_status": None,
                "to_status": None,
                "created_at": row[6] if completed else row[7],
                "due_on": row[4],
            }
        )

    items.sort(key=lambda item: item["created_at"], reverse=True)
    return items[:limit]


def upcoming_activities(
    db: Session, owner_id: str, *, now: datetime, limit: int = 12
) -> list[dict[str, Any]]:
    """Merged urgent-first list: pending follow-ups, upcoming interviews and open tasks."""
    today = date.today()
    items: list[dict[str, Any]] = []

    follow_up_rows = db.execute(
        select(
            FollowUp.id,
            Application.id,
            Application.title,
            Company.name,
            FollowUp.due_on,
        )
        .join(Application, FollowUp.application_id == Application.id)
        .join(Company, Application.company_id == Company.id)
        .where(
            Application.owner_id == owner_id,
            _active(),
            FollowUp.status == FollowUpStatus.PENDING,
        )
        .order_by(FollowUp.due_on.asc())
        .limit(50)
    ).all()
    for row in follow_up_rows:
        overdue = row[4] < today
        items.append(
            {
                "kind": "follow_up",
                "id": row[0],
                "application_id": row[1],
                "application_title": row[2],
                "company_name": row[3],
                "title": "Follow up",
                "due_on": row[4],
                "due_at": None,
                "status": "overdue" if overdue else "due_today" if row[4] == today else "upcoming",
                "is_overdue": overdue,
            }
        )

    interview_rows = db.execute(
        select(
            Interview.id,
            Application.id,
            Application.title,
            Company.name,
            Interview.round_no,
            Interview.scheduled_at,
        )
        .join(Application, Interview.application_id == Application.id)
        .join(Company, Application.company_id == Company.id)
        .where(
            Application.owner_id == owner_id,
            _active(),
            Interview.scheduled_at >= now,
            Interview.outcome == InterviewOutcome.PENDING,
        )
        .order_by(Interview.scheduled_at.asc())
        .limit(50)
    ).all()
    for row in interview_rows:
        items.append(
            {
                "kind": "interview",
                "id": row[0],
                "application_id": row[1],
                "application_title": row[2],
                "company_name": row[3],
                "title": f"Round {row[4]} interview",
                "due_on": None,
                "due_at": row[5],
                "status": "scheduled",
                "is_overdue": False,
            }
        )

    task_rows = db.execute(
        select(
            Task.id,
            Task.application_id,
            Task.title,
            Task.due_on,
            Application.title,
            Company.name,
        )
        .outerjoin(Application, Task.application_id == Application.id)
        .outerjoin(Company, Application.company_id == Company.id)
        .where(
            Task.owner_id == owner_id,
            Task.status != TaskStatus.DONE,
            Task.due_on.is_not(None),
        )
        .order_by(Task.due_on.asc())
        .limit(50)
    ).all()
    for row in task_rows:
        overdue = row[3] < today
        items.append(
            {
                "kind": "task",
                "id": row[0],
                "application_id": row[1],
                "application_title": row[4],
                "company_name": row[5],
                "title": row[2],
                "due_on": row[3],
                "due_at": None,
                "status": "overdue" if overdue else "due_today" if row[3] == today else "upcoming",
                "is_overdue": overdue,
            }
        )

    items.sort(key=lambda item: item["due_at"] or datetime.combine(item["due_on"], time.min))
    return items[:limit]


def daily_applications(db: Session, owner_id: str, *, since: date) -> list[tuple[date, int]]:
    rows = db.execute(
        select(Application.applied_on, func.count(Application.id))
        .where(Application.owner_id == owner_id, _submitted(), Application.applied_on >= since)
        .group_by(Application.applied_on)
        .order_by(Application.applied_on.asc())
    ).all()
    return [(row[0], int(row[1])) for row in rows]


def applied_counts(db: Session, owner_id: str) -> tuple[int, int, int]:
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    base = select(func.count(Application.id)).where(Application.owner_id == owner_id, _submitted())

    applied_today = db.scalar(base.where(Application.applied_on == today)) or 0
    this_week = db.scalar(base.where(Application.applied_on >= week_start)) or 0
    this_month = db.scalar(base.where(Application.applied_on >= month_start)) or 0
    return int(applied_today), int(this_week), int(this_month)


def average_days_to_response(db: Session, owner_id: str) -> float | None:
    first_response = (
        select(
            ApplicationEvent.application_id.label("application_id"),
            func.min(ApplicationEvent.created_at).label("first_at"),
        )
        .where(
            ApplicationEvent.type == EventType.STATUS_CHANGE,
            ApplicationEvent.to_status.in_([str(s) for s in RESPONSE_STATUSES]),
        )
        .group_by(ApplicationEvent.application_id)
        .subquery()
    )
    value = db.scalar(
        select(
            func.avg(
                func.timestampdiff(
                    literal_column("DAY"), Application.applied_on, first_response.c.first_at
                )
            )
        )
        .join(first_response, first_response.c.application_id == Application.id)
        .where(Application.owner_id == owner_id, Application.applied_on.is_not(None))
    )
    return float(value) if value is not None else None


def ai_ready(db: Session) -> bool:  # pragma: no cover - placeholder for phase 5 wiring
    return db.scalar(select(text("1"))) == 1
