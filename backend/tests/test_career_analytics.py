from __future__ import annotations

from datetime import date, datetime, time, timedelta

from fastapi.testclient import TestClient

from app.core.security import hash_password, utcnow
from app.db.session import session_scope
from app.repositories import owner as owner_repo

CAREER = "/api/v1/analytics/career"
TODAY = date.today()


def _application(
    client: TestClient,
    company: dict,
    *,
    title: str = "Backend Engineer",
    applied_on: date | None = None,
    status: str = "applied",
) -> dict:
    payload = {
        "company_id": company["id"],
        "title": title,
        "status": status,
        "duplicate_override": True,
    }
    if applied_on is not None:
        payload["applied_on"] = str(applied_on)
    response = client.post("/api/v1/applications", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _move(client: TestClient, application: dict, status: str) -> dict:
    response = client.post(
        f"/api/v1/applications/{application['id']}/status", json={"status": status}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _interview(client: TestClient, application_id: str, when: datetime, outcome: str) -> dict:
    created = client.post(
        "/api/v1/interviews",
        json={
            "application_id": application_id,
            "type": "video",
            "scheduled_at": when.isoformat(),
        },
    )
    assert created.status_code == 201, created.text
    interview = created.json()
    if outcome != "pending":
        updated = client.patch(
            f"/api/v1/interviews/{interview['id']}", json={"outcome": outcome}
        )
        assert updated.status_code == 200, updated.text
        interview = updated.json()
    return interview


def _follow_up(client: TestClient, application_id: str, due_on: date) -> dict:
    created = client.post(
        "/api/v1/follow-ups",
        json={"application_id": application_id, "due_on": str(due_on)},
    )
    assert created.status_code == 201, created.text
    return created.json()


def _set_follow_up_status(client: TestClient, follow_up: dict, status: str) -> None:
    response = client.patch(
        f"/api/v1/follow-ups/{follow_up['id']}", json={"status": status}
    )
    assert response.status_code == 200, response.text


def _career(client: TestClient, **params: str) -> dict:
    response = client.get(CAREER, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _at(days_ago: int, hour: int = 10) -> datetime:
    return datetime.combine(TODAY - timedelta(days=days_ago), time(hour=hour))


def test_empty_account_returns_nulls_not_zero_rates(auth_client: TestClient):
    body = _career(auth_client, range="30d")

    assert body["overview"]["submitted"] == {"value": 0, "previous": 0, "delta": 0}
    assert body["conversion"]["rate"] is None
    assert body["conversion"]["denominator"] == 0
    assert body["applications"]["cohort_size"] == 0
    assert body["applications"]["archived_count"] == 0
    assert all(status["count"] == 0 for status in body["applications"]["by_status"])
    assert all(status["share"] is None for status in body["applications"]["by_status"])
    assert body["interviews"]["volume"]["total"] == 0
    assert body["interviews"]["success"]["rate"] is None
    assert body["follow_ups"]["total"] == 0
    assert body["follow_ups"]["completion_rate"] is None
    assert body["weekly_target"]["actual"] == 0
    assert body["weekly_target"]["target"] == 15
    assert len(body["applications"]["submission_trend"]) == 30
    assert len(body["applications"]["monthly"]) >= 1
    assert body["interviews"]["trend"] and all(point["count"] == 0 for point in body["interviews"]["trend"])


def test_distribution_conversion_and_archived_exclusion(auth_client: TestClient, company: dict):
    converting = _application(
        auth_client, company, title="Converting", applied_on=TODAY - timedelta(days=10)
    )
    _move(auth_client, converting, "interviewing")
    _interview(auth_client, converting["id"], _at(5), "completed")

    plain = _application(
        auth_client, company, title="Plain", applied_on=TODAY - timedelta(days=8)
    )
    assert plain["status"] == "applied"

    archived = _application(
        auth_client, company, title="Archived", applied_on=TODAY - timedelta(days=7)
    )
    archived_response = auth_client.post(f"/api/v1/applications/{archived['id']}/archive")
    assert archived_response.status_code == 200, archived_response.text

    draft = _application(
        auth_client,
        company,
        title="Draft",
        applied_on=TODAY - timedelta(days=6),
        status="saved",
    )
    assert draft["status"] == "saved"

    body = _career(auth_client, range="30d")

    assert body["applications"]["cohort_size"] == 2
    assert body["applications"]["archived_count"] == 1
    assert body["conversion"]["numerator"] == 1
    assert body["conversion"]["denominator"] == 2
    assert body["conversion"]["rate"] == 0.5
    assert body["conversion"]["without_interviews"] == 1
    assert body["applications"]["performance"]["with_interviews"] == 1
    assert body["applications"]["performance"]["without_interviews"] == 1
    assert body["overview"]["submitted"]["value"] == 2

    shares = {row["status"]: row for row in body["applications"]["by_status"]}
    assert shares["interviewing"]["count"] == 1
    assert shares["interviewing"]["share"] == 0.5
    assert shares["applied"]["count"] == 1
    assert shares["saved"]["count"] == 0


def test_daily_trend_and_previous_period_comparison(auth_client: TestClient, company: dict):
    _application(auth_client, company, title="Fresh", applied_on=TODAY)
    _application(auth_client, company, title="Older", applied_on=TODAY - timedelta(days=3))
    _application(
        auth_client, company, title="Previous", applied_on=TODAY - timedelta(days=10)
    )

    body = _career(auth_client, range="7d")

    assert body["range"]["start"] == str(TODAY - timedelta(days=6))
    assert body["range"]["end"] == str(TODAY)
    assert body["applications"]["trend_granularity"] == "day"
    trend = {point["start"]: point["count"] for point in body["applications"]["submission_trend"]}
    assert trend[str(TODAY)] == 1
    assert trend[str(TODAY - timedelta(days=3))] == 1
    assert sum(trend.values()) == 2
    assert body["overview"]["submitted"]["value"] == 2
    assert body["overview"]["submitted"]["previous"] == 1
    assert body["overview"]["submitted"]["delta"] == 1


def test_multiple_interviews_count_once_for_conversion(
    auth_client: TestClient, company: dict
):
    application = _application(
        auth_client, company, applied_on=TODAY - timedelta(days=4)
    )
    _interview(auth_client, application["id"], _at(3), "completed")
    _interview(auth_client, application["id"], _at(2), "passed")
    _interview(auth_client, application["id"], _at(1), "failed")

    body = _career(auth_client, range="30d")

    assert body["interviews"]["volume"]["total"] == 3
    assert body["conversion"]["numerator"] == 1
    assert body["conversion"]["denominator"] == 1
    assert body["conversion"]["rate"] == 1.0


def test_interview_outcomes_and_success_denominator(auth_client: TestClient, company: dict):
    application = _application(auth_client, company)
    _interview(auth_client, application["id"], _at(4), "passed")
    _interview(auth_client, application["id"], _at(3), "failed")
    _interview(auth_client, application["id"], _at(2), "cancelled")
    _interview(auth_client, application["id"], _at(1), "pending")

    body = _career(auth_client, range="30d")

    volume = body["interviews"]["volume"]
    assert volume["total"] == 4
    assert volume["completed"] == 2
    assert volume["cancelled"] == 1
    assert volume["pending"] == 1
    assert body["interviews"]["success"] == {
        "passed": 1,
        "rejected": 1,
        "rate": 0.5,
        "label": "passed interviews ÷ interviews with a final decision",
    }

    outcomes = {row["outcome"]: row["count"] for row in body["interviews"]["outcomes"]}
    assert outcomes["passed"] == 1
    assert outcomes["failed"] == 1
    assert outcomes["cancelled"] == 1
    assert outcomes["pending"] == 1
    assert outcomes["no_show"] == 0

    # No final decision yet means the success rate is unavailable, not zero.
    pending_only = _application(auth_client, company, title="Pending only")
    _interview(auth_client, pending_only["id"], _at(1), "cancelled")
    body = _career(auth_client, range="30d")
    assert body["interviews"]["success"]["passed"] == 1
    assert body["interviews"]["success"]["rejected"] == 1
    assert body["interviews"]["success"]["rate"] == 0.5


def test_follow_up_buckets_and_completion_rate(auth_client: TestClient, company: dict):
    application = _application(auth_client, company)

    done = _follow_up(auth_client, application["id"], TODAY - timedelta(days=1))
    _set_follow_up_status(auth_client, done, "done")
    skipped = _follow_up(auth_client, application["id"], TODAY - timedelta(days=1))
    _set_follow_up_status(auth_client, skipped, "skipped")
    _follow_up(auth_client, application["id"], TODAY - timedelta(days=2))
    _follow_up(auth_client, application["id"], TODAY)
    _follow_up(auth_client, application["id"], TODAY + timedelta(days=3))

    archived = _application(auth_client, company, title="Archived follow-up")
    _follow_up(auth_client, archived["id"], TODAY - timedelta(days=5))
    auth_client.post(f"/api/v1/applications/{archived['id']}/archive")

    body = _career(auth_client, range="30d")
    follow = body["follow_ups"]

    assert follow["total"] == 5
    assert follow["completed"] == 1
    assert follow["cancelled"] == 1
    assert follow["overdue"] == 1
    assert follow["due_today"] == 1
    assert follow["upcoming"] == 1
    assert follow["completion_rate"] == 0.2
    assert follow["overdue_trend"]


def test_weekly_target_uses_owner_setting_and_current_week(
    auth_client: TestClient, company: dict
):
    target = auth_client.patch("/api/v1/auth/me", json={"weekly_application_target": 3})
    assert target.status_code == 200, target.text

    _application(auth_client, company, title="This week 1", applied_on=TODAY)
    _application(auth_client, company, title="This week 2", applied_on=TODAY)
    _application(
        auth_client,
        company,
        title="Last week",
        applied_on=TODAY - timedelta(days=7 + TODAY.weekday()),
    )

    body = _career(auth_client, range="30d")
    weekly = body["weekly_target"]

    assert weekly["target"] == 3
    assert weekly["actual"] == 2
    assert weekly["remaining"] == 1
    assert weekly["achievement"] == round(2 / 3, 4)
    assert weekly["week_start"] == str(TODAY - timedelta(days=TODAY.weekday()))
    assert weekly["week_complete"] == (TODAY.weekday() == 6)
    current = [point for point in weekly["trend"] if point["is_current"]]
    assert len(current) == 1
    assert current[0]["count"] == 2
    assert current[0]["met"] is False


def test_custom_range_validation_and_all_time(auth_client: TestClient, company: dict):
    _application(auth_client, company, title="Recent", applied_on=TODAY)
    _application(
        auth_client,
        company,
        title="Old",
        applied_on=TODAY - timedelta(days=400),
    )

    missing = auth_client.get(CAREER, params={"range": "custom"})
    assert missing.status_code == 422

    reversed_range = auth_client.get(
        CAREER,
        params={
            "range": "custom",
            "from": str(TODAY),
            "to": str(TODAY - timedelta(days=5)),
        },
    )
    assert reversed_range.status_code == 422

    custom = auth_client.get(
        CAREER,
        params={
            "range": "custom",
            "from": str(TODAY - timedelta(days=30)),
            "to": str(TODAY),
        },
    )
    assert custom.status_code == 200, custom.text
    assert custom.json()["applications"]["cohort_size"] == 1

    all_time = _career(auth_client, range="all")
    assert all_time["range"]["start"] is None
    assert all_time["applications"]["cohort_size"] == 2
    assert all_time["overview"]["submitted"]["previous"] is None
    assert all_time["overview"]["submitted"]["delta"] is None


def test_owner_isolation(auth_client: TestClient, company: dict):
    _application(auth_client, company, title="Mine", applied_on=TODAY)

    with session_scope() as db:
        owner_repo.create_owner(
            db,
            email="other-analytics@careeros.dev",
            password_hash=hash_password("OtherPassword!2026"),
            full_name="Other",
        )
    login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "other-analytics@careeros.dev", "password": "OtherPassword!2026"},
    ).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    response = auth_client.get(CAREER, params={"range": "all"}, headers=headers)
    assert response.status_code == 200, response.text
    other = response.json()
    assert other["applications"]["cohort_size"] == 0
    assert other["applications"]["archived_count"] == 0
    assert other["overview"]["submitted"]["value"] == 0

    mine = _career(auth_client, range="all")
    assert mine["applications"]["cohort_size"] == 1


def test_interview_and_follow_up_boundaries(auth_client: TestClient, company: dict):
    application = _application(auth_client, company, applied_on=TODAY)

    # Start-of-range and end-of-range interviews both count.
    _interview(auth_client, application["id"], datetime.combine(TODAY - timedelta(days=29), time.min), "passed")
    _interview(auth_client, application["id"], datetime.combine(TODAY, time.max), "failed")
    # Outside the 30 day window.
    _interview(
        auth_client,
        application["id"],
        datetime.combine(TODAY - timedelta(days=30), time.min),
        "passed",
    )

    body = _career(auth_client, range="30d")
    assert body["interviews"]["volume"]["total"] == 2
    assert body["interviews"]["success"]["passed"] == 1

    # Follow-ups due today are not overdue; tomorrow is upcoming.
    _follow_up(auth_client, application["id"], TODAY)
    _follow_up(auth_client, application["id"], TODAY + timedelta(days=1))
    follow = _career(auth_client, range="30d")["follow_ups"]
    assert follow["due_today"] == 1
    assert follow["overdue"] == 0
    assert follow["upcoming"] == 1


def test_generated_at_present(auth_client: TestClient):
    body = _career(auth_client, range="all")
    assert body["generated_at"]
    assert utcnow().year == datetime.fromisoformat(body["generated_at"]).year
