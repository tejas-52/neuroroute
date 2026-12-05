"""The only door between the HR system and NeuroRoute.

Rules this module enforces:
- NeuroRoute only ever sees data the signed-in person may see. Policy retrieval is filtered by the same
  document rules as the Documents module, before ranking; record lookups use the person's own scope.
- AI output is advisory. Nothing here writes HR records, approves anything or touches payroll numbers.
- Every AI request is logged in the organisation's own ai_request_logs (question, answer, full trace).
  The engine's shared trace store gets a redacted copy, so the engine console never shows HR content.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.data_services import NullDataServices, RetrievedChunk, SqlResult, ToolResult
from app.hrms import domain
from app.hrms.common import today
from app.hrms.models import AIRequestLog, Document, DocumentVersion, Employee, Holiday, Organization
from app.hrms.rbac import Principal
from app.rag.embedder import LocalLSAEmbedder
from app.rag.index import HybridIndex
from app.rag.loaders import Document as RagDoc
from app.schemas.query import QueryRequest, QueryResponse

ADVISORY = ("AI-generated and advisory. Check the cited policy or record before acting; "
            "decisions stay with the people authorised to make them.")

HR_CUES: dict[str, list[str]] = {
    "enterprise": [r"leaves?\b", r"holiday", r"payslip", r"reimburs", r"apprais", r"probation", r"notice period",
                   r"onboard", r"benefit", r"insurance", r"hybrid", r"work from home", r"\bwfh\b", r"posh", r"harass",
                   r"grievance", r"maternity", r"paternity", r"resign", r"referral", r"\bhr\b", r"allowance", r"policy",
                   r"salary", r"\bpay\b", r"goals?\b", r"attendance", r"training", r"course", r"manager", r"review cycle"],
    # questions about the asker's own records: answered from their records (leave, payslip, appraisal, goals...)
    "sql": [r"\bmy (salary|payslip|pay|net pay|leaves?|leave balance|goals?|attendance|manager|appraisal|review|courses?|training)\b",
            r"\bdo i have\b", r"\bhave i (got|taken)\b", r"\bwhen is my\b", r"\bnext apprais", r"\bam i (late|on probation)",
            r"\bleave days\b", r"\bdays (left|remaining)\b", r"\bthis month\b", r"\bupcoming holidays?\b", r"\bnext holiday\b"],
    "rag": [r"how (do|can|should|to) (i|we)", r"can i\b", r"am i (allowed|eligible|entitled)", r"eligib", r"entitle",
            r"process", r"rules?\b", r"allowed", r"what happens", r"carry forward", r"policy", r"limit"],
}


# ------------------------------------------------------------------ policy index (per organisation)
@dataclass
class PolicyIndex:
    signature: tuple
    index: HybridIndex | None
    docs: dict[str, Document] = field(default_factory=dict)  # rag doc_id -> HR Document


_cache: dict[int, PolicyIndex] = {}
_lock = asyncio.Lock()


def _read_text(v: DocumentVersion) -> str:
    from app.hrms.api.documents import storage_dir
    path = storage_dir() / v.storage_key
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    text = raw.decode("utf-8", errors="ignore").replace("\r\n", "\n")  # CRLF on Windows checkouts and uploads
    return re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)  # drop YAML front matter


def _chunks(doc: Document, text: str) -> list[RagDoc]:
    """One chunk per ## section (long sections split at ~1200 characters)."""
    ref = doc.source_ref or f"DOC-{doc.id}"
    parts = re.split(r"(?m)^(?=## )", text)
    out: list[RagDoc] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        heading = part.splitlines()[0].lstrip("# ").strip()
        if not part.startswith("## "):
            # the preamble: title plus the sample-data notice. Alone it reads as an empty placeholder and crowds out
            # the real sections in retrieval, so keep it only when it carries text of its own.
            body = [ln for ln in part.splitlines()[1:] if ln.strip() and not ln.lstrip().startswith(">")]
            if not body:
                continue
        part = f"{doc.title}\n{part}" if part.startswith("## ") else part  # section chunks match questions about the policy by name
        while part:
            piece, part = part[:1200], part[1200:]
            # unique id per chunk (search keeps one hit per doc_id); source names the document for citations and access
            out.append(RagDoc(doc_id=f"{ref}-C{len(out) + 1}", source=ref, title=f"{doc.title} — {heading}"[:200], text=piece, data_status="MOCK_SYNTHETIC"
                              if doc.is_sample else "INTERNAL", collection="policy", access=doc.access_level, section=heading))
    return out


async def policy_index(db: Session, org_id: int) -> PolicyIndex:
    docs = db.scalars(select(Document).where(Document.organization_id == org_id, Document.is_policy.is_(True))).all()
    sig = tuple(sorted((d.id, d.current_version, d.access_level) for d in docs))
    cached = _cache.get(org_id)
    if cached and cached.signature == sig:
        return cached
    async with _lock:
        rag: list[RagDoc] = []
        by_ref: dict[str, Document] = {}
        for d in docs:
            v = next((v for v in d.versions if v.version == d.current_version), None)
            if v is None or not v.content_type.startswith("text/"):
                continue
            chunks = _chunks(d, _read_text(v))
            if chunks:
                rag += chunks
                by_ref[chunks[0].source] = d
        index = None
        if rag:
            index = HybridIndex(LocalLSAEmbedder())
            await index.build(rag)
        _cache[org_id] = PolicyIndex(sig, index, by_ref)
        return _cache[org_id]


# ------------------------------------------------------------------ scoped data for NeuroRoute
class HRDataServices:
    """NeuroRoute's data interface for one signed-in person.

    retrieve(): policy sections this person may read, plus any extra context passages the HR feature supplies
    (for example the interview feedback an HR user is allowed to see).
    sql(): a short card of the asker's *own* records (leave balances, upcoming holidays), never anyone else's."""

    def __init__(self, db: Session, p: Principal, policies: PolicyIndex | None, extra: list[RetrievedChunk] | None = None,
                 own_records: bool = True) -> None:
        self.db, self.p, self.policies, self.extra, self.own_records = db, p, policies, extra or [], own_records
        self.withheld = 0
        self.record_lines: list[str] = []  # own-record facts handed to the engine, shown to the asker as-is
        self.hits: list[RetrievedChunk] = []  # what retrieval returned, for citation excerpts

    def _readable(self, d: RagDoc) -> bool:
        from app.hrms.api.documents import can_read_doc
        hr = self.policies.docs.get(d.source or d.doc_id) if self.policies else None
        return bool(hr and can_read_doc(self.p, hr))

    async def retrieve(self, question: str, top_k: int) -> list[RetrievedChunk]:
        hits: list[RetrievedChunk] = list(self.extra)
        if self.policies and self.policies.index is not None:
            withheld: list[RagDoc] = []
            hits += await self.policies.index.search(question, top_k=top_k, allowed=self._readable, withheld=withheld)
            self.withheld = len(withheld)
        self.hits = hits[: max(top_k, len(self.extra))]
        return self.hits

    async def sql(self, question: str) -> SqlResult:
        if not self.own_records or self.p.employee_id is None:
            return SqlResult(ok=False, error="no record lookup for this request")
        emp = self.db.get(Employee, self.p.employee_id)
        if emp is None:
            return SqlResult(ok=False, error="no employee record")
        lines = own_record_lines(self.db, self.p, emp, question)
        self.record_lines = lines
        if not lines:
            return SqlResult(ok=False, error="no matching record lookup")
        return SqlResult(ok=True, answer_text="Your records: " + "; ".join(lines), context_only=True,
                         record_ids=[emp.employee_code], data_statuses={emp.employee_code: "MOCK_SYNTHETIC" if emp.is_sample else "INTERNAL"},
                         template="hr_own_records")

    async def run_tool(self, tool: str, question: str, context: dict[str, Any]) -> ToolResult:
        return await NullDataServices().run_tool(tool, question, context)

    def notes(self) -> list[str]:
        return [f"{self.withheld} matching policy section(s) are restricted for your role and were not used"] if self.withheld else []


# ------------------------------------------------------------------ the asker's own records
_PERSONAL = r"\b(my|me|mine|i|i'm|i've|am i|do i|have i)\b"


def own_record_lines(db: Session, p: Principal, emp: Employee, question: str) -> list[str]:
    """Short factual lines from the asker's *own* records that a question is about. Values are quoted from the
    records (payroll from released payslips), never calculated by a model."""
    from app.hrms.models import (Attendance, Course, Enrollment, LeaveType, PayrollRun, Payslip, PerformanceCycle,
                                 PerformanceGoal, PerformanceReview)
    q = question.lower()
    personal = re.search(_PERSONAL, q) or re.search(r"\b(left|remaining|balance)\b", q)
    lines: list[str] = []
    t = today()
    if personal and re.search(r"leave|balance|day off|days off|vacation|sick|casual|earned|time off|holidays? left", q):
        org = db.get(Organization, p.org_id)
        fy = domain.fiscal_year(t, org.fiscal_year_start_month)
        for b in domain.balances_for(db, emp, fy):
            if float(b["available"]) or float(b["pending"]) or re.search(re.escape(b["name"].split()[0].lower()), q):
                lines.append(f"{b['name']}: {b['available']} days available ({b['pending']} pending approval)")
    if re.search(r"holiday|long weekend", q) and re.search(r"\b(next|upcoming|when|list|this year|coming)\b", q):
        hs = db.scalars(select(Holiday).where(Holiday.organization_id == p.org_id, Holiday.date >= t)
                        .order_by(Holiday.date).limit(5)).all()
        lines += [f"Holiday: {h.name} on {h.date:%a %d %b %Y}{' (optional)' if h.is_optional else ''}" for h in hs]
    if personal and re.search(r"salary|payslip|pay slip|net pay|take.?home|in.?hand|gross|deduction|\bpaid\b|\bpay\b|\btds\b|\bpf\b", q) \
            and p.can("payslip.self"):
        rows = db.execute(select(Payslip, PayrollRun).join(PayrollRun, PayrollRun.id == Payslip.run_id).where(
            Payslip.employee_id == emp.id, PayrollRun.status == "locked")
            .order_by(PayrollRun.year.desc(), PayrollRun.month.desc()).limit(2)).all()
        if rows:
            s_, r_ = rows[0]
            month = f"{['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][r_.month]} {r_.year}"
            if (r_.year, r_.month) != (t.year, t.month):
                lines.append(f"Payslip: {month} is your latest released payslip; this month's payroll isn't released yet")
            ded = ", ".join(f"{l['name']} {float(l['amount']):,.0f}" for l in (s_.lines or []) if l.get("kind") == "deduction")
            lines.append(f"Payslip {month}: gross pay INR {float(s_.gross):,.0f}, deductions INR {float(s_.total_deductions):,.0f}"
                         f"{f' ({ded})' if ded else ''}, net pay INR {float(s_.net_pay):,.0f}, {s_.payable_days} payable days")
        else:
            lines.append("Payslip: no payslip has been released for you yet")
    if re.search(r"apprais|performance review|review cycle|self.?review|self.?assessment|\bappraisal\b|increment|rating", q):
        cycles = db.scalars(select(PerformanceCycle).where(PerformanceCycle.organization_id == p.org_id,
                                                           PerformanceCycle.status != "closed").order_by(PerformanceCycle.start_date)).all()
        for c in cycles:
            r = db.scalar(select(PerformanceReview).where(PerformanceReview.cycle_id == c.id, PerformanceReview.employee_id == emp.id))
            due = []
            if c.self_review_due:
                due.append(f"self-review due {c.self_review_due:%d %b %Y}")
            if c.manager_review_due:
                due.append(f"manager review due {c.manager_review_due:%d %b %Y}")
            lines.append(f"Appraisal cycle {c.name} ({c.start_date:%d %b %Y} to {c.end_date:%d %b %Y}): stage {c.status.replace('_', ' ')}"
                         f"{'; ' + ', '.join(due) if due else ''}{f'; your review is {r.status.replace(chr(95), chr(32))}' if r else ''}")
        if not cycles:
            nxt = db.scalars(select(PerformanceCycle).where(PerformanceCycle.organization_id == p.org_id)
                             .order_by(PerformanceCycle.end_date.desc()).limit(1)).first()
            lines.append("Appraisal: no review cycle is open right now" + (f"; the last one was {nxt.name}" if nxt else ""))
        if emp.status == "probation" and emp.probation_end_date:
            lines.append(f"Probation: ends {emp.probation_end_date:%d %b %Y}; your confirmation review happens then")
    if personal and re.search(r"\bgoals?\b|objective|\bkpi", q):
        gs = db.scalars(select(PerformanceGoal).where(PerformanceGoal.employee_id == emp.id).order_by(PerformanceGoal.id.desc()).limit(6)).all()
        lines += [f"Goal: {g.title} ({g.status.replace('_', ' ')}, weight {g.weight}%"
                  f"{f', {g.current_value}/{g.target_value} {g.unit or chr(32)}'.rstrip() if g.target_value else ''})" for g in gs] or ["Goals: none recorded"]
    if personal and re.search(r"attendance|late|present|absent|check.?in|overtime", q):
        start = t.replace(day=1)
        recs = db.scalars(select(Attendance).where(Attendance.employee_id == emp.id, Attendance.date >= start)).all()
        if recs:
            lines.append(f"Attendance this month: {sum(r.status in ('present', 'late', 'half_day') for r in recs)} days present, "
                         f"{sum(r.status == 'absent' for r in recs)} absent, {sum(1 for r in recs if r.late_minutes)} late arrivals, "
                         f"{sum(r.overtime_minutes for r in recs) // 60} h overtime")
    if personal and re.search(r"manager|report(ing)? to|my boss|supervisor", q) and emp.manager_id:
        m = db.get(Employee, emp.manager_id)
        lines.append(f"Reporting manager: {m.first_name} {m.last_name}")
    if personal and re.search(r"training|course|mandatory|learning", q):
        rows = db.execute(select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id)
                          .where(Enrollment.employee_id == emp.id, Enrollment.status != "completed")).all()
        lines += [f"Course: {c.title} ({e.progress_pct}% done{f', due {e.due_date:%d %b %Y}' if e.due_date else ''}"
                  f"{', mandatory' if c.is_mandatory else ''})" for e, c in rows] or ["Courses: nothing in progress"]
    return lines


# ------------------------------------------------------------------ running a request
ROLE_PLAIN = {"t1": "Small model", "t2": "Medium model", "t3": "Large model", "code": "Code model"}


@dataclass
class AIResult:
    feature: str
    request_id: str
    status: str
    answer: str | None
    confidence: float | None
    simulated: bool
    provider_mode: str
    citations: list[dict[str, Any]]
    notes: list[str]
    log_id: int
    final_role: str | None = None
    escalations: int = 0
    latency_ms: float | None = None
    cost_usd: float | None = None

    def route(self, console: bool) -> dict[str, Any]:
        """How NeuroRoute handled this request, in plain words. Cost and the replay link only for console users."""
        out: dict[str, Any] = {"model": ROLE_PLAIN.get(self.final_role or "", None), "escalated": self.escalations > 0,
                               "latency_ms": self.latency_ms}
        if console:
            out.update(cost_usd=self.cost_usd, log_id=self.log_id)
        return out

    def public(self) -> dict[str, Any]:
        """What the HR app shows: no models, costs or routing (those live in the AI Intelligence console)."""
        level = None if self.confidence is None else "high" if self.confidence >= 0.75 else "medium" if self.confidence >= 0.5 else "low"
        return {"feature": self.feature, "request_id": self.request_id, "status": self.status, "answer": self.answer,
                "confidence_level": level, "citations": self.citations, "notes": self.notes, "advisory": ADVISORY,
                "simulated": self.simulated,
                "simulated_note": "Demo mode: answers come from simulated AI models, not a live model." if self.simulated else None}


def _redacted(resp: QueryResponse, feature: str) -> QueryResponse:
    copy = resp.model_copy(deep=True)
    copy.query = f"[HR · {feature}] question kept in the organisation's HR data"
    copy.answer = "(withheld: open this request from AI Intelligence in the HR system)"
    for c in copy.model_calls:
        for k in ("prompt", "output", "messages", "text", "response"):
            if k in c:
                c[k] = "(withheld)"
    return copy


async def run(app_state: Any, db: Session, p: Principal, feature: str, question: str, data: HRDataServices,
              context: dict[str, Any] | None = None, budget: dict[str, Any] | None = None,
              mode: str = "adaptive", voice: bool = False, attachments: list[Any] | None = None) -> AIResult:
    orchestrator = app_state.orchestrator
    cues = HR_CUES
    if data.extra:  # the feature supplies the facts: always route through retrieval so the model works from them
        cues = {**HR_CUES, "default_enterprise": ["(HR feature facts)"],
                "rag": HR_CUES["rag"] + [r"summar", r"briefing", r"suggest", r"candidate", r"performance", r"document"]}
    req = QueryRequest(query=question, mode=mode, budget=budget, input_modality="voice" if voice else "text",
                       attachments=attachments or [])
    # retrieve_with_sql=False: here "SQL" is the asker's own-records card, complete by construction, so searching
    # policies alongside it (and the medium-model floor that comes with it) only slows a simple lookup down
    resp: QueryResponse = await orchestrator.run(req, data=data, cues=cues, retrieve_with_sql=False,
                                                 context={"system": "spectov_hr", "feature": feature, **(context or {})})
    readable = {d.source_ref or f"DOC-{d.id}": d for d in (data.policies.docs.values() if data.policies else [])}
    best: dict[str, RetrievedChunk] = {}
    for h in data.hits:
        if h.document_id not in best or h.score > best[h.document_id].score:
            best[h.document_id] = h
    top = max((h.score for h in best.values()), default=0.0)
    cites, seen = [], set()
    for c in resp.citations:
        if c.source_id in seen or len(cites) >= 3:
            continue
        seen.add(c.source_id)
        hit = best.get(c.source_id)
        if hit is not None and top > 0 and hit.score < 0.6 * top and c.source_id not in {x.document_id for x in data.extra}:
            continue  # weakly related section: retrieved, but not what the answer rests on
        excerpt = re.sub(r"\s+", " ", re.sub(r"^(#+ |> ).*$", "", hit.text, flags=re.M)).strip()[:320] if hit else None
        d = readable.get(c.source_id)
        if d is not None:
            from app.hrms.api.documents import can_read_doc
            if not can_read_doc(p, d):
                continue
            cites.append({"source_id": c.source_id, "title": d.title, "document_id": d.id, "kind": "policy",
                          "section": hit.title.split(" — ", 1)[-1] if hit and hit.title else None, "excerpt": excerpt})
        elif c.source_id in {x.document_id for x in data.extra}:
            cites.append({"source_id": c.source_id, "title": hit.title if hit else c.title, "kind": "record", "excerpt": excerpt})
    notes = data.notes() + [n for n in resp.notes if n.lower().startswith(("access", "no "))]
    try:
        app_state.store.save_trace(_redacted(resp, feature))
    except Exception:  # noqa: BLE001 - the engine's trace store is best effort; the HR log below is the record
        pass
    models = sorted({c.get("role") or "" for c in resp.model_calls if c.get("ok")} - {""})
    log = AIRequestLog(organization_id=p.org_id, user_id=p.user_id, feature=feature, request_id=resp.request_id[:36],
                       question=question[:4000], status=resp.status, confidence=resp.confidence,
                       cost_usd=resp.usage.cost_usd, latency_ms=resp.usage.latency_ms,
                       models=", ".join(models)[:120] or None, escalations=resp.usage.escalations,
                       provider_mode=resp.provider_mode, answer=resp.answer,
                       trace=resp.model_dump(mode="json"))
    db.add(log)
    db.commit()
    shown = re.sub(r"\s*\[SQL [^\]]*\]", "", resp.answer or "")  # engine source tags; the records card shows the source
    return AIResult(feature, resp.request_id, resp.status, shown, resp.confidence, resp.simulated,
                    resp.provider_mode, cites, notes, log.id, final_role=(resp.routing or {}).get("final_role"),
                    escalations=resp.usage.escalations, latency_ms=resp.usage.latency_ms, cost_usd=resp.usage.cost_usd)


def local_log(db: Session, p: Principal, feature: str, question: str, answer: str) -> None:
    """Log an AI-assisted feature that ran locally (no model call), so the console sees all AI usage."""
    db.add(AIRequestLog(organization_id=p.org_id, user_id=p.user_id, feature=feature, request_id=None,
                        question=question[:4000], status="ok", confidence=None, provider_mode="local",
                        models="local ranking", answer=answer[:4000]))
    db.commit()
