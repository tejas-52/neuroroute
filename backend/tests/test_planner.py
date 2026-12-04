from pathlib import Path

from app.core.budget import BudgetLimits, BudgetTracker
from app.core.classifier import InputClassifier, severity_for
from app.core.complexity import ComplexityEstimator
from app.core.planner import Planner, load_routing_config
from app.schemas.graph import NodeKind
from tests.conftest import make_settings


def planner(tmp_path: Path, roles: set[str] | None = None) -> Planner:
    s = make_settings(tmp_path)
    specs = s.model_specs()
    return Planner(specs, roles or set(specs), load_routing_config(s.nr_config_dir))


def plan(p: Planner, q: str, usd: float = 0.05, policy: str = "adaptive"):
    c = InputClassifier().classify(q)
    cx = ComplexityEstimator().estimate(q, c)
    c.severity = severity_for(cx.score, c.risk_flags)
    b = BudgetTracker(BudgetLimits(max_usd=usd, max_tokens=50_000, max_ms=60_000))
    return p.plan(q, c, cx, b, policy=policy)


def kinds(result) -> set[str]:
    return {n.kind.value for n in result.graph.nodes.values()}


def test_different_queries_get_different_graphs(tmp_path: Path) -> None:
    p = planner(tmp_path)
    math_ = plan(p, "What is 1250 * 12?")
    sql = plan(p, "Which department has the highest expenses?")
    both = plan(p, "Summarize recent customer complaints")
    hard = plan(p, "Step by step: reconcile reserves with paid-up capital for FY 2025-26 and explain the implications")
    graphs = [tuple(sorted(r.graph.nodes)) for r in (math_, sql, both, hard)]
    assert len(set(graphs)) == 4
    assert "calculator" in math_.graph.nodes and math_.decision.selected_role == "t1"
    assert "sql" in sql.graph.nodes and "retrieve" not in sql.graph.nodes
    assert {"sql", "retrieve"} <= both.graph.nodes.keys() and both.decision.selected_role == "t2"
    assert hard.decision.selected_role == "t3" and "verify" in hard.graph.nodes


def test_every_node_and_skip_is_explained(tmp_path: Path) -> None:
    r = plan(planner(tmp_path), "Which department has the highest expenses?")
    assert all(n.reason for n in r.graph.nodes.values())
    assert r.graph.skipped["retrieve"] and r.graph.skipped["escalate"]
    assert r.decision.reasons and r.decision.estimated_cost_usd > 0
    r.graph.topological_order()


def test_sql_and_rag_run_in_parallel(tmp_path: Path) -> None:
    g = plan(planner(tmp_path), "Summarize recent customer complaints").graph
    assert g.nodes["sql"].depends_on == g.nodes["retrieve"].depends_on == ["complexity"]


def test_coding_uses_code_specialist_when_available(tmp_path: Path) -> None:
    q = "Write a Python function to merge two sorted lists and test it"
    assert plan(planner(tmp_path), q).decision.selected_role == "code"
    assert plan(planner(tmp_path, {"t1", "t2", "t3", "verifier"}), q).decision.selected_role != "code"


def test_tight_budget_downgrades_and_drops_verification(tmp_path: Path) -> None:
    q = "Step by step: reconcile reserves with paid-up capital for FY 2025-26 and explain the implications"
    r = plan(planner(tmp_path), q, usd=0.0008)
    assert r.decision.selected_role != "t3"
    assert any("budget" in reason for reason in r.decision.reasons)


def test_fixed_policy_is_the_same_for_every_query(tmp_path: Path) -> None:
    p = planner(tmp_path)
    a = plan(p, "What is 2 + 2?", policy="fixed")
    b = plan(p, "Summarize recent customer complaints", policy="fixed")
    assert sorted(a.graph.nodes) == sorted(b.graph.nodes)
    assert a.decision.selected_role == "t3"
    assert {k for k in kinds(a)} >= {NodeKind.SQL.value, NodeKind.RETRIEVE.value, NodeKind.VERIFY.value}
