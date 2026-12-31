"""Runs against a real PostgreSQL + pgvector when CALIGULA_TEST_DSN is set."""

import os

import psycopg
import pytest

from caligula.adapters.fixtures.case_directory import run_case
from caligula.application.evidence_store import EvidenceStore
from caligula.domain.model.documents import SourceKind
from conftest import FIXTURE, add_doc

DSN = os.environ.get("CALIGULA_TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="CALIGULA_TEST_DSN not set")


@pytest.fixture
def pg(blobs):
    from caligula.adapters.persistence.postgres import PostgresDocumentRepository

    repository = PostgresDocumentRepository(DSN)
    repository.conn.execute("DROP TABLE IF EXISTS custody_records, investigations, documents CASCADE")
    repository.init_schema()
    yield EvidenceStore(repository, blobs)
    repository.conn.close()


def test_fixture_verdict_matches_memory_store(pg, store):
    assert run_case(FIXTURE, pg).model_dump() == run_case(FIXTURE, store).model_dump()


def test_documents_are_append_only(pg):
    add_doc(pg, "a", "montant 120 TND")
    with pytest.raises(psycopg.errors.RaiseException):
        pg.repository.conn.execute("UPDATE documents SET text = 'montant 80 TND' WHERE id = 'a'")
    with pytest.raises(ValueError):
        add_doc(pg, "a", "again")


def test_hybrid_search_with_filters(pg):
    add_doc(pg, "award", "Marché n° 2026-017 attribué par gré à gré", kind=SourceKind.ARCHIVE, day=1)
    add_doc(pg, "other", "Rapport sur la pluviométrie", kind=SourceKind.OSINT, day=2)
    add_doc(pg, "late", "Marché n° 2026-017 : rectificatif", kind=SourceKind.OFFICIAL_LIVE, day=20)
    hits = pg.search("marché 2026-017", k=5)
    assert {h.doc_id for h in hits[:2]} == {"award", "late"}
    only_archive = pg.search("marché 2026-017", kinds=[SourceKind.ARCHIVE])
    assert [h.doc_id for h in only_archive] == ["award"]
    before = pg.search("marché 2026-017", observed_before=pg.get("other").observed_at)
    assert [h.doc_id for h in before] == ["award"]


def test_the_repository_reopens_a_connection_the_server_dropped(pg):
    """A database restart must not need an application restart."""
    add_doc(pg, "kept", "marché 2026-017 attribué par gré à gré")
    pg.repository._conn.close()
    assert pg.get("kept").id == "kept"
    add_doc(pg, "after", "rectificatif publié")
    assert {d.id for d in pg.repository.documents.values()} == {"kept", "after"}


def test_cases_are_isolated_in_postgres(pg):
    """Documents ingested under one case never leak into another case's listing, lookup, or search."""
    case_a = pg.for_case("CASE-A")
    case_b = pg.for_case("CASE-B")
    add_doc(case_a, "doc_1", "Marché n° 2026-017 attribué par gré à gré")
    assert list(case_a.documents) == ["doc_1"]
    assert list(case_b.documents) == []
    assert case_b.get("doc_1") is None
    assert case_b.search("marché 2026-017") == []
    # Case B can independently store a document with the same doc_id without colliding.
    add_doc(case_b, "doc_1", "الموازنة العامة في مصر مخصصات الحماية الاجتماعية")
    assert list(case_b.documents) == ["doc_1"]
    assert "الموازنة" in case_b.get("doc_1").text
    assert "Marché" in case_a.get("doc_1").text
    assert [h.doc_id for h in case_b.search("الموازنة العامة")] == ["doc_1"]
    assert case_a.search("الموازنة العامة") == []
