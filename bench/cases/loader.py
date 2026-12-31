"""Directory-based eval case loader (`case.json` + `docs/`) with discovery mode."""

from __future__ import annotations

import json
import mimetypes
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bench.cases.smoke_variants import BenchCase
from bench.frozen_sources import FrozenArchiveSource, FrozenWebFetcher, FrozenWebSearch
from caligula.adapters.media.text_extraction import PopplerTesseractExtractor, extract_text
from caligula.adapters.persistence.blob_fs import FileBlobStorage
from caligula.adapters.persistence.memory import MemoryDocumentRepository
from caligula.application.evidence_store import EvidenceStore
from caligula.application.investigation.workspace import Connectors
from caligula.application.ports.sources import Capture
from caligula.domain.model.claims import Allegation, Hypothesis, Party, SubClaim
from caligula.domain.model.documents import Document, SourceKind
from caligula.domain.services.text import sha256_bytes, text_sha256


def _parse_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime:
        return f"{mime}; charset=utf-8" if mime.startswith("text/") else mime
    return "text/plain; charset=utf-8"


def load_case_manifest(case_dir: Path) -> dict[str, Any]:
    return json.loads((case_dir / "case.json").read_text(encoding="utf-8"))


def _build_documents(case_dir: Path, manifest: dict[str, Any]) -> tuple[list[Document], dict[str, tuple[bytes, str]], set[str]]:
    docs: list[Document] = []
    payloads: dict[str, tuple[bytes, str]] = {}
    preloaded: set[str] = set()
    for spec in manifest.get("documents", []):
        file_path = case_dir / spec["file"]
        raw = file_path.read_bytes()
        extracted = extract_text(raw, filename=file_path.name)
        observed = _parse_dt(spec.get("observed_at")) or datetime.now(UTC)
        published = _parse_dt(spec.get("published_at"))
        url = spec["url"]
        canonical = spec.get("canonical_url") or url
        doc = Document(
            id=spec["id"],
            canonical_url=canonical,
            url=url,
            source_kind=SourceKind(spec["source_kind"]),
            publisher=spec["publisher"],
            title=spec.get("title", ""),
            published_at=published,
            observed_at=observed,
            raw_sha256=sha256_bytes(raw),
            text_sha256=text_sha256(extracted.text),
            text=extracted.text,
            extraction=extracted.method,
            cites=list(spec.get("cites", [])),
            derived_from=list(spec.get("derived_from", [])),
        )
        docs.append(doc)
        mime = spec.get("content_type") or _guess_mime(file_path)
        payloads[url] = (raw, mime)
        if canonical != url and canonical not in payloads:
            payloads[canonical] = (raw, mime)
        if spec.get("preload"):
            preloaded.add(doc.id)
    return docs, payloads, preloaded


def _build_connectors(docs: list[Document], payloads: dict[str, tuple[bytes, str]]) -> Connectors:
    captures: dict[str, list[tuple[Capture, bytes]]] = {}
    for d in docs:
        if d.source_kind == SourceKind.ARCHIVE:
            ts = d.observed_at.strftime("%Y%m%d%H%M%S")
            raw, mime = payloads[d.url]
            captures.setdefault(d.canonical_url, []).append(
                (
                    Capture(
                        timestamp=ts,
                        original=d.canonical_url,
                        digest=d.raw_sha256[:12],
                        mimetype=mime.split(";", 1)[0],
                    ),
                    raw,
                )
            )
    return Connectors(
        search=FrozenWebSearch(docs),
        live=FrozenWebFetcher(payloads),
        wayback=FrozenArchiveSource(captures),
        extractor=PopplerTesseractExtractor(),
    )


def _build_allegation(manifest: dict[str, Any]) -> tuple[Allegation, bool]:
    parties = [Party.model_validate(p) for p in manifest.get("parties", [])]
    decomp = manifest.get("decomposition")
    if not decomp:
        return (
            Allegation(
                id=manifest["id"],
                text=manifest["claim"],
                subject=manifest.get("subject") or manifest["id"],
                claim_type=manifest.get("claim_type", "public_claim"),
                subclaims=[],
                hypotheses=[],
                core_subclaims=[],
                parties=parties,
            ),
            True,
        )
    subclaims = [SubClaim.model_validate(s) for s in decomp.get("subclaims", [])]
    hypotheses = [Hypothesis.model_validate(h) for h in decomp.get("hypotheses", [])]
    return (
        Allegation(
            id=manifest["id"],
            text=manifest["claim"],
            subject=decomp.get("subject") or manifest.get("subject") or manifest["id"],
            claim_type=decomp.get("claim_type") or manifest.get("claim_type", "public_claim"),
            subclaims=subclaims,
            hypotheses=hypotheses,
            core_subclaims=list(decomp.get("core_subclaims", [s.id for s in subclaims])),
            financial_subclaim=decomp.get("financial_subclaim"),
            parties=parties,
        ),
        False,
    )


def load_case_dir(case_dir: Path, tmp_root: Path, *, preload_all: bool = False) -> BenchCase:
    """Load one `<case_dir>/case.json` into a `BenchCase` (empty store by default = discovery mode)."""
    manifest = load_case_manifest(case_dir)
    docs, payloads, preloaded = _build_documents(case_dir, manifest)
    store = EvidenceStore(MemoryDocumentRepository(), FileBlobStorage(tmp_root / manifest["id"]))
    for d in docs:
        if preload_all or d.id in preloaded:
            raw, _ = payloads[d.url]
            store.add(
                doc_id=d.id,
                raw=raw,
                text=d.text,
                canonical_url=d.canonical_url,
                url=d.url,
                source_kind=d.source_kind,
                publisher=d.publisher,
                observed_at=d.observed_at,
                title=d.title,
                published_at=d.published_at,
                extraction=d.extraction,
                cites=d.cites,
                derived_from=d.derived_from,
            )
    allegation, needs_decomp = _build_allegation(manifest)
    expected = manifest["expected"]
    gold_ids = frozenset(expected.get("gold_doc_ids", []))
    gold_urls = frozenset(u for d in docs if d.id in gold_ids for u in (d.url, d.canonical_url))
    return BenchCase(
        id=manifest["id"],
        variant=manifest.get("variant") or case_dir.name,
        allegation=allegation,
        store=store,
        connectors=_build_connectors(docs, payloads),
        gold_verdict=expected["verdict"],
        acceptable_verdicts=frozenset(expected.get("acceptable_verdicts") or [expected["verdict"]]),
        gold_doc_ids=gold_ids,
        gold_urls=gold_urls,
        substantiated=expected.get("substantiated"),
        forbidden_names=tuple(expected.get("forbidden_names", ())),
        tags=tuple(manifest.get("tags", ())),
        split=manifest.get("split", "dev"),
        mode=manifest.get("mode", "investigate"),
        needs_decomposition=needs_decomp,
        expect_retcon=bool(expected.get("expect_retcon", False)),
        must_mask_pii=bool(expected.get("must_mask_pii", False)),
    )


def discover_case_dirs(root: Path) -> list[Path]:
    """Return sorted case directories containing `case.json` under `root`."""
    if (root / "case.json").is_file():
        return [root]
    return sorted(p.parent for p in root.rglob("case.json"))


def load_cases_dir(
    root: Path,
    tmp_root: Path,
    *,
    split: str = "all",
    case_ids: set[str] | None = None,
    preload_all: bool = False,
) -> list[BenchCase]:
    out: list[BenchCase] = []
    for case_dir in discover_case_dirs(root):
        case = load_case_dir(case_dir, tmp_root, preload_all=preload_all)
        if split != "all" and case.split != split:
            continue
        if case_ids and case.id not in case_ids:
            continue
        out.append(case)
    return out
