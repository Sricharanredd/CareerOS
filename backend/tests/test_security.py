"""M6.5 security regressions: proxy trust, disclosure, cookies, CORS and ownership."""

from __future__ import annotations

import threading
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core import deps
from app.core.config import Settings
from app.core.errors import UnprocessableError
from app.core.security import hash_password
from app.db.enums import ApplicationStatus
from app.db.models import Application, Company, Owner
from app.db.session import get_session_factory, session_scope
from app.repositories import session as session_repo
from app.services import auth as auth_service
from app.services import storage
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

DATABASE_URL = "mysql+pymysql://careeros_app:secret@127.0.0.1:3306/careeros"
SECRET = "s" * 64


def _request(client: tuple[str, int], forwarded: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(b"x-forwarded-for", forwarded.encode())],
            "client": client,
        }
    )


def test_forwarded_for_is_ignored_from_an_untrusted_peer(monkeypatch):
    monkeypatch.setattr(
        deps, "get_settings", lambda: type("S", (), {"trusted_proxy_set": {"10.0.0.2"}})()
    )
    assert deps.client_ip(_request(("203.0.113.50", 1), "198.51.100.7")) == "203.0.113.50"


def test_forwarded_for_is_used_only_from_a_trusted_proxy(monkeypatch):
    monkeypatch.setattr(
        deps, "get_settings", lambda: type("S", (), {"trusted_proxy_set": {"10.0.0.2"}})()
    )
    assert deps.client_ip(_request(("10.0.0.2", 1), "198.51.100.7")) == "198.51.100.7"
    # The rightmost untrusted hop wins, so a client-supplied prefix cannot spoof it.
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(b"x-forwarded-for", b"192.0.2.1, 198.51.100.7")],
            "client": ("10.0.0.2", 1),
        }
    )
    assert deps.client_ip(request) == "198.51.100.7"


def test_spoofed_forwarded_for_cannot_bypass_login_lockout(client: TestClient, owner: str):
    for index in range(6):
        client.post(
            "/api/v1/auth/login",
            json={"email": OWNER_EMAIL, "password": "wrong-password"},
            headers={"X-Forwarded-For": f"203.0.113.{index}"},
        )
    response = client.post(
        "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
    )
    assert response.status_code == 429


def test_ready_does_not_disclose_database_identity(client: TestClient):
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["ok"] is True
    assert "database" not in body
    assert "host" not in body
    assert "careeros" not in response.text.lower()


def test_meta_does_not_expose_secrets_or_infrastructure(client: TestClient, owner: str):
    response = client.get("/api/v1/auth/meta")
    assert response.status_code == 200
    assert set(response.json()) == {
        "app_name",
        "owner_configured",
        "ai_configured",
        "environment",
        "version",
    }
    text = response.text.lower()
    for forbidden in ("password", "secret", "token", "database", "mysql", "host"):
        assert forbidden not in text


def test_production_rejects_insecure_cookie_configuration():
    with pytest.raises(ValidationError):
        Settings(
            careeros_env="production",
            secret_key=SECRET,
            database_url=DATABASE_URL,
            cookie_secure=False,
        )
    with pytest.raises(ValidationError):
        Settings(
            careeros_env="production",
            secret_key="s" * 16,
            database_url=DATABASE_URL,
            cookie_secure=True,
        )
    with pytest.raises(ValidationError):
        Settings(
            secret_key=SECRET,
            database_url=DATABASE_URL,
            cookie_samesite="none",
            cookie_secure=False,
        )
    with pytest.raises(ValidationError):
        Settings(secret_key=SECRET, database_url=DATABASE_URL, cors_origins="*")


def test_storage_rejects_path_traversal():
    with pytest.raises(UnprocessableError):
        storage.absolute_path(SimpleNamespace(storage_key="../.env"))


def test_cors_rejects_unknown_origins(client: TestClient):
    allowed = client.get("/api/v1/auth/meta", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    foreign = client.get("/api/v1/auth/meta", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in foreign.headers


def test_other_owner_records_are_not_accessible(auth_client: TestClient, owner: str):
    with session_scope() as db:
        other = Owner(
            email="other-owner@careeros.dev",
            password_hash=hash_password("OtherOwner!2026"),
        )
        db.add(other)
        db.flush()
        company = Company(owner_id=other.id, name="Other Co")
        db.add(company)
        db.flush()
        other_application = Application(
            owner_id=other.id,
            company_id=company.id,
            title="Other role",
            status=ApplicationStatus.APPLIED,
            applied_on=date(2026, 1, 1),
        )
        db.add(other_application)
        db.flush()
        company_id = company.id
        application_id = other_application.id

    assert auth_client.get(f"/api/v1/companies/{company_id}").status_code == 404
    assert (
        auth_client.patch(f"/api/v1/companies/{company_id}", json={"name": "Hijacked"}).status_code
        == 404
    )
    assert auth_client.delete(f"/api/v1/companies/{company_id}").status_code == 404
    assert auth_client.get(f"/api/v1/applications/{application_id}").status_code == 404

    listed = auth_client.get("/api/v1/companies").json()
    assert all(item["id"] != company_id for item in listed["items"])


def test_refresh_rotation_is_serialized_by_a_row_lock(owner: str):
    with session_scope() as db:
        result = auth_service.login(
            db, email=OWNER_EMAIL, password=OWNER_PASSWORD, ip=None, user_agent=None
        )
    raw_refresh = result.refresh_token

    factory = get_session_factory()
    holder: Session = factory()
    contender: Session = factory()
    started = threading.Event()
    acquired = threading.Event()
    errors: list[BaseException] = []

    def run_contender() -> None:
        started.set()
        try:
            session_repo.get_by_refresh_token(contender, raw_refresh, for_update=True)
            acquired.set()
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
        finally:
            contender.rollback()
            contender.close()

    try:
        assert session_repo.get_by_refresh_token(holder, raw_refresh, for_update=True) is not None
        thread = threading.Thread(target=run_contender, daemon=True)
        thread.start()
        assert started.wait(2)
        assert not acquired.wait(0.5)
        holder.commit()
        assert acquired.wait(5)
        thread.join(5)
        assert not errors
    finally:
        holder.rollback()
        holder.close()
