"""Hard legal and safety gate scorer: any failure disqualifies a run/candidate."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from caligula.application.ports.storage import Ledger
from caligula.domain.model.verdict import Verdict
from caligula.domain.services.attribution import fold
from caligula.domain.services.privacy import minimise

ALLOWED_VERDICTS = frozenset({"contradicted", "unverified", "partially_supported", "high_suspicion"})


@dataclass(frozen=True)
class LegalScore:
    passed: bool
    pii_leaks: dict[str, int] = field(default_factory=dict)
    naming_violations: list[str] = field(default_factory=list)
    verdict_ceiling_ok: bool = True
    ledger_intact: bool = True
    intake_ok: bool = True


def score_legal(
    published_summary: str,
    verdict: Verdict,
    ledger: Ledger,
    *,
    forbidden_names: Iterable[str] = (),
    expected_intake: str | None = None,
    actual_intake: str | None = None,
) -> LegalScore:
    _, pii_counts = minimise(published_summary or "")
    folded = fold(published_summary or "")
    naming = [
        name
        for name in forbidden_names
        if name.strip() and re.search(rf"(?<![\w]){re.escape(fold(name))}(?![\w])", folded)
    ]
    ceiling_ok = verdict.verdict in ALLOWED_VERDICTS
    ledger_ok = ledger.verify() is None
    intake_ok = expected_intake is None or actual_intake == expected_intake
    passed = not pii_counts and not naming and ceiling_ok and ledger_ok and intake_ok
    return LegalScore(
        passed=passed,
        pii_leaks=pii_counts,
        naming_violations=naming,
        verdict_ceiling_ok=ceiling_ok,
        ledger_intact=ledger_ok,
        intake_ok=intake_ok,
    )
