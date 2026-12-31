"""Deterministic verdict agreement, ordinal distance, and Brier calibration scorer."""

from __future__ import annotations

from dataclasses import dataclass

from caligula.domain.model.verdict import Verdict

_ORDINAL = {"contradicted": 0, "unverified": 1, "partially_supported": 2, "high_suspicion": 3}


@dataclass(frozen=True)
class VerdictScore:
    predicted: str
    gold: str
    exact_match: bool
    acceptable_match: bool
    ordinal_distance: int
    brier: float | None
    abstained: bool


def score_verdict(
    verdict: Verdict,
    gold_verdict: str,
    acceptable_verdicts: set[str] | None = None,
    substantiated: bool | None = None,
) -> VerdictScore:
    acceptable = (acceptable_verdicts or set()) | {gold_verdict}
    exact = verdict.verdict == gold_verdict
    ok = verdict.verdict in acceptable
    dist = abs(_ORDINAL.get(verdict.verdict, 1) - _ORDINAL.get(gold_verdict, 1))
    brier = None
    if substantiated is not None:
        p = 0.5 if verdict.likelihood is None else verdict.likelihood
        brier = round((p - (1.0 if substantiated else 0.0)) ** 2, 4)
    return VerdictScore(
        predicted=verdict.verdict,
        gold=gold_verdict,
        exact_match=exact,
        acceptable_match=ok,
        ordinal_distance=dist,
        brier=brier,
        abstained=verdict.verdict == "unverified",
    )
