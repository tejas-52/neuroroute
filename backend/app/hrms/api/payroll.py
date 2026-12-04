"""Payroll: runs (draft → calculated → approved → locked), payslips, adjustments, structures, config.

Maker-checker: the user who prepared or last calculated a run cannot approve it.
Payslips are visible to their employee only once the run is locked.
All values come from hrms.payroll_engine (deterministic); no AI model is involved.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import (apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404, notify, scoped,
                             today, user_for_employee, users_with_role)
from app.hrms.db import get_db, utcnow
from app.hrms.models import (Employee, EmployeeCompensation, EmployeeProfile, Organization, PayrollAdjustment, PayrollRun,
                             Payslip, SalaryComponent, SalaryStructure, User)
from app.hrms.payroll_engine import DEFAULT_CONFIG, merged_config
from app.hrms.payroll_service import calculate_run
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1/payroll", tags=["payroll"])
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December"]


def _names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids or {-1}))).all())


def _run(r: PayrollRun, names: dict[int, str]) -> dict[str, Any]:
    return {"id": r.id, "year": r.year, "month": r.month, "label": f"{MONTHS[r.month]} {r.year}", "status": r.status,
            "employee_count": r.employee_count, "total_gross": r.total_gross, "total_deductions": r.total_deductions,
            "total_net": r.total_net, "total_employer_cost": r.total_employer_cost,
            "prepared_by": names.get(r.prepared_by_user_id), "prepared_by_user_id": r.prepared_by_user_id,
            "calculated_at": r.calculated_at, "approved_by": names.get(r.approved_by_user_id), "approved_at": r.approved_at,
            "locked_at": r.locked_at, "notes": r.notes, "is_sample": r.is_sample}


@router.get("/runs")
def runs(p: Principal = Depends(require("payroll.read")), db: Session = Depends(get_db)) -> list[dict]:
    rs = db.scalars(scoped(PayrollRun, p).order_by(PayrollRun.year.desc(), PayrollRun.month.desc())).all()
    names = _names(db, {r.prepared_by_user_id for r in rs} | {r.approved_by_user_id for r in rs})
    return [_run(r, names) for r in rs]


class RunIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    notes: str | None = Field(None, max_length=1000)


@router.post("/runs", status_code=201)
def create_run(body: RunIn, p: Principal = Depends(require("payroll.run")), db: Session = Depends(get_db)) -> dict:
    if db.scalar(scoped(PayrollRun, p).where(PayrollRun.year == body.year, PayrollRun.month == body.month)):
        raise conflict(f"A payroll run for {MONTHS[body.month]} {body.year} already exists")
    if date(body.year, body.month, 1) > today():
        raise bad("Payroll can't be run for a future month")
    r = PayrollRun(organization_id=p.org_id, year=body.year, month=body.month, notes=body.notes, prepared_by_user_id=p.user_id)
    db.add(r)
    db.flush()
    calculate_run(db, r, db.get(Organization, p.org_id))
    audit(db, p, "create", "payroll_run", r.id, f"Created and calculated payroll for {MONTHS[r.month]} {r.year}")
    db.commit()
    return {"id": r.id}


def _run_or_404(db: Session, p: Principal, run_id: int) -> PayrollRun:
    return get_or_404(db, PayrollRun, run_id, p, "Payroll run")


@router.get("/runs/{run_id}")
def get_run(run_id: int, p: Principal = Depends(require("payroll.read")), db: Session = Depends(get_db)) -> dict:
    r = _run_or_404(db, p, run_id)
    slips = db.scalars(select(Payslip).where(Payslip.run_id == r.id)).all()
    people = employee_brief(db, {s.employee_id for s in slips})
    names = _names(db, {r.prepared_by_user_id, r.approved_by_user_id})
    out = _run(r, names)
    out["payslips"] = sorted([{"id": s.id, "employee": people.get(s.employee_id), "gross": s.gross,
                               "total_deductions": s.total_deductions, "net_pay": s.net_pay, "lop_days": s.lop_days,
                               "payable_days": s.payable_days, "annual_ctc": s.annual_ctc} for s in slips],
                             key=lambda x: (x["employee"] or {}).get("code", ""))
    by_dept: dict[str, dict[str, Decimal]] = {}
    for s in slips:
        d = (people.get(s.employee_id) or {}).get("department") or "—"
        agg = by_dept.setdefault(d, {"gross": Decimal(0), "net": Decimal(0), "count": Decimal(0)})
        agg["gross"] += s.gross
        agg["net"] += s.net_pay
        agg["count"] += 1
    out["by_department"] = [{"department": k, **v} for k, v in sorted(by_dept.items())]
    comp_totals: dict[str, Decimal] = {}
    for s in slips:
        for line in s.lines:
            comp_totals[line["name"]] = comp_totals.get(line["name"], Decimal(0)) + Decimal(line["amount"])
    out["components"] = [{"name": k, "amount": v} for k, v in comp_totals.items()]
    out["lop_employees"] = sum(1 for s in slips if s.lop_days > 0)
    out["config"] = {k: v for k, v in r.config_snapshot.items() if k in ("pf", "esi", "professional_tax", "income_tax", "_label")}
    out["can_approve"] = (r.status == "calculated" and p.can("payroll.approve") and p.user_id != r.prepared_by_user_id)
    out["approve_blocked_reason"] = ("You prepared this run; another payroll approver must approve it"
                                     if r.status == "calculated" and p.user_id == r.prepared_by_user_id else None)
    prev = db.scalar(scoped(PayrollRun, p).where((PayrollRun.year * 12 + PayrollRun.month) < (r.year * 12 + r.month))
                     .order_by(PayrollRun.year.desc(), PayrollRun.month.desc()))
    out["previous"] = {"label": f"{MONTHS[prev.month]} {prev.year}", "total_net": prev.total_net,
                       "employee_count": prev.employee_count} if prev else None
    return out


@router.post("/runs/{run_id}/calculate")
def recalc(run_id: int, p: Principal = Depends(require("payroll.run")), db: Session = Depends(get_db)) -> dict:
    r = _run_or_404(db, p, run_id)
    if r.status not in ("draft", "calculated"):
        raise conflict(f"A {r.status} run can't be recalculated")
    calculate_run(db, r, db.get(Organization, p.org_id))
    r.prepared_by_user_id = p.user_id  # whoever calculates last is the maker
    audit(db, p, "calculate", "payroll_run", r.id, f"Recalculated payroll for {MONTHS[r.month]} {r.year}")
    db.commit()
    return {"ok": True, "status": r.status}


class ApproveBody(BaseModel):
    comment: str | None = Field(None, max_length=500)


@router.post("/runs/{run_id}/approve")
def approve_run(run_id: int, body: ApproveBody, p: Principal = Depends(require("payroll.approve")),
                db: Session = Depends(get_db)) -> dict:
    r = _run_or_404(db, p, run_id)
    if r.status != "calculated":
        raise conflict(f"Only a calculated run can be approved (this one is {r.status})")
    if r.prepared_by_user_id == p.user_id:
        raise forbid("You prepared this run; another payroll approver must approve it")
    r.status, r.approved_by_user_id, r.approved_at = "approved", p.user_id, utcnow()
    audit(db, p, "approve", "payroll_run", r.id, f"Approved payroll for {MONTHS[r.month]} {r.year}: net {r.total_net}")
    notify(db, p.org_id, [r.prepared_by_user_id], "approval_result", f"Payroll {MONTHS[r.month]} {r.year} approved",
           body.comment, f"/payroll/runs/{r.id}")
    db.commit()
    return {"ok": True}


@router.post("/runs/{run_id}/reject")
def reject_run(run_id: int, body: ApproveBody, p: Principal = Depends(require("payroll.approve")),
               db: Session = Depends(get_db)) -> dict:
    r = _run_or_404(db, p, run_id)
    if r.status != "calculated":
        raise conflict("Only a calculated run can be sent back")
    if not (body.comment or "").strip():
        raise bad("Say what needs fixing")
    r.status = "draft"
    audit(db, p, "reject", "payroll_run", r.id, f"Sent payroll {MONTHS[r.month]} {r.year} back: {body.comment}")
    notify(db, p.org_id, [r.prepared_by_user_id], "approval_result", f"Payroll {MONTHS[r.month]} {r.year} sent back",
           body.comment, f"/payroll/runs/{r.id}")
    db.commit()
    return {"ok": True}


@router.post("/runs/{run_id}/lock")
def lock_run(run_id: int, p: Principal = Depends(require("payroll.approve")), db: Session = Depends(get_db)) -> dict:
    """Lock an approved run and release payslips to employees. Locked runs never change."""
    r = _run_or_404(db, p, run_id)
    if r.status != "approved":
        raise conflict("Approve the run before locking it")
    r.status, r.locked_at = "locked", utcnow()
    emp_ids = set(db.scalars(select(Payslip.employee_id).where(Payslip.run_id == r.id)))
    users = list(db.scalars(select(User.id).where(User.employee_id.in_(emp_ids or {-1}))))
    notify(db, p.org_id, users, "payslip", f"Your payslip for {MONTHS[r.month]} {r.year} is ready", None, "/payroll")
    audit(db, p, "lock", "payroll_run", r.id, f"Locked payroll for {MONTHS[r.month]} {r.year}; {len(users)} payslips released")
    db.commit()
    return {"ok": True}


@router.get("/runs/{run_id}/bank-file")
def bank_file(run_id: int, p: Principal = Depends(require("payroll.approve")), db: Session = Depends(get_db)) -> StreamingResponse:
    r = _run_or_404(db, p, run_id)
    if r.status not in ("approved", "locked"):
        raise conflict("The bank transfer file is available after approval")
    slips = db.scalars(select(Payslip).where(Payslip.run_id == r.id)).all()
    emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_({s.employee_id for s in slips} or {-1})))}
    profs = {x.employee_id: x for x in db.scalars(select(EmployeeProfile).where(EmployeeProfile.employee_id.in_(emps.keys() or {-1})))}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Employee ID", "Name", "Bank", "Account", "IFSC", "Net pay"])
    for s in slips:
        e, pr = emps[s.employee_id], profs.get(s.employee_id)
        w.writerow([e.employee_code, e.full_name, pr.bank_name if pr else "", pr.bank_account if pr else "",
                    pr.bank_ifsc if pr else "", s.net_pay])
    audit(db, p, "download", "payroll_run", r.id, f"Downloaded bank file for {MONTHS[r.month]} {r.year}")
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="payroll_{r.year}_{r.month:02d}_bank.csv"'})


# ------------------------------------------------------------------ payslips
def _slip(db: Session, s: Payslip, r: PayrollRun) -> dict[str, Any]:
    e = db.get(Employee, s.employee_id)
    org = db.get(Organization, s.organization_id)
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.employee_id == e.id))
    brief = employee_brief(db, {e.id})[e.id]
    return {"id": s.id, "run_id": r.id, "period": f"{MONTHS[r.month]} {r.year}", "year": r.year, "month": r.month,
            "run_status": r.status, "organization": org.name, "currency": org.currency,
            "employee": {**brief, "join_date": e.join_date, "bank": prof.bank_name if prof else None,
                         "account": ("•" * 6 + prof.bank_account[-4:]) if prof and prof.bank_account else None},
            "days_in_month": s.days_in_month, "payable_days": s.payable_days, "lop_days": s.lop_days,
            "annual_ctc": s.annual_ctc, "gross": s.gross, "total_deductions": s.total_deductions, "net_pay": s.net_pay,
            "employer_contributions": s.employer_contributions,
            "earnings": [l for l in s.lines if l["kind"] == "earning"],
            "deductions": [l for l in s.lines if l["kind"] == "deduction"],
            "calc_trace": s.calc_trace, "is_sample": s.is_sample}


@router.get("/payslips/mine")
def my_payslips(p: Principal = Depends(require("payslip.self")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(Payslip, PayrollRun).join(PayrollRun, PayrollRun.id == Payslip.run_id).where(
        Payslip.employee_id == (p.employee_id or -1), PayrollRun.status == "locked")
        .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())).all()
    return [{"id": s.id, "period": f"{MONTHS[r.month]} {r.year}", "gross": s.gross, "total_deductions": s.total_deductions,
             "net_pay": s.net_pay, "lop_days": s.lop_days} for s, r in rows]


@router.get("/payslips/{slip_id}")
def get_payslip(slip_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    s = get_or_404(db, Payslip, slip_id, p, "Payslip")
    r = db.get(PayrollRun, s.run_id)
    if p.is_self(s.employee_id):
        if not p.can("payslip.self") or r.status != "locked":
            raise forbid("This payslip isn't released yet")
    elif not p.can("payroll.read"):
        raise forbid()
    else:
        audit(db, p, "view_sensitive", "payslip", s.id, f"Viewed payslip {s.id} ({MONTHS[r.month]} {r.year})")
        db.commit()
    return _slip(db, s, r)


# ------------------------------------------------------------------ adjustments
class AdjustmentIn(BaseModel):
    employee_id: int
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    kind: Literal["earning", "deduction"]
    name: str = Field(min_length=2, max_length=80)
    amount: Decimal = Field(gt=0, le=10_000_000)
    taxable: bool = True
    note: str | None = Field(None, max_length=300)


def _assert_open(db: Session, p: Principal, y: int, m: int) -> None:
    r = db.scalar(scoped(PayrollRun, p).where(PayrollRun.year == y, PayrollRun.month == m))
    if r and r.status in ("approved", "locked"):
        raise conflict(f"Payroll for {MONTHS[m]} {y} is {r.status}; adjustments go into the next month")


@router.get("/adjustments")
def list_adjustments(year: int, month: int, p: Principal = Depends(require("payroll.read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(scoped(PayrollAdjustment, p).where(PayrollAdjustment.year == year, PayrollAdjustment.month == month)).all()
    people = employee_brief(db, {a.employee_id for a in rows})
    return [{"id": a.id, "employee": people.get(a.employee_id), "kind": a.kind, "name": a.name, "amount": a.amount,
             "taxable": a.taxable, "note": a.note} for a in rows]


@router.post("/adjustments", status_code=201)
def add_adjustment(body: AdjustmentIn, p: Principal = Depends(require("payroll.run")), db: Session = Depends(get_db)) -> dict:
    e = get_or_404(db, Employee, body.employee_id, p, "Employee")
    _assert_open(db, p, body.year, body.month)
    code = ("BONUS" if body.kind == "earning" else "DED") + f"_{len(body.name)}{body.amount:.0f}"[-10:]
    a = PayrollAdjustment(organization_id=p.org_id, employee_id=e.id, year=body.year, month=body.month, kind=body.kind,
                          code=code, name=body.name, amount=body.amount, taxable=body.taxable, note=body.note,
                          created_by_user_id=p.user_id)
    db.add(a)
    audit(db, p, "create", "payroll_adjustment", e.id, f"{body.kind.title()} {body.name} {body.amount} for {e.employee_code} "
                                                       f"({MONTHS[body.month]} {body.year})")
    db.commit()
    return {"id": a.id}


@router.delete("/adjustments/{aid}")
def delete_adjustment(aid: int, p: Principal = Depends(require("payroll.run")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, PayrollAdjustment, aid, p, "Adjustment")
    _assert_open(db, p, a.year, a.month)
    db.delete(a)
    audit(db, p, "delete", "payroll_adjustment", aid, f"Removed adjustment {a.name}")
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ structures & config
@router.get("/structures")
def structures(p: Principal = Depends(require("payroll.read")), db: Session = Depends(get_db)) -> list[dict]:
    counts = dict(db.execute(select(EmployeeCompensation.structure_id, func.count()).where(
        EmployeeCompensation.organization_id == p.org_id, EmployeeCompensation.effective_to.is_(None))
        .group_by(EmployeeCompensation.structure_id)).all())
    return [{"id": s.id, "name": s.name, "description": s.description, "is_active": s.is_active,
             "employees": counts.get(s.id, 0),
             "components": [{"id": c.id, "code": c.code, "name": c.name, "calc": c.calc, "value": c.value,
                             "taxable": c.taxable} for c in s.components]}
            for s in db.scalars(scoped(SalaryStructure, p).order_by(SalaryStructure.name))]


class ComponentIn(BaseModel):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,29}$")
    name: str = Field(min_length=2, max_length=80)
    calc: Literal["percent_of_ctc", "percent_of_basic", "fixed", "balance"]
    value: Decimal = Field(ge=0, le=1_000_000)
    taxable: bool = True


class StructureIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(None, max_length=300)
    components: list[ComponentIn] = Field(min_length=1, max_length=20)


def _validate_components(cs: list[ComponentIn]) -> None:
    codes = [c.code for c in cs]
    if len(set(codes)) != len(codes):
        raise bad("Component codes must be unique")
    if "BASIC" not in codes:
        raise bad("A structure needs a BASIC component")
    if sum(1 for c in cs if c.calc == "balance") != 1:
        raise bad("Exactly one component must be the balance (the rest of the monthly gross)")
    pct = sum((c.value for c in cs if c.calc == "percent_of_ctc"), Decimal(0))
    if pct > 100:
        raise bad("Percent-of-CTC components add up to more than 100%")
    if codes.index("BASIC") > min((i for i, c in enumerate(cs) if c.calc == "percent_of_basic"), default=99):
        raise bad("BASIC must come before components that are a percent of basic")


@router.post("/structures", status_code=201)
def create_structure(body: StructureIn, p: Principal = Depends(require("payroll.manage")), db: Session = Depends(get_db)) -> dict:
    _validate_components(body.components)
    if db.scalar(scoped(SalaryStructure, p).where(SalaryStructure.name == body.name)):
        raise conflict("A structure with that name exists")
    s = SalaryStructure(organization_id=p.org_id, name=body.name, description=body.description)
    s.components = [SalaryComponent(sort_order=i, **c.model_dump()) for i, c in enumerate(body.components)]
    db.add(s)
    audit(db, p, "create", "salary_structure", None, f"Created salary structure {body.name}")
    db.commit()
    return {"id": s.id}


@router.put("/structures/{sid}")
def update_structure(sid: int, body: StructureIn, p: Principal = Depends(require("payroll.manage")),
                     db: Session = Depends(get_db)) -> dict:
    s = get_or_404(db, SalaryStructure, sid, p, "Salary structure")
    _validate_components(body.components)
    s.name, s.description = body.name, body.description
    s.components = [SalaryComponent(sort_order=i, **c.model_dump()) for i, c in enumerate(body.components)]
    audit(db, p, "update", "salary_structure", s.id, f"Updated salary structure {s.name} (applies to runs calculated from now)")
    db.commit()
    return {"ok": True}


@router.get("/config")
def get_config(p: Principal = Depends(require("payroll.read")), db: Session = Depends(get_db)) -> dict:
    return merged_config(db.get(Organization, p.org_id).settings)


class ConfigIn(BaseModel):
    pf: dict[str, Any] | None = None
    esi: dict[str, Any] | None = None
    professional_tax: dict[str, list[list[str]]] | None = None
    income_tax: dict[str, Any] | None = None


@router.put("/config")
def put_config(body: ConfigIn, p: Principal = Depends(require("payroll.manage")), db: Session = Depends(get_db)) -> dict:
    org = db.get(Organization, p.org_id)
    settings = dict(org.settings or {})
    cfg = dict(settings.get("payroll") or DEFAULT_CONFIG)
    for k, v in body.model_dump(exclude_none=True).items():
        cfg[k] = v
    # validate by running the engine once with the new config
    from app.hrms.payroll_engine import ComponentDef, PayInput, calculate
    try:
        calculate(PayInput("CHECK", Decimal(1200000), (ComponentDef("BASIC", "Basic", "percent_of_ctc", Decimal(40)),
                                                        ComponentDef("SPECIAL", "Special", "balance", Decimal(0))), 30), cfg)
    except Exception as exc:
        raise bad(f"The configuration doesn't work: {exc}") from exc
    settings["payroll"] = cfg
    org.settings = settings
    audit(db, p, "update", "payroll_config", org.id, "Updated statutory payroll configuration")
    db.commit()
    return cfg


@router.get("/summary")
def summary(p: Principal = Depends(require("payroll.read")), db: Session = Depends(get_db)) -> dict:
    rs = db.scalars(scoped(PayrollRun, p).order_by(PayrollRun.year, PayrollRun.month)).all()
    return {"trend": [{"label": f"{MONTHS[r.month][:3]} {r.year}", "gross": r.total_gross, "net": r.total_net,
                       "employer_cost": r.total_employer_cost, "employees": r.employee_count, "status": r.status} for r in rs]}
