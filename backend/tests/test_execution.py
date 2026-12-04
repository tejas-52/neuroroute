"""Integration tests: planner + graph executor + escalation with simulated models."""
from pathlib import Path

from app.core.data_services import NullDataServices, RetrievedChunk, SqlResult
from app.core.orchestrator import NeuroRouteOrchestrator
from app.models.base import ModelResponseError, ModelTimeout
from app.models.mock import MockProvider
from app.schemas.query import BudgetSpec, QueryRequest
from tests.conftest import make_settings


class FakeData(NullDataServices):
    def __init__(self, sql_answer: str | None = None, chunks: list[RetrievedChunk] | None = None):
        self.sql_answer, self.chunks = sql_answer, chunks or []

    async def sql(self, question: str) -> SqlResult:
        if self.sql_answer is None:
            return SqlResult(ok=False, error="down")
        return SqlResult(ok=True, sql="SELECT 1", rows=[[1]], answer_text=self.sql_answer,
                         record_ids=["DEPT-ENG"], data_statuses={"DEPT-ENG": "MOCK_SYNTHETIC"})

    async def retrieve(self, question: str, top_k: int) -> list[RetrievedChunk]:
        return self.chunks[:top_k]


def orch(tmp_path: Path, data=None, **settings) -> NeuroRouteOrchestrator:
    return NeuroRouteOrchestrator(make_settings(tmp_path, **settings), data=data)


def mock(o: NeuroRouteOrchestrator, role: str) -> MockProvider:
    p = o.registry.get(role)
    assert isinstance(p, MockProvider)
    return p


async def test_simple_calculation_path(tmp_path: Path) -> None:
    r = await orch(tmp_path).run(QueryRequest(query="What is 1250 * 12?"))
    path = r.routing["executed_path"]
    assert path[:3] == ["classify", "complexity", "calculator"] and "model_t1" in path
    assert r.status == "ok" and "15,000" in r.answer
    assert r.usage.escalations == 0 and r.simulated


async def test_sql_answer_flags_synthetic_data_and_cites(tmp_path: Path) -> None:
    data = FakeData(sql_answer="Engineering has the highest expenses: ₹9,20,000 in FY 2025-26.")
    r = await orch(tmp_path, data).run(QueryRequest(query="Which department has the highest expenses?"))
    assert "sql" in r.routing["executed_path"]
    assert any(c.source_id == "DEPT-ENG" and c.data_status == "MOCK_SYNTHETIC" for c in r.citations)
    assert "MOCK_SYNTHETIC" in r.answer or "synthetic" in r.answer.lower()


async def test_model_timeout_escalates_to_next_tier(tmp_path: Path) -> None:
    o = orch(tmp_path)
    mock(o, "t1").fail_queue.append(ModelTimeout("simulated timeout"))
    r = await o.run(QueryRequest(query="What is 12 * 7?"))
    nodes = r.graph.nodes
    assert nodes["model_t1"].status.value == "failed"
    assert any(n.kind.value == "escalate" for n in nodes.values())
    assert r.answer and "84" in r.answer and r.usage.escalations == 1
    assert any(not c["ok"] for c in r.model_calls)  # failed call is traced too


async def test_invalid_responses_everywhere_end_gracefully(tmp_path: Path) -> None:
    o = orch(tmp_path)
    for role in ("t1", "t2", "t3", "code", "verifier"):
        mock(o, role).fail_queue.extend([ModelResponseError("garbage")] * 3)
    r = await o.run(QueryRequest(query="What is 12 * 7?"))
    assert r.status == "error" and r.answer is None
    assert r.usage.escalations <= o.settings.nr_max_escalations


async def test_escalation_never_loops(tmp_path: Path) -> None:
    o = orch(tmp_path, nr_max_escalations=5)
    for role in ("t1", "t2", "t3"):
        mock(o, role).fail_queue.extend([ModelTimeout("x")] * 5)
    r = await o.run(QueryRequest(query="What is 12 * 7?"))
    model_nodes = [n for n in r.graph.nodes.values() if n.kind.value == "model"]
    assert len(model_nodes) <= 3  # each tier at most once
    assert len(r.graph.nodes) < 40


async def test_budget_exhaustion_returns_partial_status(tmp_path: Path) -> None:
    r = await orch(tmp_path).run(QueryRequest(query="Explain the trade-offs of microservices step by step",
                                              budget=BudgetSpec(max_usd=0.0000001)))
    assert r.status in {"budget_exhausted", "low_confidence", "ok"}
    assert r.budget["exhausted_reason"]
    assert r.usage.cost_usd <= 0.0000001 or r.usage.model_calls <= 1


async def test_retrieval_failure_is_handled(tmp_path: Path) -> None:
    r = await orch(tmp_path, FakeData(chunks=[])).run(QueryRequest(query="What does the SpectoV privacy policy say?"))
    assert r.graph.nodes["retrieve"].status.value == "skipped"
    assert r.answer is not None


async def test_tool_failure_is_handled(tmp_path: Path) -> None:
    r = await orch(tmp_path).run(QueryRequest(query="What is 10 / 0?"))
    assert r.graph.nodes["calculator"].status.value == "skipped"
    assert "division by zero" in r.graph.nodes["calculator"].error
    assert r.answer is not None


async def test_fixed_vs_adaptive_cost(tmp_path: Path) -> None:
    o = orch(tmp_path)
    q = "What is 1250 * 12?"
    a = await o.run(QueryRequest(query=q, mode="adaptive"))
    f = await o.run(QueryRequest(query=q, mode="fixed"))
    assert a.usage.cost_usd < f.usage.cost_usd
    assert "model_t3" in f.routing["executed_path"]


async def test_verifier_is_from_a_different_family(tmp_path: Path) -> None:
    o = orch(tmp_path)
    r = await o.run(QueryRequest(query="Verify whether SpectoV is incorporated in Uttar Pradesh"))
    verify_calls = [c for c in r.model_calls if c["node_id"].startswith("verify")]
    answer_calls = [c for c in r.model_calls if c["node_id"].startswith("model_")]
    fam = {role: spec.family for role, spec in o.registry.specs.items()}
    for v in verify_calls:
        assert all(fam[v["role"]] != fam[a["role"]] for a in answer_calls[:1])
