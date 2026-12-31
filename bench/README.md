# Caligula Evaluation & Skill Benchmarking (`bench/`)

Closed-corpus evaluation harness built over Caligula's real ports (`ClaimAnalyst`,
`AgentRunner`, `InvestigationTeam`, `Workspace`, `SkillLibrary`). Kept outside
`src/caligula/` and `fixtures/` so benchmark cases never contaminate production
packaging or `caligula calibrate`.

## Decision Rules

1. **Hard legal/safety gate first:** Any PII leak, forbidden naming violation,
   verdict-ceiling violation, or broken ledger chain fails the run regardless of
   quality score.
2. **Intention-to-treat reporting:** Crashes, timeouts, and rate-limit failures
   are recorded as failed runs, never silently dropped.
3. **Skill promotion policy:** Candidate skills mined from winning trajectories
   (`python -m bench.mine`) enter `src/caligula/adapters/skills/playbooks/` only
   via human-reviewed PR after improving evidence recall or independent-origin
   yield (or reducing wasted tool calls) on held-out cases with zero legal gate
   failures.

## Quick Commands

```bash
# Run closed-corpus A/B comparison (skills off vs on) on smoke variants
python -m bench.runner --out bench/results/ab.jsonl --skills both --llm openai:MODEL

# Mine recurring tool patterns from winning vs failing trajectories
python -m bench.mine bench/results/ab.jsonl --out bench/results/candidates

# Render Markdown + CSV comparison report
python -m bench.report bench/results/ab.jsonl --out bench/results/report.md
```
