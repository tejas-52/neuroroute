"""Health and (secret-free) configuration endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app import __version__
from app.api.deps import get_orchestrator, get_settings_dep
from app.config import Settings

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health(settings: Settings = Depends(get_settings_dep)) -> dict[str, Any]:
    provider_mode, problems = settings.provider_status()
    return {
        "status": "ok",
        "version": __version__,
        "requested_mode": settings.neuroroute_mode,
        "provider_mode": provider_mode,
        "fallback_reasons": problems,
    }


@router.get("/config")
def config(settings: Settings = Depends(get_settings_dep), orch: Any = Depends(get_orchestrator)) -> dict[str, Any]:
    """Configuration the dashboard can show. Never returns the API key itself."""
    provider_mode, problems = settings.provider_status()
    return {
        "provider_mode": provider_mode,
        "fallback_reasons": problems,
        "base_url": settings.nebius_base_url,
        "api_key_present": bool(settings.nebius_api_key and settings.nebius_api_key.get_secret_value()),
        "models": {
            role: spec.model_dump() | {"configured": spec.configured}
            for role, spec in settings.model_specs().items()
        },
        "embedding_model": settings.embedding_model(),
        "budget_defaults": {
            "max_usd": settings.nr_budget_usd_per_request,
            "max_tokens": settings.nr_budget_tokens_per_request,
            "max_ms": settings.nr_budget_ms_per_request,
        },
        "confidence_thresholds": {"high": getattr(orch, "conf_high", settings.nr_conf_high),
                                  "low": getattr(orch, "conf_low", settings.nr_conf_low),
                                  "source": getattr(orch, "threshold_source", "defaults")},
        "routing_policy": getattr(getattr(orch, "routing_cfg", {}), "get", lambda *_: "rules")("policy", "rules"),
        "calibrated": bool(getattr(getattr(orch, "confidence", None), "calibrator", None)),
        "max_escalations": settings.nr_max_escalations,
    }


@router.get("/headline")
def headline() -> dict[str, Any]:
    """The latest benchmark's headline only (aggregates, no questions, answers or traces), for the sign-in page.
    The full report stays behind the AI Intelligence permission."""
    import json

    from app.api.routes_benchmark import RESULTS, _run_dir
    try:
        s = json.loads((_run_dir(None, RESULTS) / "summary.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - no run yet, or unreadable: the page simply shows no numbers
        return {"available": False}
    m, c = s.get("meta", {}), s.get("comparison", {})
    return {"available": True, "meta": {"simulated": bool(m.get("simulated", True)), "n_items": m.get("n_items")},
            "comparison": {k: c.get(k) for k in ("cost_change_pct", "p50_latency_change_pct", "task_success_change_pts")}}


@router.get("/mission")
def mission() -> dict[str, Any]:
    """Mission Control: every question of the latest benchmark run, both pipelines, as recorded.
    Public like /headline: the questions are about a fictional company (synthetic benchmark data) and nothing
    here comes from the HR system. Saves come from scripts/capture_saves.py, only those that reproduced."""
    import json

    from app.api.routes_benchmark import RESULTS, _run_dir
    from app.config import PROJECT_ROOT
    from app.evaluation.runner import load_items
    try:
        run = _run_dir(None, RESULTS)
        rows = [json.loads(x) for x in (run / "rows.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        meta = json.loads((run / "summary.json").read_text(encoding="utf-8")).get("meta", {})
    except Exception:  # noqa: BLE001 - no run yet: the page says so
        return {"available": False}
    items = {i["id"]: i for i in load_items(PROJECT_ROOT)}
    fixed = {r["id"]: r for r in rows if r.get("variant", r["arch"]) == "fixed"}
    out = []
    for r in rows:
        if r.get("variant", r["arch"]) != "adaptive" or r["id"] not in fixed:
            continue
        f, it = fixed[r["id"]], items.get(r["id"], {})
        out.append({
            "id": r["id"], "q": it.get("question", r["id"]), "kind": r.get("benchmark_type"), "tier": r.get("tier"),
            "fixed": {"cost": f["cost_usd"], "ms": round(f["latency_ms"]), "ok": bool(f["correct"])},
            "nr": {"cost": r["cost_usd"], "ms": round(r["latency_ms"]), "ok": bool(r["correct"]),
                   "first": r.get("selected_role"), "final": r.get("final_role"), "esc": r.get("escalations", 0),
                   "first_ok": r.get("first_answer_correct"), "conf": r.get("confidence")},
        })
    def _is_save(n: dict[str, Any]) -> bool:  # the first model was wrong, a different, larger model got it right
        return n["first_ok"] is False and n["ok"] and bool(n["esc"]) and n["first"] != n["final"]
    recorded = {q["id"] for q in out if _is_save(q["nr"])}
    saves = []
    sp = run / "saves.jsonl"
    if sp.exists():  # older runs: steps captured afterwards by scripts/capture_saves.py
        saves = [s for s in (json.loads(x) for x in sp.read_text(encoding="utf-8").splitlines() if x.strip()) if s.get("reproduced") and s.get("id") in recorded]
    else:  # newer runs record the first answer and the check's decisions in the benchmark rows themselves
        by_id = {r["id"]: r for r in rows if r.get("variant", r["arch"]) == "adaptive"}
        for qid in sorted(recorded):
            r, it = by_id[qid], items.get(qid, {})
            if not r.get("first_answer"):
                continue
            saves.append({"id": qid, "question": it.get("question", qid), "expected": str(it.get("expected_answer") or ""),
                          "reproduced": True, "first_role": r.get("first_role") or r.get("selected_role"),
                          "first_answer": r.get("first_answer"), "decisions": r.get("decisions") or [],
                          "final_role": r.get("final_role"), "final_answer": r.get("answer"), "confidence": r.get("confidence"),
                          "cost_usd": r.get("cost_usd"), "latency_ms": r.get("latency_ms"), "rerun_at": run.name[:8],
                          "source": "recorded in the benchmark run"})
    return {"available": True, "run_id": run.name, "simulated": bool(meta.get("simulated", True)),
            "models": {k: str(v).split("/")[-1] for k, v in (meta.get("models") or {}).items()},
            "recorded_saves": len(recorded),
            "questions": out, "saves": saves}
