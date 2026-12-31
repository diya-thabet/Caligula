"""Deterministic agentic & tool-discipline scorer over `Workspace.trace` and tasks."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from caligula.application.investigation.plan import Task, TaskStatus
from caligula.application.investigation.workspace import TraceEntry


@dataclass(frozen=True)
class AgenticScore:
    total_calls: int
    ok_calls: int
    refusal_calls: int
    error_calls: int
    refusal_recovery_rate: float | None
    redundant_call_rate: float
    task_closure_rate: float | None
    skill_loads: list[str] = field(default_factory=list)


def _sig(entry: TraceEntry) -> tuple[str, str, str]:
    return (entry.agent, entry.tool, json.dumps(entry.args, sort_keys=True, ensure_ascii=False, default=str))


def score_agentic(trace: list[TraceEntry], tasks: list[Task]) -> AgenticScore:
    total = len(trace)
    ok = sum(1 for t in trace if t.status == "ok" and not t.outcome.startswith("error:"))
    refusals = [i for i, t in enumerate(trace) if t.status == "refusal" or t.outcome.startswith("error:")]
    errors = sum(1 for t in trace if t.status == "error")

    recovered = 0
    for idx in refusals:
        agent = trace[idx].agent
        bad_sig = _sig(trace[idx])
        nxt = next((t for t in trace[idx + 1 :] if t.agent == agent), None)
        if nxt is not None and _sig(nxt) != bad_sig and nxt.status == "ok" and not nxt.outcome.startswith("error:"):
            recovered += 1
    recovery_rate = round(recovered / len(refusals), 3) if refusals else None

    seen: set[tuple[str, str, str]] = set()
    redundant = 0
    for t in trace:
        s = _sig(t)
        if s in seen:
            redundant += 1
        seen.add(s)
    redundant_rate = round(redundant / total, 3) if total else 0.0

    closure = round(sum(1 for t in tasks if t.status == TaskStatus.DONE) / len(tasks), 3) if tasks else None
    skills = [str(t.args.get("name", "")) for t in trace if t.tool == "load_skill" and t.status == "ok"]
    return AgenticScore(
        total_calls=total,
        ok_calls=ok,
        refusal_calls=len(refusals),
        error_calls=errors,
        refusal_recovery_rate=recovery_rate,
        redundant_call_rate=redundant_rate,
        task_closure_rate=closure,
        skill_loads=skills,
    )
