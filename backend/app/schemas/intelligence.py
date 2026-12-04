"""Contracts for M2 deterministic job-fit, resume-match and readiness."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

MatchStrength = Literal["strong", "partial", "missing", "insufficient"]
CategoryStatus = Literal["scored", "not_specified", "insufficient_evidence"]
FitStatus = Literal["ok", "insufficient_information"]
EducationLevel = Literal["none", "associate", "bachelor", "master", "doctorate"]
ReadinessState = Literal["completed", "pending", "needs_review", "not_applicable"]
ReadinessMark = Literal["completed", "pending", "not_applicable"]


class SkillRef(BaseModel):
    skill: str
    evidence: str | None = None


class SkillMatch(BaseModel):
    skill: str
    requirement: Literal["required", "preferred"] | None = None
    strength: MatchStrength
    evidence: str | None = None
    source_section: str | None = None


class RequirementExtraction(BaseModel):
    source: Literal["sections", "whole_text", "user_confirmed", "mixed"]
    required: list[SkillRef]
    preferred: list[SkillRef]
    experience_years: int | None
    experience_evidence: str | None
    education_level: EducationLevel
    education_evidence: str | None
    education_mentioned: bool
    certifications: list[SkillRef]
    location: str | None
    work_mode: str | None
    salary_mentions: list[str]
    responsibilities: list[str]


class CategoryScore(BaseModel):
    key: str
    label: str
    weight: float
    status: CategoryStatus
    score: float | None
    detail: str


class EligibilityConcern(BaseModel):
    kind: Literal["experience", "education"]
    status: Literal["satisfied", "needs_review", "missing"]
    detail: str


class JobFit(BaseModel):
    score: int | None
    status: FitStatus
    categories: list[CategoryScore]
    matches: list[SkillMatch]
    eligibility: list[EligibilityConcern]
    recommendation: str
    explanation: str
    missing_data: list[str]


class SectionSuggestion(BaseModel):
    title: str
    detail: str


class ResumeMatch(BaseModel):
    score: int | None
    status: FitStatus
    required_coverage: float | None
    preferred_coverage: float | None
    matches: list[SkillMatch]
    missing_keywords: list[str]
    sections_to_improve: list[SectionSuggestion]
    explanation: str
    missing_data: list[str]


class JobRef(BaseModel):
    id: str
    title: str
    company_name: str | None
    location: str | None


class ResumeRef(BaseModel):
    id: str
    resume_id: str
    resume_name: str
    version_no: int
    label: str | None


class AnalyzerRef(BaseModel):
    analysis_id: str
    status: str
    score: int | None
    is_stale: bool
    created_at: datetime


class Assessment(BaseModel):
    job: JobRef
    resume: ResumeRef | None
    requirements: RequirementExtraction
    job_fit: JobFit
    resume_match: ResumeMatch
    analyzer: AnalyzerRef | None
    disclaimer: str


class ReadinessItem(BaseModel):
    key: str
    label: str
    state: ReadinessState
    mandatory: bool
    editable: bool
    hint: str
    action: str | None


class Readiness(BaseModel):
    score: int
    status: Literal["complete", "in_progress"]
    items: list[ReadinessItem]
    mandatory_missing: list[str]
    explanation: str
    updated_at: datetime | None


class ReadinessUpdate(BaseModel):
    item: str
    state: ReadinessMark
