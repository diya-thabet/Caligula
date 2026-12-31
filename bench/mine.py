"""Trajectory miner: extract recurring winning tool sequences into candidate skill drafts.

Never modifies production skills automatically: writes reviewable Markdown drafts
matching `caligula.adapters.skills.library.parse_skill` so a human can curate and
A/B test them in `bench/runner.py`.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CandidatePattern:
    agent: str
    sequence: tuple[str, ...]
    win_cases: int
    fail_cases: int
    lift: float


def load_records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def is_winning(rec: dict[str, Any], min_recall: float = 0.5) -> bool:
    if rec.get("status") != "ok":
        return False
    if not (rec.get("legal") or {}).get("passed", False):
        return False
    if not (rec.get("verdict") or {}).get("acceptable_match", False):
        return False
    recall = (rec.get("evidence") or {}).get("gold_doc_recall")
    return recall is None or recall >= min_recall


def _ngrams(seq: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(seq[i : i + n]) for i in range(len(seq) - n + 1)} if len(seq) >= n else set()


def mine_patterns(
    records: list[dict[str, Any]],
    *,
    min_recall: float = 0.5,
    min_win_cases: int = 2,
    sizes: tuple[int, ...] = (2, 3),
) -> list[CandidatePattern]:
    """Compare per-agent successful tool sequences in winning vs non-winning runs."""
    win_counts: Counter[tuple[str, tuple[str, ...]]] = Counter()
    fail_counts: Counter[tuple[str, tuple[str, ...]]] = Counter()
    total_wins = 0
    total_fails = 0

    for rec in records:
        won = is_winning(rec, min_recall=min_recall)
        if won:
            total_wins += 1
        else:
            total_fails += 1
        by_agent: dict[str, list[str]] = defaultdict(list)
        for step in rec.get("trace") or []:
            if step.get("status", "ok") != "ok":
                continue
            tool = step.get("tool", "")
            if tool in ("", "load_skill", "list_tasks", "report", "complete_review", "finish"):
                continue
            by_agent[step.get("agent", "unknown")].append(tool)
        for agent, tools in by_agent.items():
            grams: set[tuple[str, ...]] = set()
            for n in sizes:
                grams |= _ngrams(tools, n)
            for g in grams:
                if won:
                    win_counts[(agent, g)] += 1
                else:
                    fail_counts[(agent, g)] += 1

    if total_wins == 0:
        return []
    candidates: list[CandidatePattern] = []
    for (agent, seq), w in win_counts.items():
        if w < min_win_cases:
            continue
        f = fail_counts[(agent, seq)]
        win_rate = w / total_wins
        fail_rate = f / total_fails if total_fails else 0.0
        lift = round(win_rate - fail_rate, 3)
        if lift > 0:
            candidates.append(CandidatePattern(agent=agent, sequence=seq, win_cases=w, fail_cases=f, lift=lift))
    return sorted(candidates, key=lambda c: (-c.lift, -c.win_cases, c.agent, c.sequence))


def render_candidate_skill(pattern: CandidatePattern, index: int) -> tuple[str, str]:
    """Return `(filename, markdown)` for a human-reviewable skill draft."""
    name = f"mined_{pattern.agent}_{index}"
    chain = " -> ".join(pattern.sequence)
    steps = "\n".join(f"{i}. Call `{tool}`." for i, tool in enumerate(pattern.sequence, 1))
    md = (
        f"---\n"
        f"name: {name}\n"
        f"summary: Mined {pattern.agent} sequence ({chain}); lift {pattern.lift:+.2f} across {pattern.win_cases} wins\n"
        f"specialists: {pattern.agent}\n"
        f"claim_types:\n"
        f"---\n"
        f"# Candidate Playbook: {chain}\n\n"
        f"Observed in **{pattern.win_cases}** winning runs vs **{pattern.fail_cases}** non-winning runs "
        f"(lift `{pattern.lift:+.3f}`). Review and A/B test on held-out cases before promoting.\n\n"
        f"## Suggested Sequence\n\n"
        f"{steps}\n"
    )
    return f"{name}.md", md


def write_candidates(patterns: list[CandidatePattern], out_dir: Path, limit: int = 10) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for idx, pat in enumerate(patterns[:limit], 1):
        fname, md = render_candidate_skill(pat, idx)
        path = out_dir / fname
        path.write_text(md, encoding="utf-8")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.mine", description="Mine candidate skills from eval JSONL traces.")
    parser.add_argument("results", type=Path, help="JSONL file written by bench.runner")
    parser.add_argument("--out", type=Path, required=True, help="Directory for candidate skill Markdown drafts")
    parser.add_argument("--min-wins", type=int, default=2)
    parser.add_argument("--min-recall", type=float, default=0.5)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args(argv)

    records = load_records(args.results)
    patterns = mine_patterns(records, min_recall=args.min_recall, min_win_cases=args.min_wins)
    written = write_candidates(patterns, args.out, limit=args.limit)
    print(f"Mined {len(patterns)} candidate pattern(s); wrote {len(written)} draft(s) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
