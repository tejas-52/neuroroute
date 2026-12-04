"""Analytics over stored traces: the numbers behind the dashboard.

Everything is computed from recorded requests and model calls; nothing is estimated
here except `fixed_estimate_usd`, which the planner prices for each request as if it
had gone through the fixed pipeline (clearly labelled as an estimate).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def compute(responses: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(responses)
    lat = [r["usage"]["latency_ms"] for r in responses]
    costs = [r["usage"]["cost_usd"] for r in responses]
    tokens_in = sum(r["usage"]["input_tokens"] for r in responses)
    tokens_out = sum(r["usage"]["output_tokens"] for r in responses)
    ok = sum(r["status"] == "ok" for r in responses)
    esc = sum(r["usage"]["escalations"] > 0 for r in responses)
    confs = [r["confidence"] for r in responses if r.get("confidence") is not None]

    by_model: dict[str, dict[str, float]] = defaultdict(lambda: {"calls": 0, "cost_usd": 0.0, "input_tokens": 0,
                                                                 "output_tokens": 0, "latency_ms": 0.0, "failures": 0})
    for r in responses:
        for c in r.get("model_calls", []):
            m = by_model[c["role"]]
            m["calls"] += 1
            m["cost_usd"] += c["cost_usd"]
            m["input_tokens"] += c["input_tokens"]
            m["output_tokens"] += c["output_tokens"]
            m["latency_ms"] += c["latency_ms"]
            m["failures"] += 0 if c["ok"] else 1
    for m in by_model.values():
        m["avg_latency_ms"] = m["latency_ms"] / m["calls"] if m["calls"] else 0.0

    selected = Counter(r.get("routing", {}).get("selected_role") for r in responses)
    final = Counter(r.get("routing", {}).get("final_role") for r in responses)
    paths = Counter(" → ".join(r.get("routing", {}).get("executed_path", [])) for r in responses)
    tools = Counter(t["tool"] for r in responses for t in r.get("tool_calls", []))
    fixed_est = sum(r.get("routing", {}).get("fixed_estimate_usd", 0.0) for r in responses)

    rag_reqs = [r for r in responses if any(t["tool"] == "retrieve" for t in r.get("tool_calls", []))]
    rel = [c["score"] for r in responses for c in r.get("citations", []) if c.get("score") is not None]
    docs = Counter(c["source_id"] for r in rag_reqs for c in r.get("citations", []) if c.get("score") is not None)
    statuses = Counter(c["data_status"] for r in responses for c in r.get("citations", []))

    return {
        "overview": {
            "total_requests": n,
            "successful_requests": ok,
            "success_rate": ok / n if n else 0.0,
            "avg_latency_ms": sum(lat) / n if n else 0.0,
            "p50_latency_ms": percentile(lat, 50),
            "p95_latency_ms": percentile(lat, 95),
            "avg_cost_usd": sum(costs) / n if n else 0.0,
            "total_cost_usd": sum(costs),
            "total_tokens": tokens_in + tokens_out,
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "escalation_rate": esc / n if n else 0.0,
            "avg_confidence": sum(confs) / len(confs) if confs else 0.0,
            "simulated_requests": sum(bool(r.get("simulated")) for r in responses),
        },
        "cost": {
            "by_model": dict(by_model),
            "fixed_pipeline_estimate_usd": fixed_est,
            "savings_vs_fixed_usd": fixed_est - sum(costs),
            "savings_vs_fixed_pct": (1 - sum(costs) / fixed_est) * 100 if fixed_est else 0.0,
            "note": "fixed pipeline cost is the planner's estimate for the same requests; see the benchmark for measured comparisons",
        },
        "routing": {
            "selected_role": dict(selected),
            "final_role": dict(final),
            "top_paths": paths.most_common(8),
            "tool_usage": dict(tools),
            "status": dict(Counter(r["status"] for r in responses)),
        },
        "rag": {
            "retrieval_requests": len(rag_reqs),
            "retrieval_rate": len(rag_reqs) / n if n else 0.0,
            "avg_relevance": sum(rel) / len(rel) if rel else 0.0,
            "top_documents": docs.most_common(10),
            "citation_data_status": dict(statuses),
        },
        "series": [
            {"t": r["created_at"], "latency_ms": r["usage"]["latency_ms"], "cost_usd": r["usage"]["cost_usd"],
             "confidence": r.get("confidence"), "complexity": r.get("complexity"), "role": r.get("routing", {}).get("final_role"),
             "escalated": r["usage"]["escalations"] > 0}
            for r in sorted(responses, key=lambda r: r["created_at"])
        ][-300:],
    }
