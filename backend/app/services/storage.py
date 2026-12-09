"""Private file storage: signature sniffing, size caps, text extraction."""

from __future__ import annotations

import hashlib
import io
import logging
import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import PayloadTooLargeError, UnprocessableError
from app.core.security import utcnow
from app.db.enums import FileKind
from app.db.models import FileObject

logger = logging.getLogger("careeros.storage")

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"

MAX_TEXT_CHARS = 400_000

# DOCX is a ZIP container, so the upload cap alone does not bound decompression. These
# limits are deliberately conservative for office documents and documented here rather
# than exposed as settings: the trust boundary stays in one place. Raise them only if a
# legitimate document is rejected.
ZIP_MAX_ENTRIES = 512
ZIP_MAX_ENTRY_BYTES = 32 * 1024 * 1024
ZIP_MAX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
ZIP_MAX_COMPRESSION_RATIO = 200


@dataclass(frozen=True)
class Sniffed:
    mime: str
    extension: str


def _check_archive(archive: zipfile.ZipFile) -> set[str]:
    """Reject archives that could expand into too much memory or CPU.

    The checks read the central directory only; ``zipfile`` never decompresses more bytes
    than the declared entry size, so these limits bound what python-docx can parse.
    ``python-docx`` itself uses ``resolve_entities=False``, which disables XML entity
    expansion.
    """
    infos = archive.infolist()
    if len(infos) > ZIP_MAX_ENTRIES:
        raise UnprocessableError(
            "This document has too many embedded parts to process safely.",
            code="archive_rejected",
            details={"max_entries": ZIP_MAX_ENTRIES},
        )

    total = 0
    for info in infos:
        if info.file_size > ZIP_MAX_ENTRY_BYTES:
            raise UnprocessableError(
                "This document contains a part that is too large to process safely.",
                code="archive_rejected",
                details={"max_entry_bytes": ZIP_MAX_ENTRY_BYTES},
            )
        total += info.file_size
        if total > ZIP_MAX_UNCOMPRESSED_BYTES:
            raise UnprocessableError(
                "This document expands to more data than can be processed safely.",
                code="archive_rejected",
                details={"max_uncompressed_bytes": ZIP_MAX_UNCOMPRESSED_BYTES},
            )
        if info.compress_size and info.file_size > info.compress_size * ZIP_MAX_COMPRESSION_RATIO:
            raise UnprocessableError(
                "This document has a suspicious compression ratio and was rejected.",
                code="archive_rejected",
                details={"max_compression_ratio": ZIP_MAX_COMPRESSION_RATIO},
            )
    return {info.filename for info in infos}


def _sniff(prefix: bytes, payload: bytes, filename: str) -> Sniffed:
    # The PDF spec allows the header to appear within the first 1024 bytes.
    if PDF_MAGIC in payload[:1024]:
        return Sniffed("application/pdf", "pdf")
    if prefix.startswith(ZIP_MAGIC):
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                names = _check_archive(archive)
        except UnprocessableError:
            raise
        except (zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            raise UnprocessableError(
                "The uploaded archive is corrupt.", code="invalid_archive"
            ) from exc
        except (NotImplementedError, RuntimeError, ValueError, OSError) as exc:
            raise UnprocessableError(
                "The uploaded archive uses an unsupported format.", code="invalid_archive"
            ) from exc
        if "word/document.xml" in names:
            return Sniffed(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
            )
        raise UnprocessableError("Only DOCX documents are supported for zipped uploads.")
    if b"\x00" in prefix:
        raise UnprocessableError("The file looks binary. Upload a PDF, DOCX or TXT file.")
    try:
        payload.decode("utf-8")
        return Sniffed("text/plain", "txt")
    except UnicodeDecodeError:
        try:
            payload.decode("cp1252")
            return Sniffed("text/plain", "txt")
        except UnicodeDecodeError as exc:
            raise UnprocessableError(
                f"Could not read '{filename}' as text. Use UTF-8, PDF or DOCX."
            ) from exc


def save_upload(
    db: Session, *, owner_id: str, kind: FileKind, upload: UploadFile
) -> tuple[FileObject, bytes]:
    settings = get_settings()
    limit = settings.max_upload_bytes

    buffer = bytearray()
    size = 0
    while chunk := upload.file.read(64 * 1024):
        size += len(chunk)
        if size > limit:
            raise PayloadTooLargeError(
                f"File exceeds the {limit // (1024 * 1024)} MB limit.",
                details={"max_bytes": limit},
            )
        buffer.extend(chunk)

    payload = bytes(buffer)
    if not payload:
        raise UnprocessableError("The uploaded file is empty.")

    sniffed = _sniff(payload[:8], payload, upload.filename or "upload")

    storage_dir = settings.storage_path / kind.value
    storage_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(payload + utcnow().isoformat().encode()).hexdigest()[:32]
    generated = f"{digest}.{sniffed.extension}"
    target = storage_dir / generated
    target.write_bytes(payload)

    original_name = Path(upload.filename or f"upload.{sniffed.extension}").name[:255]
    file_object = FileObject(
        owner_id=owner_id,
        storage_key=f"{kind.value}/{generated}",
        original_name=original_name,
        mime=sniffed.mime,
        size_bytes=size,
        sha256=hashlib.sha256(payload).hexdigest(),
        kind=kind,
        created_at=utcnow(),
    )
    db.add(file_object)
    try:
        db.flush()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return file_object, payload


def absolute_path(file_object: FileObject) -> Path:
    settings = get_settings()
    storage_root = settings.storage_path.resolve()
    candidate = (storage_root / file_object.storage_key).resolve()
    if storage_root not in candidate.parents:
        raise UnprocessableError("Invalid file reference.")
    if not candidate.exists():
        raise UnprocessableError("The stored file is missing from disk.")
    return candidate


def extract_text(file_object: FileObject, payload: bytes | None = None) -> str:
    if payload is None:
        payload = absolute_path(file_object).read_bytes()

    if file_object.mime == "application/pdf":
        text = _extract_pdf(payload)
    elif file_object.mime.endswith("wordprocessingml.document"):
        text = _extract_docx(payload)
    else:
        text = _decode_text(payload)

    text = text.replace("\x00", "").strip()
    return text[:MAX_TEXT_CHARS]


def _extract_pdf(payload: bytes) -> str:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise UnprocessableError(
            "PDF support is not available on this server. Upload a DOCX or TXT file, "
            "or ask the administrator to install the PDF dependency.",
            code="pdf_support_unavailable",
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(payload))
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnprocessableError(
                "This PDF is password-protected. Remove the password and upload it again.",
                code="pdf_encrypted",
            )
        pages = [(page.extract_text() or "") for page in reader.pages]
        return "\n\n".join(pages)
    except UnprocessableError:
        raise
    except PdfReadError as exc:
        raise UnprocessableError(
            "This file is not a readable PDF. Re-export it as a text-based PDF and try again.",
            code="pdf_invalid",
        ) from exc
    except Exception as exc:
        logger.warning(
            "unexpected pdf extraction failure",
            extra={"exc_type": type(exc).__name__},
            exc_info=True,
        )
        raise UnprocessableError(
            "The PDF could not be processed. Re-export it as a text-based PDF and try again.",
            code="pdf_parse_failed",
        ) from exc


def _extract_docx(payload: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            _check_archive(archive)
    except UnprocessableError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        NotImplementedError,
        RuntimeError,
        ValueError,
        OSError,
    ) as exc:
        raise UnprocessableError(
            "The DOCX document could not be read.", code="invalid_docx"
        ) from exc

    try:
        import docx

        document = docx.Document(io.BytesIO(payload))
        blocks = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                blocks.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(blocks)
    except Exception as exc:
        raise UnprocessableError(
            "The DOCX document could not be read.", code="invalid_docx"
        ) from exc


def _decode_text(payload: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    return payload.decode("utf-8", errors="replace")


def delete_file(file_object: FileObject) -> None:
    try:
        absolute_path(file_object).unlink(missing_ok=True)
    except UnprocessableError:
        return
