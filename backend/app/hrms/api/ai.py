"""AI assistance in the HR system, served by NeuroRoute in the background, and the AI Intelligence console.

Everything here is advisory. Deterministic numbers (signals, rankings, scores) are computed in code;
models only write the narrative, and only from data the signed-in person may already see."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.data_services import RetrievedChunk
from app.hrms import ai_gateway
from app.hrms.common import PageParams, bad, employee_brief, forbid, get_or_404, paginate, scoped, search_filter, today
from app.hrms.db import get_db
from app.hrms.models import (AIRequestLog, Application, Attendance, Candidate, Department, Document, Employee,
                             ExitRequest, Interview, InterviewFeedback, JobPosting, LeaveRequest, User)
from app.hrms.rbac import Principal
from app.hrms.security import require
from app.rag.embedder import LocalLSAEmbedder
from app.rag.index import HybridIndex
from app.rag.loaders import Document as RagDoc

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


def _engine_ready(request: Request) -> Any:
    st = request.app.state
    if getattr(st, "orchestrator", None) is None:
        raise HTTPException(503, "The AI service is not available right now. Everything else keeps working.")
    return st


# ------------------------------------------------------------------ policy questions (every employee)
class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    voice: bool = False  # spoken, transcribed in the browser


SUGGESTIONS = {
    "employee": ["How many leave days do I have?", "What is my salary this month?", "When is my next appraisal?",
                 "What is the company's work-from-home policy?", "How many earned leaves can I carry forward?",
                 "What is the notice period during probation?"],
    "manager": ["How many leave days do I have?", "When is my next appraisal?",
                "What should I check before approving a long leave?", "How does the probation review work?",
                "What is the process if someone on my team resigns?"],
    "hr": ["When can an employee encash earned leave?", "What does the POSH policy require us to do after a complaint?",
           "Who approves an exception to the hybrid policy?"],
}


@router.get("/suggestions")
def suggestions(p: Principal = Depends(require("ai.use"))) -> list[str]:
    key = "hr" if p.can("employee.read.org") else "manager" if p.team_ids else "employee"
    return SUGGESTIONS[key]


@router.post("/ask")
async def ask(body: AskBody, request: Request, p: Principal = Depends(require("ai.use")), db: Session = Depends(get_db)) -> dict:
    st = _engine_ready(request)
    policies = await ai_gateway.policy_index(db, p.org_id)
    data = ai_gateway.HRDataServices(db, p, policies)
    res = await ai_gateway.run(st, db, p, "policy_qa", body.question.strip(), data, voice=body.voice)
    out = res.public()
    out["records"] = data.record_lines  # quoted from the asker's own records, not generated
    out["route"] = res.route(console=p.can("ai.console"))
    if not out["citations"] and not data.record_lines and res.status == "ok":
        out["notes"].append("No policy passage supported this answer. Confirm it with HR.")
    return out


# ------------------------------------------------------------------ recruitment
@router.post("/interview-summary/{application_id}")
async def interview_summary(application_id: int, request: Request, p: Principal = Depends(require("recruitment.read")),
                            db: Session = Depends(get_db)) -> dict:
    st = _engine_ready(request)
    app_ = get_or_404(db, Application, application_id, p, "Application")
    cand, job = db.get(Candidate, app_.candidate_id), db.get(JobPosting, app_.job_id)
    rows = db.execute(select(InterviewFeedback, Interview.round_name).join(Interview, Interview.id == InterviewFeedback.interview_id)
                      .where(Interview.application_id == application_id, InterviewFeedback.organization_id == p.org_id)).all()
    if not rows:
        raise bad("There is no interview feedback for this application yet")
    names = employee_brief(db, {f.reviewer_id for f, _ in rows})
    recs = Counter(f.recommendation for f, _ in rows)
    facts = {"rounds": len(rows), "average_rating": round(mean(f.rating for f, _ in rows), 2),
             "recommendations": dict(recs), "lowest_rating": min(f.rating for f, _ in rows),
             "split_decision": len({r for r in recs if r in ("hire", "strong_hire")}) > 0 and
                               len({r for r in recs if r in ("no_hire", "strong_no_hire")}) > 0,
             # verbatim from the interviewers, so the summary can be checked against what they wrote
             "rounds_detail": [{"round": rnd, "interviewer": names.get(f.reviewer_id, {}).get("name"), "rating": f.rating,
                                "recommendation": f.recommendation, "strengths": f.strengths, "concerns": f.concerns}
                               for f, rnd in rows]}
    extra = [RetrievedChunk(chunk_id=f"FB-{f.id}", document_id=f"FB-{f.id}",
                            title=f"{rnd} feedback from {names.get(f.reviewer_id, {}).get('name', 'interviewer')}",
                            text=f"Round: {rnd}. Rating {f.rating}/5. Recommendation: {f.recommendation}. "
                                 f"Strengths: {f.strengths or '-'}. Concerns: {f.concerns or '-'}.",
                            score=1.0, data_status="MOCK_SYNTHETIC" if f.is_sample else "INTERNAL") for f, rnd in rows]
    q = (f"Summarise the interview feedback for {cand.full_name} for the {job.title} role: common strengths, "
         f"concerns, where interviewers disagree, and what to probe next. Do not recommend hiring or rejecting.")
    data = ai_gateway.HRDataServices(db, p, None, extra=extra, own_records=False)
    res = await ai_gateway.run(st, db, p, "feedback_summary", q, data, {"application_id": application_id})
    return {**res.public(), "facts": facts, "candidate": cand.full_name, "job": job.title,
            "decision_note": "The hiring decision is made by the hiring manager and HR in the Recruitment pipeline."}


@router.get("/candidates/search")
async def candidate_search(q: str = Query(min_length=2, max_length=300), job_id: int | None = None, limit: int = Query(10, ge=1, le=50),
                           p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> dict:
    """Ranks candidates by how well their CV text and skills match the query (local hybrid search, no model call).
    The score is a text-match score, not a judgement of the person."""
    query_text = q
    if job_id is not None:
        job = get_or_404(db, JobPosting, job_id, p, "Job")
        query_text = f"{q} {job.title} {job.skills} {job.requirements[:400]}"
    cands = db.scalars(scoped(Candidate, p)).all()
    if not cands:
        return {"items": [], "advisory": ai_gateway.ADVISORY}
    docs = [RagDoc(doc_id=str(c.id), title=f"{c.current_title or ''} {c.skills}",
                   text=f"{c.full_name}. {c.current_title or ''} at {c.current_company or ''}. Skills: {c.skills}. "
                        f"{(c.resume_text or '')[:3000]}") for c in cands]
    idx = HybridIndex(LocalLSAEmbedder())
    await idx.build(docs)
    hits = await idx.search(query_text, top_k=limit)
    by_id = {str(c.id): c for c in cands}
    terms = {t.strip().lower() for t in q.replace(",", " ").split() if len(t) > 2}
    items = []
    for h in hits:
        c = by_id[h.document_id]
        skills = [s.strip() for s in c.skills.split(",") if s.strip()]
        items.append({"candidate_id": c.id, "name": c.full_name, "current_title": c.current_title,
                      "experience_years": c.experience_years, "location": c.location, "score": round(h.score, 3),
                      "matched_skills": [s for s in skills if s.lower() in terms or any(t in s.lower() for t in terms)],
                      "is_sample": c.is_sample})
    ai_gateway.local_log(db, p, "candidate_search", q, f"{len(items)} candidates ranked")
    return {"items": items, "method": "Hybrid text search (BM25 + LSA) over CV text and skills. No AI model involved.",
            "advisory": "Ranking by text match only. Review each profile; never reject a candidate on this score."}


# ------------------------------------------------------------------ workforce signals
def _signals(db: Session, p: Principal) -> list[dict[str, Any]]:
    scope = p.employee_scope("employee")
    emps = [e for e in db.scalars(scoped(Employee, p)) if scope is None or e.id in scope]
    ids = {e.id for e in emps}
    active = [e for e in emps if e.status != "exited"]
    depts = dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == p.org_id)).all())
    t = today()
    out: list[dict[str, Any]] = []

    ending = [e for e in active if e.status == "probation" and e.probation_end_date and t <= e.probation_end_date <= t + timedelta(days=30)]
    if ending:
        out.append({"id": "SIG-probation", "severity": "action", "title": f"{len(ending)} probation review(s) due in 30 days",
                    "detail": ", ".join(f"{e.full_name} ({e.probation_end_date:%d %b})" for e in sorted(ending, key=lambda e: e.probation_end_date)[:6]),
                    "link": "#/employees?status=probation"})

    old = db.scalars(select(LeaveRequest).where(LeaveRequest.organization_id == p.org_id, LeaveRequest.status == "pending",
                                                LeaveRequest.created_at <= datetime.now(timezone.utc) - timedelta(days=3))).all()
    old = [r for r in old if r.employee_id in ids]
    if old:
        out.append({"id": "SIG-approvals", "severity": "action", "title": f"{len(old)} leave request(s) waiting more than 3 days",
                    "detail": "Slow approvals block people's plans. Approvers are reminded on their dashboard.",
                    "link": "#/leave?view=approvals"})

    start = t - timedelta(days=30)
    agg: dict[int, dict[str, float]] = defaultdict(lambda: {"n": 0, "absent": 0, "late": 0, "ot": 0})
    emp_dept = {e.id: e.department_id for e in emps}
    for eid, st, late, ot in db.execute(select(Attendance.employee_id, Attendance.status, Attendance.late_minutes,
                                               Attendance.overtime_minutes).where(Attendance.organization_id == p.org_id,
                                                                                  Attendance.date >= start)):
        if eid not in ids:
            continue
        a = agg[emp_dept.get(eid)]
        a["n"] += 1
        a["absent"] += st == "absent"
        a["late"] += 1 if late else 0
        a["ot"] += ot
    total_n = sum(a["n"] for a in agg.values()) or 1
    org_abs = sum(a["absent"] for a in agg.values()) / total_n
    org_late = sum(a["late"] for a in agg.values()) / total_n
    for did, a in sorted(agg.items(), key=lambda x: depts.get(x[0]) or ""):
        if a["n"] < 40:
            continue
        name = depts.get(did, "No department")
        absr, later = a["absent"] / a["n"], a["late"] / a["n"]
        if org_abs > 0 and absr >= 1.5 * org_abs and absr >= 0.04:
            out.append({"id": f"SIG-absence-{did}", "severity": "watch", "title": f"Unplanned absence is high in {name}",
                        "detail": f"{absr:.1%} of working days in the last 30 days vs {org_abs:.1%} across the organisation.",
                        "link": "#/reports/attendance"})
        if org_late > 0 and later >= 1.5 * org_late and later >= 0.1:
            out.append({"id": f"SIG-late-{did}", "severity": "watch", "title": f"Late arrivals are frequent in {name}",
                        "detail": f"{later:.0%} of days late vs {org_late:.0%} overall. Check shift timings before anything else.",
                        "link": "#/reports/attendance"})
        ot_week = a["ot"] / 60 / max(1, a["n"] / 5)
        if ot_week >= 4:
            out.append({"id": f"SIG-overtime-{did}", "severity": "watch", "title": f"Sustained overtime in {name}",
                        "detail": f"About {ot_week:.1f} overtime hours per person per week over the last 30 days.",
                        "link": "#/reports/attendance"})

    q_start = t - timedelta(days=90)
    exits = db.scalars(select(ExitRequest).where(ExitRequest.organization_id == p.org_id, ExitRequest.submitted_on >= q_start)).all()
    exits = [x for x in exits if x.employee_id in ids]
    if len(exits) >= 2:
        reasons = Counter(x.reason_category or "not given" for x in exits).most_common(3)
        out.append({"id": "SIG-exits", "severity": "watch", "title": f"{len(exits)} resignations in the last 90 days",
                    "detail": "Top reasons: " + ", ".join(f"{r} ({n})" for r, n in reasons), "link": "#/onboarding?tab=exits"})

    if p.can("documents.manage"):
        exp = db.scalar(select(func.count()).select_from(Document).where(
            Document.organization_id == p.org_id, Document.expires_on.is_not(None),
            Document.expires_on <= t + timedelta(days=30)))
        if exp:
            out.append({"id": "SIG-docs", "severity": "action", "title": f"{exp} document(s) expire within 30 days",
                        "detail": "ID proofs, visas or certificates that need renewing.", "link": "#/documents?view=expiring"})
    if not out:
        out.append({"id": "SIG-none", "severity": "info", "title": "Nothing needs attention", "detail": "All signals are within normal ranges.",
                    "link": None})
    return out


@router.get("/workforce-insights")
def workforce_insights(p: Principal = Depends(require("reports.read")), db: Session = Depends(get_db)) -> dict:
    return {"scope": "organisation" if p.employee_scope("employee") is None else "your team",
            "signals": _signals(db, p),
            "method": "Rules over attendance, leave, probation, exits and documents. Thresholds are fixed in code; no AI model decides a signal.",
            "advisory": ai_gateway.ADVISORY}


@router.post("/workforce-insights/narrative")
async def workforce_narrative(request: Request, p: Principal = Depends(require("reports.read")), db: Session = Depends(get_db)) -> dict:
    st = _engine_ready(request)
    sig = [s for s in _signals(db, p) if s["severity"] != "info"]
    if not sig:
        return {"answer": "Nothing needs attention right now.", "citations": [], "advisory": ai_gateway.ADVISORY, "signals": []}
    extra = [RetrievedChunk(chunk_id=s["id"], document_id=s["id"], title=s["title"], text=f"{s['title']}. {s['detail']}",
                            score=1.0, data_status="MOCK_SYNTHETIC") for s in sig]
    data = ai_gateway.HRDataServices(db, p, None, extra=extra, own_records=False)
    q = ("Write a short briefing for an HR leader from these workforce signals: what to look at first and why, and one "
         "practical next step each. Do not speculate about individuals.")
    res = await ai_gateway.run(st, db, p, "workforce_insight", q, data)
    return {**res.public(), "signals": sig}


# ------------------------------------------------------------------ AI Intelligence console (admins)
@router.get("/console")
def console(request: Request, days: int = Query(30, ge=1, le=365), p: Principal = Depends(require("ai.console")),
            db: Session = Depends(get_db)) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    logs = db.scalars(scoped(AIRequestLog, p).where(AIRequestLog.created_at >= since)).all()
    engine = [l for l in logs if l.provider_mode != "local"]
    by_feature: dict[str, dict[str, Any]] = {}
    for l in logs:
        f = by_feature.setdefault(l.feature, {"feature": l.feature, "requests": 0, "cost_usd": 0.0, "escalations": 0, "confidence": []})
        f["requests"] += 1
        f["cost_usd"] += l.cost_usd
        f["escalations"] += l.escalations
        if l.confidence is not None:
            f["confidence"].append(l.confidence)
    for f in by_feature.values():
        c = f.pop("confidence")
        f["avg_confidence"] = round(mean(c), 3) if c else None
        f["cost_usd"] = round(f["cost_usd"], 6)
    models = Counter(m.strip() for l in engine for m in (l.models or "").split(",") if m.strip())
    by_day: dict[str, int] = Counter(l.created_at.date().isoformat() for l in logs)
    registry = getattr(getattr(request.app.state, "orchestrator", None), "registry", None)
    settings = request.app.state.settings
    mode, reasons = settings.provider_status()
    return {
        "engine": {"name": "NeuroRoute", "provider_mode": mode, "simulated": mode != "real", "fallback_reasons": reasons,
                   "available": registry is not None,
                   "note": "Demo mode: model calls are simulated, costs and latencies are estimates." if mode != "real" else None},
        "totals": {"requests": len(logs), "engine_requests": len(engine),
                   "cost_usd": round(sum(l.cost_usd for l in engine), 6),
                   "avg_latency_ms": round(mean(l.latency_ms for l in engine), 1) if engine else None,
                   "escalations": sum(l.escalations for l in engine),
                   "low_confidence": sum(1 for l in engine if l.status == "low_confidence"),
                   "errors": sum(1 for l in engine if l.status == "error")},
        "by_feature": sorted(by_feature.values(), key=lambda f: -f["requests"]),
        "models": [{"role": k, "calls": v} for k, v in models.most_common()],
        "by_day": [{"date": d, "requests": n} for d, n in sorted(by_day.items())],
        "guardrails": [
            "Payroll is calculated by deterministic code. No model reads or writes payroll values.",
            "AI only sees what the asking user may see: policy sections are filtered by role before ranking.",
            "Every AI answer is labelled advisory; approvals and decisions stay with people.",
            "Questions and answers stay in this organisation's data; the engine's shared log keeps routing only.",
        ],
    }


@router.get("/requests")
def requests_(params: PageParams = Depends(), feature: str | None = Query(None, max_length=40),
              p: Principal = Depends(require("ai.console")), db: Session = Depends(get_db)) -> dict:
    stmt = scoped(AIRequestLog, p)
    if feature:
        stmt = stmt.where(AIRequestLog.feature == feature)
    f = search_filter(params.q, AIRequestLog.question)
    if f is not None:
        stmt = stmt.where(f)
    items, total = paginate(db, stmt, params, {"created_at": AIRequestLog.created_at, "cost": AIRequestLog.cost_usd,
                                               "confidence": AIRequestLog.confidence}, AIRequestLog.created_at.desc())
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({l.user_id for l in items if l.user_id}))).all())
    return {"items": [{"id": l.id, "at": l.created_at, "user": names.get(l.user_id), "feature": l.feature,
                       "question": l.question, "status": l.status, "confidence": l.confidence, "cost_usd": l.cost_usd,
                       "latency_ms": l.latency_ms, "models": l.models, "escalations": l.escalations,
                       "provider_mode": l.provider_mode, "has_trace": l.trace is not None} for l in items],
            "total": total, "page": params.page, "page_size": params.page_size}


@router.get("/requests/{log_id}")
def request_detail(log_id: int, p: Principal = Depends(require("ai.console")), db: Session = Depends(get_db)) -> dict:
    l = get_or_404(db, AIRequestLog, log_id, p, "AI request")
    return {"id": l.id, "at": l.created_at, "feature": l.feature, "question": l.question, "answer": l.answer,
            "status": l.status, "provider_mode": l.provider_mode, "trace": l.trace}
