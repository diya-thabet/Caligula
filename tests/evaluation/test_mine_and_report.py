"""Unit tests for trajectory mining (`bench.mine`) and A/B reporting (`bench.report`)."""

from __future__ import annotations

from bench.mine import mine_patterns, write_candidates
from bench.report import paired_skill_deltas, render_markdown, summarize_groups, write_csv
from caligula.adapters.skills.library import parse_skill


def _rec(case_id: str, *, skills: bool, ok: bool, recall: float, origins10: float, calls: int,
         tools: list[str], legal_ok: bool = True) -> dict:
    return {
        "case_id": case_id,
        "variant": "smoke",
        "skills_enabled": skills,
        "model_label": "qwen3:32b",
        "repeat": 1,
        "status": "ok" if ok else "failed",
        "legal": {"passed": legal_ok and ok},
        "verdict": {"acceptable_match": ok and recall >= 0.5},
        "evidence": {"gold_doc_recall": recall, "origins_per_10_calls": origins10},
        "agentic": {"total_calls": calls, "redundant_call_rate": 0.1},
        "usage": {"input_tokens": 1000, "output_tokens": 200},
        "trace": [{"agent": "official", "tool": t, "status": "ok"} for t in tools],
    }


def test_trajectory_miner_extracts_winning_sequences_and_emits_valid_skill_drafts(tmp_path):
    records = [
        _rec("C1", skills=False, ok=True, recall=0.8, origins10=2.0, calls=10,
             tools=["ingest_url", "find_archived_captures", "compare_versions"]),
        _rec("C2", skills=False, ok=True, recall=0.9, origins10=2.5, calls=8,
             tools=["ingest_url", "find_archived_captures", "compare_versions"]),
        _rec("C3", skills=False, ok=True, recall=0.2, origins10=0.5, calls=12,
             tools=["search_web", "search_web"]),
    ]
    patterns = mine_patterns(records, min_win_cases=2)
    assert any(p.sequence == ("ingest_url", "find_archived_captures", "compare_versions") and p.lift == 1.0
               for p in patterns)
    written = write_candidates(patterns, tmp_path / "candidates", limit=3)
    assert written
    # Every drafted candidate skill must parse cleanly through Caligula's production skill parser.
    for path in written:
        spec = parse_skill(path.read_text(encoding="utf-8"))
        assert spec.name.startswith("mined_official_") and spec.specialists == ("official",)


def test_ab_report_computes_intention_to_treat_and_paired_lift(tmp_path):
    records = [
        _rec("C1", skills=False, ok=True, recall=0.5, origins10=1.0, calls=15, tools=["search_web"]),
        _rec("C1", skills=True, ok=True, recall=0.8, origins10=2.0, calls=10, tools=["search_web"]),
        _rec("C2", skills=False, ok=False, recall=0.0, origins10=0.0, calls=0, tools=[]),
        _rec("C2", skills=True, ok=True, recall=0.9, origins10=2.2, calls=11, tools=["search_web"]),
    ]
    groups = summarize_groups(records)
    assert len(groups) == 2
    off, on = groups[0], groups[1]
    assert off.failed_runs == 1 and off.legal_pass_rate == 0.5  # intention-to-treat counts crash as failure
    assert on.ok_runs == 2 and on.legal_pass_rate == 1.0

    [delta] = paired_skill_deltas(records)
    assert delta.paired_cases == 1 and delta.recall_delta == 0.3 and delta.tool_calls_delta == -5.0
    assert delta.legal_all_passed is True

    md = render_markdown(groups, [delta])
    assert "Paired Skill Lift" in md and "+0.300" in md and "-5.0" in md
    csv_path = tmp_path / "summary.csv"
    write_csv(groups, csv_path)
    assert "model_label" in csv_path.read_text(encoding="utf-8")
