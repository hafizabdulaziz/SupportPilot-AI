"""Safe document validation and text extraction.

Supported formats: PDF, DOCX, TXT, Markdown and CSV. File extensions are
checked together with binary magic/structure; uploaded bytes are never
executed or imported. Extraction is bounded by configured size/character/page
limits so malicious files cannot exhaust resources.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import List
from xml.etree import ElementTree

from app.config import settings
from app.knowledge.errors import (
    DocumentExtractionError,
    InvalidDocumentContentError,
    UnsupportedDocumentError,
    UploadTooLargeError,
)

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md", ".markdown", ".csv")
TEXT_EXTENSIONS = (".txt", ".md", ".markdown", ".csv")
_MAX_DOCX_ZIP_MEMBERS = 5000
_MAX_DOCX_XML_BYTES = 10 * 1024 * 1024
_MAX_CSV_ROWS = 50000
_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._ ()\-]+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class ExtractedPage:
    text: str
    page_number: int | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    pages: List[ExtractedPage]
    page_count: int
    kind: str


def sanitize_filename(filename: str | None) -> str:
    """Returns a safe display-only filename; never used as a storage path."""

    raw = (filename or "").replace("\\", "/")
    base = Path(raw).name.strip()
    base = "".join(ch for ch in base if ord(ch) >= 32 and ord(ch) != 127)
    base = _FILENAME_SAFE_RE.sub("_", base)
    base = base.lstrip(".").strip()
    if len(base) > 200:
        stem = Path(base).stem[:150]
        suffix = Path(base).suffix[:20]
        base = stem + suffix
    return base or "document"


def file_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def normalize_text(text: str) -> str:
    """Normalizes whitespace/control characters while preserving structure."""

    if not isinstance(text, str):
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\ufeff", "")
    cleaned = _CONTROL_RE.sub("", cleaned)
    cleaned = cleaned.replace("\u00a0", " ")
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{4,}", "\n\n\n", cleaned)
    return cleaned.strip()


def _check_extracted_size(pages: List[ExtractedPage]) -> List[ExtractedPage]:
    limit = max(1000, int(settings.knowledge_max_extracted_chars))
    total = 0
    normalized: List[ExtractedPage] = []
    for page in pages:
        text = normalize_text(page.text)
        if not text:
            continue
        total += len(text)
        if total > limit:
            raise DocumentExtractionError(
                "The document contains more text than the configured processing limit.",
                error_code="extracted_content_too_large",
            )
        normalized.append(ExtractedPage(text=text, page_number=page.page_number))
    if not normalized:
        raise InvalidDocumentContentError(
            "No readable text could be extracted from the document.",
            error_code="empty_document",
        )
    return normalized


def _extract_text_file(data: bytes) -> str:
    if b"\x00" in data:
        raise InvalidDocumentContentError(
            "Binary content is not allowed for this file type.",
            error_code="binary_content_not_allowed",
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InvalidDocumentContentError(
            "Text files must be valid UTF-8 encoded.",
            error_code="invalid_text_encoding",
        ) from exc
    return normalize_text(text)


def _extract_csv(text: str) -> str:
    if len(text) > max(1000, int(settings.knowledge_max_extracted_chars)):
        raise DocumentExtractionError(
            "The document contains more text than the configured processing limit.",
            error_code="extracted_content_too_large",
        )
    rows: List[str] = []
    try:
        reader = csv.reader(io.StringIO(text))
        for index, row in enumerate(reader):
            if index >= _MAX_CSV_ROWS:
                raise DocumentExtractionError(
                    "The CSV file has too many rows to process safely.",
                    error_code="csv_row_limit_exceeded",
                )
            cells = [cell.strip() for cell in row if cell and cell.strip()]
            if not cells:
                continue
            line = " | ".join(" ".join(cell.split()) for cell in cells)
            if len(line) > 4000:
                line = line[:4000].rstrip() + "..."
            rows.append(line)
    except csv.Error as exc:
        raise InvalidDocumentContentError(
            "The CSV file could not be parsed safely.",
            error_code="invalid_csv",
        ) from exc
    return normalize_text("\n".join(rows))


def _extract_pdf(data: bytes) -> List[ExtractedPage]:
    if not data.startswith(b"%PDF-"):
        raise UnsupportedDocumentError(
            "File content does not match the PDF format.",
            error_code="file_signature_mismatch",
        )
    try:
        from pypdf import PdfReader
    except Exception as exc:  # pragma: no cover - dependency/config error
        raise DocumentExtractionError(
            "PDF processing support is not available on the server.",
            error_code="pdf_support_unavailable",
        ) from exc
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if getattr(reader, "is_encrypted", False):
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                raise DocumentExtractionError(
                    "Password-protected PDFs are not supported.",
                    error_code="encrypted_pdf",
                )
        max_pages = max(1, int(settings.knowledge_max_pdf_pages))
        if len(reader.pages) > max_pages:
            raise DocumentExtractionError(
                "The PDF contains too many pages to process safely.",
                error_code="pdf_page_limit_exceeded",
            )
        pages: List[ExtractedPage] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            if text.strip():
                pages.append(ExtractedPage(text=text, page_number=index))
        return pages
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError(
            "The PDF could not be read.",
            error_code="pdf_extraction_failed",
        ) from exc


def _extract_docx(data: bytes) -> List[ExtractedPage]:
    if not data.startswith(b"PK"):
        raise UnsupportedDocumentError(
            "File content does not match the DOCX format.",
            error_code="file_signature_mismatch",
        )
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise UnsupportedDocumentError(
            "File content is not a valid DOCX archive.",
            error_code="file_signature_mismatch",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > _MAX_DOCX_ZIP_MEMBERS:
                raise DocumentExtractionError(
                    "The DOCX archive contains too many entries.",
                    error_code="docx_archive_too_large",
                )
            names = {info.filename for info in infos}
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                raise UnsupportedDocumentError(
                    "File content is not a valid DOCX document.",
                    error_code="file_signature_mismatch",
                )
            total_uncompressed = sum(max(0, info.file_size) for info in infos)
            if total_uncompressed > _MAX_DOCX_XML_BYTES * 3:
                raise DocumentExtractionError(
                    "The DOCX archive expands beyond the safe processing limit.",
                    error_code="docx_archive_too_large",
                )
            info = archive.getinfo("word/document.xml")
            if info.file_size > _MAX_DOCX_XML_BYTES:
                raise DocumentExtractionError(
                    "The DOCX document content is too large to process safely.",
                    error_code="docx_archive_too_large",
                )
            xml_bytes = archive.read(info)
    except (DocumentExtractionError, UnsupportedDocumentError):
        raise
    except (zipfile.BadZipFile, KeyError, RuntimeError, OSError) as exc:
        raise DocumentExtractionError(
            "The DOCX document could not be opened safely.",
            error_code="docx_extraction_failed",
        ) from exc

    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise DocumentExtractionError(
            "The DOCX document XML could not be parsed.",
            error_code="docx_extraction_failed",
        ) from exc

    paragraphs: List[str] = []
    word_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for element in root.iter():
        if element.tag == word_ns + "p":
            parts: List[str] = []
            for child in element.iter():
                if child.tag == word_ns + "t" and child.text:
                    parts.append(child.text)
                elif child.tag == word_ns + "tab":
                    parts.append("\t")
                elif child.tag == word_ns + "br":
                    parts.append("\n")
            line = "".join(parts).strip()
            if line:
                paragraphs.append(line)
    text = "\n\n".join(paragraphs)
    return [ExtractedPage(text=text, page_number=None)] if text.strip() else []


def extract_document(data: bytes, extension: str) -> ExtractedDocument:
    """Validates and extracts text from uploaded bytes."""

    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise InvalidDocumentContentError(
            "The uploaded file is empty.",
            error_code="empty_file",
        )
    raw = bytes(data)
    max_bytes = max(1024, int(settings.knowledge_max_upload_bytes))
    if len(raw) > max_bytes:
        raise UploadTooLargeError(
            "The uploaded file exceeds the maximum allowed size.",
            error_code="document_too_large",
        )
    ext = (extension or "").strip().lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedDocumentError(
            "Unsupported document format. Allowed formats: PDF, DOCX, TXT, Markdown, CSV.",
            error_code="unsupported_file_type",
        )

    if ext == ".pdf":
        pages = _extract_pdf(raw)
        kind = "pdf"
        page_count = len(pages)
    elif ext == ".docx":
        pages = _extract_docx(raw)
        kind = "docx"
        page_count = max(1, len(pages))
    else:
        text = _extract_text_file(raw)
        if not text.strip():
            raise InvalidDocumentContentError(
                "No readable text could be extracted from the document.",
                error_code="empty_document",
            )
        if ext == ".csv":
            text = _extract_csv(text)
            kind = "csv"
        elif ext in (".md", ".markdown"):
            kind = "markdown"
        else:
            kind = "text"
        pages = [ExtractedPage(text=text, page_number=None)]
        page_count = 1

    normalized = _check_extracted_size(pages)
    return ExtractedDocument(pages=normalized, page_count=page_count, kind=kind)
