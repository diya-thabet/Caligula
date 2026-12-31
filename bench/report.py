"""A/B skill comparison and model-routing report generator (Markdown + CSV)."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class GroupMetrics:
    model_label: str
    skills_enabled: bool
    runs: int
    ok_runs: int
    failed_runs: int
    legal_pass_rate: float
    verdict_acceptable_rate: float
    mean_gold_recall: float | None
    mean_origins_per_10: float
    mean_tool_calls: float
    mean_redundant_rate: float
    total_input_tokens: int
    total_output_tokens: int


@dataclass(frozen=True)
class PairedDelta:
    model_label: str
    paired_cases: int
    recall_delta: float | None
    origins_per_10_delta: float
    tool_calls_delta: float
    legal_all_passed: bool


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def summarize_groups(records: list[dict[str, Any]]) -> list[GroupMetrics]:
    grouped: dict[tuple[str, bool], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[(str(rec.get("model_label", "unknown")), bool(rec.get("skills_enabled", False)))].append(rec)

    out: list[GroupMetrics] = []
    for (model, skills), rows in sorted(grouped.items()):
        runs = len(rows)
        ok_rows = [r for r in rows if r.get("status") == "ok"]
        legal_ok = sum(1 for r in rows if (r.get("legal") or {}).get("passed", False))
        verdict_ok = sum(1 for r in rows if (r.get("verdict") or {}).get("acceptable_match", False))
        recalls = [float(r["evidence"]["gold_doc_recall"]) for r in ok_rows
                   if (r.get("evidence") or {}).get("gold_doc_recall") is not None]
        origins10 = [float((r.get("evidence") or {}).get("origins_per_10_calls", 0.0)) for r in ok_rows]
        calls = [float((r.get("agentic") or {}).get("total_calls", 0.0)) for r in ok_rows]
        redundant = [float((r.get("agentic") or {}).get("redundant_call_rate", 0.0)) for r in ok_rows]
        out.append(GroupMetrics(
            model_label=model,
            skills_enabled=skills,
            runs=runs,
            ok_runs=len(ok_rows),
            failed_runs=runs - len(ok_rows),
            legal_pass_rate=round(legal_ok / runs, 3) if runs else 0.0,
            verdict_acceptable_rate=round(verdict_ok / runs, 3) if runs else 0.0,
            mean_gold_recall=_mean(recalls),
            mean_origins_per_10=_mean(origins10) or 0.0,
            mean_tool_calls=_mean(calls) or 0.0,
            mean_redundant_rate=_mean(redundant) or 0.0,
            total_input_tokens=sum(int((r.get("usage") or {}).get("input_tokens", 0)) for r in rows),
            total_output_tokens=sum(int((r.get("usage") or {}).get("output_tokens", 0)) for r in rows),
        ))
    return out


def paired_skill_deltas(records: list[dict[str, Any]]) -> list[PairedDelta]:
    """Paired A/B delta (+skills minus baseline) per model on shared cases."""
    by_key: dict[tuple[str, str, bool], list[dict[str, Any]]] = defaultdict(list)
    models: set[str] = set()
    for rec in records:
        if rec.get("status") != "ok":
            continue
        m = str(rec.get("model_label", "unknown"))
        models.add(m)
        by_key[(m, str(rec.get("case_id", "")), bool(rec.get("skills_enabled", False)))].append(rec)

    deltas: list[PairedDelta] = []
    for model in sorted(models):
        cases = sorted({cid for (m, cid, _) in by_key if m == model})
        rec_d, orig_d, call_d = [], [], []
        paired = 0
        legal_ok = True
        for cid in cases:
            off = by_key.get((model, cid, False))
            on = by_key.get((model, cid, True))
            if not off or not on:
                continue
            paired += 1
            legal_ok = legal_ok and all((r.get("legal") or {}).get("passed", False) for r in on)
            r_off = _mean([float(r["evidence"]["gold_doc_recall"]) for r in off
                           if (r.get("evidence") or {}).get("gold_doc_recall") is not None])
            r_on = _mean([float(r["evidence"]["gold_doc_recall"]) for r in on
                          if (r.get("evidence") or {}).get("gold_doc_recall") is not None])
            if r_off is not None and r_on is not None:
                rec_d.append(r_on - r_off)
            o_off = _mean([float((r.get("evidence") or {}).get("origins_per_10_calls", 0.0)) for r in off]) or 0.0
            o_on = _mean([float((r.get("evidence") or {}).get("origins_per_10_calls", 0.0)) for r in on]) or 0.0
            orig_d.append(o_on - o_off)
            c_off = _mean([float((r.get("agentic") or {}).get("total_calls", 0.0)) for r in off]) or 0.0
            c_on = _mean([float((r.get("agentic") or {}).get("total_calls", 0.0)) for r in on]) or 0.0
            call_d.append(c_on - c_off)
        if paired:
            deltas.append(PairedDelta(
                model_label=model,
                paired_cases=paired,
                recall_delta=_mean(rec_d),
                origins_per_10_delta=_mean(orig_d) or 0.0,
                tool_calls_delta=_mean(call_d) or 0.0,
                legal_all_passed=legal_ok,
            ))
    return deltas


def render_markdown(groups: list[GroupMetrics], deltas: list[PairedDelta]) -> str:
    lines = [
        "# Caligula Evaluation & Skill A/B Report",
        "",
        "## Summary by Model and Skills Mode (Intention-to-Treat)",
        "",
        "| Model | Skills | Runs (OK/Fail) | Legal Gate | Verdict OK | Gold Recall | Origins / 10 calls | Mean Calls | Redundant | Tokens (in/out) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for g in groups:
        rec = f"{g.mean_gold_recall:.3f}" if g.mean_gold_recall is not None else "—"
        lines.append(
            f"| `{g.model_label}` | {'on' if g.skills_enabled else 'off'} | "
            f"{g.runs} ({g.ok_runs}/{g.failed_runs}) | {g.legal_pass_rate:.0%} | "
            f"{g.verdict_acceptable_rate:.0%} | {rec} | {g.mean_origins_per_10:.2f} | "
            f"{g.mean_tool_calls:.1f} | {g.mean_redundant_rate:.0%} | "
            f"{g.total_input_tokens:,} / {g.total_output_tokens:,} |"
        )
    if deltas:
        lines += [
            "",
            "## Paired Skill Lift (`+Skills` minus `Baseline`)",
            "",
            "| Model | Paired Cases | Recall Delta | Origins/10 Delta | Tool Calls Delta | Legal Gate 100% |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for d in deltas:
            rd = f"{d.recall_delta:+.3f}" if d.recall_delta is not None else "—"
            lines.append(
                f"| `{d.model_label}` | {d.paired_cases} | {rd} | "
                f"{d.origins_per_10_delta:+.2f} | {d.tool_calls_delta:+.1f} | "
                f"{'PASS' if d.legal_all_passed else 'FAIL'} |"
            )
    return "\n".join(lines) + "\n"


def write_csv(groups: list[GroupMetrics], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [asdict(g) for g in groups]
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.report", description="Render Markdown/CSV eval reports.")
    parser.add_argument("results", type=Path, help="JSONL file written by bench.runner")
    parser.add_argument("--out", type=Path, required=True, help="Output Markdown report path")
    parser.add_argument("--csv", type=Path, default=None, help="Optional CSV output path")
    args = parser.parse_args(argv)

    records = [json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines() if line.strip()]
    groups = summarize_groups(records)
    deltas = paired_skill_deltas(records)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_markdown(groups, deltas), encoding="utf-8")
    if args.csv:
        write_csv(groups, args.csv)
    print(f"Report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
