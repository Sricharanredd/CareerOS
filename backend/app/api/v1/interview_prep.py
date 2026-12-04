from __future__ import annotations

from fastapi import Response

from app.core.deps import CurrentOwner, DbSession, Pagination
from app.core.routing import CommittingAPIRouter
from app.db.enums import ImprovementStatus, QuestionCategory
from app.repositories import interview_prep as repo
from app.schemas.common import Page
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
from app.services import interview_prep as service

router = CommittingAPIRouter(tags=["interview-prep"])


# --- checklist -------------------------------------------------------------


@router.get("/interviews/{interview_id}/checklist", response_model=ChecklistView)
def get_checklist(interview_id: str, owner: CurrentOwner, db: DbSession):
    return service.checklist_view(db, owner.id, interview_id)


@router.post(
    "/interviews/{interview_id}/checklist", response_model=ChecklistItemView, status_code=201
)
def create_checklist_item(
    interview_id: str, payload: ChecklistItemCreate, owner: CurrentOwner, db: DbSession
):
    item = service.create_checklist_item(db, owner.id, interview_id, payload)
    return service.checklist_item_view(item)


@router.post(
    "/interviews/{interview_id}/checklist/defaults", response_model=ChecklistView
)
def seed_default_checklist(interview_id: str, owner: CurrentOwner, db: DbSession):
    return service.seed_default_checklist(db, owner.id, interview_id)


@router.patch("/interview-checklist/{item_id}", response_model=ChecklistItemView)
def update_checklist_item(
    item_id: str, payload: ChecklistItemUpdate, owner: CurrentOwner, db: DbSession
):
    return service.checklist_item_view(
        service.update_checklist_item(db, owner.id, item_id, payload)
    )


@router.delete("/interview-checklist/{item_id}", status_code=204)
def delete_checklist_item(item_id: str, owner: CurrentOwner, db: DbSession):
    service.delete_checklist_item(db, owner.id, item_id)
    return Response(status_code=204)


# --- question bank ---------------------------------------------------------


@router.get("/interview-questions", response_model=Page[InterviewQuestionView])
def list_questions(
    owner: CurrentOwner,
    db: DbSession,
    page: Pagination,
    category: QuestionCategory | None = None,
    prepared: bool | None = None,
    interview_id: str | None = None,
):
    items, total = repo.list_questions(
        db,
        owner.id,
        category=category,
        prepared=prepared,
        interview_id=interview_id,
        page=page.page,
        page_size=page.page_size,
    )
    return Page[InterviewQuestionView](
        items=[service.question_view(item) for item in items],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@router.post("/interview-questions", response_model=InterviewQuestionView, status_code=201)
def create_question(payload: InterviewQuestionCreate, owner: CurrentOwner, db: DbSession):
    return service.question_view(service.create_question(db, owner.id, payload))


@router.patch("/interview-questions/{question_id}", response_model=InterviewQuestionView)
def update_question(
    question_id: str, payload: InterviewQuestionUpdate, owner: CurrentOwner, db: DbSession
):
    return service.question_view(service.update_question(db, owner.id, question_id, payload))


@router.delete("/interview-questions/{question_id}", status_code=204)
def delete_question(question_id: str, owner: CurrentOwner, db: DbSession):
    service.delete_question(db, owner.id, question_id)
    return Response(status_code=204)


# --- improvement areas -----------------------------------------------------


@router.get("/improvement-areas", response_model=Page[ImprovementAreaView])
def list_improvements(
    owner: CurrentOwner,
    db: DbSession,
    page: Pagination,
    status: ImprovementStatus | None = None,
    interview_id: str | None = None,
):
    items, total = repo.list_improvements(
        db,
        owner.id,
        status=status,
        interview_id=interview_id,
        page=page.page,
        page_size=page.page_size,
    )
    return Page[ImprovementAreaView](
        items=[service.improvement_view(item) for item in items],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@router.post("/improvement-areas", response_model=ImprovementAreaView, status_code=201)
def create_improvement(payload: ImprovementAreaCreate, owner: CurrentOwner, db: DbSession):
    return service.improvement_view(service.create_improvement(db, owner.id, payload))


@router.patch("/improvement-areas/{improvement_id}", response_model=ImprovementAreaView)
def update_improvement(
    improvement_id: str,
    payload: ImprovementAreaUpdate,
    owner: CurrentOwner,
    db: DbSession,
):
    return service.improvement_view(
        service.update_improvement(db, owner.id, improvement_id, payload)
    )


@router.delete("/improvement-areas/{improvement_id}", status_code=204)
def delete_improvement(improvement_id: str, owner: CurrentOwner, db: DbSession):
    service.delete_improvement(db, owner.id, improvement_id)
    return Response(status_code=204)
