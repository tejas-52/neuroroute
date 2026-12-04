"""Employee directory, profiles, lifecycle and organisation lookups.

Visibility (enforced here, not in the UI):
- everyone with directory.read: name, code, title, department, branch, work email/phone, manager, status
  (active staff only);
- employee.read.team / .org: the job record (dates, type, history, documents list) of those employees;
- employee.personal.read or the employee themself: personal details (address, bank, ids masked), contacts;
- employee.salary.read or the employee themself: compensation.
"""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import (PageParams, apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404,
                             paginate, scoped, search_filter, today)
from app.hrms.db import get_db
from app.hrms.models import (Branch, ChecklistTask, ChecklistTemplate, Department, Designation, Document, EmergencyContact,
                             Employee, EmployeeCompensation, EmployeeProfile, EmploymentHistory, LeaveLedger, LeaveType,
                             Organization, SalaryStructure, Shift, User)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1", tags=["employees"])


def mask(v: str | None, keep: int = 4) -> str | None:
    if not v:
        return v
    return "•" * max(0, len(v) - keep) + v[-keep:]


def directory_row(e: Employee, lk: dict[str, dict[int, Any]], managers: dict[int, dict]) -> dict[str, Any]:
    return {
        "id": e.id, "code": e.employee_code, "name": e.full_name, "first_name": e.first_name, "last_name": e.last_name,
        "work_email": e.work_email, "work_phone": e.work_phone,
        "department": lk["dept"].get(e.department_id), "department_id": e.department_id,
        "designation": lk["desig"].get(e.designation_id), "designation_id": e.designation_id,
        "branch": lk["branch"].get(e.branch_id), "branch_id": e.branch_id, "status": e.status,
        "work_mode": e.work_mode, "manager": managers.get(e.manager_id), "manager_id": e.manager_id,
        "is_sample": e.is_sample,
    }


def lookups(db: Session, org_id: int) -> dict[str, dict[int, Any]]:
    return {
        "dept": dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == org_id)).all()),
        "desig": dict(db.execute(select(Designation.id, Designation.title).where(Designation.organization_id == org_id)).all()),
        "branch": dict(db.execute(select(Branch.id, Branch.name).where(Branch.organization_id == org_id)).all()),
        "shift": dict(db.execute(select(Shift.id, Shift.name).where(Shift.organization_id == org_id)).all()),
    }


def job_view_allowed(p: Principal, e: Employee) -> bool:
    return p.is_self(e.id) or p.may_see_employee("employee", e.id)


@router.get("/lookups")
def get_lookups(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    o = p.org_id
    return {
        "departments": [{"id": d.id, "name": d.name, "code": d.code} for d in db.scalars(scoped(Department, p).order_by(Department.name))],
        "designations": [{"id": d.id, "title": d.title, "level": d.level, "department_id": d.department_id}
                         for d in db.scalars(scoped(Designation, p).order_by(Designation.level.desc(), Designation.title))],
        "branches": [{"id": b.id, "name": b.name, "code": b.code} for b in db.scalars(scoped(Branch, p).order_by(Branch.name))],
        "shifts": [{"id": s.id, "name": s.name, "start": s.start_time.strftime("%H:%M"), "end": s.end_time.strftime("%H:%M")}
                   for s in db.scalars(scoped(Shift, p).order_by(Shift.name))],
        "leave_types": [{"id": t.id, "code": t.code, "name": t.name, "is_paid": t.is_paid, "color": t.color,
                         "allow_half_day": t.allow_half_day}
                        for t in db.scalars(scoped(LeaveType, p).where(LeaveType.is_active.is_(True)).order_by(LeaveType.id))],
        "people": [{"id": i, "name": f"{f} {l}", "code": c} for i, f, l, c in db.execute(
            select(Employee.id, Employee.first_name, Employee.last_name, Employee.employee_code)
            .where(Employee.organization_id == o, Employee.status != "exited").order_by(Employee.first_name)).all()],
        "structures": [{"id": s.id, "name": s.name} for s in db.scalars(scoped(SalaryStructure, p))]
        if p.can_any("employee.salary.read", "payroll.manage") else [],
    }


@router.get("/employees")
def list_employees(params: PageParams = Depends(), department_id: int | None = None, branch_id: int | None = None,
                   designation_id: int | None = None, status: str | None = Query(None, max_length=20),
                   scope: Literal["all", "team"] = "all", manager_id: int | None = None,
                   p: Principal = Depends(require("directory.read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    stmt = scoped(Employee, p)
    can_org = p.can("employee.read.org")
    if status and status != "all":
        if status == "exited" and not can_org:
            raise forbid("Only HR can list former employees")
        stmt = stmt.where(Employee.status == status)
    elif not (can_org and status == "all"):
        stmt = stmt.where(Employee.status != "exited")
    if scope == "team":
        stmt = stmt.where(Employee.id.in_(p.team_ids or {-1}))
    for col, val in ((Employee.department_id, department_id), (Employee.branch_id, branch_id),
                     (Employee.designation_id, designation_id), (Employee.manager_id, manager_id)):
        if val:
            stmt = stmt.where(col == val)
    f = search_filter(params.q, Employee.first_name, Employee.last_name, Employee.employee_code, Employee.work_email,
                      Employee.first_name + " " + Employee.last_name)
    if f is not None:
        stmt = stmt.where(f)
    items, total = paginate(db, stmt, params, {"name": Employee.first_name, "code": Employee.employee_code,
                                                "join_date": Employee.join_date, "status": Employee.status},
                            Employee.first_name.asc())
    lk = lookups(db, p.org_id)
    managers = employee_brief(db, {e.manager_id for e in items})
    rows = []
    for e in items:
        row = directory_row(e, lk, managers)
        if job_view_allowed(p, e):
            row.update(join_date=e.join_date, employment_type=e.employment_type, can_view_job=True)
        rows.append(row)
    return {"items": rows, "total": total, "page": params.page, "page_size": params.page_size}


@router.get("/employees/export")
def export_employees(p: Principal = Depends(require("employee.read.org")), db: Session = Depends(get_db)) -> StreamingResponse:
    lk = lookups(db, p.org_id)
    emps = db.scalars(scoped(Employee, p).order_by(Employee.employee_code)).all()
    mgr = employee_brief(db, {e.manager_id for e in emps})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Employee ID", "Name", "Work email", "Department", "Designation", "Branch", "Manager", "Status",
                 "Employment type", "Joined", "Exited", "Sample data"])
    for e in emps:
        w.writerow([e.employee_code, e.full_name, e.work_email, lk["dept"].get(e.department_id), lk["desig"].get(e.designation_id),
                    lk["branch"].get(e.branch_id), (mgr.get(e.manager_id) or {}).get("name"), e.status, e.employment_type,
                    e.join_date, e.exit_date or "", "yes" if e.is_sample else "no"])
    audit(db, p, "export", "employee", None, f"Exported {len(emps)} employee records")
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="employees.csv"'})


@router.get("/employees/{emp_id}")
def get_employee(emp_id: int, p: Principal = Depends(require("directory.read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    if e.status == "exited" and not p.can("employee.read.org") and not p.is_self(e.id):
        raise forbid()
    lk = lookups(db, p.org_id)
    managers = employee_brief(db, {e.manager_id})
    out: dict[str, Any] = directory_row(e, lk, managers)
    out["reports"] = [directory_row(r, lk, {}) for r in db.scalars(scoped(Employee, p).where(
        Employee.manager_id == e.id, Employee.status != "exited").order_by(Employee.first_name))]
    out["access"] = {"job": False, "personal": False, "salary": False, "edit": p.can("employee.write") and not p.is_self(e.id)}
    if job_view_allowed(p, e):
        out["access"]["job"] = True
        out.update(gender=e.gender, date_of_birth=e.date_of_birth if (p.is_self(e.id) or p.can("employee.personal.read")) else None,
                   employment_type=e.employment_type, join_date=e.join_date, probation_end_date=e.probation_end_date,
                   confirmation_date=e.confirmation_date, notice_period_days=e.notice_period_days, exit_date=e.exit_date,
                   exit_reason=e.exit_reason if p.can("employee.read.org") else None,
                   shift=lk["shift"].get(e.shift_id), shift_id=e.shift_id,
                   tenure_days=((e.exit_date or today()) - e.join_date).days)
        out["history"] = [{"date": h.effective_date, "type": h.event_type, "summary": h.summary, "from": h.from_value,
                           "to": h.to_value} for h in db.scalars(scoped(EmploymentHistory, p).where(
                               EmploymentHistory.employee_id == e.id).order_by(EmploymentHistory.effective_date.desc()))]
        docs = db.scalars(scoped(Document, p).where(Document.employee_id == e.id)).all()
        out["documents"] = [{"id": d.id, "title": d.title, "category": d.category, "expires_on": d.expires_on,
                             "updated_at": d.updated_at} for d in docs
                            if d.access_level in ("self", "everyone", "managers") or p.can("documents.manage")]
        y = domain.fiscal_year(today())
        out["leave_balances"] = [{"code": b["code"], "name": b["name"], "available": b["available"]}
                                 for b in domain.balances_for(db, e, y) if b["code"] in ("earned", "casual_sick", "comp_off")]
    if p.is_self(e.id) or p.can("employee.personal.read"):
        out["access"]["personal"] = True
        prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.employee_id == e.id))
        if prof:
            out["personal"] = {"personal_email": prof.personal_email, "personal_phone": prof.personal_phone,
                               "address_line": prof.address_line, "city": prof.city, "state": prof.state,
                               "postal_code": prof.postal_code, "country": prof.country, "marital_status": prof.marital_status,
                               "nationality": prof.nationality, "national_id": mask(prof.national_id),
                               "bank_name": prof.bank_name, "bank_account": mask(prof.bank_account), "bank_ifsc": prof.bank_ifsc}
        out["emergency_contacts"] = [{"id": c.id, "name": c.name, "relationship": c.relationship_, "phone": c.phone,
                                      "email": c.email, "is_primary": c.is_primary}
                                     for c in db.scalars(select(EmergencyContact).where(EmergencyContact.employee_id == e.id))]
        if not p.is_self(e.id):
            audit(db, p, "view_sensitive", "employee", e.id, f"Viewed personal details of {e.employee_code}")
            db.commit()
    if p.is_self(e.id) or p.can("employee.salary.read"):
        out["access"]["salary"] = True
        structures = dict(db.execute(select(SalaryStructure.id, SalaryStructure.name)
                                     .where(SalaryStructure.organization_id == p.org_id)).all())
        out["compensation"] = [{"id": c.id, "annual_ctc": c.annual_ctc, "structure": structures.get(c.structure_id),
                                "structure_id": c.structure_id, "effective_from": c.effective_from,
                                "effective_to": c.effective_to, "reason": c.reason}
                               for c in db.scalars(scoped(EmployeeCompensation, p).where(EmployeeCompensation.employee_id == e.id)
                                                   .order_by(EmployeeCompensation.effective_from.desc()))]
        if not p.is_self(e.id):
            audit(db, p, "view_sensitive", "compensation", e.id, f"Viewed salary of {e.employee_code}")
            db.commit()
    user = db.scalar(select(User).where(User.employee_id == e.id))
    out["has_login"] = user is not None
    return out


# ------------------------------------------------------------------ create / edit
class EmployeeIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    work_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    work_phone: str | None = Field(None, max_length=30)
    gender: Literal["Male", "Female", "Non-binary", "Prefer not to say"] | None = None
    date_of_birth: date | None = None
    department_id: int
    designation_id: int
    branch_id: int
    manager_id: int | None = None
    shift_id: int | None = None
    employment_type: Literal["full_time", "part_time", "contract", "intern"] = "full_time"
    work_mode: Literal["office", "hybrid", "remote"] = "office"
    join_date: date
    notice_period_days: int = Field(30, ge=0, le=180)
    employee_code: str | None = Field(None, max_length=20, pattern=r"^[A-Za-z0-9-]+$")
    annual_ctc: Decimal | None = Field(None, ge=0, le=100_000_000)
    structure_id: int | None = None
    start_onboarding: bool = True
    create_login: bool = True

    @field_validator("date_of_birth")
    @classmethod
    def _adult(cls, v: date | None) -> date | None:
        if v and (date.today() - v).days < 16 * 365:
            raise ValueError("employee must be at least 16 years old")
        return v


class EmployeeUpdate(BaseModel):
    first_name: str | None = Field(None, min_length=1, max_length=80)
    last_name: str | None = Field(None, min_length=1, max_length=80)
    work_email: str | None = Field(None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    work_phone: str | None = Field(None, max_length=30)
    gender: Literal["Male", "Female", "Non-binary", "Prefer not to say"] | None = None
    date_of_birth: date | None = None
    department_id: int | None = None
    designation_id: int | None = None
    branch_id: int | None = None
    manager_id: int | None = None
    shift_id: int | None = None
    employment_type: Literal["full_time", "part_time", "contract", "intern"] | None = None
    work_mode: Literal["office", "hybrid", "remote"] | None = None
    notice_period_days: int | None = Field(None, ge=0, le=180)


def _check_refs(db: Session, p: Principal, data: dict[str, Any], emp_id: int | None = None) -> None:
    for key, model in (("department_id", Department), ("designation_id", Designation), ("branch_id", Branch),
                       ("shift_id", Shift), ("manager_id", Employee)):
        if data.get(key) is not None:
            get_or_404(db, model, data[key], p, key.replace("_id", "").title())
    if emp_id and data.get("manager_id") == emp_id:
        raise bad("An employee can't be their own manager")
    if emp_id and data.get("manager_id"):  # no reporting cycles
        m, seen = db.get(Employee, data["manager_id"]), set()
        while m and m.manager_id and m.id not in seen:
            seen.add(m.id)
            if m.manager_id == emp_id:
                raise bad("That manager reports to this employee; it would create a reporting loop")
            m = db.get(Employee, m.manager_id)


def _next_code(db: Session, org_id: int) -> str:
    codes = db.scalars(select(Employee.employee_code).where(Employee.organization_id == org_id)).all()
    nums = [int(c.split("-")[-1]) for c in codes if c.split("-")[-1].isdigit()]
    prefix = codes[0].rsplit("-", 1)[0] if codes else "EMP"
    return f"{prefix}-{(max(nums) + 1 if nums else 1):03d}"


def start_onboarding(db: Session, p: Principal, e: Employee) -> int:
    tpl = db.scalar(scoped(ChecklistTemplate, p).where(ChecklistTemplate.kind == "onboarding",
                                                       ChecklistTemplate.is_default.is_(True)))
    if not tpl:
        return 0
    for t in tpl.tasks:
        db.add(ChecklistTask(organization_id=p.org_id, employee_id=e.id, kind="onboarding", title=t["title"],
                             category=t.get("category", "general"), owner=t.get("owner", "hr"),
                             due_date=e.join_date + timedelta(days=int(t.get("due_offset_days", 0)))))
    return len(tpl.tasks)


def create_employee_record(db: Session, p: Principal, body: EmployeeIn) -> Employee:
    data = body.model_dump()
    _check_refs(db, p, data)
    code = body.employee_code or _next_code(db, p.org_id)
    if db.scalar(scoped(Employee, p).where(Employee.employee_code == code)):
        raise conflict(f"Employee ID {code} is already used")
    if db.scalar(scoped(Employee, p).where(func.lower(Employee.work_email) == body.work_email.lower())) or \
            db.scalar(select(User).where(User.email == body.work_email.lower())):
        raise conflict("That work email is already used")
    e = Employee(organization_id=p.org_id, employee_code=code, first_name=body.first_name.strip(),
                 last_name=body.last_name.strip(), work_email=body.work_email.lower(), work_phone=body.work_phone,
                 gender=body.gender, date_of_birth=body.date_of_birth, department_id=body.department_id,
                 designation_id=body.designation_id, branch_id=body.branch_id, manager_id=body.manager_id,
                 shift_id=body.shift_id, employment_type=body.employment_type, work_mode=body.work_mode,
                 status="probation", join_date=body.join_date, probation_end_date=body.join_date + timedelta(days=180),
                 notice_period_days=body.notice_period_days)
    db.add(e)
    db.flush()
    db.add(EmployeeProfile(employee_id=e.id))
    db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=e.join_date, event_type="joined",
                             summary="Joined", recorded_by_user_id=p.user_id))
    if body.annual_ctc is not None:
        if not p.can_any("payroll.manage", "employee.salary.read"):
            raise forbid("You can't set salaries")
        st = body.structure_id or db.scalar(select(SalaryStructure.id).where(SalaryStructure.organization_id == p.org_id))
        get_or_404(db, SalaryStructure, st, p, "Salary structure")
        db.add(EmployeeCompensation(organization_id=p.org_id, employee_id=e.id, structure_id=st, annual_ctc=body.annual_ctc,
                                    effective_from=e.join_date, reason="Joining offer"))
    # initial leave credits for the current leave year (pro-rated casual/sick, first quarter of earned)
    org = db.get(Organization, p.org_id)
    y = domain.fiscal_year(e.join_date, org.fiscal_year_start_month)
    fy_start, _ = domain.fy_bounds(y, org.fiscal_year_start_month)
    for lt in db.scalars(scoped(LeaveType, p).where(LeaveType.accrual != "none")).all():
        months_left = 12 - ((e.join_date.year - fy_start.year) * 12 + e.join_date.month - fy_start.month)
        days = Decimal(max(1, months_left)) * lt.annual_quota / 12 if lt.accrual == "annual" else lt.annual_quota / 4
        db.add(LeaveLedger(organization_id=p.org_id, employee_id=e.id, leave_type_id=lt.id, year=y, entry_type="accrual",
                           days=days.quantize(Decimal("0.5")), note="Joining credit (pro-rated)", created_by_user_id=p.user_id))
    if body.create_login:
        from app.hrms.models import Role, UserRole
        from app.hrms.security import hash_password
        import secrets
        role = db.scalar(scoped(Role, p).where(Role.key == "employee"))
        u = User(organization_id=p.org_id, email=e.work_email, full_name=e.full_name,
                 password_hash=hash_password(secrets.token_urlsafe(18)), employee_id=e.id)
        u.roles = [UserRole(role_id=role.id)] if role else []
        db.add(u)
    if body.start_onboarding:
        start_onboarding(db, p, e)
    audit(db, p, "create", "employee", e.id, f"Created employee {code} {e.full_name}")
    return e


@router.post("/employees", status_code=201)
def create_employee(body: EmployeeIn, p: Principal = Depends(require("employee.write")), db: Session = Depends(get_db)) -> dict:
    e = create_employee_record(db, p, body)
    db.commit()
    return {"id": e.id, "code": e.employee_code}


@router.patch("/employees/{emp_id}")
def update_employee(emp_id: int, body: EmployeeUpdate, p: Principal = Depends(require("employee.write")),
                    db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    if p.is_self(e.id):
        raise forbid("Use 'My profile' to update your own details; job details are changed by HR")
    data = body.model_dump(exclude_unset=True)
    _check_refs(db, p, data, e.id)
    lk = lookups(db, p.org_id)
    before = {"department": lk["dept"].get(e.department_id), "designation": lk["desig"].get(e.designation_id),
              "manager_id": e.manager_id}
    changes = apply_changes(e, data)
    if "designation_id" in changes:
        db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=today(), event_type="promotion"
                                 if (db.get(Designation, e.designation_id).level > (db.get(Designation, changes["designation_id"][0]).level if changes["designation_id"][0] else 0)) else "role_change",
                                 summary=f"Designation changed to {lk['desig'].get(e.designation_id)}",
                                 from_value=before["designation"], to_value=lk["desig"].get(e.designation_id),
                                 recorded_by_user_id=p.user_id))
    if "department_id" in changes:
        db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=today(), event_type="transfer",
                                 summary=f"Moved to {lk['dept'].get(e.department_id)}", from_value=before["department"],
                                 to_value=lk["dept"].get(e.department_id), recorded_by_user_id=p.user_id))
    if changes:
        audit(db, p, "update", "employee", e.id, f"Updated {e.employee_code}: {', '.join(changes)}", changes)
    db.commit()
    return {"ok": True, "changed": list(changes)}


class LifecycleBody(BaseModel):
    action: Literal["confirm", "extend_probation", "start_notice", "exit", "reactivate", "deactivate"]
    effective_date: date
    note: str | None = Field(None, max_length=300)
    exit_reason: str | None = Field(None, max_length=200)


LIFECYCLE: dict[str, tuple[tuple[str, ...], str]] = {
    "confirm": (("probation",), "active"),
    "extend_probation": (("probation",), "probation"),
    "start_notice": (("active", "probation"), "notice"),
    "exit": (("notice", "active", "probation", "inactive"), "exited"),
    "reactivate": (("inactive", "exited"), "active"),
    "deactivate": (("active",), "inactive"),
}


@router.post("/employees/{emp_id}/lifecycle")
def lifecycle(emp_id: int, body: LifecycleBody, p: Principal = Depends(require("employee.write")),
              db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    if p.is_self(e.id):
        raise forbid("You can't change your own employment status")
    allowed_from, to = LIFECYCLE[body.action]
    if e.status not in allowed_from:
        raise bad(f"Can't {body.action.replace('_', ' ')} an employee whose status is {e.status}")
    old = e.status
    if body.action == "confirm":
        e.confirmation_date = body.effective_date
    elif body.action == "extend_probation":
        if body.effective_date <= (e.probation_end_date or e.join_date):
            raise bad("The new probation end date must be after the current one")
        e.probation_end_date = body.effective_date
    elif body.action == "exit":
        if body.effective_date < e.join_date:
            raise bad("The exit date can't be before the joining date")
        e.exit_date = body.effective_date
        e.exit_reason = body.exit_reason
        u = db.scalar(select(User).where(User.employee_id == e.id))
        if u and body.effective_date <= today():
            u.is_active = False
    elif body.action == "reactivate":
        e.exit_date = None
        u = db.scalar(select(User).where(User.employee_id == e.id))
        if u:
            u.is_active = True
    e.status = to
    db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=body.effective_date,
                             event_type={"confirm": "confirmed", "exit": "exit"}.get(body.action, "status_change"),
                             summary=body.note or body.action.replace("_", " ").capitalize(), from_value=old, to_value=to,
                             recorded_by_user_id=p.user_id))
    audit(db, p, body.action, "employee", e.id, f"{body.action.replace('_', ' ').capitalize()} {e.employee_code}",
          {"status": (old, to)})
    db.commit()
    return {"ok": True, "status": e.status}


# ------------------------------------------------------------------ self-service profile & contacts
class ProfileUpdate(BaseModel):
    personal_email: str | None = Field(None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    personal_phone: str | None = Field(None, max_length=30)
    address_line: str | None = Field(None, max_length=300)
    city: str | None = Field(None, max_length=80)
    state: str | None = Field(None, max_length=80)
    postal_code: str | None = Field(None, max_length=20)
    marital_status: Literal["Single", "Married", "Other"] | None = None
    work_phone: str | None = Field(None, max_length=30)


@router.patch("/employees/{emp_id}/personal")
def update_personal(emp_id: int, body: ProfileUpdate, p: Principal = Depends(current_principal),
                    db: Session = Depends(get_db)) -> dict:
    """Employees may update their own permitted personal fields; HR with personal access may update anyone's."""
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    if not (p.is_self(e.id) or (p.can("employee.personal.read") and p.can("employee.write"))):
        raise forbid()
    data = body.model_dump(exclude_unset=True)
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.employee_id == e.id)) or EmployeeProfile(employee_id=e.id)
    db.add(prof)
    changes = {}
    if "work_phone" in data:
        changes |= apply_changes(e, {"work_phone": data.pop("work_phone")})
    changes |= apply_changes(prof, data)
    if changes:
        audit(db, p, "update", "employee_profile", e.id, f"Updated personal details of {e.employee_code}",
              {k: ("…", "…") for k in changes})  # values not copied into the audit log
    db.commit()
    return {"ok": True, "changed": list(changes)}


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    relationship: str = Field(min_length=1, max_length=40)
    phone: str = Field(min_length=5, max_length=30)
    email: str | None = Field(None, max_length=200)
    is_primary: bool = False


def _contact_guard(p: Principal, e: Employee) -> None:
    if not (p.is_self(e.id) or (p.can("employee.personal.read") and p.can("employee.write"))):
        raise forbid()


@router.post("/employees/{emp_id}/emergency-contacts", status_code=201)
def add_contact(emp_id: int, body: ContactIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    _contact_guard(p, e)
    c = EmergencyContact(employee_id=e.id, name=body.name, relationship_=body.relationship, phone=body.phone,
                         email=body.email, is_primary=body.is_primary)
    db.add(c)
    audit(db, p, "create", "emergency_contact", e.id, f"Added an emergency contact for {e.employee_code}")
    db.commit()
    return {"id": c.id}


@router.delete("/employees/{emp_id}/emergency-contacts/{cid}")
def delete_contact(emp_id: int, cid: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    _contact_guard(p, e)
    c = db.get(EmergencyContact, cid)
    if c is None or c.employee_id != e.id:
        raise bad("Contact not found")
    db.delete(c)
    audit(db, p, "delete", "emergency_contact", e.id, f"Removed an emergency contact for {e.employee_code}")
    db.commit()
    return {"ok": True}


class CompensationIn(BaseModel):
    annual_ctc: Decimal = Field(ge=0, le=100_000_000)
    structure_id: int
    effective_from: date
    reason: str = Field(min_length=2, max_length=200)


@router.post("/employees/{emp_id}/compensation", status_code=201)
def add_compensation(emp_id: int, body: CompensationIn, p: Principal = Depends(require("payroll.manage")),
                     db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, emp_id, p, "Employee")
    get_or_404(db, SalaryStructure, body.structure_id, p, "Salary structure")
    current = db.scalar(scoped(EmployeeCompensation, p).where(EmployeeCompensation.employee_id == e.id,
                                                              EmployeeCompensation.effective_to.is_(None)))
    if current:
        if body.effective_from <= current.effective_from:
            raise bad("The new salary must start after the current one")
        current.effective_to = body.effective_from - timedelta(days=1)
    c = EmployeeCompensation(organization_id=p.org_id, employee_id=e.id, structure_id=body.structure_id,
                             annual_ctc=body.annual_ctc, effective_from=body.effective_from, reason=body.reason)
    db.add(c)
    db.add(EmploymentHistory(organization_id=p.org_id, employee_id=e.id, effective_date=body.effective_from,
                             event_type="salary_revision", summary=f"Salary revision: {body.reason}", recorded_by_user_id=p.user_id))
    audit(db, p, "create", "compensation", e.id, f"Salary revision for {e.employee_code} from {body.effective_from}",
          {"annual_ctc": (current.annual_ctc if current else None, body.annual_ctc)})
    db.commit()
    return {"id": c.id}


@router.get("/org-chart")
def org_chart(p: Principal = Depends(require("directory.read")), db: Session = Depends(get_db)) -> list[dict]:
    lk = lookups(db, p.org_id)
    return [{"id": e.id, "name": e.full_name, "title": lk["desig"].get(e.designation_id), "manager_id": e.manager_id,
             "department": lk["dept"].get(e.department_id)}
            for e in db.scalars(scoped(Employee, p).where(Employee.status != "exited"))]
