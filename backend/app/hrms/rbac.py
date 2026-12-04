"""Roles, permissions and the signed-in principal.

Permissions are named actions. Scope is part of the name (`.self`, `.team`, `.org`) so a check
is always explicit. Roles are sets of permissions, stored per organisation and seeded from
ROLE_PERMISSIONS. The API checks permissions with `require()`; services narrow rows with
`Principal.employee_scope()`; serializers drop fields with `can()`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PERMISSIONS: dict[str, tuple[str, str]] = {
    # code: (module, description)
    "platform.manage": ("settings", "Manage organisations across the platform"),
    "org.manage": ("settings", "Edit company profile, branches, departments, designations"),
    "users.manage": ("settings", "Create users, assign roles, deactivate accounts"),
    "roles.read": ("settings", "View roles and permissions"),
    "audit.read": ("settings", "Read the audit log"),
    "workflows.manage": ("settings", "Configure approval workflows"),

    "directory.read": ("employees", "See the company directory (name, team, title, work contact)"),
    "employee.read.team": ("employees", "See full job records of direct and indirect reports"),
    "employee.read.org": ("employees", "See job records of every employee"),
    "employee.write": ("employees", "Create and edit employee records and lifecycle"),
    "employee.personal.read": ("employees", "See personal details: address, bank, national id, emergency contacts"),
    "employee.salary.read": ("employees", "See salaries and compensation history"),

    "attendance.self": ("attendance", "Check in/out and see own attendance"),
    "attendance.read.team": ("attendance", "See team attendance"),
    "attendance.read.org": ("attendance", "See everyone's attendance"),
    "attendance.approve.team": ("attendance", "Approve team attendance corrections"),
    "attendance.approve.org": ("attendance", "Approve any attendance correction"),
    "attendance.manage": ("attendance", "Manage shifts, holidays and attendance records"),

    "leave.self": ("leave", "Apply for leave and see own balances"),
    "leave.read.team": ("leave", "See team leave and balances"),
    "leave.read.org": ("leave", "See everyone's leave"),
    "leave.approve.team": ("leave", "Approve team leave requests"),
    "leave.approve.org": ("leave", "Approve any leave request (HR step)"),
    "leave.manage": ("leave", "Manage leave types, policies and balance adjustments"),

    "payroll.read": ("payroll", "See payroll runs and payslips of everyone"),
    "payroll.run": ("payroll", "Prepare and calculate payroll runs, add adjustments"),
    "payroll.approve": ("payroll", "Approve and lock payroll runs"),
    "payroll.manage": ("payroll", "Manage salary structures and compensation"),
    "payslip.self": ("payroll", "See own payslips"),

    "recruitment.read": ("recruitment", "See jobs, candidates and pipelines"),
    "recruitment.manage": ("recruitment", "Create jobs, move candidates, schedule interviews, make offers"),
    "recruitment.interview": ("recruitment", "See own interviews and submit feedback"),

    "onboarding.read": ("onboarding", "See onboarding and offboarding progress"),
    "onboarding.manage": ("onboarding", "Run onboarding/offboarding, exits, clearance and settlement"),
    "exit.self": ("onboarding", "Submit own resignation and see its progress"),

    "performance.self": ("performance", "Own goals, self-assessment"),
    "performance.team": ("performance", "Team goals and manager reviews"),
    "performance.manage": ("performance", "Run appraisal cycles, see all reviews"),

    "learning.self": ("learning", "Browse courses, enroll, track own progress"),
    "learning.team": ("learning", "See team learning and skills"),
    "learning.manage": ("learning", "Manage courses, assign training, skills"),

    "documents.self": ("documents", "Own documents and company-wide documents"),
    "documents.manage": ("documents", "Upload and manage all HR documents"),

    "announcements.read": ("announcements", "Read announcements"),
    "announcements.manage": ("announcements", "Publish announcements"),

    "reports.read": ("reports", "Workforce, attendance, leave and recruitment reports"),
    "reports.payroll": ("reports", "Payroll reports"),

    "ai.use": ("ai", "Use AI assistance (policy questions, summaries)"),
    "ai.console": ("ai", "Open the AI Intelligence console"),
}

_EMPLOYEE = {"directory.read", "attendance.self", "leave.self", "payslip.self", "performance.self", "learning.self",
             "documents.self", "announcements.read", "ai.use", "exit.self"}
_MANAGER = _EMPLOYEE | {"employee.read.team", "attendance.read.team", "attendance.approve.team", "leave.read.team",
                        "leave.approve.team", "performance.team", "learning.team", "recruitment.interview", "reports.read"}
_HR_EXEC = _EMPLOYEE | {"employee.read.org", "employee.write", "attendance.read.org", "attendance.approve.org",
                        "attendance.manage", "leave.read.org", "leave.approve.org", "recruitment.read",
                        "recruitment.manage", "recruitment.interview", "onboarding.read", "onboarding.manage",
                        "learning.team", "documents.manage", "announcements.manage", "reports.read", "performance.team"}
_HR_ADMIN = _HR_EXEC | {"employee.personal.read", "employee.salary.read", "leave.manage", "performance.manage",
                        "learning.manage", "workflows.manage", "roles.read", "audit.read", "ai.console", "users.manage",
                        "org.manage"}
_FINANCE = _EMPLOYEE | {"payroll.read", "payroll.run", "payroll.approve", "payroll.manage", "employee.salary.read",
                        "reports.read", "reports.payroll", "employee.read.org"}
_COMPANY_ADMIN = (set(PERMISSIONS) - {"platform.manage", "payroll.approve"})

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "super_admin": set(PERMISSIONS) - {"payroll.approve"},
    "company_admin": _COMPANY_ADMIN,
    "hr_admin": _HR_ADMIN,
    "hr_executive": _HR_EXEC,
    "manager": _MANAGER,
    "finance_manager": _FINANCE,
    "employee": _EMPLOYEE,
}
ROLE_INFO: dict[str, tuple[str, str]] = {
    "super_admin": ("Super Admin", "Platform owner. Manages organisations and every setting. Cannot approve payroll."),
    "company_admin": ("Company Admin", "Runs the organisation's HR system. Everything except approving payroll."),
    "hr_admin": ("HR Admin", "All employee records including personal data and salary, policies, workflows."),
    "hr_executive": ("HR Executive", "Day-to-day HR operations. No salary or personal data."),
    "manager": ("Department Manager", "Own team only: attendance, leave approvals, reviews, interviews."),
    "finance_manager": ("Finance / Payroll Manager", "Salary structures, payroll runs, approval and payslips."),
    "employee": ("Employee", "Own records, leave, attendance, payslips, goals and learning."),
}
ROLE_ORDER = list(ROLE_INFO)


@dataclass
class Principal:
    user_id: int
    org_id: int
    email: str
    name: str
    roles: list[str]
    permissions: set[str]
    employee_id: int | None = None
    # employee ids of direct and indirect reports (filled for anyone with *.team permissions)
    team_ids: set[int] = field(default_factory=set)
    is_platform_admin: bool = False
    session_id: int | None = None
    ip: str | None = None

    def can(self, perm: str) -> bool:
        return perm in self.permissions

    def can_any(self, *perms: str) -> bool:
        return any(p in self.permissions for p in perms)

    def employee_scope(self, module: str) -> set[int] | None:
        """Which employees' records of `module` this principal may read.
        None = every employee in the organisation; otherwise an explicit set (possibly empty)."""
        if self.can(f"{module}.read.org"):
            return None
        ids: set[int] = set()
        if self.employee_id is not None:
            ids.add(self.employee_id)
        if self.can(f"{module}.read.team"):
            ids |= self.team_ids
        return ids

    def may_see_employee(self, module: str, employee_id: int) -> bool:
        scope = self.employee_scope(module)
        return scope is None or employee_id in scope

    def is_self(self, employee_id: int | None) -> bool:
        return employee_id is not None and employee_id == self.employee_id
