from __future__ import annotations

from fastapi.testclient import TestClient

JD_TEXT = (
    "Senior Backend Engineer\n"
    "Location: Remote — India\n"
    "Employment type: Full-time\n"
    "\n"
    "What you'll do\n"
    "Design and operate Python services on AWS\n"
    "Mentor engineers and review code\n"
    "\n"
    "Requirements\n"
    "5+ years of professional experience.\n"
    "Bachelor's degree in Computer Science.\n"
    "Required: Python, FastAPI, SQL, Docker\n"
    "Preferred: Kubernetes, Terraform\n"
    "Certifications: AWS Certified Solutions Architect\n"
)


def test_extract_endpoint_returns_deterministic_fields(auth_client: TestClient):
    response = auth_client.post("/api/v1/job-descriptions/extract", json={"raw_text": JD_TEXT})
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["location"] == "Remote — India"
    assert body["work_mode"] == "remote"
    assert body["employment_type"] == "full_time"
    assert body["experience_years"] == 5
    assert body["education_level"] == "bachelor"
    assert body["education"] == "Bachelor's degree in Computer Science."
    assert "AWS Certified Solutions Architect" in body["certifications"][0]
    assert {"Python", "FastAPI", "SQL", "Docker"} <= set(body["required_skills"])
    assert {"Kubernetes", "Terraform"} <= set(body["preferred_skills"])
    assert any("Design and operate" in item for item in body["responsibilities"])


def test_extract_leaves_uncertain_fields_empty(auth_client: TestClient):
    response = auth_client.post(
        "/api/v1/job-descriptions/extract",
        json={"raw_text": "We are hiring a designer for our brand team."},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["location"] is None
    assert body["work_mode"] is None
    assert body["employment_type"] is None
    assert body["experience_years"] is None
    assert body["education"] is None
    assert body["certifications"] == []
    assert body["required_skills"] == []
    assert body["preferred_skills"] == []
    assert body["responsibilities"] == []


def test_manual_jd_fills_empty_fields_and_keeps_user_skill_choices(
    auth_client: TestClient, company: dict
):
    created = auth_client.post(
        "/api/v1/job-descriptions",
        json={"company_id": company["id"], "title": "Backend Engineer", "raw_text": JD_TEXT},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["location"] == "Remote — India"
    assert body["employment_type"] == "full_time"
    assert body["structured_json"]["experience_years"] == 5
    assert set(body["required_skills"]) >= {"Python", "FastAPI", "SQL", "Docker"}

    user_choice = auth_client.post(
        "/api/v1/job-descriptions",
        json={
            "company_id": company["id"],
            "title": "Platform Engineer",
            "raw_text": JD_TEXT,
            "required_skills": ["Rust"],
            "preferred_skills": [],
        },
    )
    assert user_choice.status_code == 201, user_choice.text
    chosen = user_choice.json()
    assert chosen["required_skills"] == ["Rust"]
    assert chosen["preferred_skills"] is None
    assert "Python" in chosen["structured_json"]["required_skills"]


def test_application_creates_new_jd_in_the_same_request(auth_client: TestClient, company: dict):
    created = auth_client.post(
        "/api/v1/applications",
        json={
            "company_id": company["id"],
            "title": "Backend Engineer",
            "new_job_description": {"title": "Senior Backend Engineer", "raw_text": JD_TEXT},
        },
    )
    assert created.status_code == 201, created.text
    application = created.json()
    jd_id = application["job_description"]["id"]
    assert jd_id

    jd = auth_client.get(f"/api/v1/job-descriptions/{jd_id}").json()
    assert jd["company"]["id"] == company["id"]
    assert jd["raw_text"] == JD_TEXT.strip()
    assert jd["structured_json"]["work_mode"] == "remote"
    assert {"Python", "FastAPI", "SQL", "Docker"} <= set(jd["required_skills"])


def test_duplicate_application_does_not_leave_an_orphan_jd(
    auth_client: TestClient, company: dict
):
    payload = {
        "company_id": company["id"],
        "title": "Backend Engineer",
        "new_job_description": {"title": "Senior Backend Engineer", "raw_text": JD_TEXT},
    }
    first = auth_client.post("/api/v1/applications", json=payload)
    assert first.status_code == 201, first.text

    duplicate = auth_client.post("/api/v1/applications", json=payload)
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["error"]["code"] == "duplicate_application"
    assert auth_client.get("/api/v1/job-descriptions").json()["total"] == 1


def test_update_recomputes_extraction_without_overwriting_edits(
    auth_client: TestClient, company: dict
):
    jd = auth_client.post(
        "/api/v1/job-descriptions",
        json={
            "company_id": company["id"],
            "title": "Backend Engineer",
            "raw_text": JD_TEXT,
            "required_skills": ["Rust"],
        },
    ).json()

    updated = auth_client.patch(
        f"/api/v1/job-descriptions/{jd['id']}",
        json={"raw_text": JD_TEXT + "\nHybrid role.", "required_skills": ["Go"]},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["required_skills"] == ["Go"]
    assert body["structured_json"]["work_mode"] == "hybrid"
    assert body["structured_json"]["experience_years"] == 5
