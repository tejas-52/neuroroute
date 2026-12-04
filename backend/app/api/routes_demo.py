"""Walkthrough for the dashboard's animated "How it works" view.

Runs a fixed set of example questions through the real orchestrator once per server process and
returns what happened to each (route, data steps, cost vs the fixed pipeline, confidence decision).
Results are cached in memory and not stored as traces. In mock mode every value is SIMULATED; in
real mode the six questions cost a fraction of a cent, once per process.
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_orchestrator
from app.schemas.query import QueryRequest

router = APIRouter(prefix="/api/demo", tags=["demo"])

EXAMPLES: list[dict[str, str]] = [
    {"key": "fact", "group": "General", "title": "Simple fact", "query": "What is the capital of Japan?"},
    {"key": "calc", "group": "General", "title": "Calculation", "query": "What is 18% of 4,250?"},
    {"key": "code", "group": "General", "title": "Code", "query": "Write a Python function is_palindrome(s) that ignores case and spaces, and test it."},
    {"key": "sql", "group": "SpectoV enterprise", "title": "Business numbers", "query": "Compare FY 2024-25 and FY 2025-26 revenue growth."},
    {"key": "rag", "group": "SpectoV enterprise", "title": "Policy documents", "query": "What does the SpectoV privacy policy say about data retention?"},
    {"key": "multi", "group": "SpectoV enterprise", "title": "Multi-step analysis", "query": "Step by step: how much of FY 2025-26 revenue is not explained by the mock client projects, and what might explain the gap?"},
]
DATA_KINDS = {"sql", "retrieve", "tool", "verify", "escalate"}


def summarise(example: dict[str, str], r: Any) -> dict[str, Any]:
    nodes = r.graph.nodes
    path = r.routing.get("executed_path", [])
    steps = []
    for nid in path:
        n = nodes.get(nid)
        if n is None or n.kind.value not in DATA_KINDS:
            continue
        label = n.params.get("tool") if n.kind.value == "tool" else n.kind.value
        steps.append({"id": nid, "kind": n.kind.value, "label": label, "runtime": n.inserted_at_runtime})
    decisions = r.routing.get("decisions", [])
    cls = r.routing.get("classification", {})
    return example | {
        "status": r.status, "simulated": r.simulated, "provider_mode": r.provider_mode,
        "complexity": r.complexity, "severity": r.routing.get("severity"), "drivers": r.routing.get("drivers", []),
        "task": cls.get("primary_task"), "data_need": cls.get("data_need"),
        "selected_role": r.routing.get("selected_role"), "selected_model": r.routing.get("selected_model"),
        "final_role": r.routing.get("final_role"), "reasons": r.routing.get("reasons", []),
        "steps": steps, "path": path,
        "cost_usd": r.usage.cost_usd, "fixed_estimate_usd": r.routing.get("fixed_estimate_usd"),
        "latency_ms": r.usage.latency_ms, "model_calls": r.usage.model_calls, "escalations": r.usage.escalations,
        "confidence": r.confidence, "raw_confidence": (r.confidence_detail or {}).get("raw_score"),
        "decisions": [{"action": d["action"], "confidence": d["confidence"], "reason": d["reason"]} for d in decisions],
        "citations": [c.source_id for c in r.citations][:6],
        "answer": (r.answer or "")[:400],
    }


@router.get("/walkthrough")
async def walkthrough(request: Request, orch: Any = Depends(get_orchestrator)) -> dict[str, Any]:
    state = request.app.state
    if not hasattr(state, "demo_lock"):
        state.demo_lock = asyncio.Lock()
    async with state.demo_lock:
        if getattr(state, "demo_cache", None) is None:
            items = []
            for ex in EXAMPLES:
                items.append(summarise(ex, await orch.run(QueryRequest(query=ex["query"]))))
            state.demo_cache = {
                "items": items,
                "thresholds": {"high": getattr(orch, "conf_high", None), "low": getattr(orch, "conf_low", None)},
                "simulated": any(i["simulated"] for i in items),
            }
    return state.demo_cache
