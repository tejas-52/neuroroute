"""Learned routing policy: a small multinomial logistic regression over the same
explainable features the rule policy uses, trained on the benchmark's *train* split
(labels: the benchmark's complexity tier). Stored as plain JSON coefficients (no pickle),
so the model is inspectable and safe to load.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from app.core.classifier import Classification, TaskType
from app.core.complexity import ComplexityResult

TASKS = [t.value for t in TaskType]
DATA = ["none", "sql", "rag", "both"]


def feature_vector(cls: Classification, cx: ComplexityResult) -> tuple[list[str], list[float]]:
    names, vals = [], []
    for k, v in sorted(cx.features.items()):
        names.append(f"f_{k}")
        vals.append(float(v))
    names.append("complexity")
    vals.append(cx.score)
    for t in TASKS:
        names.append(f"task_{t}")
        vals.append(1.0 if cls.primary_task.value == t else 0.0)
    for d in DATA:
        names.append(f"data_{d}")
        vals.append(1.0 if cls.data_need == d else 0.0)
    names += ["calc", "code_exec", "risk"]
    vals += [float(cls.needs_calculator), float(cls.needs_code_exec), float(bool(cls.risk_flags))]
    return names, vals


class LearnedRouter:
    def __init__(self, classes: list[int], feature_names: list[str], coef: list[list[float]], intercept: list[float],
                 mean: list[float], scale: list[float], min_prob_for_lower_tier: float = 0.5, meta: dict | None = None) -> None:
        self.classes, self.feature_names = classes, feature_names
        self.coef, self.intercept, self.mean, self.scale = coef, intercept, mean, scale
        self.min_prob = min_prob_for_lower_tier
        self.meta = meta or {}

    @classmethod
    def load(cls, path: Path) -> "LearnedRouter | None":
        if not path.exists():
            return None
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(d["classes"], d["feature_names"], d["coef"], d["intercept"], d["mean"], d["scale"],
                   d.get("min_prob_for_lower_tier", 0.5), d.get("meta"))

    def save(self, path: Path) -> None:
        path.write_text(json.dumps({"classes": self.classes, "feature_names": self.feature_names, "coef": self.coef,
                                    "intercept": self.intercept, "mean": self.mean, "scale": self.scale,
                                    "min_prob_for_lower_tier": self.min_prob, "meta": self.meta}, indent=1), encoding="utf-8")

    def probabilities(self, cls: Classification, cx: ComplexityResult) -> dict[int, float]:
        names, x = feature_vector(cls, cx)
        if names != self.feature_names:
            raise ValueError("feature mismatch: retrain the router")
        z = [(xi - m) / (s or 1.0) for xi, m, s in zip(x, self.mean, self.scale)]
        logits = [b + sum(w * zi for w, zi in zip(row, z)) for row, b in zip(self.coef, self.intercept)]
        mx = max(logits)
        exps = [math.exp(v - mx) for v in logits]
        tot = sum(exps)
        return {c: e / tot for c, e in zip(self.classes, exps)}

    def predict_tier(self, cls: Classification, cx: ComplexityResult) -> tuple[int, dict[int, float]]:
        """Cheapest tier t such that P(needed tier <= t) >= min_prob (cost-aware, not plain argmax)."""
        p = self.probabilities(cls, cx)
        cum = 0.0
        for t in sorted(p):
            cum += p[t]
            if cum >= self.min_prob:
                return t, p
        return max(p), p
