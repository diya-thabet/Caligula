"""Pure-domain validation, security screening, and case-relevance checks for uploaded attachments.

No I/O or media libraries live here (hexagonal rule). Media decoding, EXIF stripping,
and OCR happen in `adapters/media/attachments.py`, which delegates policy decisions here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum

from caligula.domain.services.text import fold_arabic, sha256_bytes

MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024  # 15 MB per file
MAX_ATTACHMENTS_PER_CASE = 10
MAX_PDF_PAGES = 50
MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard (~40 MP)
MIN_READABLE_CHARS = 15

ALLOWED_EXTENSIONS = frozenset({
    ".pdf", ".txt", ".md", ".csv", ".json", ".html", ".htm",
    ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff",
})

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"})
TEXT_EXTENSIONS = frozenset({".txt", ".md", ".csv", ".json", ".html", ".htm"})

BLOCKED_DANGEROUS_EXTENSIONS = frozenset({
    ".exe", ".dll", ".so", ".dylib", ".elf", ".bin", ".com", ".msi", ".scr",
    ".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1", ".vbs", ".wsf",
    ".js", ".mjs", ".cjs", ".ts", ".php", ".py", ".rb", ".pl", ".jar", ".war",
    ".svg", ".svgz", ".docm", ".xlsm", ".pptm", ".hta",
})

# Magic-byte prefixes for executable/script/archive payloads that must never enter the corpus.
_DANGEROUS_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\x7fELF", "ELF executable binary"),
    (b"MZ", "Windows PE/MZ executable"),
    (b"\xcf\xfa\xed\xfe", "Mach-O executable"),
    (b"\xfe\xed\xfa\xcf", "Mach-O executable"),
    (b"\xce\xfa\xed\xfe", "Mach-O executable"),
    (b"\xca\xfe\xba\xbe", "Mach-O / Java class binary"),
    (b"PK\x03\x04", "ZIP/archive container"),
    (b"PK\x05\x06", "ZIP/archive container"),
    (b"\x1f\x8b", "GZIP compressed archive"),
    (b"Rar!\x1a\x07", "RAR archive"),
    (b"7z\xbc\xaf\x27\x1c", "7-Zip archive"),
)

_SCRIPT_PREFIX_RE = re.compile(rb"^\s*(?:#!|<\?php\b|<svg\b)", re.IGNORECASE)
_XXE_RE = re.compile(rb"<!DOCTYPE\b[^>]*<!ENTITY\b", re.IGNORECASE | re.DOTALL)
_SVG_SNIFF_RE = re.compile(rb"(?is)<\s*svg\b")

# Active/executable PDF dictionary keys that indicate scripted or exploit-bearing PDFs.
_PDF_HAZARD_RE = re.compile(
    rb"/(?:JavaScript|JS|Launch|AA|EmbeddedFile|RichMedia|XFA)\b",
)
_PDF_OPENACTION_HAZARD_RE = re.compile(
    rb"/OpenAction\b.{0,240}/(?:JS|JavaScript|Launch|URI|GoToR)\b",
    re.DOTALL,
)
_PDF_ENCRYPT_RE = re.compile(rb"/Encrypt\b")

_READABLE_CHAR_RE = re.compile(r"[A-Za-z0-9\u00C0-\u024F\u0600-\u06FF\u0750-\u077F]")
_TOKEN_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u0600-\u06FF]{3,}")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_AR_PREFIX_RE = re.compile(r"^(?:وال|بال|كال|فال|لل|ال)")
_SLUG_RE = re.compile(r"[^a-z0-9]+")

_STOPWORDS = frozenset({
    # English
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has", "had",
    "not", "but", "about", "into", "over", "under", "between", "after", "before", "their", "there",
    "which", "what", "when", "where", "who", "how", "why", "will", "would", "could", "should", "can",
    "may", "might", "also", "more", "most", "other", "some", "such", "than", "then", "only", "total",
    "claim", "report", "case", "document", "official", "public", "state", "percent",
    # French
    "les", "des", "une", "dans", "pour", "par", "sur", "avec", "sans", "plus", "tout", "tous", "cette",
    "sont", "ete", "avoir", "fait", "comme", "mais", "entre", "apres", "avant", "selon", "dont", "leur",
    "leurs", "nous", "vous", "ils", "elles", "qui", "que", "quoi", "est", "pas", "aux", "du",
    # Arabic (folded via fold_arabic: أ/إ/آ->ا, ة->ه, ى->ي)
    "من", "في", "علي", "الي", "عن", "مع", "هذا", "هذه", "ذلك", "تلك", "التي", "الذي", "الذين", "هل",
    "ما", "ماذا", "كيف", "متي", "اين", "لماذا", "ان", "انه", "انها", "كان", "كانت", "يكون", "تكون",
    "تم", "تمثل", "يمثل", "اجمالي", "نسبه", "عامه", "العامه", "حول", "بين", "بعد", "قبل", "خلال",
    "ضد", "لديه", "لدي", "غير", "فقط", "ايضا", "او", "ثم", "حتي", "لكن", "كل", "بعض", "جميع",
})


class RejectionCode(StrEnum):
    EMPTY_FILE = "empty_file"
    TOO_LARGE = "too_large"
    TOO_MANY_FILES = "too_many_files"
    UNSUPPORTED_TYPE = "unsupported_type"
    MALICIOUS_FILE = "malicious_file"
    CORRUPTED_FILE = "corrupted_file"
    ENCRYPTED_FILE = "encrypted_file"
    TOO_MANY_PAGES = "too_many_pages"
    UNREADABLE_CONTENT = "unreadable_content"
    UNRELATED_TO_CLAIM = "unrelated_to_claim"
    DUPLICATE_FILE = "duplicate_file"


@dataclass(frozen=True)
class AttachmentError:
    filename: str
    code: RejectionCode
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"filename": self.filename, "code": self.code.value, "detail": self.detail}


def sanitize_filename(filename: str) -> tuple[str, str]:
    """Return (clean_name, lowercase_extension). Strips path components and control chars."""
    raw = (filename or "").replace("\x00", "").strip()
    # Strip any Unix or Windows path prefix so traversal like ../../etc/passwd cannot survive.
    base = raw.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    base = "".join(ch for ch in base if ord(ch) >= 32 and ch not in '<>:"|?*').strip(" .")
    if not base:
        base = "attachment"
    dot = base.rfind(".")
    ext = base[dot:].lower() if dot > 0 else ""
    return base, ext


def has_path_traversal(filename: str) -> bool:
    raw = filename or ""
    return "\x00" in raw or ".." in raw.replace("\\", "/").split("/") or raw.startswith(("/", "\\"))


def make_doc_id(filename: str, raw: bytes) -> str:
    clean, ext = sanitize_filename(filename)
    stem = clean[:-len(ext)] if ext and clean.lower().endswith(ext) else clean
    slug = _SLUG_RE.sub("_", stem.lower()).strip("_")[:32] or "file"
    return f"upload_{slug}_{sha256_bytes(raw)[:8]}"


def _is_binary_garbage(raw: bytes) -> bool:
    sample = raw[:8192]
    if b"\x00" in sample:
        return True
    if not sample:
        return False
    bad = sum(1 for b in sample if b < 9 or (13 < b < 32) or b == 127)
    return (bad / len(sample)) > 0.10


def _magic_matches_extension(ext: str, raw: bytes) -> str | None:
    """Return an error reason if magic bytes disagree with the declared extension, else None."""
    if ext == ".pdf":
        if not raw.startswith(b"%PDF-"):
            return "file has .pdf extension but does not start with a valid %PDF- header"
        return None
    if ext == ".png":
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return "file has .png extension but lacks a valid PNG signature"
        return None
    if ext in (".jpg", ".jpeg"):
        if not raw.startswith(b"\xff\xd8\xff"):
            return "file has JPEG extension but lacks a valid JPEG signature"
        return None
    if ext == ".webp":
        if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            return "file has .webp extension but lacks a valid RIFF/WEBP signature"
        return None
    if ext in (".tif", ".tiff"):
        if not (raw.startswith(b"II*\x00") or raw.startswith(b"MM\x00*")):
            return "file has TIFF extension but lacks a valid TIFF signature"
        return None
    if ext in TEXT_EXTENSIONS:
        if _is_binary_garbage(raw):
            return f"file has {ext} extension but contains binary or null bytes"
        if ext == ".json":
            try:
                json.loads(raw.decode("utf-8"))
            except Exception as exc:
                return f"corrupted JSON file: {exc}"
    return None


def validate_raw_attachment(filename: str, raw: bytes) -> AttachmentError | None:
    """Run all pure-domain security, size, extension, and magic-byte checks before parsing."""
    if has_path_traversal(filename):
        return AttachmentError(
            filename=filename or "attachment",
            code=RejectionCode.MALICIOUS_FILE,
            detail="filename contains path traversal or null-byte sequences",
        )
    clean_name, ext = sanitize_filename(filename)

    if len(raw) == 0:
        return AttachmentError(clean_name, RejectionCode.EMPTY_FILE, "file is empty (0 bytes)")
    if len(raw) > MAX_ATTACHMENT_BYTES:
        mb = len(raw) / (1024 * 1024)
        return AttachmentError(
            clean_name,
            RejectionCode.TOO_LARGE,
            f"file is {mb:.1f} MB, exceeding the {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB limit",
        )

    if ext in BLOCKED_DANGEROUS_EXTENSIONS:
        return AttachmentError(
            clean_name,
            RejectionCode.MALICIOUS_FILE,
            f"file type {ext!r} is blocked because it can carry executable or active script content",
        )
    if ext not in ALLOWED_EXTENSIONS:
        return AttachmentError(
            clean_name,
            RejectionCode.UNSUPPORTED_TYPE,
            f"unsupported file type {ext or '(none)'}; attach PDF, images (PNG/JPG/WEBP/TIFF), or text/CSV/JSON/HTML",
        )

    head = raw[:4096]
    for magic, label in _DANGEROUS_MAGIC:
        if raw.startswith(magic):
            return AttachmentError(
                clean_name,
                RejectionCode.MALICIOUS_FILE,
                f"disguised {label} detected in file header (declared as {ext})",
            )
    if _SCRIPT_PREFIX_RE.search(head):
        return AttachmentError(
            clean_name,
            RejectionCode.MALICIOUS_FILE,
            f"executable script or SVG header detected inside {clean_name}",
        )
    if _XXE_RE.search(head):
        return AttachmentError(
            clean_name,
            RejectionCode.MALICIOUS_FILE,
            "XML external entity (XXE) declaration detected",
        )
    if ext in (".txt", ".md", ".csv", ".json") and _SVG_SNIFF_RE.search(head):
        return AttachmentError(
            clean_name,
            RejectionCode.MALICIOUS_FILE,
            "embedded SVG payload detected inside text file",
        )

    mismatch = _magic_matches_extension(ext, raw)
    if mismatch:
        return AttachmentError(clean_name, RejectionCode.CORRUPTED_FILE, mismatch)

    if ext == ".pdf":
        if _PDF_ENCRYPT_RE.search(raw):
            return AttachmentError(
                clean_name,
                RejectionCode.ENCRYPTED_FILE,
                "PDF is password-protected or encrypted and cannot be verified",
            )
        if _PDF_HAZARD_RE.search(raw) or _PDF_OPENACTION_HAZARD_RE.search(raw):
            return AttachmentError(
                clean_name,
                RejectionCode.MALICIOUS_FILE,
                "PDF contains active scripts, launch actions, XFA, or embedded files",
            )
    return None


def clean_extracted_text(text: str) -> str:
    """Strip null bytes and non-printable control characters while preserving newlines and tabs."""
    cleaned = text.replace("\x00", "")
    return "".join(ch for ch in cleaned if ch in ("\n", "\r", "\t", "\f") or ord(ch) >= 32).strip()


def validate_readable_text(filename: str, text: str) -> AttachmentError | None:
    """Ensure parsing/OCR yielded meaningful human-readable content, not a blank or noise scan."""
    clean_name, _ = sanitize_filename(filename)
    readable_count = len(_READABLE_CHAR_RE.findall(text))
    if readable_count < MIN_READABLE_CHARS:
        return AttachmentError(
            clean_name,
            RejectionCode.UNREADABLE_CONTENT,
            f"extracted only {readable_count} readable character(s) — file appears blank, corrupted, or illegible",
        )
    return None


def _stem_token(tok: str) -> str:
    folded = fold_arabic(tok.lower())
    if any("\u0600" <= ch <= "\u06FF" for ch in folded):
        stripped = _AR_PREFIX_RE.sub("", folded)
        if len(stripped) >= 3:
            folded = stripped
    return folded


def _extract_signals(text: str) -> tuple[set[str], set[str]]:
    folded = fold_arabic(text.lower())
    terms = set()
    for raw_tok in _TOKEN_RE.findall(folded):
        tok = _stem_token(raw_tok)
        if len(tok) >= 3 and tok not in _STOPWORDS:
            terms.add(tok)
    numbers = set(_NUMBER_RE.findall(folded))
    return terms, numbers


def check_case_relevance(claim: str, filename: str, text: str) -> AttachmentError | None:
    """Detect completely unrelated attachments when a claim is provided.

    Uses language-agnostic folded token overlap (AR/FR/EN) plus shared figures/years/percentages.
    Only rejects when the claim itself has >= 3 substantive signals and the document shares ZERO
    topical terms and ZERO numbers with it.
    """
    if not claim or not claim.strip():
        return None
    claim_terms, claim_nums = _extract_signals(claim)
    if len(claim_terms) + len(claim_nums) < 3:
        return None
    doc_terms, doc_nums = _extract_signals(f"{filename} {text}")

    shared_nums = claim_nums & doc_nums
    if shared_nums:
        return None

    # Exact stem match OR 4+ char prefix match (handles Arabic/French morphological inflection).
    if claim_terms & doc_terms:
        return None
    for ct in claim_terms:
        if len(ct) >= 4 and any(dt.startswith(ct[:4]) or ct.startswith(dt[:4]) for dt in doc_terms if len(dt) >= 4):
            return None

    clean_name, _ = sanitize_filename(filename)
    return AttachmentError(
        clean_name,
        RejectionCode.UNRELATED_TO_CLAIM,
        "document shares no entities, keywords, or figures with the case claim and appears unrelated",
    )


def derive_claim_from_documents(docs: list[tuple[str, str]]) -> str:
    """When a user opens a case by attaching files without typing a claim, derive a clean prompt."""
    snippets = []
    for title, text in docs[:3]:
        first_lines = " ".join(line.strip() for line in text.splitlines() if line.strip())[:320]
        snippets.append(f"{title}: {first_lines}" if title else first_lines)
    joined = " | ".join(snippets)
    return f"Investigate and verify the factual claims in the attached document(s): {joined}"[:900]
