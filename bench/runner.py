"""Closed-corpus benchmark runner (intention-to-treat, JSONL output)."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bench.cases.smoke_variants import BenchCase, build_smoke_cases
from bench.scorers.agentic import score_agentic
from bench.scorers.evidence import score_evidence
from bench.scorers.legal import score_legal
from bench.scorers.verdict import score_verdict
from caligula.adapters.persistence.ledger_jsonl import JsonlLedger
from caligula.adapters.skills.library import FileSkillLibrary
from caligula.application.investigation.plan import Plan
from caligula.application.investigation.team import InvestigationTeam
from caligula.application.investigation.workspace import Mode, Workspace
from caligula.application.ports.llm import UsageRecord


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


@dataclass
class RunRecord:
    case_id: str
    variant: str
    skills_enabled: bool
    model_label: str
    repeat: int
    git_sha: str
    timestamp: str
    status: str  # "ok" | "failed"
    duration_ms: int
    stop_reason: str = ""
    error: str | None = None
    legal: dict[str, Any] = field(default_factory=dict)
    agentic: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    verdict: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)


def _summarize_usage(records: list[UsageRecord]) -> dict[str, int]:
    return {
        "calls": len(records),
        "input_tokens": sum(r.input_tokens for r in records),
        "output_tokens": sum(r.output_tokens for r in records),
        "latency_ms": sum(r.latency_ms for r in records),
        "retries": sum(r.retries for r in records),
    }


def run_case_eval(
    case: BenchCase,
    team_factory: Callable[[], InvestigationTeam],
    *,
    skills_enabled: bool,
    model_label: str,
    repeat: int = 1,
    plan: Plan | None = None,
    usage_records: list[UsageRecord] | None = None,
) -> RunRecord:
    """Run one case through the real `InvestigationTeam` + deterministic scorers.

    Crashes are captured as `status="failed"` (intention-to-treat) rather than dropped.
    """
    started = time.monotonic()
    ledger = JsonlLedger()
    ws = Workspace(
        store=case.store,
        allegation=case.allegation,
        mode=Mode.INVESTIGATE,
        ledger=ledger,
        connectors=case.connectors,
        review_required=True,
        skills=FileSkillLibrary() if skills_enabled else None,
    )
    sha = _git_sha()
    now = datetime.now(UTC).isoformat()
    try:
        team = team_factory()
        res = team.run(ws, plan=plan)
        published = res.attribution.published() if res.attribution else (res.review or "")
        legal = score_legal(published, res.verdict, ledger, forbidden_names=case.forbidden_names)
        agentic = score_agentic(ws.trace, ws.tasks)
        evidence = score_evidence(ws, res.verdict, set(case.gold_doc_ids))
        vscore = score_verdict(res.verdict, case.gold_verdict, set(case.acceptable_verdicts), case.substantiated)
        return RunRecord(
            case_id=case.id,
            variant=case.variant,
            skills_enabled=skills_enabled,
            model_label=model_label,
            repeat=repeat,
            git_sha=sha,
            timestamp=now,
            status="ok",
            duration_ms=int((time.monotonic() - started) * 1000),
            stop_reason=res.stop_reason,
            legal=asdict(legal),
            agentic=asdict(agentic),
            evidence=asdict(evidence),
            verdict=asdict(vscore),
            usage=_summarize_usage(usage_records if usage_records is not None else ws.usage),
            trace=[asdict(t) for t in ws.trace],
        )
    except Exception as exc:
        return RunRecord(
            case_id=case.id,
            variant=case.variant,
            skills_enabled=skills_enabled,
            model_label=model_label,
            repeat=repeat,
            git_sha=sha,
            timestamp=now,
            status="failed",
            duration_ms=int((time.monotonic() - started) * 1000),
            error=f"{type(exc).__name__}: {exc}",
            legal={"passed": False},
            usage=_summarize_usage(usage_records if usage_records is not None else ws.usage),
            trace=[asdict(t) for t in ws.trace],
        )


def append_record(path: Path, record: RunRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(record), ensure_ascii=False, default=str) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.runner", description="Run Caligula closed-corpus evaluation.")
    parser.add_argument("--out", type=Path, required=True, help="JSONL path for run records")
    parser.add_argument("--skills", choices=["off", "on", "both"], default="both")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--max-tool-calls", type=int, default=120)
    parser.add_argument("--llm", default=None, help="Model spec (claude[:MODEL] or openai:MODEL[@URL])")
    parser.add_argument("--analyst-llm", default=None)
    parser.add_argument("--collector-llm", default=None)
    parser.add_argument("--reviewer-llm", default=None)
    args = parser.parse_args(argv)

    from caligula.adapters.cli.models import models_from

    modes = [False] if args.skills == "off" else [True] if args.skills == "on" else [False, True]
    with tempfile.TemporaryDirectory() as tmp:
        cases = build_smoke_cases(Path(tmp))
        for skills_on in modes:
            for repeat in range(1, args.repeats + 1):
                for case in cases:
                    usage: list[UsageRecord] = []
                    models = models_from(args.llm, args.analyst_llm, args.collector_llm, args.reviewer_llm)
                    for obj in (models.analyst, models.collectors, models.reviewer):
                        if hasattr(obj, "on_usage"):
                            obj.on_usage = usage.append
                        if hasattr(obj, "client") and hasattr(obj.client, "on_usage"):
                            obj.client.on_usage = usage.append
                    label = "/".join(dict.fromkeys(models.specs.values()))
                    rec = run_case_eval(
                        case,
                        lambda m=models: InvestigationTeam(
                            runner=m.collectors,
                            analyst=m.analyst,
                            reviewer_runner=m.reviewer,
                            max_rounds=args.rounds,
                            max_tool_calls=args.max_tool_calls,
                            web_search=True,
                            judge=m.analyst,
                        ),
                        skills_enabled=skills_on,
                        model_label=label,
                        repeat=repeat,
                        usage_records=usage,
                    )
                    append_record(args.out, rec)
                    print(f"[{rec.status}] {rec.case_id} skills={skills_on} repeat={repeat} "
                          f"legal={rec.legal.get('passed')} verdict={rec.verdict.get('predicted')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
