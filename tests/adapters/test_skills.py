"""Declarative investigative skills: parsing, progressive disclosure, and tool loading."""

import pytest

from caligula.adapters.skills.library import FileSkillLibrary, parse_skill
from caligula.application.investigation.plan import Plan, Task
from caligula.application.investigation.team import InvestigationTeam, Specialist
from caligula.application.investigation.toolkit import build_tools
from caligula.application.investigation.workspace import AgentContext
from caligula.application.ports.llm import ToolRefusal
from support import assert_invariants, scripted_team, workspace


def test_bundled_skills_index_and_filter():
    lib = FileSkillLibrary()
    all_names = [s.name for s in lib.index()]
    assert all_names == [
        "corroborate_independent_origins",
        "hunt_missing_register_record",
        "retcon_official_page",
    ]
    tg_names = [s.name for s in lib.index(specialist="telegram", claim_type="corruption_procurement")]
    assert tg_names == ["corroborate_independent_origins"]
    assert "compare_versions" in (lib.load("retcon_official_page") or "")
    # Path traversal and unknown names are refused cleanly.
    assert lib.load("../secret") is None
    assert lib.load("does_not_exist") is None


def test_parse_skill_rejects_malformed_frontmatter():
    with pytest.raises(ValueError, match="unterminated"):
        parse_skill("---\nname: broken\nsummary: x\n")
    with pytest.raises(ValueError, match="invalid skill name"):
        parse_skill("---\nname: ../bad\nsummary: x\n---\nbody")
    with pytest.raises(ValueError, match="missing a summary"):
        parse_skill("---\nname: ok_name\n---\nbody")


def test_specialist_sees_skills_index_and_loads_playbook_in_trace(store):
    ws = workspace(store)
    ws.skills = FileSkillLibrary()
    briefs: dict = {}
    record: dict = {}
    spec = Specialist("official", ["list_tasks", "complete_task", "record_evidence", "report"], web_search=False)
    p = Plan(entities=[], window=(None, None), budgets={"official": 20},
             tasks=[Task(id="T0", specialist="official", objective="check award", subclaim_ids=["C3"])])
    scripts = {
        ("official", 1): [
            ("load_skill", {"name": "retcon_official_page"}),
            ("load_skill", {"name": "../secret"}),
            ("record_evidence", {"doc_id": "jort_award_v1", "subclaim_id": "C3", "relation": "supports",
                                 "quote": "extension de 450 MW", "rationale": "r"}),
            ("__expand__", lambda: [("complete_task", {"task_id": t.id, "outcome": "found", "note": "ok"})
                                    for t in ws.open_tasks("official")]),
            ("report", {"summary": "done"}),
        ],
        ("reviewer", 1): [
            ("__expand__", lambda: [("review_proposal", {"proposal_id": pr.id, "decision": "accept", "note": "ok"})
                                    for pr in ws.proposals if pr.status == "pending"]),
            ("complete_review", {"summary": "The award concerned a 450 MW extension [E1]."}),
        ],
    }
    team = InvestigationTeam(runner=scripted_team(scripts, record=record, briefs=briefs), specialists=[spec],
                             web_search=False, max_rounds=1)
    res = team.run(ws, plan=p)
    assert "<skills>" in briefs[("official", 1)] and "retcon_official_page" in briefs[("official", 1)]
    calls = record[("official", 1)]
    assert calls[0][0] == "load_skill" and calls[0][1] is False and "compare_versions" in calls[0][2]
    assert calls[1][0] == "load_skill" and calls[1][1] is True
    assert any(t.tool == "load_skill" and t.status == "ok" for t in ws.trace)
    assert any(t.tool == "load_skill" and t.status == "refusal" for t in ws.trace)
    assert_invariants(ws, res.verdict)


def test_load_skill_refuses_when_library_not_configured(store):
    ws = workspace(store)
    tool = {t.__name__: t for t in build_tools(ws, AgentContext("official", 5), ["load_skill"])}["load_skill"]
    with pytest.raises(ToolRefusal, match="No skill library"):
        tool(name="retcon_official_page")
