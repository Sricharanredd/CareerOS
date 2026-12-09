from __future__ import annotations

import io
import zipfile

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.storage import ZIP_MAX_ENTRIES, ZIP_MAX_ENTRY_BYTES

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

RESUME_TEXT = (
    "Sri Charan — Backend Engineer\n"
    "Experience: 6 years building Python and FastAPI services on AWS.\n"
    "Skills: Python, FastAPI, SQLAlchemy, MySQL, Docker, Kubernetes, Terraform.\n"
    "Education: B.Tech Computer Science.\n"
    "Projects: CareerOS — single-owner career platform with MySQL 8 and React.\n"
)


def docx_bytes(text: str = RESUME_TEXT) -> bytes:
    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def upload(client: TestClient, *, name: str = "Backend Engineer", payload: bytes | None = None):
    return client.post(
        "/api/v1/resumes",
        data={"name": name, "headline": "Backend engineer"},
        files={
            "file": (
                "resume.docx",
                payload if payload is not None else docx_bytes(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )


def test_upload_resume_creates_version_and_extracts_text(auth_client: TestClient):
    response = upload(auth_client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version_count"] == 1
    assert body["current_version_no"] == 1
    assert body["versions"][0]["extracted_chars"] > 100
    assert body["versions"][0]["is_current"] is True


def test_no_public_file_url_and_authenticated_download(auth_client: TestClient):
    body = upload(auth_client).json()
    file_id = body["versions"][0]["file_id"]

    assert auth_client.get(f"/api/v1/files/{file_id}/download").status_code == 200

    anonymous = TestClient(auth_client.app)
    assert anonymous.get(f"/api/v1/files/{file_id}/download").status_code == 401
    assert anonymous.get(f"/storage/{file_id}").status_code == 404


def test_new_upload_never_overwrites_previous_version(auth_client: TestClient):
    resume = upload(auth_client).json()
    second = auth_client.post(
        f"/api/v1/resumes/{resume['id']}/versions",
        data={"label": "Tailored for Northstar", "make_current": "true"},
        files={
            "file": (
                "resume-v2.docx",
                docx_bytes(RESUME_TEXT + "Tailored for platform roles.\n"),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert second.status_code == 201, second.text
    body = second.json()
    assert body["version_count"] == 2
    assert [v["version_no"] for v in body["versions"]] == [2, 1]
    assert body["current_version_no"] == 2
    assert body["versions"][0]["label"] == "Tailored for Northstar"


def test_switch_current_version(auth_client: TestClient):
    resume = upload(auth_client).json()
    auth_client.post(
        f"/api/v1/resumes/{resume['id']}/versions",
        files={
            "file": ("v2.docx", docx_bytes(RESUME_TEXT + "Extra.\n"), "application/octet-stream")
        },
    )
    first_version = next(v for v in resume["versions"] if v["version_no"] == 1)
    response = auth_client.post(
        f"/api/v1/resumes/{resume['id']}/versions/{first_version['id']}/current"
    )
    assert response.status_code == 200
    assert response.json()["current_version_no"] == 1


def test_version_patch_is_scoped_to_its_resume(auth_client: TestClient):
    first = upload(auth_client, name="Resume A").json()
    second = upload(auth_client, name="Resume B").json()
    foreign_version = second["versions"][0]["id"]
    original_label = second["versions"][0]["label"]

    response = auth_client.patch(
        f"/api/v1/resumes/{first['id']}/versions/{foreign_version}",
        json={"label": "Hijacked"},
    )
    assert response.status_code == 404
    label = auth_client.get(f"/api/v1/resumes/{second['id']}").json()["versions"][0]["label"]
    assert label == original_label


def test_rejects_fake_pdf_by_signature(auth_client: TestClient):
    response = auth_client.post(
        "/api/v1/resumes",
        data={"name": "Fake PDF"},
        files={"file": ("resume.pdf", b"This is definitely not a PDF", "application/pdf")},
    )
    assert response.status_code == 422
    assert "PDF" in response.json()["error"]["message"]


def test_rejects_executable_disguised_as_docx(auth_client: TestClient):
    response = auth_client.post(
        "/api/v1/resumes",
        data={"name": "Binary"},
        files={"file": ("resume.docx", b"MZ\x90\x00binary\x00payload", "application/msword")},
    )
    assert response.status_code == 422


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _upload_zip(auth_client: TestClient, name: str, payload: bytes):
    return auth_client.post(
        "/api/v1/resumes",
        data={"name": name},
        files={"file": ("resume.docx", payload, DOCX_MIME)},
    )


def test_rejects_corrupt_zip_container(auth_client: TestClient):
    response = _upload_zip(auth_client, "Corrupt", b"PK\x03\x04garbage")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_archive"


def test_rejects_archive_with_too_many_entries(auth_client: TestClient):
    payload = _zip_bytes({f"part{i}.xml": b"<x/>" for i in range(ZIP_MAX_ENTRIES + 1)})
    response = _upload_zip(auth_client, "Many parts", payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "archive_rejected"


def test_rejects_archive_with_suspicious_compression_ratio(auth_client: TestClient):
    payload = _zip_bytes(
        {
            "word/document.xml": b"\x00" * (1024 * 1024),
            "[Content_Types].xml": b"<Types/>",
        }
    )
    response = _upload_zip(auth_client, "Compression bomb", payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "archive_rejected"


def test_rejects_archive_with_oversized_entry(auth_client: TestClient):
    payload = _zip_bytes({"word/document.xml": b"\x00" * (ZIP_MAX_ENTRY_BYTES + 1)})
    response = _upload_zip(auth_client, "Oversized part", payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "archive_rejected"


def test_rejects_job_description_file_with_blank_title(auth_client: TestClient, company: dict):
    response = auth_client.post(
        "/api/v1/job-descriptions/from-file",
        data={"company_id": company["id"], "title": "   "},
        files={"file": ("jd.docx", docx_bytes(), DOCX_MIME)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_title"


def test_rejects_empty_and_oversized_uploads(auth_client: TestClient):
    empty = auth_client.post(
        "/api/v1/resumes",
        data={"name": "Empty"},
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty.status_code == 422

    oversized = auth_client.post(
        "/api/v1/resumes",
        data={"name": "Too big"},
        files={"file": ("big.txt", b"a" * (6 * 1024 * 1024), "text/plain")},
    )
    assert oversized.status_code == 413


def test_duplicate_resume_name_rejected(auth_client: TestClient):
    upload(auth_client, name="Primary")
    second = upload(auth_client, name="primary")
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "duplicate_resume"


def test_resume_delete_blocked_when_used(auth_client: TestClient, company: dict):
    resume = upload(auth_client).json()
    version_id = resume["versions"][0]["id"]
    auth_client.post(
        "/api/v1/applications",
        json={
            "company_id": company["id"],
            "title": "Engineer",
            "resume_version_id": version_id,
        },
    )
    blocked = auth_client.delete(f"/api/v1/resumes/{resume['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "in_use"

    archived = auth_client.post(f"/api/v1/resumes/{resume['id']}/archive")
    assert archived.json()["archived_at"] is not None


def test_resume_delete_when_unused(auth_client: TestClient):
    resume = upload(auth_client, name="Scratch").json()
    assert auth_client.delete(f"/api/v1/resumes/{resume['id']}").status_code == 204
    assert auth_client.get("/api/v1/resumes").json()["total"] == 0


def test_resume_delete_commit_failure_keeps_file(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    resume = upload(auth_client, name="Commit fails").json()
    file_id = resume["versions"][0]["file_id"]

    def explode(_session) -> None:
        raise RuntimeError("simulated commit failure")

    with monkeypatch.context() as patched:
        patched.setattr(Session, "commit", explode)
        response = auth_client.delete(f"/api/v1/resumes/{resume['id']}")

    assert response.status_code == 500
    assert auth_client.get("/api/v1/resumes").json()["total"] == 1
    assert auth_client.get(f"/api/v1/files/{file_id}/download").status_code == 200


def test_delete_job_description_removes_its_source_file(auth_client: TestClient, company: dict):
    created = auth_client.post(
        "/api/v1/job-descriptions/from-file",
        data={"company_id": company["id"], "title": "Backend Engineer"},
        files={"file": ("jd.docx", docx_bytes(), DOCX_MIME)},
    )
    assert created.status_code == 201, created.text
    jd = created.json()
    file_id = jd["source_file_id"]
    assert file_id
    assert auth_client.get(f"/api/v1/files/{file_id}/download").status_code == 200

    assert auth_client.delete(f"/api/v1/job-descriptions/{jd['id']}").status_code == 204
    assert auth_client.get(f"/api/v1/files/{file_id}/download").status_code == 404


@pytest.mark.parametrize("path", ["/api/v1/resumes?page_size=0", "/api/v1/resumes?page_size=500"])
def test_pagination_bounds(auth_client: TestClient, path: str):
    assert auth_client.get(path).status_code == 422
