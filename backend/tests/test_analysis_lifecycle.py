"""Background-job lifecycle races: cancel, delete and late provider results."""

from __future__ import annotations

import io

import docx
from fastapi.testclient import TestClient

from app.ai.base import ProviderTimeout
from app.ai.output import AnalysisOutput, Finding
from app.core.security import utcnow
from app.db.enums import AnalysisStatus
from app.db.models import AnalysisJob
from app.db.session import session_scope
from app.schemas.analysis import AnalysisSubmit
from app.services import analysis as service

RESUME_TEXT = (
    "Alex Doe — Backend Engineer\n"
    "Five years building Python APIs with FastAPI, MySQL and Docker on AWS. Led a small "
    "team, owned migrations, and improved p95 latency by 40 percent. Comfortable with "
    "GitHub Actions, on-call ownership and incident review.\n"
)
JD_TEXT = (
    "Senior Backend Engineer. Build Python and FastAPI services, own MySQL schemas, and "
    "operate Docker workloads on AWS. Required: Python, FastAPI, MySQL, Docker. Preferred: "
    "Kubernetes, Terraform. Five or more years of experience.\n"
)


def _docx() -> bytes:
    document = docx.Document()
    for line in RESUME_TEXT.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _setup(auth_client: TestClient, company: dict) -> tuple[str, str]:
    resume = auth_client.post(
        "/api/v1/resumes",
        data={"name": "Backend", "label": "v1"},
        files={
            "file": (
                "backend.docx",
                _docx(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    ).json()
    jd = auth_client.post(
        "/api/v1/job-descriptions",
        json={"company_id": company["id"], "title": "Senior Backend Engineer", "raw_text": JD_TEXT},
    ).json()
    return resume["versions"][0]["id"], jd["id"]


class _Provider:
    name = "stub"
    model = "stub-1"


class DeleteOnAnalyze(_Provider):
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id

    def analyze(self, request):
        with session_scope() as db:
            job = db.get(AnalysisJob, self.job_id)
            if job is not None:
                db.delete(job)
        return _output()


class CancelThenFail(_Provider):
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id

    def analyze(self, request):
        _mark_cancelled(self.job_id)
        raise ProviderTimeout("The provider timed out.")


class CancelThenSucceed(_Provider):
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id

    def analyze(self, request):
        _mark_cancelled(self.job_id)
        return _output()


def _output() -> AnalysisOutput:
    return AnalysisOutput(
        score=74,
        summary="Good core-stack overlap.",
        alignment_explanation="Python, FastAPI, MySQL and Docker appear in both documents.",
        findings=[
            Finding(
                kind="resume_evidence",
                category="matched_skill",
                label="Python APIs",
                detail="Production Python API work is evidenced.",
            )
        ],
    )


def _mark_cancelled(job_id: str) -> None:
    with session_scope() as db:
        job = db.get(AnalysisJob, job_id)
        assert job is not None
        job.status = AnalysisStatus.CANCELLED
        job.finished_at = utcnow()


def _queued_job(owner: str, version_id: str, jd_id: str, monkeypatch) -> str:
    monkeypatch.setattr(service, "get_provider", lambda: _Provider())
    with session_scope() as db:
        job, created = service.submit(
            db, owner, AnalysisSubmit(resume_version_id=version_id, jd_id=jd_id)
        )
        assert created is True
        return job.id


def test_success_after_job_deleted_mid_flight_does_not_resurrect_it(
    auth_client: TestClient, company: dict, owner: str, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)
    job_id = _queued_job(owner, version_id, jd_id, monkeypatch)

    monkeypatch.setattr(service, "get_provider", lambda: DeleteOnAnalyze(job_id))
    service.run(job_id)

    with session_scope() as db:
        assert db.get(AnalysisJob, job_id) is None


def test_cancel_wins_over_a_late_provider_failure(
    auth_client: TestClient, company: dict, owner: str, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)
    job_id = _queued_job(owner, version_id, jd_id, monkeypatch)

    monkeypatch.setattr(service, "get_provider", lambda: CancelThenFail(job_id))
    service.run(job_id)

    with session_scope() as db:
        job = db.get(AnalysisJob, job_id)
        assert job is not None
        assert job.status == AnalysisStatus.CANCELLED
        assert job.error_code is None
        assert job.result is None


def test_cancel_wins_over_a_late_provider_success(
    auth_client: TestClient, company: dict, owner: str, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)
    job_id = _queued_job(owner, version_id, jd_id, monkeypatch)

    monkeypatch.setattr(service, "get_provider", lambda: CancelThenSucceed(job_id))
    service.run(job_id)

    with session_scope() as db:
        job = db.get(AnalysisJob, job_id)
        assert job is not None
        assert job.status == AnalysisStatus.CANCELLED
        assert job.result is None
