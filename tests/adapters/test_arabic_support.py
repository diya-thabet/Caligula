"""End-to-end Arabic support checks across validation, BM25 search, OCR langs, and public replies."""

from datetime import UTC, datetime

from caligula.adapters.media.text_extraction import resolve_ocr_langs
from caligula.adapters.persistence.memory import MemoryDocumentRepository
from caligula.adapters.persistence.search import BM25
from caligula.adapters.presenters.public_reply import language
from caligula.domain.model.claims import Allegation, SubClaim
from caligula.domain.model.documents import Document, SourceKind
from caligula.domain.model.evidence import EvidenceEdge, Relation
from caligula.domain.services.text import sha256_bytes, text_sha256
from caligula.domain.services.validation import validate_edges


def test_arabic_quote_validation_handles_tashkeel_bidi_and_alef_variants():
    raw_text = "\u200fبموجب الأمرُ الرّئاسيّ عدد 2026-0412 بمبلغ ١٢٠ مليون دِينَار بالتفاوض المباشر.\u200e"
    doc = Document(
        id="jort_ar",
        canonical_url="https://jort.example.tn/ar/2026/0412",
        url="https://jort.example.tn/ar/2026/0412",
        source_kind=SourceKind.ARCHIVE,
        publisher="الرائد الرسمي",
        observed_at=datetime(2026, 2, 20, tzinfo=UTC),
        raw_sha256=sha256_bytes(raw_text.encode()),
        text_sha256=text_sha256(raw_text),
        text=raw_text,
    )
    repo = MemoryDocumentRepository()
    repo.add(doc)

    class _Corpus:
        def get(self, doc_id: str):
            return repo.get(doc_id)

        def intact(self, _doc: Document) -> bool:
            return True

    allegation = Allegation(
        id="AR-1",
        text="تم إسناد الصفقة بالتفاوض المباشر",
        subject="صفقة",
        claim_type="corruption_procurement",
        subclaims=[SubClaim(id="C1", statement="تم إسناد الصفقة بالتفاوض المباشر")],
        hypotheses=[],
        core_subclaims=["C1"],
    )
    kept, rejected = validate_edges(
        _Corpus(),
        allegation,
        [EvidenceEdge(doc_id="jort_ar", subclaim_id="C1", relation=Relation.SUPPORTS,
                      quote="بموجب الامر الرئاسي عدد 2026-0412 بمبلغ 120 مليون دينار")],
    )
    assert len(kept) == 1
    assert rejected == []


def test_bm25_matches_arabic_orthography_and_tashkeel():
    bm25 = BM25({
        "d1": "إسناد الصفقة العمومية بموجب الأمر الحكومي عدد ٤١٢ لسنة ٢٠٢٦ في شركة الكهرباء",
        "d2": "تقرير الطقس في تونس",
    })
    scores = bm25.scores("اسناد الامر 412 شركه")
    assert "d1" in scores
    assert "d2" not in scores


def test_public_reply_detects_arabic():
    assert language("تم إسناد الصفقة العمومية عدد 2026-017 دون طلب عروض") == "ar"
    assert language("Le marché public 2026-017 a été attribué sans appel d'offres") == "fr"
    assert language("The public contract was awarded without competitive bidding") == "en"


def test_resolve_ocr_langs_returns_non_empty_string():
    resolved = resolve_ocr_langs("ara+fra+eng")
    assert isinstance(resolved, str) and len(resolved) >= 3
