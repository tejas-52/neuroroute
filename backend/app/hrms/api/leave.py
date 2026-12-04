"""Leave: balances (ledger), applications, multi-step approval, calendar, holidays, policies."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import (PageParams, apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404, notify,
                             paginate, scoped, today, user_for_employee, users_with_role)
from app.hrms.db import get_db, utcnow
from app.hrms.models import (ApprovalAction, Employee, Holiday, LeaveLedger, LeaveRequest, LeaveType, Organization)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1/leave", tags=["leave"])


def _fy(db: Session, p: Principal, d: date | None = None) -> int:
    org = db.get(Organization, p.org_id)
    return domain.fiscal_year(d or today(), org.fiscal_year_start_month)


def _req_row(r: LeaveRequest, people: dict[int, dict], types: dict[int, LeaveType], steps: list[dict] | None = None,
             can_act: bool = False, show_reason: bool = True) -> dict[str, Any]:
    t = types.get(r.leave_type_id)
    return {"id": r.id, "employee": people.get(r.employee_id), "employee_id": r.employee_id,
            "leave_type": t.name if t else None, "leave_code": t.code if t else None, "color": t.color if t else None,
            "start_date": r.start_date, "end_date": r.end_date, "half_day": r.half_day, "days": r.days,
            "reason": r.reason if show_reason else None, "status": r.status, "current_step": r.current_step,
            "step_label": domain.step_label(steps, r.current_step) if steps and r.status == "pending" else None,
            "applied_at": r.created_at, "decided_at": r.decided_at, "can_act": can_act, "is_sample": r.is_sample}


@router.get("/types")
def leave_types(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> list[dict]:
    return [{"id": t.id, "code": t.code, "name": t.name, "description": t.description, "is_paid": t.is_paid,
             "annual_quota": t.annual_quota, "accrual": t.accrual, "carry_forward_max": t.carry_forward_max,
             "max_consecutive_days": t.max_consecutive_days, "min_notice_days": t.min_notice_days,
             "allow_half_day": t.allow_half_day, "requires_document_after_days": t.requires_document_after_days,
             "applies_to_gender": t.applies_to_gender, "color": t.color, "is_active": t.is_active}
            for t in db.scalars(scoped(LeaveType, p).order_by(LeaveType.id))]


class LeaveTypeIn(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    description: str | None = Field(None, max_length=1000)
    annual_quota: Decimal | None = Field(None, ge=0, le=366)
    carry_forward_max: Decimal | None = Field(None, ge=0, le=366)
    max_consecutive_days: int | None = Field(None, ge=1, le=366)
    min_notice_days: int | None = Field(None, ge=0, le=90)
    allow_half_day: bool | None = None
    is_active: bool | None = None


@router.patch("/types/{type_id}")
def update_type(type_id: int, body: LeaveTypeIn, p: Principal = Depends(require("leave.manage")),
                db: Session = Depends(get_db)) -> dict:
    t = get_or_404(db, LeaveType, type_id, p, "Leave type")
    ch = apply_changes(t, body.model_dump(exclude_unset=True))
    if ch:
        audit(db, p, "update", "leave_type", t.id, f"Updated leave policy {t.name}", ch)
    db.commit()
    return {"ok": True}


@router.get("/balances")
def balances(employee_id: int | None = None, year: int | None = None, p: Principal = Depends(require("leave.self")),
             db: Session = Depends(get_db)) -> dict:
    eid = employee_id or p.employee_id
    if eid is None:
        raise bad("This account has no employee record")
    if not p.is_self(eid) and not p.may_see_employee("leave", eid):
        raise forbid()
    e = get_or_404(db, Employee, eid, p, "Employee")
    y = year or _fy(db, p)
    return {"year": y, "label": domain.fy_label(y), "employee": employee_brief(db, {eid}).get(eid),
            "balances": domain.balances_for(db, e, y)}


@router.get("/ledger")
def ledger(employee_id: int, leave_type_id: int, year: int | None = None, p: Principal = Depends(require("leave.self")),
           db: Session = Depends(get_db)) -> list[dict]:
    if not p.is_self(employee_id) and not p.may_see_employee("leave", employee_id):
        raise forbid()
    y = year or _fy(db, p)
    rows = db.scalars(scoped(LeaveLedger, p).where(LeaveLedger.employee_id == employee_id,
                                                   LeaveLedger.leave_type_id == leave_type_id, LeaveLedger.year == y)
                      .order_by(LeaveLedger.created_at, LeaveLedger.id)).all()
    run = Decimal(0)
    out = []
    for r in rows:
        run += r.days
        out.append({"id": r.id, "date": r.created_at, "type": r.entry_type, "days": r.days, "balance": run, "note": r.note})
    return out


@router.get("/requests")
def list_requests(view: Literal["mine", "approvals", "team", "all"] = "mine",
                  status: str | None = Query(None, max_length=20), employee_id: int | None = None,
                  params: PageParams = Depends(), p: Principal = Depends(require("leave.self")),
                  db: Session = Depends(get_db)) -> dict:
    stmt = scoped(LeaveRequest, p)
    if view == "mine":
        stmt = stmt.where(LeaveRequest.employee_id == (p.employee_id or -1))
    elif view == "team":
        if not p.can_any("leave.read.team", "leave.read.org"):
            raise forbid()
        scope = p.employee_scope("leave")
        if scope is not None:
            stmt = stmt.where(LeaveRequest.employee_id.in_(scope - {p.employee_id} or {-1}))
    elif view == "all":
        if not p.can("leave.read.org"):
            raise forbid()
    elif view == "approvals":
        if not p.can_any("leave.approve.team", "leave.approve.org"):
            raise forbid()
        stmt = stmt.where(LeaveRequest.status == "pending", LeaveRequest.employee_id != (p.employee_id or -1))
        if not p.can("leave.approve.org"):
            stmt = stmt.where(LeaveRequest.employee_id.in_(p.team_ids or {-1}))
    if employee_id:
        if not p.is_self(employee_id) and not p.may_see_employee("leave", employee_id):
            raise forbid()
        stmt = stmt.where(LeaveRequest.employee_id == employee_id)
    if status and status != "all" and view != "approvals":
        stmt = stmt.where(LeaveRequest.status == status)
    items, total = paginate(db, stmt, params, {"start_date": LeaveRequest.start_date, "applied": LeaveRequest.created_at,
                                                "days": LeaveRequest.days}, LeaveRequest.start_date.desc())
    people = employee_brief(db, {r.employee_id for r in items})
    types = {t.id: t for t in db.scalars(scoped(LeaveType, p))}
    emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_({r.employee_id for r in items} or {-1})))}
    rows = []
    for r in items:
        steps = domain.workflow_steps(db, p.org_id, "leave", r.days)
        act = False
        if r.status == "pending" and 0 < r.current_step <= len(steps):
            act = domain.can_act(p, "leave", steps[r.current_step - 1], emps[r.employee_id])
        # sick-leave reasons are visible to the employee and HR only
        show_reason = p.is_self(r.employee_id) or p.can("leave.read.org") or types[r.leave_type_id].code != "casual_sick"
        rows.append(_req_row(r, people, types, steps, act, show_reason))
    return {"items": rows, "total": total, "page": params.page, "page_size": params.page_size}


@router.get("/requests/{req_id}")
def get_request(req_id: int, p: Principal = Depends(require("leave.self")), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, LeaveRequest, req_id, p, "Leave request")
    if not p.is_self(r.employee_id) and not p.may_see_employee("leave", r.employee_id):
        raise forbid()
    steps = domain.workflow_steps(db, p.org_id, "leave", r.days)
    emp = db.get(Employee, r.employee_id)
    types = {t.id: t for t in db.scalars(scoped(LeaveType, p))}
    acts = db.scalars(scoped(ApprovalAction, p).where(ApprovalAction.entity_type == "leave", ApprovalAction.entity_id == r.id)
                      .order_by(ApprovalAction.created_at)).all()
    from app.hrms.models import User
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({a.actor_user_id for a in acts if a.actor_user_id} or {-1}))).all())
    act = r.status == "pending" and 0 < r.current_step <= len(steps) and domain.can_act(p, "leave", steps[r.current_step - 1], emp)
    out = _req_row(r, employee_brief(db, {r.employee_id}), types, steps, act,
                   p.is_self(r.employee_id) or p.can("leave.read.org") or types[r.leave_type_id].code != "casual_sick")
    out["workflow"] = [{"step": i + 1, "label": s.get("label"), "approver": s.get("approver")} for i, s in enumerate(steps)]
    out["timeline"] = [{"step": a.step, "action": a.action, "by": names.get(a.actor_user_id), "comment": a.comment,
                        "at": a.created_at} for a in acts]
    y = domain.fiscal_year(r.start_date)
    out["balance"] = domain.balance(db, r.employee_id, r.leave_type_id, y)
    return out


class ApplyBody(BaseModel):
    leave_type_id: int
    start_date: date
    end_date: date
    half_day: bool = False
    reason: str | None = Field(None, max_length=500)
    employee_id: int | None = None  # HR applying on someone's behalf


@router.post("/preview")
def preview(body: ApplyBody, p: Principal = Depends(require("leave.self")), db: Session = Depends(get_db)) -> dict:
    """Validate a request without saving it: days, balance after, and any problems."""
    eid = body.employee_id or p.employee_id
    if eid is None:
        raise bad("This account has no employee record")
    if not p.is_self(eid) and not p.can("leave.approve.org"):
        raise forbid()
    e = get_or_404(db, Employee, eid, p, "Employee")
    lt = get_or_404(db, LeaveType, body.leave_type_id, p, "Leave type")
    days, problems = domain.validate_leave(db, e, lt, body.start_date, body.end_date, body.half_day, today())
    b = domain.balance(db, e.id, lt.id, domain.fiscal_year(body.start_date))
    steps = domain.workflow_steps(db, p.org_id, "leave", days)
    return {"days": days, "problems": problems, "available": b["available"],
            "after": b["available"] - days if lt.accrual != "none" else None,
            "approvers": [s.get("label") for s in steps]}


@router.post("/requests", status_code=201)
def apply(body: ApplyBody, p: Principal = Depends(require("leave.self")), db: Session = Depends(get_db)) -> dict:
    eid = body.employee_id or p.employee_id
    if eid is None:
        raise bad("This account has no employee record")
    if not p.is_self(eid) and not p.can("leave.approve.org"):
        raise forbid("You can only apply for your own leave")
    e = get_or_404(db, Employee, eid, p, "Employee")
    if e.status in ("exited", "inactive"):
        raise bad("Leave can't be applied for an inactive employee")
    lt = get_or_404(db, LeaveType, body.leave_type_id, p, "Leave type")
    if not lt.is_active:
        raise bad(f"{lt.name} is not available")
    days, problems = domain.validate_leave(db, e, lt, body.start_date, body.end_date, body.half_day, today())
    if problems:
        raise bad(" ".join(problems))
    r = LeaveRequest(organization_id=p.org_id, employee_id=e.id, leave_type_id=lt.id, start_date=body.start_date,
                     end_date=body.end_date, half_day=body.half_day, days=days, reason=body.reason, status="pending",
                     current_step=1)
    db.add(r)
    db.flush()
    db.add(ApprovalAction(organization_id=p.org_id, entity_type="leave", entity_id=r.id, step=0, action="submitted",
                          actor_user_id=p.user_id))
    steps = domain.workflow_steps(db, p.org_id, "leave", days)
    _notify_step(db, p, r, e, steps)
    audit(db, p, "create", "leave_request", r.id, f"{e.employee_code} applied for {days:g} day(s) of {lt.name}")
    db.commit()
    return {"id": r.id, "days": days}


def _notify_step(db: Session, p: Principal, r: LeaveRequest, e: Employee, steps: list[dict]) -> None:
    step = steps[r.current_step - 1]
    if step.get("approver") == "manager" and e.manager_id:
        targets = [user_for_employee(db, e.manager_id)]
    else:
        targets = users_with_role(db, p.org_id, "hr_admin", "hr_executive")
    notify(db, p.org_id, [t for t in targets if t], "approval_request", f"Leave request from {e.full_name}",
           f"{r.days:g} day(s) from {r.start_date:%d %b} to {r.end_date:%d %b}", f"/leave/requests/{r.id}")


class DecisionBody(BaseModel):
    comment: str | None = Field(None, max_length=500)


def _decide(req_id: int, approve: bool, body: DecisionBody, p: Principal, db: Session) -> dict:
    r = get_or_404(db, LeaveRequest, req_id, p, "Leave request")
    if r.status != "pending":
        raise conflict(f"This request is already {r.status}")
    e = db.get(Employee, r.employee_id)
    steps = domain.workflow_steps(db, p.org_id, "leave", r.days)
    step = steps[r.current_step - 1]
    if not domain.can_act(p, "leave", step, e):
        raise forbid("You can't act on this request at its current step")
    if not approve and not (body.comment or "").strip():
        raise bad("Add a short reason when rejecting")
    db.add(ApprovalAction(organization_id=p.org_id, entity_type="leave", entity_id=r.id, step=r.current_step,
                          action="approved" if approve else "rejected", actor_user_id=p.user_id, comment=body.comment))
    emp_user = user_for_employee(db, e.id)
    if not approve:
        r.status, r.decided_at = "rejected", utcnow()
        notify(db, p.org_id, [emp_user], "approval_result", "Leave request rejected",
               f"{r.start_date:%d %b}–{r.end_date:%d %b}: {body.comment}", f"/leave/requests/{r.id}")
    elif r.current_step < len(steps):
        r.current_step += 1
        _notify_step(db, p, r, e, steps)
    else:
        # final approval: re-check the balance, then debit the ledger
        lt = db.get(LeaveType, r.leave_type_id)
        y = domain.fiscal_year(r.start_date)
        b = domain.balance(db, e.id, lt.id, y)
        if lt.is_paid and lt.accrual != "none" and not lt.allow_negative and b["balance"] < r.days:
            raise conflict(f"Not enough balance left to approve: {b['balance']:g} day(s)")
        r.status, r.decided_at = "approved", utcnow()
        db.add(LeaveLedger(organization_id=p.org_id, employee_id=e.id, leave_type_id=lt.id, year=y, entry_type="debit",
                           days=-r.days, leave_request_id=r.id, note="Approved leave", created_by_user_id=p.user_id))
        notify(db, p.org_id, [emp_user], "approval_result", "Leave approved",
               f"{lt.name}: {r.start_date:%d %b}–{r.end_date:%d %b}", f"/leave/requests/{r.id}")
    audit(db, p, "approve" if approve else "reject", "leave_request", r.id,
          f"{'Approved' if approve else 'Rejected'} leave {r.id} of {e.employee_code} (step {r.current_step})")
    db.commit()
    return {"ok": True, "status": r.status, "current_step": r.current_step}


@router.post("/requests/{req_id}/approve")
def approve(req_id: int, body: DecisionBody, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    return _decide(req_id, True, body, p, db)


@router.post("/requests/{req_id}/reject")
def reject(req_id: int, body: DecisionBody, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    return _decide(req_id, False, body, p, db)


@router.post("/requests/{req_id}/cancel")
def cancel(req_id: int, body: DecisionBody, p: Principal = Depends(require("leave.self")), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, LeaveRequest, req_id, p, "Leave request")
    if not (p.is_self(r.employee_id) or p.can("leave.approve.org")):
        raise forbid()
    if r.status not in ("pending", "approved"):
        raise conflict(f"A {r.status} request can't be cancelled")
    if r.status == "approved":
        if r.start_date <= today() and not p.can("leave.approve.org"):
            raise bad("Leave that has started can only be cancelled by HR")
        db.add(LeaveLedger(organization_id=p.org_id, employee_id=r.employee_id, leave_type_id=r.leave_type_id,
                           year=domain.fiscal_year(r.start_date), entry_type="reversal", days=r.days, leave_request_id=r.id,
                           note="Cancelled leave returned", created_by_user_id=p.user_id))
    r.status, r.decided_at = "cancelled", utcnow()
    db.add(ApprovalAction(organization_id=p.org_id, entity_type="leave", entity_id=r.id, step=r.current_step,
                          action="cancelled", actor_user_id=p.user_id, comment=body.comment))
    audit(db, p, "cancel", "leave_request", r.id, f"Cancelled leave request {r.id}")
    db.commit()
    return {"ok": True}


class AdjustBody(BaseModel):
    employee_id: int
    leave_type_id: int
    days: Decimal = Field(ge=-60, le=60)
    note: str = Field(min_length=3, max_length=300)


@router.post("/adjustments", status_code=201)
def adjust(body: AdjustBody, p: Principal = Depends(require("leave.manage")), db: Session = Depends(get_db)) -> dict:
    if body.days == 0:
        raise bad("Days can't be zero")
    e = get_or_404(db, Employee, body.employee_id, p, "Employee")
    get_or_404(db, LeaveType, body.leave_type_id, p, "Leave type")
    db.add(LeaveLedger(organization_id=p.org_id, employee_id=e.id, leave_type_id=body.leave_type_id, year=_fy(db, p),
                       entry_type="adjustment", days=body.days, note=body.note, created_by_user_id=p.user_id))
    audit(db, p, "adjust", "leave_balance", e.id, f"Adjusted leave of {e.employee_code} by {body.days:g}: {body.note}")
    db.commit()
    return {"ok": True}


@router.get("/calendar")
def calendar(start: date, end: date, scope: Literal["team", "org", "mine"] = "team",
             p: Principal = Depends(require("leave.self")), db: Session = Depends(get_db)) -> dict:
    if (end - start).days > 92 or end < start:
        raise bad("Choose a range of up to three months")
    stmt = scoped(LeaveRequest, p).where(LeaveRequest.status.in_(("approved", "pending")), LeaveRequest.start_date <= end,
                                         LeaveRequest.end_date >= start)
    if scope == "mine" or (scope == "team" and not p.team_ids and not p.can("leave.read.org")):
        # employees see their own leave plus colleagues in the same department (dates only)
        me = db.get(Employee, p.employee_id) if p.employee_id else None
        peers = set(db.scalars(select(Employee.id).where(Employee.organization_id == p.org_id,
                                                         Employee.department_id == (me.department_id if me else -1))).all())
        stmt = stmt.where(LeaveRequest.employee_id.in_(peers or {-1}))
    elif scope == "team":
        stmt = stmt.where(LeaveRequest.employee_id.in_((p.team_ids | {p.employee_id or -1})))
    elif not p.can("leave.read.org"):
        raise forbid()
    reqs = db.scalars(stmt).all()
    people = employee_brief(db, {r.employee_id for r in reqs})
    types = {t.id: t for t in db.scalars(scoped(LeaveType, p))}
    see_type = lambda r: p.is_self(r.employee_id) or p.may_see_employee("leave", r.employee_id)  # noqa: E731
    hol = db.scalars(scoped(Holiday, p).where(Holiday.date >= start, Holiday.date <= end)).all()
    return {"events": [{"id": r.id, "employee": people.get(r.employee_id), "start": r.start_date, "end": r.end_date,
                        "status": r.status, "days": r.days,
                        "leave_type": types[r.leave_type_id].name if see_type(r) else "On leave",
                        "color": types[r.leave_type_id].color if see_type(r) else "slate"} for r in reqs],
            "holidays": [{"date": h.date, "name": h.name, "optional": h.is_optional} for h in hol]}


@router.get("/holidays")
def holidays(year: int | None = None, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> list[dict]:
    y = year or today().year
    return [{"id": h.id, "date": h.date, "name": h.name, "optional": h.is_optional, "weekday": h.date.strftime("%A")}
            for h in db.scalars(scoped(Holiday, p).where(Holiday.date >= date(y, 1, 1), Holiday.date <= date(y, 12, 31))
                                .order_by(Holiday.date))]


class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=2, max_length=120)
    optional: bool = False


@router.post("/holidays", status_code=201)
def add_holiday(body: HolidayIn, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(get_db)) -> dict:
    if db.scalar(scoped(Holiday, p).where(Holiday.date == body.date, Holiday.branch_id.is_(None))):
        raise conflict("There is already a holiday on that date")
    h = Holiday(organization_id=p.org_id, date=body.date, name=body.name, is_optional=body.optional)
    db.add(h)
    audit(db, p, "create", "holiday", None, f"Added holiday {body.name} on {body.date}")
    db.commit()
    return {"id": h.id}


@router.delete("/holidays/{hid}")
def delete_holiday(hid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(get_db)) -> dict:
    h = get_or_404(db, Holiday, hid, p, "Holiday")
    db.delete(h)
    audit(db, p, "delete", "holiday", hid, f"Removed holiday {h.name} on {h.date}")
    db.commit()
    return {"ok": True}


@router.get("/summary")
def summary(p: Principal = Depends(require("leave.self")), db: Session = Depends(get_db)) -> dict:
    """Counts for the leave landing page, scoped to what the principal may see."""
    t = today()
    scope = p.employee_scope("leave")
    base = scoped(LeaveRequest, p)
    if scope is not None:
        base = base.where(LeaveRequest.employee_id.in_(scope or {-1}))
    on_leave = db.scalar(select(func.count(func.distinct(LeaveRequest.employee_id))).select_from(
        base.where(LeaveRequest.status == "approved", LeaveRequest.start_date <= t, LeaveRequest.end_date >= t).subquery()))
    pending = db.scalar(select(func.count()).select_from(base.where(LeaveRequest.status == "pending").subquery()))
    upcoming = db.scalar(select(func.count()).select_from(base.where(
        LeaveRequest.status == "approved", LeaveRequest.start_date > t, LeaveRequest.start_date <= t + timedelta(days=14)).subquery()))
    return {"on_leave_today": on_leave or 0, "pending": pending or 0, "upcoming_14d": upcoming or 0}
