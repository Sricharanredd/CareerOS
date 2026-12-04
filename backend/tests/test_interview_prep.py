from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.session import session_scope
from app.repositories import owner as owner_repo


def _application(auth_client: TestClient, company: dict) -> dict:
    response = auth_client.post(
        "/api/v1/applications",
        json={
            "company_id": company["id"],
            "title": "Backend Engineer",
            "status": "applied",
            "source": "referral",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _interview(auth_client: TestClient, application_id: str) -> dict:
    scheduled = (date.today() + timedelta(days=2)).isoformat()
    response = auth_client.post(
        "/api/v1/interviews",
        json={
            "application_id": application_id,
            "scheduled_at": f"{scheduled}T10:30:00",
            "type": "technical",
            "timezone": "Asia/Kolkata",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_interview_checklist_defaults_progress_and_custom_items(
    auth_client: TestClient, company: dict
):
    interview = _interview(auth_client, _application(auth_client, company)["id"])

    checklist = auth_client.get(f"/api/v1/interviews/{interview['id']}/checklist")
    assert checklist.status_code == 200, checklist.text
    body = checklist.json()
    assert body["total"] == 8
    assert body["completed"] == 0
    assert body["progress"] == 0
    assert body["items"][0]["label"] == "Research company and role"

    created = auth_client.post(
        f"/api/v1/interviews/{interview['id']}/checklist",
        json={"label": "Print portfolio"},
    )
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["position"] == 9

    completed = auth_client.patch(
        f"/api/v1/interview-checklist/{item['id']}", json={"completed": True}
    )
    assert completed.status_code == 200
    assert completed.json()["completed"] is True
    assert completed.json()["completed_at"] is not None

    body = auth_client.get(f"/api/v1/interviews/{interview['id']}/checklist").json()
    assert body["completed"] == 1
    assert body["total"] == 9
    assert body["progress"] == 11

    reopened = auth_client.patch(
        f"/api/v1/interview-checklist/{item['id']}", json={"completed": False}
    )
    assert reopened.json()["completed"] is False
    assert reopened.json()["completed_at"] is None

    assert auth_client.delete(f"/api/v1/interview-checklist/{item['id']}").status_code == 204
    assert auth_client.get(f"/api/v1/interviews/{interview['id']}/checklist").json()["total"] == 8

    seeded = auth_client.post(f"/api/v1/interviews/{interview['id']}/checklist/defaults")
    assert seeded.status_code == 200
    assert seeded.json()["total"] == 8


def test_interview_question_bank_crud_and_filters(auth_client: TestClient, company: dict):
    interview = _interview(auth_client, _application(auth_client, company)["id"])

    technical = auth_client.post(
        "/api/v1/interview-questions",
        json={
            "category": "technical",
            "prompt": "Explain database indexes.",
            "notes": "Mention B-trees.",
            "interview_id": interview["id"],
        },
    )
    assert technical.status_code == 201, technical.text
    technical_body = technical.json()
    assert technical_body["interview_label"].startswith("Round 1")

    behavioral = auth_client.post(
        "/api/v1/interview-questions",
        json={
            "category": "behavioral",
            "prompt": "Tell me about a conflict.",
            "is_prepared": True,
        },
    )
    assert behavioral.status_code == 201

    assert auth_client.get("/api/v1/interview-questions").json()["total"] == 2
    by_category = auth_client.get("/api/v1/interview-questions?category=technical").json()
    assert by_category["total"] == 1
    assert by_category["items"][0]["prompt"] == "Explain database indexes."

    prepared = auth_client.get("/api/v1/interview-questions?prepared=true").json()
    assert prepared["total"] == 1
    assert prepared["items"][0]["category"] == "behavioral"

    linked = auth_client.get(
        f"/api/v1/interview-questions?interview_id={interview['id']}"
    ).json()
    assert linked["total"] == 1

    updated = auth_client.patch(
        f"/api/v1/interview-questions/{technical_body['id']}",
        json={
            "category": "general",
            "notes": "Use a concrete example.",
            "is_prepared": True,
            "interview_id": None,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["category"] == "general"
    assert updated.json()["is_prepared"] is True
    assert updated.json()["interview_id"] is None
    assert updated.json()["interview_label"] is None

    assert auth_client.delete(f"/api/v1/interview-questions/{technical_body['id']}").status_code == 204
    assert auth_client.get("/api/v1/interview-questions").json()["total"] == 1


def test_interview_notes_preserved_and_outcome_values(auth_client: TestClient, company: dict):
    interview = _interview(auth_client, _application(auth_client, company)["id"])

    before = auth_client.patch(
        f"/api/v1/interviews/{interview['id']}",
        json={
            "prep_notes": "Re-read the system design notes.",
            "topics_to_revise": "SQL joins, caching",
            "questions_to_ask": "How is the team structured?",
        },
    )
    assert before.status_code == 200, before.text

    after = auth_client.patch(
        f"/api/v1/interviews/{interview['id']}",
        json={
            "interviewer": "Priya",
            "outcome": "completed",
            "feedback": "Friendly panel, deep on databases.",
            "questions_asked": "Design a rate limiter.",
            "questions_unanswered": "Sharding trade-offs.",
            "improvement_topics": "System design",
            "self_assessment": "Clear on fundamentals, rushed the estimate.",
            "next_steps": "Send a thank-you note and practice estimates.",
        },
    )
    assert after.status_code == 200, after.text
    body = after.json()
    assert body["prep_notes"] == "Re-read the system design notes."
    assert body["topics_to_revise"] == "SQL joins, caching"
    assert body["questions_to_ask"] == "How is the team structured?"
    assert body["outcome"] == "completed"
    assert body["self_assessment"].startswith("Clear on fundamentals")
    assert body["next_steps"].startswith("Send a thank-you note")

    assert (
        auth_client.patch(
            f"/api/v1/interviews/{interview['id']}", json={"outcome": "on_hold"}
        ).json()["outcome"]
        == "on_hold"
    )
    assert (
        auth_client.patch(
            f"/api/v1/interviews/{interview['id']}", json={"outcome": "failed"}
        ).json()["outcome"]
        == "failed"
    )
    assert (
        auth_client.patch(
            f"/api/v1/interviews/{interview['id']}", json={"outcome": "passed"}
        ).json()["outcome"]
        == "passed"
    )
    invalid = auth_client.patch(
        f"/api/v1/interviews/{interview['id']}", json={"outcome": "hired"}
    )
    assert invalid.status_code == 422


def test_improvement_area_crud_and_status(auth_client: TestClient, company: dict):
    interview = _interview(auth_client, _application(auth_client, company)["id"])

    created = auth_client.post(
        "/api/v1/improvement-areas",
        json={
            "title": "System design",
            "status": "in_progress",
            "notes": "Practice one design prompt per week.",
            "interview_id": interview["id"],
        },
    )
    assert created.status_code == 201, created.text
    area = created.json()
    assert area["interview_label"].startswith("Round 1")

    auth_client.post("/api/v1/improvement-areas", json={"title": "SQL"})
    assert auth_client.get("/api/v1/improvement-areas").json()["total"] == 2
    in_progress = auth_client.get("/api/v1/improvement-areas?status=in_progress").json()
    assert in_progress["total"] == 1

    updated = auth_client.patch(
        f"/api/v1/improvement-areas/{area['id']}",
        json={"status": "improved", "notes": "Completed two mock designs."},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "improved"

    assert auth_client.delete(f"/api/v1/improvement-areas/{area['id']}").status_code == 204
    assert auth_client.get("/api/v1/improvement-areas").json()["total"] == 1


def test_invalid_relationships_and_owner_isolation(auth_client: TestClient, company: dict):
    application = _application(auth_client, company)
    interview = _interview(auth_client, application["id"])
    question = auth_client.post(
        "/api/v1/interview-questions",
        json={"prompt": "Explain REST.", "interview_id": interview["id"]},
    ).json()
    area = auth_client.post(
        "/api/v1/improvement-areas",
        json={"title": "Communication", "interview_id": interview["id"]},
    ).json()

    missing = "00000000-0000-0000-0000-000000000000"
    assert auth_client.get(f"/api/v1/interviews/{missing}/checklist").status_code == 404
    assert (
        auth_client.post(
            "/api/v1/interview-questions",
            json={"prompt": "Ghost", "interview_id": missing},
        ).status_code
        == 404
    )
    assert (
        auth_client.post(
            "/api/v1/improvement-areas",
            json={"title": "Ghost", "interview_id": missing},
        ).status_code
        == 404
    )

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
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    assert (
        auth_client.get(
            f"/api/v1/interviews/{interview['id']}/checklist", headers=headers
        ).status_code
        == 404
    )
    assert (
        auth_client.patch(
            f"/api/v1/interview-questions/{question['id']}",
            json={"is_prepared": True},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        auth_client.patch(
            f"/api/v1/improvement-areas/{area['id']}",
            json={"status": "improved"},
            headers=headers,
        ).status_code
        == 404
    )
    assert auth_client.get("/api/v1/interview-questions", headers=headers).json()["total"] == 0
    assert auth_client.get("/api/v1/improvement-areas", headers=headers).json()["total"] == 0


def test_blank_text_is_rejected(auth_client: TestClient, company: dict):
    interview = _interview(auth_client, _application(auth_client, company)["id"])

    assert (
        auth_client.post(
            f"/api/v1/interviews/{interview['id']}/checklist", json={"label": "   "}
        ).status_code
        == 422
    )
    assert (
        auth_client.post("/api/v1/interview-questions", json={"prompt": "   "}).status_code == 422
    )
    assert (
        auth_client.post("/api/v1/improvement-areas", json={"title": "   "}).status_code == 422
    )
