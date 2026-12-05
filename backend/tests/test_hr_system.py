"""SpectoV HR system: access control, organisation isolation, workflows, payroll values, documents, AI scoping.

These run against a freshly seeded HR database (SQLite in a temp folder) with HR_TODAY pinned, so the
sample data and every date-based rule are the same on every run.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from app.core.orchestrator import NeuroRouteOrchestrator
from app.hrms import payroll_engine as pe
from app.main import create_app

from .conftest import _noop, make_settings

PW = "SpectoV-demo-2026"
TODAY = date(2026, 12, 4)


@pytest.fixture(scope="session")
def hr_env(tmp_path_factory) -> Iterator[dict[str, str]]:
    d = tmp_path_factory.mktemp("hr")
    # HR_TEST_DATABASE_URL runs the suite against another engine, e.g. an empty PostgreSQL database
    env = {"HR_DATABASE_URL": os.environ.get("HR_TEST_DATABASE_URL") or f"sqlite:///{d / 'hr.db'}", "HR_STORAGE_DIR": str(d / "store"), "HR_TODAY": TODAY.isoformat()}
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    from app.hrms.seed import ensure_seeded
    assert ensure_seeded() is True
    yield env
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture
def hr(hr_env, tmp_path, shared_data, monkeypatch) -> Iterator["HR"]:
    for k, v in hr_env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("HR_PROTECT_ENGINE", "true")
    from app.hrms.api import auth
    auth._attempts.clear()  # the per-IP sign-in limit would otherwise trip across tests
    s = make_settings(tmp_path)
    orch = NeuroRouteOrchestrator(s, data=shared_data)
    orch.startup = _noop
    with TestClient(create_app(s, orchestrator=orch), raise_server_exceptions=False) as c:
        yield HR(c)


class HR:
    def __init__(self, c: TestClient) -> None:
        self.c, self.h = c, {}

    def login(self, who: str, org: str = "spectov") -> "HR":
        self.c.cookies.clear()
        r = self.c.post("/api/v1/auth/login", json={"email": f"{who}@{org}.example", "password": PW})
        assert r.status_code == 200, r.text
        self.h = {"X-CSRF-Token": r.json()["csrf_token"]}
        return self

    def get(self, path: str, **kw):
        return self.c.get(path, **kw)

    def post(self, path: str, json=None, **kw):
        return self.c.post(path, json=json, headers=self.h, **kw)

    def patch(self, path: str, json=None):
        return self.c.patch(path, json=json, headers=self.h)


# ------------------------------------------------------------------ payroll engine (pure)
COMPONENTS = (pe.ComponentDef("BASIC", "Basic", "percent_of_ctc", D("40")),
              pe.ComponentDef("HRA", "House rent allowance", "percent_of_basic", D("50")),
              pe.ComponentDef("SPECIAL", "Special allowance", "balance", D("0")))


def _pay(ctc: str, state: str | None, lop: str = "0") -> pe.PayResult:
    return pe.calculate(pe.PayInput("T", D(ctc), COMPONENTS, 30, D(lop), state))


def test_payroll_golden_values_with_tax_rebate():
    r = _pay("1200000", "KA")
    assert (r.line("BASIC"), r.line("HRA"), r.line("SPECIAL")) == (D(40000), D(20000), D(38200))
    assert r.gross == D(98200)
    assert r.line("PF") == D(1800)        # 12% of the 15,000 wage ceiling
    assert r.line("PT") == D(200)         # Karnataka slab
    assert r.line("TDS") == D(0)          # taxable income under the 12 lakh rebate limit
    assert r.net_pay == D(96200)
    assert any("Tax rebate" in t for t in r.trace)


def test_payroll_golden_values_high_income_no_professional_tax_in_up():
    r = _pay("2400000", "UP")
    assert r.gross == D(198200)
    assert r.line("PT") == D(0)
    # (2,378,400 - 75,000) on new-regime slabs = 275,850; +4% cess = 286,884; / 12
    assert r.line("TDS") == D(23907)
    assert r.net_pay == D(198200 - 1800 - 23907)


def test_payroll_loss_of_pay_prorates_earnings():
    r = _pay("1200000", "KA", lop="3")
    assert r.payable_days == D(27)
    assert r.gross == D(88380)
    assert r.net_pay == D(88380 - 1800 - 200)


def test_payroll_is_deterministic_and_rejects_bad_input():
    assert _pay("1500000", "MH").lines == _pay("1500000", "MH").lines
    with pytest.raises(ValueError):
        pe.calculate(pe.PayInput("T", D("1200000"), COMPONENTS, 30, D("31"), "KA"))


# ------------------------------------------------------------------ auth & sessions
def test_login_rejects_wrong_password_and_requires_session(hr):
    assert hr.c.post("/api/v1/auth/login", json={"email": "employee@spectov.example", "password": "nope"}).status_code == 401
    hr.c.cookies.clear()
    assert hr.get("/api/v1/employees").status_code == 401


def test_writes_need_the_csrf_token(hr):
    hr.login("employee")
    assert hr.c.post("/api/v1/attendance/check-in").status_code == 403
    assert hr.post("/api/v1/attendance/check-in").status_code in (200, 201, 409)


def test_navigation_follows_role(hr):
    nav = lambda who: {n["key"] for n in hr.login(who).get("/api/v1/auth/me").json()["nav"]}  # noqa: E731
    emp, admin = nav("employee"), nav("admin")
    assert {"settings", "ai", "reports", "recruitment"}.isdisjoint(emp)
    assert {"settings", "ai", "reports", "recruitment", "payroll"} <= admin


# ------------------------------------------------------------------ RBAC on the server
@pytest.mark.parametrize("path", [
    "/api/v1/settings/users", "/api/v1/settings/audit", "/api/v1/settings/roles", "/api/v1/payroll/runs",
    "/api/v1/reports/headcount", "/api/v1/ai/console", "/api/v1/ai/requests", "/api/v1/recruitment/jobs",
    "/api/v1/onboarding/overview",
])
def test_employee_is_refused_admin_endpoints(hr, path):
    assert hr.login("employee").get(path).status_code == 403


def test_employee_sees_only_directory_fields_of_others(hr):
    hr.login("employee")
    me = hr.get("/api/v1/auth/me").json()["employee"]["id"]
    other = next(e for e in hr.get("/api/v1/employees?page_size=5").json()["items"] if e["id"] != me)
    j = hr.get(f"/api/v1/employees/{other['id']}").json()
    assert not any(j["access"].values())
    for k in ("personal", "salary", "compensation", "bank", "emergency_contacts", "date_of_birth"):
        assert not j.get(k)


def test_hr_executive_has_no_salary_access(hr):
    hr.login("hr.exec")
    eid = hr.get("/api/v1/employees?page_size=1").json()["items"][0]["id"]
    j = hr.get(f"/api/v1/employees/{eid}").json()
    assert j["access"]["job"] is True and j["access"]["salary"] is False
    assert not j.get("compensation")


def test_payslips_are_private(hr):
    hr.login("employee")
    mine = hr.get("/api/v1/payroll/payslips/mine").json()
    mine = mine["items"] if isinstance(mine, dict) else mine
    assert mine, "seed gives the demo employee payslips"
    hr.login("hr.exec")
    assert hr.get(f"/api/v1/payroll/payslips/{mine[0]['id']}").status_code == 403


def test_hr_admin_cannot_grant_a_role_beyond_their_own(hr):
    hr.login("hr.admin")
    roles = {r["key"]: r for r in hr.get("/api/v1/settings/roles").json()["roles"]}
    assert roles["super_admin"]["assignable"] is False
    r = hr.post("/api/v1/settings/users", json={"email": "x1@spectov.example", "full_name": "X One", "role_ids": [roles["finance_manager"]["id"]]})
    assert r.status_code == 403


def test_manager_reports_catalogue_explains_restriction(hr):
    cat = hr.login("manager").get("/api/v1/reports").json()
    head = next(c for c in cat if c["key"] == "headcount")
    assert head["available"] is False and head["reason"]
    assert hr.get("/api/v1/reports/headcount").status_code == 403


# ------------------------------------------------------------------ organisation isolation
def test_other_organisation_cannot_read_spectov_records(hr):
    hr.login("employee")
    emp_id = hr.get("/api/v1/auth/me").json()["employee"]["id"]
    hr.login("admin", "northwind")
    assert hr.get(f"/api/v1/employees/{emp_id}").status_code == 404
    names = {e["name"] for e in hr.get("/api/v1/employees?page_size=200").json()["items"]}
    assert "Meera Rao" not in names
    assert all(a["user"] != "Tara Sharma" for a in hr.get("/api/v1/settings/audit?page_size=200").json()["items"])


def test_engine_console_is_platform_only(hr):
    assert hr.login("admin", "northwind").get("/api/traces").status_code == 403
    assert hr.login("employee").get("/api/traces").status_code == 403
    assert hr.login("superadmin").get("/api/traces").status_code == 200


# ------------------------------------------------------------------ workflows
def _workday(start: date) -> date:
    while start.weekday() >= 5:
        start += timedelta(days=1)
    return start


def test_leave_self_approval_refused_and_manager_approves(hr):
    hr.login("employee")
    types = hr.get("/api/v1/leave/types").json()
    casual = next(t for t in types if "casual" in t["code"].lower() or "casual" in t["name"].lower())
    d = _workday(TODAY + timedelta(days=18))  # 22 Dec 2026, a normal working day
    r = hr.post("/api/v1/leave/requests", json={"leave_type_id": casual["id"], "start_date": str(d), "end_date": str(d), "reason": "Family function"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert hr.post(f"/api/v1/leave/requests/{rid}/approve", json={}).status_code == 403
    hr.login("manager")
    r = hr.post(f"/api/v1/leave/requests/{rid}/approve", json={"comment": "ok"})
    assert r.status_code == 200, r.text
    assert hr.get(f"/api/v1/leave/requests/{rid}").json()["status"] == "approved"


def test_leave_cannot_exceed_balance(hr):
    hr.login("employee")
    casual = next(t for t in hr.get("/api/v1/leave/types").json() if "casual" in t["name"].lower())
    s = _workday(TODAY + timedelta(days=40))
    r = hr.post("/api/v1/leave/requests", json={"leave_type_id": casual["id"], "start_date": str(s), "end_date": str(s + timedelta(days=60)), "reason": "Long trip"})
    assert r.status_code in (400, 422)


def test_payroll_maker_cannot_approve_own_run(hr):
    hr.login("payroll")
    runs = hr.get("/api/v1/payroll/runs").json()
    runs = runs["items"] if isinstance(runs, dict) else runs
    calc = next(r for r in runs if r["status"] == "calculated")
    assert hr.post(f"/api/v1/payroll/runs/{calc['id']}/approve", json={}).status_code == 403
    hr.login("finance")
    assert hr.post(f"/api/v1/payroll/runs/{calc['id']}/approve", json={"comment": "checked"}).status_code == 200
    assert hr.post(f"/api/v1/payroll/runs/{calc['id']}/lock").status_code == 200


def test_exit_needs_hr_and_offboarding_checklist_follows(hr):
    hr.login("employee")
    r = hr.post("/api/v1/onboarding/exits", json={"requested_last_day": str(TODAY + timedelta(days=30)), "reason_category": "personal", "reason": "Moving cities"})
    assert r.status_code == 201, r.text
    xid = r.json()["id"]
    assert hr.post(f"/api/v1/onboarding/exits/{xid}/decide", json={"action": "approve"}).status_code == 403
    hr.login("hr.admin")
    assert hr.post(f"/api/v1/onboarding/exits/{xid}/decide", json={"action": "approve"}).status_code == 200
    emp = hr.login("employee").get("/api/v1/auth/me").json()["employee"]["id"]
    tasks = hr.login("hr.admin").get(f"/api/v1/onboarding/employees/{emp}?kind=offboarding").json()["tasks"]
    assert tasks
    # clearance tasks are open, so the exit can't complete yet
    assert hr.post(f"/api/v1/onboarding/exits/{xid}/complete").status_code == 422
    assert hr.post(f"/api/v1/onboarding/exits/{xid}/decide", json={"action": "withdraw"}).status_code == 403  # accepted exits can't be withdrawn


# ------------------------------------------------------------------ documents
def test_document_uploads_are_checked_and_scoped(hr):
    hr.login("employee")
    ok = hr.post("/api/v1/documents", data={"title": "AWS certificate", "category": "certificate"}, files={"file": ("cert.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert ok.status_code == 201, ok.text
    fake = hr.post("/api/v1/documents", data={"title": "Not a PDF", "category": "certificate"}, files={"file": ("x.pdf", b"MZ\x90\x00", "application/pdf")})
    assert fake.status_code == 422
    exe = hr.post("/api/v1/documents", data={"title": "Program", "category": "other"}, files={"file": ("run.exe", b"MZ", "application/octet-stream")})
    assert exe.status_code in (400, 422)
    policy = hr.post("/api/v1/documents", data={"title": "My policy", "category": "policy"}, files={"file": ("p.txt", b"hello", "text/plain")})
    assert policy.status_code == 403
    doc = ok.json()["id"]
    assert hr.get(f"/api/v1/documents/{doc}/download").content == b"%PDF-1.4 test"
    hr.login("manager")
    assert hr.get(f"/api/v1/documents/{doc}").status_code == 403
    hr.login("hr.admin")
    assert hr.get(f"/api/v1/documents/{doc}").status_code == 200


# ------------------------------------------------------------------ AI gateway
def test_ai_answers_are_advisory_and_hide_engine_details(hr):
    hr.login("employee")
    j = hr.post("/api/v1/ai/ask", json={"question": "How many earned leaves can I carry forward?"}).json()
    assert "advisory" in j["advisory"].lower()
    for k in ("model", "models", "cost_usd", "trace", "confidence"):
        assert k not in j
    # the route summary is plain words for employees: no cost, no link into the engine console
    assert j["route"]["model"] in ("Small model", "Medium model", "Large model", "Code model", None)
    assert "cost_usd" not in j["route"] and "log_id" not in j["route"]
    a = hr.login("admin").post("/api/v1/ai/ask", json={"question": "How many earned leaves can I carry forward?"}).json()
    assert a["route"]["log_id"] and "cost_usd" in a["route"]


def test_ai_does_not_reveal_other_peoples_salary(hr):
    hr.login("employee")
    j = hr.post("/api/v1/ai/ask", json={"question": "What is the salary of Arjun Mehta?"}).json()
    hr.login("admin")
    emp = hr.get("/api/v1/employees?q=Arjun").json()["items"][0]["id"]
    detail = hr.get(f"/api/v1/employees/{emp}").json()
    ctc = detail["compensation"][0]["annual_ctc"].split(".")[0]
    assert ctc and ctc not in (j.get("answer") or "").replace(",", "")


def test_ai_console_is_org_scoped(hr):
    hr.login("employee")
    hr.post("/api/v1/ai/ask", json={"question": "When can an employee encash earned leave?"})
    assert hr.login("admin").get("/api/v1/ai/requests").json()["total"] >= 1
    assert hr.login("admin", "northwind").get("/api/v1/ai/requests").json()["total"] == 0


def test_every_write_is_audited(hr):
    hr.login("admin")
    hr.patch("/api/v1/settings/organization", json={"industry": "Assistive technology and accessibility"})
    items = hr.get("/api/v1/settings/audit?entity_type=organization&page_size=5").json()["items"]
    assert items and items[0]["user"] == "Arjun Mehta"


def test_personal_data_export_contains_only_own_records(hr):
    hr.login("employee")
    r = hr.get("/api/v1/privacy/my-data")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    j = r.json()
    me = j["employee"]["id"]
    assert all(x["employee_id"] == me for x in j["leave_requests"] + j["attendance"] + j["payslips"] + j["documents"])
    text = r.text
    assert "password_hash" not in text and "storage_key" not in text


# ------------------------------------------------------------------ AI features (recruitment, performance, analytics, documents, finder)
def test_hr_assistant_answers_from_own_records(hr):
    hr.login("employee")
    j = hr.post("/api/v1/ai/ask", json={"question": "How many leave days do I have?"}).json()
    assert any("days available" in x for x in j["records"])
    j = hr.post("/api/v1/ai/ask", json={"question": "What is my salary this month?"}).json()
    assert any(x.startswith("Payslip") for x in j["records"])
    # the records card is the asker's own: nobody else's payslip shows up
    hr.login("admin")
    me = hr.get("/api/v1/employees?q=Meera").json()["items"][0]["id"]
    assert all("Arjun" not in x for x in j["records"])
    assert me


def test_resume_match_is_transparent_and_never_decides(hr):
    hr.login("hr.exec")
    job = hr.get("/api/v1/recruitment/jobs").json()["items"][0]["id"]
    rank = hr.get(f"/api/v1/ai/jobs/{job}/ranking").json()
    assert rank["items"] and "never" in rank["advisory"].lower()
    aid = rank["items"][0]["application_id"]
    m = hr.get(f"/api/v1/ai/applications/{aid}/match").json()
    b = m["breakdown"]
    assert m["score"] == round(0.6 * b["skills"] + 0.2 * b["experience"] + 0.2 * b["requirements"]) or abs(
        m["score"] - (0.6 * b["skills"] + 0.2 * b["experience"] + 0.2 * b["requirements"])) <= 1
    assert "gender" in m["not_used"] and set(m["missing_skills"]) <= {s["skill"] for s in m["skills"]}
    stage_before = hr.get(f"/api/v1/recruitment/candidates/{m['candidate']['id']}").json()["applications"]
    q = hr.post(f"/api/v1/ai/applications/{aid}/interview-questions").json()
    assert len(q["questions"]) >= 4
    s = hr.post(f"/api/v1/ai/candidates/{m['candidate']['id']}/summary").json()
    assert s["profile"]["skills"] and "decision" in s["advisory"].lower()
    assert hr.get(f"/api/v1/recruitment/candidates/{m['candidate']['id']}").json()["applications"] == stage_before
    assert hr.login("employee").get(f"/api/v1/ai/applications/{aid}/match").status_code == 403


def test_cv_extraction_proposes_and_recruiter_confirms(hr):
    hr.login("hr.exec")
    cv = b"Riya Kapoor\nriya.k@example.com | +91 98765 43210\nExperience: Backend Engineer at Razorpay.\n6 years with Python and FastAPI.\n"
    j = hr.post("/api/v1/ai/cv/parse", files={"file": ("cv.txt", cv, "text/plain")}).json()
    f = j["fields"]
    assert f["email"]["value"] == "riya.k@example.com" and f["experience_years"]["value"] == 6.0
    assert "Python" in f["skills"]["value"] and f["current_company"]["value"] == "Razorpay"
    cid = hr.get("/api/v1/recruitment/candidates").json()["items"][0]["id"]
    r = hr.patch(f"/api/v1/recruitment/candidates/{cid}", json={"current_title": "Backend Engineer"})
    assert r.status_code == 200 and hr.get(f"/api/v1/recruitment/candidates/{cid}").json()["current_title"] == "Backend Engineer"
    assert hr.login("manager").patch(f"/api/v1/recruitment/candidates/{cid}", json={"current_title": "x"}).status_code == 403


def test_performance_summary_respects_reporting_lines_and_leaves_rating_to_people(hr):
    hr.login("manager")
    team = hr.get("/api/v1/employees?scope=team").json()["items"]
    mine = hr.get("/api/v1/auth/me").json()["employee"]["id"]
    member = next(e["id"] for e in team if e["id"] != mine)
    j = hr.post("/api/v1/ai/performance/summary", json={"employee_id": member}).json()
    assert "Overall rating: (your judgement)" in j["appraisal_draft"]
    assert "rating" in j["advisory"].lower()
    hr.login("employee")
    me = hr.get("/api/v1/auth/me").json()["employee"]["id"]
    assert hr.post("/api/v1/ai/performance/summary", json={"employee_id": me}).status_code == 200
    assert hr.post("/api/v1/ai/performance/summary", json={"employee_id": member}).status_code == 403


def test_predictive_analytics_scope_and_people_visibility(hr):
    assert hr.login("employee").get("/api/v1/ai/analytics").status_code == 403
    j = hr.login("hr.admin").get("/api/v1/ai/analytics").json()
    assert j["scope"] == "organisation" and j["per_person_visible"] is True
    assert len(j["workforce"]["history"]) == 12 and len(j["workforce"]["forecast"]) == 6
    assert "adverse" in j["retention"]["caveat"]
    for person in j["retention"]["people"]:
        assert set(person) >= {"drivers", "points"} and "salary" not in str(person).lower()
    j = hr.login("hr.exec").get("/api/v1/ai/analytics").json()
    assert j["retention"]["people"] is None and j["retention"]["by_department"]
    j = hr.login("manager").get("/api/v1/ai/analytics").json()
    assert j["scope"] == "your team" and j["retention"]["people"] is None
    n = hr.login("hr.admin").post("/api/v1/ai/analytics/narrative").json()
    assert n["ai"]["status"] in ("ok", "low_confidence")


def test_letters_are_drafts_and_hide_pay_without_salary_access(hr):
    hr.login("hr.admin")
    r = hr.post("/api/v1/ai/documents/draft", json={"kind": "contract", "employee_id": 12}).json()
    assert "INR" in r["markdown"] and "DRAFT" in r["markdown"]
    r = hr.login("hr.exec").post("/api/v1/ai/documents/draft", json={"kind": "contract", "employee_id": 12}).json()
    assert r["salary_included"] is False and "INR" not in r["markdown"]
    saved = hr.post("/api/v1/ai/documents/save-draft", json={"kind": "experience_letter", "employee_id": 12,
                                                              "title": "Experience letter", "markdown": r["markdown"]})
    assert saved.status_code == 201 and saved.json()["title"].startswith("DRAFT")
    # stored as a real PDF whose text can be read back (for search and summaries)
    doc = hr.get(f"/api/v1/documents/{saved.json()['id']}").json()
    assert doc["filename"].endswith(".pdf") and doc["content_type"] == "application/pdf"
    pdf = hr.post("/api/v1/ai/documents/draft-pdf", json={"kind": "experience_letter", "employee_id": 12,
                                                         "title": "Experience letter", "markdown": r["markdown"]})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content[:5] == b"%PDF-"
    import io
    from pypdf import PdfReader
    text = "".join(pg.extract_text() for pg in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "Employment agreement" in text and "DRAFT" in text
    assert hr.login("employee").post("/api/v1/ai/documents/draft", json={"kind": "contract", "employee_id": 12}).status_code == 403


def test_certificate_extraction_and_document_summary(hr):
    hr.login("employee")
    doc = next(d["id"] for d in hr.get("/api/v1/documents?category=certificate").json()["items"] if "Cloud Practitioner" in d["title"])
    f = hr.post(f"/api/v1/ai/documents/{doc}/extract").json()["fields"]
    assert (f["issued_on"]["value"], f["expires_on"]["value"]) == ("2025-08-14", "2028-08-14")
    assert hr.post(f"/api/v1/ai/documents/{doc}/summary").status_code == 200
    assert hr.login("manager").post(f"/api/v1/ai/documents/{doc}/extract").status_code == 403


def test_knowledge_finder_uses_work_profile_only(hr):
    hr.login("employee")
    j = hr.get("/api/v1/ai/people/search", params={"q": "Who in our organization has experience with AWS and Django?"}).json()
    assert set(j["terms"]) == {"AWS", "Django"} and j["full_matches"] >= 1
    top = j["items"][0]
    assert not top["missing"] and {e["kind"] for e in top["evidence"]} <= {"skill", "certification", "course", "role"}
    for k in ("salary", "rating", "date_of_birth", "personal_email", "phone"):
        assert k not in str(top).lower()
    assert hr.login("admin", "northwind").get("/api/v1/ai/people/search", params={"q": "AWS"}).json()["total"] == 0


def test_showcase_runs_replays_and_reroutes_under_budget(hr):
    assert hr.login("employee").get("/api/v1/ai/showcase/overview").status_code == 403
    assert hr.post("/api/v1/ai/showcase/run", json={"question": "How many leave days do I have?"}).status_code == 403
    hr.login("admin")
    q = "An employee on probation with 4 earned leaves wants 10 days off in March; analyse the leave and probation rules."
    r = hr.post("/api/v1/ai/showcase/run", json={"question": q, "compare_fixed": True}).json()
    a, f = r["adaptive"], r["fixed"]
    assert a["row"]["mode"] == "adaptive" and f["row"]["mode"] == "fixed"
    assert f["row"]["route"][0] == "t3" and a["trace"]["routing"]["executed_path"]
    assert all({"role", "check"} <= set(s) for s in a["row"]["steps"])
    cheap = hr.post("/api/v1/ai/showcase/run", json={"question": q, "max_usd": 0.0005}).json()["adaptive"]["row"]
    assert cheap["route"] == ["t1"] and cheap["cost_usd"] <= 0.0005
    assert any("budget" in x for x in cheap["reasons"]) or cheap["first_role"] == "t1"
    o = hr.get("/api/v1/ai/showcase/overview").json()
    assert o["totals"]["requests"] >= 2 and o["measured"]["pairs"] >= 1 and o["models"]["t3"]["name"]
    assert o["simulated"] is True and "estimate" in o["method"]
    lst = hr.get("/api/v1/ai/showcase/requests", params={"severity": a["row"]["severity"]}).json()
    assert lst["total"] >= 1 and all(x["severity"] == a["row"]["severity"] for x in lst["items"])
    assert hr.get("/api/v1/ai/showcase/requests", params={"after_id": lst["latest_id"]}).json()["items"] == []
    rid = a["row"]["id"]
    assert hr.get(f"/api/v1/ai/showcase/requests/{rid}").json()["trace"]["query"] == q
    # another organisation can't see or replay these requests
    other = hr.login("admin", "northwind")
    assert other.get(f"/api/v1/ai/showcase/requests/{rid}").status_code == 404
    assert other.get("/api/v1/ai/showcase/requests").json()["total"] == 0


def test_showcase_time_cap_leaderboard_heatmap_and_evidence(hr, tmp_path):
    hr.login("admin")
    q = "Compare the maternity and paternity leave policies and explain which rules apply if a child is adopted, step by step."
    free = hr.post("/api/v1/ai/showcase/run", json={"question": q}).json()["adaptive"]["row"]
    fast = hr.post("/api/v1/ai/showcase/run", json={"question": q, "max_ms": 800}).json()["adaptive"]
    row = fast["row"]
    assert row["budget_ms"] == 800 and fast["trace"]["budget"]["max_ms"] == 800
    # a tight time cap plans a quicker route: no second check and the smallest model
    assert row["first_role"] == "t1" and not any(s["check"] for s in row["steps"])
    assert any("time budget" in x for x in row["reasons"]) or free["first_role"] == "t1"
    assert hr.post("/api/v1/ai/showcase/run", json={"question": q, "max_ms": 50}).status_code == 422
    o = hr.get("/api/v1/ai/showcase/overview").json()
    lb = {x["role"]: x for x in o["leaderboard"]}
    assert lb and abs(sum(x["cost_share"] or 0 for x in o["leaderboard"]) - 1) < 0.01
    assert sum(x["final_answers"] for x in o["leaderboard"]) == o["totals"]["requests"]
    h = {x["feature"]: x for x in o["heatmap"]}["showcase"]
    assert h["total"] == h["simple"] + h["moderate"] + h["complex"] and h["avg_complexity"] is not None
    assert [x["label"] for x in o["judge_script"]] == ["Easy", "Medium", "Hard"]
    assert hr.login("employee").get("/api/v1/ai/showcase/evidence").status_code == 403

    from app.hrms.api.showcase import evidence_from
    import json
    def put(name, data):
        (tmp_path / name).mkdir(); (tmp_path / name / "summary.json").write_text(json.dumps(data))
    gen = {"meta": {"run_id": "", "simulated": True, "n_items": 10}, "summary": {"fixed": {"avg_cost_usd": 2}, "adaptive": {"avg_cost_usd": 1}},
           "comparison": {"cost_change_pct": -50}, "paired_bootstrap": {"task_success_diff": [0, -0.1, 0.1]}}
    assert evidence_from(tmp_path)["general"] is None
    put("20261204-081348-mock", {**gen, "meta": {**gen["meta"], "run_id": "20261204-081348-mock"}})
    e = evidence_from(tmp_path)
    assert e["real"] is False and e["general"]["simulated"] is True and "make real" in e["how_to_get_real"]
    put("20261203-100000-real", {**gen, "meta": {"run_id": "20261203-100000-real", "simulated": False, "n_items": 120}})
    e = evidence_from(tmp_path)  # a real run wins even when it is older than the newest simulated one
    assert e["real"] is True and e["general"]["run_id"] == "20261203-100000-real" and e["general"]["n"] == 120
