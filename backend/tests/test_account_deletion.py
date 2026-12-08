"""Account deletion integrity (M6.4).

Deletion must remove every owner-owned row and the stored files, without relying on MySQL's
cascade ordering, and a failure before commit must roll everything back.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.enums import (
    AnalysisStatus,
    ApplicationStatus,
    EventType,
    FileKind,
    FollowUpChannel,
    FollowUpStatus,
    ImprovementStatus,
    InterviewOutcome,
    InterviewType,
    QuestionCategory,
    TaskPriority,
    TaskStatus,
)
from app.db.models import (
    AnalysisJob,
    AnalysisResult,
    Application,
    ApplicationEvent,
    AuthSession,
    Company,
    FileObject,
    FollowUp,
    ImprovementArea,
    Interview,
    InterviewChecklistItem,
    InterviewQuestion,
    JobDescription,
    Owner,
    Resume,
    ResumeVersion,
    Task,
    TimeEntry,
)
from app.db.session import session_scope
from app.services import auth as auth_service
from app.services import storage
from tests.conftest import OWNER_PASSWORD

SYNTHETIC_PASSWORD = "SyntheticPass!2026"


def _owner(db, email: str) -> Owner:
    owner = Owner(email=email, password_hash=hash_password(SYNTHETIC_PASSWORD))
    db.add(owner)
    db.flush()
    return owner


def _file(db, owner: Owner, key: str) -> FileObject:
    path = get_settings().storage_path / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"synthetic")
    obj = FileObject(
        owner_id=owner.id,
        storage_key=key,
        original_name="synthetic.txt",
        mime="text/plain",
        size_bytes=9,
        sha256="a" * 64,
        kind=FileKind.RESUME,
    )
    db.add(obj)
    db.flush()
    return obj


def _resume_with_version(db, owner: Owner, key: str = "resume/test.txt") -> ResumeVersion:
    file_obj = _file(db, owner, key)
    resume = Resume(owner_id=owner.id, name="Synthetic resume")
    db.add(resume)
    db.flush()
    version = ResumeVersion(
        resume_id=resume.id, file_id=file_obj.id, version_no=1, extracted_text="synthetic"
    )
    db.add(version)
    db.flush()
    resume.current_version_id = version.id
    return version


def _company(db, owner: Owner, name: str = "Synthetic Co") -> Company:
    company = Company(owner_id=owner.id, name=name)
    db.add(company)
    db.flush()
    return company


def _application(db, owner: Owner, company: Company, **extra) -> Application:
    application = Application(
        owner_id=owner.id,
        company_id=company.id,
        title="Synthetic role",
        status=ApplicationStatus.APPLIED,
        applied_on=date(2026, 11, 1),
        **extra,
    )
    db.add(application)
    db.flush()
    return application


def _combined_dataset(db, owner: Owner) -> None:
    version = _resume_with_version(db, owner, "resume/combined.txt")
    company = _company(db, owner, "Combined Co")
    jd = JobDescription(
        owner_id=owner.id,
        company_id=company.id,
        title="Backend Engineer",
        raw_text="synthetic jd",
    )
    db.add(jd)
    db.flush()
    application = _application(db, owner, company, jd_id=jd.id, resume_version_id=version.id)
    db.add_all(
        [
            ApplicationEvent(application_id=application.id, type=EventType.STATUS_CHANGE),
            FollowUp(
                application_id=application.id,
                due_on=date(2026, 11, 10),
                channel=FollowUpChannel.EMAIL,
                status=FollowUpStatus.PENDING,
            ),
        ]
    )
    interview = Interview(
        application_id=application.id,
        round_no=1,
        type=InterviewType.VIDEO,
        scheduled_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(days=3),
        outcome=InterviewOutcome.PENDING,
    )
    db.add(interview)
    db.flush()
    db.add_all(
        [
            InterviewChecklistItem(interview_id=interview.id, label="Prepare"),
            InterviewQuestion(
                owner_id=owner.id,
                interview_id=interview.id,
                category=QuestionCategory.GENERAL,
                prompt="Tell me about yourself.",
            ),
            ImprovementArea(
                owner_id=owner.id,
                interview_id=interview.id,
                title="System design",
                status=ImprovementStatus.NOT_STARTED,
            ),
        ]
    )
    task = Task(
        owner_id=owner.id,
        application_id=application.id,
        title="Follow up",
        priority=TaskPriority.MEDIUM,
        status=TaskStatus.TODO,
    )
    db.add(task)
    db.flush()
    db.add(
        TimeEntry(
            owner_id=owner.id,
            task_id=task.id,
            started_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )
    job = AnalysisJob(
        owner_id=owner.id,
        resume_version_id=version.id,
        jd_id=jd.id,
        status=AnalysisStatus.SUCCEEDED,
        input_hash="b" * 64,
        provider="cloudflare",
        model="synthetic",
        prompt_version="test",
    )
    db.add(job)
    db.flush()
    db.add(
        AnalysisResult(
            job_id=job.id,
            score=80,
            summary="Synthetic",
            alignment_explanation="Synthetic",
            findings_json=[],
        )
    )
    db.add(
        AuthSession(
            owner_id=owner.id,
            refresh_hash="c" * 64,
            family_id="family",
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1),
        )
    )
    db.flush()


def _delete(owner_email: str) -> None:
    with session_scope() as db:
        owner = db.scalar(select(Owner).where(Owner.email == owner_email))
        assert owner is not None
        auth_service.delete_account(db, owner, password=SYNTHETIC_PASSWORD, confirmation="DELETE")


def _count(model) -> int:
    with session_scope() as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def test_delete_owner_with_no_related_records():
    with session_scope() as db:
        _owner(db, "empty@example.test")

    _delete("empty@example.test")

    assert _count(Owner) == 0


def test_delete_owner_with_resumes_and_versions():
    with session_scope() as db:
        owner = _owner(db, "resume@example.test")
        _resume_with_version(db, owner)
    stored = get_settings().storage_path / "resume/test.txt"
    assert stored.exists()

    _delete("resume@example.test")

    assert _count(Owner) == 0
    assert _count(Resume) == 0
    assert _count(ResumeVersion) == 0
    assert _count(FileObject) == 0
    assert not stored.exists()


def test_delete_owner_with_applications_and_companies():
    with session_scope() as db:
        owner = _owner(db, "apps@example.test")
        company = _company(db, owner)
        _application(db, owner, company)

    _delete("apps@example.test")

    assert _count(Owner) == 0
    assert _count(Company) == 0
    assert _count(Application) == 0


def test_delete_owner_with_interviews_and_analysis_records():
    with session_scope() as db:
        owner = _owner(db, "interviews@example.test")
        version = _resume_with_version(db, owner, "resume/interview.txt")
        company = _company(db, owner)
        application = _application(db, owner, company, resume_version_id=version.id)
        interview = Interview(
            application_id=application.id,
            scheduled_at=datetime(2026, 12, 10, 10, 0, 0),
        )
        db.add(interview)
        db.flush()
        db.add(InterviewChecklistItem(interview_id=interview.id, label="Prepare"))
        job = AnalysisJob(
            owner_id=owner.id,
            resume_version_id=version.id,
            status=AnalysisStatus.SUCCEEDED,
            input_hash="d" * 64,
            provider="cloudflare",
            model="synthetic",
            prompt_version="test",
        )
        db.add(job)
        db.flush()
        db.add(
            AnalysisResult(
                job_id=job.id,
                score=70,
                summary="Synthetic",
                alignment_explanation="Synthetic",
                findings_json=[],
            )
        )

    _delete("interviews@example.test")

    assert _count(Owner) == 0
    assert _count(Interview) == 0
    assert _count(InterviewChecklistItem) == 0
    assert _count(AnalysisJob) == 0
    assert _count(AnalysisResult) == 0


def test_delete_owner_with_combined_data_and_other_owner_preserved():
    with session_scope() as db:
        owner = _owner(db, "combined@example.test")
        _combined_dataset(db, owner)
        other = _owner(db, "other@example.test")
        other_company = _company(db, other, "Other Co")
        _application(db, other, other_company)

    _delete("combined@example.test")

    assert _count(Owner) == 1
    with session_scope() as db:
        remaining = db.scalar(select(Owner))
        assert remaining is not None
        assert remaining.email == "other@example.test"
        other_company = db.scalar(select(Company))
        assert other_company is not None and other_company.name == "Other Co"
        assert db.scalar(select(func.count()).select_from(Application)) == 1
        assert db.scalar(select(func.count()).select_from(Resume)) == 0
        assert db.scalar(select(func.count()).select_from(FileObject)) == 0
        assert db.scalar(select(func.count()).select_from(Interview)) == 0
        assert db.scalar(select(func.count()).select_from(Task)) == 0
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0
    assert not (get_settings().storage_path / "resume/combined.txt").exists()


def test_commit_failure_rolls_back_and_keeps_files(monkeypatch: pytest.MonkeyPatch):
    with session_scope() as db:
        owner = _owner(db, "rollback@example.test")
        _resume_with_version(db, owner, "resume/rollback.txt")
    stored = get_settings().storage_path / "resume/rollback.txt"
    assert stored.exists()

    def explode(_session) -> None:
        raise RuntimeError("simulated commit failure")

    with monkeypatch.context() as patched:
        patched.setattr(Session, "commit", explode)
        with pytest.raises(RuntimeError):
            _delete("rollback@example.test")

    assert _count(Owner) == 1
    assert _count(Resume) == 1
    assert _count(ResumeVersion) == 1
    assert _count(FileObject) == 1
    assert stored.exists()


def test_file_cleanup_failure_keeps_committed_deletion(monkeypatch: pytest.MonkeyPatch):
    with session_scope() as db:
        owner = _owner(db, "cleanup@example.test")
        _resume_with_version(db, owner, "resume/cleanup.txt")
    stored = get_settings().storage_path / "resume/cleanup.txt"
    assert stored.exists()

    def explode(_file_object: FileObject) -> None:
        raise OSError("simulated disk failure")

    monkeypatch.setattr(storage, "delete_file", explode)

    _delete("cleanup@example.test")

    assert _count(Owner) == 0
    assert _count(FileObject) == 0
    assert stored.exists()


def test_delete_account_endpoint_removes_related_records(auth_client: TestClient, owner: str):
    with session_scope() as db:
        company = _company(db, db.get(Owner, owner), "Endpoint Co")
        _application(db, db.get(Owner, owner), company)

    response = auth_client.post(
        "/api/v1/auth/delete-account",
        json={"password": OWNER_PASSWORD, "confirmation": "DELETE"},
    )

    assert response.status_code == 204
    assert _count(Owner) == 0
    assert _count(Company) == 0
    assert _count(Application) == 0
