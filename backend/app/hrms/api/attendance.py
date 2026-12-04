"""Attendance: check-in/out, daily and monthly views, corrections with approval, shifts."""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import (PageParams, apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404, notify,
                             paginate, scoped, today, user_for_employee)
from app.hrms.db import get_db, utcnow
from app.hrms.models import ApprovalAction, Attendance, AttendanceCorrection, Employee, Organization, Shift
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1/attendance", tags=["attendance"])


def local_now(db: Session, p: Principal) -> datetime:
    """Wall-clock time in the organisation's time zone (attendance is recorded in local time)."""
    if os.environ.get("HR_NOW"):
        return datetime.fromisoformat(os.environ["HR_NOW"])
    org = db.get(Organization, p.org_id)
    now = datetime.now(ZoneInfo(org.timezone or "UTC")).replace(tzinfo=None)
    t = today()
    return datetime.combine(t, now.time()) if now.date() != t else now


def _row(a: Attendance) -> dict[str, Any]:
    return {"id": a.id, "date": a.date, "check_in": a.check_in, "check_out": a.check_out, "status": a.status,
            "worked_minutes": a.worked_minutes, "late_minutes": a.late_minutes, "overtime_minutes": a.overtime_minutes,
            "source": a.source, "note": a.note}


@router.get("/today")
def my_today(p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    if p.employee_id is None:
        return {"has_employee": False}
    e = db.get(Employee, p.employee_id)
    sh = domain.shift_for(db, e)
    a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.date == today()))
    hol = domain.holidays_between(db, p.org_id, today(), today(), e.branch_id)
    working = bool(domain.working_days(today(), today(), hol, sh.working_days if sh else "Mon,Tue,Wed,Thu,Fri"))
    return {"has_employee": True, "date": today(), "record": _row(a) if a else None, "working_day": working,
            "on_leave": domain.is_on_leave(db, e.id, today()),
            "shift": {"name": sh.name, "start": sh.start_time.strftime("%H:%M"), "end": sh.end_time.strftime("%H:%M"),
                      "grace_minutes": sh.grace_minutes} if sh else None, "now": local_now(db, p)}


@router.post("/check-in")
def check_in(p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    if p.employee_id is None:
        raise bad("This account has no employee record")
    e = db.get(Employee, p.employee_id)
    now = local_now(db, p)
    a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.date == now.date()))
    if a and a.check_in:
        raise conflict(f"You already checked in at {a.check_in:%H:%M}")
    if domain.is_on_leave(db, e.id, now.date()):
        raise bad("You're on approved leave today. Cancel the leave first if you're working.")
    m = domain.compute_day(now, None, domain.shift_for(db, e))
    if a is None:
        a = Attendance(organization_id=p.org_id, employee_id=e.id, date=now.date())
        db.add(a)
    a.check_in, a.status, a.late_minutes, a.source = now, "present", m.late, "web"
    audit(db, p, "check_in", "attendance", e.id, f"{e.employee_code} checked in at {now:%H:%M}")
    db.commit()
    return _row(a)


@router.post("/check-out")
def check_out(p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    if p.employee_id is None:
        raise bad("This account has no employee record")
    e = db.get(Employee, p.employee_id)
    now = local_now(db, p)
    a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.date == now.date()))
    if a is None or a.check_in is None:
        raise bad("Check in first")
    if a.check_out:
        raise conflict(f"You already checked out at {a.check_out:%H:%M}")
    if now < a.check_in.replace(tzinfo=None):
        raise bad("Check-out can't be before check-in")
    m = domain.compute_day(a.check_in, now, domain.shift_for(db, e))
    a.check_out, a.worked_minutes, a.overtime_minutes, a.status = now, m.worked, m.overtime, m.status
    audit(db, p, "check_out", "attendance", e.id, f"{e.employee_code} checked out at {now:%H:%M}")
    db.commit()
    return _row(a)


def _visible(p: Principal, employee_id: int) -> bool:
    return p.is_self(employee_id) or p.may_see_employee("attendance", employee_id)


@router.get("/records")
def records(employee_id: int | None = None, month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
            p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    eid = employee_id or p.employee_id
    if eid is None:
        raise bad("This account has no employee record")
    if not _visible(p, eid):
        raise forbid()
    e = get_or_404(db, Employee, eid, p, "Employee")
    y, m = (int(month[:4]), int(month[5:])) if month else (today().year, today().month)
    rows = domain.attendance_for_month(db, e.id, y, m)
    start, end = domain.month_bounds(y, m)
    sh = domain.shift_for(db, e)
    hol = domain.holidays_between(db, p.org_id, start, end, e.branch_id)
    wd = domain.working_days(start, min(end, today()), hol, sh.working_days if sh else "Mon,Tue,Wed,Thu,Fri")
    return {"employee": employee_brief(db, {e.id}).get(e.id), "month": f"{y}-{m:02d}", "records": [_row(a) for a in rows],
            "summary": _summ(rows, len(wd)), "holidays": sorted(hol)}


def _summ(rows: list[Attendance], working_days: int) -> dict[str, Any]:
    present = sum(1 for a in rows if a.status == "present") + sum(0.5 for a in rows if a.status == "half_day")
    worked = [a.worked_minutes for a in rows if a.worked_minutes]
    return {"working_days": working_days, "present": present,
            "absent": sum(1 for a in rows if a.status == "absent"),
            "on_leave": sum(1 for a in rows if a.status == "on_leave"),
            "late": sum(1 for a in rows if a.late_minutes), "late_minutes": sum(a.late_minutes for a in rows),
            "overtime_minutes": sum(a.overtime_minutes for a in rows),
            "avg_worked_minutes": round(sum(worked) / len(worked)) if worked else 0,
            "attendance_rate": round(present / working_days, 3) if working_days else None}


@router.get("/daily")
def daily(day: date | None = None, department_id: int | None = None, status: str | None = None,
          p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    """Who is in today: one row per visible employee for a date."""
    d = day or today()
    scope = p.employee_scope("attendance")
    if scope is not None and scope <= {p.employee_id}:
        raise forbid("You can only see your own attendance")
    q = scoped(Employee, p).where(Employee.status.in_(("active", "probation", "notice")), Employee.join_date <= d)
    if scope is not None:
        q = q.where(Employee.id.in_(scope))
    if department_id:
        q = q.where(Employee.department_id == department_id)
    emps = db.scalars(q.order_by(Employee.first_name)).all()
    recs = {a.employee_id: a for a in db.scalars(select(Attendance).where(
        Attendance.date == d, Attendance.employee_id.in_({e.id for e in emps} or {-1})))}
    people = employee_brief(db, {e.id for e in emps})
    on_leave = set(db.scalars(select(Attendance.employee_id).where(Attendance.date == d, Attendance.status == "on_leave")))
    from app.hrms.models import LeaveRequest
    on_leave |= set(db.scalars(select(LeaveRequest.employee_id).where(
        LeaveRequest.organization_id == p.org_id, LeaveRequest.status == "approved", LeaveRequest.start_date <= d,
        LeaveRequest.end_date >= d)))
    hol = domain.holidays_between(db, p.org_id, d, d)
    rows = []
    for e in emps:
        a = recs.get(e.id)
        st = a.status if a and a.status != "absent" else ("on_leave" if e.id in on_leave else
                                                          ("holiday" if d in hol else ("weekend" if d.weekday() >= 5 else
                                                           ("absent" if d < today() or a else "not_checked_in"))))
        if a and a.check_in and not a.check_out and d == today():
            st = "checked_in"
        rows.append({"employee": people[e.id], **(_row(a) if a else {"date": d}), "status": st})
    if status:
        rows = [r for r in rows if r["status"] == status]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"date": d, "rows": rows, "counts": counts, "late": sum(1 for r in rows if r.get("late_minutes"))}


@router.get("/monthly")
def monthly(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), department_id: int | None = None,
            p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    """Monthly summary per employee (team or organisation)."""
    y, m = int(month[:4]), int(month[5:])
    start, end = domain.month_bounds(y, m)
    scope = p.employee_scope("attendance")
    q = scoped(Employee, p).where(Employee.join_date <= end, (Employee.exit_date.is_(None)) | (Employee.exit_date >= start))
    if scope is not None:
        q = q.where(Employee.id.in_(scope or {-1}))
    if department_id:
        q = q.where(Employee.department_id == department_id)
    emps = db.scalars(q.order_by(Employee.first_name)).all()
    by_emp: dict[int, list[Attendance]] = {}
    for a in db.scalars(select(Attendance).where(Attendance.employee_id.in_({e.id for e in emps} or {-1}),
                                                 Attendance.date >= start, Attendance.date <= end)):
        by_emp.setdefault(a.employee_id, []).append(a)
    hol = domain.holidays_between(db, p.org_id, start, end)
    people = employee_brief(db, {e.id for e in emps})
    rows = []
    for e in emps:
        wd = domain.working_days(max(start, e.join_date), min(end, today() - timedelta(days=1), e.exit_date or end), hol)
        rows.append({"employee": people[e.id], **_summ(by_emp.get(e.id, []), len(wd))})
    return {"month": month, "rows": rows}


class CorrectionIn(BaseModel):
    date: date
    check_in: time | None = None
    check_out: time | None = None
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode="after")
    def _times(self):
        if not self.check_in and not self.check_out:
            raise ValueError("give a check-in or check-out time")
        if self.check_in and self.check_out and self.check_out <= self.check_in:
            raise ValueError("check-out must be after check-in")
        return self


@router.post("/corrections", status_code=201)
def request_correction(body: CorrectionIn, p: Principal = Depends(require("attendance.self")),
                       db: Session = Depends(get_db)) -> dict:
    if p.employee_id is None:
        raise bad("This account has no employee record")
    if body.date > today():
        raise bad("You can't correct a future date")
    if body.date < today() - timedelta(days=45):
        raise bad("Corrections can be requested for the last 45 days only")
    if db.scalar(select(AttendanceCorrection.id).where(AttendanceCorrection.employee_id == p.employee_id,
                                                       AttendanceCorrection.date == body.date,
                                                       AttendanceCorrection.status == "pending")):
        raise conflict("There is already a pending correction for that day")
    c = AttendanceCorrection(organization_id=p.org_id, employee_id=p.employee_id, date=body.date,
                             requested_check_in=datetime.combine(body.date, body.check_in) if body.check_in else None,
                             requested_check_out=datetime.combine(body.date, body.check_out) if body.check_out else None,
                             reason=body.reason)
    db.add(c)
    db.flush()
    e = db.get(Employee, p.employee_id)
    notify(db, p.org_id, [user_for_employee(db, e.manager_id)], "approval_request",
           f"Attendance correction from {e.full_name}", f"{body.date:%d %b}: {body.reason[:120]}", "/attendance?tab=corrections")
    audit(db, p, "create", "attendance_correction", c.id, f"{e.employee_code} requested a correction for {body.date}")
    db.commit()
    return {"id": c.id}


@router.get("/corrections")
def list_corrections(view: Literal["mine", "approvals", "all"] = "mine", params: PageParams = Depends(),
                     p: Principal = Depends(require("attendance.self")), db: Session = Depends(get_db)) -> dict:
    stmt = scoped(AttendanceCorrection, p)
    if view == "mine":
        stmt = stmt.where(AttendanceCorrection.employee_id == (p.employee_id or -1))
    else:
        if not p.can_any("attendance.approve.team", "attendance.approve.org"):
            raise forbid()
        if not p.can("attendance.approve.org"):
            stmt = stmt.where(AttendanceCorrection.employee_id.in_(p.team_ids or {-1}))
        if view == "approvals":
            stmt = stmt.where(AttendanceCorrection.status == "pending",
                              AttendanceCorrection.employee_id != (p.employee_id or -1))
    items, total = paginate(db, stmt, params, {"date": AttendanceCorrection.date}, AttendanceCorrection.created_at.desc())
    people = employee_brief(db, {c.employee_id for c in items})
    emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_({c.employee_id for c in items} or {-1})))}
    step = domain.workflow_steps(db, p.org_id, "attendance_correction")[0]
    return {"items": [{"id": c.id, "employee": people.get(c.employee_id), "date": c.date,
                       "check_in": c.requested_check_in, "check_out": c.requested_check_out, "reason": c.reason,
                       "status": c.status, "decision_note": c.decision_note, "created_at": c.created_at,
                       "can_act": c.status == "pending" and domain.can_act(p, "attendance_correction", step, emps[c.employee_id])}
                      for c in items], "total": total, "page": params.page, "page_size": params.page_size}


class CorrectionDecision(BaseModel):
    approve: bool
    note: str | None = Field(None, max_length=300)


@router.post("/corrections/{cid}/decide")
def decide_correction(cid: int, body: CorrectionDecision, p: Principal = Depends(current_principal),
                      db: Session = Depends(get_db)) -> dict:
    c = get_or_404(db, AttendanceCorrection, cid, p, "Correction")
    if c.status != "pending":
        raise conflict(f"This correction is already {c.status}")
    e = db.get(Employee, c.employee_id)
    step = domain.workflow_steps(db, p.org_id, "attendance_correction")[0]
    if not domain.can_act(p, "attendance_correction", step, e):
        raise forbid("You can't approve this correction")
    if not body.approve and not (body.note or "").strip():
        raise bad("Add a short reason when rejecting")
    c.status, c.decided_by_user_id, c.decided_at, c.decision_note = ("approved" if body.approve else "rejected"), p.user_id, utcnow(), body.note
    if body.approve:
        a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.date == c.date))
        if a is None:
            a = Attendance(organization_id=p.org_id, employee_id=e.id, date=c.date)
            db.add(a)
        a.check_in = c.requested_check_in or a.check_in
        a.check_out = c.requested_check_out or a.check_out
        m = domain.compute_day(a.check_in, a.check_out, domain.shift_for(db, e))
        a.worked_minutes, a.late_minutes, a.overtime_minutes, a.status = m.worked, m.late, m.overtime, m.status
        a.source, a.note = "correction", f"Corrected: {c.reason[:200]}"
    db.add(ApprovalAction(organization_id=p.org_id, entity_type="attendance_correction", entity_id=c.id, step=1,
                          action="approved" if body.approve else "rejected", actor_user_id=p.user_id, comment=body.note))
    notify(db, p.org_id, [user_for_employee(db, e.id)], "approval_result",
           f"Attendance correction {'approved' if body.approve else 'rejected'}", f"{c.date:%d %b}", "/attendance")
    audit(db, p, "approve" if body.approve else "reject", "attendance_correction", c.id,
          f"{'Approved' if body.approve else 'Rejected'} attendance correction for {e.employee_code} on {c.date}")
    db.commit()
    return {"ok": True, "status": c.status}


# ------------------------------------------------------------------ shifts
class ShiftIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    start_time: time
    end_time: time
    grace_minutes: int = Field(10, ge=0, le=120)
    break_minutes: int = Field(60, ge=0, le=180)
    working_days: str = Field("Mon,Tue,Wed,Thu,Fri", pattern=r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)(,(Mon|Tue|Wed|Thu|Fri|Sat|Sun))*$")
    is_default: bool = False

    @model_validator(mode="after")
    def _order(self):
        if self.end_time <= self.start_time:
            raise ValueError("the shift must end after it starts (overnight shifts are not supported yet)")
        return self


@router.get("/shifts")
def shifts(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> list[dict]:
    counts = dict(db.execute(select(Employee.shift_id, func.count()).where(Employee.organization_id == p.org_id,
                                                                          Employee.status != "exited").group_by(Employee.shift_id)).all())
    return [{"id": s.id, "name": s.name, "start_time": s.start_time.strftime("%H:%M"), "end_time": s.end_time.strftime("%H:%M"),
             "grace_minutes": s.grace_minutes, "break_minutes": s.break_minutes, "working_days": s.working_days,
             "is_default": s.is_default, "employees": counts.get(s.id, 0)} for s in db.scalars(scoped(Shift, p).order_by(Shift.name))]


@router.post("/shifts", status_code=201)
def create_shift(body: ShiftIn, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(get_db)) -> dict:
    if db.scalar(scoped(Shift, p).where(Shift.name == body.name)):
        raise conflict("A shift with that name exists")
    if body.is_default:
        for s in db.scalars(scoped(Shift, p)):
            s.is_default = False
    s = Shift(organization_id=p.org_id, **body.model_dump())
    db.add(s)
    audit(db, p, "create", "shift", None, f"Created shift {body.name}")
    db.commit()
    return {"id": s.id}


@router.patch("/shifts/{sid}")
def update_shift(sid: int, body: ShiftIn, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(get_db)) -> dict:
    s = get_or_404(db, Shift, sid, p, "Shift")
    if body.is_default:
        for o in db.scalars(scoped(Shift, p)):
            o.is_default = False
    ch = apply_changes(s, body.model_dump())
    audit(db, p, "update", "shift", s.id, f"Updated shift {s.name}", ch)
    db.commit()
    return {"ok": True}


class AssignShift(BaseModel):
    employee_ids: list[int] = Field(min_length=1, max_length=500)
    shift_id: int


@router.post("/shifts/assign")
def assign_shift(body: AssignShift, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(get_db)) -> dict:
    get_or_404(db, Shift, body.shift_id, p, "Shift")
    n = 0
    for eid in body.employee_ids:
        e = get_or_404(db, Employee, eid, p, "Employee")
        e.shift_id = body.shift_id
        n += 1
    audit(db, p, "update", "shift_assignment", body.shift_id, f"Assigned {n} employee(s) to shift {body.shift_id}")
    db.commit()
    return {"ok": True, "updated": n}
