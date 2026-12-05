"""SQL access to the enterprise database.

Two layers:
1. Intent templates: parameterised, reviewed queries for common business questions.
   Fast, safe and exact; their result is stated in a deterministic sentence that the
   confidence engine uses as a hard check.
2. Guarded free-form SQL (text-to-SQL from a model): SELECT-only, single statement,
   known tables only, row limit, read-only connection, time limit.

Every row returned carries record_id and data_status so answers can cite sources and
flag synthetic data.
"""
from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.core.data_services import SqlResult
from app.database.enterprise import TABLE_NAMES

LATEST_FY = "FY 2025-26"
FYS = ["FY 2024-25", "FY 2025-26"]
MAX_ROWS = 200


def inr(n: float | int | None) -> str:
    """Indian digit grouping: 1850000 -> ₹18,50,000."""
    if n is None:
        return "n/a"
    neg, s = n < 0, str(int(round(abs(n))))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return ("-₹" if neg else "₹") + s


def parse_fys(q: str) -> list[str]:
    """All fiscal years mentioned, in order. Understands FY26, FY 2025-26, 2025-26, 'year ending March 2026'."""
    low = q.lower()
    found: list[str] = []

    def add(fy: str) -> None:
        if fy not in found:
            found.append(fy)

    for m in re.finditer(r"(?:fy\s*)?(20\d\d)\s*[-/–]\s*(\d\d)(?!\d)", low):
        add(f"FY {m.group(1)}-{m.group(2)}")
    for m in re.finditer(r"\bfy\s*'?(\d\d)\b", low):
        y = int(m.group(1))
        add(f"FY 20{y - 1:02d}-{y:02d}")
    for m in re.finditer(r"(?:year|fy)\s+end(?:ing|ed)?\s+(?:31\s+)?march\s+(20\d\d)", low):
        y = int(m.group(1))
        add(f"FY {y - 1}-{str(y)[2:]}")
    return found


DEPT_PATTERNS = {
    "DEPT-ENG": r"engineering|product team|developers?",
    "DEPT-BIZ": r"business|sales team|\bsales department",
    "DEPT-OPS": r"operations|customer success|support team",
    "DEPT-ADM": r"admin|hr\b|human resources|finance team|finance department",
}

FIN_METRICS = {
    "profit after tax": "pat", "net profit": "pat", r"\bpat\b": "pat", "ebitda": "ebitda",
    "profit before tax": "pbt", r"\bpbt\b": "pbt", "total income": "total_income",
    "operating expenses": "operating_expenses", r"\bopex\b": "operating_expenses",
    "employee cost": "employee_costs", "depreciation": "depreciation", "interest": "interest",
    "tax expense": "tax_expense", "total assets": "total_assets", "total equity": "total_equity",
    "reserves": "reserves_and_surplus", "total liabilities": "total_liabilities", "cash": "cash_and_bank",
    "other income": "other_income", "revenue": "revenue", "turnover": "revenue",
}


@dataclass
class Intent:
    name: str
    pattern: str
    build: Callable[[str, sqlite3.Connection], SqlResult]


def _rows(con: sqlite3.Connection, sql: str, params: tuple = ()) -> tuple[list[str], list[sqlite3.Row]]:
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return cols, cur.fetchmany(MAX_ROWS)


def _status_map(con: sqlite3.Connection, table: str, ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    q = f'SELECT record_id, data_status FROM "{table}" WHERE record_id IN ({",".join("?" * len(ids))})'
    return {r[0]: r[1] for r in con.execute(q, ids)}


def _fy_or_latest(q: str) -> tuple[str, str]:
    fys = parse_fys(q)
    if fys:
        return fys[0], ""
    return LATEST_FY, " (the latest full year in the dataset)"


def _result(sql: str, cols: list[str], rows: list[Any], answer: str, ids: list[str], statuses: dict[str, str], template: str) -> SqlResult:
    return SqlResult(ok=True, sql=sql, columns=cols, rows=[list(r) for r in rows], answer_text=answer,
                     record_ids=ids, data_statuses=statuses, template=template)


# ---------------------------------------------------------------- templates
def employees_in_dept(q: str, con: sqlite3.Connection) -> SqlResult:
    dept = next((d for d, p in DEPT_PATTERNS.items() if re.search(p, q.lower())), None)
    if dept is None:
        return SqlResult(ok=False, error="department not recognised")
    sql = ("SELECT e.record_id, e.full_name, e.role, e.hire_date, d.name AS dept FROM employees e "
           "JOIN departments d ON d.dept_id = e.dept_id WHERE e.dept_id = ? AND e.status = 'Active' ORDER BY e.hire_date")
    cols, rows = _rows(con, sql, (dept,))
    names = "; ".join(f"{r['full_name']} ({r['role']}, {r['record_id']})" for r in rows)
    dname = rows[0]["dept"] if rows else dept
    ids = [r["record_id"] for r in rows]
    return _result(sql, cols, rows, f"{dname} has {len(rows)} active employees: {names}.", ids,
                   _status_map(con, "employees", ids), "employees_in_dept")


def headcount_by_dept(q: str, con: sqlite3.Connection) -> SqlResult:
    sql = "SELECT record_id, name, headcount_fy25_end, headcount_fy26_end FROM departments ORDER BY headcount_fy26_end DESC"
    cols, rows = _rows(con, sql)
    parts = "; ".join(f"{r['name']}: {r['headcount_fy25_end']} (FY 2024-25) → {r['headcount_fy26_end']} (FY 2025-26)" for r in rows)
    ids = [r["record_id"] for r in rows]
    return _result(sql, cols, rows, f"Year-end headcount by department: {parts}.", ids, _status_map(con, "departments", ids), "headcount_by_dept")


def dept_expenses(q: str, con: sqlite3.Connection) -> SqlResult:
    fy, note = _fy_or_latest(q)
    sql = ("SELECT d.dept_id, d.name, SUM(x.amount_inr) AS total, GROUP_CONCAT(x.record_id) AS ids FROM expenses x "
           "JOIN departments d ON d.dept_id = x.dept_id WHERE x.fiscal_year = ? GROUP BY d.dept_id ORDER BY total DESC")
    cols, rows = _rows(con, sql, (fy,))
    if not rows:
        return SqlResult(ok=True, sql=sql, answer_text=f"No expense records exist for {fy}.", template="dept_expenses")
    low = q.lower()
    pick = rows[-1] if re.search(r"lowest|least|smallest", low) else rows[0]
    word = "lowest" if pick is rows[-1] and pick is not rows[0] else "highest"
    breakdown = "; ".join(f"{r['name']} {inr(r['total'])}" for r in rows)
    ids = [i for r in rows for i in r["ids"].split(",")][:60]
    answer = (f"In {fy}{note}, {pick['name']} had the {word} expenses: {inr(pick['total'])}. "
              f"All departments: {breakdown}.")
    return _result(sql, ["dept_id", "name", "total"], [[r["dept_id"], r["name"], r["total"]] for r in rows], answer,
                   ids, _status_map(con, "expenses", ids), "dept_expenses")


def expense_categories(q: str, con: sqlite3.Connection) -> SqlResult:
    fy, note = _fy_or_latest(q)
    sql = ("SELECT category, SUM(amount_inr) AS total, MIN(record_id) AS rid FROM expenses WHERE fiscal_year = ? "
           "GROUP BY category ORDER BY total DESC")
    cols, rows = _rows(con, sql, (fy,))
    parts = "; ".join(f"{r['category']} {inr(r['total'])}" for r in rows)
    ids = [r["rid"] for r in rows]
    return _result(sql, cols, rows, f"Expenses by category in {fy}{note}: {parts}.", ids, _status_map(con, "expenses", ids), "expense_categories")


def monthly_sales(q: str, con: sqlite3.Connection) -> SqlResult:
    fys = parse_fys(q) or FYS
    sql = (f"SELECT month, SUM(amount_inr) AS total, COUNT(*) AS invoices, MIN(record_id) AS rid FROM sales "
           f"WHERE fiscal_year IN ({','.join('?' * len(fys))}) GROUP BY month ORDER BY month")
    cols, rows = _rows(con, sql, tuple(fys))
    if not rows:
        return SqlResult(ok=True, sql=sql, answer_text="No sales records for that period.", template="monthly_sales")
    best = max(rows, key=lambda r: r["total"])
    worst = min(rows, key=lambda r: r["total"])
    avg = sum(r["total"] for r in rows) / len(rows)
    series = "; ".join(f"{r['month']} {inr(r['total'])}" for r in rows)
    ids = [r["rid"] for r in rows]
    answer = (f"Monthly sales for {', '.join(fys)}: best month {best['month']} ({inr(best['total'])}), weakest {worst['month']} "
              f"({inr(worst['total'])}), average {inr(avg)} per month. Series: {series}.")
    return _result(sql, cols, rows, answer, ids, _status_map(con, "sales", ids), "monthly_sales")


def compare_sales(q: str, con: sqlite3.Connection) -> SqlResult:
    fys = parse_fys(q)
    if len(fys) < 2:
        fys = FYS
    sql = (f"SELECT fiscal_year, SUM(amount_inr) AS total, COUNT(*) AS invoices, COUNT(DISTINCT customer_id) AS customers, "
           f"MIN(record_id) AS rid FROM sales WHERE fiscal_year IN ({','.join('?' * len(fys))}) GROUP BY fiscal_year ORDER BY fiscal_year")
    cols, rows = _rows(con, sql, tuple(fys))
    if len(rows) < 2:
        have = ", ".join(r["fiscal_year"] for r in rows) or "none"
        return SqlResult(ok=True, sql=sql, answer_text=f"Sales data is only available for {have}; the comparison is not possible.",
                         template="compare_sales")
    a, b = rows[0], rows[-1]
    growth = (b["total"] - a["total"]) / a["total"] * 100
    answer = (f"Sales were {inr(a['total'])} in {a['fiscal_year']} ({a['invoices']} invoices, {a['customers']} customers) and "
              f"{inr(b['total'])} in {b['fiscal_year']} ({b['invoices']} invoices, {b['customers']} customers): growth of {growth:.1f}%. "
              f"FY 2024-25 is a partial year (27 Jun 2024 to 31 Mar 2025).")
    ids = [r["rid"] for r in rows]
    return _result(sql, cols, rows, answer, ids, _status_map(con, "sales", ids), "compare_sales")


def top_customers(q: str, con: sqlite3.Connection) -> SqlResult:
    m = re.search(r"top\s+(\d+)", q.lower())
    n = min(int(m.group(1)), 20) if m else 5
    fys = parse_fys(q) or FYS
    sql = (f"SELECT c.record_id, c.name, c.segment, SUM(s.amount_inr) AS total FROM sales s JOIN customers c ON c.customer_id = s.customer_id "
           f"WHERE s.fiscal_year IN ({','.join('?' * len(fys))}) GROUP BY c.customer_id ORDER BY total DESC LIMIT ?")
    cols, rows = _rows(con, sql, (*fys, n))
    parts = "; ".join(f"{r['name']} ({r['segment']}, {r['record_id']}) {inr(r['total'])}" for r in rows)
    ids = [r["record_id"] for r in rows]
    return _result(sql, cols, rows, f"Top {len(rows)} customers by sales in {', '.join(fys)}: {parts}.", ids,
                   _status_map(con, "customers", ids), "top_customers")


def customer_counts(q: str, con: sqlite3.Connection) -> SqlResult:
    sql = "SELECT segment, COUNT(*) AS n, SUM(status = 'Active') AS active, MIN(record_id) AS rid FROM customers GROUP BY segment ORDER BY n DESC"
    cols, rows = _rows(con, sql)
    total = sum(r["n"] for r in rows)
    active = sum(r["active"] for r in rows)
    parts = "; ".join(f"{r['segment']} {r['n']}" for r in rows)
    ids = [r["rid"] for r in rows]
    return _result(sql, cols, rows, f"There are {total} customers ({active} active). By segment: {parts}.", ids,
                   _status_map(con, "customers", ids), "customer_counts")


def recent_complaints(q: str, con: sqlite3.Connection) -> SqlResult:
    m = re.search(r"(?:last|recent|latest)\s+(\d+)", q.lower())
    n = min(int(m.group(1)), 30) if m else 10
    sql = ("SELECT t.record_id, t.created_at, t.category, t.priority, t.subject, t.description, t.status, p.name AS product, c.name AS customer "
           "FROM tickets t JOIN products p ON p.record_id = t.product_id JOIN customers c ON c.customer_id = t.customer_id "
           "WHERE t.sentiment = 'Negative' ORDER BY t.created_at DESC LIMIT ?")
    cols, rows = _rows(con, sql, (n,))
    cats: dict[str, int] = {}
    for r in rows:
        cats[r["category"]] = cats.get(r["category"], 0) + 1
    span = f"{rows[-1]['created_at'][:10]} to {rows[0]['created_at'][:10]}" if rows else "n/a"
    lines = " | ".join(f"{r['record_id']} [{r['category']}, {r['priority']}, {r['product']}, {r['status']}]: {r['subject']}" for r in rows)
    answer = (f"The {len(rows)} most recent complaints ({span}) by category: "
              + ", ".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])) + f". Tickets: {lines}.")
    ids = [r["record_id"] for r in rows]
    return _result(sql, cols, rows, answer, ids, _status_map(con, "tickets", ids), "recent_complaints")


def ticket_stats(q: str, con: sqlite3.Connection) -> SqlResult:
    sql = ("SELECT category, COUNT(*) AS n, ROUND(AVG(resolution_hours), 1) AS avg_hours, ROUND(AVG(csat), 2) AS csat, "
           "SUM(status = 'Open') AS open_now, MIN(record_id) AS rid FROM tickets GROUP BY category ORDER BY n DESC")
    cols, rows = _rows(con, sql)
    parts = "; ".join(f"{r['category']}: {r['n']} tickets, avg resolution {r['avg_hours']} h, CSAT {r['csat']}" for r in rows)
    ids = [r["rid"] for r in rows]
    return _result(sql, cols, rows, f"Support tickets by category: {parts}.", ids, _status_map(con, "tickets", ids), "ticket_stats")


def product_sales(q: str, con: sqlite3.Connection) -> SqlResult:
    fys = parse_fys(q) or FYS
    sql = (f"SELECT p.record_id, p.name, SUM(s.amount_inr) AS total, COUNT(*) AS invoices FROM sales s JOIN products p ON p.record_id = s.product_id "
           f"WHERE s.fiscal_year IN ({','.join('?' * len(fys))}) GROUP BY p.record_id ORDER BY total DESC LIMIT 10")
    cols, rows = _rows(con, sql, tuple(fys))
    parts = "; ".join(f"{r['name']} ({r['record_id']}) {inr(r['total'])}" for r in rows)
    ids = [r["record_id"] for r in rows]
    return _result(sql, cols, rows, f"Top products by sales in {', '.join(fys)}: {parts}.", ids, _status_map(con, "products", ids), "product_sales")


def operations_metric(q: str, con: sqlite3.Connection) -> SqlResult:
    low = q.lower()
    key = ("uptime_pct" if "uptime" in low else "incidents" if "incident" in low else
           "cloud_spend_inr" if "cloud" in low else "avg_resolution_hours" if "resolution" in low else "tickets_opened")
    fys = parse_fys(q) or FYS
    agg = "AVG" if key in ("uptime_pct", "avg_resolution_hours") else "SUM"
    sql = (f"SELECT fiscal_year, ROUND({agg}(CAST(value AS REAL)), 3) AS v, COUNT(*) AS months, MIN(record_id) AS rid FROM operations "
           f"WHERE metric_key = ? AND value IS NOT NULL AND fiscal_year IN ({','.join('?' * len(fys))}) GROUP BY fiscal_year ORDER BY fiscal_year")
    cols, rows = _rows(con, sql, (key, *fys))
    fmt = (lambda v: inr(v)) if key == "cloud_spend_inr" else (lambda v: f"{v:g}")
    parts = "; ".join(f"{r['fiscal_year']}: {fmt(r['v'])} ({'average' if agg == 'AVG' else 'total'} over {r['months']} months)" for r in rows)
    ids = [r["rid"] for r in rows]
    return _result(sql, cols, rows, f"{key.replace('_', ' ')} — {parts}.", ids, _status_map(con, "operations", ids), "operations_metric")


def financial_metric(q: str, con: sqlite3.Connection) -> SqlResult:
    low = q.lower()
    key = next((v for k, v in FIN_METRICS.items() if re.search(k, low)), None)
    if key is None:
        return SqlResult(ok=False, error="financial metric not recognised")
    fys = parse_fys(q) or FYS
    sql = (f"SELECT record_id, fiscal_year, metric, value_inr, data_status FROM financials WHERE metric_key = ? "
           f"AND fiscal_year IN ({','.join('?' * len(fys))}) ORDER BY fiscal_year")
    cols, rows = _rows(con, sql, (key, *fys))
    if not rows or all(r["value_inr"] is None for r in rows):
        return _result(sql, cols, rows, f"No {key.replace('_', ' ')} figure is available for {', '.join(fys)} "
                       "(years before the June 2024 incorporation have no financials).", [r["record_id"] for r in rows],
                       {r["record_id"]: r["data_status"] for r in rows}, "financial_metric")
    parts = "; ".join(f"{r['fiscal_year']}: {inr(r['value_inr'])} [{r['record_id']}]" for r in rows if r["value_inr"] is not None)
    answer = f"{rows[0]['metric']} — {parts}."
    return _result(sql, cols, rows, answer, [r["record_id"] for r in rows],
                   {r["record_id"]: r["data_status"] for r in rows}, "financial_metric")


def list_products(q: str, con: sqlite3.Connection) -> SqlResult:
    sql = ("SELECT record_id, name, category, lifecycle_stage, data_status FROM products "
           "ORDER BY data_status DESC, category, record_id")
    cols, rows = _rows(con, sql)
    public = [r for r in rows if r["data_status"] == "PUBLICLY_REPORTED"]
    mock = [r for r in rows if r["data_status"] != "PUBLICLY_REPORTED"]
    by_cat: dict[str, list[str]] = {}
    for r in mock:
        by_cat.setdefault(r["category"], []).append(r["name"])
    answer = ("Publicly described offerings: " + "; ".join(f"{r['name']} ({r['category']}, {r['record_id']})" for r in public)
              + f". The dataset also lists {len(mock)} synthetic (fictional) catalogue entries: "
              + "; ".join(f"{c}: {', '.join(n)}" for c, n in by_cat.items()) + ".")
    ids = [r["record_id"] for r in rows]
    return _result(sql, cols, rows, answer, ids, {r["record_id"]: r["data_status"] for r in rows}, "list_products")


INTENTS: list[Intent] = [
    Intent("list_products", r"what (products|services)|products? (and services )?(does|do) .* offer|(product|service) (list|catalog)|list (all )?(the )?products", list_products),
    Intent("employees_in_dept", r"(employees?|staff|people|who works?)\b.*\b(in|of|from)\b.*(department|team|engineering|sales|operations|admin|hr|finance)|find employees", employees_in_dept),
    Intent("headcount_by_dept", r"headcount|how many (employees|people|staff)", headcount_by_dept),
    Intent("dept_expenses", r"department.*(expense|spend|cost)|(expense|spend|cost).*department", dept_expenses),
    Intent("expense_categories", r"(expense|spend|cost)s?\b.*(category|categories|breakdown)|where .* money", expense_categories),
    Intent("recent_complaints", r"complain|recent (tickets|issues)|customer issues", recent_complaints),
    Intent("ticket_stats", r"tickets?\b.*(category|categories|resolution|csat|statistics|stats|how many)|support (performance|metrics)", ticket_stats),
    Intent("compare_sales", r"(compare|comparison|versus|\bvs\b|growth).*(sales|revenue)|(sales|revenue).*(compare|comparison|versus|\bvs\b|growth|across)", compare_sales),
    Intent("monthly_sales", r"(monthly|per month|by month|each month|month-?wise).*(sales|revenue)|(sales|revenue).*(monthly|per month|by month|each month|trend)", monthly_sales),
    Intent("top_customers", r"top\b.*customers?|(biggest|largest|best) customers?|customers?.*(most|highest) (sales|revenue)", top_customers),
    Intent("product_sales", r"(best|top)[- ]selling|products?.*(most|highest) (sales|revenue)|sales by product", product_sales),
    Intent("customer_counts", r"how many customers|customers? by segment|number of customers|customer (base|segments)", customer_counts),
    Intent("operations_metric", r"uptime|incidents?|cloud (spend|cost)|resolution time", operations_metric),
    Intent("financial_metric", "|".join(FIN_METRICS), financial_metric),
]


# ---------------------------------------------------------------- entity / metric lookup
_GENERIC_SUFFIX = re.compile(r"\s+(hackathon|initiative|program|programme|project)$", re.I)
_METRIC_TABLES = {"employee_metrics": "metric", "esg": "metric", "governance": "field"}
_CARD_SKIP = {"created_at", "last_updated", "source_url", "verification_status"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[‘’'\"“”]", "", s.lower())).strip()


class EntityIndex:
    """Names the database knows about (products, projects, metric labels), for exact lookups
    and for the classifier's gazetteer. Matching is on whole words, longest name first."""

    def __init__(self, con: sqlite3.Connection) -> None:
        self.entities: dict[str, tuple[str, str]] = {}  # normalised name -> (table, record_id or metric label)
        for table in ("products", "projects"):
            for r in con.execute(f"SELECT record_id, name FROM {table}"):
                name = _norm(r["name"])
                self._add(name, table, r["record_id"])
                short = _GENERIC_SUFFIX.sub("", name)
                if short != name:
                    self._add(short, table, r["record_id"])
        for table, col in _METRIC_TABLES.items():
            for r in con.execute(f"SELECT DISTINCT {col} AS label, {col}_key AS key FROM {table}"):
                label = _norm(r["label"])
                for alias in {label, re.sub(r"\s*\(.*?\)", "", label).strip(), r["key"].replace("_", " ")}:
                    self._add(alias, table, r["label"])
        self._names = sorted(self.entities, key=len, reverse=True)

    def _add(self, name: str, table: str, ref: str) -> None:
        # short or one-word generic names ("revenue", "website") would match too much
        if len(name) >= 5 and (" " in name or any(not c.isalpha() for c in name) or name[0].isupper() or table in ("products", "projects")):
            self.entities.setdefault(name, (table, ref))

    def find(self, question: str) -> list[tuple[str, str, str]]:
        q, out, taken = _norm(question), [], []
        for name in self._names:
            for m in re.finditer(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", q):
                if not any(a < m.end() and m.start() < b for a, b in taken):
                    taken.append((m.start(), m.end()))
                    out.append((name, *self.entities[name]))
        return out

    def names(self) -> dict[str, str]:
        return {n: ("metric" if t in _METRIC_TABLES else t[:-1]) for n, (t, _) in self.entities.items()}


def _val(v: Any) -> str:
    if v in (None, ""):
        return "not available"
    if isinstance(v, float) and v.is_integer():
        return f"{int(v):,}"
    return f"{v:,}" if isinstance(v, (int, float)) else str(v)


def entity_lookup(q: str, con: sqlite3.Connection, index: EntityIndex) -> SqlResult:
    hits = index.find(q)
    if not hits:
        return SqlResult(ok=False, error="no SQL template matches this question")
    fys = parse_fys(q)
    cards, ids, statuses, sqls, all_rows, cols = [], [], {}, [], [], []
    direct = True
    for _, table, ref in hits:
        if table in ("products", "projects"):
            sql = f"SELECT * FROM {table} WHERE record_id = ?"
            cols, rows = _rows(con, sql, (ref,))
            direct = False
            for r in rows:
                fields = "; ".join(f"{c}={r[c]}" for c in cols if c not in _CARD_SKIP and c != "record_id" and r[c] not in (None, ""))
                cards.append(f"{r['record_id']}: {fields}")
        else:
            col = _METRIC_TABLES[table]
            where = f"{col} = ?" + (f" AND fiscal_year IN ({','.join('?' * len(fys))})" if fys else "")
            sql = f"SELECT record_id, fiscal_year, {col}, value, data_status FROM {table} WHERE {where} ORDER BY fiscal_year"
            cols, rows = _rows(con, sql, (ref, *fys))
            rows = [r for r in rows if r["value"] not in (None, "")] or rows
            if not fys:
                direct = False
            if rows:
                cards.append(f"{ref} — " + "; ".join(f"{r['fiscal_year']}: {_val(r['value'])} "
                                                     f"[{r['record_id']}]" for r in rows))
        sqls.append(sql)
        all_rows += rows
        for r in rows:
            ids.append(r["record_id"])
            statuses[r["record_id"]] = r["data_status"]
    if not cards:
        return SqlResult(ok=False, error="named entity has no matching rows")
    res = _result(" ; ".join(sqls), cols, all_rows, " | ".join(cards), ids, statuses, "entity_lookup")
    res.context_only = not direct or len(hits) > 1
    return res


# Wording a fixed template cannot honour: the template returns one stored field, so a question that
# qualifies, combines or relates figures gets the nearest field, which then passes its own hard check.
_QUALIFIERS = re.compile(
    r"\b(exclud\w*|except|other than|apart from|net of|less|minus|without|after deducting|before deducting|"
    r"ratio|share of|proportion|percent(age)? of|as a % of|per (employee|head|customer|month)|margin|"
    r"combined|together|sum of|difference|change|grow\w*|increase\w*|decrease\w*|declin\w*)\b")


def _needs_reasoning(question: str) -> bool:
    """True when a template's stored figure is evidence for the answer, not the answer itself."""
    low = question.lower()
    if _QUALIFIERS.search(low):
        return True
    return len({v for k, v in FIN_METRICS.items() if re.search(k, low)}) > 1


def match_intent(question: str) -> Intent | None:
    low = question.lower()
    return next((i for i in INTENTS if re.search(i.pattern, low)), None)


class SqlTool:
    def __init__(self, con: sqlite3.Connection, timeout_s: float = 3.0) -> None:
        self.con = con
        self.timeout_s = timeout_s
        self.allowed_tables = set(TABLE_NAMES.values())
        self.entities = EntityIndex(con)

    def run_template(self, question: str) -> SqlResult:
        intent = match_intent(question)
        if intent is None:
            # last resort: a named product, project or metric -> exact record lookup
            try:
                return entity_lookup(question, self.con, self.entities)
            except sqlite3.Error as e:
                return SqlResult(ok=False, error=f"{type(e).__name__}: {e}", template="entity_lookup")
        try:
            res = intent.build(question, self.con)
            if res.ok and _needs_reasoning(question):
                res.context_only = True
            return res
        except sqlite3.Error as e:
            return SqlResult(ok=False, error=f"{type(e).__name__}: {e}", template=intent.name)

    def check_sql(self, sql: str) -> str | None:
        """Return an error message if the SQL is not a single safe SELECT over known tables."""
        s = sql.strip().rstrip(";").strip()
        if ";" in s:
            return "only one statement is allowed"
        if not re.match(r"(?is)^\s*(select|with)\b", s):
            return "only SELECT queries are allowed"
        if re.search(r"(?i)\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|vacuum)\b", s):
            return "write or admin keywords are not allowed"
        tables = {t.strip('"').lower() for t in re.findall(r'(?i)\b(?:from|join)\s+("?[a-z_][a-z0-9_]*"?)', s)}
        unknown = tables - self.allowed_tables
        cte = {m.lower() for m in re.findall(r"(?i)\b([a-z_][a-z0-9_]*)\s+as\s*\(", s)}
        if unknown - cte:
            return f"unknown tables: {sorted(unknown - cte)}"
        return None

    def run_sql(self, sql: str) -> SqlResult:
        err = self.check_sql(sql)
        if err:
            return SqlResult(ok=False, sql=sql, error=err)
        deadline = time.monotonic() + self.timeout_s
        self.con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        try:
            cur = self.con.execute(sql.strip().rstrip(";"))
            cols = [d[0] for d in cur.description or []]
            rows = cur.fetchmany(MAX_ROWS)
        except sqlite3.Error as e:
            return SqlResult(ok=False, sql=sql, error=f"{type(e).__name__}: {e}")
        finally:
            self.con.set_progress_handler(None, 0)
        ids = [r["record_id"] for r in rows if "record_id" in cols][:50]
        statuses = {r["record_id"]: r["data_status"] for r in rows if "record_id" in cols and "data_status" in cols}
        preview = "; ".join(", ".join(f"{c}={r[c]}" for c in cols[:6]) for r in rows[:15])
        answer = f"Query result ({len(rows)} rows): {preview}" if rows else "The query returned no rows."
        return SqlResult(ok=True, sql=sql, columns=cols, rows=[list(r) for r in rows], record_ids=ids,
                         data_statuses=statuses, template="text_to_sql", answer_text=answer)
