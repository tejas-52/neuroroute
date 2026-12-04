"""Role-aware dashboard. Every number is a live query; sections appear only with the right permission."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import employee_brief, scoped, today
from app.hrms.db import get_db
from app.hrms.models import (Announcement, Application, Attendance, AttendanceCorrection, ChecklistTask, Department, Employee,
                             ExitRequest, Holiday, Interview, JobPosting, LeaveRequest, Offer, PayrollRun, Payslip,
                             PerformanceGoal, Enrollment, Course, Notification)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal

router = APIRouter(prefix="/api/v1", tags=["dashboard"])
CURRENT = ("active", "probation", "notice")


def _count(db: Session, stmt) -> int:
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0


def workforce(db: Session, p: Principal) -> dict[str, Any]:
    t = today()
    emps = db.scalars(scoped(Employee, p)).all()
    current = [e for e in emps if e.status in CURRENT and e.join_date <= t]
    fy = domain.fiscal_year(t)
    fy_start, _ = domain.fy_bounds(fy)
    exits_fy = [e for e in emps if e.exit_date and fy_start <= e.exit_date <= t]
    avg_hc = max(1, len(current))
    depts = dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == p.org_id)).all())
    by_dept: dict[str, int] = {}
    for e in current:
        by_dept[depts.get(e.department_id, "—")] = by_dept.get(depts.get(e.department_id, "—"), 0) + 1
    trend = []
    m = date(t.year, t.month, 1)
    for _ in range(12):
        end = (m.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        hc = sum(1 for e in emps if e.join_date <= end and (e.exit_date is None or e.exit_date > end))
        joins = sum(1 for e in emps if m <= e.join_date <= end)
        exits = sum(1 for e in emps if e.exit_date and m <= e.exit_date <= end)
        trend.append({"month": m.strftime("%b %y"), "headcount": hc, "joiners": joins, "leavers": exits})
        m = (m - timedelta(days=1)).replace(day=1)
    trend.reverse()
    tenure = {"< 6 months": 0, "6–12 months": 0, "1–2 years": 0, "2+ years": 0}
    for e in current:
        d = (t - e.join_date).days
        tenure["< 6 months" if d < 183 else "6–12 months" if d < 365 else "1–2 years" if d < 730 else "2+ years"] += 1
    gender: dict[str, int] = {}
    for e in current:
        gender[e.gender or "Not stated"] = gender.get(e.gender or "Not stated", 0) + 1
    return {
        "total": len([e for e in emps if e.status != "exited"]),
        "active": sum(1 for e in current if e.status == "active"),
        "probation": sum(1 for e in current if e.status == "probation"),
        "notice": sum(1 for e in current if e.status == "notice"),
        "inactive": sum(1 for e in emps if e.status == "inactive"),
        "exited_fy": len(exits_fy),
        "new_joiners_30d": sum(1 for e in emps if t - timedelta(days=30) <= e.join_date <= t),
        "joining_soon": [employee_brief(db, {e.id})[e.id] | {"join_date": e.join_date}
                         for e in emps if t < e.join_date <= t + timedelta(days=30)],
        "attrition_fy_pct": round(100 * len(exits_fy) / avg_hc, 1),
        "by_department": [{"name": k, "value": v} for k, v in sorted(by_dept.items(), key=lambda x: -x[1])],
        "trend": trend, "tenure": [{"name": k, "value": v} for k, v in tenure.items()],
        "gender": [{"name": k, "value": v} for k, v in gender.items()],
        "work_mode": [{"name": k.title(), "value": sum(1 for e in current if e.work_mode == k)} for k in ("office", "hybrid", "remote")],
    }


def attendance_today(db: Session, p: Principal, ids: set[int] | None) -> dict[str, Any]:
    t = today()
    q = scoped(Employee, p).where(Employee.status.in_(CURRENT), Employee.join_date <= t)
    if ids is not None:
        q = q.where(Employee.id.in_(ids or {-1}))
    emp_ids = set(db.scalars(q.with_only_columns(Employee.id)))
    recs = db.scalars(select(Attendance).where(Attendance.date == t, Attendance.employee_id.in_(emp_ids or {-1}))).all()
    on_leave = set(db.scalars(select(LeaveRequest.employee_id).where(
        LeaveRequest.organization_id == p.org_id, LeaveRequest.status == "approved", LeaveRequest.start_date <= t,
        LeaveRequest.end_date >= t, LeaveRequest.employee_id.in_(emp_ids or {-1}))))
    checked = {a.employee_id for a in recs if a.check_in}
    holiday = bool(domain.holidays_between(db, p.org_id, t, t)) or t.weekday() >= 5
    # last 14 days attendance rate
    start = t - timedelta(days=20)
    days = domain.working_days(start, t - timedelta(days=1), domain.holidays_between(db, p.org_id, start, t))[-14:]
    rate = []
    for d in days:
        pres = _count(db, select(Attendance.id).where(Attendance.date == d, Attendance.employee_id.in_(emp_ids or {-1}),
                                                      Attendance.status.in_(("present", "half_day"))))
        exp = _count(db, select(Employee.id).where(Employee.id.in_(emp_ids or {-1}), Employee.join_date <= d))
        rate.append({"date": d.strftime("%d %b"), "rate": round(100 * pres / exp, 1) if exp else 0})
    return {"headcount": len(emp_ids), "checked_in": len(checked), "on_leave": len(on_leave),
            "late": sum(1 for a in recs if a.late_minutes), "not_in": max(0, len(emp_ids) - len(checked) - len(on_leave)),
            "non_working_day": holiday, "trend": rate}


@router.get("/dashboard")
def dashboard(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    t = today()
    out: dict[str, Any] = {"today": t, "sections": []}
    org_view = p.can("employee.read.org")
    team_view = bool(p.team_ids) and p.can("employee.read.team")

    # ---- approvals waiting for me
    appr: dict[str, int] = {}
    if p.can_any("leave.approve.team", "leave.approve.org"):
        q = scoped(LeaveRequest, p).where(LeaveRequest.status == "pending", LeaveRequest.employee_id != (p.employee_id or -1))
        if not p.can("leave.approve.org"):
            q = q.where(LeaveRequest.employee_id.in_(p.team_ids or {-1}), LeaveRequest.current_step == 1)
        appr["leave"] = _count(db, q)
    if p.can_any("attendance.approve.team", "attendance.approve.org"):
        q = scoped(AttendanceCorrection, p).where(AttendanceCorrection.status == "pending",
                                                  AttendanceCorrection.employee_id != (p.employee_id or -1))
        if not p.can("attendance.approve.org"):
            q = q.where(AttendanceCorrection.employee_id.in_(p.team_ids or {-1}))
        appr["attendance_corrections"] = _count(db, q)
    if p.can("payroll.approve"):
        appr["payroll"] = _count(db, scoped(PayrollRun, p).where(PayrollRun.status == "calculated",
                                                                 PayrollRun.prepared_by_user_id != p.user_id))
    if p.can("onboarding.manage"):
        appr["exits"] = _count(db, scoped(ExitRequest, p).where(ExitRequest.status == "submitted"))
    if p.can("recruitment.manage"):
        appr["offers"] = _count(db, scoped(Offer, p).where(Offer.status == "pending_approval"))
    out["approvals"] = appr

    if org_view:
        out["sections"].append("workforce")
        out["workforce"] = workforce(db, p)
        out["attendance"] = attendance_today(db, p, None)
    elif team_view:
        out["sections"].append("team")
        team = db.scalars(scoped(Employee, p).where(Employee.id.in_(p.team_ids))).all()
        out["team"] = {"size": len([e for e in team if e.status in CURRENT]),
                       "members": [employee_brief(db, {e.id})[e.id] | {"status": e.status} for e in team if e.status in CURRENT][:12]}
        out["attendance"] = attendance_today(db, p, p.team_ids)
    if org_view or team_view or p.can("leave.read.org"):
        scope = None if p.can("leave.read.org") else p.team_ids
        q = scoped(LeaveRequest, p).where(LeaveRequest.status == "approved", LeaveRequest.end_date >= t,
                                          LeaveRequest.start_date <= t + timedelta(days=14))
        if scope is not None:
            q = q.where(LeaveRequest.employee_id.in_(scope or {-1}))
        upcoming = db.scalars(q.order_by(LeaveRequest.start_date).limit(12)).all()
        people = employee_brief(db, {r.employee_id for r in upcoming})
        by_type = db.execute(select(LeaveRequest.leave_type_id, func.sum(LeaveRequest.days)).where(
            LeaveRequest.organization_id == p.org_id, LeaveRequest.status == "approved",
            LeaveRequest.start_date >= domain.fy_bounds(domain.fiscal_year(t))[0]).group_by(LeaveRequest.leave_type_id)).all()
        from app.hrms.models import LeaveType
        names = dict(db.execute(select(LeaveType.id, LeaveType.name).where(LeaveType.organization_id == p.org_id)).all())
        out["leave"] = {"upcoming": [{"employee": people.get(r.employee_id), "start": r.start_date, "end": r.end_date,
                                      "days": r.days} for r in upcoming],
                        "by_type_fy": [{"name": names.get(k, "?"), "value": float(v or 0)} for k, v in by_type] if org_view else []}
    if p.can("recruitment.read"):
        out["sections"].append("recruitment")
        stages = dict(db.execute(select(Application.stage, func.count()).where(Application.organization_id == p.org_id)
                                 .group_by(Application.stage)).all())
        out["recruitment"] = {
            "open_jobs": _count(db, scoped(JobPosting, p).where(JobPosting.status == "open")),
            "open_positions": db.scalar(select(func.coalesce(func.sum(JobPosting.openings), 0)).where(
                JobPosting.organization_id == p.org_id, JobPosting.status == "open")) or 0,
            "active_candidates": sum(v for k, v in stages.items() if k in ("applied", "screening", "interview", "offer")),
            "interviews_7d": _count(db, scoped(Interview, p).where(Interview.status == "scheduled",
                                                                   Interview.scheduled_at <= t + timedelta(days=7))),
            "offers_out": _count(db, scoped(Offer, p).where(Offer.status.in_(("approved", "sent")))),
            "funnel": [{"name": s.title(), "value": stages.get(s, 0)} for s in ("applied", "screening", "interview", "offer", "hired")],
        }
    if p.can("payroll.read"):
        out["sections"].append("payroll")
        runs = db.scalars(scoped(PayrollRun, p).order_by(PayrollRun.year.desc(), PayrollRun.month.desc()).limit(6)).all()
        out["payroll"] = {"runs": [{"id": r.id, "label": f"{date(r.year, r.month, 1):%b %Y}", "status": r.status,
                                    "net": r.total_net, "gross": r.total_gross, "employees": r.employee_count} for r in runs]}
    # ---- me
    if p.employee_id:
        e = db.get(Employee, p.employee_id)
        out["me"] = {"employee": employee_brief(db, {e.id})[e.id], "status": e.status, "join_date": e.join_date}
        a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.date == t))
        out["me"]["attendance"] = {"check_in": a.check_in if a else None, "check_out": a.check_out if a else None}
        y = domain.fiscal_year(t)
        out["me"]["balances"] = [{"name": b["name"], "available": b["available"], "code": b["code"]}
                                 for b in domain.balances_for(db, e, y) if b["code"] in ("earned", "casual_sick", "comp_off")]
        out["me"]["pending_requests"] = _count(db, scoped(LeaveRequest, p).where(LeaveRequest.employee_id == e.id,
                                                                                 LeaveRequest.status == "pending"))
        out["me"]["tasks"] = [{"id": x.id, "title": x.title, "due_date": x.due_date, "kind": x.kind}
                              for x in db.scalars(scoped(ChecklistTask, p).where(ChecklistTask.employee_id == e.id,
                                                                                 ChecklistTask.owner == "employee",
                                                                                 ChecklistTask.status == "pending"))]
        out["me"]["courses_due"] = [{"title": c.title, "due_date": en.due_date, "progress": en.progress_pct}
                                    for en, c in db.execute(select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id).where(
                                        Enrollment.employee_id == e.id, Enrollment.status != "completed", Course.is_mandatory.is_(True)))]
        out["me"]["goals"] = [{"title": g.title, "status": g.status} for g in db.scalars(
            scoped(PerformanceGoal, p).where(PerformanceGoal.employee_id == e.id).limit(5))]
        slip = db.execute(select(Payslip, PayrollRun).join(PayrollRun, PayrollRun.id == Payslip.run_id).where(
            Payslip.employee_id == e.id, PayrollRun.status == "locked").order_by(PayrollRun.year.desc(), PayrollRun.month.desc())).first()
        out["me"]["last_payslip"] = {"id": slip[0].id, "period": f"{date(slip[1].year, slip[1].month, 1):%B %Y}",
                                     "net_pay": slip[0].net_pay} if slip else None
    # ---- events: holidays, birthdays, anniversaries (next 30 days)
    events = [{"date": h.date, "type": "holiday", "title": h.name, "optional": h.is_optional}
              for h in db.scalars(scoped(Holiday, p).where(Holiday.date >= t, Holiday.date <= t + timedelta(days=45))
                                  .order_by(Holiday.date))]
    for e in db.scalars(scoped(Employee, p).where(Employee.status.in_(CURRENT))):
        for kind, base in (("birthday", e.date_of_birth), ("anniversary", e.join_date)):
            if not base:
                continue
            try:
                nxt = base.replace(year=t.year)
            except ValueError:
                nxt = base.replace(year=t.year, day=28)
            if nxt < t:
                nxt = nxt.replace(year=t.year + 1)
            if nxt <= t + timedelta(days=14) and (kind == "birthday" or nxt.year > base.year):
                events.append({"date": nxt, "type": kind, "title": e.full_name,
                               "detail": f"{nxt.year - base.year} year(s)" if kind == "anniversary" else None})
    out["events"] = sorted(events, key=lambda x: x["date"])[:14]
    from app.hrms.api.comms import visible_announcements
    out["announcements"] = [{"id": a.id, "title": a.title, "category": a.category, "publish_at": a.publish_at,
                             "is_pinned": a.is_pinned} for a in db.scalars(
        visible_announcements(db, p).order_by(Announcement.is_pinned.desc(), Announcement.publish_at.desc()).limit(4))]
    out["unread_notifications"] = _count(db, select(Notification.id).where(Notification.user_id == p.user_id,
                                                                           Notification.read_at.is_(None)))
    return out
