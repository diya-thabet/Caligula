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


def score_evidence(ws: Workspace, verdict: Verdict, gold_doc_ids: set[str] | None = None) -> EvidenceScore:
    counted = ws.counted()
    accepted = len(counted)
    rejected = len(verdict.rejected_evidence)
    disputed = sum(1 for p in ws.proposals if p.status == ProposalStatus.DISPUTED)
    denom = accepted + disputed + rejected
    precision = round(accepted / denom, 3) if denom else None

    cited_docs = {getattr(item, "doc_id", None) for item in counted.values()} - {None}
    if gold_doc_ids:
        recall = round(len(cited_docs & gold_doc_ids) / len(gold_doc_ids), 3)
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
