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


async def test_truncated_answer_escalates(tmp_path: Path) -> None:
    o = orch(tmp_path)
    t1 = mock(o, "t1")
    real = t1.generate

    async def cut_off(request):
        res = await real(request)
        return res.model_copy(update={"truncated": True, "finish_reason": "length"})
    t1.generate = cut_off
    r = await o.run(QueryRequest(query="What is 12 * 7?"))
    assert r.usage.escalations >= 1
    assert r.routing["final_role"] != "t1"


async def test_failing_verifier_is_not_retried_in_a_loop(tmp_path: Path) -> None:
    o = orch(tmp_path, nr_conf_high=0.999, nr_conf_low=0.001)  # every answer lands in the "verify" band
    for role in ("t2", "verifier", "t3"):
        mock(o, role).fail_queue.extend(ModelResponseError("model ran out of output tokens") for _ in range(50))
    r = await o.run(QueryRequest(query="What is the capital of France?"))
    assert any(n.kind.value == "verify" for n in r.graph.nodes.values())
    verifies = [n for n in r.graph.nodes.values() if n.kind.value == "verify"]
    assert len(verifies) <= 2
    assert not any("exceeded" in n for n in r.notes)


class CodeData(NullDataServices):
    def __init__(self, has_tests: bool, passed: bool = True):
        self.has_tests, self.passed = has_tests, passed

    async def run_tool(self, tool, question, context):
        from app.core.data_services import ToolResult
        return ToolResult(ok=True, tool=tool, value=self.passed, output="",
                          detail={"has_tests": self.has_tests, "returncode": 0 if self.passed else 1})


CODE_Q = "Write a Python function that reverses a linked list, with tests."


async def _code_check_signal(tmp_path: Path, data) -> float | None:
    r = await orch(tmp_path, data).run(QueryRequest(query=CODE_Q))
    assert "code_exec" in r.routing["executed_path"]
    first_conf = next(n for n in r.graph.nodes.values() if n.kind.value == "confidence" and n.output)
    return first_conf.output["detail"]["signals"].get("check_pass")


async def test_code_that_only_runs_is_not_a_passed_check(tmp_path: Path) -> None:
    assert await _code_check_signal(tmp_path, CodeData(has_tests=False)) is None


async def test_code_with_passing_asserts_is_a_passed_check(tmp_path: Path) -> None:
    assert await _code_check_signal(tmp_path, CodeData(has_tests=True)) == 1.0


async def test_crashing_code_is_a_failed_check(tmp_path: Path) -> None:
    assert await _code_check_signal(tmp_path, CodeData(has_tests=False, passed=False)) == 0.0


async def test_not_available_despite_evidence_escalates(tmp_path: Path) -> None:
    chunks = [RetrievedChunk(document_id="DOC-001", chunk_id="DOC-001-C1", title="Leave policy", text=
                             "Employees get 18 days of earned leave per year.", score=0.8, data_status="MOCK_SYNTHETIC")]
    o = orch(tmp_path, FakeData(chunks=chunks))
    for role in ("t1", "t2"):  # whichever tier answers first gives up
        p = mock(o, role)

        async def gives_up(request, _real=p.generate):
            res = await _real(request)
            return res.model_copy(update={"text": "The answer is not available in the provided data."})
        p.generate = gives_up
    r = await o.run(QueryRequest(query="How many days of earned leave do employees get according to the leave policy?"))
    first = next(n for n in r.graph.nodes.values() if n.kind.value == "confidence" and n.output)
    assert first.output["detail"]["signals"]["policy"] == 0.1
    assert first.output["action"] == "escalate"


async def test_code_sandbox_has_no_network() -> None:
    from app.tools.code_exec import run_python
    r = await run_python("import urllib.request\nurllib.request.urlopen('https://pypi.org', timeout=3)\nprint('reached')")
    assert r.value is False and "reached" not in r.output
    assert r.detail["network_isolation"] in ("namespace", "socket guard")


def test_evidence_support_needs_the_number_in_its_context() -> None:
    from app.core.graph_executor import evidence_support
    ev = "All new employees serve a 6-month probation period. Apply 7 calendar days ahead. Basic pay is 40% of fixed pay; HRA is 50% of basic."
    assert evidence_support("All new employees serve a 6-month probation period.", ev) == 1.0
    assert evidence_support("The probation lasts 6 months.", ev) == 1.0  # paraphrase with the same unit
    assert evidence_support("All new employees serve a 7-month probation period.", ev) <= 0.5  # 7 occurs, but as days
    assert evidence_support("Basic pay is 50% of fixed pay.", ev) <= 0.5  # 50% occurs, but of basic
    assert evidence_support("Basic pay is 45% of fixed pay.", ev) == 0.0
