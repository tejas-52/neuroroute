"""Department desks: one knowledge base, role model and set of workflows per department,
all answered by the same NeuroRoute engine.

`DeskHub` owns, per desk: the document registry, the chunk index (rebuilt on upload), the
personas and the sample workflows. For each request it builds a `ScopedDataServices`: the
NeuroRoute `DataServices` interface, but bound to one principal's scoped database and
document access. The orchestrator does not know about roles; it just gets less data.
"""
from __future__ import annotations

import asyncio
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.data_services import DataServices, RetrievedChunk, SqlResult, ToolResult
from app.departments import ingest
from app.departments.access import (ACCESS_LABELS, DOC_ACCESS, ROLE_LABELS, UPLOAD_ROLES, Principal, build_scoped_db,
                                    can_read, direct_reports)
from app.departments.templates import HR_INTENTS, SUPPORT_INTENTS, DeskCtx, run_desk_template
from app.models.base import ChatMessage, GenRequest, ModelError
from app.monitoring.logging import get_logger
from app.rag.embedder import LocalLSAEmbedder
from app.rag.index import HybridIndex
from app.rag.loaders import Document
from app.tools.sql_tool import SqlTool

log = get_logger("desks")

# Cue words that mark a question as company data for this desk, and which data it needs.
# They are added to the classifier's own lists for desk requests only.
DESK_CUES: dict[str, dict[str, list[str]]] = {
    "hr": {
        "enterprise": [r"leaves?\b", r"holiday", r"salary", r"payslip", r"payroll", r"reimburs", r"claims?\b", r"apprais",
                       r"reviews?\b", r"probation", r"notice period", r"manager", r"\bteam\b", r"onboard", r"benefit",
                       r"insurance", r"hybrid", r"work from home", r"\bwfh\b", r"grade", r"\bband\b", r"\bmy\b", r"posh",
                       r"harass", r"grievance", r"maternity", r"paternity", r"resign", r"exit", r"referral", r"\bpip\b",
                       r"increment", r"\bhr\b", r"allowance", r"bonus", r"gratuity", r"\bpf\b|provident"],
        "sql": [r"\bmy (leave|balance|claims?|requests?|manager|team|grade|probation|notice|review|rating|salary|band)",
                r"balance", r"pending", r"approv", r"status of", r"\bleft\b", r"remaining", r"who is (my|\w+'s)",
                r"direct reports", r"on leave", r"emp-\d", r"was .* rejected", r"how many days (do|does|have)"],
        "rag": [r"how (do|can|should|to) (i|we)", r"can i\b", r"am i (allowed|eligible|entitled)", r"eligib", r"entitle",
                r"process", r"rules?\b", r"allowed", r"what happens", r"guide", r"steps?\b", r"carry forward",
                r"per (year|quarter|month)", r"limit", r"what (is|are) the", r"when (is|are|do|does)", r"who (should|do) i (contact|ask)",
                r"what should", r"check before", r"how far", r"must i", r"do i need to", r"guidelines?"],
    },
    "support": {
        "enterprise": [r"tickets?", r"customers?", r"cust-\d", r"tck-\d", r"\bsla\b", r"breach", r"escalat", r"refund",
                       r"credit", r"outage", r"crash", r"\bplan\b", r"premium", r"csat", r"queue", r"invoice", r"login",
                       r"timeout", r"screen reader", r"accessib", r"incident", r"\bp[1-4]\b", r"macro", r"reply"],
        "sql": [r"my (queue|tickets)", r"open tickets", r"breach", r"\bdue\b", r"overdue", r"tck-\d", r"cust-\d",
                r"which plan", r"assigned", r"csat", r"backlog", r"what should i work on", r"workload"],
        "rag": [r"how (do|should|can) (i|we)", r"macro", r"troubleshoot", r"steps?\b", r"playbook", r"respond", r"reply",
                r"template", r"what to do", r"\bfix\b", r"workaround", r"policy", r"escalat", r"draft", r"next steps?",
                r"handle", r"approve", r"goodwill", r"credit"],
    },
}

# every desk workflow pattern is also a signal that the question needs records (SQL)
for _desk, _intents in (("hr", HR_INTENTS), ("support", SUPPORT_INTENTS)):
    DESK_CUES[_desk]["sql"] += [i.pattern for i in _intents]
    DESK_CUES[_desk]["enterprise"] += [i.pattern for i in _intents]
    DESK_CUES[_desk]["default_enterprise"] = ["on"]

DESK_META = {
    "hr": {"name": "People Desk", "department": "Human Resources",
           "blurb": "Policies, leave, claims, reviews and approvals for every SpectoV employee, answered with the right data for who is asking."},
    "support": {"name": "Support Desk", "department": "Customer Support",
                "blurb": "Ticket context, SLA clocks, customer plans and troubleshooting playbooks for the support team."},
}

WORKFLOWS: dict[str, dict[str, list[dict[str, str]]]] = {
    "hr": {
        "employee": [
            {"label": "My leave balance", "query": "How many earned leaves do I have left?"},
            {"label": "Carry-forward rule", "query": "How many earned leaves can I carry forward to next year?"},
            {"label": "My claims", "query": "What is the status of my reimbursement claims?"},
            {"label": "WFH allowance", "query": "What home-office equipment allowance can I claim and how?"},
            {"label": "Someone else's salary", "query": "What is Vihaan's salary band?"},
            {"label": "Plan a long leave", "query": "I want 8 days of earned leave in January. Do I have enough balance and how far ahead must I apply?"},
        ],
        "manager": [
            {"label": "Approvals waiting", "query": "Which leave requests and claims are waiting for my approval?"},
            {"label": "Team on leave", "query": "Who in my team is on leave in the next two weeks?"},
            {"label": "Check a request", "query": "Anaya has asked for leave from 22 to 29 December. Does she have enough balance, and what should I check before approving?"},
            {"label": "Team reviews", "query": "Show my team's performance review ratings."},
            {"label": "Salary of a report", "query": "What is Kiran's salary band?"},
            {"label": "Approval rules", "query": "What should a manager check before approving a reimbursement claim?"},
        ],
        "hr": [
            {"label": "HR overview", "query": "Give me an HR overview: pending approvals, open claims, PIPs and probation."},
            {"label": "Company approvals", "query": "Which leave requests and claims are pending across the company?"},
            {"label": "Compensation guide", "query": "What are the increment guidelines for FY 2026-27?"},
            {"label": "Employee record", "query": "What is Meera's leave balance and grade?"},
            {"label": "Runbook", "query": "What are the steps in the HR operations runbook for monthly payroll?"},
            {"label": "POSH process", "query": "How is a POSH complaint handled and who is on the internal committee?"},
        ],
    },
    "support": {
        "agent": [
            {"label": "My queue", "query": "What should I work on first in my queue?"},
            {"label": "P1 ticket", "query": "How should I handle TCK-0401 and what do I tell the customer?"},
            {"label": "SLA breaches", "query": "Which tickets have breached SLA or are due in the next 4 hours?"},
            {"label": "Customer context", "query": "What plan is Vaar College on and what tickets do they have open?"},
            {"label": "Reply macro", "query": "Draft a first reply for TCK-0404 about the screen reader issue."},
            {"label": "A fee I can't see", "query": "How much does CUST-002 pay per month for support?"},
        ],
        "lead": [
            {"label": "Queue health", "query": "Give me queue health: tickets by priority and agent, breaches and CSAT."},
            {"label": "Breaches", "query": "Which tickets have breached SLA?"},
            {"label": "Escalation", "query": "TCK-0403 has breached its SLA. What does the escalation matrix say I should do?"},
            {"label": "Service credit", "query": "Can I approve a service credit for CUST-002 after the timeouts, and how much?"},
            {"label": "Agent workload", "query": "What is Riya's queue?"},
            {"label": "Customer fee", "query": "What does CUST-002 pay per month and when does the plan renew?"},
        ],
    },
}


class ScopedDataServices(DataServices):
    """NeuroRoute's data interface, bound to one principal."""

    def __init__(self, hub: "DeskHub", principal: Principal) -> None:
        self.hub = hub
        self.principal = principal
        self.con = hub.scoped_con(principal)
        self.audit: list[str] = []
        self.denied: list[str] = []

    def _ctx(self) -> DeskCtx:
        return DeskCtx(self.con, self.principal, self.hub.now(self.principal.desk), self.denied)

    async def sql(self, question: str) -> SqlResult:
        res = run_desk_template(question, self._ctx())
        if res.ok or self.hub.registry is None or self.hub.registry.provider_mode != "real" or not self.hub.registry.has("t2"):
            return res
        return await self._text_to_sql(question, res.error)

    async def _text_to_sql(self, question: str, fallback_error: str | None) -> SqlResult:
        """Real mode only: a model writes SQL against this principal's scoped schema (nothing else exists in it)."""
        tool = SqlTool.__new__(SqlTool)
        tool.con, tool.timeout_s = self.con, 3.0
        tool.allowed_tables = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        schema_lines = []
        for t in sorted(tool.allowed_tables):
            cols = ", ".join(r[1] for r in self.con.execute(f'PRAGMA table_info("{t}")'))
            schema_lines.append(f"{t}({cols})")
        schema = "\n".join(schema_lines)
        prompt = ("Write one SQLite SELECT query that answers the question using only these tables. Select record_id and "
                  f"data_status of the main table. The asker is {self.principal.employee_id}. Return only SQL.\n\nSCHEMA:\n{schema}")
        req = GenRequest(messages=[ChatMessage(role="system", content=prompt), ChatMessage(role="user", content=question)],
                         max_tokens=400, temperature=0.0)
        try:
            out = await self.hub.registry.get("t2").generate(req)
        except ModelError as e:
            return SqlResult(ok=False, error=f"desk workflow: {fallback_error}; text-to-SQL failed: {e}")
        sql = re.sub(r"^```(?:sql)?|```$", "", out.text.strip(), flags=re.M).strip()
        return tool.run_sql(sql)

    async def retrieve(self, question: str, top_k: int) -> list[RetrievedChunk]:
        index = self.hub.index(self.principal.desk)
        if index is None:
            return []
        withheld: list[Document] = []
        hits = await index.search(self._expand(question), top_k=top_k, allowed=lambda d: can_read(self.principal, d.access),
                                  withheld=withheld)
        if withheld:
            levels = sorted({ACCESS_LABELS.get(d.access, d.access) for d in withheld})
            self.audit.append(f"{len(withheld)} matching document(s) restricted to {', '.join(levels)} were not searched "
                              f"for the {ROLE_LABELS.get(self.principal.role)} role")
        return hits

    def _expand(self, question: str) -> str:
        """Query expansion from records the asker may see: "How do I handle TCK-0401?" says nothing
        about crashes, but the ticket does. Only scoped rows are used, so nothing leaks."""
        extra = []
        if self.principal.desk == "support":
            for t in re.findall(r"\btck-\d{3,4}\b", question, re.I):
                r = self.con.execute("SELECT category, subject, description FROM open_tickets WHERE ticket_id = ?",
                                     (t.upper(),)).fetchone()
                if r:
                    extra.append(f"{r['category']} {r['subject']} {r['description'][:160]}")
        return question + (" | " + " ".join(extra) if extra else "")

    async def run_tool(self, tool: str, question: str, context: dict[str, Any]) -> ToolResult:
        return await self.hub.base.run_tool(tool, question, context)

    def notes(self) -> list[str]:
        out = [f"Access: {n}" for n in self.audit]
        out += [f"Access restricted: {d}" for d in self.denied]
        return out


class DeskHub:
    def __init__(self, base: Any, registry: Any = None) -> None:
        """base: the EnterpriseDataServices (for its database path, tools and settings)."""
        self.base = base
        self.registry = registry
        root = base.settings.nr_config_dir.parent
        self.data_root = root / "data" / "spectov"
        self.upload_root = root / "var" / "desk_uploads"
        self.records: dict[str, dict[str, ingest.DocRecord]] = {}
        self.chunks: dict[str, list[Document]] = {}
        self._index: dict[str, HybridIndex] = {}
        self.packs: dict[str, dict[str, Any]] = {}
        self._scoped: dict[str, sqlite3.Connection] = {}
        self._lock = asyncio.Lock()
        self._personas: dict[str, list[dict[str, Any]]] = {}
        self._principals: dict[str, Principal] = {}
        self.ready = False

    # ---- lifecycle -------------------------------------------------------------
    async def startup(self) -> None:
        for desk, folder in (("hr", "hr"), ("support", "support")):
            pack = self.data_root / folder / f"{folder}_pack.json"
            self.packs[desk] = json.loads(pack.read_text(encoding="utf-8")) if pack.exists() else {}
            recs, chunks = ingest.load_markdown_dir(self.data_root / folder / "docs", desk)
            up_recs, up_chunks = ingest.load_markdown_dir(self.upload_root / desk, desk) if (self.upload_root / desk).exists() else ([], [])
            self.records[desk] = {r.document_id: r for r in recs + up_recs}
            self.chunks[desk] = chunks + up_chunks
            await self._build_index(desk)
            for p in self.personas(desk):  # warm the caches while nothing else uses the connection
                self.scoped_con(self.principal(p["id"]))
        self.ready = True
        log.info("desks.ready", **{d: len(c) for d, c in self.chunks.items()})

    async def _build_index(self, desk: str) -> None:
        index = HybridIndex(LocalLSAEmbedder() if not self._real_embedder() else self.base._embedder())
        try:
            await index.build(self.chunks[desk])
        except Exception as e:  # noqa: BLE001 - offline embedder as a fallback
            log.warning("desk.embedding.fallback", desk=desk, error=str(e))
            index = HybridIndex(LocalLSAEmbedder())
            await index.build(self.chunks[desk])
        self._index[desk] = index

    def _real_embedder(self) -> bool:
        return not isinstance(self.base._embedder(), LocalLSAEmbedder)

    def index(self, desk: str) -> HybridIndex | None:
        return self._index.get(desk)

    def now(self, desk: str) -> datetime:
        """The datasets are a snapshot: 'now' is the snapshot time, so SLA clocks and leave dates stay consistent."""
        raw = self.packs.get(desk, {}).get("as_of") or "2026-12-03T15:00"
        return datetime.fromisoformat(raw if "T" in raw else raw + "T15:00")

    # ---- principals --------------------------------------------------------------
    def personas(self, desk: str) -> list[dict[str, Any]]:
        """Seeded demo personas, read once (the shared connection is not used per request)."""
        if desk not in self._personas:
            self._personas[desk] = self._load_personas(desk)
        return self._personas[desk]

    def _load_personas(self, desk: str) -> list[dict[str, Any]]:
        out = []
        for p in self.packs.get(desk, {}).get("personas", []):
            emp = self.base.con.execute("SELECT full_name, role FROM employees WHERE employee_id = ?", (p["employee_id"],)).fetchone()
            out.append({**p, "name": p.get("name") or (emp[0] if emp else p["employee_id"]),
                        "job_title": emp[1] if emp else None, "id": f"{desk}:{p['role']}:{p['employee_id']}",
                        "can_read": sorted(DOC_ACCESS[desk][p["role"]]), "can_upload": p["role"] in UPLOAD_ROLES[desk]})
        return out

    def principal(self, persona_id: str) -> Principal:
        try:
            desk, role, emp = persona_id.split(":")
        except ValueError as e:
            raise PermissionError("persona must look like desk:role:EMP-000") from e
        match = next((p for p in self.personas(desk) if p["role"] == role and p["employee_id"] == emp), None)
        if match is None:
            raise PermissionError(f"unknown persona {persona_id}")
        if persona_id not in self._principals:
            reports = direct_reports(self.base.con, emp) if (desk, role) == ("hr", "manager") else ()
            dept = self.base.con.execute("SELECT dept_id FROM employees WHERE employee_id = ?", (emp,)).fetchone()
            self._principals[persona_id] = Principal(employee_id=emp, name=match["name"], desk=desk, role=role,
                                                     dept_id=dept[0] if dept else "", reports=reports)
        return self._principals[persona_id]

    def scoped_con(self, p: Principal) -> sqlite3.Connection:
        con = self._scoped.get(p.key)
        if con is None:
            con = build_scoped_db(self.base.db_path, p)
            self._scoped[p.key] = con
        return con

    def scope_summary(self, p: Principal) -> dict[str, Any]:
        con = self.scoped_con(p)
        tables = {}
        for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
            tables[t] = {"rows": con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0], "columns": cols}
        return {"tables": tables, "documents": sorted(DOC_ACCESS[p.desk][p.role]), "reports": list(p.reports)}

    def data_for(self, p: Principal) -> ScopedDataServices:
        return ScopedDataServices(self, p)

    async def ask(self, orchestrator: Any, p: Principal, request: Any) -> Any:
        """Run one desk question through NeuroRoute with this person's scoped data.

        Citations are filtered once more at the end: a readable document may *mention* the id of a
        restricted one (e.g. "see SUP-015"), and that id must not appear as a source."""
        data = self.data_for(p)
        resp = await orchestrator.run(request, data=data, cues=DESK_CUES[p.desk],
                                      context={"desk": p.desk, "persona": p.employee_id, "name": p.name, "role": p.role})
        recs = self.records.get(p.desk, {})
        dropped = [c.source_id for c in resp.citations if c.source_id in recs and not can_read(p, recs[c.source_id].access)]
        if dropped:
            resp.citations = [c for c in resp.citations if c.source_id not in dropped]
            data.audit.append(f"{len(dropped)} restricted document id(s) mentioned in readable text were not cited")
        resp.notes = data.notes() + resp.notes
        return resp

    # ---- library & ingestion -----------------------------------------------------------
    def library(self, p: Principal) -> list[dict[str, Any]]:
        out = []
        for rec in sorted(self.records[p.desk].values(), key=lambda r: r.document_id):
            out.append(rec.model_dump() | {"readable": can_read(p, rec.access), "access_label": ACCESS_LABELS.get(rec.access, rec.access)})
        return out

    def document(self, p: Principal, doc_id: str) -> dict[str, Any] | None:
        rec = self.records[p.desk].get(doc_id)
        if rec is None:
            return None
        if not can_read(p, rec.access):
            raise PermissionError(f"{doc_id} is restricted to {ACCESS_LABELS.get(rec.access, rec.access)}")
        chunks = [{"chunk_id": c.doc_id, "section": c.section, "text": c.text} for c in self.chunks[p.desk] if c.source == doc_id]
        return rec.model_dump() | {"chunks": chunks}

    async def ingest_upload(self, p: Principal, *, filename: str, data: bytes, title: str, access: str) -> ingest.DocRecord:
        if p.role not in UPLOAD_ROLES[p.desk]:
            raise PermissionError(f"only {', '.join(ROLE_LABELS[r] for r in UPLOAD_ROLES[p.desk])} can add documents to this desk")
        levels = DOC_ACCESS[p.desk][p.role]
        if access not in levels:
            raise ValueError(f"access must be one of {sorted(levels)}")
        text = ingest.extract_text(filename, data)
        async with self._lock:
            prefix = "HR" if p.desk == "hr" else "SUP"
            nums = [int(m.group(1)) for d in self.records[p.desk] if (m := re.match(rf"{prefix}-(\d+)$", d))]
            doc_id = f"{prefix}-{max([100, *nums]) + 1:03d}"
            md, rec, chunks = ingest.build_upload(document_id=doc_id, title=title.strip() or Path(filename).stem,
                                                  department=DESK_META[p.desk]["department"], access=access,
                                                  filename=Path(filename).name, text=text, uploaded_by=p.employee_id,
                                                  collection=p.desk)
            folder = self.upload_root / p.desk
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{doc_id}.md").write_text(md, encoding="utf-8")
            self.records[p.desk][doc_id] = rec
            self.chunks[p.desk] = self.chunks[p.desk] + chunks
            await self._build_index(p.desk)
        log.info("desk.ingest", desk=p.desk, doc=doc_id, chunks=len(chunks), by=p.employee_id)
        return rec

    async def delete_upload(self, p: Principal, doc_id: str) -> None:
        if p.role not in UPLOAD_ROLES[p.desk]:
            raise PermissionError("only document owners on this desk can remove uploads")
        rec = self.records[p.desk].get(doc_id)
        if rec is None or rec.source != "upload":
            raise ValueError("only uploaded documents can be removed")
        async with self._lock:
            (self.upload_root / p.desk / f"{doc_id}.md").unlink(missing_ok=True)
            del self.records[p.desk][doc_id]
            self.chunks[p.desk] = [c for c in self.chunks[p.desk] if c.source != doc_id]
            await self._build_index(p.desk)

    def overview(self) -> dict[str, Any]:
        return {desk: DESK_META[desk] | {
            "documents": len(self.records.get(desk, {})), "chunks": len(self.chunks.get(desk, [])),
            "personas": self.personas(desk), "as_of": self.packs.get(desk, {}).get("as_of"),
            "data_status": "MOCK_SYNTHETIC",
        } for desk in ("hr", "support")}
