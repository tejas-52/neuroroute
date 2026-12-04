"""Payroll run orchestration: gathers inputs from the database and calls the pure engine.

Inputs per employee for a month:
- the compensation row in force on the last day of the month,
- loss-of-pay days = approved unpaid leave + recorded absences on working days
  + days before joining / after exit,
- one-off adjustments entered by Finance.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.db import utcnow
from app.hrms.models import (Attendance, Branch, Employee, EmployeeCompensation, LeaveRequest, LeaveType, Organization,
                             PayrollAdjustment, PayrollRun, Payslip, SalaryStructure)
from app.hrms.payroll_engine import Adjustment, ComponentDef, PayInput, calculate, merged_config

D = Decimal


def eligible_employees(db: Session, org_id: int, start: date, end: date) -> list[Employee]:
    return list(db.scalars(select(Employee).where(
        Employee.organization_id == org_id, Employee.join_date <= end,
        (Employee.exit_date.is_(None)) | (Employee.exit_date >= start)).order_by(Employee.employee_code)).all())


def compensation_on(db: Session, employee_id: int, d: date) -> EmployeeCompensation | None:
    return db.scalar(select(EmployeeCompensation).where(
        EmployeeCompensation.employee_id == employee_id, EmployeeCompensation.effective_from <= d,
        (EmployeeCompensation.effective_to.is_(None)) | (EmployeeCompensation.effective_to >= d))
        .order_by(EmployeeCompensation.effective_from.desc()))


def lop_days(db: Session, emp: Employee, start: date, end: date, holidays: set[date]) -> tuple[Decimal, list[str]]:
    notes = []
    days_in_month = (end - start).days + 1
    lop = D(0)
    # outside employment
    if emp.join_date > start:
        n = (emp.join_date - start).days
        lop += n
        notes.append(f"{n} day(s) before joining on {emp.join_date:%d %b}")
    if emp.exit_date and emp.exit_date < end:
        n = (end - emp.exit_date).days
        lop += n
        notes.append(f"{n} day(s) after exit on {emp.exit_date:%d %b}")
    # unpaid leave inside the month
    unpaid = db.scalars(select(LeaveRequest).join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id).where(
        LeaveRequest.employee_id == emp.id, LeaveRequest.status == "approved", LeaveType.is_paid.is_(False),
        LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)).all()
    for req in unpaid:
        s, e = max(req.start_date, start), min(req.end_date, end)
        n = D("0.5") if req.half_day else D(len(domain.working_days(s, e, holidays)))
        lop += n
        notes.append(f"{n:g} day(s) leave without pay")
    absent = db.scalars(select(Attendance.date).where(Attendance.employee_id == emp.id, Attendance.status == "absent",
                                                      Attendance.date >= start, Attendance.date <= end)).all()
    if absent:
        lop += len(absent)
        notes.append(f"{len(absent)} unapproved absence(s)")
    return min(lop, D(days_in_month)), notes


def calculate_run(db: Session, run: PayrollRun, org: Organization) -> PayrollRun:
    if run.status not in ("draft", "calculated"):
        raise ValueError("Only draft or calculated runs can be recalculated")
    start, end = domain.month_bounds(run.year, run.month)
    cfg = merged_config(org.settings)
    holidays = domain.holidays_between(db, org.id, start, end)
    fy = domain.fiscal_year(start, org.fiscal_year_start_month)
    fy_end_month = (org.fiscal_year_start_month - 2) % 12 + 1
    months_remaining = ((fy_end_month - run.month) % 12) + 1
    db.execute(delete(Payslip).where(Payslip.run_id == run.id))
    branches = {b.id: b for b in db.scalars(select(Branch).where(Branch.organization_id == org.id)).all()}
    structures = {s.id: s for s in db.scalars(select(SalaryStructure).where(SalaryStructure.organization_id == org.id)).all()}
    tot = dict(gross=D(0), ded=D(0), net=D(0), er=D(0))
    count = 0
    for emp in eligible_employees(db, org.id, start, end):
        comp = compensation_on(db, emp.id, min(end, emp.exit_date or end))
        if comp is None:
            continue
        st = structures[comp.structure_id]
        lop, notes = lop_days(db, emp, start, end, holidays)
        adjs = db.scalars(select(PayrollAdjustment).where(PayrollAdjustment.employee_id == emp.id,
                                                          PayrollAdjustment.year == run.year,
                                                          PayrollAdjustment.month == run.month)).all()
        inp = PayInput(employee_code=emp.employee_code, annual_ctc=D(comp.annual_ctc),
                       components=tuple(ComponentDef(c.code, c.name, c.calc, D(c.value), c.taxable) for c in st.components),
                       days_in_month=(end - start).days + 1, lop_days=lop,
                       state=branches[emp.branch_id].state if emp.branch_id in branches else None,
                       adjustments=tuple(Adjustment(a.kind, a.code, a.name, D(a.amount), a.taxable) for a in adjs),
                       months_remaining_in_fy=months_remaining)
        res = calculate(inp, cfg)
        trace = ([f"Loss of pay: {'; '.join(notes)}"] if notes else []) + res.trace
        db.add(Payslip(organization_id=org.id, run_id=run.id, employee_id=emp.id, days_in_month=inp.days_in_month,
                       payable_days=res.payable_days, lop_days=lop, annual_ctc=D(comp.annual_ctc), gross=res.gross,
                       total_deductions=res.total_deductions, net_pay=res.net_pay,
                       employer_contributions=res.employer_contributions, lines=res.lines, calc_trace=trace,
                       is_sample=run.is_sample))
        tot["gross"] += res.gross
        tot["ded"] += res.total_deductions
        tot["net"] += res.net_pay
        tot["er"] += res.gross + res.employer_contributions
        count += 1
    run.employee_count = count
    run.total_gross, run.total_deductions, run.total_net, run.total_employer_cost = tot["gross"], tot["ded"], tot["net"], tot["er"]
    run.status = "calculated"
    run.calculated_at = utcnow()
    run.config_snapshot = {**cfg, "fiscal_year": fy}
    db.flush()
    return run
