"""Phase 8: enterprise database, SQL templates and guard, RAG retrieval, code execution, data reconciliation."""
import csv
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

import pytest

from app.core.enterprise_services import EnterpriseDataServices
from app.database.enterprise import build_enterprise_db, connect_readonly
from app.tools import code_exec
from app.tools.sql_tool import SqlTool, inr, match_intent, parse_fys
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "data" / "spectov" / "tables"


def rows(name: str) -> list[dict]:
    with (TABLES / f"{name}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def db(tmp_path_factory) -> sqlite3.Connection:
    path = tmp_path_factory.mktemp("db") / "spectov.db"
    counts = build_enterprise_db(TABLES, path)
    assert counts["sales"] > 300 and counts["tickets"] > 300
    return connect_readonly(path)


@pytest.fixture(scope="module")
def services(shared_data: EnterpriseDataServices) -> EnterpriseDataServices:
    return shared_data


# ---------------------------------------------------------------- data reconciliation
def test_new_tables_are_all_mock_synthetic() -> None:
    for name in ("10_departments", "11_employee_roster", "12_customers", "13_sales_transactions",
                 "14_support_tickets", "15_expenses", "16_operations_monthly"):
        data = rows(name)
        assert data, name
        assert {r["data_status"] for r in data} == {"MOCK_SYNTHETIC"}, name
        assert len({r["record_id"] for r in data}) == len(data), f"duplicate ids in {name}"


def test_sales_reconcile_with_revenue_and_projects() -> None:
    fin = {(r["fiscal_year"], r["metric_key"]): r["value_inr"] for r in rows("02_financials")}
    by_fy = defaultdict(int)
    for s in rows("13_sales_transactions"):
        by_fy[s["fiscal_year"]] += int(s["amount_inr"])
    for fy in ("FY 2024-25", "FY 2025-26"):
        assert by_fy[fy] == int(fin[(fy, "revenue")])
    proj = defaultdict(int)
    for s in rows("13_sales_transactions"):
        if s["project_id"]:
            proj[(s["project_id"], s["fiscal_year"])] += int(s["amount_inr"])
    for a in rows("05b_project_revenue_allocation"):
        assert proj[(a["project_id"], a["fiscal_year"])] == int(a["revenue_inr"])


def test_expenses_reconcile_with_opex() -> None:
    fin = {(r["fiscal_year"], r["metric_key"]): r["value_inr"] for r in rows("02_financials")}
    tot = defaultdict(int)
    for e in rows("15_expenses"):
        tot[e["fiscal_year"]] += int(e["amount_inr"])
    for fy in ("FY 2024-25", "FY 2025-26"):
        assert tot[fy] == int(fin[(fy, "operating_expenses")])


def test_roster_matches_headcount_and_has_no_real_names() -> None:
    roster = rows("11_employee_roster")
    active_fy26 = [r for r in roster if r["hire_date"] <= "2026-03-31" and (not r["exit_date"] or r["exit_date"] > "2026-03-31")]
    assert len(active_fy26) == 18
    real = {r["value"].lower() for r in rows("01_company") if r["field_key"].startswith("director")}
    assert not any(r["full_name"].lower() in real or r["full_name"].split()[0].lower() in {n.split()[0] for n in real} for r in roster)


def test_foreign_keys_resolve(db: sqlite3.Connection) -> None:
    checks = [
        "SELECT COUNT(*) FROM sales s LEFT JOIN customers c ON c.customer_id = s.customer_id WHERE c.customer_id IS NULL",
        "SELECT COUNT(*) FROM sales s LEFT JOIN products p ON p.record_id = s.product_id WHERE p.record_id IS NULL",
        "SELECT COUNT(*) FROM tickets t LEFT JOIN customers c ON c.customer_id = t.customer_id WHERE c.customer_id IS NULL",
        "SELECT COUNT(*) FROM tickets t LEFT JOIN employees e ON e.employee_id = t.assigned_to WHERE e.employee_id IS NULL",
        "SELECT COUNT(*) FROM employees e LEFT JOIN departments d ON d.dept_id = e.dept_id WHERE d.dept_id IS NULL",
        "SELECT COUNT(*) FROM expenses x LEFT JOIN departments d ON d.dept_id = x.dept_id WHERE d.dept_id IS NULL",
    ]
    for q in checks:
        assert db.execute(q).fetchone()[0] == 0, q


# ---------------------------------------------------------------- SQL
def test_helpers() -> None:
    assert inr(1850000) == "₹18,50,000" and inr(999) == "₹999" and inr(-12345) == "-₹12,345"
    assert parse_fys("FY26 vs FY 2024-25") == ["FY 2024-25", "FY 2025-26"] or set(parse_fys("FY26 vs FY 2024-25")) == {"FY 2024-25", "FY 2025-26"}
    assert parse_fys("the financial year ending March 2026") == ["FY 2025-26"]
    assert parse_fys("no year here") == []


@pytest.mark.parametrize(
    "question, template, must_contain",
    [
        ("Which department has the highest expenses?", "dept_expenses", "Engineering & Product"),
        ("Find employees in the Engineering department", "employees_in_dept", "active employees"),
        ("What is the company's monthly sales performance?", "monthly_sales", "best month"),
        ("Compare sales across FY 2024-25 and FY 2025-26", "compare_sales", "₹42,80,000"),
        ("Summarize recent customer complaints", "recent_complaints", "most recent complaints"),
        ("What was SpectoV's profit after tax in FY 2025-26?", "financial_metric", "₹6,04,000"),
        ("What products does the company offer?", "list_products", "VentureXR"),
        ("Who are our top 3 customers?", "top_customers", "Top 3 customers"),
        ("What was the average uptime in FY26?", "operations_metric", "uptime"),
    ],
)
def test_templates(db: sqlite3.Connection, question: str, template: str, must_contain: str) -> None:
    assert match_intent(question).name == template
    res = SqlTool(db).run_template(question)
    assert res.ok and res.template == template
    assert must_contain in res.answer_text
    assert res.record_ids and all(res.data_statuses.get(i) for i in res.record_ids[:5])


def test_pre_incorporation_year_has_no_figure(db: sqlite3.Connection) -> None:
    res = SqlTool(db).run_template("What was revenue in FY 2022-23?")
    assert res.ok and "No revenue figure" in res.answer_text


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM sales",
        "SELECT * FROM sales; DROP TABLE sales",
        "UPDATE sales SET amount_inr = 0",
        "SELECT * FROM sqlite_master",
        "ATTACH DATABASE 'x.db' AS x",
        "PRAGMA table_info(sales)",
    ],
)
def test_sql_guard_rejects_unsafe(db: sqlite3.Connection, sql: str) -> None:
    res = SqlTool(db).run_sql(sql)
    assert not res.ok and res.error


def test_sql_guard_allows_select_and_connection_is_read_only(db: sqlite3.Connection) -> None:
    res = SqlTool(db).run_sql("SELECT record_id, data_status, amount_inr FROM sales ORDER BY amount_inr DESC LIMIT 3")
    assert res.ok and len(res.rows) == 3 and res.data_statuses
    with pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM sales")


# ---------------------------------------------------------------- RAG
async def test_retrieval_finds_the_privacy_policy(services: EnterpriseDataServices) -> None:
    hits = await services.retrieve("How long does the illustrative privacy policy say SpectoV takes to respond to a data request?", 5)
    assert hits[0].document_id == "DOC-015" and hits[0].data_status == "MOCK_SYNTHETIC"
    assert all(0 <= h.score <= 1 for h in hits)


async def test_tickets_only_searched_for_ticket_questions(services: EnterpriseDataServices) -> None:
    policy = await services.retrieve("What do the company policies say about data privacy?", 5)
    assert not any(h.document_id.startswith("TCK-") for h in policy)
    complaints = await services.retrieve("customer complaints about slow loading", 5)
    assert any(h.document_id.startswith("TCK-") for h in complaints)


async def test_exact_id_lookup(services: EnterpriseDataServices) -> None:
    hits = await services.retrieve("What type of document is DOC-027?", 3)
    assert hits[0].document_id == "DOC-027"


async def test_benchmark_document_recall(services: EnterpriseDataServices) -> None:
    items = [json.loads(line) for line in (ROOT / "benchmark" / "spectov_benchmark.jsonl").read_text().splitlines()]
    qs = [r for r in items if r["benchmark_type"] == "document_retrieval"
          and any(e.startswith("DOC-") for e in r["evidence_ids"].split(";"))][:80]
    hits = 0
    for r in qs:
        want = {e for e in r["evidence_ids"].split(";") if e.startswith("DOC-")}
        got = {h.document_id for h in await services.retrieve(r["question"], 5)}
        hits += bool(want & got)
    assert hits / len(qs) >= 0.85  # offline LSA+BM25 baseline; measured 0.93 on all 150


# ---------------------------------------------------------------- code execution
async def test_code_exec_pass_fail_timeout() -> None:
    ok = await code_exec.run_python("def add(a, b):\n    return a + b\nassert add(2, 3) == 5\nprint('ok')")
    assert ok.value is True and "ok" in ok.output and ok.detail["has_tests"]
    bad = await code_exec.run_python("assert 1 + 1 == 3")
    assert bad.value is False and "AssertionError" in bad.output
    slow = await code_exec.run_python("while True:\n    pass", timeout_s=1)
    assert slow.value is False


def test_extract_code() -> None:
    text = "Here you go:\n```python\nprint(1)\n```\nand\n```\nprint(2)\n```"
    assert code_exec.extract_code(text) == "print(1)\n\nprint(2)"
    assert code_exec.extract_code("no code") is None


async def test_code_exec_tool_without_code(services: EnterpriseDataServices) -> None:
    res = await services.run_tool("code_exec", "q", {"code": "just prose"})
    assert not res.ok and "no ```python```" in res.error


@pytest.mark.parametrize(
    "question, context_only",
    [
        ("What was revenue in FY 2025-26?", False),
        ("What were operating expenses in FY 2025-26 excluding employee costs?", True),
        ("What was EBITDA as a percentage of revenue in FY 2025-26?", True),
        ("How much did total income change between FY 2024-25 and FY 2025-26?", True),
    ],
)
def test_qualified_questions_get_evidence_not_an_answer(db: sqlite3.Connection, question: str, context_only: bool) -> None:
    """A template returns one stored field; a qualified or combined question must reason over it, not accept it."""
    res = SqlTool(db).run_template(question)
    assert res.ok and res.context_only is context_only
