"""Phase 9: learn the router, calibrate confidence and tune thresholds, without touching the test split.

1. Router: multinomial logistic regression on the *train* split (label = benchmark complexity tier).
2. Calibration: run NeuroRoute on *train*, fit isotonic regression of correctness on raw confidence.
3. Thresholds: sweep (high, low) on *val*; keep the pair with the best task success per unit cost.
Outputs go to config/tuned/<provider mode>/: router_model.json, calibration.json, routing_tuned.yaml (policy +
thresholds) and training_report.json; the hand-set config/routing.yaml is never rewritten. The test split stays untouched for the final report.
"""
from __future__ import annotations

import json
from typing import Any

import numpy as np
import yaml

from app.config import Settings
from app.core.classifier import InputClassifier, severity_for
from app.core.complexity import ComplexityEstimator
from app.core.learned_router import LearnedRouter, feature_vector
from app.core.orchestrator import NeuroRouteOrchestrator
from app.core.planner import tuned_dir as tuned_dir_for
from app.evaluation.runner import run_benchmark, summarise


def train_router(items: list[dict[str, Any]], min_prob: float = 0.5,
                 entities: dict[str, str] | None = None) -> tuple[LearnedRouter, dict[str, Any]]:
    from sklearn.linear_model import LogisticRegression

    clf, est = InputClassifier(entities), ComplexityEstimator()
    X, y, names = [], [], None
    for it in items:
        c = clf.classify(it["question"])
        cx = est.estimate(it["question"], c)
        c.severity = severity_for(cx.score, c.risk_flags)
        names, v = feature_vector(c, cx)
        X.append(v)
        y.append(min(3, int(it["complexity_tier"])))
    Xa = np.asarray(X)
    mean, scale = Xa.mean(axis=0), Xa.std(axis=0)
    scale[scale == 0] = 1.0
    model = LogisticRegression(max_iter=2000, C=0.5, class_weight="balanced")
    model.fit((Xa - mean) / scale, y)
    acc = float((model.predict((Xa - mean) / scale) == np.asarray(y)).mean())
    router = LearnedRouter([int(c) for c in model.classes_], names, model.coef_.tolist(), model.intercept_.tolist(),
                           mean.tolist(), scale.tolist(), min_prob, meta={"train_n": len(y), "train_accuracy": acc})
    return router, {"train_n": len(y), "train_accuracy": acc}


def fit_calibration(rows: list[dict[str, Any]], knots: int = 41) -> dict[str, Any]:
    """Platt scaling (a logistic fit of correctness on raw confidence), stored as a piecewise-linear map.

    Isotonic regression was used before; its flat steps mapped every raw score between ~0.6 and ~0.95
    to the same value, so the router could no longer tell a weak answer from a strong one (all landed
    above the accept line). A logistic curve is strictly increasing: it calibrates and keeps the ranking.
    """
    from sklearn.linear_model import LogisticRegression

    pts = [(r["raw_confidence"], float(r["correct"])) for r in rows if r.get("raw_confidence") is not None]
    x = np.asarray([p[0] for p in pts]).reshape(-1, 1)
    y = np.asarray([p[1] for p in pts])
    if len(set(y.tolist())) < 2:  # degenerate split: identity map
        xs = np.linspace(0, 1, knots)
        return {"xs": xs.round(4).tolist(), "ys": xs.round(4).tolist(), "n": len(pts), "method": "identity (one class only)"}
    lr = LogisticRegression(C=100.0).fit(x, y)
    xs = np.linspace(0, 1, knots)
    if lr.coef_[0][0] <= 0.05:
        # raw confidence does not predict correctness on this data: a calibration map would flatten or
        # invert the ranking. Keep the raw score and say so, rather than ship a misleading map.
        return {"xs": xs.round(4).tolist(), "ys": xs.round(4).tolist(), "n": len(pts), "a": float(lr.coef_[0][0]),
                "method": "identity: raw confidence was not predictive of correctness on the train split (logistic slope <= 0.05)"}
    ys = lr.predict_proba(xs.reshape(-1, 1))[:, 1]
    return {"xs": [round(float(v), 4) for v in xs], "ys": [round(float(v), 5) for v in ys], "n": len(pts),
            "a": float(lr.coef_[0][0]), "b": float(lr.intercept_[0]),
            "method": "Platt scaling: logistic regression of answer correctness on raw confidence (train split)"}


def objective(summary: dict[str, Any], fixed_cost: float, cost_weight: float = 0.05) -> float:
    """Task success, lightly penalised by cost relative to the fixed pipeline."""
    return summary["task_success_rate"] - cost_weight * summary["avg_cost_usd"] / fixed_cost


async def run_training(settings: Settings, items: list[dict[str, Any]], data: Any, registry: Any = None,
                       sweep: bool = True, log=print) -> dict[str, Any]:
    tuned_dir = tuned_dir_for(settings.nr_config_dir, settings.provider_status()[0])
    tuned_dir.mkdir(parents=True, exist_ok=True)
    train = [i for i in items if i["split"] == "train"]
    val = [i for i in items if i["split"] == "val"]
    report: dict[str, Any] = {"train_n": len(train), "val_n": len(val), "provider_mode": settings.provider_status()[0]}
    # start from the hand-set config: stale tuned values must not leak into this run
    for name in ("routing_tuned.yaml", "calibration.json"):
        (tuned_dir / name).unlink(missing_ok=True)
    s = settings.model_copy(update={"nr_use_tuned": True})

    async def evaluate(subset: list[dict[str, Any]], archs: tuple[str, ...] = ("adaptive",),
                       **overrides: Any) -> dict[str, dict[str, Any]]:
        orch = NeuroRouteOrchestrator(s, registry=registry, data=data, overrides=overrides)
        rows = await run_benchmark(orch, subset, archs=archs, progress=False)
        return {a: summarise([r for r in rows if r["arch"] == a]) | {"_rows": [r for r in rows if r["arch"] == a]}
                for a in archs}

    # 1. router (train split)
    names = getattr(data, "entity_names", None)
    router, info = train_router(train, entities=names() if names else None)
    router.save(tuned_dir / "router_model.json")
    report["router"] = info
    log(f"router trained on {info['train_n']} questions (train accuracy {info['train_accuracy']:.2f})")

    # rules vs learned on val, uncalibrated, default thresholds
    rules = await evaluate(val, archs=("adaptive", "fixed"), policy="rules", calibration=False)
    learned = (await evaluate(val, policy="learned", calibration=False))["adaptive"]
    fixed_cost = rules["fixed"]["avg_cost_usd"]
    pick = "learned" if objective(learned, fixed_cost) >= objective(rules["adaptive"], fixed_cost) else "rules"
    keys = ("accuracy", "task_success_rate", "avg_cost_usd", "routing_accuracy", "under_provisioned_rate",
            "over_provisioned_rate", "escalation_rate")
    report["policy_comparison_val"] = {k: {m: v[m] for m in keys} | {"objective": objective(v, fixed_cost)}
                                       for k, v in (("rules", rules["adaptive"]), ("learned", learned), ("fixed", rules["fixed"]))}
    report["policy"] = pick
    log(f"policy on val: rules objective {objective(rules['adaptive'], fixed_cost):.3f}, "
        f"learned {objective(learned, fixed_cost):.3f} -> {pick}")

    # 2. calibration (train split)
    train_eval = (await evaluate(train, policy=pick, calibration=False))["adaptive"]
    cal = fit_calibration(train_eval["_rows"])
    (tuned_dir / "calibration.json").write_text(json.dumps(cal, indent=1), encoding="utf-8")
    report["calibration"] = {"n": cal["n"], "ece_raw_train": train_eval["ece"]}
    log(f"calibration fitted on {cal['n']} answers (raw ECE on train {train_eval['ece']:.3f})")

    # 3. thresholds (val split, calibrated)
    best = {"high": settings.nr_conf_high, "low": settings.nr_conf_low}
    if sweep:
        grid = []
        for high in (0.75, 0.8, 0.85, 0.9):
            for low in (0.45, 0.55, 0.65):
                r = (await evaluate(val, policy=pick, confidence_thresholds={"high": high, "low": low}))["adaptive"]
                grid.append({"high": high, "low": low, "objective": objective(r, fixed_cost),
                             **{m: r[m] for m in ("task_success_rate", "accuracy", "avg_cost_usd", "ece", "escalation_rate")}})
        best_row = max(grid, key=lambda g: g["objective"])
        best = {"high": best_row["high"], "low": best_row["low"]}
        report["threshold_sweep_val"] = grid
        log(f"thresholds chosen on val: high {best['high']}, low {best['low']}")
    final_val = (await evaluate(val, policy=pick, confidence_thresholds=best))["adaptive"]
    report["calibration"]["ece_calibrated_val"] = final_val["ece"]
    report["final_val"] = {m: final_val[m] for m in keys + ("ece",)}
    report["thresholds"] = best

    tuned = {"policy": pick,
             "confidence_thresholds": best | {"source": "tuned on the validation split"},
             "trained": {"provider_mode": report["provider_mode"], "train_n": len(train), "val_n": len(val),
                         "note": "SIMULATED (mock models)" if report["provider_mode"] == "mock" else "real models"}}
    (tuned_dir / "routing_tuned.yaml").write_text(
        "# Written by scripts/train_and_calibrate.py. Overrides config/routing.yaml; delete to go back to hand-set rules.\n"
        + yaml.safe_dump(tuned, sort_keys=False), encoding="utf-8")
    (tuned_dir / "training_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report
