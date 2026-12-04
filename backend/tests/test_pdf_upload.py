from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.models import FileObject, Resume, ResumeVersion
from app.db.session import session_scope

RESUME_TEXT = (
    "Sri Charan - Backend Engineer\n"
    "Experience: 6 years building Python and FastAPI services on AWS.\n"
    "Skills: Python, FastAPI, SQLAlchemy, MySQL, Docker, Kubernetes, Terraform.\n"
    "Education: B.Tech Computer Science.\n"
    "Projects: CareerOS - single-owner career platform with MySQL 8 and React.\n"
)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_pdf(text: str = RESUME_TEXT) -> bytes:
    """A tiny, valid, text-based PDF (no external dependency)."""
    lines = [line for line in text.splitlines() if line.strip()]
    commands = ["BT", "/F1 11 Tf", "50 760 Td"]
    for line in lines:
        commands.append(f"({_escape(line)}) Tj")
        commands.append("0 -14 Td")
    commands.append("ET")
    content = "\n".join(commands).encode("latin-1")

    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        f"<< /Length {len(content)} >>\nstream\n{content.decode('latin-1')}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    header = "%PDF-1.4\n"
    body = ""
    offsets: list[int] = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(header) + len(body))
        body += f"{number} 0 obj\n{obj}\nendobj\n"
    xref_at = len(header) + len(body)
    xref = "xref\n0 6\n0000000000 65535 f \n" + "".join(
        f"{offset:010d} 00000 n \n" for offset in offsets
    )
    trailer = f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    return (header + body + xref + trailer).encode("latin-1")


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(user_password="secret", owner_password="owner")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def upload(client: TestClient, *, name: str, payload: bytes):
    return client.post(
        "/api/v1/resumes",
        data={"name": name, "headline": "Backend engineer"},
        files={"file": ("resume.pdf", payload, "application/pdf")},
    )


def stored_files() -> set[Path]:
    root = get_settings().storage_path / "resume"
    return set(root.glob("*")) if root.exists() else set()


def row_counts() -> tuple[int, int, int]:
    with session_scope() as db:
        return (
            int(db.scalar(select(func.count(Resume.id))) or 0),
            int(db.scalar(select(func.count(ResumeVersion.id))) or 0),
            int(db.scalar(select(func.count(FileObject.id))) or 0),
        )


def test_text_pdf_upload_creates_version(auth_client: TestClient):
    response = upload(auth_client, name="PDF resume", payload=text_pdf())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version_count"] == 1
    assert body["versions"][0]["extracted_chars"] > 120
    assert row_counts() == (1, 1, 1)


def test_encrypted_pdf_is_rejected_without_rows_or_files(auth_client: TestClient):
    files_before = stored_files()
    response = upload(auth_client, name="Locked PDF", payload=encrypted_pdf())

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "pdf_encrypted"
    assert row_counts() == (0, 0, 0)
    assert stored_files() == files_before


def test_malformed_pdf_is_rejected_without_rows_or_files(auth_client: TestClient):
    files_before = stored_files()
    response = upload(auth_client, name="Broken PDF", payload=b"%PDF-1.4\nnot really a pdf")

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "pdf_invalid"
    assert row_counts() == (0, 0, 0)
    assert stored_files() == files_before


def test_missing_pdf_parser_is_reported_separately(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setitem(sys.modules, "pypdf", None)
    files_before = stored_files()
    response = upload(auth_client, name="No parser", payload=text_pdf())

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "pdf_support_unavailable"
    assert row_counts() == (0, 0, 0)
    assert stored_files() == files_before
