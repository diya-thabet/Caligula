"""Frozen closed-corpus source adapters so every benchmarked model sees the exact same world."""

from __future__ import annotations

from datetime import UTC, datetime

from caligula.adapters.persistence.search import BM25, snippet
from caligula.application.ports.sources import ArchivedCopy, Capture, Fetched, SearchResult
from caligula.domain.model.documents import Document


class FrozenWebSearch:
    """`WebSearch` over a fixed corpus of documents (BM25 ranking, zero network)."""

    def __init__(self, documents: list[Document]):
        self._docs = list(documents)
        self._bm25 = BM25({d.id: f"{d.title} {d.text}" for d in self._docs})
        self._by_id = {d.id: d for d in self._docs}

    def search(self, query: str, k: int = 8, language: str | None = None) -> list[SearchResult]:
        scored = sorted(self._bm25.scores(query).items(), key=lambda item: (-item[1], item[0]))
        out: list[SearchResult] = []
        for doc_id, score in scored[:k]:
            if score <= 0:
                continue
            d = self._by_id[doc_id]
            out.append(SearchResult(title=d.title or d.id, url=d.url, snippet=snippet(d.text, query)))
        return out


class FrozenWebFetcher:
    """`WebFetcher` serving pre-recorded bytes for URLs inside the frozen corpus only."""

    def __init__(self, payloads: dict[str, tuple[bytes, str]]):
        self._payloads = dict(payloads)

    def fetch(self, url: str) -> Fetched:
        if url not in self._payloads:
            raise ValueError(f"URL not in frozen benchmark corpus: {url}")
        raw, content_type = self._payloads[url]
        return Fetched(url=url, content=raw, content_type=content_type)


class FrozenArchiveSource:
    """`ArchiveSource` serving pre-recorded archived captures keyed by canonical URL."""

    def __init__(self, captures: dict[str, list[tuple[Capture, bytes]]]):
        self._captures = captures

    def captures(self, url: str, since: str | None = None, until: str | None = None) -> list[Capture]:
        items = [cap for cap, _ in self._captures.get(url, [])]
        if since:
            items = [c for c in items if c.timestamp >= since]
        if until:
            items = [c for c in items if c.timestamp <= until]
        return items

    def fetch(self, original: str, timestamp: str) -> ArchivedCopy:
        for cap, raw in self._captures.get(original, []):
            if cap.timestamp == timestamp:
                return ArchivedCopy(
                    original_url=original,
                    archive_url=f"https://web.archive.org/web/{timestamp}id_/{original}",
                    captured_at=cap.captured_at or datetime.now(UTC),
                    content=raw,
                    mimetype=cap.mimetype,
                )
        raise ValueError(f"no frozen archive capture for {original} at {timestamp}")
