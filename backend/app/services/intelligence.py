"""Deterministic M2 orchestration: job-fit assessment and application readiness.

No provider is contacted here. The optional AI analysis is read from the existing
Analyzer tables; if it is absent the assessment still works.
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, undefer

from app.core.errors import ConflictError, NotFoundError
from app.core.security import utcnow
from app.db.models import AnalysisJob, Application, JobDescription, Resume, ResumeVersion
from app.repositories import application as app_repo
from app.repositories import job as job_repo
from app.schemas.intelligence import (
    AnalyzerRef,
    Assessment,
    JobRef,
    Readiness,
    ReadinessItem,
    RequirementExtraction,
    ResumeRef,
)
from app.services import audit
from app.services.job_fit import assess, extract_requirements

DISCLAIMER = (
    "Deterministic keyword and evidence matching from the saved text. It is not a "
    "prediction of interview success and it never invents requirements. AI analysis, "
    "when present, is a separate optional result."
)

USER_MARKS = (
    "resume_tailored",
    "cover_letter",
    "referral_requested",
)
DERIVED_MARKS = ("job_description", "resume_selected", "resume_current", "job_url_saved")
MANDATORY = ("job_description", "resume_selected", "resume_tailored")


def assessment(
    db: Session,
    owner_id: str,
    jd_id: str,
    *,
    resume_version_id: str | None = None,
) -> Assessment:
    jd = job_repo.get(db, owner_id, jd_id)
    if jd is None:
        raise NotFoundError("That job description does not exist.", code="unknown_job")

    version = _load_version(db, owner_id, resume_version_id) if resume_version_id else None
    resume_text = (version.extracted_text or "") if version else ""
    requirements = extract_requirements(
        jd.raw_text or "",
        required_skills=jd.required_skills,
        preferred_skills=jd.preferred_skills,
        location=jd.location,
    )
    fit, match = assess(title=jd.title, requirements=requirements, resume_text=resume_text)
    analyzer = _analyzer(db, owner_id, jd, version)

    return Assessment(
        job=JobRef(
            id=jd.id,
            title=jd.title,
            company_name=jd.company.name if jd.company else None,
            location=jd.location,
        ),
        resume=(
            ResumeRef(
                id=version.id,
                resume_id=version.resume.id,
                resume_name=version.resume.name,
                version_no=version.version_no,
                label=version.label,
            )
            if version
            else None
        ),
        requirements=requirements,
        job_fit=fit,
        resume_match=match,
        analyzer=analyzer,
        disclaimer=DISCLAIMER,
    )


def requirements_for(jd: JobDescription) -> RequirementExtraction:
    """Exposed for tests and callers that already loaded a job description."""
    return extract_requirements(
        jd.raw_text or "",
        required_skills=jd.required_skills,
        preferred_skills=jd.preferred_skills,
        location=jd.location,
    )


def readiness(db: Session, owner_id: str, app_id: str) -> Readiness:
    application = app_repo.get(db, owner_id, app_id)
    if application is None:
        raise NotFoundError("Application not found.")
    return _readiness_view(db, application)


def update_readiness(db: Session, owner_id: str, app_id: str, item: str, state: str) -> Readiness:
    application = app_repo.get(db, owner_id, app_id)
    if application is None:
        raise NotFoundError("Application not found.")
    if item in DERIVED_MARKS:
        raise ConflictError(
            "This checklist item is calculated from the application and cannot be edited.",
            code="derived_readiness_item",
        )
    if item not in USER_MARKS:
        raise NotFoundError("Unknown checklist item.", code="unknown_readiness_item")

    stored = dict(application.readiness_json or {})
    marks = dict(stored.get("marks") or {})
    marks[item] = state
    stored["marks"] = marks
    stored["updated_at"] = utcnow().isoformat()
    application.readiness_json = stored
    db.flush()
    audit.record(
        db,
        owner_id=owner_id,
        action="application.readiness",
        entity="application",
        entity_id=application.id,
        detail=f"{item}:{state}",
    )
    return _readiness_view(db, application)


def _readiness_view(db: Session, application: Application) -> Readiness:
    stored = application.readiness_json or {}
    marks: dict[str, str] = stored.get("marks") or {}
    jd = application.job_description
    latest_resume_version = _latest_version_id(db, application.resume_version_id)

    items: list[ReadinessItem] = []

    def add(
        key: str,
        label: str,
        state: str,
        hint: str,
        *,
        mandatory: bool,
        editable: bool,
        action: str | None = None,
    ) -> None:
        items.append(
            ReadinessItem(
                key=key,
                label=label,
                state=state,  # type: ignore[arg-type]
                mandatory=mandatory,
                editable=editable,
                hint=hint,
                action=action,
            )
        )

    has_jd_text = bool(jd and ((jd.raw_text or "").strip() or jd.url))
    add(
        "job_description",
        "Job description saved",
        "completed" if has_jd_text else "pending",
        "Link the posting or paste its text so requirements can be checked."
        if not has_jd_text
        else "The posting text is saved.",
        mandatory=True,
        editable=False,
        action="job_description",
    )

    resume_selected = bool(application.resume_version_id)
    add(
        "resume_selected",
        "Resume version selected",
        "completed" if resume_selected else "pending",
        "Choose the resume version you are sending for this role."
        if not resume_selected
        else "A resume version is attached.",
        mandatory=True,
        editable=False,
        action="resume_selected",
    )

    if not resume_selected:
        resume_current_state, resume_current_hint = (
            "pending",
            "Select a resume version to check whether it is the latest.",
        )
    elif latest_resume_version and latest_resume_version != application.resume_version_id:
        resume_current_state = "needs_review"
        resume_current_hint = (
            "A newer version of this resume exists. Confirm you meant to send this one."
        )
    else:
        resume_current_state = "completed"
        resume_current_hint = "This is the latest version of the resume."
    add(
        "resume_current",
        "Latest resume version",
        resume_current_state,
        resume_current_hint,
        mandatory=False,
        editable=False,
        action="resume_selected",
    )

    add(
        "job_url_saved",
        "Application link saved",
        "completed" if application.job_url else "pending",
        "Save the posting URL for a one-click return."
        if not application.job_url
        else "The posting URL is saved.",
        mandatory=False,
        editable=False,
    )

    user_items = (
        (
            "resume_tailored",
            "Resume tailored to this role",
            True,
            "Adjust the summary and keywords for this posting, then confirm.",
        ),
        (
            "cover_letter",
            "Cover letter prepared",
            False,
            "Write or decide this role does not need one.",
        ),
        (
            "referral_requested",
            "Referral or contact identified",
            False,
            "Ask for a referral or identify a contact before applying.",
        ),
    )
    for key, label, mandatory, hint in user_items:
        add(
            key,
            label,
            marks.get(key, "pending"),  # type: ignore[arg-type]
            hint,
            mandatory=mandatory,
            editable=True,
        )

    applicable = [item for item in items if item.state != "not_applicable"]
    completed = [item for item in applicable if item.state == "completed"]
    score = round(100 * len(completed) / len(applicable)) if applicable else 100
    mandatory_missing = [
        item.label
        for item in items
        if item.mandatory and item.state not in {"completed", "not_applicable"}
    ]
    explanation = (
        "All preparation tasks are complete."
        if score == 100
        else f"{len(completed)} of {len(applicable)} applicable tasks complete."
        + (" Blocking: " + ", ".join(mandatory_missing) + "." if mandatory_missing else "")
    )
    updated_at = stored.get("updated_at")
    return Readiness(
        score=score,
        status="complete" if score == 100 else "in_progress",
        items=items,
        mandatory_missing=mandatory_missing,
        explanation=explanation,
        updated_at=datetime.fromisoformat(updated_at) if updated_at else None,
    )


def _analyzer(
    db: Session,
    owner_id: str,
    jd: JobDescription,
    version: ResumeVersion | None,
) -> AnalyzerRef | None:
    if version is None:
        return None
    job = db.scalar(
        select(AnalysisJob)
        .where(
            AnalysisJob.owner_id == owner_id,
            AnalysisJob.jd_id == jd.id,
            AnalysisJob.resume_version_id == version.id,
        )
        .order_by(AnalysisJob.created_at.desc())
        .limit(1)
    )
    if job is None:
        return None
    current_hash = hashlib.sha256((jd.raw_text or "").encode("utf-8")).hexdigest()
    return AnalyzerRef(
        analysis_id=job.id,
        status=str(job.status),
        score=job.result.score if job.result else None,
        is_stale=bool(job.jd_text_hash and job.jd_text_hash != current_hash),
        created_at=job.created_at,
    )


def _load_version(db: Session, owner_id: str, version_id: str) -> ResumeVersion:
    version = db.scalar(
        select(ResumeVersion)
        .join(Resume, ResumeVersion.resume_id == Resume.id)
        .options(joinedload(ResumeVersion.resume), undefer(ResumeVersion.extracted_text))
        .where(ResumeVersion.id == version_id, Resume.owner_id == owner_id)
    )
    if version is None:
        raise NotFoundError("That resume version does not exist.", code="unknown_resume_version")
    return version


def _latest_version_id(db: Session, version_id: str | None) -> str | None:
    if not version_id:
        return None
    resume_id = db.scalar(select(ResumeVersion.resume_id).where(ResumeVersion.id == version_id))
    if not resume_id:
        return None
    return db.scalar(
        select(ResumeVersion.id)
        .where(ResumeVersion.resume_id == resume_id)
        .order_by(ResumeVersion.version_no.desc())
        .limit(1)
    )
