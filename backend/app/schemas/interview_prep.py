from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.db.enums import ImprovementStatus, QuestionCategory


class _StrippedModel(BaseModel):
    # Strip first so whitespace-only labels and prompts fail min_length.
    model_config = ConfigDict(str_strip_whitespace=True)


class ChecklistItemCreate(_StrippedModel):
    label: str = Field(min_length=1, max_length=250)


class ChecklistItemUpdate(_StrippedModel):
    label: str | None = Field(default=None, min_length=1, max_length=250)
    completed: bool | None = None


class ChecklistItemView(BaseModel):
    id: str
    label: str
    position: int
    completed: bool
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ChecklistView(BaseModel):
    interview_id: str
    items: list[ChecklistItemView]
    completed: int
    total: int
    progress: int


class InterviewQuestionCreate(_StrippedModel):
    category: QuestionCategory = QuestionCategory.GENERAL
    prompt: str = Field(min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=20_000)
    is_prepared: bool = False
    interview_id: str | None = None


class InterviewQuestionUpdate(_StrippedModel):
    category: QuestionCategory | None = None
    prompt: str | None = Field(default=None, min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=20_000)
    is_prepared: bool | None = None
    interview_id: str | None = None


class InterviewQuestionView(BaseModel):
    id: str
    category: QuestionCategory
    prompt: str
    notes: str | None
    is_prepared: bool
    interview_id: str | None
    interview_label: str | None
    created_at: datetime
    updated_at: datetime


class ImprovementAreaCreate(_StrippedModel):
    title: str = Field(min_length=1, max_length=250)
    status: ImprovementStatus = ImprovementStatus.NOT_STARTED
    notes: str | None = Field(default=None, max_length=20_000)
    interview_id: str | None = None


class ImprovementAreaUpdate(_StrippedModel):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    status: ImprovementStatus | None = None
    notes: str | None = Field(default=None, max_length=20_000)
    interview_id: str | None = None


class ImprovementAreaView(BaseModel):
    id: str
    title: str
    status: ImprovementStatus
    notes: str | None
    interview_id: str | None
    interview_label: str | None
    created_at: datetime
    updated_at: datetime
