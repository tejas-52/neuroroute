"""Reports and analytics. Each report is a live query with a CSV export of the same rows."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Callable

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import audit, bad, forbid, scoped, today
from app.hrms.db import get_db
from app.hrms.models import (Application, Attendance, Branch, Candidate, Department, Designation, Employee, JobPosting,
                             LeaveRequest, LeaveType, PayrollRun, Payslip)
from app.hrms.rbac import Principal
from app.hrms.security import require

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


def _depts(db: Session, p: Principal) -> dict[int, str]:
    return dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == p.org_id)).all())


def r_headcount(db: Session, p: Principal, start: date, end: date) -> dict[str, Any]:
    depts = _depts(db, p)
    emps = db.scalars(scoped(Employee, p)).all()
    rows = []
    for did, name in sorted(depts.items(), key=lambda x: x[1]):
        es = [e for e in emps if e.department_id == did]
        hc_end = sum(1 for e in es if e.join_date <= end and (e.exit_date is None or e.exit_date > end))
        hc_start = sum(1 for e in es if e.join_date <= start and (e.exit_date is None or e.exit_date > start))
        j = sum(1 for e in es if start <= e.join_date <= end)
        l = sum(1 for e in es if e.exit_date and start <= e.exit_date <= end)
        avg = (hc_start + hc_end) / 2 or 1
        rows.append({"department": name, "headcount_start": hc_start, "joiners": j, "leavers": l, "headcount_end": hc_end,
                     "attrition_pct": round(100 * l / avg, 1),
                     "probation": sum(1 for e in es if e.status == "probation"),
                     "female_pct": round(100 * sum(1 for e in es if e.status != "exited" and e.gender == "Female") /
                                         max(1, sum(1 for e in es if e.status != "exited")), 1)})
    return {"title": "Headcount, joiners and leavers by department", "rows": rows,
            "columns": ["department", "headcount_start", "joiners", "leavers", "headcount_end", "attrition_pct", "probation", "female_pct"]}


def r_employees(db: Session, p: Principal, start: date, end: date) -> dict[str, Any]:
    if not p.can("employee.read.org"):
        raise forbid()
    depts = _depts(db, p)
    desig = dict(db.execute(select(Designation.id, Designation.title).where(Designation.organization_id == p.org_id)).all())
    br = dict(db.execute(select(Branch.id, Branch.name).where(Branch.organization_id == p.org_id)).all())
    rows = [{"employee_id": e.employee_code, "name": e.full_name, "department": depts.get(e.department_id),
             "designation": desig.get(e.designation_id), "branch": br.get(e.branch_id), "status": e.status,
             "employment_type": e.employment_type, "join_date": e.join_date, "tenure_months": ((e.exit_date or today()) - e.join_date).days // 30}
            for e in db.scalars(scoped(Employee, p).order_by(Employee.employee_code))]
    return {"title": "Employee register", "rows": rows,
            "columns": ["employee_id", "name", "department", "designation", "branch", "status", "employment_type", "join_date", "tenure_months"]}


def r_attendance(db: Session, p: Principal, start: date, end: date) -> dict[str, Any]:
    depts = _depts(db, p)
    emp_dept = dict(db.execute(select(Employee.id, Employee.department_id).where(Employee.organization_id == p.org_id)).all())
    agg: dict[str, dict[str, float]] = {}
    for eid, st, late, ot, worked in db.execute(select(Attendance.employee_id, Attendance.status, Attendance.late_minutes,
                                                       Attendance.overtime_minutes, Attendance.worked_minutes).where(
            Attendance.organization_id == p.org_id, Attendance.date >= start, Attendance.date <= end)):
        d = depts.get(emp_dept.get(eid), "—")
        a = agg.setdefault(d, {"records": 0, "present": 0, "absent": 0, "on_leave": 0, "late": 0, "overtime_h": 0, "worked_h": 0})
        a["records"] += 1
        a["present"] += 1 if st == "present" else 0.5 if st == "half_day" else 0
        a["absent"] += st == "absent"
        a["on_leave"] += st == "on_leave"
        a["late"] += 1 if late else 0
        a["overtime_h"] += ot / 60
        a["worked_h"] += worked / 60
    rows = [{"department": k, "attendance_pct": round(100 * v["present"] / max(1, v["records"] - v["on_leave"]), 1),
             "absent_days": int(v["absent"]), "leave_days": int(v["on_leave"]), "late_arrivals": int(v["late"]),
             "late_pct": round(100 * v["late"] / max(1, v["present"]), 1), "overtime_hours": round(v["overtime_h"], 1),
             "avg_hours_per_day": round(v["worked_h"] / max(1, v["present"]), 2)} for k, v in sorted(agg.items())]
    return {"title": "Attendance by department", "rows": rows,
            "columns": ["department", "attendance_pct", "absent_days", "leave_days", "late_arrivals", "late_pct", "overtime_hours", "avg_hours_per_day"]}


def r_leave(db: Session, p: Principal, start: date, end: date) -> dict[str, Any]:
    types = {t.id: t.name for t in db.scalars(scoped(LeaveType, p))}
    depts = _depts(db, p)
    emp_dept = dict(db.execute(select(Employee.id, Employee.department_id).where(Employee.organization_id == p.org_id)).all())
    agg: dict[tuple[str, str], dict[str, float]] = {}
    for r in db.scalars(scoped(LeaveRequest, p).where(LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)):
        k = (depts.get(emp_dept.get(r.employee_id), "—"), types.get(r.leave_type_id, "?"))
        a = agg.setdefault(k, {"requests": 0, "approved_days": 0, "pending": 0, "rejected": 0})
        a["requests"] += 1
        a["approved_days"] += float(r.days) if r.status == "approved" else 0
        a["pending"] += r.status == "pending"
        a["rejected"] += r.status == "rejected"
    rows = [{"department": d, "leave_type": t, **{k: (round(v, 1) if isinstance(v, float) else v) for k, v in a.items()}}
            for (d, t), a in sorted(agg.items())]
    return {"title": "Leave by department and type", "rows": rows,
            "columns": ["department", "leave_type", "requests", "approved_days", "pending", "rejected"]}


def r_payroll(db: Session, p: Principal, start: date, end: date) -> dict[str, Any]:
    if not p.can("reports.payroll"):
        raise forbid("Payroll reports need payroll access")
    depts = _depts(db, p)
    emp_dept = dict(db.execute(select(Employee.id, Employee.department_id).where(Employee.organization_id == p.org_id)).all())
    runs = db.scalars(scoped(PayrollRun, p).where(PayrollRun.status.in_(("approved", "locked", "calculated")))).all()
    runs = [r for r in runs if start <= date(r.year, r.month, 1) <= end]
    rows = []
    for r in sorted(runs, key=lambda x: (x.year, x.month)):
        agg: dict[str, dict[str, Decimal]] = {}
        for s in db.scalars(select(Payslip).where(Payslip.run_id == r.id)):
            a = agg.setdefault(depts.get(emp_dept.get(s.employee_id), "—"), {"employees": Decimal(0), "gross": Decimal(0),
                                                                            "deductions": Decimal(0), "net": Decimal(0),
                                                                            "employer_cost": Decimal(0)})
            a["employees"] += 1
            a["gross"] += s.gross
            a["deductions"] += s.total_deductions
            a["net"] += s.net_pay
            a["employer_cost"] += s.gross + s.employer_contributions
        for d, a in sorted(agg.items()):
            rows.append({"month": f"{date(r.year, r.month, 1):%b %Y}", "status": r.status, "department": d,
                         **{k: (int(v) if k == "employees" else v) for k, v in a.items()}})
    return {"title": "Payroll cost by month and department", "rows": rows,
            "columns": ["month", "status", "department", "employees", "gross", "deductions", "net", "employer_cost"]}


def r_recruitment(db: Session, p: Principal, start: date, end: date) -> dict[str, Any]:
    if not p.can("recruitment.read"):
        raise forbid()
    rows = []
    for j in db.scalars(scoped(JobPosting, p).order_by(JobPosting.posted_at.desc())):
        st = dict(db.execute(select(Application.stage, func.count()).where(Application.job_id == j.id).group_by(Application.stage)).all())
        total = sum(st.values())
        rows.append({"job": j.title, "status": j.status, "openings": j.openings, "applicants": total,
                     "screening": st.get("screening", 0), "interview": st.get("interview", 0), "offer": st.get("offer", 0),
                     "hired": st.get("hired", 0), "rejected": st.get("rejected", 0),
                     "days_open": (today() - j.posted_at).days if j.posted_at else None})
    return {"title": "Recruitment pipeline by job", "rows": rows,
            "columns": ["job", "status", "openings", "applicants", "screening", "interview", "offer", "hired", "rejected", "days_open"]}


REPORTS: dict[str, tuple[str, str, Callable]] = {
    "headcount": ("Headcount & attrition", "reports.read", r_headcount),
    "employees": ("Employee register", "employee.read.org", r_employees),
    "attendance": ("Attendance", "reports.read", r_attendance),
    "leave": ("Leave", "reports.read", r_leave),
    "payroll": ("Payroll cost", "reports.payroll", r_payroll),
    "recruitment": ("Recruitment", "recruitment.read", r_recruitment),
}


def _restricted_to_team(p: Principal) -> bool:
    return not p.can("employee.read.org")


@router.get("")
def catalogue(p: Principal = Depends(require("reports.read")), db: Session = Depends(get_db)) -> list[dict]:
    team_only = _restricted_to_team(p)
    return [{"key": k, "title": t, "available": p.can(perm) and (not team_only or k == "recruitment"),
             "reason": None if p.can(perm) and (not team_only or k == "recruitment") else
             ("Organisation-wide reports need HR or admin access" if p.can(perm) else "Your role doesn't include this report")}
            for k, (t, perm, _) in REPORTS.items()]


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or today()
    start = start or (end - timedelta(days=90))
    if start > end:
        raise bad("Start is after end")
    if (end - start).days > 800:
        raise bad("Choose a range of up to two years")
    return start, end


def _run(key: str, p: Principal, db: Session, start: date | None, end: date | None) -> dict[str, Any]:
    if key not in REPORTS:
        raise bad("Unknown report")
    title, perm, fn = REPORTS[key]
    if not p.can(perm):
        raise forbid()
    if _restricted_to_team(p) and key not in ("recruitment",):
        raise forbid("Organisation-wide reports need HR or admin access")
    s, e = _range(start, end)
    out = fn(db, p, s, e)
    out.update(key=key, start=s, end=e)
    return out


@router.get("/{key}")
def report(key: str, start: date | None = None, end: date | None = None, p: Principal = Depends(require("reports.read")),
           db: Session = Depends(get_db)) -> dict:
    return _run(key, p, db, start, end)


@router.get("/{key}/csv")
def report_csv(key: str, start: date | None = None, end: date | None = None, p: Principal = Depends(require("reports.read")),
               db: Session = Depends(get_db)) -> StreamingResponse:
    out = _run(key, p, db, start, end)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c.replace("_", " ").title() for c in out["columns"]])
    for r in out["rows"]:
        w.writerow([r.get(c, "") for c in out["columns"]])
    audit(db, p, "export", "report", key, f"Exported report {key} ({out['start']}..{out['end']})")
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{key}_{out["start"]}_{out["end"]}.csv"'})
