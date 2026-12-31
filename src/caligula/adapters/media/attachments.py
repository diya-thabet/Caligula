"""Adapter-layer ingestion for user-attached case files (parsing, OCR, EXIF strip, PII masking).

Validates every uploaded file against domain security/integrity/relevance rules before storing
its sanitized bytes and extracted text into a case's isolated `EvidenceStore`.
"""

from __future__ import annotations

import io
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime

from PIL import Image, ImageFile

from caligula.adapters.media.image_sanitizer import CustodyRecord, sanitize_upload
from caligula.adapters.media.text_extraction import OCR_LANGS, _pdf_pages, extract_text
from caligula.application.evidence_store import EvidenceStore
from caligula.domain.model.documents import Document, SourceKind
from caligula.domain.services.attachments import (
    IMAGE_EXTENSIONS,
    MAX_IMAGE_PIXELS,
    MAX_PDF_PAGES,
    AttachmentError,
    RejectionCode,
    check_case_relevance,
    clean_extracted_text,
    make_doc_id,
    sanitize_filename,
    validate_raw_attachment,
    validate_readable_text,
)
from caligula.domain.services.privacy import minimise
from caligula.domain.services.text import sha256_bytes

# Refuse truncated images loudly instead of silently decoding garbage.
ImageFile.LOAD_TRUNCATED_IMAGES = False


@dataclass(frozen=True)
class PreparedAttachment:
    filename: str
    doc_id: str
    raw_bytes: bytes
    text: str
    extraction: str  # plain | html | pdf_text | ocr
    raw_sha256: str
    pii_masked: dict[str, int]
    custody: CustodyRecord | None = None


def prepare_attachment(
    filename: str,
    raw: bytes,
    *,
    claim: str = "",
    existing_hashes: set[str] | None = None,
    ocr_langs: str = OCR_LANGS,
    now: datetime | None = None,
) -> tuple[PreparedAttachment | None, AttachmentError | None]:
    """Validate, sanitize, parse/OCR, PII-minimize, and relevance-check a single uploaded file."""
    err = validate_raw_attachment(filename, raw)
    if err is not None:
        return None, err

    clean_name, ext = sanitize_filename(filename)
    received_at = now or datetime.now(UTC)

    # Deduplicate on exact original bytes before running expensive OCR.
    orig_hash = sha256_bytes(raw)
    if existing_hashes and orig_hash in existing_hashes:
        return None, AttachmentError(
            clean_name,
            RejectionCode.DUPLICATE_FILE,
            "an identical copy of this file is already attached to this case",
        )

    bytes_to_store = raw
    custody: CustodyRecord | None = None

    # Format-specific integrity + decompression-bomb + EXIF stripping.
    if ext in IMAGE_EXTENSIONS:
        try:
            old_max = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
            try:
                with Image.open(io.BytesIO(raw)) as probe:
                    w, h = probe.size
                    if w * h > MAX_IMAGE_PIXELS:
                        return None, AttachmentError(
                            clean_name,
                            RejectionCode.MALICIOUS_FILE,
                            f"image dimensions ({w}x{h}) exceed safe pixel limit (possible decompression bomb)",
                        )
                    probe.verify()
                # Re-open and fully decode pixels to catch truncated/corrupted image streams.
                with Image.open(io.BytesIO(raw)) as full:
                    full.load()
            finally:
                Image.MAX_IMAGE_PIXELS = old_max
        except Image.DecompressionBombError:
            return None, AttachmentError(
                clean_name,
                RejectionCode.MALICIOUS_FILE,
                "image exceeds safe decompression limit (possible decompression bomb)",
            )
        except Exception:
            return None, AttachmentError(
                clean_name,
                RejectionCode.CORRUPTED_FILE,
                "image file is corrupted, truncated, or cannot be decoded",
            )
        sanitized = sanitize_upload(raw, received_at)
        bytes_to_store = sanitized.data
        custody = sanitized.custody
        if existing_hashes and sha256_bytes(bytes_to_store) in existing_hashes:
            return None, AttachmentError(
                clean_name,
                RejectionCode.DUPLICATE_FILE,
                "an identical copy of this image is already attached to this case",
            )
    elif ext == ".pdf":
        try:
            pages = _pdf_pages(raw)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError):
            return None, AttachmentError(
                clean_name,
                RejectionCode.CORRUPTED_FILE,
                "PDF structure is corrupted, truncated, or unreadable by poppler",
            )
        if pages > MAX_PDF_PAGES:
            return None, AttachmentError(
                clean_name,
                RejectionCode.TOO_MANY_PAGES,
                f"PDF has {pages} pages, exceeding the {MAX_PDF_PAGES}-page limit",
            )

    # Extract text (text layer first; OCR fallback for scanned PDFs and images).
    try:
        extracted = extract_text(bytes_to_store, clean_name, langs=ocr_langs)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None, AttachmentError(
            clean_name,
            RejectionCode.CORRUPTED_FILE,
            "failed to extract text or run OCR on the file (corrupted or malformed content)",
        )
    except Exception:
        return None, AttachmentError(
            clean_name,
            RejectionCode.CORRUPTED_FILE,
            "file could not be parsed cleanly",
        )

    cleaned = clean_extracted_text(extracted.text)
    read_err = validate_readable_text(clean_name, cleaned)
    if read_err is not None:
        return None, read_err

    # Mask personal identifiers (phone, email, ID, IBAN/RIB) in working text while keeping raw hash.
    masked_text, pii_counts = minimise(cleaned)

    rel_err = check_case_relevance(claim, clean_name, masked_text)
    if rel_err is not None:
        return None, rel_err

    doc_id = make_doc_id(clean_name, bytes_to_store)
    return PreparedAttachment(
        filename=clean_name,
        doc_id=doc_id,
        raw_bytes=bytes_to_store,
        text=masked_text,
        extraction=extracted.method,
        raw_sha256=sha256_bytes(bytes_to_store),
        pii_masked=pii_counts,
        custody=custody,
    ), None


def store_prepared_attachments(
    store: EvidenceStore,
    prepared: list[PreparedAttachment],
    *,
    by: str,
    now: datetime | None = None,
) -> list[Document]:
    """Persist validated attachments into a case-scoped EvidenceStore."""
    ts = now or datetime.now(UTC)
    stored: list[Document] = []
    for item in prepared:
        doc_id = item.doc_id
        if store.get(doc_id) is not None:
            # Avoid collision on same-named files with different content.
            suffix = 2
            while store.get(f"{doc_id}_{suffix}") is not None:
                suffix += 1
            doc_id = f"{doc_id}_{suffix}"
        doc = store.add(
            doc_id=doc_id,
            raw=item.raw_bytes,
            text=item.text,
            extraction=item.extraction,
            canonical_url=f"upload://{doc_id}/{item.filename}",
            url=f"upload://{doc_id}/{item.filename}",
            source_kind=SourceKind.CONTRIBUTOR,
            publisher=f"Attached by {by}",
            title=item.filename,
            observed_at=ts,
        )
        stored.append(doc)
    return stored
