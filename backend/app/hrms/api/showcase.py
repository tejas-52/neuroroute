"""NeuroRoute showcase: how the AI engine behind the HR system routes each request, for admins and demos.

Everything shown comes from recorded runs in this organisation's ai_request_logs (full traces), or from a run
the admin starts here. Savings are measured against the engine's own estimate of a fixed pipeline (every request
on the largest model plus retrieval and a checker), recorded per request at planning time.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.schemas.query import Attachment
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.hrms import ai_gateway
from app.hrms.common import scoped
from app.hrms.db import get_db
from app.hrms.models import AIRequestLog
from app.hrms.rbac import Principal
from app.hrms.security import require

router = APIRouter(prefix="/api/v1/ai/showcase", tags=["ai"])

FEATURE_LABEL = {
    "policy_qa": "HR Assistant", "feedback_summary": "Interview feedback summary", "workforce_insight": "Workforce briefing",
    "interview_questions": "Interview questions", "candidate_summary": "Candidate summary", "performance_summary": "Performance summary",
    "predictive_analytics": "Analytics briefing", "document_summary": "Document summary", "showcase": "Showcase run",
}
SEVERITIES = ["simple", "moderate", "complex"]

# Questions of rising difficulty for live demos (answered from policies the admin may read).
PRESETS = [
    {"label": "Simple lookup", "question": "How many leave days do I have?"},
    {"label": "Policy question", "question": "What is the POSH complaint process and the timelines HR must follow?"},
    {"label": "Multi-policy reasoning", "question": "An employee on probation with 4 earned leaves wants 10 days off in March during the "
                                                    "appraisal cycle; analyse the leave, probation and notice rules and calculate how many days would be unpaid."},
    {"label": "Trade-offs", "question": "If I resign today with a 60 day notice period and 11 earned leaves, what is my last working day, "
                                        "can I encash leave, and how does the probation policy change this? Explain the trade-offs."},
    {"label": "Calculation + policy", "question": "Calculate 18% of 774000 and compare with the hybrid allowance policy, then reason about "
                                                  "whether exceptions need approval from whom."},
    {"label": "Hard comparison", "question": "Compare the maternity and paternity leave policies and explain which rules apply if a child is "
                                             "adopted, step by step."},
]

# Judge mode: a fixed script of easy → hard questions, each run both ways, so a demo never depends on live typing.
JUDGE_SCRIPT = [
    {"label": "Easy", "question": "How many leave days do I have?"},
    {"label": "Medium", "question": "What is the POSH complaint process and the timelines HR must follow?"},
    {"label": "Hard", "question": PRESETS[4]["question"]},
]


def _row(l: AIRequestLog) -> dict[str, Any]:
    t = l.trace or {}
    ro = t.get("routing") or {}
    calls = [c for c in t.get("model_calls") or [] if c.get("ok")]
    nodes = (t.get("graph") or {}).get("nodes") or {}
    decisions = ro.get("decisions") or []
    return {"id": l.id, "at": l.created_at, "feature": l.feature, "feature_label": FEATURE_LABEL.get(l.feature, l.feature.replace("_", " ")),
            "question": l.question[:300], "status": l.status, "mode": t.get("mode", "adaptive"),
            "complexity": t.get("complexity"), "severity": ro.get("severity"), "drivers": ro.get("drivers") or [],
            "first_role": ro.get("selected_role"), "final_role": ro.get("final_role") or ro.get("selected_role"),
            "route": [c.get("role") for c in calls],
            "steps": [{"role": c.get("role"), "check": (nodes.get(c.get("node_id"), {}) or {}).get("kind") == "verify"} for c in calls],
            "reasons": ro.get("reasons") or [],
            "decisions": [{"action": d.get("action"), "confidence": d.get("confidence"), "reason": d.get("reason")} for d in decisions],
            "escalations": l.escalations, "confidence": l.confidence, "cost_usd": l.cost_usd,
            "fixed_estimate_usd": ro.get("fixed_estimate_usd"), "latency_ms": l.latency_ms,
            "budget_usd": (t.get("budget") or {}).get("max_usd"), "budget_ms": (t.get("budget") or {}).get("max_ms"),
            "simulated": t.get("simulated", l.provider_mode != "real")}


def _engine_logs(db: Session, p: Principal, days: int) -> list[AIRequestLog]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    return [l for l in db.scalars(scoped(AIRequestLog, p).where(AIRequestLog.created_at >= since, AIRequestLog.trace.is_not(None))
                                  .order_by(AIRequestLog.id.desc()).limit(2000))]


@router.get("/overview")
def overview(request: Request, days: int = Query(30, ge=1, le=365), p: Principal = Depends(require("ai.console")),
             db: Session = Depends(get_db)) -> dict:
    logs = _engine_logs(db, p, days)
    rows = [_row(l) for l in logs]
    adaptive = [r for r in rows if r["mode"] == "adaptive"]
    # side-by-side runs: a fixed-pipeline run logged right after an adaptive run of the same question
    by_id = {r["id"]: r for r in rows}
    pairs = [(by_id[r["id"] - 1], r) for r in rows if r["mode"] == "fixed" and (r["id"] - 1) in by_id
             and by_id[r["id"] - 1]["mode"] == "adaptive" and by_id[r["id"] - 1]["question"] == r["question"]]
    pa, pf = sum(a["cost_usd"] for a, _ in pairs), sum(f["cost_usd"] for _, f in pairs)
    priced = [r for r in adaptive if r["fixed_estimate_usd"]]
    cost = sum(r["cost_usd"] for r in priced)
    fixed = sum(r["fixed_estimate_usd"] for r in priced)
    by_sev: dict[str, Counter] = defaultdict(Counter)
    for r in adaptive:
        by_sev[r["severity"] or "unknown"][r["final_role"] or "none"] += 1
    conf = [r["confidence"] for r in adaptive if r["confidence"] is not None]
    lat = [r["latency_ms"] for r in adaptive]
    # model leaderboard: every successful call in adaptive runs, by role
    calls_by: dict[str, dict[str, float]] = defaultdict(lambda: {"calls": 0, "cost": 0.0, "ms": 0.0})
    for l in logs:
        t = l.trace or {}
        if t.get("mode", "adaptive") != "adaptive":
            continue
        for c in t.get("model_calls") or []:
            if c.get("ok") and c.get("role"):
                a = calls_by[c["role"]]
                a["calls"] += 1; a["cost"] += c.get("cost_usd") or 0.0; a["ms"] += c.get("latency_ms") or 0.0
    total_call_cost = sum(a["cost"] for a in calls_by.values())
    finals: dict[str, list[float]] = defaultdict(list)
    for r in adaptive:
        if r["final_role"]:
            finals[r["final_role"]].append(r["confidence"] if r["confidence"] is not None else float("nan"))
    leaderboard = []
    for role in sorted(set(calls_by) | set(finals), key=lambda x: ["t1", "code", "t2", "t3", "verifier"].index(x) if x in ["t1", "code", "t2", "t3", "verifier"] else 9):
        a, f = calls_by.get(role, {"calls": 0, "cost": 0.0, "ms": 0.0}), [x for x in finals.get(role, []) if x == x]
        leaderboard.append({"role": role, "final_answers": len(finals.get(role, [])), "calls": int(a["calls"]),
                            "cost_usd": round(a["cost"], 6), "cost_share": round(a["cost"] / total_call_cost, 4) if total_call_cost else None,
                            "avg_confidence": round(mean(f), 3) if f else None,
                            "avg_latency_ms": round(a["ms"] / a["calls"], 1) if a["calls"] else None})
    # complexity heatmap: HR feature x how hard NeuroRoute judged its questions
    heat: dict[str, dict[str, Any]] = {}
    for r in adaptive:
        h = heat.setdefault(r["feature"], {"feature": r["feature"], "label": r["feature_label"], "simple": 0, "moderate": 0, "complex": 0,
                                           "total": 0, "_cx": [], "_large": 0})
        if r["severity"] in SEVERITIES:
            h[r["severity"]] += 1
        h["total"] += 1
        if r["complexity"] is not None:
            h["_cx"].append(r["complexity"])
        h["_large"] += r["final_role"] == "t3"
    heatmap = [{**{k: v for k, v in h.items() if not k.startswith("_")}, "avg_complexity": round(mean(h["_cx"]), 3) if h["_cx"] else None,
                "large_share": round(h["_large"] / h["total"], 3) if h["total"] else None}
               for h in sorted(heat.values(), key=lambda x: -x["total"])]
    registry = getattr(getattr(request.app.state, "orchestrator", None), "registry", None)
    models = {}
    if registry is not None:
        for role, spec in registry.specs.items():
            models[role] = {"name": spec.display_name, "tier": spec.tier, "price_in_per_m": spec.price_in_per_m,
                            "price_out_per_m": spec.price_out_per_m}
    orch = getattr(request.app.state, "orchestrator", None)
    thresholds = None
    if orch is not None:
        tt = orch.routing_cfg.get("tier_thresholds") or {}
        thresholds = {"conf_high": orch.conf_high, "conf_low": orch.conf_low, "tier_t1": tt.get("t1"), "tier_t2": tt.get("t2")}
    mode, _ = request.app.state.settings.provider_status()
    return {
        "days": days, "simulated": mode != "real", "provider_mode": mode,
        "note": "Demo mode: model calls are simulated; costs and latencies are estimates from the model price list." if mode != "real" else None,
        "totals": {"requests": len(adaptive), "cost_usd": round(cost, 6), "fixed_cost_usd": round(fixed, 6),
                   "saved_usd": round(fixed - cost, 6), "saved_pct": round(1 - cost / fixed, 4) if fixed else None,
                   "escalations": sum(r["escalations"] for r in adaptive), "escalated_requests": sum(1 for r in adaptive if r["escalations"]),
                   "avg_confidence": round(mean(conf), 3) if conf else None,
                   "low_confidence": sum(1 for r in adaptive if r["status"] == "low_confidence"),
                   "avg_latency_ms": round(mean(lat), 1) if lat else None},
        "measured": {"pairs": len(pairs), "adaptive_usd": round(pa, 6), "fixed_usd": round(pf, 6),
                     "saved_pct": round(1 - pa / pf, 4) if pf else None,
                     "adaptive_latency_ms": round(mean(a["latency_ms"] for a, _ in pairs), 1) if pairs else None,
                     "fixed_latency_ms": round(mean(f["latency_ms"] for _, f in pairs), 1) if pairs else None},
        "by_severity": [{"severity": s, **{k: v for k, v in by_sev.get(s, Counter()).items()}, "total": sum(by_sev.get(s, Counter()).values())}
                        for s in SEVERITIES],
        "by_feature": [{"feature": f, "label": FEATURE_LABEL.get(f, f), "requests": n}
                       for f, n in Counter(r["feature"] for r in adaptive).most_common()],
        "first_choice": dict(Counter(r["first_role"] or "none" for r in adaptive)),
        "leaderboard": leaderboard, "heatmap": heatmap, "thresholds": thresholds,
        "first_at": min((r["at"] for r in adaptive), default=None), "last_at": max((r["at"] for r in adaptive), default=None),
        "models": models, "presets": PRESETS, "judge_script": JUDGE_SCRIPT,
        "method": "Estimated savings compare each request's actual cost with the engine's planning-time estimate of a fixed pipeline "
                  "(largest model + retrieval + checker on every request); that estimate is conservative-high. 'Measured' uses "
                  "side-by-side runs started here with 'Compare with fixed pipeline'. The benchmark page holds the full evaluation.",
    }


@router.get("/requests")
def requests_(feature: str | None = Query(None, max_length=40), severity: Literal["simple", "moderate", "complex"] | None = None,
              escalated: bool | None = None, after_id: int | None = None, limit: int = Query(100, ge=1, le=500),
              days: int = Query(30, ge=1, le=365), p: Principal = Depends(require("ai.console")), db: Session = Depends(get_db)) -> dict:
    rows = [_row(l) for l in _engine_logs(db, p, days)]
    if feature:
        rows = [r for r in rows if r["feature"] == feature]
    if severity:
        rows = [r for r in rows if r["severity"] == severity]
    if escalated is not None:
        rows = [r for r in rows if bool(r["escalations"]) == escalated]
    if after_id is not None:
        rows = [r for r in rows if r["id"] > after_id]
    return {"items": rows[:limit], "total": len(rows), "latest_id": rows[0]["id"] if rows else None}


@router.get("/requests/{log_id}")
def request_trace(log_id: int, p: Principal = Depends(require("ai.console")), db: Session = Depends(get_db)) -> dict:
    l = db.get(AIRequestLog, log_id)
    if l is None or l.organization_id != p.org_id or l.trace is None:
        raise HTTPException(404, "AI request not found")
    return {"row": _row(l), "trace": l.trace}


class RunIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    max_usd: float | None = Field(None, gt=0, le=1)
    max_ms: int | None = Field(None, ge=200, le=120_000)
    compare_fixed: bool = False
    image: Attachment | None = None  # an image to ask about: routed through the vision model


@router.post("/run")
async def run(body: RunIn, request: Request, p: Principal = Depends(require("ai.console")), db: Session = Depends(get_db)) -> dict:
    """Run a question through NeuroRoute now (optionally with a cost cap) and return the full trace for replay.
    Data access is the signed-in admin's own: readable policies and their own records."""
    st = request.app.state
    if getattr(st, "orchestrator", None) is None:
        raise HTTPException(503, "The AI service is not available right now.")
    policies = await ai_gateway.policy_index(db, p.org_id)
    budget = {k: v for k, v in {"max_usd": body.max_usd, "max_ms": body.max_ms}.items() if v} or None
    att = [body.image] if body.image else []
    if body.image and body.image.kind != "image":
        raise HTTPException(422, "Only images can be attached here")
    res = await ai_gateway.run(st, db, p, "showcase", body.question.strip(), ai_gateway.HRDataServices(db, p, policies),
                               {"showcase": True}, budget=budget, attachments=att)
    out: dict[str, Any] = {"adaptive": request_trace(res.log_id, p, db)}
    if body.compare_fixed:
        fx = await ai_gateway.run(st, db, p, "showcase", body.question.strip(), ai_gateway.HRDataServices(db, p, policies),
                                  {"showcase": True, "comparison": "fixed"}, mode="fixed", attachments=att)
        out["fixed"] = request_trace(fx.log_id, p, db)
    return out


# ---------------------------------------------------------------- benchmark evidence (real runs win over simulated)
RESULTS = PROJECT_ROOT / "benchmark" / "results"
_GENERAL = re.compile(r"^[0-9]{8}-[0-9]{6}-(mock|real)$")
_DESKS = re.compile(r"^desks-heldout2-[0-9]{8}-[0-9]{6}-(mock|real)$")


def _newest(pattern: re.Pattern[str], results: Path, real: bool) -> Path | None:
    if not results.exists():
        return None
    runs = sorted((d for d in results.iterdir() if pattern.match(d.name) and d.name.endswith("-real" if real else "-mock")
                   and (d / "summary.json").exists()), key=lambda d: d.name[-20:], reverse=True)
    return runs[0] if runs else None


def evidence_from(results: Path) -> dict[str, Any]:
    """Headline numbers from the newest benchmark run: a real-model run (make real) when one exists, else the newest
    simulated run, clearly marked."""
    real = _newest(_GENERAL, results, True) is not None
    g, d = _newest(_GENERAL, results, real), _newest(_DESKS, results, real) or _newest(_DESKS, results, False)
    out: dict[str, Any] = {"real": real, "general": None, "desks": None,
                           "how_to_get_real": "On a laptop with the Nebius key in .env: make real  (about $1-3, capped by NR_BENCH_MAX_USD); "
                                              "then restart the server and this panel switches to the real numbers."}
    if g is not None:
        s = json.loads((g / "summary.json").read_text())
        f, a = s["summary"].get("fixed", {}), s["summary"].get("adaptive", {})
        out["general"] = {"run_id": s["meta"]["run_id"], "simulated": s["meta"].get("simulated", not real), "n": s["meta"].get("n_items"),
                          "models": s["meta"].get("models"),
                          "fixed": {k: f.get(k) for k in ("task_success_rate", "avg_cost_usd", "p50_latency_ms", "p95_latency_ms", "avg_model_calls")},
                          "adaptive": {k: a.get(k) for k in ("task_success_rate", "avg_cost_usd", "p50_latency_ms", "p95_latency_ms", "avg_model_calls", "escalation_rate")},
                          "comparison": s.get("comparison"), "ci": (s.get("paired_bootstrap") or {}).get("task_success_diff")}
    if d is not None:
        s = json.loads((d / "summary.json").read_text())
        f, a = s.get("all|fixed", {}), s.get("all|adaptive", {})
        out["desks"] = {"run_id": d.name, "simulated": d.name.endswith("-mock"), "n": a.get("n"),
                        "fixed": {k: f.get(k) for k in ("success", "cost", "p50_ms")}, "adaptive": {k: a.get(k) for k in ("success", "cost", "p50_ms", "escalation_rate")},
                        "leaks": (f.get("leaks") or 0) + (a.get("leaks") or 0)}
    return out


@router.get("/evidence")
def evidence(p: Principal = Depends(require("ai.console"))) -> dict:
    return evidence_from(RESULTS)
