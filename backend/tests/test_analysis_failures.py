from __future__ import annotations

import io

import docx
from fastapi.testclient import TestClient

from app.ai.base import ProviderSchemaError
from app.ai.output import AnalysisOutput, Finding
from app.db.models import AnalysisJob
from app.db.session import session_scope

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


class SchemaFailureProvider:
    name = "stub-fail"
    model = "stub-fail-1"

    def analyze(self, request):
        raise ProviderSchemaError(
            "The AI response did not match the required analysis structure. Retry the analysis.",
            diagnostics={
                "stage": "schema",
                "raw_chars": 120,
                "issue_count": 1,
                "issues": [{"loc": "findings", "type": "missing"}],
            },
        )


class SuccessProvider:
    name = "stub-success"
    model = "stub-success-1"

    def analyze(self, request):
        return AnalysisOutput(
            score=74,
            summary="Good core-stack overlap; Kubernetes is not evidenced.",
            alignment_explanation="Python, FastAPI, MySQL and Docker appear in both documents.",
            findings=[
                Finding(
                    kind="resume_evidence",
                    category="matched_skill",
                    label="Python APIs",
                    detail="The resume shows production Python API work.",
                    evidence="Five years building Python APIs with FastAPI, MySQL and Docker on AWS.",
                )
            ],
        )


def test_schema_failure_persists_safe_diagnostics_and_no_result(
    auth_client: TestClient, company: dict, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)

    from app.services import analysis as analysis_service

    monkeypatch.setattr(analysis_service, "get_provider", lambda: SchemaFailureProvider())

    response = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )
    assert response.status_code == 201, response.text
    body = auth_client.get(f"/api/v1/analyses/{response.json()['id']}").json()
    assert body["status"] == "failed"
    assert body["error_code"] == "invalid_schema"
    assert body["retryable"] is True
    assert "Retry" in body["error_message"]

    with session_scope() as db:
        job = db.get(AnalysisJob, body["id"])
        assert job is not None
        assert job.result is None
        meta = job.error_meta_json
        assert meta["stage"] == "schema"
        assert meta["provider"] == "stub-fail"
        assert meta["model"] == "stub-fail-1"
        assert meta["attempts"] == 1
        assert meta["issues"] == [{"loc": "findings", "type": "missing"}]


def test_failed_submission_is_reused_not_duplicated(
    auth_client: TestClient, company: dict, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)

    from app.services import analysis as analysis_service

    monkeypatch.setattr(analysis_service, "get_provider", lambda: SchemaFailureProvider())

    first = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )
    second = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert auth_client.get("/api/v1/analyses").json()["total"] == 1


def test_retry_reuses_the_failed_job_and_succeeds(
    auth_client: TestClient, company: dict, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)

    from app.services import analysis as analysis_service

    monkeypatch.setattr(analysis_service, "get_provider", lambda: SchemaFailureProvider())
    created = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )
    failed = auth_client.get(f"/api/v1/analyses/{created.json()['id']}").json()
    assert failed["status"] == "failed"

    monkeypatch.setattr(analysis_service, "get_provider", lambda: SuccessProvider())
    retried = auth_client.post(f"/api/v1/analyses/{failed['id']}/retry")
    assert retried.status_code == 200, retried.text
    body = auth_client.get(f"/api/v1/analyses/{failed['id']}").json()

    assert body["id"] == failed["id"]
    assert body["status"] == "succeeded"
    assert body["attempts"] == 2
    assert body["error_code"] is None
    assert body["result"]["score"] == 74
    assert auth_client.get("/api/v1/analyses").json()["total"] == 1

    with session_scope() as db:
        job = db.get(AnalysisJob, failed["id"])
        assert job is not None
        assert job.error_meta_json is None


def test_retry_rejects_a_succeeded_job(
    auth_client: TestClient, company: dict, monkeypatch
):
    version_id, jd_id = _setup(auth_client, company)

    from app.services import analysis as analysis_service

    monkeypatch.setattr(analysis_service, "get_provider", lambda: SuccessProvider())
    done = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )
    assert done.status_code == 201
    detail = auth_client.get(f"/api/v1/analyses/{done.json()['id']}").json()
    assert detail["status"] == "succeeded"

    retried = auth_client.post(f"/api/v1/analyses/{detail['id']}/retry")
    assert retried.status_code == 409
    assert retried.json()["error"]["code"] == "not_retryable"


def test_configuration_failure_is_not_offered_as_retryable(
    auth_client: TestClient, company: dict
):
    version_id, jd_id = _setup(auth_client, company)
    response = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )

    body = auth_client.get(f"/api/v1/analyses/{response.json()['id']}").json()
    assert body["status"] == "failed"
    assert body["error_code"] == "ai_not_configured"
    assert body["retryable"] is False

    retried = auth_client.post(f"/api/v1/analyses/{body['id']}/retry")
    assert retried.status_code == 409
    assert retried.json()["error"]["code"] == "not_retryable"
