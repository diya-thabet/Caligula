"""In-memory `DocumentRepository`, for offline runs and tests."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime

from caligula.adapters.persistence.search import BM25, Embedder, HashingEmbedder, cosine, rrf, snippet
from caligula.application.ports.storage import SearchHit
from caligula.domain.model.documents import Document, SourceKind


def matches_filters(
    doc: Document,
    kinds: list[SourceKind] | None,
    observed_after: datetime | None,
    observed_before: datetime | None,
) -> bool:
    return (
        (not kinds or doc.source_kind in kinds)
        and (observed_after is None or doc.observed_at >= observed_after)
        and (observed_before is None or doc.observed_at <= observed_before)
    )


class _Bucket:
    def __init__(self) -> None:
        self.docs: dict[str, Document] = {}
        self.by_canonical: dict[str, list[str]] = defaultdict(list)
        self.vectors: dict[str, list[float]] = {}


class MemoryDocumentRepository:
    def __init__(
        self,
        embedder: Embedder | None = None,
        case_id: str | None = None,
        _buckets: dict[str, _Bucket] | None = None,
    ):
        self.embedder = embedder or HashingEmbedder()
        self.case_id = case_id
        self._buckets: dict[str, _Bucket] = _buckets if _buckets is not None else defaultdict(_Bucket)

    def for_case(self, case_id: str) -> MemoryDocumentRepository:
        """A case-scoped view backed by the same in-memory repository."""
        return MemoryDocumentRepository(embedder=self.embedder, case_id=case_id, _buckets=self._buckets)

    def _active_buckets(self) -> list[_Bucket]:
        if self.case_id is not None:
            return [self._buckets[self.case_id]]
        return list(self._buckets.values())

    def add(self, doc: Document) -> None:
        bucket = self._buckets[self.case_id or ""]
        if doc.id in bucket.docs:
            raise ValueError(f"document {doc.id!r} already stored")
        bucket.docs[doc.id] = doc
        bucket.by_canonical[doc.canonical_url].append(doc.id)
        bucket.vectors[doc.id] = self.embedder.embed(f"{doc.title} {doc.text}")

    def get(self, doc_id: str) -> Document | None:
        for bucket in self._active_buckets():
            if doc_id in bucket.docs:
                return bucket.docs[doc_id]
        return None

    @property
    def documents(self) -> Mapping[str, Document]:
        if self.case_id is not None:
            return self._buckets[self.case_id].docs
        merged: dict[str, Document] = {}
        for bucket in self._buckets.values():
            merged.update(bucket.docs)
        return merged

    def versions(self, canonical_url: str) -> list[Document]:
        docs: list[Document] = []
        for bucket in self._active_buckets():
            docs.extend(bucket.docs[i] for i in bucket.by_canonical[canonical_url])
        return sorted(docs, key=lambda d: d.observed_at)

    def canonical_urls(self) -> list[str]:
        urls: list[str] = []
        seen: set[str] = set()
        for bucket in self._active_buckets():
            for u in bucket.by_canonical:
                if u not in seen:
                    seen.add(u)
                    urls.append(u)
        return urls

    def search(
        self,
        query: str,
        k: int = 10,
        kinds: list[SourceKind] | None = None,
        observed_after: datetime | None = None,
        observed_before: datetime | None = None,
    ) -> list[SearchHit]:
        docs_map: dict[str, Document] = {}
        vectors_map: dict[str, list[float]] = {}
        for bucket in self._active_buckets():
            for doc_id, doc in bucket.docs.items():
                if matches_filters(doc, kinds, observed_after, observed_before):
                    docs_map[doc_id] = doc
                    vectors_map[doc_id] = bucket.vectors[doc_id]
        if not docs_map:
            return []
        pool = {doc_id: f"{d.title} {d.text}" for doc_id, d in docs_map.items()}
        lexical = BM25(pool).scores(query)
        qvec = self.embedder.embed(query)
        semantic = {doc_id: cosine(qvec, vectors_map[doc_id]) for doc_id in pool}
        fused = rrf([
            sorted(lexical, key=lexical.get, reverse=True),
            [d for d in sorted(semantic, key=semantic.get, reverse=True) if semantic[d] > 0],
        ])
        top = sorted(fused, key=fused.get, reverse=True)[:k]
        return [SearchHit(doc_id=d, score=round(fused[d], 5), snippet=snippet(docs_map[d].text, query)) for d in top]
