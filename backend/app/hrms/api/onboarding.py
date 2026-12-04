"""Onboarding and offboarding: checklists, tasks, equipment, resignations, exit interviews, clearance, settlement."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import (apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404, notify, scoped, today,
                             user_for_employee, users_with_role)
from app.hrms.db import get_db, utcnow
from app.hrms.models import (ApprovalAction, AssetAllocation, ChecklistTask, ChecklistTemplate, Employee, EmploymentHistory,
                             ExitRequest, User)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])


def _progress(tasks: list[ChecklistTask]) -> dict[str, Any]:
    done = sum(1 for t in tasks if t.status in ("done", "skipped"))
    overdue = sum(1 for t in tasks if t.status == "pending" and t.due_date and t.due_date < today())
    return {"total": len(tasks), "done": done, "overdue": overdue, "pct": round(100 * done / len(tasks)) if tasks else 0}


@router.get("/overview")
def overview(kind: Literal["onboarding", "offboarding"] = "onboarding", include_completed: bool = False,
             p: Principal = Depends(require("onboarding.read")), db: Session = Depends(get_db)) -> list[dict]:
    tasks = db.scalars(scoped(ChecklistTask, p).where(ChecklistTask.kind == kind)).all()
    by: dict[int, list[ChecklistTask]] = {}
    for t in tasks:
        by.setdefault(t.employee_id, []).append(t)
    people = employee_brief(db, set(by))
    emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_(set(by) or {-1})))}
    out = []
    for eid, ts in by.items():
        prog = _progress(ts)
        if prog["pct"] == 100 and not include_completed:
            continue
        e = emps[eid]
        out.append({"employee": people[eid], "status": e.status, "join_date": e.join_date, "exit_date": e.exit_date,
                    "progress": prog, "next_task": next(({"title": t.title, "due_date": t.due_date, "owner": t.owner}
                                                         for t in sorted(ts, key=lambda x: x.due_date or date.max)
                                                         if t.status == "pending"), None)})
    return sorted(out, key=lambda x: x["join_date"], reverse=True)


@router.get("/employees/{emp_id}")
def employee_checklist(emp_id: int, kind: Literal["onboarding", "offboarding"] = "onboarding",
                       p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    if not (p.can("onboarding.read") or p.is_self(e.id) or e.id in p.team_ids):
        raise forbid()
    tasks = db.scalars(scoped(ChecklistTask, p).where(ChecklistTask.employee_id == e.id, ChecklistTask.kind == kind)
                       .order_by(ChecklistTask.due_date, ChecklistTask.id)).all()
    assets = db.scalars(scoped(AssetAllocation, p).where(AssetAllocation.employee_id == e.id)).all()
    names = dict(db.execute(select(User.id, User.full_name).where(User.organization_id == p.org_id)).all())
    return {"employee": employee_brief(db, {e.id})[e.id], "status": e.status, "join_date": e.join_date,
            "progress": _progress(list(tasks)),
            "tasks": [{"id": t.id, "title": t.title, "category": t.category, "owner": t.owner, "due_date": t.due_date,
                       "status": t.status, "completed_at": t.completed_at, "completed_by": names.get(t.completed_by_user_id),
                       "notes": t.notes, "can_update": _can_update(p, t, e)} for t in tasks],
            "assets": [{"id": a.id, "asset_type": a.asset_type, "asset_tag": a.asset_tag, "description": a.description,
                        "issued_on": a.issued_on, "returned_on": a.returned_on, "condition_on_return": a.condition_on_return}
                       for a in assets]}


def _can_update(p: Principal, t: ChecklistTask, e: Employee) -> bool:
    if p.can("onboarding.manage"):
        return True
    if t.owner == "employee" and p.is_self(e.id):
        return True
    if t.owner == "manager" and e.manager_id == p.employee_id:
        return True
    if t.owner == "finance" and p.can("payroll.run"):
        return True
    return False


class TaskUpdate(BaseModel):
    status: Literal["pending", "done", "skipped"]
    notes: str | None = Field(None, max_length=500)


@router.patch("/tasks/{tid}")
def update_task(tid: int, body: TaskUpdate, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    t = get_or_404(db, ChecklistTask, tid, p, "Task")
    e = db.get(Employee, t.employee_id)
    if not _can_update(p, t, e):
        raise forbid("This task belongs to someone else")
    if body.status == "skipped" and not p.can("onboarding.manage"):
        raise forbid("Only HR can skip a task")
    t.status = body.status
    t.notes = body.notes if body.notes is not None else t.notes
    t.completed_at, t.completed_by_user_id = (utcnow(), p.user_id) if body.status != "pending" else (None, None)
    audit(db, p, "update", "checklist_task", t.id, f"{t.kind.title()} task '{t.title}' for {e.employee_code}: {body.status}")
    db.commit()
    return {"ok": True}


class TaskIn(BaseModel):
    employee_id: int
    kind: Literal["onboarding", "offboarding"]
    title: str = Field(min_length=2, max_length=200)
    category: str = Field("general", max_length=40)
    owner: Literal["hr", "it", "manager", "employee", "finance"] = "hr"
    due_date: date | None = None


@router.post("/tasks", status_code=201)
def add_task(body: TaskIn, p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, body.employee_id, p, "Employee")
    t = ChecklistTask(organization_id=p.org_id, **body.model_dump())
    db.add(t)
    db.flush()
    audit(db, p, "create", "checklist_task", t.id, f"Added {body.kind} task for {e.employee_code}: {body.title}")
    db.commit()
    return {"id": t.id}


@router.post("/employees/{emp_id}/start")
def start(emp_id: int, kind: Literal["onboarding", "offboarding"] = "onboarding",
          p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    if db.scalar(scoped(ChecklistTask, p).where(ChecklistTask.employee_id == e.id, ChecklistTask.kind == kind).limit(1)):
        raise conflict(f"{kind.title()} has already started for this employee")
    tpl = db.scalar(scoped(ChecklistTemplate, p).where(ChecklistTemplate.kind == kind, ChecklistTemplate.is_default.is_(True)))
    if not tpl:
        raise bad(f"No default {kind} template")
    anchor = e.join_date if kind == "onboarding" else (e.exit_date or today() + timedelta(days=e.notice_period_days))
    for x in tpl.tasks:
        db.add(ChecklistTask(organization_id=p.org_id, employee_id=e.id, kind=kind, title=x["title"],
                             category=x.get("category", "general"), owner=x.get("owner", "hr"),
                             due_date=anchor + timedelta(days=int(x.get("due_offset_days", 0)))))
    audit(db, p, "create", "checklist", e.id, f"Started {kind} for {e.employee_code} ({len(tpl.tasks)} tasks)")
    db.commit()
    return {"ok": True, "tasks": len(tpl.tasks)}


@router.get("/templates")
def templates(p: Principal = Depends(require("onboarding.read")), db: Session = Depends(get_db)) -> list[dict]:
    return [{"id": t.id, "kind": t.kind, "name": t.name, "is_default": t.is_default, "tasks": t.tasks}
            for t in db.scalars(scoped(ChecklistTemplate, p))]


class TemplateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    tasks: list[dict[str, Any]] = Field(min_length=1, max_length=60)


@router.put("/templates/{tid}")
def update_template(tid: int, body: TemplateIn, p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    t = get_or_404(db, ChecklistTemplate, tid, p, "Template")
    for x in body.tasks:
        if not str(x.get("title", "")).strip():
            raise bad("Every task needs a title")
        if x.get("owner", "hr") not in ("hr", "it", "manager", "employee", "finance"):
            raise bad("Unknown task owner")
    t.name, t.tasks = body.name, body.tasks
    audit(db, p, "update", "checklist_template", t.id, f"Updated template {t.name}")
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ equipment
class AssetIn(BaseModel):
    employee_id: int
    asset_type: str = Field(min_length=2, max_length=40)
    asset_tag: str = Field(min_length=2, max_length=40)
    description: str | None = Field(None, max_length=200)
    issued_on: date


@router.post("/assets", status_code=201)
def issue_asset(body: AssetIn, p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    get_or_404(db, Employee, body.employee_id, p, "Employee")
    if db.scalar(scoped(AssetAllocation, p).where(AssetAllocation.asset_tag == body.asset_tag, AssetAllocation.returned_on.is_(None))):
        raise conflict("That asset is already issued to someone")
    a = AssetAllocation(organization_id=p.org_id, **body.model_dump())
    db.add(a)
    db.flush()
    audit(db, p, "create", "asset", a.id, f"Issued {body.asset_type} {body.asset_tag}")
    db.commit()
    return {"id": a.id}


class ReturnIn(BaseModel):
    returned_on: date
    condition: str = Field("Good", max_length=100)


@router.post("/assets/{aid}/return")
def return_asset(aid: int, body: ReturnIn, p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, AssetAllocation, aid, p, "Asset")
    if a.returned_on:
        raise conflict("Already returned")
    if body.returned_on < a.issued_on:
        raise bad("Return date is before the issue date")
    a.returned_on, a.condition_on_return = body.returned_on, body.condition
    audit(db, p, "update", "asset", a.id, f"Returned {a.asset_tag}")
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ exits
def _exit(x: ExitRequest, people: dict, p: Principal, e: Employee | None = None) -> dict[str, Any]:
    hr = p.can("onboarding.manage")
    return {"id": x.id, "employee": people.get(x.employee_id), "employee_id": x.employee_id, "exit_type": x.exit_type,
            "submitted_on": x.submitted_on, "requested_last_day": x.requested_last_day, "approved_last_day": x.approved_last_day,
            "reason_category": x.reason_category, "reason": x.reason if (hr or p.is_self(x.employee_id)) else None,
            "status": x.status, "exit_interview_done": x.exit_interview_done,
            "exit_interview_notes": x.exit_interview_notes if hr else None,
            "settlement_status": x.settlement_status,
            "settlement_amount": x.settlement_amount if (hr and p.can("employee.salary.read")) or p.is_self(x.employee_id) else None,
            "is_sample": x.is_sample}


@router.get("/exits")
def exits(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> list[dict]:
    stmt = scoped(ExitRequest, p)
    if not p.can("onboarding.read"):
        stmt = stmt.where(ExitRequest.employee_id.in_((p.team_ids if p.can("employee.read.team") else set()) | {p.employee_id or -1}))
    xs = db.scalars(stmt.order_by(ExitRequest.submitted_on.desc())).all()
    people = employee_brief(db, {x.employee_id for x in xs})
    return [_exit(x, people, p) for x in xs]


class ResignIn(BaseModel):
    requested_last_day: date
    reason_category: Literal["career_growth", "compensation", "relocation", "higher_studies", "personal", "health", "other"]
    reason: str = Field(min_length=3, max_length=2000)
    employee_id: int | None = None  # HR recording an exit for someone
    exit_type: Literal["resignation", "termination", "retirement"] = "resignation"


@router.post("/exits", status_code=201)
def submit_exit(body: ResignIn, p: Principal = Depends(require("exit.self")), db: Session = Depends(get_db)) -> dict:
    eid = body.employee_id or p.employee_id
    if eid is None:
        raise bad("This account has no employee record")
    if not p.is_self(eid) and not p.can("onboarding.manage"):
        raise forbid()
    if body.exit_type != "resignation" and not p.can("onboarding.manage"):
        raise forbid()
    e = get_or_404(db, Employee, eid, p, "Employee")
    if e.status in ("exited", "inactive"):
        raise bad("This employee is not active")
    if db.scalar(scoped(ExitRequest, p).where(ExitRequest.employee_id == e.id,
                                              ExitRequest.status.in_(("submitted", "approved", "clearance")))):
        raise conflict("There is already an open exit for this employee")
    if body.requested_last_day < today():
        raise bad("The last working day can't be in the past")
    x = ExitRequest(organization_id=p.org_id, employee_id=e.id, exit_type=body.exit_type, submitted_on=today(),
                    requested_last_day=body.requested_last_day, reason_category=body.reason_category, reason=body.reason)
    db.add(x)
    db.flush()
    db.add(ApprovalAction(organization_id=p.org_id, entity_type="exit", entity_id=x.id, step=0, action="submitted",
                          actor_user_id=p.user_id))
    notify(db, p.org_id, [user_for_employee(db, e.manager_id)] + users_with_role(db, p.org_id, "hr_admin"), "approval_request",
           f"Resignation from {e.full_name}", f"Requested last day {body.requested_last_day:%d %b %Y}", "/onboarding?tab=exits")
    audit(db, p, "create", "exit_request", x.id, f"Exit submitted for {e.employee_code}")
    db.commit()
    notice_end = today() + timedelta(days=e.notice_period_days)
    return {"id": x.id, "notice_period_end": notice_end}


class ExitDecision(BaseModel):
    action: Literal["approve", "reject", "withdraw"]
    approved_last_day: date | None = None
    comment: str | None = Field(None, max_length=500)


@router.post("/exits/{xid}/decide")
def decide_exit(xid: int, body: ExitDecision, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    x = get_or_404(db, ExitRequest, xid, p, "Exit")
    e = db.get(Employee, x.employee_id)
    if body.action == "withdraw":
        if not (p.is_self(e.id) or p.can("onboarding.manage")) or x.status not in ("submitted", "approved"):
            raise forbid("This exit can't be withdrawn now")
        x.status = "withdrawn"
        if e.status == "notice":
            e.status = "active"
    else:
        if x.status != "submitted":
            raise conflict(f"This exit is already {x.status}")
        if not p.can("onboarding.manage"):
            raise forbid("HR approves exits")
        if p.is_self(e.id):
            raise forbid("You can't approve your own exit")
        if body.action == "reject":
            x.status = "rejected"
        else:
            x.status, x.approved_last_day, x.approved_by_user_id = "clearance", body.approved_last_day or x.requested_last_day, p.user_id
            e.status, e.exit_date = "notice", x.approved_last_day
            db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=today(), event_type="status_change",
                                     summary=f"Resignation accepted; last day {x.approved_last_day:%d %b %Y}",
                                     from_value="active", to_value="notice", recorded_by_user_id=p.user_id))
            # create the offboarding checklist
            tpl = db.scalar(scoped(ChecklistTemplate, p).where(ChecklistTemplate.kind == "offboarding", ChecklistTemplate.is_default.is_(True)))
            if tpl and not db.scalar(scoped(ChecklistTask, p).where(ChecklistTask.employee_id == e.id, ChecklistTask.kind == "offboarding").limit(1)):
                for t in tpl.tasks:
                    db.add(ChecklistTask(organization_id=p.org_id, employee_id=e.id, kind="offboarding", title=t["title"],
                                         category=t.get("category", "general"), owner=t.get("owner", "hr"),
                                         due_date=x.approved_last_day + timedelta(days=int(t.get("due_offset_days", 0)))))
    db.add(ApprovalAction(organization_id=p.org_id, entity_type="exit", entity_id=x.id, step=1, action=body.action,
                          actor_user_id=p.user_id, comment=body.comment))
    notify(db, p.org_id, [user_for_employee(db, e.id)], "approval_result", f"Your exit request: {x.status}", body.comment,
           "/onboarding?tab=exits")
    audit(db, p, body.action, "exit_request", x.id, f"Exit {x.id} for {e.employee_code}: {body.action}")
    db.commit()
    return {"ok": True, "status": x.status}


class ExitUpdate(BaseModel):
    exit_interview_done: bool | None = None
    exit_interview_notes: str | None = Field(None, max_length=5000)
    settlement_status: Literal["not_started", "in_progress", "processed", "paid"] | None = None
    settlement_amount: Decimal | None = Field(None, ge=0, le=100_000_000)


@router.patch("/exits/{xid}")
def update_exit(xid: int, body: ExitUpdate, p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    x = get_or_404(db, ExitRequest, xid, p, "Exit")
    data = body.model_dump(exclude_unset=True)
    if "settlement_amount" in data and not p.can_any("employee.salary.read", "payroll.run"):
        raise forbid("Settlement amounts need salary access")
    ch = apply_changes(x, data)
    audit(db, p, "update", "exit_request", x.id, f"Updated exit {x.id}: {', '.join(ch)}", {k: ("…", "…") for k in ch})
    db.commit()
    return {"ok": True}


@router.post("/exits/{xid}/complete")
def complete_exit(xid: int, p: Principal = Depends(require("onboarding.manage")), db: Session = Depends(get_db)) -> dict:
    x = get_or_404(db, ExitRequest, xid, p, "Exit")
    if x.status != "clearance":
        raise conflict("Only an exit in clearance can be completed")
    pending = db.scalar(select(func.count()).select_from(ChecklistTask).where(
        ChecklistTask.employee_id == x.employee_id, ChecklistTask.kind == "offboarding", ChecklistTask.status == "pending",
        ChecklistTask.category.in_(("clearance", "exit"))))
    if pending:
        raise bad(f"{pending} clearance task(s) are still open")
    open_assets = db.scalar(select(func.count()).select_from(AssetAllocation).where(
        AssetAllocation.employee_id == x.employee_id, AssetAllocation.returned_on.is_(None)))
    if open_assets:
        raise bad(f"{open_assets} asset(s) haven't been returned")
    e = db.get(Employee, x.employee_id)
    x.status = "completed"
    e.status, e.exit_date = "exited", x.approved_last_day or today()
    u = db.scalar(select(User).where(User.employee_id == e.id))
    if u and e.exit_date <= today():
        u.is_active = False
    db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=e.exit_date, event_type="exit",
                             summary="Exit completed", from_value="notice", to_value="exited", recorded_by_user_id=p.user_id))
    audit(db, p, "complete", "exit_request", x.id, f"Completed exit of {e.employee_code}")
    db.commit()
    return {"ok": True}
