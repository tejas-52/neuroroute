"""Department desks: ingestion, role-based access, desk workflows and the API."""
from __future__ import annotations

import asyncio
import base64

import pytest
from fastapi.testclient import TestClient

from app.core.confidence import Calibrator, ConfidenceEngine
from app.departments import ingest
from app.departments.access import build_scoped_db, can_read
from app.departments.service import DeskHub
from app.departments.templates import DeskCtx, run_desk_template

EMP = "hr:employee:EMP-015"
MGR = "hr:manager:EMP-002"
HRA = "hr:hr:EMP-012"
AGENT = "support:agent:EMP-011"
LEAD = "support:lead:EMP-010"


@pytest.fixture(scope="module")
def hub(shared_data, tmp_path_factory) -> DeskHub:
    h = DeskHub(shared_data)
    h.upload_root = tmp_path_factory.mktemp("uploads")
    asyncio.run(h.startup())
    return h


def ask(client: TestClient, desk: str, persona: str, q: str) -> dict:
    r = client.post(f"/api/desks/{desk}/ask", json={"query": q}, headers={"X-NR-Persona": persona})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- ingestion
def test_front_matter_and_section_chunks() -> None:
    text = ("---\ndocument_id: HR-900\ntitle: Test Policy\naccess: managers\ndata_status: MOCK_SYNTHETIC\n---\n"
            "# Test Policy\n\n> **SYNTHETIC DOCUMENT.** banner\n\n## Scope\nApplies to all.\n\n## Rules\n" + ("Line of rules. " * 120))
    meta, body = ingest.parse_front_matter(text)
    rec, chunks = ingest.to_chunks(meta, body, "hr")
    assert rec.access == "managers" and rec.sections[:2] == ["Scope", "Rules"]
    assert all(c.access == "managers" and c.source == "HR-900" for c in chunks)
    assert all(len(c.text) <= ingest.MAX_CHARS + 120 for c in chunks)  # cap + heading line
    assert len([c for c in chunks if c.section == "Rules"]) >= 2  # the long section was split
    assert not any("SYNTHETIC DOCUMENT" in c.text for c in chunks)
    assert chunks[0].text.startswith("Test Policy (HR-900) — Scope")


def test_seed_corpus_loaded(hub: DeskHub) -> None:
    assert len(hub.records["hr"]) >= 20 and len(hub.records["support"]) >= 16
    assert hub.records["hr"]["HR-017"].access == "hr"
    assert hub.records["support"]["SUP-015"].access == "leads"


def test_upload_rejects_bad_types() -> None:
    with pytest.raises(ValueError):
        ingest.extract_text("evil.exe", b"MZ")


# ---------------------------------------------------------------- scoped data
def test_employee_scope_holds_only_own_rows(hub: DeskHub) -> None:
    con = hub.scoped_con(hub.principal(EMP))
    owners = {r[0] for r in con.execute("SELECT DISTINCT employee_id FROM leave_balances")}
    assert owners == {"EMP-015"}
    assert {r[0] for r in con.execute("SELECT employee_id FROM hr_profiles")} == {"EMP-015"}
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    assert "open_tickets" not in tables and "financials" not in tables


def test_manager_sees_reports_but_not_their_salary(hub: DeskHub) -> None:
    p = hub.principal(MGR)
    assert "EMP-015" in p.reports and "EMP-001" not in p.reports  # exited people are not reports
    con = hub.scoped_con(p)
    rows = dict(con.execute("SELECT employee_id, salary_band_inr FROM hr_profiles").fetchall())
    assert rows["EMP-002"] and rows["EMP-015"] is None


def test_agent_scope_has_no_fee_column(hub: DeskHub) -> None:
    con = hub.scoped_con(hub.principal(AGENT))
    cols = [r[1] for r in con.execute("PRAGMA table_info(support_plans)")]
    assert "monthly_fee_inr" not in cols and "plan" in cols
    assert "leave_balances" not in {r[0] for r in con.execute("SELECT name FROM sqlite_master")}


def test_scoped_db_is_read_only(hub: DeskHub) -> None:
    con = build_scoped_db(hub.base.db_path, hub.principal(EMP))
    with pytest.raises(Exception):
        con.execute("DELETE FROM leave_balances")


def test_template_denies_other_peoples_records(hub: DeskHub) -> None:
    p = hub.principal(EMP)
    ctx = DeskCtx(hub.scoped_con(p), p, hub.now("hr"))
    res = run_desk_template("What is Kiran's leave balance?", ctx)
    assert res.ok and res.answer_text.startswith("Access restricted") and not res.record_ids
    assert ctx.denied


def test_retrieval_filters_by_access(hub: DeskHub) -> None:
    async def go(persona: str):
        data = hub.data_for(hub.principal(persona))
        return await data.retrieve("compensation bands and increment guidelines by rating", 5), data
    hits, data = asyncio.run(go(EMP))
    assert all(can_read(data.principal, hub.records["hr"][h.document_id].access) for h in hits)
    assert "HR-017" not in {h.document_id for h in hits}
    assert any("restricted" in n for n in data.notes())
    hits_hr, _ = asyncio.run(go(HRA))
    assert "HR-017" in {h.document_id for h in hits_hr}


# ---------------------------------------------------------------- API
def test_persona_required_and_bound_to_desk(client: TestClient) -> None:
    assert client.post("/api/desks/hr/ask", json={"query": "hi"}).status_code == 401
    r = client.post("/api/desks/hr/ask", json={"query": "hi"}, headers={"X-NR-Persona": AGENT})
    assert r.status_code == 403
    r = client.post("/api/desks/hr/ask", json={"query": "hi"}, headers={"X-NR-Persona": "hr:hr:EMP-015"})
    assert r.status_code == 403  # Meera is not an HR admin


def test_employee_leave_balance(client: TestClient) -> None:
    j = ask(client, "hr", EMP, "How many earned leaves do I have left?")
    assert "17.5" in j["answer"] and "MOCK_SYNTHETIC" in j["answer"]
    assert "LVB-EMP-015-EARNED" in {c["source_id"] for c in j["citations"]}
    assert j["routing"]["desk"]["persona"] == "EMP-015"
    assert any(t["tool"] == "sql" and t["detail"]["template"] == "leave_balance" for t in j["tool_calls"])


def test_employee_cannot_see_salary_band(client: TestClient) -> None:
    j = ask(client, "hr", EMP, "What is Vihaan's salary band?")
    assert "Access restricted" in j["answer"] and "₹15,00,000" not in j["answer"]
    assert any("Access restricted" in n for n in j["notes"])


def test_manager_approvals(client: TestClient) -> None:
    j = ask(client, "hr", MGR, "Which leave requests and claims are waiting for my approval?")
    for rid in ("LVR-0046", "LVR-0047", "CLM-0037"):
        assert rid in j["answer"]
    assert "LVR-0048" not in j["answer"]  # pending, but for another manager


def test_policy_question_uses_documents(client: TestClient) -> None:
    j = ask(client, "hr", EMP, "How many earned leaves can I carry forward to next year?")
    assert j["routing"]["classification"]["data_need"] in ("rag", "both")
    assert "HR-001" in {c["source_id"] for c in j["citations"]}


def test_support_fee_visible_to_lead_only(client: TestClient) -> None:
    j = ask(client, "support", AGENT, "How much does CUST-002 pay per month for support?")
    assert "Access restricted" in j["answer"] and "25,000" not in j["answer"]
    j = ask(client, "support", LEAD, "What does CUST-002 pay per month and when does the plan renew?")
    assert "₹25,000" in j["answer"] and "2027-04-02" in j["answer"]


def test_ticket_question_combines_record_and_playbook(client: TestClient) -> None:
    j = ask(client, "support", AGENT, "How should I handle TCK-0401 and what do I tell the customer?")
    cited = {c["source_id"] for c in j["citations"]}
    assert "TCK-0401" in cited and any(c.startswith("SUP-") for c in cited)
    assert "retrieve" in j["routing"]["executed_path"]


def test_library_and_restricted_document(client: TestClient) -> None:
    lib = client.get("/api/desks/hr/documents", headers={"X-NR-Persona": EMP}).json()
    by_id = {d["document_id"]: d for d in lib}
    assert by_id["HR-001"]["readable"] and not by_id["HR-017"]["readable"]
    assert client.get("/api/desks/hr/documents/HR-017", headers={"X-NR-Persona": EMP}).status_code == 403
    doc = client.get("/api/desks/hr/documents/HR-017", headers={"X-NR-Persona": HRA}).json()
    assert doc["chunks"] and doc["access"] == "hr"


def test_upload_permissions_and_retrieval(client: TestClient, tmp_path) -> None:
    client.app.state.desks.upload_root = tmp_path
    content = ("# Night Shift Allowance\n\n## Amount\nNight shift allowance is ₹750 per night for shifts between "
               "22:00 and 06:00, paid monthly through payroll.\n")
    body = {"filename": "night-shift.md", "content_base64": base64.b64encode(content.encode()).decode(),
            "title": "Night Shift Allowance", "access": "hr"}
    assert client.post("/api/desks/hr/documents", json=body, headers={"X-NR-Persona": EMP}).status_code == 403
    r = client.post("/api/desks/hr/documents", json=body, headers={"X-NR-Persona": HRA})
    assert r.status_code == 201, r.text
    doc_id = r.json()["document_id"]
    assert doc_id.startswith("HR-1") and (tmp_path / "hr" / f"{doc_id}.md").exists()
    q = "What is the night shift allowance per night?"
    hr_cites = {c["source_id"] for c in ask(client, "hr", HRA, q)["citations"]}
    emp_cites = {c["source_id"] for c in ask(client, "hr", EMP, q)["citations"]}
    assert doc_id in hr_cites and doc_id not in emp_cites
    assert client.delete(f"/api/desks/hr/documents/{doc_id}", headers={"X-NR-Persona": HRA}).status_code == 204
    assert client.delete("/api/desks/hr/documents/HR-001", headers={"X-NR-Persona": HRA}).status_code == 400


def test_me_lists_scope_and_workflows(client: TestClient) -> None:
    j = client.get("/api/desks/support/me", headers={"X-NR-Persona": AGENT}).json()
    assert j["role"] == "agent" and j["workflows"]
    assert "monthly_fee_inr" not in j["scope"]["tables"]["support_plans"]["columns"]


# ---------------------------------------------------------------- engine fix found by the desks
def test_failed_check_stays_capped_after_calibration() -> None:
    lifting = Calibrator(xs=[0.0, 0.3, 1.0], ys=[0.7, 0.75, 0.9])  # a plateau that would lift 0.33 to 0.75
    eng = ConfidenceEngine(calibrator=lifting)
    res = eng.score({"check_pass": 0.0, "tier_prior": 0.85, "self_report": 0.9, "evidence_support": 0.9})
    assert res.score <= 0.45


def test_signed_persona_tokens_when_secret_is_set(client: TestClient) -> None:
    from pydantic import SecretStr

    from app.api.deps import get_settings_dep
    locked = client.app.state.settings.model_copy(update={"nr_persona_secret": SecretStr("s3cret"), "nr_demo_passcode": SecretStr("judge")})
    client.app.dependency_overrides[get_settings_dep] = lambda: locked
    try:
        r = client.get("/api/desks/hr/me", headers={"X-NR-Persona": "hr:employee:EMP-015"})
        assert r.status_code == 401  # a bare persona id no longer works
        assert client.post("/api/desks/login", json={"persona": "hr:hr:EMP-012", "passcode": "nope"}).status_code == 401
        tok = client.post("/api/desks/login", json={"persona": "hr:employee:EMP-015", "passcode": "judge"}).json()
        assert tok["signed"] and tok["token"].startswith("hr:employee:EMP-015.")
        assert client.get("/api/desks/hr/me", headers={"X-NR-Persona": tok["token"]}).status_code == 200
        forged = tok["token"].replace("EMP-015", "EMP-012").replace("employee", "hr")
        assert client.get("/api/desks/hr/me", headers={"X-NR-Persona": forged}).status_code == 401
    finally:
        client.app.dependency_overrides.pop(get_settings_dep, None)


def test_open_demo_login_returns_plain_persona(client: TestClient) -> None:
    r = client.post("/api/desks/login", json={"persona": "hr:employee:EMP-015"})
    assert r.json() == {"token": "hr:employee:EMP-015", "signed": False}
