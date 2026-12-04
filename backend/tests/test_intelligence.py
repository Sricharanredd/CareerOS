from __future__ import annotations

import hashlib
import io

import docx
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.enums import AnalysisStatus
from app.db.models import AnalysisJob, AnalysisResult
from app.db.session import session_scope
from app.repositories import owner as owner_repo
from app.services.job_fit import assess, extract_requirements

RESUME_TEXT = (
    "Alex Doe - Backend Engineer\n"
    "Experience\n"
    "Built Python and FastAPI services on AWS. Led a team of four and improved p95 "
    "latency by 40 percent.\n"
    "Skills\n"
    "Python, FastAPI, MySQL, Docker\n"
    "Education\n"
    "B.Tech in Computer Science\n"
)
JD_TEXT = (
    "Senior Backend Engineer. Required: Python, FastAPI, Docker. Preferred: Kubernetes, "
    "Terraform. 5 or more years of experience. Bachelor's degree required. Hybrid role."
)


def _docx(text: str = RESUME_TEXT) -> bytes:
    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _setup(auth_client: TestClient, company: dict) -> tuple[str, str, str]:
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
    return resume["versions"][0]["id"], jd["id"], resume["id"]


def _application(auth_client: TestClient, company: dict, version_id: str, jd_id: str) -> dict:
    response = auth_client.post(
        "/api/v1/applications",
        json={
            "company_id": company["id"],
            "title": "Senior Backend Engineer",
            "jd_id": jd_id,
            "resume_version_id": version_id,
            "job_url": "https://example.com/jobs/1",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_extraction_splits_required_and_preferred():
    extracted = extract_requirements(JD_TEXT)
    required = {item.skill for item in extracted.required}
    preferred = {item.skill for item in extracted.preferred}
    assert {"Python", "FastAPI", "Docker"} <= required
    assert {"Kubernetes", "Terraform"} <= preferred
    assert not required & preferred
    assert extracted.source == "sections"
    assert extracted.experience_years == 5
    assert extracted.education_level == "bachelor"
    assert extracted.education_mentioned is True
    assert extracted.work_mode == "hybrid"
    # Every extracted skill carries a quoted line from the posting.
    assert all(item.evidence for item in extracted.required + extracted.preferred)


def test_extraction_without_sections_treats_skills_as_required():
    extracted = extract_requirements("We use Python and Docker every day.")
    assert {item.skill for item in extracted.required} == {"Python", "Docker"}
    assert extracted.preferred == []
    assert extracted.source == "whole_text"


def test_extracts_certifications_with_evidence():
    extracted = extract_requirements(
        "Required: Python. Certification: AWS Certified Solutions Architect. "
        "Nice to have: CKA certification."
    )
    assert extracted.certifications
    assert all(item.evidence for item in extracted.certifications)
    assert any("AWS Certified" in item.skill for item in extracted.certifications)


def test_user_confirmed_lists_win_over_text():
    extracted = extract_requirements(JD_TEXT, required_skills=["Go"], preferred_skills=["Rust"])
    assert [item.skill for item in extracted.required] == ["Go"]
    assert [item.skill for item in extracted.preferred] == ["Rust"]
    assert extracted.source == "mixed"
    assert extracted.required[0].evidence == "Listed by you: Go"


def test_match_classes_and_evidence():
    extracted = extract_requirements(JD_TEXT)
    fit, match = assess(
        title="Senior Backend Engineer", requirements=extracted, resume_text=RESUME_TEXT
    )
    by_skill = {item.skill: item for item in match.matches}
    assert by_skill["Python"].strength == "strong"
    assert by_skill["Python"].evidence and "Python" in by_skill["Python"].evidence
    assert by_skill["Docker"].strength in {"strong", "partial"}
    assert by_skill["Kubernetes"].strength == "missing"
    assert by_skill["Kubernetes"].requirement == "preferred"
    assert match.required_coverage is not None and match.required_coverage > 0.5
    assert "Kubernetes" in match.missing_keywords
    assert 0 <= fit.score <= 100
    weights = {category.key: category.weight for category in fit.categories}
    assert weights == {
        "required_skills": 0.55,
        "preferred_skills": 0.15,
        "experience": 0.15,
        "education": 0.10,
        "role_relevance": 0.05,
    }


def test_insufficient_evidence_never_invents_requirements():
    extracted = extract_requirements("")
    fit, match = assess(title="Senior Backend Engineer", requirements=extracted, resume_text="")
    assert extracted.required == [] and extracted.preferred == []
    assert fit.score is None
    assert fit.status == "insufficient_information"
    assert fit.missing_data == ["resume", "job_requirements"]
    assert match.score is None
    assert fit.eligibility == []


def test_missing_resume_is_scored_as_insufficient():
    extracted = extract_requirements(JD_TEXT)
    fit, match = assess(title="Senior Backend Engineer", requirements=extracted, resume_text="")
    assert fit.score is None
    assert fit.status == "insufficient_information"
    assert all(
        category.status == "insufficient_evidence"
        for category in fit.categories
        if category.key in {"required_skills", "preferred_skills"}
    )
    assert match.required_coverage is None


def test_role_words_alone_are_not_enough_for_a_fit_score():
    fit, match = assess(
        title="Senior Backend Engineer",
        requirements=extract_requirements(""),
        resume_text=RESUME_TEXT,
    )
    assert fit.score is None
    assert fit.status == "insufficient_information"
    assert "job_requirements" in fit.missing_data
    assert match.score is None


def test_assessment_endpoint_returns_job_fit(auth_client: TestClient, company: dict):
    version_id, jd_id, _resume_id = _setup(auth_client, company)
    response = auth_client.get(
        f"/api/v1/job-descriptions/{jd_id}/assessment",
        params={"resume_version_id": version_id},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["job"]["id"] == jd_id
    assert body["resume"]["id"] == version_id
    assert body["job_fit"]["score"] is not None
    assert body["resume_match"]["score"] is not None
    assert body["analyzer"] is None
    assert "not a prediction" in body["disclaimer"]


def test_assessment_requires_owner_scope(auth_client: TestClient, company: dict):
    version_id, jd_id, _resume_id = _setup(auth_client, company)
    with session_scope() as db:
        owner_repo.create_owner(
            db,
            email="other@careeros.dev",
            password_hash=hash_password("OtherPassword!2026"),
            full_name="Other",
        )
    login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "other@careeros.dev", "password": "OtherPassword!2026"},
    ).json()
    response = auth_client.get(
        f"/api/v1/job-descriptions/{jd_id}/assessment",
        params={"resume_version_id": version_id},
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert response.status_code == 404


def test_assessment_reads_analyzer_and_marks_jd_edits_stale(
    auth_client: TestClient, company: dict, owner: str
):
    version_id, jd_id, _resume_id = _setup(auth_client, company)
    jd_text_hash = hashlib.sha256(JD_TEXT.encode("utf-8")).hexdigest()
    with session_scope() as db:
        job = AnalysisJob(
            owner_id=owner,
            resume_version_id=version_id,
            jd_id=jd_id,
            jd_text=JD_TEXT,
            jd_text_hash=jd_text_hash,
            status=AnalysisStatus.SUCCEEDED,
            input_hash=hashlib.sha256(b"m2-analyzer").hexdigest(),
            provider="stub",
            model="stub-1",
            prompt_version="analysis-v1",
        )
        db.add(job)
        db.flush()
        db.add(
            AnalysisResult(
                job_id=job.id,
                score=72,
                summary="Existing analyzer result.",
                alignment_explanation="Kept as history.",
                findings_json=[],
            )
        )
    fresh = auth_client.get(
        f"/api/v1/job-descriptions/{jd_id}/assessment",
        params={"resume_version_id": version_id},
    ).json()
    assert fresh["analyzer"]["score"] == 72
    assert fresh["analyzer"]["is_stale"] is False

    update = auth_client.patch(
        f"/api/v1/job-descriptions/{jd_id}", json={"raw_text": JD_TEXT + " Updated posting."}
    )
    assert update.status_code == 200, update.text
    stale = auth_client.get(
        f"/api/v1/job-descriptions/{jd_id}/assessment",
        params={"resume_version_id": version_id},
    ).json()
    assert stale["analyzer"]["is_stale"] is True
    assert stale["analyzer"]["analysis_id"] == fresh["analyzer"]["analysis_id"]


def test_readiness_checklist_updates_and_scores(auth_client: TestClient, company: dict):
    version_id, jd_id, _resume_id = _setup(auth_client, company)
    application = _application(auth_client, company, version_id, jd_id)

    initial = auth_client.get(f"/api/v1/applications/{application['id']}/readiness")
    assert initial.status_code == 200, initial.text
    body = initial.json()
    states = {item["key"]: item["state"] for item in body["items"]}
    assert states["job_description"] == "completed"
    assert states["resume_selected"] == "completed"
    assert states["resume_current"] == "completed"
    assert states["job_url_saved"] == "completed"
    assert states["resume_tailored"] == "pending"
    assert 0 <= body["score"] < 100
    assert "Resume tailored to this role" in body["mandatory_missing"]

    marked = auth_client.patch(
        f"/api/v1/applications/{application['id']}/readiness",
        json={"item": "resume_tailored", "state": "completed"},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["score"] > body["score"]
    assert "Resume tailored to this role" not in marked.json()["mandatory_missing"]

    skipped = auth_client.patch(
        f"/api/v1/applications/{application['id']}/readiness",
        json={"item": "cover_letter", "state": "not_applicable"},
    )
    assert skipped.status_code == 200
    cover = next(item for item in skipped.json()["items"] if item["key"] == "cover_letter")
    assert cover["state"] == "not_applicable"
    assert skipped.json()["score"] > marked.json()["score"]


def test_deterministic_assessment_never_calls_a_provider(
    auth_client: TestClient, company: dict, monkeypatch
):
    version_id, jd_id, _resume_id = _setup(auth_client, company)

    def boom(*args, **kwargs):
        raise AssertionError("deterministic assessment must not call the AI provider")

    monkeypatch.setattr("app.ai.registry.get_provider", boom)
    response = auth_client.get(
        f"/api/v1/job-descriptions/{jd_id}/assessment",
        params={"resume_version_id": version_id},
    )
    assert response.status_code == 200, response.text
    assert response.json()["job_fit"]["score"] is not None


def test_readiness_rejects_derived_items_and_unknown_apps(auth_client: TestClient, company: dict):
    version_id, jd_id, _resume_id = _setup(auth_client, company)
    application = _application(auth_client, company, version_id, jd_id)
    derived = auth_client.patch(
        f"/api/v1/applications/{application['id']}/readiness",
        json={"item": "job_description", "state": "pending"},
    )
    assert derived.status_code == 409
    unknown = auth_client.patch(
        f"/api/v1/applications/{application['id']}/readiness",
        json={"item": "nope", "state": "pending"},
    )
    assert unknown.status_code == 404
    missing = auth_client.get("/api/v1/applications/does-not-exist/readiness")
    assert missing.status_code == 404


def test_readiness_flags_a_non_latest_resume_version(auth_client: TestClient, company: dict):
    version_id, jd_id, resume_id = _setup(auth_client, company)
    application = _application(auth_client, company, version_id, jd_id)
    resume_detail = auth_client.get(f"/api/v1/resumes/{resume_id}")
    assert resume_detail.status_code == 200
    resume_name = resume_detail.json()["name"]

    upload = auth_client.post(
        f"/api/v1/resumes/{resume_id}/versions",
        data={"label": "v2"},
        files={
            "file": (
                "backend-v2.docx",
                _docx(RESUME_TEXT + "\nExtra project detail.\n"),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert upload.status_code in {200, 201}, upload.text

    body = auth_client.get(f"/api/v1/applications/{application['id']}/readiness").json()
    current = next(item for item in body["items"] if item["key"] == "resume_current")
    assert current["state"] == "needs_review"
    assert resume_name
