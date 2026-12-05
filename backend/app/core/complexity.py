"""Complexity estimator: an explainable weighted score in [0, 1].

Weights are hand-set to start (config/routing.yaml can override them) and are later
fitted against the benchmark's labelled complexity tiers. The output lists each
feature's contribution so a routing decision can always be explained.
"""
from __future__ import annotations

from pydantic import BaseModel

from app.core import text_features as tf
from app.core.classifier import Classification, TaskType

DEFAULT_WEIGHTS: dict[str, float] = {
    "length": 0.10,
    "reasoning": 0.20,
    "multi_hop": 0.22,
    "aggregation": 0.10,
    "temporal": 0.06,
    "domain": 0.08,
    "ambiguity": 0.06,
    "tools": 0.10,
    "task_base": 0.25,
    "relational": 0.15,
}
INTERCEPT = 0.04
TASK_BASE = {
    TaskType.FACTUAL: 0.0,
    TaskType.DOCUMENT: 0.1,
    TaskType.ENTERPRISE_DATA: 0.2,
    TaskType.SUMMARIZATION: 0.4,
    TaskType.MATH: 0.5,
    TaskType.REASONING: 0.7,
    TaskType.CODING: 0.8,
}


class ComplexityResult(BaseModel):
    score: float
    features: dict[str, float]
    contributions: dict[str, float]

    def top_drivers(self, n: int = 3) -> list[str]:
        ranked = sorted(self.contributions.items(), key=lambda kv: kv[1], reverse=True)
        return [f"{k} (+{v:.2f})" for k, v in ranked[:n] if v > 0.005]


class ComplexityEstimator:
    def __init__(self, weights: dict[str, float] | None = None, intercept: float = INTERCEPT) -> None:
        self.weights = DEFAULT_WEIGHTS | (weights or {})
        self.intercept = intercept

    def features(self, query: str, cls: Classification) -> dict[str, float]:
        n_words = len(tf.words(query))
        n_questions = query.count("?")
        return {
            "length": min(1.0, n_words / 60),
            "reasoning": min(1.0, len(tf.count_hits(query, tf.REASONING)) / 2),
            "multi_hop": min(1.0, (len(tf.count_hits(query, tf.MULTI_HOP)) + max(0, n_questions - 1)) / 2),
            "aggregation": min(1.0, len(tf.count_hits(query, tf.SQL_CUES)) / 3),
            "temporal": min(1.0, len(tf.count_hits(query, tf.TEMPORAL)) / 3),
            "domain": min(1.0, len(tf.count_hits(query, tf.DOMAIN)) / 2),
            "ambiguity": min(1.0, len(tf.count_hits(query, tf.AMBIGUOUS)) / 2 + (0.5 if n_words < 3 else 0.0)),
            "tools": min(
                1.0,
                0.5 * cls.needs_calculator + 0.7 * cls.needs_code_exec + 0.4 * (cls.data_need == "both")
                + 0.3 * cls.needs_web,
            ),
            "task_base": TASK_BASE[cls.primary_task],
            # joins records or reasons over dates/fiscal years: short to read, hard to answer from evidence
            "relational": min(1.0, float(len(tf.count_hits(query, tf.RELATIONAL)))),
        }

    def estimate(self, query: str, cls: Classification) -> ComplexityResult:
        feats = self.features(query, cls)
        contrib = {k: self.weights.get(k, 0.0) * v for k, v in feats.items()}
        score = max(0.0, min(1.0, self.intercept + sum(contrib.values())))
        return ComplexityResult(
            score=round(score, 4),
            features={k: round(v, 3) for k, v in feats.items()},
            contributions={k: round(v, 4) for k, v in contrib.items()},
        )
