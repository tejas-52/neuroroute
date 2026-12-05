"""NeuroRoute showcase: how the AI engine behind the HR system routes each request, for admins and demos.

Everything shown comes from recorded runs in this organisation's ai_request_logs (full traces), or from a run
the admin starts here. Savings are measured against the engine's own estimate of a fixed pipeline (every request
on the largest model plus retrieval and a checker), recorded per request at planning time.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.schemas.query import Attachment
from sqlalchemy.orm import Session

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
            "budget_usd": (t.get("budget") or {}).get("max_usd"), "simulated": t.get("simulated", l.provider_mode != "real")}


def _engine_logs(db: Session, p: Principal, days: int) -> list[AIRequestLog]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    return [l for l in db.scalars(scoped(AIRequestLog, p).where(AIRequestLog.created_at >= since, AIRequestLog.trace.is_not(None))
                                  .order_by(AIRequestLog.id.desc()).limit(2000))]


@router.get("/overview")
def overview(request: Request, days: int = Query(30, ge=1, le=365), p: Principal = Depends(require("ai.console")),
             db: Session = Depends(get_db)) -> dict:
    rows = [_row(l) for l in _engine_logs(db, p, days)]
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
    registry = getattr(getattr(request.app.state, "orchestrator", None), "registry", None)
    models = {}
    if registry is not None:
        for role, spec in registry.specs.items():
            models[role] = {"name": spec.display_name, "tier": spec.tier, "price_in_per_m": spec.price_in_per_m,
                            "price_out_per_m": spec.price_out_per_m}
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
        "models": models, "presets": PRESETS,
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
    budget = {"max_usd": body.max_usd} if body.max_usd else None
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
