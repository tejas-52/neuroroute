"""Enterprise database: the SpectoV CSV tables loaded into SQLite, opened read-only at runtime."""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

# CSV file stem -> SQL table name
TABLE_NAMES = {
    "01_company": "company",
    "02_financials": "financials",
    "03_employees": "employee_metrics",
    "04_products": "products",
    "05_projects": "projects",
    "05b_project_revenue_allocation": "project_revenue",
    "06_esg": "esg",
    "07_governance": "governance",
    "08_documents": "documents",
    "10_departments": "departments",
    "11_employee_roster": "employees",
    "12_customers": "customers",
    "13_sales_transactions": "sales",
    "14_support_tickets": "tickets",
    "15_expenses": "expenses",
    "16_operations_monthly": "operations",
    # department desks (HR People Desk, Customer Support Desk)
    "17_hr_profiles": "hr_profiles",
    "18_leave_balances": "leave_balances",
    "19_leave_requests": "leave_requests",
    "20_reimbursement_claims": "claims",
    "21_performance_reviews": "performance_reviews",
    "22_open_tickets": "open_tickets",
    "23_support_plans": "support_plans",
}

DESCRIPTIONS = {
    "company": "one row per company fact (field_key, field, value)",
    "financials": "P&L and balance sheet per fiscal_year (metric_key, metric, value_inr); keys incl. revenue, pat, ebitda, operating_expenses, employee_costs",
    "employee_metrics": "aggregate HR metrics per fiscal_year (metric_key, value)",
    "products": "products and services (name, category, lifecycle_stage, pricing_model)",
    "projects": "client projects (name, sector, start_date, end_date, mock_contract_value_inr, linked_products)",
    "project_revenue": "project revenue per fiscal_year (project_id, revenue_inr)",
    "esg": "ESG metrics per fiscal_year (metric_key, value)",
    "governance": "governance facts per fiscal_year (field_key, value)",
    "documents": "document inventory (name, document_type, kb_file)",
    "departments": "departments (dept_id, name, head_employee_id, headcount_fy25_end, headcount_fy26_end)",
    "employees": "employee roster (employee_id, full_name, dept_id, role, gender, work_mode, hire_date, exit_date, status)",
    "customers": "customers (customer_id, name, segment, city, state, customer_since, account_manager_id, status)",
    "sales": "sales invoices (sale_id, invoice_date, fiscal_year, month YYYY-MM, customer_id, product_id, project_id, sale_type, amount_inr)",
    "tickets": "support tickets (ticket_id, created_at, customer_id, product_id, category, priority, subject, description, sentiment, status, resolution_hours, csat)",
    "expenses": "expense ledger (expense_id, fiscal_year, month, dept_id, category, amount_inr)",
    "operations": "monthly operations metrics (month, fiscal_year, metric_key, value)",
    "hr_profiles": "HR profile per employee (employee_id, manager_id, grade, employment_type, probation_end, confirmation_status, notice_period_days, salary_band_inr, hr_note)",
    "leave_balances": "leave balance per employee and leave_type (earned, casual_sick, comp_off): carried_forward, accrued_to_date, taken, booked, pending_approval, available",
    "leave_requests": "leave requests (request_id, employee_id, leave_type, start_date, end_date, working_days, status, approver_id, applied_on, reason)",
    "claims": "reimbursement claims (claim_id, employee_id, category, amount_inr, policy_limit_inr, submitted_on, status, approver_id, note)",
    "performance_reviews": "performance reviews (employee_id, cycle, reviewer_id, rating 1-5, status, completed_on, on_pip)",
    "open_tickets": "live support queue (ticket_id, customer_id, product_id, category, priority P1-P4, subject, description, status, assigned_to, opened_at, first_response_due, first_responded, resolution_due, sla_breached, escalation_tier, plan)",
    "support_plans": "support plan per customer (customer_id, plan, support_hours, training_sessions_per_quarter, renewal_date, monthly_fee_inr, success_manager_id)",
}


def _convert(v: str) -> object:
    if v == "":
        return None
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


def build_enterprise_db(tables_dir: Path, db_path: Path) -> dict[str, int]:
    """(Re)build the SQLite file from CSVs. Every table keeps record_id and data_status."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    counts: dict[str, int] = {}
    con = sqlite3.connect(tmp)
    try:
        for stem, table in TABLE_NAMES.items():
            path = tables_dir / f"{stem}.csv"
            if not path.exists():
                continue
            with path.open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            if not rows:
                continue
            cols = list(rows[0])
            sample = {c: [_convert(r[c]) for r in rows] for c in cols}
            types = {}
            for c, vals in sample.items():
                nonnull = [v for v in vals if v is not None]
                if nonnull and all(isinstance(v, int) for v in nonnull):
                    types[c] = "INTEGER"
                elif nonnull and all(isinstance(v, (int, float)) for v in nonnull):
                    types[c] = "REAL"
                else:
                    types[c] = "TEXT"
            con.execute(f'CREATE TABLE "{table}" ({", ".join(f"{chr(34)}{c}{chr(34)} {types[c]}" for c in cols)})')
            con.executemany(
                f'INSERT INTO "{table}" VALUES ({", ".join("?" for _ in cols)})',
                [[_convert(r[c]) if types[c] != "TEXT" else (r[c] if r[c] != "" else None) for c in cols] for r in rows],
            )
            con.execute(f'CREATE INDEX "ix_{table}_record" ON "{table}"(record_id)')
            counts[table] = len(rows)
        con.commit()
    finally:
        con.close()
    tmp.replace(db_path)
    return counts


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def schema_text(con: sqlite3.Connection) -> str:
    """Compact schema description for text-to-SQL prompts."""
    lines = []
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        cols = [r[1] for r in con.execute(f'PRAGMA table_info("{name}")')]
        lines.append(f"{name}({', '.join(cols)}) -- {DESCRIPTIONS.get(name, '')}")
    return "\n".join(lines)
