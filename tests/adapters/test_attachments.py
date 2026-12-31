"""End-to-end & edge-case tests for case document attachments (parsing, OCR, security, corruption, relevance)."""

from __future__ import annotations

import io
import json
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from caligula.adapters.api.app import USER_HEADER, create_app
from caligula.adapters.media.attachments import prepare_attachment
from caligula.adapters.media.text_extraction import ocr_available
from caligula.domain.services.attachments import (
    MAX_ATTACHMENT_BYTES,
    MAX_ATTACHMENTS_PER_CASE,
    RejectionCode,
    validate_raw_attachment,
)
from support import scripted_cases

AMIRA = {USER_HEADER: "Amira (investigator)"}
CLAIM_FR = "Le marché 2026-017 de 120 000 000 TND a été attribué sans appel d'offres à Société Zeta Travaux."
CLAIM_AR = "هل تمثل مخصصات الحماية الاجتماعية 27% من إجمالي إيرادات الموازنة العامة في مصر"


def _make_png(text: str | None = None, *, size: tuple[int, int] = (900, 180), exif_gps: bool = False) -> bytes:
    img = Image.new("RGB", size, color="white")
    if text:
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default(size=28)
        draw.text((28, 60), text, fill="black", font=font)
    buf = io.BytesIO()
    if exif_gps:
        exif = img.getexif()
        exif[0x010F] = "SecretPhoneModel"
        img.save(buf, format="PNG", exif=exif)
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


def _make_minimal_pdf(text: str) -> bytes:
    """Build a valid single-page PDF with an actual readable text layer."""
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 40 720 Td ({safe}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(out)


# --- Malicious file detection -----------------------------------------------------

@pytest.mark.parametrize("filename", [
    "payload.exe", "exploit.sh", "shell.php", "vector.svg", "macro.docm", "script.js", "dropper.bat",
])
def test_blocks_dangerous_extensions(filename):
    err = validate_raw_attachment(filename, b"some harmless looking content")
    assert err is not None and err.code is RejectionCode.MALICIOUS_FILE


@pytest.mark.parametrize("filename,raw", [
    ("report.pdf", b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 32),
    ("invoice.pdf", b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 32),
    ("notes.txt", b"#!/bin/bash\nrm -rf /\n"),
    ("notes.txt", b"<?php system($_GET['cmd']); ?>"),
    ("archive.txt", b"PK\x03\x04\x14\x00\x00\x00\x08\x00"),
    ("notes.txt", b"<svg onload='alert(1)'></svg>"),
    ("page.html", b"<!DOCTYPE foo [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]><html><body>&xxe;</body></html>"),
    ("../../etc/passwd.txt", b"root:x:0:0:root:/root:/bin/bash"),
    ("bad\x00name.txt", b"normal text inside file"),
])
def test_blocks_disguised_malicious_payloads_and_path_traversal(filename, raw):
    err = validate_raw_attachment(filename, raw)
    assert err is not None and err.code is RejectionCode.MALICIOUS_FILE


@pytest.mark.parametrize("payload", [
    b"%PDF-1.4\n1 0 obj << /JS (app.alert(1)) >> endobj\n%%EOF",
    b"%PDF-1.4\n1 0 obj << /JavaScript 2 0 R >> endobj\n%%EOF",
    b"%PDF-1.4\n1 0 obj << /Launch << /F (cmd.exe) >> >> endobj\n%%EOF",
    b"%PDF-1.4\n1 0 obj << /OpenAction << /S /URI /URI (http://evil.test) >> >> endobj\n%%EOF",
    b"%PDF-1.4\n1 0 obj << /EmbeddedFile << >> >> endobj\n%%EOF",
    b"%PDF-1.4\n1 0 obj << /XFA 9 0 R >> endobj\n%%EOF",
])
def test_blocks_malicious_active_pdf_actions(payload):
    err = validate_raw_attachment("decree.pdf", payload)
    assert err is not None and err.code is RejectionCode.MALICIOUS_FILE


# --- Corrupted, encrypted, empty, oversized, unsupported, unreadable files --------

def test_rejects_empty_oversized_and_unsupported_files():
    assert validate_raw_attachment("empty.txt", b"").code is RejectionCode.EMPTY_FILE
    assert validate_raw_attachment("huge.txt", b"a" * (MAX_ATTACHMENT_BYTES + 1)).code is RejectionCode.TOO_LARGE
    assert validate_raw_attachment("video.mp4", b"0000ftypmp42").code is RejectionCode.UNSUPPORTED_TYPE
    assert validate_raw_attachment("noext", b"plain text without extension").code is RejectionCode.UNSUPPORTED_TYPE


def test_rejects_encrypted_pdf_and_corrupted_formats():
    enc = b"%PDF-1.4\n1 0 obj << /Encrypt 2 0 R >> endobj\n%%EOF"
    assert validate_raw_attachment("locked.pdf", enc).code is RejectionCode.ENCRYPTED_FILE

    # Spoofed magic headers
    assert validate_raw_attachment("fake.pdf", b"not a pdf at all").code is RejectionCode.CORRUPTED_FILE
    assert validate_raw_attachment("fake.png", b"not a png at all").code is RejectionCode.CORRUPTED_FILE
    assert validate_raw_attachment("fake.jpg", b"not a jpeg at all").code is RejectionCode.CORRUPTED_FILE
    assert validate_raw_attachment("broken.json", b"{not valid json").code is RejectionCode.CORRUPTED_FILE
    assert validate_raw_attachment("binary.txt", b"abc\x00\x01\x02\x03def").code is RejectionCode.CORRUPTED_FILE

    # Truncated PNG (valid signature, broken body)
    valid_png = _make_png("Marché 2026-017")
    item, err = prepare_attachment("truncated.png", valid_png[:24], claim=CLAIM_FR)
    assert item is None and err is not None and err.code is RejectionCode.CORRUPTED_FILE

    # Corrupted PDF body (valid %PDF- header, invalid xref/structure)
    if shutil.which("pdfinfo"):
        item, err = prepare_attachment("broken.pdf", b"%PDF-1.4\ngarbage truncated body", claim=CLAIM_FR)
        assert item is None and err is not None and err.code is RejectionCode.CORRUPTED_FILE


def test_rejects_unreadable_script_only_html_and_blank_image():
    script_only = b"<html><head><script>alert('xss')</script><style>body{color:red}</style></head><body></body></html>"
    item, err = prepare_attachment("xss.html", script_only, claim=CLAIM_FR)
    assert item is None and err is not None and err.code is RejectionCode.UNREADABLE_CONTENT

    if ocr_available():
        blank_png = _make_png(None)
        item, err = prepare_attachment("blank.png", blank_png, claim=CLAIM_FR)
        assert item is None and err is not None and err.code is RejectionCode.UNREADABLE_CONTENT


# --- Unrelated / non-case-related files vs related Arabic/French files ------------

def test_rejects_unrelated_files_and_accepts_related_multilingual_files():
    recipe = "Chocolate cake recipe: mix 2 cups of flour, cocoa powder, butter, eggs, and bake for 35 minutes."
    item, err = prepare_attachment("cake.txt", recipe.encode("utf-8"), claim=CLAIM_AR)
    assert item is None and err is not None and err.code is RejectionCode.UNRELATED_TO_CLAIM

    unrelated_ar = "فاز فريق كرة القدم بالمباراة النهائية بثلاثة أهداف دون رد وسط حضور جماهيري كبير في الملعب."
    item, err = prepare_attachment("sports.txt", unrelated_ar.encode("utf-8"), claim=CLAIM_AR)
    assert item is None and err is not None and err.code is RejectionCode.UNRELATED_TO_CLAIM

    # Related Arabic document using Arabic-Indic numerals (٢٧%) and morphological variants.
    related_ar = "توضح بيانات موازنة ٢٠٢٤ أن مخصصات الحماية الاجتماعية بلغت ٢٧% من إيرادات الدولة المصرية."
    item, err = prepare_attachment("budget_egypt.txt", related_ar.encode("utf-8"), claim=CLAIM_AR)
    assert err is None and item is not None
    assert item.extraction == "plain"


def test_strips_html_scripts_and_masks_pii_in_attached_documents():
    html = (
        "<html><body><script>evil()</script>"
        "<p>Avis d'attribution du marché 2026-017 pour 120 000 000 TND. "
        "Contact whistleblower@example.org tel +216 98 123 456 CIN 08123456.</p></body></html>"
    ).encode()
    item, err = prepare_attachment("notice.html", html, claim=CLAIM_FR)
    assert err is None and item is not None
    assert item.extraction == "html"
    assert "evil()" not in item.text
    assert "whistleblower@example.org" not in item.text
    assert "[EMAIL]" in item.text and "[PHONE]" in item.text and "[ID]" in item.text
    assert "2026-017" in item.text


@pytest.mark.skipif(not ocr_available(), reason="tesseract/poppler not installed")
def test_ocr_and_pdf_extraction_work_end_to_end():
    # 1. Scanned PNG with EXIF metadata -> EXIF stripped + OCR text extracted.
    png = _make_png("Award notice 2026-017 amount 120000000 TND", exif_gps=True)
    item, err = prepare_attachment("scan.png", png, claim=CLAIM_FR)
    assert err is None and item is not None
    assert item.extraction == "ocr"
    assert item.custody is not None and item.custody.metadata.get("271") == "SecretPhoneModel"
    assert "2026" in item.text

    # 2. Text-layer PDF -> extracted via pdftotext (pdf_text).
    pdf = _make_minimal_pdf("Marche 2026-017 attribue a Societe Zeta Travaux pour 120 000 000 TND")
    pdf_item, pdf_err = prepare_attachment("award.pdf", pdf, claim=CLAIM_FR)
    assert pdf_err is None and pdf_item is not None
    assert pdf_item.extraction == "pdf_text"
    assert "2026-017" in pdf_item.text


# --- HTTP API integration: open with attachments + upload to existing case --------

def test_api_open_case_with_attachments_and_document_only_intake(store):
    service, _ = scripted_cases(store)
    client = TestClient(create_app(service))

    # 1. Reject malicious or unrelated attachment with structured 422 errors (never opens case).
    bad = client.post(
        "/api/cases/with-attachments",
        headers=AMIRA,
        data={"claim": CLAIM_FR, "mode": "investigate", "poc": "true", "case_id": "BAD-1"},
        files=[
            ("files", ("trojan.exe", b"MZ\x90\x00evil", "application/octet-stream")),
            ("files", ("cake.txt", b"Chocolate cake recipe with sugar flour butter eggs.", "text/plain")),
        ],
    )
    assert bad.status_code == 422
    codes = {e["filename"]: e["code"] for e in bad.json()["errors"]}
    assert codes == {"trojan.exe": "malicious_file", "cake.txt": "unrelated_to_claim"}
    assert client.get("/api/cases/BAD-1").status_code == 404

    # 2. Reject batch exceeding MAX_ATTACHMENTS_PER_CASE.
    too_many = client.post(
        "/api/cases/with-attachments",
        headers=AMIRA,
        data={"claim": CLAIM_FR, "mode": "investigate", "poc": "true"},
        files=[("files", (f"f{i}.txt", f"Marché 2026-017 clause {i}".encode(), "text/plain"))
               for i in range(MAX_ATTACHMENTS_PER_CASE + 1)],
    )
    assert too_many.status_code == 422
    assert too_many.json()["errors"][0]["code"] == "too_many_files"

    # 3. Valid document-only intake (blank claim derived from attached JSON document).
    payload = json.dumps({"marche": "2026-017", "montant_tnd": 120000000, "attributaire": "Zeta Travaux"}).encode()
    ok = client.post(
        "/api/cases/with-attachments",
        headers=AMIRA,
        data={"claim": "", "mode": "factcheck", "poc": "true", "case_id": "DOC-ONLY-1"},
        files=[("files", ("award.json", payload, "application/json"))],
    )
    assert ok.status_code == 202
    assert "award.json" in ok.json()["claim"]
    docs = client.get("/api/cases/DOC-ONLY-1/documents").json()["documents"]
    assert any(d["title"] == "award.json" and d["custody"]["bytes_intact"] for d in docs)

    # 4. Upload duplicate to existing case -> 422 duplicate_file + recorded in audit ledger.
    dup = client.post(
        "/api/cases/DOC-ONLY-1/documents/upload",
        headers=AMIRA,
        files=[("files", ("award_copy.json", payload, "application/json"))],
    )
    assert dup.status_code == 422
    assert dup.json()["errors"][0]["code"] == "duplicate_file"
    audit_actions = [e["action"] for e in client.get("/api/cases/DOC-ONLY-1/audit").json()["entries"]]
    assert "capture" in audit_actions and "attachment_rejected" in audit_actions
