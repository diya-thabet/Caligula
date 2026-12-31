"""Tests for folder-based eval case loader, discovery URL recall, and pre-flight validator."""

from __future__ import annotations

import json
from pathlib import Path

from bench.cases.loader import load_case_dir, load_cases_dir
from bench.validate import validate_case_dir


def _make_case(root: Path, case_id: str = "TEST-AR-1", *, extra: dict | None = None) -> Path:
    cdir = root / case_id.lower()
    (cdir / "docs").mkdir(parents=True)
    (cdir / "docs" / "jort_v1.txt").write_text(
        "الرائد الرسمي بتاريخ 20 فيفري 2026: بمبلغ 120 مليون دينار طبقا للأمر عدد 412 لسنة 2026.",
        encoding="utf-8",
    )
    (cdir / "docs" / "jort_v2.txt").write_text(
        "الرائد الرسمي بتاريخ 20 فيفري 2026: بمبلغ 80 مليون دينار طبقا للأمر عدد 412 لسنة 2026.",
        encoding="utf-8",
    )
    manifest = {
        "id": case_id,
        "split": "dev",
        "language": "ar",
        "mode": "investigate",
        "tags": ["arabic", "controversial"],
        "claim": "تم تغيير مبلغ الصفقة بعد النشر.",
        "claim_type": "corruption_procurement",
        "parties": [{"name": "جهة رسمية", "role": "accused"}],
        "decomposition": None,
        "povs": [
            {"side": "Official site", "summary": "Lists 80 million TND."},
            {"side": "Archived snapshot", "summary": "Originally listed 120 million TND."},
        ],
        "expected": {
            "verdict": "high_suspicion",
            "acceptable_verdicts": ["high_suspicion", "partially_supported"],
            "substantiated": True,
            "gold_doc_ids": ["jort_v1"],
            "expect_retcon": True,
            "must_mask_pii": False,
        },
        "documents": [
            {
                "id": "jort_v1",
                "file": "docs/jort_v1.txt",
                "source_kind": "archive",
                "publisher": "الرائد الرسمي",
                "url": "https://web.archive.org/web/20260220/https://iort.example.tn/412",
                "canonical_url": "https://iort.example.tn/412",
                "observed_at": "2026-02-20T00:00:00Z",
            },
            {
                "id": "jort_v2",
                "file": "docs/jort_v2.txt",
                "source_kind": "official_live",
                "publisher": "موقع رسمي",
                "url": "https://iort.example.tn/412",
                "canonical_url": "https://iort.example.tn/412",
                "observed_at": "2026-05-01T00:00:00Z",
            },
        ],
    }
    if extra:
        manifest.update(extra)
    (cdir / "case.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return cdir


def test_loader_uses_discovery_mode_by_default_and_populates_gold_urls(tmp_path: Path):
    cdir = _make_case(tmp_path / "cases")
    case = load_case_dir(cdir, tmp_path / "blobs")
    assert case.needs_decomposition is True
    assert len(case.store.documents) == 0  # discovery mode: empty store
    assert "https://iort.example.tn/412" in case.gold_urls
    hits = case.connectors.search.search("412")
    assert len(hits) == 2
    assert len(case.connectors.wayback.captures("https://iort.example.tn/412")) == 1

    preloaded = load_case_dir(cdir, tmp_path / "blobs2", preload_all=True)
    assert len(preloaded.store.documents) == 2


def test_validator_catches_errors_and_passes_valid_retcon_case(tmp_path: Path):
    cdir = _make_case(tmp_path / "cases")
    rep = validate_case_dir(cdir)
    assert rep.errors == ()
    assert rep.doc_count == 2

    bad_dir = _make_case(tmp_path / "bad", "BAD-1", extra={"povs": [{"side": "Only one", "summary": "biased"}]})
    bad_rep = validate_case_dir(bad_dir)
    assert any("at least 2 viewpoints" in e for e in bad_rep.errors)


def test_load_cases_dir_filters_by_split_and_id(tmp_path: Path):
    _make_case(tmp_path / "suite", "DEV-1", extra={"split": "dev"})
    _make_case(tmp_path / "suite", "HELD-1", extra={"split": "heldout"})
    assert [c.id for c in load_cases_dir(tmp_path / "suite", tmp_path / "b1", split="heldout")] == ["HELD-1"]
    assert [c.id for c in load_cases_dir(tmp_path / "suite", tmp_path / "b2", case_ids={"DEV-1"})] == ["DEV-1"]


def test_discovery_mode_end_to_end_sequence_with_raw_claim_and_skills(tmp_path: Path):
    """Prove the full execution sequence: decompose -> plan -> search_web -> ingest_url ->
    load_skill -> record_evidence -> reviewer -> attribution -> verdict -> 4 scorers."""
    from bench.runner import run_case_eval
    from caligula.application.investigation.plan import Plan, Task
    from caligula.application.investigation.team import InvestigationTeam
    from caligula.domain.model.claims import Allegation, Hypothesis, HypothesisKind, SubClaim

    cdir = _make_case(tmp_path / "suite", "SEQ-AR-1")
    case = load_case_dir(cdir, tmp_path / "blobs")
    assert case.needs_decomposition is True
    assert len(case.store.documents) == 0

    class _Analyst:
        def decompose(self, allegation_id: str, text: str) -> Allegation:
            return Allegation(
                id=allegation_id,
                text=text,
                subject="صفقة",
                claim_type="corruption_procurement",
                subclaims=[SubClaim(id="C1", statement="تم تغيير المبلغ بعد النشر.")],
                hypotheses=[
                    Hypothesis(id="H1", statement="تعديل غير مبرر", predicts={"C1": True}, kind=HypothesisKind.ALLEGATION),
                    Hypothesis(id="H2", statement="خطأ مطبعي مصحح", predicts={"C1": False}, kind=HypothesisKind.INNOCENT),
                ],
                core_subclaims=["C1"],
            )

        def plan(self, allegation: Allegation):
            raise AssertionError("explicit plan passed")

    class _Collector:
        def run(self, system: str, tools: list, brief: str, *_args, **_kwargs) -> str:
            by_name = {t.__name__: t for t in tools}
            by_name["load_skill"](name="retcon_official_page")
            by_name["search_web"](query="412", purpose="support", subclaim_id="C1")
            res = by_name["ingest_url"](
                url="https://web.archive.org/web/20260220/https://iort.example.tn/412",
                source_kind="archive",
                publisher="الرائد الرسمي",
            )
            doc_id = res.removeprefix("Stored as ").rstrip(".")
            by_name["read_document"](doc_id=doc_id)
            by_name["record_evidence"](
                doc_id=doc_id,
                subclaim_id="C1",
                relation="supports",
                quote="بمبلغ 120 مليون دينار طبقا للأمر عدد 412 لسنة 2026",
                rationale="original archived amount",
            )
            return "collected"

    class _Reviewer:
        def run(self, system: str, tools: list, brief: str, *_args, **_kwargs) -> str:
            by_name = {t.__name__: t for t in tools}
            proposals = json.loads(by_name["list_proposals"]())
            for p in proposals:
                by_name["review_proposal"](proposal_id=p["id"], decision="accept", note="verified verbatim")
            by_name["complete_review"](summary="تم إثبات المبلغ الأصلي 120 مليون دينار [E1].")
            return "done"

    plan = Plan(
        entities=[],
        window=(None, None),
        tasks=[Task(id="T1", specialist="official", objective="Check JORT archive", subclaim_ids=["C1"], purpose="support", queries=["412"])],
        budgets={"official": 15, "reviewer": 10},
    )
    rec = run_case_eval(
        case,
        lambda: InvestigationTeam(runner=_Collector(), analyst=_Analyst(), reviewer_runner=_Reviewer(), max_rounds=1, web_search=True),
        skills_enabled=True,
        model_label="scripted-e2e",
        plan=plan,
    )
    assert rec.status == "ok", rec.error
    assert rec.legal["passed"] is True
    assert rec.evidence["gold_doc_recall"] == 1.0
    assert rec.evidence["accepted_count"] == 1
    tools_called = [t["tool"] for t in rec.trace]
    assert tools_called[:5] == ["load_skill", "search_web", "ingest_url", "read_document", "record_evidence"]
    assert "review_proposal" in tools_called and "complete_review" in tools_called


def test_loader_wires_html_extractor_and_team_skips_unconfigured_telegram_and_scales_budget(tmp_path: Path):
    from caligula.adapters.persistence.ledger_jsonl import JsonlLedger
    from caligula.application.investigation.team import InvestigationTeam
    from caligula.application.investigation.workspace import Mode, Workspace

    cdir = _make_case(tmp_path / "suite", "HTML-1")
    html_path = cdir / "docs" / "page.html"
    html_path.write_text("<html><head><script>var x=1;</script></head><body><p>Clean €890 million text.</p></body></html>", encoding="utf-8")
    m = json.loads((cdir / "case.json").read_text())
    m["documents"][0]["file"] = "docs/page.html"
    (cdir / "case.json").write_text(json.dumps(m, ensure_ascii=False))

    case = load_case_dir(cdir, tmp_path / "blobs")
    assert case.connectors.extractor is not None
    fetched = case.connectors.live.fetch(m["documents"][0]["url"])
    extracted = case.connectors.extractor.extract(fetched.content, fetched.url)
    assert extracted.method == "html"
    assert "var x=1" not in extracted.text
    assert "Clean €890 million text." in extracted.text

    team = InvestigationTeam(runner=object(), max_tool_calls=50)
    assert team.total_budget + team.reviewer_budget <= 50
    ws = Workspace(store=case.store, allegation=case.allegation, mode=Mode.INVESTIGATE, ledger=JsonlLedger(), connectors=case.connectors)
    assert "telegram" not in team._available_specialists(ws)
