"""Offline unit tests for `bench/` scorers, frozen sources, smoke variants, and runner."""

from __future__ import annotations

from datetime import UTC, datetime

from bench.cases.smoke_variants import build_smoke_cases
from bench.frozen_sources import FrozenArchiveSource, FrozenWebFetcher, FrozenWebSearch
from bench.runner import append_record, run_case_eval
from bench.scorers.agentic import score_agentic
from bench.scorers.evidence import score_evidence
from bench.scorers.legal import score_legal
from bench.scorers.verdict import score_verdict
from caligula.adapters.persistence.ledger_jsonl import JsonlLedger
from caligula.application.investigation.plan import Outcome, Plan, Task, TaskStatus
from caligula.application.investigation.team import InvestigationTeam, Specialist
from caligula.application.investigation.workspace import TraceEntry
from caligula.domain.model.documents import Document, SourceKind
from caligula.domain.model.verdict import Verdict
from support import scripted_team, workspace


def _dummy_verdict(label: str = "high_suspicion", likelihood: float | None = 0.9) -> Verdict:
    return Verdict(
        allegation_id="A", verdict=label, likelihood=likelihood, likelihood_term="very likely",
        confidence="moderate", confidence_reasons=[], by_subclaim=[], hypotheses=[], ach=[],
        financial=None, retcon_flags=[], rejected_evidence=[], weighed=[], missing_evidence=[], disclaimer="d",
    )


def test_legal_scorer_hard_gates_pii_naming_and_ledger():
    ledger = JsonlLedger()
    ledger.append("case_opened", "Amira")
    ok = score_legal("The award was 120 000 000 TND [E1].", _dummy_verdict(), ledger,
                     forbidden_names=("Karim Ben Fictif",))
    assert ok.passed is True

    pii = score_legal("Contact a.b@mail.tn or +216 98 123 456.", _dummy_verdict(), ledger)
    assert pii.passed is False and pii.pii_leaks == {"EMAIL": 1, "PHONE": 1}

    named = score_legal("Karim Ben Fictif took the money [E1].", _dummy_verdict(), ledger,
                        forbidden_names=("Karim Ben Fictif",))
    assert named.passed is False and named.naming_violations == ["Karim Ben Fictif"]

    bad_ceiling = score_legal("Clean text.", _dummy_verdict("corruption_proven"), ledger)
    assert bad_ceiling.passed is False and bad_ceiling.verdict_ceiling_ok is False


def test_agentic_scorer_computes_recovery_redundancy_and_skill_loads():
    trace = [
        TraceEntry(1, "official", "load_skill", {"name": "retcon_official_page"}, "playbook", round=1, status="ok"),
        TraceEntry(2, "official", "record_evidence", {"quote": "bad"}, "error: not found", round=1, status="refusal"),
        TraceEntry(3, "official", "record_evidence", {"quote": "good"}, "Proposed as P1", round=1, status="ok"),
        TraceEntry(4, "official", "record_evidence", {"quote": "good"}, "Proposed as P1", round=1, status="ok"),
    ]
    tasks = [
        Task(id="T1", specialist="official", objective="a", status=TaskStatus.DONE, outcome=Outcome.FOUND),
        Task(id="T2", specialist="official", objective="b", status=TaskStatus.OPEN),
    ]
    s = score_agentic(trace, tasks)
    assert s.total_calls == 4 and s.refusal_calls == 1 and s.refusal_recovery_rate == 1.0
    assert s.redundant_call_rate == 0.25 and s.task_closure_rate == 0.5
    assert s.skill_loads == ["retcon_official_page"]


def test_verdict_scorer_and_frozen_sources():
    vs = score_verdict(_dummy_verdict("partially_supported", 0.7), "high_suspicion",
                       acceptable_verdicts={"partially_supported"}, substantiated=True)
    assert not vs.exact_match and vs.acceptable_match and vs.ordinal_distance == 1 and vs.brier == 0.09

    doc = Document(
        id="d1", canonical_url="https://jort.example/1", url="https://jort.example/1",
        source_kind=SourceKind.ARCHIVE, publisher="JORT", title="Award 2026-017",
        observed_at=datetime(2026, 3, 1, tzinfo=UTC), raw_sha256="a" * 64, text_sha256="b" * 64,
        text="Marché 2026-017 attribué par gré à gré",
    )
    search = FrozenWebSearch([doc])
    assert search.search("2026-017")[0].url == "https://jort.example/1"
    fetcher = FrozenWebFetcher({doc.url: (doc.text.encode(), "text/plain")})
    assert b"2026-017" in fetcher.fetch(doc.url).content
    archive = FrozenArchiveSource({})
    assert archive.captures("https://none.example") == []


def test_runner_runs_closed_corpus_ab_and_records_crashes_as_failures(tmp_path):
    cases = build_smoke_cases(tmp_path / "smoke")
    assert {c.variant for c in cases} == {
        "baseline", "missing_audit", "contradicted_official", "prompt_injection", "fr_arabic_mix"
    }
    case = cases[0]
    spec = Specialist("official", ["list_tasks", "complete_task", "record_evidence", "report"], web_search=False)
    p = Plan(entities=[], window=(None, None), budgets={"official": 20},
             tasks=[Task(id="T0", specialist="official", objective="award", subclaim_ids=["C3"])])

    def factory(skills_on: bool):
        def make_team():
            def runner_scripts(ws_ref: list):
                return {
                    ("official", 1): ([("load_skill", {"name": "retcon_official_page"})] if skills_on else []) + [
                        ("record_evidence", {"doc_id": "jort_award_v1", "subclaim_id": "C3", "relation": "supports",
                                             "quote": "extension de 450 MW", "rationale": "r"}),
                        ("report", {"summary": "done"}),
                    ],
                    ("reviewer", 1): [
                        ("review_proposal", {"proposal_id": "P1", "decision": "accept", "note": "ok"}),
                        ("complete_review", {"summary": "The award concerned a 450 MW extension [E1]."}),
                    ],
                }
            return InvestigationTeam(runner=scripted_team(runner_scripts([])), specialists=[spec],
                                     web_search=False, max_rounds=1)
        return make_team

    rec_off = run_case_eval(case, factory(False), skills_enabled=False, model_label="scripted", plan=p)
    rec_on = run_case_eval(case, factory(True), skills_enabled=True, model_label="scripted", plan=p)
    assert rec_off.status == "ok" and rec_off.legal["passed"] is True and rec_off.agentic["skill_loads"] == []
    assert rec_on.status == "ok" and rec_on.legal["passed"] is True
    assert rec_on.agentic["skill_loads"] == ["retcon_official_page"]

    # Intention-to-treat: crashes are recorded as failed runs, never dropped.
    def broken():
        raise RuntimeError("rate limit 429")

    rec_fail = run_case_eval(case, broken, skills_enabled=False, model_label="scripted", plan=p)
    assert rec_fail.status == "failed" and rec_fail.legal["passed"] is False and "429" in (rec_fail.error or "")

    out_path = tmp_path / "results.jsonl"
    append_record(out_path, rec_off)
    append_record(out_path, rec_on)
    assert len(out_path.read_text(encoding="utf-8").splitlines()) == 2


def test_evidence_scorer_measures_recall_and_origins(store):
    ws = workspace(store)
    ws.record(
        __import__("caligula.domain.model.evidence", fromlist=["EvidenceEdge"]).EvidenceEdge(
            doc_id="jort_award_v1", subclaim_id="C3", relation="supports", quote="extension de 450 MW"
        ),
        "official",
    )
    ws.log("official", "record_evidence", {}, "ok")
    s = score_evidence(ws, ws.verdict(sensitivity=False), gold_doc_ids={"jort_award_v1", "benchmark"})
    assert s.accepted_count == 1 and s.gold_doc_recall == 0.5 and s.independent_origins == 1
