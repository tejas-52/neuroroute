"""Reviewed SQL workflows for the department desks.

Each template runs on the principal's *scoped* database (see access.py), so it can only
ever read rows that person may see. When a question asks about someone or something the
scope does not hold, the template says so plainly instead of guessing.

The answer sentence is deterministic and names the record ids it used, so the confidence
engine can check the model's answer against it and the final answer can cite them.
"""
from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.core.data_services import SqlResult
from app.departments.access import ROLE_LABELS, Principal
from app.tools.sql_tool import inr

LEAVE_LABEL = {"earned": "earned leave", "casual_sick": "casual/sick leave", "comp_off": "comp-off"}
PRIORITY_ORDER = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}
_PERSONAL = re.compile(r"\b(my|me|i|i'm|am i|mine|myself)\b", re.I)
_ADVICE = re.compile(r"\b(how(?! many| much (leave|is|are|do|does))|what should|what (do|must) i|next steps?|draft|reply|respond|response|handle|troubleshoot|fix|"
                     r"why|suggest|recommend|explain|summari[sz]e|write|check|must i|do i need|tell the customer|policy|rules?|"
                     r"should i|i should|can i (approve|offer|give)|matrix|playbook|say)\b",
                     re.I)


@dataclass
class DeskCtx:
    con: sqlite3.Connection
    principal: Principal
    now: datetime
    denied: list[str] = field(default_factory=list)  # access refusals, reported in the response notes

    def tables(self) -> set[str]:
        return {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def has_col(self, table: str, col: str) -> bool:
        return any(r[1] == col for r in self.con.execute(f'PRAGMA table_info("{table}")'))

    def rows(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.con.execute(sql, params).fetchall()

    def name(self, emp_id: str | None) -> str:
        if not emp_id:
            return "nobody"
        r = self.con.execute("SELECT full_name FROM employees WHERE employee_id = ?", (emp_id,)).fetchone()
        return f"{r[0]} ({emp_id})" if r else emp_id


@dataclass
class DeskIntent:
    name: str
    pattern: str
    build: Callable[[str, DeskCtx], SqlResult]
    roles: set[str] | None = None  # None = every role on the desk
    exclude: str | None = None  # a matching question is a policy question, not a records lookup
    supersedes: frozenset[str] = frozenset()  # narrower workflows this one already answers


def _ok(template: str, answer: str, rows: list[sqlite3.Row], sql: str = "", context_only: bool = False,
        extra_ids: list[str] | None = None) -> SqlResult:
    cols = list(rows[0].keys()) if rows else []
    ids = [r["record_id"] for r in rows if "record_id" in r.keys()] + list(extra_ids or [])
    statuses = {r["record_id"]: r["data_status"] for r in rows if "record_id" in r.keys() and "data_status" in r.keys()}
    for i in extra_ids or []:
        statuses.setdefault(i, "MOCK_SYNTHETIC")
    return SqlResult(ok=True, sql=sql or None, columns=cols, rows=[list(r) for r in rows[:200]], answer_text=answer,
                     record_ids=list(dict.fromkeys(ids))[:50], data_statuses=statuses, template=template,
                     context_only=context_only)


def _denied(ctx: DeskCtx, template: str, what: str) -> SqlResult:
    role = ROLE_LABELS.get(ctx.principal.role, ctx.principal.role)
    msg = f"Access restricted: {what} is not visible to the {role} role, so I can't share it."
    ctx.denied.append(f"{template}: {what} withheld for role {ctx.principal.role}")
    return SqlResult(ok=True, answer_text=msg, template=f"{template} (access restricted)")


def _num(v: Any) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


# ---------------------------------------------------------------- people resolution
def find_people(q: str, ctx: DeskCtx, prefer: set[str] | None = None) -> tuple[list[str], list[str]]:
    """Employees the question names, by id or by name. Returns (ids, ambiguous first names).
    prefer: when a first name is shared, the ids that make sense here (e.g. people with tickets)."""
    ids = [m.upper() for m in re.findall(r"\bemp-\d{3}\b", q, re.I)]
    if "employees" not in ctx.tables():
        return ids, []
    rows = ctx.rows("SELECT employee_id, full_name FROM employees")
    low = q.lower()
    ambiguous = []
    by_first: dict[str, list[tuple[str, str]]] = {}
    for r in rows:
        by_first.setdefault(r["full_name"].split()[0].lower(), []).append((r["employee_id"], r["full_name"]))
    for first, people in by_first.items():
        if not re.search(rf"\b{re.escape(first)}\b", low):
            continue
        exact = [pid for pid, full in people if re.search(rf"\b{re.escape(full.lower().rstrip('.'))}\b", low)]
        if exact:
            ids += exact
        elif len(people) == 1:
            ids.append(people[0][0])
        elif prefer and len([pid for pid, _ in people if pid in prefer]) == 1:
            ids += [pid for pid, _ in people if pid in prefer]
        else:
            ambiguous.append(first.title())
    me = ctx.principal.employee_id
    return [i for i in dict.fromkeys(ids) if i != me or not _PERSONAL.search(q)], ambiguous


def _subjects(q: str, ctx: DeskCtx, intent: str) -> tuple[list[str], SqlResult | None]:
    """Whom an HR records question is about: the people it names, else the asker."""
    ids, ambiguous = find_people(q, ctx)
    if ambiguous and not ids:
        names = ", ".join(ambiguous)
        return [], SqlResult(ok=True, template=f"{intent} (clarify)",
                             answer_text=f"More than one employee is called {names}. Please give the employee id (for example EMP-015).")
    return (ids or [ctx.principal.employee_id]), None


def _in_scope(ctx: DeskCtx, table: str, emp_id: str) -> bool:
    return ctx.con.execute(f'SELECT 1 FROM "{table}" WHERE employee_id = ? LIMIT 1', (emp_id,)).fetchone() is not None


# ---------------------------------------------------------------- HR templates
def hr_leave_balance(q: str, ctx: DeskCtx) -> SqlResult:
    people, early = _subjects(q, ctx, "leave_balance")
    if early:
        return early
    parts, rows_all = [], []
    for emp in people:
        if not _in_scope(ctx, "leave_balances", emp):
            return _denied(ctx, "leave_balance", f"the leave balance of {ctx.name(emp)}")
        rows = ctx.rows("SELECT * FROM leave_balances WHERE employee_id = ? ORDER BY CASE leave_type "
                        "WHEN 'earned' THEN 1 WHEN 'casual_sick' THEN 2 ELSE 3 END", (emp,))
        rows_all += rows
        segs = []
        for r in rows:
            if r["leave_type"] == "comp_off" and not r["available"] and not r["taken"]:
                continue
            s = f"{_num(r['available'])} days of {LEAVE_LABEL.get(r['leave_type'], r['leave_type'])} available ({r['record_id']}"
            if r["leave_type"] == "earned":
                s += (f": carried forward {_num(r['carried_forward'])} + accrued {_num(r['accrued_to_date'])} − taken "
                      f"{_num(r['taken'])} − booked {_num(r['booked'])}")
            s += ")"
            if r["pending_approval"]:
                s += f", with {_num(r['pending_approval'])} more days waiting for approval"
            segs.append(s)
        who = "You have" if emp == ctx.principal.employee_id else f"{ctx.name(emp)} has"
        fy = rows[0]["fiscal_year"] if rows else ""
        asof = rows[0]["as_of"] if rows else ""
        parts.append(f"{who} " + "; ".join(segs) + f" in {fy}, as of {asof}.")
    return _ok("leave_balance", " ".join(parts), rows_all, "SELECT * FROM leave_balances WHERE employee_id IN (...)")


def hr_leave_requests(q: str, ctx: DeskCtx) -> SqlResult:
    people, early = _subjects(q, ctx, "leave_requests")
    if early:
        return early
    out, rows_all = [], []
    for emp in people:
        if not _in_scope(ctx, "leave_requests", emp):
            return _denied(ctx, "leave_requests", f"the leave requests of {ctx.name(emp)}")
        rows = ctx.rows("SELECT * FROM leave_requests WHERE employee_id = ? ORDER BY start_date DESC", (emp,))
        if re.search(r"reject|declin", q, re.I):
            rows = [r for r in rows if r["status"] == "rejected"] or rows
        elif re.search(r"pending|waiting|status", q, re.I):
            rows = [r for r in rows if r["status"] == "pending" or r["start_date"] >= ctx.now.date().isoformat()] or rows[:3]
        rows = rows[:5]
        rows_all += rows
        who = "Your" if emp == ctx.principal.employee_id else f"{ctx.name(emp)}'s"
        if not rows:
            out.append(f"{who} leave requests: none on record.")
            continue
        items = [f"{r['request_id']} {LEAVE_LABEL.get(r['leave_type'], r['leave_type'])} {r['start_date']} to {r['end_date']} "
                 f"({_num(r['working_days'])} working days) is {r['status']}"
                 + (f" by {ctx.name(r['approver_id'])}" if r["status"] in ("approved", "rejected") else
                    f", waiting for {ctx.name(r['approver_id'])}")
                 + (f" — reason given: {r['reason']}" if r["reason"] else "") for r in rows]
        out.append(f"{who} leave requests: " + "; ".join(items) + ".")
    return _ok("leave_requests", " ".join(out), rows_all, "SELECT * FROM leave_requests WHERE employee_id = ?")


def hr_pending_approvals(q: str, ctx: DeskCtx) -> SqlResult:
    p = ctx.principal
    if p.role == "employee":
        return _denied(ctx, "pending_approvals", "the approval queue (it belongs to managers and HR)")
    where, params = ("status = 'pending'", ()) if p.role == "hr" else ("status = 'pending' AND approver_id = ?", (p.employee_id,))
    lv = ctx.rows(f"SELECT * FROM leave_requests WHERE {where} ORDER BY start_date", params)
    cwhere = ("status IN ('submitted','manager_approved')", ()) if p.role == "hr" else \
        ("status = 'submitted' AND approver_id = ?", (p.employee_id,))
    cl = ctx.rows(f"SELECT * FROM claims WHERE {cwhere[0]} ORDER BY submitted_on", cwhere[1])
    parts = []
    if lv:
        parts.append(f"{len(lv)} leave request(s): " + "; ".join(
            f"{r['request_id']} {ctx.name(r['employee_id'])} {LEAVE_LABEL.get(r['leave_type'], r['leave_type'])} "
            f"{r['start_date']} to {r['end_date']} ({_num(r['working_days'])} days)" for r in lv))
    if cl:
        parts.append(f"{len(cl)} claim(s): " + "; ".join(
            f"{r['claim_id']} {ctx.name(r['employee_id'])} {r['category'].replace('_', ' ')} {inr(r['amount_inr'])} "
            f"(limit {inr(r['policy_limit_inr'])}, {r['status'].replace('_', ' ')})" for r in cl))
    scope = "across the company" if p.role == "hr" else "waiting for your approval"
    answer = (f"Pending {scope}: " + ". ".join(parts) + ".") if parts else f"Nothing is pending {scope}."
    return _ok("pending_approvals", answer, lv + cl, "SELECT * FROM leave_requests/claims WHERE status pending")


def hr_on_leave(q: str, ctx: DeskCtx) -> SqlResult:
    p = ctx.principal
    if p.role == "employee" and re.search(r"team|who|anyone|colleague", q, re.I):
        return _denied(ctx, "who_is_on_leave", "other people's leave dates")
    today = ctx.now.date()
    if re.search(r"next week", q, re.I):
        start = today + timedelta(days=7 - today.weekday())
        end = start + timedelta(days=6)
    elif re.search(r"today", q, re.I):
        start = end = today
    elif re.search(r"this month|december", q, re.I):
        start, end = today, today.replace(day=31) if today.month == 12 else today + timedelta(days=30)
    else:
        start, end = today, today + timedelta(days=13)
    rows = ctx.rows("SELECT * FROM leave_requests WHERE status IN ('approved','pending') AND start_date <= ? AND end_date >= ? "
                    "ORDER BY start_date", (end.isoformat(), start.isoformat()))
    if not rows:
        return _ok("who_is_on_leave", f"No approved or pending leave between {start} and {end} in your scope.", [])
    items = [f"{ctx.name(r['employee_id'])} {r['start_date']} to {r['end_date']} ({r['status']}, {r['request_id']})" for r in rows]
    return _ok("who_is_on_leave", f"Leave between {start} and {end}: " + "; ".join(items) + ".", rows,
               "SELECT * FROM leave_requests WHERE dates overlap")


def hr_claims(q: str, ctx: DeskCtx) -> SqlResult:
    people, early = _subjects(q, ctx, "claims")
    if early:
        return early
    out, rows_all = [], []
    for emp in people:
        if not _in_scope(ctx, "claims", emp):
            return _denied(ctx, "claims", f"the reimbursement claims of {ctx.name(emp)}")
        rows = ctx.rows("SELECT * FROM claims WHERE employee_id = ? ORDER BY submitted_on DESC", (emp,))
        open_ = [r for r in rows if r["status"] not in ("paid", "rejected")]
        show = open_ + [r for r in rows if r not in open_][: max(0, 4 - len(open_))]
        rows_all += show
        who = "Your" if emp == ctx.principal.employee_id else f"{ctx.name(emp)}'s"
        if not show:
            out.append(f"{who} claims: none on record.")
            continue
        items = [f"{r['claim_id']} {r['category'].replace('_', ' ')} {inr(r['amount_inr'])} submitted {r['submitted_on']} is "
                 f"{r['status'].replace('_', ' ')}" + (f" (approver {ctx.name(r['approver_id'])})" if r["status"] == "submitted" else "")
                 + (f" — {r['note']}" if r["note"] else "") for r in show]
        out.append(f"{who} claims: " + "; ".join(items) + f". {len(open_)} still open.")
    return _ok("claims", " ".join(out), rows_all, "SELECT * FROM claims WHERE employee_id = ?")


def hr_manager(q: str, ctx: DeskCtx) -> SqlResult:
    people, early = _subjects(q, ctx, "manager")
    if early:
        return early
    emp = people[0]
    r = ctx.con.execute("SELECT * FROM hr_profiles WHERE employee_id = ?", (emp,)).fetchone()
    if r is None:
        # reporting lines of other people are directory data only for managers and HR
        return _denied(ctx, "manager", f"the reporting line of {ctx.name(emp)}")
    me = emp == ctx.principal.employee_id
    if not r["manager_id"]:
        ans = (f"{'You have' if me else ctx.name(emp) + ' has'} no line manager on record ({r['record_id']}); "
               "department heads report to the directors.")
    else:
        ans = f"{'You report' if me else ctx.name(emp) + ' reports'} to {ctx.name(r['manager_id'])} ({r['record_id']})."
    return _ok("manager", ans, [r], "SELECT manager_id FROM hr_profiles WHERE employee_id = ?")


def hr_team(q: str, ctx: DeskCtx) -> SqlResult:
    p = ctx.principal
    if p.role == "employee":
        rows = ctx.rows("SELECT e.* FROM employees e JOIN employees me ON me.dept_id = e.dept_id WHERE me.employee_id = ? "
                        "ORDER BY e.employee_id", (p.employee_id,))
        names = ", ".join(f"{r['full_name']} ({r['employee_id']}, {r['role']})" for r in rows if r["employee_id"] != p.employee_id)
        return _ok("team", f"Your department colleagues (staff directory): {names}.", rows, "SELECT FROM employees WHERE dept_id = mine")
    mgr = p.employee_id
    rows = ctx.rows("SELECT h.*, e.full_name, e.role AS job_role FROM hr_profiles h JOIN employees e USING (employee_id) "
                    "WHERE h.manager_id = ? ORDER BY h.employee_id", (mgr,))
    if not rows:
        return _ok("team", "You have no direct reports on record.", [])
    items = [f"{r['full_name']} ({r['employee_id']}, {r['job_role']}, grade {r['grade']}, {r['confirmation_status'].lower()})" for r in rows]
    return _ok("team", f"{len(rows)} direct reports: " + "; ".join(items) + ".", rows,
               "SELECT FROM hr_profiles WHERE manager_id = me")


def hr_profile(q: str, ctx: DeskCtx) -> SqlResult:
    people, early = _subjects(q, ctx, "profile")
    if early:
        return early
    emp = people[0]
    r = ctx.con.execute("SELECT * FROM hr_profiles WHERE employee_id = ?", (emp,)).fetchone()
    if r is None:
        return _denied(ctx, "profile", f"the HR profile of {ctx.name(emp)}")
    who = "You are" if emp == ctx.principal.employee_id else f"{ctx.name(emp)} is"
    ans = (f"{who} grade {r['grade']}, {r['employment_type'].lower()}; probation ended {r['probation_end']} "
           f"and the status is {r['confirmation_status'].lower()}; notice period {r['notice_period_days']} days ({r['record_id']}).")
    if r["confirmation_status"] == "On probation" or r["probation_end"] >= ctx.now.date().isoformat():
        ans = ans.replace(f"probation ended {r['probation_end']}", f"probation ends {r['probation_end']}")
    return _ok("profile", ans, [r], "SELECT * FROM hr_profiles WHERE employee_id = ?")


def hr_salary(q: str, ctx: DeskCtx) -> SqlResult:
    people, early = _subjects(q, ctx, "salary_band")
    if early:
        return early
    emp = people[0]
    r = ctx.con.execute("SELECT * FROM hr_profiles WHERE employee_id = ?", (emp,)).fetchone()
    if r is None or not ctx.has_col("hr_profiles", "salary_band_inr") or not r["salary_band_inr"]:
        return _denied(ctx, "salary_band", f"the salary band of {ctx.name(emp)}")
    who = "Your" if emp == ctx.principal.employee_id else f"{ctx.name(emp)}'s"
    return _ok("salary_band", f"{who} grade is {r['grade']} and the salary band is {r['salary_band_inr']} a year "
                              f"({r['record_id']}). Individual salary figures are not held in this system.", [r],
               "SELECT grade, salary_band_inr FROM hr_profiles WHERE employee_id = ?")


def hr_reviews(q: str, ctx: DeskCtx) -> SqlResult:
    p = ctx.principal
    named, ambiguous = find_people(q, ctx)
    team = re.search(r"\bteam\b|reports|everyone|all", q, re.I) and p.role in ("manager", "hr")
    if named:
        people = named
    elif team:
        people = [r[0] for r in ctx.rows("SELECT employee_id FROM performance_reviews WHERE employee_id != ?", (p.employee_id,))]
    else:
        people = [p.employee_id]
    rows = []
    for emp in people:
        if not _in_scope(ctx, "performance_reviews", emp):
            return _denied(ctx, "reviews", f"the performance review of {ctx.name(emp)}")
        rows += ctx.rows("SELECT * FROM performance_reviews WHERE employee_id = ? ORDER BY cycle DESC", (emp,))
    if not rows:
        return _ok("reviews", "No performance reviews on record.", [])
    items = [f"{ctx.name(r['employee_id'])}: {r['cycle']} rating {r['rating']}/5, {r['status']} {r['completed_on'] or ''}".rstrip()
             + (", on a performance improvement plan" if r["on_pip"] == "yes" else "") + f" ({r['record_id']})" for r in rows]
    return _ok("reviews", "Performance reviews: " + "; ".join(items) + ".", rows, "SELECT * FROM performance_reviews")


def hr_pip(q: str, ctx: DeskCtx) -> SqlResult:
    p = ctx.principal
    if p.role == "employee":
        return _denied(ctx, "pip_list", "who is on a performance improvement plan")
    rows = ctx.rows("SELECT * FROM performance_reviews WHERE on_pip = 'yes' AND employee_id != ? ORDER BY employee_id",
                    (p.employee_id,) if p.role == "manager" else ("",))
    scope = "across the company" if p.role == "hr" else "in your team"
    if not rows:
        return _ok("pip_list", f"Nobody {scope} is on a performance improvement plan.", [])
    return _ok("pip_list", f"{len(rows)} {'person' if len(rows) == 1 else 'people'} {scope} on a performance improvement plan: "
               + "; ".join(f"{ctx.name(r['employee_id'])}, {r['cycle']} rating {r['rating']}/5 ({r['record_id']})" for r in rows) + ".",
               rows, "SELECT * FROM performance_reviews WHERE on_pip = 'yes'")


def hr_overview(q: str, ctx: DeskCtx) -> SqlResult:
    c = lambda sql: ctx.con.execute(sql).fetchone()[0]  # noqa: E731
    lv = c("SELECT COUNT(*) FROM leave_requests WHERE status='pending'")
    cl = c("SELECT COUNT(*) FROM claims WHERE status IN ('submitted','manager_approved')")
    cl_amt = c("SELECT COALESCE(SUM(amount_inr),0) FROM claims WHERE status IN ('submitted','manager_approved')")
    pip = ctx.rows("SELECT * FROM performance_reviews WHERE on_pip='yes'")
    prob = ctx.rows("SELECT * FROM hr_profiles WHERE confirmation_status='On probation'")
    low = ctx.rows("SELECT * FROM leave_balances WHERE leave_type='earned' AND carried_forward + accrued_to_date >= 30")
    ans = (f"HR overview as of {ctx.now.date()}: {lv} leave requests pending; {cl} claims open worth {inr(cl_amt)}; "
           f"{len(pip)} employees on a performance improvement plan ({', '.join(ctx.name(r['employee_id']) for r in pip) or 'none'}); "
           f"{len(prob)} on probation; {len(low)} employees at or above the 30-day earned-leave carry-forward cap.")
    return _ok("hr_overview", ans, pip + prob, "SELECT COUNT(*) ... (leave_requests, claims, performance_reviews, hr_profiles)")


HR_INTENTS = [
    DeskIntent("hr_overview", r"hr (summary|overview|dashboard)|(how many|count|number of) .*(on (a )?pip|probation|open claims)",
               hr_overview, roles={"hr"}, supersedes=frozenset({"pending_approvals", "claims", "leave_requests"})),
    DeskIntent("pending_approvals", r"(pending|awaiting|waiting).{0,40}(approv|for me|my approval)|approv\w* (pending|waiting|queue)|"
               r"what (do|should) i (need to )?approve|approval queue|team'?s? pending|"
               r"(leave requests?|claims?) .{0,30}(pending|awaiting)|pending (leave|claims?|requests?)", hr_pending_approvals,
               supersedes=frozenset({"claims", "leave_requests"})),
    DeskIntent("who_is_on_leave", r"(who|anyone|which (people|colleagues)).{0,30}(on|off|taking|away on) leave|on leave (today|this|next)|"
               r"team'?s? leave|leave calendar|out of office", hr_on_leave, supersedes=frozenset({"team"})),
    DeskIntent("pip_list", r"(who|which (employees|people)|anyone|list).{0,40}(\bpip\b|performance improvement plan)", hr_pip,
               supersedes=frozenset({"reviews"})),
    DeskIntent("salary_band", r"salary|pay band|\bctc\b|compensation|how much (do|does) .* (earn|make)", hr_salary,
               exclude=r"increment guideline|how (are|is) .* (decided|calculated)|payroll date|when is (salary|pay)"),
    DeskIntent("reviews", r"(performance )?review|rating|appraisal|\bpip\b", hr_reviews,
               exclude=r"how (does|do|is) .*(review|appraisal) (work|process)|review process|calibration guide|when (is|are) .* reviews?|"
               r"increment|for a rating of",
               supersedes=frozenset({"team"})),
    DeskIntent("claims", r"claims?|reimburs", hr_claims,
               exclude=r"how (do|can|to|should) (i|we|employees)? ?(claim|submit|file)|limit|policy|eligible|what can i claim|allowance|"
               r"(check|look for|verify) before approv|how (do|should) (i|a manager|managers) approve|approval rules"),
    DeskIntent("leave_requests", r"leave (request|application)s?|(was|is|has) (my|\w+'s) leave .*(approved|rejected|declined)|"
               r"why was .* leave .* rejected|status of (my )?leave", hr_leave_requests),
    DeskIntent("leave_balance", r"(leave|leaves|\bel\b|pto|vacation|casual|sick|comp.?off).{0,40}(balance|left|remaining|available|do i have|does \w+ have)|"
               r"(balance|left|remaining|available).{0,30}(leave|leaves|days off)|how many (days of )?(leave|leaves|days off)",
               hr_leave_balance, exclude=r"per (year|quarter|month)|entitle|accru(e|al) (rate|policy)|how (is|are) .* (calculated|accrued)|policy"),
    DeskIntent("manager", r"who is (my|\w+'s) (line |reporting )?manager|(my|reporting|line) manager\b|who do(es)? (i|\w+) report to|my boss",
               hr_manager),
    DeskIntent("team", r"my team|direct reports|who reports to me|team members|my colleagues", hr_team),
    DeskIntent("profile", r"(my|am i|\w+'s) (probation|confirmation|notice period|grade|level)|probation (end|over)|am i confirmed|"
               r"(balance|band|role) and (grade|notice period|probation)|"
               r"when (does|will) my probation|my employment type", hr_profile),
]


# ---------------------------------------------------------------- Support templates
def _fmt_dt(s: str) -> str:
    return s.replace("T", " ") if s else "n/a"


def _left(ctx: DeskCtx, due: str) -> str:
    try:
        d = datetime.fromisoformat(due)
    except ValueError:
        return ""
    mins = int((d - ctx.now).total_seconds() // 60)
    if mins < 0:
        h, m = divmod(-mins, 60)
        return f"overdue by {h} h {m} min" if h < 48 else f"overdue by {h // 24} days"
    h, m = divmod(mins, 60)
    return f"{h} h {m} min left" if h < 48 else f"{h // 24} days left"


def _customer_name(ctx: DeskCtx, cust: str) -> str:
    r = ctx.con.execute("SELECT name FROM customers WHERE customer_id = ?", (cust,)).fetchone()
    return f"{r[0]} ({cust})" if r else cust


def _product_name(ctx: DeskCtx, prd: str) -> str:
    r = ctx.con.execute("SELECT name FROM products WHERE product_id = ?", (prd,)).fetchone()
    return f"{r[0]} ({prd})" if r else prd


def ticket_card(ctx: DeskCtx, r: sqlite3.Row, detail: bool = True) -> str:
    s = (f"{r['ticket_id']} for {_customer_name(ctx, r['customer_id'])}, {r['plan']} plan: {r['priority']} {r['category']} "
         f"\"{r['subject']}\" on {_product_name(ctx, r['product_id'])}. Status {r['status']}, assigned to {ctx.name(r['assigned_to'])}, "
         f"escalation tier {r['escalation_tier']}. First response due {_fmt_dt(r['first_response_due'])} "
         f"({'sent' if r['first_responded'] == 'yes' else 'not sent yet'}); resolution due {_fmt_dt(r['resolution_due'])} "
         f"({_left(ctx, r['resolution_due'])}). SLA breached: {r['sla_breached']}"
         + (" (the first response is overdue)" if r["first_responded"] != "yes" and r["first_response_due"] < ctx.now.isoformat()
            else "") + ".")
    if detail:
        s += f" Customer wrote: {r['description']} (sentiment {r['sentiment']})."
    return s


def sup_ticket(q: str, ctx: DeskCtx) -> SqlResult:
    ids = [m.upper() for m in re.findall(r"\btck-\d{3,4}\b", q, re.I)]
    rows = [r for t in ids for r in ctx.rows("SELECT * FROM open_tickets WHERE ticket_id = ?", (t,))]
    if not rows:
        hist = [r for t in ids for r in ctx.rows("SELECT * FROM tickets WHERE ticket_id = ?", (t,))]
        if hist:
            items = [f"{r['ticket_id']} ({r['created_at'][:10]}, {r['priority']}, {r['category']}): \"{r['subject']}\" — {r['status']}, "
                     f"resolved in {r['resolution_hours']} h" for r in hist]
            return _ok("ticket", "Closed ticket history: " + "; ".join(items) + ".", hist, "SELECT * FROM tickets WHERE ticket_id = ?")
        return SqlResult(ok=False, template="ticket", error=f"no ticket {', '.join(ids)} in the queue or history")
    card = " ".join(ticket_card(ctx, r) for r in rows)
    return _ok("ticket", card, rows, "SELECT * FROM open_tickets WHERE ticket_id = ?")


def _customers_named(q: str, ctx: DeskCtx) -> list[str]:
    ids = [m.upper() for m in re.findall(r"\bcust-\d{3}\b", q, re.I)]
    low = q.lower()
    for r in ctx.rows("SELECT customer_id, name FROM customers"):
        if r["name"] and re.search(rf"\b{re.escape(r['name'].lower())}\b", low):
            ids.append(r["customer_id"])
    return list(dict.fromkeys(ids))


def sup_customer(q: str, ctx: DeskCtx) -> SqlResult:
    custs = _customers_named(q, ctx)
    if not custs:
        return SqlResult(ok=False, template="customer", error="no customer named")
    parts, rows_all = [], []
    asks_fee = re.search(r"fee|pay|price|cost|revenue|worth", q, re.I)
    if asks_fee and not ctx.has_col("support_plans", "monthly_fee_inr"):
        return _denied(ctx, "customer_plan", "what a customer pays for support")
    for c in custs:
        plan = ctx.rows("SELECT * FROM support_plans WHERE customer_id = ?", (c,))
        tix = ctx.rows("SELECT * FROM open_tickets WHERE customer_id = ? ORDER BY priority, resolution_due", (c,))
        rows_all += plan + tix
        s = _customer_name(ctx, c) + ": "
        if plan:
            p = plan[0]
            s += (f"{p['plan']} plan ({p['record_id']}), support hours {p['support_hours']}, "
                  f"{p['training_sessions_per_quarter']} training sessions a quarter, renews {p['renewal_date']}")
            if "monthly_fee_inr" in p.keys():
                s += f", fee {inr(p['monthly_fee_inr'])} a month"
            s += ". "
        s += (f"{len(tix)} open ticket(s): " + "; ".join(
            f"{t['ticket_id']} {t['priority']} \"{t['subject']}\" ({t['status']}, {_left(ctx, t['resolution_due'])}"
            + (", SLA breached" if t["sla_breached"] == "yes" else "") + ")" for t in tix) + ".") if tix else "No open tickets."
        parts.append(s)
    return _ok("customer", " ".join(parts), rows_all, "SELECT FROM support_plans, open_tickets WHERE customer_id = ?")


def _queue_sort(rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
    return sorted(rows, key=lambda r: (r["sla_breached"] != "yes", PRIORITY_ORDER.get(r["priority"], 9), r["resolution_due"]))


def sup_my_queue(q: str, ctx: DeskCtx) -> SqlResult:
    me = ctx.principal.employee_id
    assignees = {r[0] for r in ctx.rows("SELECT DISTINCT assigned_to FROM open_tickets")}
    named, ambiguous = find_people(q, ctx, prefer=assignees)
    if ambiguous and not named:
        return SqlResult(ok=True, template="queue (clarify)", answer_text=(
            f"More than one person is called {', '.join(ambiguous)}. Please give the employee id (for example EMP-020)."))
    who = named[0] if named else me
    rows = _queue_sort(ctx.rows("SELECT * FROM open_tickets WHERE assigned_to = ?", (who,)))
    if not rows:
        return _ok("queue", f"No open tickets are assigned to {ctx.name(who)}.", [])
    breached = sum(r["sla_breached"] == "yes" for r in rows)
    top = rows[:6]
    items = [f"{r['ticket_id']} {r['priority']} \"{r['subject']}\" for {_customer_name(ctx, r['customer_id'])} "
             f"({r['status']}, {_left(ctx, r['resolution_due'])}" + (", SLA breached" if r["sla_breached"] == "yes" else "") + ")"
             for r in top]
    lead = "You have" if who == me else f"{ctx.name(who)} has"
    return _ok("queue", f"{lead} {len(rows)} open tickets, {breached} past an SLA. Work them in this order (breached first, then "
                        f"priority, then due time): " + "; ".join(items) + ("; …" if len(rows) > 6 else "") + ".",
               top, "SELECT * FROM open_tickets WHERE assigned_to = ? ORDER BY breached, priority, resolution_due")


def sup_sla(q: str, ctx: DeskCtx) -> SqlResult:
    mine = bool(re.search(r"\bmy\b|assigned to me", q, re.I))
    rows = ctx.rows("SELECT * FROM open_tickets" + (" WHERE assigned_to = ?" if mine else ""),
                    (ctx.principal.employee_id,) if mine else ())
    breached = _queue_sort([r for r in rows if r["sla_breached"] == "yes"])
    soon_limit = (ctx.now + timedelta(hours=4)).isoformat(timespec="minutes")
    soon = _queue_sort([r for r in rows if r["sla_breached"] != "yes" and r["resolution_due"] <= soon_limit])
    scope = "your queue" if mine else "the whole queue"
    p1 = [r for r in breached if r["priority"] in ("P1", "P2")]
    ans = (f"In {scope}, {len(breached)} of {len(rows)} open tickets are past an SLA ({len(p1)} of them P1/P2)"
           + (": " + "; ".join(f"{r['ticket_id']} {r['priority']} {_customer_name(ctx, r['customer_id'])} ({_left(ctx, r['resolution_due'])})"
                               for r in breached[:6]) + ("; …" if len(breached) > 6 else "") if breached else "")
           + f". Due within 4 hours and not yet breached: "
           + ("; ".join(f"{r['ticket_id']} {r['priority']} ({_left(ctx, r['resolution_due'])})" for r in soon) if soon else "none")
           + ".")
    return _ok("sla_status", ans, (breached[:6] + soon), "SELECT * FROM open_tickets WHERE sla_breached = 'yes' OR due < now + 4h")


def sup_queue_stats(q: str, ctx: DeskCtx) -> SqlResult:
    wants_csat = bool(re.search(r"csat|satisfaction", q, re.I))
    if wants_csat and not ctx.has_col("tickets", "csat"):
        return _denied(ctx, "queue_stats", "CSAT analytics (support leads only)")
    by_pri = ctx.rows("SELECT priority, COUNT(*) n, SUM(sla_breached='yes') b FROM open_tickets GROUP BY priority ORDER BY priority")
    by_agent = ctx.rows("SELECT assigned_to, COUNT(*) n, SUM(sla_breached='yes') b FROM open_tickets GROUP BY assigned_to ORDER BY n DESC")
    total = sum(r["n"] for r in by_pri)
    ans = (f"Open queue: {total} tickets. By priority: " + ", ".join(f"{r['priority']} {r['n']} ({r['b']} breached)" for r in by_pri)
           + ". By assignee: " + ", ".join(f"{ctx.name(r['assigned_to'])} {r['n']} ({r['b']} breached)" for r in by_agent) + ".")
    if ctx.has_col("tickets", "csat"):
        cs = ctx.con.execute("SELECT ROUND(AVG(csat),2), COUNT(csat) FROM tickets WHERE csat IS NOT NULL").fetchone()
        worst = ctx.rows("SELECT category, ROUND(AVG(csat),2) a, COUNT(csat) n FROM tickets WHERE csat IS NOT NULL "
                         "GROUP BY category HAVING n >= 3 ORDER BY a LIMIT 2")
        ans += (f" CSAT on closed tickets: {cs[0]} average over {cs[1]} rated tickets; lowest categories: "
                + ", ".join(f"{r['category']} {r['a']}" for r in worst) + ".")
    return _ok("queue_stats", ans, [], "SELECT priority/assigned_to, COUNT(*) FROM open_tickets GROUP BY ...")


SUPPORT_INTENTS = [
    DeskIntent("ticket", r"\btck-\d{3,4}\b", sup_ticket, supersedes=frozenset({"sla_status", "customer", "queue"})),
    DeskIntent("queue_stats", r"queue (health|stats|summary|overview)|backlog|tickets by (priority|agent|assignee)|workload|csat|"
               r"satisfaction score|how many (open )?tickets (are|do we)", sup_queue_stats, supersedes=frozenset({"sla_status"}),
               exclude=r"target|goal|playbook"),
    DeskIntent("sla_status", r"breach|overdue|past (the )?(due|sla)|due (soon|today)|at risk|sla status|about to miss", sup_sla),
    DeskIntent("queue", r"my (queue|tickets|open tickets)|assigned to (me|\w+)|what should i work on|what('s| is) next|prioriti[sz]e my|"
               r"'s (queue|tickets)", sup_my_queue),
    DeskIntent("customer", r"\bcust-\d{3}\b|(which|what) (support )?plan|plan (is|does|for)|renew|customer .*(tickets|plan)|"
               r"what do(es)? (they|\w+) pay",
               sup_customer),
]


def matches(question: str, intents: list[DeskIntent], role: str) -> list[tuple[DeskIntent, re.Match]]:
    low = question.lower()
    out = []
    for i in intents:
        if i.roles is not None and role not in i.roles:
            continue
        m = re.search(i.pattern, low)
        if m and not (i.exclude and re.search(i.exclude, low)):
            out.append((i, m))
    covered = set().union(*(i.supersedes for i, _ in out)) if out else set()
    return [(i, m) for i, m in out if i.name not in covered]


def _merge(results: list[SqlResult]) -> SqlResult:
    if len(results) == 1:
        return results[0]
    ids, statuses, rows = [], {}, []
    for r in results:
        ids += r.record_ids
        statuses |= r.data_statuses
        rows += r.rows
    return SqlResult(ok=True, answer_text=" ".join(r.answer_text or "" for r in results).strip(),
                     record_ids=list(dict.fromkeys(ids))[:50], data_statuses=statuses, rows=rows[:200],
                     template=" + ".join(r.template or "?" for r in results),
                     sql="; ".join(r.sql for r in results if r.sql) or None,
                     context_only=any(r.context_only for r in results))


def run_desk_template(question: str, ctx: DeskCtx) -> SqlResult:
    """Run every desk workflow the question asks for (at most three) and merge their answers.

    If the question also asks for advice ("what should I check", "how do I reply"), the records
    become context for the model instead of the final answer."""
    intents = HR_INTENTS if ctx.principal.desk == "hr" else SUPPORT_INTENTS
    found = matches(question, intents, ctx.principal.role)
    if not found and ctx.principal.desk == "support" and _customers_named(question, ctx):
        found = [(SUPPORT_INTENTS[-1], None)]
    if not found:
        return SqlResult(ok=False, error="no desk workflow matches this question")
    results, rest = [], question.lower()
    for intent, m in found[:3]:
        if m is not None:
            rest = rest.replace(m.group(0), " ")
        try:
            res = intent.build(question, ctx)
        except sqlite3.Error as e:
            res = SqlResult(ok=False, error=f"{type(e).__name__}: {e}", template=intent.name)
        if res.ok:
            results.append(res)
    if not results:
        return SqlResult(ok=False, error="the desk workflow found no records", template=found[0][0].name)
    merged = _merge(results)
    denied = "access restricted" in (merged.template or "")
    if not denied and _ADVICE.search(rest):
        merged.context_only = True
    return merged
