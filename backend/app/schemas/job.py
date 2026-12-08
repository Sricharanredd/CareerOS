from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.enums import EmploymentType, WorkMode
from app.schemas.common import ORMModel


class CompanyRef(ORMModel):
    id: str
    name: str


class JobDescriptionCreate(BaseModel):
    company_id: str
    title: str = Field(min_length=1, max_length=250)
    location: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=1000)
    raw_text: str = Field(default="", max_length=200_000)
    notes: str | None = Field(default=None, max_length=20_000)
    seniority: str | None = Field(default=None, max_length=64)
    employment_type: str | None = Field(default=None, max_length=32)
    required_skills: list[str] | None = None
    preferred_skills: list[str] | None = None
    responsibilities: list[str] | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Job title is required.")
        return value

    @field_validator("required_skills", "preferred_skills", "responsibilities")
    @classmethod
    def _clean_list(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [item.strip() for item in value if item and item.strip()]
        return cleaned or None


class JobDescriptionUpdate(BaseModel):
    # PATCH accepts only these editable columns; unknown keys are a 422, not silently ignored.
    model_config = ConfigDict(extra="forbid")

    company_id: str | None = Field(default=None, min_length=1)
    title: str | None = Field(default=None, min_length=1, max_length=250)
    location: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=1000)
    raw_text: str | None = Field(default=None, max_length=200_000)
    notes: str | None = Field(default=None, max_length=20_000)
    seniority: str | None = Field(default=None, max_length=64)
    employment_type: str | None = Field(default=None, max_length=32)
    required_skills: list[str] | None = None
    preferred_skills: list[str] | None = None
    responsibilities: list[str] | None = None

    @field_validator("company_id")
    @classmethod
    def _company_id(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("company_id cannot be cleared.")
        value = value.strip()
        if not value:
            raise ValueError("company_id cannot be empty.")
        return value

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Job title cannot be cleared.")
        value = " ".join(value.split())
        if not value:
            raise ValueError("Job title is required.")
        return value

    @field_validator("raw_text", mode="before")
    @classmethod
    def _raw_text_not_null(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("raw_text cannot be cleared.")
        return value

    @field_validator("required_skills", "preferred_skills", "responsibilities")
    @classmethod
    def _clean_list(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [item.strip() for item in value if item and item.strip()]
        return cleaned or None


class JobDescriptionExtraction(BaseModel):
    location: str | None = None
    work_mode: WorkMode | None = None
    employment_type: EmploymentType | None = None
    experience_years: int | None = None
    experience_evidence: str | None = None
    education_level: str | None = None
    education: str | None = None
    certifications: list[str] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)


class JobDescriptionExtractRequest(BaseModel):
    raw_text: str = Field(min_length=1, max_length=200_000)


class JobDescriptionView(ORMModel):
    id: str
    title: str
    location: str | None
    url: str | None
    raw_text: str
    structured_json: dict[str, Any] | None = None
    seniority: str | None
    employment_type: str | None
    required_skills: list[str] | None
    preferred_skills: list[str] | None
    responsibilities: list[str] | None
    notes: str | None
    source_file_id: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    company: CompanyRef


class JobDescriptionListItem(ORMModel):
    id: str
    title: str
    location: str | None
    seniority: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    company: CompanyRef
    text_chars: int = 0


class TextExtractionResponse(BaseModel):
    text: str
    chars: int
    mime: str
    original_name: str
