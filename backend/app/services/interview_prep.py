"""Interview preparation: checklists, question bank and improvement areas."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.security import utcnow
from app.db.models import ImprovementArea, Interview, InterviewChecklistItem, InterviewQuestion
from app.repositories import interview_prep as repo
from app.schemas.interview_prep import (
    ChecklistItemCreate,
    ChecklistItemUpdate,
    ChecklistItemView,
    ChecklistView,
    ImprovementAreaCreate,
    ImprovementAreaUpdate,
    ImprovementAreaView,
    InterviewQuestionCreate,
    InterviewQuestionUpdate,
    InterviewQuestionView,
)
from app.services import audit
from app.services import productivity as productivity_service

DEFAULT_CHECKLIST = (
    "Research company and role",
    "Review job description",
    "Review selected resume",
    "Prepare self-introduction",
    "Prepare technical questions",
    "Prepare project explanations",
    "Prepare behavioral answers",
    "Prepare questions to ask the interviewer",
)


def _interview(db: Session, owner_id: str, interview_id: str) -> Interview:
    return productivity_service.get_interview(db, owner_id, interview_id)


def _optional_interview(db: Session, owner_id: str, interview_id: str | None) -> Interview | None:
    if not interview_id:
        return None
    return _interview(db, owner_id, interview_id)


def _interview_label(interview: Interview | None) -> str | None:
    if interview is None:
        return None
    return (
        f"Round {interview.round_no} · "
        f"{interview.application.title} — {interview.application.company.name}"
    )


# --- checklist -------------------------------------------------------------


def checklist_item_view(item: InterviewChecklistItem) -> ChecklistItemView:
    return ChecklistItemView(
        id=item.id,
        label=item.label,
        position=item.position,
        completed=item.completed_at is not None,
        completed_at=item.completed_at,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def checklist_view(db: Session, owner_id: str, interview_id: str) -> ChecklistView:
    interview = _interview(db, owner_id, interview_id)
    items = repo.list_checklist(db, interview.id)
    completed = sum(1 for item in items if item.completed_at is not None)
    total = len(items)
    return ChecklistView(
        interview_id=interview.id,
        items=[checklist_item_view(item) for item in items],
        completed=completed,
        total=total,
        progress=round(100 * completed / total) if total else 0,
    )


def seed_default_checklist(db: Session, owner_id: str, interview_id: str) -> ChecklistView:
    interview = _interview(db, owner_id, interview_id)
    existing = {item.label.strip().lower() for item in repo.list_checklist(db, interview.id)}
    position = repo.max_checklist_position(db, interview.id)
    created = False
    for label in DEFAULT_CHECKLIST:
        if label.lower() in existing:
            continue
        position += 1
        db.add(
            InterviewChecklistItem(
                interview_id=interview.id,
                label=label,
                position=position,
            )
        )
        created = True
    if created:
        db.flush()
        audit.record(
            db,
            owner_id=owner_id,
            action="interview.checklist.seed",
            entity="interview",
            entity_id=interview.id,
        )
    return checklist_view(db, owner_id, interview.id)


def create_checklist_item(
    db: Session, owner_id: str, interview_id: str, payload: ChecklistItemCreate
) -> InterviewChecklistItem:
    interview = _interview(db, owner_id, interview_id)
    item = InterviewChecklistItem(
        interview_id=interview.id,
        label=payload.label.strip(),
        position=repo.max_checklist_position(db, interview.id) + 1,
    )
    db.add(item)
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.checklist.create",
        entity="interview_checklist_item",
        entity_id=item.id,
    )
    return item


def _get_checklist_item(db: Session, owner_id: str, item_id: str) -> InterviewChecklistItem:
    item = repo.get_checklist_item(db, owner_id, item_id)
    if item is None:
        raise NotFoundError("Checklist item not found.")
    return item


def update_checklist_item(
    db: Session, owner_id: str, item_id: str, payload: ChecklistItemUpdate
) -> InterviewChecklistItem:
    item = _get_checklist_item(db, owner_id, item_id)
    changes = payload.model_dump(exclude_unset=True)
    if "label" in changes and changes["label"] is not None:
        item.label = changes["label"].strip()
    if "completed" in changes and changes["completed"] is not None:
        item.completed_at = utcnow() if changes["completed"] else None
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.checklist.update",
        entity="interview_checklist_item",
        entity_id=item.id,
    )
    db.flush()
    return item


def delete_checklist_item(db: Session, owner_id: str, item_id: str) -> None:
    item = _get_checklist_item(db, owner_id, item_id)
    db.delete(item)
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.checklist.delete",
        entity="interview_checklist_item",
        entity_id=item_id,
    )


# --- question bank ---------------------------------------------------------


def question_view(question: InterviewQuestion) -> InterviewQuestionView:
    return InterviewQuestionView(
        id=question.id,
        category=question.category,
        prompt=question.prompt,
        notes=question.notes,
        is_prepared=question.is_prepared,
        interview_id=question.interview_id,
        interview_label=_interview_label(question.interview),
        created_at=question.created_at,
        updated_at=question.updated_at,
    )


def create_question(
    db: Session, owner_id: str, payload: InterviewQuestionCreate
) -> InterviewQuestion:
    interview = _optional_interview(db, owner_id, payload.interview_id)
    question = InterviewQuestion(
        owner_id=owner_id,
        interview_id=interview.id if interview else None,
        category=payload.category,
        prompt=payload.prompt.strip(),
        notes=payload.notes,
        is_prepared=payload.is_prepared,
    )
    db.add(question)
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.question.create",
        entity="interview_question",
        entity_id=question.id,
    )
    return repo.get_question(db, owner_id, question.id) or question


def _get_question(db: Session, owner_id: str, question_id: str) -> InterviewQuestion:
    question = repo.get_question(db, owner_id, question_id)
    if question is None:
        raise NotFoundError("Interview question not found.")
    return question


def update_question(
    db: Session, owner_id: str, question_id: str, payload: InterviewQuestionUpdate
) -> InterviewQuestion:
    question = _get_question(db, owner_id, question_id)
    changes = payload.model_dump(exclude_unset=True)
    for field in ("category", "prompt", "is_prepared"):
        if field in changes and changes[field] is not None:
            setattr(question, field, changes[field])
    if "notes" in changes:
        question.notes = changes["notes"]
    if "interview_id" in changes:
        interview = _optional_interview(db, owner_id, changes["interview_id"])
        question.interview_id = interview.id if interview else None
        db.expire(question, ["interview"])
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.question.update",
        entity="interview_question",
        entity_id=question.id,
    )
    db.flush()
    return repo.get_question(db, owner_id, question.id) or question


def delete_question(db: Session, owner_id: str, question_id: str) -> None:
    question = _get_question(db, owner_id, question_id)
    db.delete(question)
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.question.delete",
        entity="interview_question",
        entity_id=question_id,
    )


# --- improvement areas -----------------------------------------------------


def improvement_view(area: ImprovementArea) -> ImprovementAreaView:
    return ImprovementAreaView(
        id=area.id,
        title=area.title,
        status=area.status,
        notes=area.notes,
        interview_id=area.interview_id,
        interview_label=_interview_label(area.interview),
        created_at=area.created_at,
        updated_at=area.updated_at,
    )


def create_improvement(
    db: Session, owner_id: str, payload: ImprovementAreaCreate
) -> ImprovementArea:
    interview = _optional_interview(db, owner_id, payload.interview_id)
    area = ImprovementArea(
        owner_id=owner_id,
        interview_id=interview.id if interview else None,
        title=payload.title.strip(),
        status=payload.status,
        notes=payload.notes,
    )
    db.add(area)
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.improvement.create",
        entity="improvement_area",
        entity_id=area.id,
    )
    return repo.get_improvement(db, owner_id, area.id) or area


def _get_improvement(db: Session, owner_id: str, improvement_id: str) -> ImprovementArea:
    area = repo.get_improvement(db, owner_id, improvement_id)
    if area is None:
        raise NotFoundError("Improvement area not found.")
    return area


def update_improvement(
    db: Session, owner_id: str, improvement_id: str, payload: ImprovementAreaUpdate
) -> ImprovementArea:
    area = _get_improvement(db, owner_id, improvement_id)
    changes = payload.model_dump(exclude_unset=True)
    for field in ("title", "status"):
        if field in changes and changes[field] is not None:
            setattr(area, field, changes[field])
    if "notes" in changes:
        area.notes = changes["notes"]
    if "interview_id" in changes:
        interview = _optional_interview(db, owner_id, changes["interview_id"])
        area.interview_id = interview.id if interview else None
        db.expire(area, ["interview"])
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.improvement.update",
        entity="improvement_area",
        entity_id=area.id,
    )
    db.flush()
    return repo.get_improvement(db, owner_id, area.id) or area


def delete_improvement(db: Session, owner_id: str, improvement_id: str) -> None:
    area = _get_improvement(db, owner_id, improvement_id)
    db.delete(area)
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="interview.improvement.delete",
        entity="improvement_area",
        entity_id=improvement_id,
    )
