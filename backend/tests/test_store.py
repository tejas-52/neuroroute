from datetime import datetime, timezone
from pathlib import Path

from app.database.store import TraceStore
from app.schemas.query import QueryResponse, UsageSummary


def resp(rid: str, status: str = "ok", esc: int = 0, cost: float = 0.001) -> QueryResponse:
    return QueryResponse(
        request_id=rid, created_at=datetime.now(timezone.utc), query="q", mode="adaptive",
        provider_mode="mock", status=status, confidence=0.9,
        usage=UsageSummary(input_tokens=10, output_tokens=5, cost_usd=cost, latency_ms=100, escalations=esc),
    )


def test_save_get_list_and_summary(tmp_path: Path) -> None:
    store = TraceStore(f"sqlite:///{tmp_path / 't.db'}")
    store.save_response(resp("a"))
    store.save_response(resp("b", status="low_confidence", esc=1, cost=0.003))
    store.add_model_call(request_id="a", node_id="t1", role="t1", tier=1, provider="mock",
                         model_id="mock-t1", input_tokens=10, output_tokens=5, cost_usd=0.001, latency_ms=50)
    assert store.get_response("a")["request_id"] == "a"
    assert store.get_response("missing") is None
    assert {r["request_id"] for r in store.list_requests()} == {"a", "b"}
    assert store.model_calls("a")[0]["model_id"] == "mock-t1"
    s = store.summary()
    assert s["total_requests"] == 2 and s["successful_requests"] == 1
    assert s["total_tokens"] == 30 and s["escalation_rate"] == 0.5
    assert abs(s["avg_cost_usd"] - 0.002) < 1e-9


def test_empty_summary(tmp_path: Path) -> None:
    assert TraceStore(f"sqlite:///{tmp_path / 'e.db'}").summary()["total_requests"] == 0
