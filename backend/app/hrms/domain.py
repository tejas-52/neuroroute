"""Deterministic HR rules shared by the API, the seed and the payroll run.

Nothing here calls a model. Leave balances come from the ledger, attendance minutes from the
shift, approval chains from the configured workflow.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms.models import (ApprovalWorkflow, Attendance, Employee, Holiday, LeaveLedger, LeaveRequest, LeaveType,
                             Organization, Shift)
from app.hrms.rbac import Principal

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ------------------------------------------------------------------ calendar
def fiscal_year(d: date, start_month: int = 4) -> int:
    """The year in which the fiscal year containing d starts (FY 2026-27 -> 2026)."""
    return d.year if d.month >= start_month else d.year - 1


def fy_label(y: int) -> str:
    return f"FY {y}-{str(y + 1)[-2:]}"


def fy_bounds(y: int, start_month: int = 4) -> tuple[date, date]:
    start = date(y, start_month, 1)
    end = date(y + 1, start_month, 1) - timedelta(days=1)
    return start, end


def month_bounds(y: int, m: int) -> tuple[date, date]:
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def holidays_between(db: Session, org_id: int, start: date, end: date, branch_id: int | None = None) -> set[date]:
    rows = db.scalars(select(Holiday.date).where(Holiday.organization_id == org_id, Holiday.date >= start,
                                                 Holiday.date <= end, Holiday.is_optional.is_(False),
                                                 (Holiday.branch_id.is_(None)) | (Holiday.branch_id == branch_id))).all()
    return set(rows)


def working_days(start: date, end: date, holidays: set[date], weekdays: str = "Mon,Tue,Wed,Thu,Fri") -> list[date]:
    allowed = {WEEKDAYS.index(w.strip()) for w in weekdays.split(",") if w.strip() in WEEKDAYS}
    out, d = [], start
    while d <= end:
        if d.weekday() in allowed and d not in holidays:
            out.append(d)
        d += timedelta(days=1)
    return out


def shift_for(db: Session, emp: Employee) -> Shift | None:
    if emp.shift_id:
        return db.get(Shift, emp.shift_id)
    return db.scalar(select(Shift).where(Shift.organization_id == emp.organization_id, Shift.is_default.is_(True)))


# ------------------------------------------------------------------ attendance
@dataclass
class DayMinutes:
    worked: int
    late: int
    overtime: int
    status: str


def compute_day(check_in: datetime | None, check_out: datetime | None, shift: Shift | None) -> DayMinutes:
    """Worked, late and overtime minutes for one day from the shift. Times are local wall-clock times."""
    if check_in is None:
        return DayMinutes(0, 0, 0, "absent")
    start = shift.start_time if shift else time(9, 30)
    end = shift.end_time if shift else time(18, 30)
    grace = shift.grace_minutes if shift else 10
    brk = shift.break_minutes if shift else 60
    day = check_in.date()
    s_dt, e_dt = datetime.combine(day, start), datetime.combine(day, end)
    ci = check_in.replace(tzinfo=None)
    late = max(0, int((ci - s_dt).total_seconds() // 60))
    late = late if late > grace else 0
    if check_out is None:
        return DayMinutes(0, late, 0, "present")
    co = check_out.replace(tzinfo=None)
    span = max(0, int((co - ci).total_seconds() // 60))
    worked = max(0, span - brk) if span > 5 * 60 else span
    scheduled = max(0, int((e_dt - s_dt).total_seconds() // 60) - brk)
    overtime = max(0, worked - scheduled)
    overtime = overtime if overtime >= 30 else 0  # under 30 minutes is not counted as overtime
    status = "half_day" if worked < scheduled / 2 else "present"
    return DayMinutes(worked, late, overtime, status)


# ------------------------------------------------------------------ leave
def leave_days(db: Session, emp: Employee, start: date, end: date, half_day: bool) -> Decimal:
    shift = shift_for(db, emp)
    days = working_days(start, end, holidays_between(db, emp.organization_id, start, end, emp.branch_id),
                        shift.working_days if shift else "Mon,Tue,Wed,Thu,Fri")
    if half_day:
        return Decimal("0.5") if days else Decimal("0")
    return Decimal(len(days))


def balance(db: Session, employee_id: int, leave_type_id: int, year: int) -> dict[str, Decimal]:
    """Ledger balance plus what is waiting for approval. available = ledger total − pending."""
    rows = db.execute(select(LeaveLedger.entry_type, func.coalesce(func.sum(LeaveLedger.days), 0))
                      .where(LeaveLedger.employee_id == employee_id, LeaveLedger.leave_type_id == leave_type_id,
                             LeaveLedger.year == year).group_by(LeaveLedger.entry_type)).all()
    by = {k: Decimal(str(v)) for k, v in rows}
    credited = sum((v for k, v in by.items() if k in ("opening", "accrual", "carry_forward", "adjustment")), Decimal(0))
    used = -(by.get("debit", Decimal(0)) + by.get("reversal", Decimal(0)))
    lapsed = -by.get("lapse", Decimal(0))
    ledger_total = sum(by.values(), Decimal(0))
    pending = db.scalar(select(func.coalesce(func.sum(LeaveRequest.days), 0)).where(
        LeaveRequest.employee_id == employee_id, LeaveRequest.leave_type_id == leave_type_id,
        LeaveRequest.status == "pending")) or 0
    pending = Decimal(str(pending))
    return {"credited": credited, "used": used, "lapsed": lapsed, "pending": pending, "balance": ledger_total,
            "available": ledger_total - pending}


def balances_for(db: Session, emp: Employee, year: int) -> list[dict[str, Any]]:
    types = db.scalars(select(LeaveType).where(LeaveType.organization_id == emp.organization_id,
                                               LeaveType.is_active.is_(True)).order_by(LeaveType.id)).all()
    out = []
    for t in types:
        if t.applies_to_gender and emp.gender and t.applies_to_gender.lower() != emp.gender.lower():
            continue
        b = balance(db, emp.id, t.id, year)
        out.append({"leave_type_id": t.id, "code": t.code, "name": t.name, "is_paid": t.is_paid, "color": t.color,
                    "annual_quota": t.annual_quota, **b})
    return out


def validate_leave(db: Session, emp: Employee, lt: LeaveType, start: date, end: date, half_day: bool, today: date,
                   exclude_request_id: int | None = None) -> tuple[Decimal, list[str]]:
    """Returns (days, problems). Problems block submission; they are written for the employee."""
    problems: list[str] = []
    if end < start:
        problems.append("The end date is before the start date.")
        return Decimal(0), problems
    if half_day and start != end:
        problems.append("A half day must start and end on the same date.")
    if half_day and not lt.allow_half_day:
        problems.append(f"{lt.name} can't be taken as a half day.")
    if lt.applies_to_gender and emp.gender and lt.applies_to_gender.lower() != emp.gender.lower():
        problems.append(f"{lt.name} isn't available for this employee.")
    days = leave_days(db, emp, start, end, half_day)
    if days <= 0:
        problems.append("The selected dates are all weekends or holidays.")
    if lt.max_consecutive_days and days > lt.max_consecutive_days:
        problems.append(f"{lt.name} allows at most {lt.max_consecutive_days} days in one request.")
    if lt.min_notice_days and days >= 3 and (start - today).days < lt.min_notice_days and start >= today:
        problems.append(f"{lt.name} of 3 or more days needs {lt.min_notice_days} days' notice.")
    overlap = db.scalar(select(func.count()).select_from(LeaveRequest).where(
        LeaveRequest.employee_id == emp.id, LeaveRequest.status.in_(("pending", "approved")),
        LeaveRequest.start_date <= end, LeaveRequest.end_date >= start,
        LeaveRequest.id != (exclude_request_id or -1)))
    if overlap:
        problems.append("These dates overlap another pending or approved leave request.")
    org = db.get(Organization, emp.organization_id)
    year = fiscal_year(start, org.fiscal_year_start_month if org else 4)
    if lt.is_paid and not lt.allow_negative and lt.accrual != "none":
        b = balance(db, emp.id, lt.id, year)
        if days > b["available"]:
            problems.append(f"Not enough {lt.name} balance: {b['available']:g} day(s) available, {days:g} requested.")
    return days, problems


# ------------------------------------------------------------------ approvals
DEFAULT_WORKFLOWS: dict[str, dict[str, Any]] = {
    "leave": {"name": "Leave approval", "steps": [
        {"approver": "manager", "label": "Reporting manager"},
        {"approver": "hr", "label": "HR", "min_days": 5}]},
    "attendance_correction": {"name": "Attendance correction", "steps": [{"approver": "manager", "label": "Reporting manager"}]},
    "exit": {"name": "Resignation", "steps": [{"approver": "manager", "label": "Reporting manager"},
                                              {"approver": "hr", "label": "HR"}]},
}
ORG_APPROVE = {"leave": "leave.approve.org", "attendance_correction": "attendance.approve.org", "exit": "onboarding.manage"}
TEAM_APPROVE = {"leave": "leave.approve.team", "attendance_correction": "attendance.approve.team", "exit": "employee.read.team"}


def workflow_steps(db: Session, org_id: int, entity_type: str, days: Decimal | None = None) -> list[dict[str, Any]]:
    wf = db.scalar(select(ApprovalWorkflow).where(ApprovalWorkflow.organization_id == org_id,
                                                  ApprovalWorkflow.entity_type == entity_type,
                                                  ApprovalWorkflow.is_active.is_(True)))
    steps = wf.steps if wf else DEFAULT_WORKFLOWS[entity_type]["steps"]
    return [s for s in steps if not (s.get("min_days") and days is not None and days < Decimal(str(s["min_days"])))]


def can_act(p: Principal, entity_type: str, step: dict[str, Any], subject: Employee) -> bool:
    """May this principal approve the current step for this employee's request? Never their own."""
    if p.is_self(subject.id):
        return False
    org_perm = ORG_APPROVE[entity_type]
    if step.get("approver") == "manager":
        if p.employee_id is not None and subject.manager_id == p.employee_id:
            return p.can(TEAM_APPROVE[entity_type]) or p.can(org_perm)
        # no manager on record, or HR stepping in: the org-level approver may act
        return p.can(org_perm)
    return p.can(org_perm)


def step_label(steps: list[dict[str, Any]], current: int) -> str | None:
    return steps[current - 1].get("label") if 0 < current <= len(steps) else None


def is_on_leave(db: Session, employee_id: int, d: date) -> bool:
    return bool(db.scalar(select(func.count()).select_from(LeaveRequest).where(
        LeaveRequest.employee_id == employee_id, LeaveRequest.status == "approved",
        LeaveRequest.start_date <= d, LeaveRequest.end_date >= d)))


def attendance_for_month(db: Session, employee_id: int, y: int, m: int) -> list[Attendance]:
    start, end = month_bounds(y, m)
    return list(db.scalars(select(Attendance).where(Attendance.employee_id == employee_id, Attendance.date >= start,
                                                    Attendance.date <= end).order_by(Attendance.date)).all())
