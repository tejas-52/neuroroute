"""Who is asking, and what they may see.

A `Principal` is the person behind a desk request: employee id, department desk and role.
In this demo the dashboard picks one of the seeded personas and sends it in the
`X-NR-Persona` header. In a deployment the same object would come from SSO claims; nothing
downstream reads the header.

Access is enforced in the data layer, not in prompts:
- SQL: every request gets its own in-memory SQLite database that holds only the rows and
  columns this principal may read (`build_scoped_db`). A template or a model-written query
  cannot return what is not there.
- Retrieval: documents carry an access level and the index filters them before ranking.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

Desk = str  # "hr" | "support"


@dataclass(frozen=True)
class Principal:
    employee_id: str
    name: str
    desk: Desk
    role: str  # hr desk: employee | manager | hr ; support desk: agent | lead
    dept_id: str = ""
    reports: tuple[str, ...] = field(default=())

    @property
    def key(self) -> str:
        return f"{self.desk}:{self.role}:{self.employee_id}"


# document access levels each role may read
DOC_ACCESS: dict[Desk, dict[str, set[str]]] = {
    "hr": {"employee": {"all"}, "manager": {"all", "managers"}, "hr": {"all", "managers", "hr"}},
    "support": {"agent": {"agents"}, "lead": {"agents", "leads"}},
}
ACCESS_LABELS = {
    "all": "every employee", "managers": "managers and HR", "hr": "HR only",
    "agents": "support agents and leads", "leads": "support leads only",
}
ROLE_LABELS = {"employee": "Employee", "manager": "Manager", "hr": "HR admin", "agent": "Support agent", "lead": "Support lead"}
# who may add documents to a desk's knowledge base, and at which access levels
UPLOAD_ROLES = {"hr": {"hr"}, "support": {"lead"}}


def can_read(principal: Principal, access: str) -> bool:
    return access in DOC_ACCESS.get(principal.desk, {}).get(principal.role, set())


def readable_levels(principal: Principal) -> set[str]:
    return DOC_ACCESS.get(principal.desk, {}).get(principal.role, set())


# ---------------------------------------------------------------- scoped SQL
DIRECTORY_COLS = "record_id, data_status, employee_id, full_name, dept_id, role, work_mode, location, status"


def _in(ids: tuple[str, ...]) -> str:
    return "(" + ",".join("'" + i.replace("'", "''") + "'" for i in ids) + ")" if ids else "('')"


def scope_queries(p: Principal) -> dict[str, str]:
    """table -> SELECT over the source database that defines what this principal may read."""
    me = p.employee_id.replace("'", "''")
    if p.desk == "hr":
        if p.role == "hr":
            return {t: f"SELECT * FROM src.{t}" for t in
                    ("employees", "departments", "hr_profiles", "leave_balances", "leave_requests", "claims",
                     "performance_reviews")}
        people = (p.employee_id, *p.reports) if p.role == "manager" else (p.employee_id,)
        return {
            # the staff directory is visible to everyone: names, roles, teams, work mode
            "employees": f"SELECT {DIRECTORY_COLS} FROM src.employees WHERE status = 'Active'",
            "departments": "SELECT record_id, data_status, dept_id, name, head_employee_id FROM src.departments",
            # own profile in full; direct reports without salary band or HR notes
            "hr_profiles": (
                "SELECT record_id, data_status, employee_id, manager_id, grade, employment_type, probation_end, "
                "confirmation_status, notice_period_days, "
                f"CASE WHEN employee_id = '{me}' THEN salary_band_inr END AS salary_band_inr "
                f"FROM src.hr_profiles WHERE employee_id IN {_in(people)}"),
            "leave_balances": f"SELECT * FROM src.leave_balances WHERE employee_id IN {_in(people)}",
            "leave_requests": f"SELECT * FROM src.leave_requests WHERE employee_id IN {_in(people)}",
            "claims": f"SELECT * FROM src.claims WHERE employee_id IN {_in(people)}",
            "performance_reviews": f"SELECT * FROM src.performance_reviews WHERE employee_id IN {_in(people)}",
        }
    if p.desk == "support":
        q = {
            "employees": f"SELECT {DIRECTORY_COLS} FROM src.employees",
            "customers": "SELECT * FROM src.customers",
            "products": "SELECT record_id, data_status, record_id AS product_id, name, category FROM src.products",
            "open_tickets": "SELECT * FROM src.open_tickets",
            "tickets": "SELECT record_id, data_status, ticket_id, created_at, customer_id, product_id, category, priority, "
                       "subject, status, resolution_hours" + (", csat" if p.role == "lead" else "") + " FROM src.tickets",
        }
        if p.role == "lead":
            q["support_plans"] = "SELECT * FROM src.support_plans"
        else:  # agents see the plan and its entitlements, not what the customer pays
            q["support_plans"] = ("SELECT record_id, data_status, customer_id, plan, support_hours, "
                                  "training_sessions_per_quarter, renewal_date, success_manager_id FROM src.support_plans")
        return q
    return {}


def build_scoped_db(src_db: Path, p: Principal) -> sqlite3.Connection:
    """An in-memory database with only what `p` may read. The source file is attached read-only."""
    mem = sqlite3.connect("file::memory:", uri=True, check_same_thread=False)
    mem.execute("ATTACH DATABASE ? AS src", (f"file:{src_db}?mode=ro",))
    existing = {r[0] for r in mem.execute("SELECT name FROM src.sqlite_master WHERE type='table'")}
    for table, select in scope_queries(p).items():
        if table in existing:
            mem.execute(f'CREATE TABLE "{table}" AS {select}')
    mem.commit()
    mem.execute("DETACH DATABASE src")
    mem.row_factory = sqlite3.Row
    mem.execute("PRAGMA query_only = ON")
    return mem


def direct_reports(src: sqlite3.Connection, employee_id: str) -> tuple[str, ...]:
    rows = src.execute("SELECT employee_id FROM hr_profiles WHERE manager_id = ? AND confirmation_status != 'Exited' "
                       "ORDER BY employee_id", (employee_id,)).fetchall()
    return tuple(r[0] for r in rows)
