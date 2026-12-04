"""M1 dashboard and follow-up intelligence contracts.

Every assertion here maps to docs/M1_DASHBOARD_METRICS.md. If one fails, either the metric
definition or the implementation changed without the other.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

API = "/api/v1"


def _app(
    auth_client: TestClient,
    company: dict,
    *,
    title: str,
    status: str = "applied",
    applied_on: date | None = None,
) -> dict:
    payload = {
        "company_id": company["id"],
        "title": title,
        "status": status,
        "duplicate_override": True,
    }
    if applied_on is not None:
        payload["applied_on"] = applied_on.isoformat()
    response = auth_client.post(f"{API}/applications", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _dashboard(auth_client: TestClient) -> dict:
    response = auth_client.get(f"{API}/dashboard")
    assert response.status_code == 200, response.text
    return response.json()


def _follow_up(auth_client: TestClient, application_id: str, due_on: date) -> dict:
    response = auth_client.post(
        f"{API}/follow-ups",
        json={"application_id": application_id, "due_on": due_on.isoformat()},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _interview(auth_client: TestClient, application_id: str, when: datetime) -> dict:
    response = auth_client.post(
        f"{API}/interviews",
        json={
            "application_id": application_id,
            "scheduled_at": when.replace(tzinfo=None).isoformat(),
            "timezone": "UTC",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_submission_windows_exclude_drafts_and_archived(auth_client: TestClient, company: dict):
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    _app(auth_client, company, title="Submitted today", applied_on=today)
    week_app = None
    if week_start != today:
        week_app = _app(auth_client, company, title="Submitted Monday", applied_on=week_start)

    _app(auth_client, company, title="Draft with a date", status="saved", applied_on=today)

    archived = _app(auth_client, company, title="Archived submission", applied_on=today)
    response = auth_client.post(f"{API}/applications/{archived['id']}/archive")
    assert response.status_code == 200, response.text

    data = _dashboard(auth_client)
    assert data["applied_today"] == 1
    expected_week = 2 if week_app else 1
    assert data["applied_this_week"] == expected_week
    expected_month = 1 + (1 if week_app and week_start >= month_start else 0)
    assert data["applied_this_month"] == expected_month
    # The draft and the archived row stay out of the pipeline too.
    assert data["active_applications"] == expected_week + 1  # + the unsubmitted draft
    assert data["archived_applications"] == 1


def test_week_boundary_is_monday(auth_client: TestClient, company: dict):
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    _app(auth_client, company, title="This week", applied_on=week_start)
    _app(auth_client, company, title="Last Sunday", applied_on=week_start - timedelta(days=1))

    data = _dashboard(auth_client)
    assert data["applied_this_week"] == 1
    assert data["applied_today"] == (1 if week_start == today else 0)


def test_weekly_target_defaults_and_is_configurable(auth_client: TestClient, company: dict):
    _app(auth_client, company, title="Today", applied_on=date.today())
    data = _dashboard(auth_client)
    assert data["weekly_target"] == 15
    assert data["weekly_target_progress"] == round(data["applied_this_week"] / 15, 4)
    assert data["weekly_target_remaining"] == 15 - data["applied_this_week"]

    response = auth_client.patch(f"{API}/auth/me", json={"weekly_application_target": 2})
    assert response.status_code == 200, response.text
    assert response.json()["weekly_application_target"] == 2

    data = _dashboard(auth_client)
    assert data["weekly_target"] == 2
    assert data["weekly_target_progress"] == round(data["applied_this_week"] / 2, 4)
    assert data["weekly_target_remaining"] == max(0, 2 - data["applied_this_week"])


def test_follow_up_states_counts_and_lifecycle(auth_client: TestClient, company: dict):
    today = date.today()
    application = _app(auth_client, company, title="Follow-up role", applied_on=today)

    overdue = _follow_up(auth_client, application["id"], today - timedelta(days=2))
    due_today = _follow_up(auth_client, application["id"], today)
    upcoming = _follow_up(auth_client, application["id"], today + timedelta(days=3))

    assert overdue["state"] == "overdue"
    assert due_today["state"] == "due_today"
    assert upcoming["state"] == "upcoming"

    data = _dashboard(auth_client)
    assert data["follow_ups"] == {"due_today": 1, "overdue": 1, "upcoming": 1, "completed": 0}

    rescheduled = auth_client.patch(
        f"{API}/follow-ups/{overdue['id']}",
        json={"due_on": (today + timedelta(days=1)).isoformat()},
    )
    assert rescheduled.status_code == 200, rescheduled.text
    assert rescheduled.json()["state"] == "upcoming"
    assert _dashboard(auth_client)["follow_ups"]["overdue"] == 0

    completed = auth_client.patch(f"{API}/follow-ups/{due_today['id']}", json={"status": "done"})
    assert completed.json()["state"] == "completed"
    assert _dashboard(auth_client)["follow_ups"]["due_today"] == 0
    assert _dashboard(auth_client)["follow_ups"]["completed"] == 1

    cancelled = auth_client.patch(f"{API}/follow-ups/{upcoming['id']}", json={"status": "skipped"})
    assert cancelled.json()["state"] == "cancelled"
    # The overdue follow-up was rescheduled to tomorrow, so it is still an upcoming pending item.
    assert _dashboard(auth_client)["follow_ups"]["upcoming"] == 1


def test_interview_record_and_application_counts_stay_distinct(
    auth_client: TestClient, company: dict
):
    now = datetime.now(UTC).replace(tzinfo=None)
    first = _app(auth_client, company, title="Interviewing role", applied_on=date.today())
    second = _app(auth_client, company, title="Second role", applied_on=date.today())
    assert (
        auth_client.post(
            f"{API}/applications/{first['id']}/status", json={"status": "interviewing"}
        ).status_code
        == 200
    )
    assert first["id"]

    _interview(auth_client, first["id"], now + timedelta(days=1))
    _interview(auth_client, first["id"], now + timedelta(days=2))
    _interview(auth_client, second["id"], now + timedelta(days=3))

    data = _dashboard(auth_client)
    # Three records, two applications behind them.
    assert data["interviews_scheduled"] == 3
    assert data["interviews_upcoming_applications"] == 2
    interviewing = next(row for row in data["by_status"] if row["status"] == "interviewing")
    assert interviewing["count"] == 1
    # Conversion counts applications with an interview, never interview rows.
    assert data["interview_conversion"]["numerator"] == 2
    assert data["interview_conversion"]["denominator"] == 2


def test_archived_application_leaves_every_metric(auth_client: TestClient, company: dict):
    application = _app(auth_client, company, title="Archive me", applied_on=date.today())
    _follow_up(auth_client, application["id"], date.today())
    _interview(
        auth_client,
        application["id"],
        datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1),
    )

    before = _dashboard(auth_client)
    assert before["interviews_scheduled"] == 1
    assert before["follow_ups"]["due_today"] == 1

    assert auth_client.post(f"{API}/applications/{application['id']}/archive").status_code == 200

    after = _dashboard(auth_client)
    assert after["applied_today"] == 0
    assert after["interviews_scheduled"] == 0
    assert after["follow_ups"] == {"due_today": 0, "overdue": 0, "upcoming": 0, "completed": 0}
    assert after["upcoming_activities"] == []
    assert after["recent_activity"] == []


def test_upcoming_activities_are_urgent_first_and_typed(auth_client: TestClient, company: dict):
    today = date.today()
    now = datetime.now(UTC).replace(tzinfo=None)
    application = _app(auth_client, company, title="Upcoming role", applied_on=today)
    _follow_up(auth_client, application["id"], today + timedelta(days=2))
    _interview(auth_client, application["id"], now + timedelta(days=3))

    task = auth_client.post(
        f"{API}/tasks",
        json={"title": "Send thank-you note", "due_on": (today - timedelta(days=1)).isoformat()},
    )
    assert task.status_code == 201, task.text

    data = _dashboard(auth_client)
    kinds = [item["kind"] for item in data["upcoming_activities"]]
    assert kinds == ["task", "follow_up", "interview"]
    assert data["upcoming_activities"][0]["is_overdue"] is True
    assert data["upcoming_activities"][1]["is_overdue"] is False


def test_recent_activity_derives_interview_and_follow_up_events(
    auth_client: TestClient, company: dict
):
    application = _app(auth_client, company, title="Activity role", applied_on=date.today())
    follow_up = _follow_up(auth_client, application["id"], date.today() + timedelta(days=1))
    _interview(
        auth_client,
        application["id"],
        datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1),
    )

    types = {item["type"] for item in _dashboard(auth_client)["recent_activity"]}
    assert {"created", "interview_scheduled", "follow_up_scheduled"} <= types

    assert (
        auth_client.patch(
            f"{API}/follow-ups/{follow_up['id']}", json={"status": "done"}
        ).status_code
        == 200
    )
    types = {item["type"] for item in _dashboard(auth_client)["recent_activity"]}
    assert "follow_up_completed" in types
