from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings


def test_health(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["provider_mode"] == "mock"


def test_config_never_leaks_key(tmp_path) -> None:
    s = make_settings(tmp_path, neuroroute_mode="real", nebius_api_key="sk-very-secret", nr_enterprise_data=False)
    with TestClient(create_app(s)) as c:
        r = c.get("/api/config")
    assert r.status_code == 200
    assert "sk-very-secret" not in r.text
    body = r.json()
    assert body["api_key_present"] is True
    assert body["provider_mode"] == "mock"  # model ids missing -> honest fallback
    assert body["fallback_reasons"]


def test_empty_and_blank_queries_rejected(client: TestClient) -> None:
    assert client.post("/api/query", json={"query": ""}).status_code == 422
    assert client.post("/api/query", json={"query": "   \n "}).status_code == 422
    assert client.post("/api/query", json={}).status_code == 422


def test_overlong_query_rejected(client: TestClient) -> None:
    r = client.post("/api/query", json={"query": "x" * 8001})
    assert r.status_code == 413


def test_invalid_budget_rejected(client: TestClient) -> None:
    r = client.post("/api/query", json={"query": "hi", "budget": {"max_usd": -1}})
    assert r.status_code == 422


def test_query_is_traced_and_retrievable(client: TestClient) -> None:
    r = client.post("/api/query", json={"query": "  What products does SpectoV offer?  "})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in {"ok", "low_confidence"}
    assert body["query"] == "What products does SpectoV offer?"
    assert body["simulated"] is True and body["provider_mode"] == "mock"
    assert body["graph"]["nodes"]["classify"]["status"] == "done"
    assert body["routing"]["selected_role"] in {"t1", "t2", "t3"} and body["routing"]["reasons"]
    assert body["model_calls"] and body["usage"]["cost_usd"] > 0
    assert r.headers["x-request-id"]
    rid = body["request_id"]
    assert client.get(f"/api/traces/{rid}").json()["request_id"] == rid
    assert client.get("/api/traces").json()[0]["request_id"] == rid
    assert client.get("/api/metrics/summary").json()["total_requests"] == 1


def test_unknown_trace_404(client: TestClient) -> None:
    assert client.get("/api/traces/nope").status_code == 404


def test_model_calls_are_persisted(client: TestClient) -> None:
    rid = client.post("/api/query", json={"query": "What is 12 * 7?"}).json()["request_id"]
    calls = client.get(f"/api/traces/{rid}").json()["model_calls"]
    assert calls and calls[0]["role"] in {"t1", "t2", "t3", "code"}


def test_metrics_analytics(client: TestClient) -> None:
    for q in ["What is 12 * 7?", "Which department has the highest expenses?", "Summarize recent customer complaints"]:
        assert client.post("/api/query", json={"query": q}).status_code == 200
    m = client.get("/api/metrics").json()
    o = m["overview"]
    assert o["total_requests"] == 3 and o["p95_latency_ms"] >= o["p50_latency_ms"] > 0
    assert o["simulated_requests"] == 3
    assert m["cost"]["by_model"] and m["cost"]["fixed_pipeline_estimate_usd"] > 0
    assert m["routing"]["selected_role"] and m["rag"]["retrieval_requests"] >= 1
    assert len(m["series"]) == 3


def test_percentile() -> None:
    from app.monitoring.metrics import percentile
    assert percentile([1, 2, 3, 4], 50) == 2.5 and percentile([], 95) == 0.0 and percentile([5], 95) == 5


def test_benchmark_endpoints(client) -> None:
    from app.api import routes_benchmark

    if not (routes_benchmark.RESULTS / "latest.txt").exists():
        assert client.get("/api/benchmark/latest").status_code == 404
        return
    body = client.get("/api/benchmark/latest").json()
    run_id = body["meta"]["run_id"]
    assert {"fixed", "adaptive"} <= set(body["summary"])
    assert body["meta"]["simulated"] == (body["meta"]["provider_mode"] == "mock")
    assert run_id in client.get("/api/benchmark/runs").json()
    assert client.get(f"/api/benchmark/{run_id}/charts/cost.png").headers["content-type"] == "image/png"
    assert client.get(f"/api/benchmark/{run_id}/charts/..%2Fsummary.json").status_code == 404
    assert client.get("/api/benchmark/not-a-run").status_code == 404
    assert "SIMULATED" in client.get(f"/api/benchmark/{run_id}/report").text or not body["meta"]["simulated"]


def test_config_reports_effective_thresholds(client) -> None:
    th = client.get("/api/config").json()["confidence_thresholds"]
    assert th["low"] <= th["high"] and th["source"]


def test_demo_walkthrough(client) -> None:
    body = client.get("/api/demo/walkthrough").json()
    items = body["items"]
    assert len(items) == 6 and body["simulated"] is True
    by = {i["key"]: i for i in items}
    assert by["fact"]["selected_role"] == "t1"
    assert not {s["kind"] for s in by["fact"]["steps"]} & {"sql", "retrieve"}
    assert any(s["kind"] == "sql" for s in by["sql"]["steps"])
    assert any(s["kind"] == "retrieve" for s in by["rag"]["steps"])
    assert all(i["fixed_estimate_usd"] >= i["cost_usd"] for i in items)
    assert client.get("/api/demo/walkthrough").json() == body  # cached, not re-run
    assert client.get("/api/traces").json() == []               # not stored as traces


def test_headline_is_public_and_aggregate_only(client) -> None:
    j = client.get("/api/headline").json()
    assert set(j) <= {"available", "meta", "comparison"}
    if j["available"]:
        assert set(j["comparison"]) == {"cost_change_pct", "p50_latency_change_pct", "task_success_change_pts"}


def test_mission_is_public_and_pairs_both_pipelines(client) -> None:
    j = client.get("/api/mission").json()
    if j["available"]:
        q = j["questions"][0]
        assert {"fixed", "nr", "q"} <= set(q) and {"cost", "ms", "ok"} <= set(q["fixed"])
        assert all(s["reproduced"] for s in j["saves"])
