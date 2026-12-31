"""Deterministic evidence-yield, gold-recall, and citation-faithfulness scorer."""

from __future__ import annotations

from dataclasses import dataclass

from caligula.application.investigation.workspace import ProposalStatus, Workspace
from caligula.domain.model.verdict import Verdict


@dataclass(frozen=True)
class EvidenceScore:
    accepted_count: int
    rejected_count: int
    proposal_precision: float | None
    gold_doc_recall: float | None
    independent_origins: int
    origins_per_10_calls: float
    citation_failures: int


def score_evidence(
    ws: Workspace,
    verdict: Verdict,
    gold_doc_ids: set[str] | None = None,
    gold_urls: set[str] | None = None,
) -> EvidenceScore:
    counted = ws.counted()
    accepted = len(counted)
    rejected = len(verdict.rejected_evidence)
    disputed = sum(1 for p in ws.proposals if p.status == ProposalStatus.DISPUTED)
    denom = accepted + disputed + rejected
    precision = round(accepted / denom, 3) if denom else None

    cited_ids = {getattr(item, "doc_id", None) for item in counted.values()} - {None}
    if gold_doc_ids:
        matched = set(cited_ids & gold_doc_ids)
        if gold_urls:
            cited_urls = set()
            for did in cited_ids:
                doc = ws.store.get(did)
                if doc is not None:
                    cited_urls.add(doc.url)
                    cited_urls.add(doc.canonical_url)
            # Count distinct gold URLs matched when discovery mode assigns generated doc_ids.
            url_hits = len(cited_urls & gold_urls)
            hits = min(len(gold_doc_ids), max(len(matched), url_hits))
        else:
            hits = len(matched)
        recall = round(hits / len(gold_doc_ids), 3)
    else:
        recall = None

    origins = len({w.cluster for w in verdict.weighed})
    calls = len(ws.trace)
    yield_per_10 = round((origins * 10.0) / calls, 3) if calls else 0.0
    failures = len(ws.attribution.failures) if ws.attribution is not None else 0
    return EvidenceScore(
        accepted_count=accepted,
        rejected_count=rejected,
        proposal_precision=precision,
        gold_doc_recall=recall,
        independent_origins=origins,
        origins_per_10_calls=yield_per_10,
        citation_failures=failures,
    )
