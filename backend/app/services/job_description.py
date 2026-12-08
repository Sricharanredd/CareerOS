from __future__ import annotations

import logging
import re

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.security import utcnow
from app.db.enums import EmploymentType, FileKind, WorkMode
from app.db.models import FileObject, JobDescription
from app.repositories import company as company_repo
from app.repositories import job as job_repo
from app.schemas.job import JobDescriptionCreate, JobDescriptionExtraction, JobDescriptionUpdate
from app.services import job_fit, storage

MIN_USEFUL_CHARS = 80

logger = logging.getLogger("careeros.jobs")

_LOCATION_LINE = re.compile(
    r"^\s*(?:location|based in|office location)\s*[:\-]\s*(.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_INTERNSHIP = re.compile(r"\bintern(?:ship|s)?\b", re.IGNORECASE)
_CONTRACT = re.compile(r"\bcontract(?:or)?\b|\bfreelance\b|\bfixed[- ]term\b", re.IGNORECASE)
_PART_TIME = re.compile(r"\bpart[- ]time\b", re.IGNORECASE)
_FULL_TIME = re.compile(r"\bfull[- ]time\b|\bpermanent\b", re.IGNORECASE)
_WORK_MODES = {
    "remote": WorkMode.REMOTE,
    "hybrid": WorkMode.HYBRID,
    "on_site": WorkMode.ONSITE,
    "onsite": WorkMode.ONSITE,
}


def extract(raw_text: str) -> JobDescriptionExtraction:
    """Deterministic extraction from posting text. Empty when the text has no signal."""
    text = (raw_text or "").strip()
    if not text:
        return JobDescriptionExtraction()

    location = _location(text)
    requirements = job_fit.extract_requirements(text, location=location)
    return JobDescriptionExtraction(
        location=location,
        work_mode=_WORK_MODES.get(requirements.work_mode or ""),
        employment_type=_employment_type(text),
        experience_years=requirements.experience_years,
        experience_evidence=requirements.experience_evidence,
        education_level=(
            requirements.education_level if requirements.education_mentioned else None
        ),
        education=requirements.education_evidence if requirements.education_mentioned else None,
        certifications=[item.skill for item in requirements.certifications],
        required_skills=[item.skill for item in requirements.required],
        preferred_skills=[item.skill for item in requirements.preferred],
        responsibilities=requirements.responsibilities,
    )


def _location(text: str) -> str | None:
    match = _LOCATION_LINE.search(text)
    return match.group(1).strip()[:200] if match else None


def _employment_type(text: str) -> EmploymentType | None:
    if _INTERNSHIP.search(text):
        return EmploymentType.INTERNSHIP
    if _CONTRACT.search(text):
        return EmploymentType.CONTRACT
    if _PART_TIME.search(text):
        return EmploymentType.PART_TIME
    if _FULL_TIME.search(text):
        return EmploymentType.FULL_TIME
    return None


def create_manual(db: Session, owner_id: str, payload: JobDescriptionCreate) -> JobDescription:
    _require_company(db, owner_id, payload.company_id)
    if not payload.raw_text.strip():
        raise UnprocessableError(
            "Paste the job description text or upload a file so the JD can be analyzed."
        )
    extracted = extract(payload.raw_text)
    provided = payload.model_fields_set
    return job_repo.create(
        db,
        owner_id=owner_id,
        company_id=payload.company_id,
        title=payload.title,
        location=payload.location if "location" in provided else extracted.location,
        url=payload.url,
        raw_text=payload.raw_text.strip(),
        seniority=payload.seniority,
        employment_type=(
            payload.employment_type if "employment_type" in provided else extracted.employment_type
        ),
        required_skills=(
            payload.required_skills
            if "required_skills" in provided
            else (extracted.required_skills or None)
        ),
        preferred_skills=(
            payload.preferred_skills
            if "preferred_skills" in provided
            else (extracted.preferred_skills or None)
        ),
        responsibilities=(
            payload.responsibilities
            if "responsibilities" in provided
            else (extracted.responsibilities or None)
        ),
        notes=payload.notes,
        source_file_id=None,
        structured_json=extracted.model_dump(mode="json"),
    )


def create_from_file(
    db: Session, owner_id: str, *, company_id: str, title: str, upload: UploadFile
) -> tuple[JobDescription, int]:
    _require_company(db, owner_id, company_id)
    title = _clean_title(title)
    file_object, payload = storage.save_upload(
        db, owner_id=owner_id, kind=FileKind.JOB_DESCRIPTION, upload=upload
    )
    try:
        text = storage.extract_text(file_object, payload)
    except Exception:
        storage.delete_file(file_object)
        raise
    if len(text) < MIN_USEFUL_CHARS:
        storage.delete_file(file_object)
        raise UnprocessableError(
            "No usable text was found in that file. Scanned PDFs are not supported; paste the "
            "text manually instead.",
            details={"extracted_chars": len(text)},
        )
    extracted = extract(text)
    jd = job_repo.create(
        db,
        owner_id=owner_id,
        company_id=company_id,
        title=title,
        location=extracted.location,
        url=None,
        raw_text=text,
        seniority=None,
        employment_type=extracted.employment_type,
        required_skills=extracted.required_skills or None,
        preferred_skills=extracted.preferred_skills or None,
        responsibilities=extracted.responsibilities or None,
        notes=None,
        source_file_id=file_object.id,
        structured_json=extracted.model_dump(mode="json"),
    )
    return jd, len(text)


def update(db: Session, owner_id: str, jd_id: str, payload: JobDescriptionUpdate) -> JobDescription:
    jd = get(db, owner_id, jd_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("company_id"):
        _require_company(db, owner_id, data["company_id"])
    for field, value in data.items():
        setattr(jd, field, value)
    if "raw_text" in data and data["raw_text"] is not None:
        extracted = extract(data["raw_text"])
        jd.structured_json = extracted.model_dump(mode="json") if data["raw_text"].strip() else None
    db.flush()
    return jd


def get(db: Session, owner_id: str, jd_id: str) -> JobDescription:
    jd = job_repo.get(db, owner_id, jd_id)
    if jd is None:
        raise NotFoundError("Job description not found.")
    return jd


def archive(db: Session, owner_id: str, jd_id: str, archived: bool) -> JobDescription:
    jd = get(db, owner_id, jd_id)
    jd.archived_at = utcnow() if archived else None
    db.flush()
    return jd


def delete(db: Session, owner_id: str, jd_id: str) -> None:
    jd = get(db, owner_id, jd_id)
    used = job_repo.application_count(db, jd.id)
    if used:
        raise ConflictError(
            "This job description is linked to applications. Archive it instead of deleting.",
            code="in_use",
            details={"applications": used},
        )
    source_file = db.get(FileObject, jd.source_file_id) if jd.source_file_id else None
    db.delete(jd)
    db.flush()

    # The upload only exists for this JD (1:1), so deletion must not leave it behind.
    if source_file is None:
        return
    db.delete(source_file)
    db.flush()
    # Commit before unlinking so a rollback cannot leave the JD file row pointing at
    # a file that is already gone.
    db.commit()
    try:
        storage.delete_file(source_file)
    except OSError:
        logger.warning("could not remove stored file", extra={"file_id": source_file.id})


def _require_company(db: Session, owner_id: str, company_id: str) -> None:
    from app.core.errors import UnprocessableError as Invalid

    if company_repo.get(db, owner_id, company_id) is None:
        raise Invalid("Select a company that belongs to this account.", code="invalid_company")


def _clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise UnprocessableError("Job title is required.", code="invalid_title")
    return cleaned
