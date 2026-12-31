"""Composition root: the only place that picks concrete adapters."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

from caligula.adapters.persistence.blob_fs import FileBlobStorage
from caligula.adapters.persistence.ledger_jsonl import JsonlLedger
from caligula.adapters.persistence.memory import MemoryDocumentRepository
from caligula.application.evidence_store import EvidenceStore
from caligula.application.investigation.workspace import Connectors
from caligula.application.ports.sources import WebSearch
from caligula.application.ports.storage import Ledger


def open_store(dsn: str | None, blobs_dir: Path) -> EvidenceStore:
    blobs = FileBlobStorage(blobs_dir)
    if not dsn:
        return EvidenceStore(MemoryDocumentRepository(), blobs)
    from caligula.adapters.persistence.postgres import PostgresDocumentRepository

    repository = PostgresDocumentRepository(dsn)
    repository.init_schema()
    return EvidenceStore(repository, blobs)


def memory_store(blobs_dir: Path) -> EvidenceStore:
    return EvidenceStore(MemoryDocumentRepository(), FileBlobStorage(blobs_dir))


def open_ledger_factory(dsn: str | None, ledgers_dir: Path | None, store: EvidenceStore | None,
                        kind: str = "auto") -> Callable[[str], Ledger]:
    """One ledger per case. PostgreSQL when there is a database and the kind is not
    "jsonl"; otherwise JSON-lines files, as before.

    The factory hands back the same object for the same case id: two ledgers over one
    chain would each number their entries from their own list and fork it.
    """
    repository = store.repository if store is not None else None
    has_pg = hasattr(repository, "connection") or hasattr(repository, "conn")
    if kind == "postgres" and not (dsn and has_pg):
        raise ValueError("--ledger-store postgres requires --db")
    use_postgres = bool(dsn) and kind != "jsonl" and has_pg
    if use_postgres:
        from caligula.adapters.persistence.ledger_postgres import PostgresLedger

        connect = repository.connection if hasattr(repository, "connection") else (lambda: repository.conn)
        held: dict[str, Ledger] = {}
        lock = threading.Lock()

        def postgres_ledger(case_id: str) -> Ledger:
            with lock:
                if case_id not in held:
                    held[case_id] = PostgresLedger(case_id, connect)
                return held[case_id]

        return postgres_ledger

    directory = (ledgers_dir or Path("ledgers")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    held_jsonl: dict[str, Ledger] = {}
    jsonl_lock = threading.Lock()

    def jsonl_ledger(case_id: str) -> Ledger:
        target = (directory / f"{case_id}.jsonl").resolve()
        if not target.is_relative_to(directory) or target.parent != directory:
            raise ValueError(f"invalid case_id for ledger path: {case_id!r}")
        with jsonl_lock:
            if case_id not in held_jsonl:
                held_jsonl[case_id] = JsonlLedger(target)
            return held_jsonl[case_id]

    return jsonl_ledger


def open_case_repository(store: EvidenceStore | None, kind: str = "auto"):
    """Durable case store, or None to run exactly as before (nothing written)."""
    repository = store.repository if store is not None else None
    has_pg = hasattr(repository, "connection") or hasattr(repository, "conn")
    if kind == "postgres" and not has_pg:
        raise ValueError("--cases-store postgres requires --db")
    if kind == "none" or not has_pg:
        return None
    from caligula.adapters.persistence.cases_pg import PostgresCaseRepository

    connect = repository.connection if hasattr(repository, "connection") else (lambda: repository.conn)
    return PostgresCaseRepository(connect)


def live_connectors(search: WebSearch | None = None) -> Connectors:
    from caligula.adapters.media.text_extraction import PopplerTesseractExtractor
    from caligula.adapters.sources.telegram import TelegramClient
    from caligula.adapters.sources.wayback import WaybackClient
    from caligula.adapters.sources.web import LiveFetcher
    from caligula.adapters.sources.worldbank import WorldBankClient

    return Connectors(wayback=WaybackClient(), live=LiveFetcher(), funders=WorldBankClient(),
                      telegram=TelegramClient(), extractor=PopplerTesseractExtractor(), search=search)
