"""Queries for interview preparation checklists, questions and improvement areas."""

from __future__ import annotations

from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, joinedload

from app.db.enums import ImprovementStatus, QuestionCategory
from app.db.models import (
    Application,
    ImprovementArea,
    Interview,
    InterviewChecklistItem,
    InterviewQuestion,
)
from app.repositories.base import paginate


def _question_path() -> Any:
    return joinedload(InterviewQuestion.interview).joinedload(Interview.application).joinedload(
        Application.company
    )


def _improvement_path() -> Any:
    return joinedload(ImprovementArea.interview).joinedload(Interview.application).joinedload(
        Application.company
    )


# --- checklist -------------------------------------------------------------


def list_checklist(db: Session, interview_id: str) -> list[InterviewChecklistItem]:
    return list(
        db.scalars(
            select(InterviewChecklistItem)
            .where(InterviewChecklistItem.interview_id == interview_id)
            .order_by(
                InterviewChecklistItem.position.asc(),
                InterviewChecklistItem.created_at.asc(),
            )
        ).all()
    )


def get_checklist_item(
    db: Session, owner_id: str, item_id: str
) -> InterviewChecklistItem | None:
    return db.scalar(
        select(InterviewChecklistItem)
        .join(Interview, InterviewChecklistItem.interview_id == Interview.id)
        .join(Application, Interview.application_id == Application.id)
        .where(InterviewChecklistItem.id == item_id, Application.owner_id == owner_id)
    )


def max_checklist_position(db: Session, interview_id: str) -> int:
    current = db.scalar(
        select(func.max(InterviewChecklistItem.position)).where(
            InterviewChecklistItem.interview_id == interview_id
        )
    )
    return int(current or 0)


# --- questions -------------------------------------------------------------


def get_question(db: Session, owner_id: str, question_id: str) -> InterviewQuestion | None:
    return db.scalar(
        select(InterviewQuestion)
        .options(_question_path())
        .where(InterviewQuestion.id == question_id, InterviewQuestion.owner_id == owner_id)
    )


def list_questions(
    db: Session,
    owner_id: str,
    *,
    category: QuestionCategory | None,
    prepared: bool | None,
    interview_id: str | None,
    page: int,
    page_size: int,
) -> tuple[list[InterviewQuestion], int]:
    clauses: list[Any] = [InterviewQuestion.owner_id == owner_id]
    if category:
        clauses.append(InterviewQuestion.category == category)
    if prepared is not None:
        clauses.append(InterviewQuestion.is_prepared == prepared)
    if interview_id:
        clauses.append(InterviewQuestion.interview_id == interview_id)

    stmt = (
        select(InterviewQuestion)
        .options(_question_path())
        .where(*clauses)
        .order_by(
            InterviewQuestion.is_prepared.asc(),
            InterviewQuestion.created_at.desc(),
        )
    )
    return paginate(db, stmt, page=page, page_size=page_size)


# --- improvement areas -----------------------------------------------------


def get_improvement(
    db: Session, owner_id: str, improvement_id: str
) -> ImprovementArea | None:
    return db.scalar(
        select(ImprovementArea)
        .options(_improvement_path())
        .where(ImprovementArea.id == improvement_id, ImprovementArea.owner_id == owner_id)
    )


def list_improvements(
    db: Session,
    owner_id: str,
    *,
    status: ImprovementStatus | None,
    interview_id: str | None,
    page: int,
    page_size: int,
) -> tuple[list[ImprovementArea], int]:
    clauses: list[Any] = [ImprovementArea.owner_id == owner_id]
    if status:
        clauses.append(ImprovementArea.status == status)
    if interview_id:
        clauses.append(ImprovementArea.interview_id == interview_id)

    stmt = (
        select(ImprovementArea)
        .options(_improvement_path())
        .where(*clauses)
        .order_by(
            case(
                (ImprovementArea.status == ImprovementStatus.NOT_STARTED, 0),
                (ImprovementArea.status == ImprovementStatus.IN_PROGRESS, 1),
                else_=2,
            ).asc(),
            ImprovementArea.created_at.desc(),
        )
    )
    return paginate(db, stmt, page=page, page_size=page_size)
