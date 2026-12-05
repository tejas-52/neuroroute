"""Benchmark runner: Architecture A (fixed pipeline) vs Architecture B (NeuroRoute adaptive).

Both architectures answer the same questions with the same models, data and tools. In mock
mode the models are the capability simulator, so every number is SIMULATED; in real mode the
Nebius models answer and a hard spending cap applies.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.core.orchestrator import NeuroRouteOrchestrator
from app.evaluation.scoring import answer_correct, score
from app.monitoring.metrics import percentile
from app.schemas.graph import NodeKind
from app.schemas.query import QueryRequest

TIER_OF_ROLE = {"t1": 1, "t2": 2, "code": 2, "t3": 3}


def split_of(item_id: str) -> str:
    h = int(hashlib.sha256(item_id.encode()).hexdigest()[:8], 16) % 100
    return "train" if h < 60 else "val" if h < 80 else "test"


def load_items(root: Path, include_general: bool = True) -> list[dict[str, Any]]:
    items = [json.loads(line) for line in (root / "benchmark" / "spectov_benchmark.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    gen = root / "benchmark" / "general_tasks.jsonl"
    if include_general and gen.exists():
        items += [json.loads(line) for line in gen.read_text(encoding="utf-8").splitlines() if line.strip()]
    for it in items:
        it["split"] = split_of(it["id"])
    return items


def stratified_sample(items: list[dict[str, Any]], n: int, seed: int = 7) -> list[dict[str, Any]]:
    """Take n items keeping the mix of benchmark types and tiers."""
    import random

    groups: dict[tuple, list] = defaultdict(list)
    for it in items:
        groups[(it["benchmark_type"], it["complexity_tier"])].append(it)
    rng = random.Random(seed)
    out: list[dict[str, Any]] = []
    for g in groups.values():
        rng.shuffle(g)
    total = len(items)
    for key, g in sorted(groups.items()):
        k = max(1, round(n * len(g) / total))
        out += g[:k]
    rng.shuffle(out)
    return out[:n]


TIER_DIFFICULTY = {1: 0.15, 2: 0.4, 3: 0.65, 4: 0.9}  # labelled benchmark tier -> simulator difficulty


async def run_one(orch: NeuroRouteOrchestrator, item: dict[str, Any], arch: str) -> dict[str, Any]:
    hints: dict[str, Any] = {"sim_salt": item["id"],
                             "evidence_ids": [e for e in str(item.get("evidence_ids") or "").split(";") if e]}
    if orch.registry.provider_mode == "mock":
        # simulation only: what a model that "knows" the answer would say, and how hard the item is
        # by its own label. NeuroRoute's complexity estimate is never used as the item's difficulty.
        hints["reference_answer"] = item.get("reference_summary") or item["expected_answer"]
        hints["difficulty"] = TIER_DIFFICULTY.get(int(item["complexity_tier"]), 0.5)
    t0 = time.perf_counter()
    resp = await orch.run(QueryRequest(query=item["question"], mode=arch), sim_hints=hints)
    wall = (time.perf_counter() - t0) * 1000
    cites = [c.model_dump() for c in resp.citations]
    sc = score(item, resp.answer, cites)
    model_nodes = [n for n in resp.graph.nodes.values() if n.kind == NodeKind.MODEL and n.output]
    first_answer = model_nodes[0].output.get("answer") if model_nodes else None
    retrieved = [n for n in resp.graph.nodes.values() if n.kind == NodeKind.RETRIEVE and n.output]
    doc_ids = {d["id"] for n in retrieved for d in n.output.get("documents", [])}
    want_docs = {e for e in hints["evidence_ids"] if e.startswith("DOC-")}
    return {
        "id": item["id"], "split": item["split"], "arch": arch, "benchmark_type": item["benchmark_type"],
        "tier": item["complexity_tier"], "answer_type": item["answer_type"], "status": resp.status,
        "answer": resp.answer, "confidence": resp.confidence,
        "raw_confidence": resp.confidence_detail.get("raw_score") if resp.confidence_detail else None,
        "complexity": resp.complexity, "selected_role": resp.routing.get("selected_role"),
        "final_role": resp.routing.get("final_role"), "escalations": resp.usage.escalations,
        "cost_usd": resp.usage.cost_usd, "input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens,
        "latency_ms": resp.usage.latency_ms, "wall_ms": wall, "model_calls": resp.usage.model_calls,
        "tool_calls": resp.usage.tool_calls, "path": resp.routing.get("executed_path"),
        "first_answer_correct": answer_correct(item, first_answer) if first_answer else None,
        # what the first model said and why the router moved on: the "saves" view shows these side by side
        "first_answer": (first_answer or "")[:800] or None,
        "first_role": (model_nodes[0].output.get("role") if model_nodes else None) or resp.routing.get("selected_role"),
        "decisions": [{"action": d.get("action"), "confidence": d.get("confidence"), "reason": d.get("reason")}
                      for d in (resp.routing.get("decisions") or [])],
        "retrieval_ran": bool(retrieved), "retrieval_hit": (bool(want_docs & doc_ids) if want_docs and retrieved else None),
        "needs_docs": bool(want_docs), "simulated": resp.simulated, **sc,
    }


async def run_benchmark(
    orch: NeuroRouteOrchestrator, items: list[dict[str, Any]], archs: tuple[str, ...] = ("fixed", "adaptive"),
    concurrency: int = 8, max_usd: float | None = None, progress: bool = True,
) -> list[dict[str, Any]]:
    sem = asyncio.Semaphore(concurrency)
    spent = {"usd": 0.0}
    stopped = {"flag": False}
    rows: list[dict[str, Any]] = []

    async def task(it: dict[str, Any], arch: str) -> None:
        async with sem:
            if stopped["flag"]:
                return
            row = await run_one(orch, it, arch)
            spent["usd"] += row["cost_usd"]
            rows.append(row)
            if max_usd is not None and spent["usd"] >= max_usd:
                stopped["flag"] = True
            if progress and len(rows) % 200 == 0:
                print(f"  {len(rows)} runs, ${spent['usd']:.4f} spent", flush=True)

    await asyncio.gather(*(task(it, a) for it in items for a in archs))
    if stopped["flag"]:
        print(f"stopped at the spending cap (${max_usd}); {len(rows)} runs completed", flush=True)
    return rows


# ---------------------------------------------------------------- summaries
def ece(rows: list[dict[str, Any]], key: str = "confidence", bins: int = 10) -> float:
    pts = [(r[key], r["correct"]) for r in rows if r.get(key) is not None]
    if not pts:
        return 0.0
    total = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [(c, y) for c, y in pts if (lo <= c < hi) or (b == bins - 1 and c == 1.0)]
        if sel:
            total += len(sel) / len(pts) * abs(sum(c for c, _ in sel) / len(sel) - sum(y for _, y in sel) / len(sel))
    return total


def reliability(rows: list[dict[str, Any]], key: str = "confidence", bins: int = 10) -> list[dict[str, float]]:
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [r for r in rows if r.get(key) is not None and ((lo <= r[key] < hi) or (b == bins - 1 and r[key] == 1.0))]
        if sel:
            out.append({"bin": round((lo + hi) / 2, 2), "confidence": sum(r[key] for r in sel) / len(sel),
                        "accuracy": sum(r["correct"] for r in sel) / len(sel), "n": len(sel)})
    return out


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {}
    n = len(rows)
    lat = [r["latency_ms"] for r in rows]
    esc = [r for r in rows if r["escalations"] > 0]
    unnecessary = [r for r in esc if r["first_answer_correct"]]
    routed = [r for r in rows if r["selected_role"] in TIER_OF_ROLE]
    exp_tier = lambda r: min(3, r["tier"])  # noqa: E731 - tier 4 means "large model + tools"
    rag_rows = [r for r in rows if r["retrieval_hit"] is not None]
    needs_docs = [r for r in rows if r["needs_docs"]]
    conf_rows = [r for r in rows if r["confidence"] is not None]
    return {
        "n": n,
        "accuracy": sum(r["correct"] for r in rows) / n,
        "task_success_rate": sum(r["compliant"] for r in rows) / n,
        "synthetic_flag_rate": sum(r["synthetic_flag_ok"] for r in rows) / n,
        "avg_latency_ms": sum(lat) / n,
        "p50_latency_ms": percentile(lat, 50),
        "p95_latency_ms": percentile(lat, 95),
        "avg_cost_usd": sum(r["cost_usd"] for r in rows) / n,
        "total_cost_usd": sum(r["cost_usd"] for r in rows),
        "avg_input_tokens": sum(r["input_tokens"] for r in rows) / n,
        "avg_output_tokens": sum(r["output_tokens"] for r in rows) / n,
        "avg_model_calls": sum(r["model_calls"] for r in rows) / n,
        "escalation_rate": len(esc) / n,
        "unnecessary_escalation_rate": len(unnecessary) / len(esc) if esc else 0.0,
        "routing_accuracy": (sum(TIER_OF_ROLE[r["selected_role"]] == exp_tier(r) for r in routed) / len(routed)) if routed else None,
        "under_provisioned_rate": (sum(TIER_OF_ROLE[r["selected_role"]] < exp_tier(r) for r in routed) / len(routed)) if routed else None,
        "over_provisioned_rate": (sum(TIER_OF_ROLE[r["selected_role"]] > exp_tier(r) for r in routed) / len(routed)) if routed else None,
        "ece": ece(conf_rows),
        "brier": sum((r["confidence"] - r["correct"]) ** 2 for r in conf_rows) / len(conf_rows) if conf_rows else None,
        "retrieval_rate": sum(r["retrieval_ran"] for r in rows) / n,
        "rag_retrieval_accuracy": sum(r["retrieval_hit"] for r in rag_rows) / len(rag_rows) if rag_rows else None,
        "doc_questions_retrieved": (sum(r["retrieval_ran"] for r in needs_docs) / len(needs_docs)) if needs_docs else None,
        "status": {s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}},
        "by_tier": {t: _mini([r for r in rows if r["tier"] == t]) for t in sorted({r["tier"] for r in rows})},
        "by_type": {t: _mini([r for r in rows if r["benchmark_type"] == t]) for t in sorted({r["benchmark_type"] for r in rows})},
        "final_role_mix": {k: sum(r["final_role"] == k for r in rows) / n for k in sorted({str(r["final_role"]) for r in rows})},
        "reliability": reliability(conf_rows),
    }


def _mini(rows: list[dict[str, Any]]) -> dict[str, float]:
    n = len(rows) or 1
    return {"n": len(rows), "accuracy": sum(r["correct"] for r in rows) / n,
            "task_success_rate": sum(r["compliant"] for r in rows) / n,
            "avg_cost_usd": sum(r["cost_usd"] for r in rows) / n,
            "avg_latency_ms": sum(r["latency_ms"] for r in rows) / n,
            "escalation_rate": sum(r["escalations"] > 0 for r in rows) / n}


def compare(summary: dict[str, dict[str, Any]]) -> dict[str, Any]:
    a, b = summary.get("fixed"), summary.get("adaptive")
    if not a or not b:
        return {}
    pct = lambda new, old: (new - old) / old * 100 if old else math.nan  # noqa: E731
    return {
        "cost_change_pct": pct(b["avg_cost_usd"], a["avg_cost_usd"]),
        "p50_latency_change_pct": pct(b["p50_latency_ms"], a["p50_latency_ms"]),
        "p95_latency_change_pct": pct(b["p95_latency_ms"], a["p95_latency_ms"]),
        "accuracy_change_pts": (b["accuracy"] - a["accuracy"]) * 100,
        "task_success_change_pts": (b["task_success_rate"] - a["task_success_rate"]) * 100,
        "tokens_change_pct": pct(b["avg_input_tokens"] + b["avg_output_tokens"], a["avg_input_tokens"] + a["avg_output_tokens"]),
    }
