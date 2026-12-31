"""The HTTP API, end to end through FastAPI's test client, on scripted agents."""

import json
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from caligula.adapters.api.app import USER_HEADER, create_app
from caligula.adapters.fixtures.case_directory import case_workspace
from caligula.application.cases.service import CaseService
from conftest import FIXTURE
from support import scripted_cases

CLAIM = "Le marché 2026-017 a été attribué sans appel d'offres."
AMIRA = {USER_HEADER: "Amira (investigator)"}


def live(store, scripts=None):
    service, record = scripted_cases(store, scripts)
    return TestClient(create_app(service)), service


def test_a_case_from_claim_to_sign_off(store):
    scripts = {}
    client, service = live(store, scripts)
    r = client.post("/api/cases", json={"claim": CLAIM, "case_id": "C-1"}, headers=AMIRA)
    assert r.status_code == 202 and r.json()["status"] == "awaiting_plan_approval"
    [waiting] = client.get("/api/approvals").json()
    assert (waiting["case_id"], waiting["kind"], waiting["role"]) == ("C-1", "plan_approval", "investigator")

    plan = client.get("/api/cases/C-1/plan").json()
    assert plan["editable"] and plan["tasks"]
    edited = client.put("/api/cases/C-1/plan", headers=AMIRA, json={"tasks": [
        {"specialist": "official", "objective": "Award notice and its archived versions", "subclaim_ids": ["C3"],
         "purpose": "support", "queries": ["marché 2026-017"], "urls": []}]}).json()
    assert edited["tasks"][0]["objective"] == "Award notice and its archived versions"

    ws = lambda: service.get("C-1").workspace
    scripts[("official", 1)] = [("record_evidence", {"doc_id": "jort_award_v1", "subclaim_id": "C3",
                                                     "relation": "supports", "quote": "extension de 450 MW",
                                                     "rationale": "r"}),
                                ("report", {"summary": "found"})]
    scripts[("reviewer", 1)] = [
        ("__expand__", lambda: [("review_proposal", {"proposal_id": p.id, "decision": "accept", "note": "ok"})
                                for p in ws().proposals if p.status == "pending"]),
        ("complete_review", {"summary": "The award concerned a 450 MW extension [E1]."})]
    assert client.post("/api/cases/C-1/plan/approve", headers=AMIRA).status_code == 202
    header = client.get("/api/cases/C-1").json()
    assert header["status"] == "in_review" and header["stop_reason"] == "round_limit"

    claims = client.get("/api/cases/C-1/claims").json()
    assert next(c for c in claims["subclaims"] if c["id"] == "C3")["evidence"]["supports"] == ["E1"]
    [item] = client.get("/api/cases/C-1/evidence").json()["items"]
    assert (item["evidence_id"], item["proposal_id"], item["status"]) == ("E1", "P1", "accepted")
    assert client.get("/api/cases/C-1/summary").json()["published"] == "The award concerned a 450 MW extension [E1]."
    report = client.get("/api/cases/C-1/report")
    assert report.headers["content-type"].startswith("text/markdown") and "## Bottom line" in report.text

    signed = client.post("/api/cases/C-1/sign-off", headers={USER_HEADER: "Sonia (editor)"},
                         json={"note": "checked"}).json()
    assert signed["status"] == "approved" and signed["sign_off"]["by"] == "Sonia (editor)"
    audit = client.get("/api/cases/C-1/audit", params={"action": "sign_off"}).json()
    assert audit["integrity"]["intact"] and audit["entries"][0]["actor"] == "Sonia (editor)"


def test_errors_say_what_is_wrong(store):
    client, _ = live(store)
    assert client.post("/api/cases", json={"claim": CLAIM}).status_code == 401  # nobody said who acts
    assert client.get("/api/cases/nope").status_code == 404
    client.post("/api/cases", json={"claim": CLAIM, "case_id": "C-2"}, headers=AMIRA)
    r = client.post("/api/cases/C-2/sign-off", headers=AMIRA, json={})
    assert r.status_code == 409 and "not in_review" in r.json()["detail"]
    assert client.post("/api/cases", json={"claim": ""}, headers=AMIRA).status_code == 422
    assert client.get("/api/cases/C-2/documents/nope").status_code == 404


def test_refused_claims_and_legal_review(store):
    client, _ = live(store)
    refused = client.post("/api/cases", json={"claim": "The minister is a spy."}, headers=AMIRA).json()
    assert refused["status"] == "refused"
    held = client.post("/api/cases", json={"claim": "Money went offshore.", "poc": False, "case_id": "C-3"},
                       headers=AMIRA).json()
    assert held["pending_approvals"][0]["kind"] == "legal_review"
    approved = client.post("/api/cases/C-3/legal-approval", headers={USER_HEADER: quote("Maître Fictive")},
                           json={"note": "public contract"}).json()
    assert approved["status"] == "awaiting_plan_approval"
    entries = client.get("/api/cases/C-3/audit", params={"action": "legal_approval"}).json()["entries"]
    assert [e["actor"] for e in entries] == ["Maître Fictive"]  # names travel URL-encoded


def test_events_can_be_polled_or_streamed(store):
    client, _ = live(store)
    client.post("/api/cases", json={"claim": CLAIM, "case_id": "C-4"}, headers=AMIRA)
    polled = client.get("/api/cases/C-4/events").json()
    assert polled[0]["kind"] == "audit" and polled[0]["data"]["action"] == "case_opened"
    assert [e["seq"] for e in client.get("/api/cases/C-4/events", params={"after": 2}).json()][0] == 3

    with client.stream("GET", "/api/cases/C-4/events/stream", params={"idle": 0.05}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    frames = [f for f in body.split("\n\n") if f.startswith("id: ")]
    assert len(frames) == len(polled)
    first = json.loads(frames[0].split("data: ", 1)[1])
    assert first == polled[0]
    # A reconnecting client resumes after the last event it saw.
    with client.stream("GET", "/api/cases/C-4/events/stream", params={"idle": 0.05},
                       headers={"Last-Event-ID": str(len(polled) - 1)}) as r:
        assert "".join(r.iter_text()).count("id: ") == 1


def test_without_a_model_the_api_serves_imported_cases(store):
    service = CaseService(None, new_ledger=lambda case_id: None)
    service.add_reviewed(case_workspace(FIXTURE, store), CLAIM, by="replay")
    client = TestClient(create_app(service, cors_origins=["http://localhost:5173"]))
    assert client.get("/api/health").json() == {"status": "ok", "can_investigate": False, "cases": 1}
    [case] = client.get("/api/cases").json()
    assert case["assessment"]["verdict"] == "high_suspicion"
    r = client.post("/api/cases", json={"claim": CLAIM}, headers=AMIRA)
    assert r.status_code == 409 and "no model" in r.json()["detail"]
    r = client.options("/api/cases", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.parametrize("path", ["claims", "evidence", "documents", "timeline", "suspicions", "audit", "summary",
                                  "report", "plan"])
def test_every_surface_answers_on_an_imported_case(store, path):
    service = CaseService(None, new_ledger=lambda case_id: None)
    case = service.add_reviewed(case_workspace(FIXTURE, store), CLAIM, by="replay")
    assert TestClient(create_app(service)).get(f"/api/cases/{case.id}/{path}").status_code == 200


def test_history_versions_and_analysis_for_the_interface(store):
    service = CaseService(None, new_ledger=lambda case_id: None)
    case = service.add_reviewed(case_workspace(FIXTURE, store), CLAIM, by="replay")
    client = TestClient(create_app(service))
    v = client.get(f"/api/cases/{case.id}/documents/jort_award_v2/versions").json()
    assert [x["doc_id"] for x in v["versions"]] == ["jort_award_v1", "jort_award_v2"]
    assert v["changes"] == [{"from": "jort_award_v1", "to": "jort_award_v2", "changes": [
        {"kind": "amount_tnd", "removed": ["120000000"], "added": ["80000000"]}]}]
    sections = client.get(f"/api/cases/{case.id}/analysis").json()["sections"]
    assert [s["title"] for s in sections] == [
        "Bottom line", "Key judgments", "Alternatives considered", "Key assumptions",
        "What the conclusion depends on", "Gaps and collection requests",
        "Indicators that would change the assessment"]
    assert sections[0]["markdown"].startswith("**High suspicion.**")
    assert client.get(f"/api/cases/{case.id}/history").json() == {"rounds": [], "stop_reason": None,
                                                                   "stop_explained": None}


def test_a_run_s_rounds_are_in_its_history(store):
    scripts = {}
    client, service = live(store, scripts)
    client.post("/api/cases", json={"claim": CLAIM, "case_id": "C-5"}, headers=AMIRA)
    scripts[("reviewer", 1)] = [("complete_review", {"summary": "More work is needed."})]
    client.post("/api/cases/C-5/plan/approve", headers=AMIRA)
    h = client.get("/api/cases/C-5/history").json()
    assert h["stop_reason"] == "round_limit" and h["rounds"][0]["round"] == 1
    assert h["stop_explained"] == "the round limit was reached with work still open"


def test_new_case_does_not_inherit_replayed_fixture_documents(store):
    """Opening a fresh case after replaying STEG must show zero documents and zero retcon alerts."""
    from caligula.adapters.persistence.ledger_jsonl import JsonlLedger
    from caligula.application.cases.service import CaseService, Engine
    from caligula.application.investigation.team import InvestigationTeam, Specialist
    from support import ScriptedAnalyst, scripted_team

    def new_team(on_event):
        return InvestigationTeam(
            runner=scripted_team({}),
            analyst=ScriptedAnalyst(),
            specialists=[Specialist("official", ["list_tasks"], False)],
            web_search=False,
            on_event=on_event,
        )

    engine = Engine(analyst=ScriptedAnalyst(), new_team=new_team, store=store)
    service = CaseService(engine, new_ledger=lambda cid: JsonlLedger(), background=lambda work: work())
    replayed = service.add_reviewed(case_workspace(FIXTURE, store), CLAIM, by="replay")
    client = TestClient(create_app(service))

    assert len(client.get(f"/api/cases/{replayed.id}/documents").json()["documents"]) == 17
    opened = client.post("/api/cases", json={"claim": "Budget claim in Egypt", "case_id": "EGY-1"}, headers=AMIRA).json()
    assert opened["counts"]["documents"] == 0
    assert client.get("/api/cases/EGY-1/documents").json()["documents"] == []
    assert [e for e in client.get("/api/cases/EGY-1/timeline").json()["events"] if e["type"] == "rewrite"] == []


def test_prepare_emits_factual_phase_events_and_failed_case_relaunches(store):
    """Granular intake/decompose/plan phases are emitted, and a failed case relaunches via API."""
    from caligula.application.cases.service import CaseStatus

    scripts = {}
    client, service = live(store, scripts)
    client.post("/api/cases", json={"claim": CLAIM, "case_id": "C-FAIL"}, headers=AMIRA)
    events = client.get("/api/cases/C-FAIL/events").json()
    phases = [e["data"]["phase"] for e in events if e["kind"] == "phase"]
    assert phases == ["intake", "decompose", "plan"]

    # Simulate failure before execution and verify relaunch works via POST /relaunch.
    case = service.get("C-FAIL")
    case.plan = None
    case.workspace = None
    case.status = CaseStatus.FAILED
    case.note = "upstream timeout"

    res = client.post("/api/cases/C-FAIL/relaunch", headers=AMIRA, json={"note": "retry after timeout"})
    assert res.status_code == 202
    after = client.get("/api/cases/C-FAIL").json()
    assert after["status"] == "awaiting_plan_approval"
    assert after["assessment"] is None
    assert client.get("/api/cases/C-FAIL/analysis").json()["sections"] == []

    # Report never prints raw snake_case claim_type or empty dangling Evidence heading.
    report = client.get("/api/cases/C-FAIL/report").text
    assert "*corruption_procurement*" not in report
    assert "_No evidence recorded yet._" in report


def test_the_built_interface_is_served_at_the_root(store, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<div id=root></div>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("no")
    client = TestClient(create_app(CaseService(None, new_ledger=lambda c: None), static_dir=tmp_path))
    assert client.get("/").text == "<div id=root></div>"
    assert client.get("/cases/C-1/claims").text == "<div id=root></div>"  # the interface's own route
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/../secret.txt").text != "no"
    assert client.get("/api").status_code == 404
    assert client.get("/api/nope").status_code == 404
    assert client.get("/api/health").json()["status"] == "ok"


def test_path_traversal_case_id_is_rejected(store, tmp_path):
    from caligula.adapters.cli.bootstrap import open_ledger_factory

    client, _ = live(store)
    assert client.post("/api/cases", json={"claim": CLAIM, "case_id": "../escape"}, headers=AMIRA).status_code == 422
    assert client.post("/api/cases", json={"claim": CLAIM, "case_id": "a/b"}, headers=AMIRA).status_code == 422

    factory = open_ledger_factory(None, tmp_path / "ledgers", None)
    with pytest.raises(ValueError, match="invalid case_id"):
        factory("../escape")
    # Same case_id returns the same cached JsonlLedger instance.
    assert factory("C-1") is factory("C-1")
