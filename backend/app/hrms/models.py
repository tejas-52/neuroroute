"""SpectoV HR system: relational model.

Conventions
- Every tenant table has `organization_id` (OrgMixin). Isolation is enforced in `hrms.scope`.
- Money is Numeric(14, 2) and handled as Decimal; never float.
- Status columns are short strings validated by the API schemas and by CHECK constraints
  where the set of values is fixed.
- Sensitive personal data (address, bank, national ids) lives in `employee_profiles`, separate
  from the directory record, so a query for the directory cannot pull it by accident.
"""
from __future__ import annotations

import datetime as dt
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import (JSON, Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, Numeric, String, Text, Time,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.hrms.db import Base, IdMixin, OrgMixin, SampleMixin


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


EMPLOYEE_STATUS = ("probation", "active", "notice", "exited", "inactive")
EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "intern")
REQUEST_STATUS = ("pending", "approved", "rejected", "cancelled")
RUN_STATUS = ("draft", "calculated", "approved", "locked")
APP_STAGES = ("applied", "screening", "interview", "offer", "hired", "rejected", "withdrawn")
ACCESS_LEVELS = ("everyone", "self", "managers", "hr", "finance")


# ------------------------------------------------------------------ organisation
class Organization(IdMixin, SampleMixin, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    legal_name: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    fiscal_year_start_month: Mapped[int] = mapped_column(Integer, default=4)
    industry: Mapped[str | None] = mapped_column(String(120))
    website: Mapped[str | None] = mapped_column(String(200))
    # statutory and payroll configuration (see hrms.payroll_engine.PayrollConfig)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    data_retention_years: Mapped[int] = mapped_column(Integer, default=7)


class Branch(OrgMixin, SampleMixin, Base):
    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(20))
    city: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    address: Mapped[str | None] = mapped_column(Text)
    is_headquarters: Mapped[bool] = mapped_column(Boolean, default=False)


class Department(OrgMixin, SampleMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    head_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="SET NULL", use_alter=True, name="fk_departments_head_employee_id_employees"))
    cost_center: Mapped[str | None] = mapped_column(String(40))


class Designation(OrgMixin, SampleMixin, Base):
    __tablename__ = "designations"
    __table_args__ = (UniqueConstraint("organization_id", "title"),)
    title: Mapped[str] = mapped_column(String(120))
    level: Mapped[int] = mapped_column(Integer, default=1)  # 1 = entry .. 8 = executive
    grade: Mapped[str | None] = mapped_column(String(10))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ identity & access
class Permission(IdMixin, Base):
    """Global catalogue of permission codes (seeded from hrms.rbac.PERMISSIONS)."""
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(64), unique=True)
    module: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(200))


class Role(OrgMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("organization_id", "key"),)
    key: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)
    permissions: Mapped[list["RolePermission"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(ForeignKey("permissions.code", ondelete="CASCADE"), primary_key=True)


class User(OrgMixin, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(200), unique=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)  # Super Admin across organisations
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), unique=True)
    last_login_at: Mapped[datetime | None]
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None]
    password_changed_at: Mapped[datetime | None]
    roles: Mapped[list["UserRole"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[Role] = relationship(lazy="selectin")


class AuthSession(IdMixin, Base):
    """Server-side session. The cookie holds a random token; only its SHA-256 is stored."""
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))  # active org
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))


# ------------------------------------------------------------------ people
class Employee(OrgMixin, SampleMixin, Base):
    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("organization_id", "employee_code"),
        UniqueConstraint("organization_id", "work_email"),
        CheckConstraint(_in("status", EMPLOYEE_STATUS), name="status"),
        CheckConstraint(_in("employment_type", EMPLOYMENT_TYPES), name="employment_type"),
        CheckConstraint("exit_date IS NULL OR exit_date >= join_date", name="exit_after_join"),
        Index("ix_employees_org_status", "organization_id", "status"),
        Index("ix_employees_org_dept", "organization_id", "department_id"),
    )
    employee_code: Mapped[str] = mapped_column(String(20))
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    work_email: Mapped[str] = mapped_column(String(200))
    work_phone: Mapped[str | None] = mapped_column(String(30))
    gender: Mapped[str | None] = mapped_column(String(20))
    date_of_birth: Mapped[date | None]
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    designation_id: Mapped[int | None] = mapped_column(ForeignKey("designations.id", ondelete="SET NULL"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    shift_id: Mapped[int | None] = mapped_column(ForeignKey("shifts.id", ondelete="SET NULL"))
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")
    work_mode: Mapped[str] = mapped_column(String(20), default="office")  # office | hybrid | remote
    status: Mapped[str] = mapped_column(String(20), default="probation")
    join_date: Mapped[date]
    probation_end_date: Mapped[date | None]
    confirmation_date: Mapped[date | None]
    notice_period_days: Mapped[int] = mapped_column(Integer, default=30)
    exit_date: Mapped[date | None]
    exit_reason: Mapped[str | None] = mapped_column(String(200))

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class EmployeeProfile(IdMixin, Base):
    """Personal and confidential details. Readable by the employee, HR and admins only."""
    __tablename__ = "employee_profiles"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), unique=True)
    personal_email: Mapped[str | None] = mapped_column(String(200))
    personal_phone: Mapped[str | None] = mapped_column(String(30))
    address_line: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    country: Mapped[str | None] = mapped_column(String(2))
    marital_status: Mapped[str | None] = mapped_column(String(20))
    nationality: Mapped[str | None] = mapped_column(String(40))
    national_id: Mapped[str | None] = mapped_column(String(40))   # e.g. PAN; shown masked
    bank_name: Mapped[str | None] = mapped_column(String(80))
    bank_account: Mapped[str | None] = mapped_column(String(40))  # shown masked
    bank_ifsc: Mapped[str | None] = mapped_column(String(20))


class EmergencyContact(IdMixin, Base):
    __tablename__ = "emergency_contacts"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    relationship_: Mapped[str] = mapped_column("relationship", String(40))
    phone: Mapped[str] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(200))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class EmploymentHistory(OrgMixin, Base):
    __tablename__ = "employment_history"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    effective_date: Mapped[date]
    event_type: Mapped[str] = mapped_column(String(30))  # joined, confirmed, promotion, transfer, status_change, exit, ...
    summary: Mapped[str] = mapped_column(String(300))
    from_value: Mapped[str | None] = mapped_column(String(200))
    to_value: Mapped[str | None] = mapped_column(String(200))
    recorded_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ attendance
class Shift(OrgMixin, SampleMixin, Base):
    __tablename__ = "shifts"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    name: Mapped[str] = mapped_column(String(60))
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    grace_minutes: Mapped[int] = mapped_column(Integer, default=10)
    break_minutes: Mapped[int] = mapped_column(Integer, default=60)
    working_days: Mapped[str] = mapped_column(String(40), default="Mon,Tue,Wed,Thu,Fri")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Holiday(OrgMixin, SampleMixin, Base):
    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("organization_id", "date", "branch_id"),)
    date: Mapped[dt.date]
    name: Mapped[str] = mapped_column(String(120))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"))
    is_optional: Mapped[bool] = mapped_column(Boolean, default=False)


class Attendance(OrgMixin, SampleMixin, Base):
    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("employee_id", "date"),
        Index("ix_attendance_org_date", "organization_id", "date"),
        CheckConstraint(_in("status", ("present", "absent", "half_day", "on_leave", "holiday", "weekend")), name="status"),
        CheckConstraint("check_out IS NULL OR check_in IS NULL OR check_out >= check_in", name="out_after_in"),
    )
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    date: Mapped[dt.date]
    check_in: Mapped[datetime | None]
    check_out: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), default="present")
    worked_minutes: Mapped[int] = mapped_column(Integer, default=0)
    late_minutes: Mapped[int] = mapped_column(Integer, default=0)
    overtime_minutes: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(20), default="web")  # web | correction | system | import
    note: Mapped[str | None] = mapped_column(String(300))


class AttendanceCorrection(OrgMixin, Base):
    __tablename__ = "attendance_corrections"
    __table_args__ = (CheckConstraint(_in("status", REQUEST_STATUS), name="status"),)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    date: Mapped[dt.date]
    requested_check_in: Mapped[datetime | None]
    requested_check_out: Mapped[datetime | None]
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    decision_note: Mapped[str | None] = mapped_column(String(300))


# ------------------------------------------------------------------ leave
class LeaveType(OrgMixin, SampleMixin, Base):
    __tablename__ = "leave_types"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=True)
    annual_quota: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    accrual: Mapped[str] = mapped_column(String(20), default="annual")  # annual | monthly | none
    carry_forward_max: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    max_consecutive_days: Mapped[int | None] = mapped_column(Integer)
    min_notice_days: Mapped[int] = mapped_column(Integer, default=0)
    allow_half_day: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_negative: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_document_after_days: Mapped[int | None] = mapped_column(Integer)
    applies_to_gender: Mapped[str | None] = mapped_column(String(20))
    color: Mapped[str] = mapped_column(String(20), default="blue")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class LeaveLedger(OrgMixin, SampleMixin, Base):
    """Every change to a balance is a row; balance = SUM(days). Never edited, only appended."""
    __tablename__ = "leave_ledger"
    __table_args__ = (
        Index("ix_leave_ledger_emp_type_year", "employee_id", "leave_type_id", "year"),
        CheckConstraint(_in("entry_type", ("opening", "accrual", "carry_forward", "debit", "reversal", "adjustment",
                                           "lapse")), name="entry_type"),
    )
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    leave_type_id: Mapped[int] = mapped_column(ForeignKey("leave_types.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    entry_type: Mapped[str] = mapped_column(String(20))
    days: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    leave_request_id: Mapped[int | None] = mapped_column(ForeignKey("leave_requests.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(300))
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class LeaveRequest(OrgMixin, SampleMixin, Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        CheckConstraint(_in("status", REQUEST_STATUS), name="status"),
        CheckConstraint("end_date >= start_date", name="dates"),
        CheckConstraint("days > 0", name="days_positive"),
        Index("ix_leave_requests_org_status", "organization_id", "status"),
        Index("ix_leave_requests_emp_dates", "employee_id", "start_date"),
    )
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    leave_type_id: Mapped[int] = mapped_column(ForeignKey("leave_types.id", ondelete="RESTRICT"))
    start_date: Mapped[date]
    end_date: Mapped[date]
    half_day: Mapped[bool] = mapped_column(Boolean, default=False)
    days: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    decided_at: Mapped[datetime | None]


# ------------------------------------------------------------------ approvals
class ApprovalWorkflow(OrgMixin, Base):
    """Approval chain per request type. steps: [{"approver": "manager"|"role", "role": "hr_admin", "label": ...}]"""
    __tablename__ = "approval_workflows"
    __table_args__ = (UniqueConstraint("organization_id", "entity_type"),)
    entity_type: Mapped[str] = mapped_column(String(40))  # leave | attendance_correction | payroll_run | offer | exit
    name: Mapped[str] = mapped_column(String(120))
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ApprovalAction(OrgMixin, Base):
    __tablename__ = "approval_actions"
    __table_args__ = (Index("ix_approval_actions_entity", "entity_type", "entity_id"),)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int] = mapped_column(Integer)
    step: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(20))  # submitted | approved | rejected | cancelled
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    comment: Mapped[str | None] = mapped_column(String(500))


# ------------------------------------------------------------------ payroll
class SalaryStructure(OrgMixin, SampleMixin, Base):
    __tablename__ = "salary_structures"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    components: Mapped[list["SalaryComponent"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                              order_by="SalaryComponent.sort_order")


class SalaryComponent(IdMixin, Base):
    """calc: percent_of_ctc | percent_of_basic | fixed | balance (the remainder of monthly gross)."""
    __tablename__ = "salary_components"
    __table_args__ = (
        UniqueConstraint("structure_id", "code"),
        CheckConstraint(_in("calc", ("percent_of_ctc", "percent_of_basic", "fixed", "balance")), name="calc"),
    )
    structure_id: Mapped[int] = mapped_column(ForeignKey("salary_structures.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(80))
    calc: Mapped[str] = mapped_column(String(20))
    value: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)  # percent (e.g. 40) or monthly amount
    taxable: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class EmployeeCompensation(OrgMixin, SampleMixin, Base):
    __tablename__ = "employee_compensation"
    __table_args__ = (
        Index("ix_comp_emp_from", "employee_id", "effective_from"),
        CheckConstraint("annual_ctc >= 0", name="ctc_nonneg"),
    )
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    structure_id: Mapped[int] = mapped_column(ForeignKey("salary_structures.id", ondelete="RESTRICT"))
    annual_ctc: Mapped[Decimal]
    effective_from: Mapped[date]
    effective_to: Mapped[date | None]
    reason: Mapped[str | None] = mapped_column(String(200))


class PayrollAdjustment(OrgMixin, Base):
    """One-off bonus or deduction for a month, added by Finance before the run is calculated."""
    __tablename__ = "payroll_adjustments"
    __table_args__ = (CheckConstraint(_in("kind", ("earning", "deduction")), name="kind"),
                      CheckConstraint("amount > 0", name="amount_positive"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(80))
    amount: Mapped[Decimal]
    taxable: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(String(300))
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PayrollRun(OrgMixin, SampleMixin, Base):
    __tablename__ = "payroll_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "year", "month"),
        CheckConstraint(_in("status", RUN_STATUS), name="status"),
        CheckConstraint("month BETWEEN 1 AND 12", name="month"),
    )
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    prepared_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    calculated_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None]
    locked_at: Mapped[datetime | None]
    employee_count: Mapped[int] = mapped_column(Integer, default=0)
    total_gross: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    total_deductions: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    total_net: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    total_employer_cost: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text)


class Payslip(OrgMixin, SampleMixin, Base):
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("run_id", "employee_id"),)
    run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    days_in_month: Mapped[int] = mapped_column(Integer)
    payable_days: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    lop_days: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    annual_ctc: Mapped[Decimal]
    gross: Mapped[Decimal]
    total_deductions: Mapped[Decimal]
    net_pay: Mapped[Decimal]
    employer_contributions: Mapped[Decimal]
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # [{code,name,kind,amount}]
    calc_trace: Mapped[list[str]] = mapped_column(JSON, default=list)        # human-readable steps


# ------------------------------------------------------------------ recruitment
class JobPosting(OrgMixin, SampleMixin, Base):
    __tablename__ = "job_postings"
    __table_args__ = (CheckConstraint(_in("status", ("draft", "open", "on_hold", "closed")), name="status"),)
    title: Mapped[str] = mapped_column(String(160))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    designation_id: Mapped[int | None] = mapped_column(ForeignKey("designations.id", ondelete="SET NULL"))
    hiring_manager_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")
    work_mode: Mapped[str] = mapped_column(String(20), default="hybrid")
    openings: Mapped[int] = mapped_column(Integer, default=1)
    description: Mapped[str] = mapped_column(Text, default="")
    requirements: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[str] = mapped_column(String(400), default="")
    min_experience_years: Mapped[int] = mapped_column(Integer, default=0)
    salary_min: Mapped[Decimal | None]
    salary_max: Mapped[Decimal | None]
    status: Mapped[str] = mapped_column(String(20), default="draft")
    posted_at: Mapped[date | None]
    closes_at: Mapped[date | None]


class Candidate(OrgMixin, SampleMixin, Base):
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("organization_id", "email"),)
    full_name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    location: Mapped[str | None] = mapped_column(String(80))
    current_company: Mapped[str | None] = mapped_column(String(120))
    current_title: Mapped[str | None] = mapped_column(String(120))
    experience_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    skills: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(40), default="careers_page")
    resume_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    resume_text: Mapped[str | None] = mapped_column(Text)  # extracted text, used for search
    notes: Mapped[str | None] = mapped_column(Text)


class Application(OrgMixin, SampleMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("job_id", "candidate_id"),
                      CheckConstraint(_in("stage", APP_STAGES), name="stage"))
    job_id: Mapped[int] = mapped_column(ForeignKey("job_postings.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(20), default="applied")
    rating: Mapped[int | None] = mapped_column(Integer)
    applied_at: Mapped[date]
    stage_changed_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(300))


class Interview(OrgMixin, SampleMixin, Base):
    __tablename__ = "interviews"
    __table_args__ = (CheckConstraint(_in("status", ("scheduled", "completed", "cancelled", "no_show")), name="status"),)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    round_name: Mapped[str] = mapped_column(String(80))
    scheduled_at: Mapped[datetime]
    duration_minutes: Mapped[int] = mapped_column(Integer, default=45)
    mode: Mapped[str] = mapped_column(String(20), default="video")  # video | onsite | phone
    location: Mapped[str | None] = mapped_column(String(200))
    interviewer_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="scheduled")


class InterviewFeedback(OrgMixin, SampleMixin, Base):
    __tablename__ = "interview_feedback"
    __table_args__ = (UniqueConstraint("interview_id", "reviewer_id"),
                      CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
                      CheckConstraint(_in("recommendation", ("strong_hire", "hire", "no_hire", "strong_no_hire")),
                                      name="recommendation"))
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"))
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)
    recommendation: Mapped[str] = mapped_column(String(20))
    strengths: Mapped[str | None] = mapped_column(Text)
    concerns: Mapped[str | None] = mapped_column(Text)


class Offer(OrgMixin, SampleMixin, Base):
    __tablename__ = "offers"
    __table_args__ = (CheckConstraint(_in("status", ("draft", "pending_approval", "approved", "sent", "accepted", "declined",
                                                     "withdrawn")), name="status"),)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), unique=True)
    designation_id: Mapped[int | None] = mapped_column(ForeignKey("designations.id", ondelete="SET NULL"))
    annual_ctc: Mapped[Decimal]
    joining_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(20), default="draft")
    sent_at: Mapped[datetime | None]
    responded_at: Mapped[datetime | None]
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))  # after conversion


# ------------------------------------------------------------------ onboarding / offboarding
class ChecklistTemplate(OrgMixin, SampleMixin, Base):
    """tasks: [{"title", "category", "owner": "hr"|"it"|"manager"|"employee"|"finance", "due_offset_days"}]"""
    __tablename__ = "checklist_templates"
    __table_args__ = (CheckConstraint(_in("kind", ("onboarding", "offboarding")), name="kind"),)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    tasks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class ChecklistTask(OrgMixin, SampleMixin, Base):
    __tablename__ = "checklist_tasks"
    __table_args__ = (CheckConstraint(_in("status", ("pending", "done", "skipped")), name="status"),
                      Index("ix_checklist_tasks_emp_kind", "employee_id", "kind"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40), default="general")  # documents, it, induction, clearance, ...
    owner: Mapped[str] = mapped_column(String(20), default="hr")
    assignee_employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    due_date: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(20), default="pending")
    completed_at: Mapped[datetime | None]
    completed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(String(500))


class AssetAllocation(OrgMixin, SampleMixin, Base):
    __tablename__ = "asset_allocations"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    asset_type: Mapped[str] = mapped_column(String(40))  # laptop, phone, access_card, monitor, ...
    asset_tag: Mapped[str] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(String(200))
    issued_on: Mapped[date]
    returned_on: Mapped[date | None]
    condition_on_return: Mapped[str | None] = mapped_column(String(100))


class ExitRequest(OrgMixin, SampleMixin, Base):
    __tablename__ = "exit_requests"
    __table_args__ = (CheckConstraint(_in("status", ("submitted", "approved", "clearance", "completed", "withdrawn",
                                                     "rejected")), name="status"),
                      CheckConstraint(_in("settlement_status", ("not_started", "in_progress", "processed", "paid")),
                                      name="settlement"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    exit_type: Mapped[str] = mapped_column(String(20), default="resignation")  # resignation | termination | retirement
    submitted_on: Mapped[date]
    requested_last_day: Mapped[date]
    approved_last_day: Mapped[date | None]
    reason_category: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="submitted")
    exit_interview_done: Mapped[bool] = mapped_column(Boolean, default=False)
    exit_interview_notes: Mapped[str | None] = mapped_column(Text)  # HR only
    settlement_status: Mapped[str] = mapped_column(String(20), default="not_started")
    settlement_amount: Mapped[Decimal | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ performance
class PerformanceCycle(OrgMixin, SampleMixin, Base):
    __tablename__ = "performance_cycles"
    __table_args__ = (CheckConstraint(_in("status", ("draft", "goal_setting", "self_review", "manager_review", "closed")),
                                      name="status"),)
    name: Mapped[str] = mapped_column(String(80))
    start_date: Mapped[date]
    end_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(20), default="draft")
    self_review_due: Mapped[date | None]
    manager_review_due: Mapped[date | None]


class PerformanceGoal(OrgMixin, SampleMixin, Base):
    __tablename__ = "performance_goals"
    __table_args__ = (CheckConstraint(_in("status", ("not_started", "on_track", "at_risk", "behind", "completed")),
                                      name="status"),
                      CheckConstraint("weight BETWEEN 0 AND 100", name="weight"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    cycle_id: Mapped[int | None] = mapped_column(ForeignKey("performance_cycles.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), default="kpi")  # kpi | project | development
    metric: Mapped[str | None] = mapped_column(String(80))
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    current_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    unit: Mapped[str | None] = mapped_column(String(20))
    weight: Mapped[int] = mapped_column(Integer, default=20)
    status: Mapped[str] = mapped_column(String(20), default="not_started")
    due_date: Mapped[date | None]


class PerformanceReview(OrgMixin, SampleMixin, Base):
    __tablename__ = "performance_reviews"
    __table_args__ = (UniqueConstraint("employee_id", "cycle_id"),
                      CheckConstraint(_in("status", ("pending_self", "pending_manager", "completed")), name="status"),
                      CheckConstraint("self_rating IS NULL OR self_rating BETWEEN 1 AND 5", name="self_rating"),
                      CheckConstraint("manager_rating IS NULL OR manager_rating BETWEEN 1 AND 5", name="manager_rating"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    cycle_id: Mapped[int] = mapped_column(ForeignKey("performance_cycles.id", ondelete="CASCADE"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    self_rating: Mapped[int | None] = mapped_column(Integer)
    self_comments: Mapped[str | None] = mapped_column(Text)
    manager_rating: Mapped[int | None] = mapped_column(Integer)
    manager_comments: Mapped[str | None] = mapped_column(Text)
    # a human decision, recorded by the manager / HR. AI suggestions are never written here.
    recommendation: Mapped[str | None] = mapped_column(String(30))  # promotion | development | retain | pip
    status: Mapped[str] = mapped_column(String(20), default="pending_self")
    completed_at: Mapped[datetime | None]


# ------------------------------------------------------------------ learning
class Course(OrgMixin, SampleMixin, Base):
    __tablename__ = "courses"
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str | None] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(20), default="online")
    duration_hours: Mapped[Decimal] = mapped_column(Numeric(6, 1), default=1)
    description: Mapped[str | None] = mapped_column(Text)
    skills: Mapped[str] = mapped_column(String(300), default="")
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    pass_score: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Enrollment(OrgMixin, SampleMixin, Base):
    __tablename__ = "enrollments"
    __table_args__ = (UniqueConstraint("course_id", "employee_id"),
                      CheckConstraint(_in("status", ("enrolled", "in_progress", "completed", "dropped")), name="status"),
                      CheckConstraint("progress_pct BETWEEN 0 AND 100", name="progress"))
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="enrolled")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    due_date: Mapped[date | None]
    completed_at: Mapped[datetime | None]
    score: Mapped[int | None] = mapped_column(Integer)


class Skill(OrgMixin, Base):
    __tablename__ = "skills"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40), default="technical")


class EmployeeSkill(IdMixin, Base):
    __tablename__ = "employee_skills"
    __table_args__ = (UniqueConstraint("employee_id", "skill_id"),
                      CheckConstraint("level BETWEEN 1 AND 5", name="level"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id", ondelete="CASCADE"))
    level: Mapped[int] = mapped_column(Integer, default=2)
    target_level: Mapped[int | None] = mapped_column(Integer)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class Certification(OrgMixin, SampleMixin, Base):
    __tablename__ = "certifications"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    issuer: Mapped[str | None] = mapped_column(String(120))
    issued_on: Mapped[date | None]
    expires_on: Mapped[date | None]
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))


class DevelopmentPlan(OrgMixin, SampleMixin, Base):
    __tablename__ = "development_plans"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    actions: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | completed | cancelled
    target_date: Mapped[date | None]
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ documents
class Document(OrgMixin, SampleMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (CheckConstraint(_in("access_level", ACCESS_LEVELS), name="access_level"),
                      Index("ix_documents_org_category", "organization_id", "category"))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40))  # policy, contract, offer_letter, certificate, id_proof, payslip, resume, form, other
    description: Mapped[str | None] = mapped_column(Text)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    access_level: Mapped[str] = mapped_column(String(20), default="hr")
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    expires_on: Mapped[date | None]
    is_policy: Mapped[bool] = mapped_column(Boolean, default=False)  # indexed for policy questions
    source_ref: Mapped[str | None] = mapped_column(String(40))       # e.g. HR-004 for seeded policies
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    versions: Mapped[list["DocumentVersion"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                             order_by="DocumentVersion.version.desc()")


class DocumentVersion(IdMixin, Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version"),)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(100))  # random name under HR_STORAGE_DIR, never user input
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(300))
    uploaded_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ communication
class Announcement(OrgMixin, SampleMixin, Base):
    __tablename__ = "announcements"
    __table_args__ = (CheckConstraint(_in("category", ("company", "department", "policy", "event", "important", "hr")),
                                      name="category"),)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), default="company")
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"))
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    publish_at: Mapped[datetime]
    expires_at: Mapped[datetime | None]
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Notification(OrgMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read_at"),)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))  # approval_request, approval_result, announcement, payslip, task, ...
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(String(500))
    link: Mapped[str | None] = mapped_column(String(200))
    read_at: Mapped[datetime | None]


class AuditLog(OrgMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_org_created", "organization_id", "created_at"),
                      Index("ix_audit_entity", "entity_type", "entity_id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(40))  # create, update, delete, approve, reject, login, view_sensitive, download, ...
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(String(300))
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))


class AIRequestLog(OrgMixin, Base):
    """Links an HR feature to the NeuroRoute trace that served it (trace id = request_id)."""
    __tablename__ = "ai_request_logs"
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    feature: Mapped[str] = mapped_column(String(40))  # policy_qa, workforce_insight, feedback_summary, candidate_search, skill_gap
    request_id: Mapped[str | None] = mapped_column(String(36), index=True)
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24))
    confidence: Mapped[float | None]
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    latency_ms: Mapped[float] = mapped_column(default=0.0)
    models: Mapped[str | None] = mapped_column(String(120))
    escalations: Mapped[int] = mapped_column(Integer, default=0)
    provider_mode: Mapped[str] = mapped_column(String(8), default="mock")
    answer: Mapped[str | None] = mapped_column(Text)
    # the full NeuroRoute response (routing, graph, model calls). Kept here, inside the organisation's own data;
    # the engine's shared trace store only gets a redacted copy.
    trace: Mapped[dict[str, Any] | None] = mapped_column(JSON)
