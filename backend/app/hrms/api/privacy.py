"""Personal data: a signed-in person downloads everything the HR system holds about them (subject access).

Only the asker's own rows are read. Internal fields (password hashes, storage keys, other people's notes on
unfinished reviews, payslips of runs that aren't released) are left out.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.hrms.common import audit, today
from app.hrms.db import get_db
from app.hrms.models import (AIRequestLog, Attendance, AttendanceCorrection, Certification, EmergencyContact, Employee,
                             EmployeeCompensation, EmployeeProfile, EmployeeSkill, EmploymentHistory, Enrollment, ExitRequest,
                             LeaveLedger, LeaveRequest, Notification, PayrollRun, Payslip, PerformanceGoal, PerformanceReview,
                             User, Document)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal

router = APIRouter(prefix="/api/v1/privacy", tags=["privacy"])

HIDDEN = {"password_hash", "storage_key", "sha256", "organization_id", "trace", "token_hash", "mfa_secret"}


def _plain(v: Any) -> Any:
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def _row(obj: Any, drop: set[str] = frozenset()) -> dict[str, Any]:
    skip = HIDDEN | set(drop)
    return {a.key.rstrip('_'): _plain(getattr(obj, a.key)) for a in inspect(obj).mapper.column_attrs if a.key.rstrip('_') not in skip}


def _all(db: Session, model: Any, *where: Any, drop: set[str] = frozenset()) -> list[dict[str, Any]]:
    return [_row(o, drop) for o in db.scalars(select(model).where(*where))]


@router.get("/my-data")
def my_data(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Response:
    u = db.get(User, p.user_id)
    out: dict[str, Any] = {"generated_on": today().isoformat(), "account": _row(u, {"failed_logins", "locked_until"})}
    eid = p.employee_id
    if eid is not None:
        e = db.get(Employee, eid)
        out["employee"] = _row(e)
        out["profile"] = _all(db, EmployeeProfile, EmployeeProfile.employee_id == eid)
        out["emergency_contacts"] = _all(db, EmergencyContact, EmergencyContact.employee_id == eid)
        out["employment_history"] = _all(db, EmploymentHistory, EmploymentHistory.employee_id == eid)
        out["compensation"] = _all(db, EmployeeCompensation, EmployeeCompensation.employee_id == eid)
        out["leave_requests"] = _all(db, LeaveRequest, LeaveRequest.employee_id == eid)
        out["leave_ledger"] = _all(db, LeaveLedger, LeaveLedger.employee_id == eid)
        out["attendance"] = _all(db, Attendance, Attendance.employee_id == eid)
        out["attendance_corrections"] = _all(db, AttendanceCorrection, AttendanceCorrection.employee_id == eid)
        out["payslips"] = [_row(s) | {"year": r.year, "month": r.month} for s, r in db.execute(
            select(Payslip, PayrollRun).join(PayrollRun, PayrollRun.id == Payslip.run_id)
            .where(Payslip.employee_id == eid, PayrollRun.status == "locked"))]
        out["goals"] = _all(db, PerformanceGoal, PerformanceGoal.employee_id == eid)
        out["reviews"] = [_row(r, set() if r.status == "completed" else {"manager_rating", "manager_comments", "recommendation"})
                          for r in db.scalars(select(PerformanceReview).where(PerformanceReview.employee_id == eid))]
        out["learning"] = _all(db, Enrollment, Enrollment.employee_id == eid)
        out["skills"] = _all(db, EmployeeSkill, EmployeeSkill.employee_id == eid)
        out["certifications"] = _all(db, Certification, Certification.employee_id == eid)
        out["exits"] = _all(db, ExitRequest, ExitRequest.employee_id == eid)
        out["documents"] = _all(db, Document, Document.employee_id == eid)
    out["notifications"] = _all(db, Notification, Notification.user_id == p.user_id)
    out["ai_questions"] = _all(db, AIRequestLog, AIRequestLog.user_id == p.user_id)
    audit(db, p, "export", "personal_data", p.user_id, "Downloaded own personal data")
    db.commit()
    body = json.dumps(out, indent=2, ensure_ascii=False, default=str)
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="my-data-{today().isoformat()}.json"', "Cache-Control": "private, no-store"})
