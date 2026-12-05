"""Confidence engine: combine independent signals into one calibrated score.

The model's self-reported confidence is only one, low-weight signal. Missing signals
are left out of the weighted average (not counted as zero). A calibration map fitted
on held-out benchmark data can be loaded on top (Phase 9 / 12).
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

DEFAULT_WEIGHTS: dict[str, float] = {
    "verifier": 3.0,        # independent model verdict
    "check_pass": 3.0,      # deterministic checks: SQL/calculator agreement, code tests
    "evidence_support": 2.0,  # numbers/entities in the answer found in the evidence
    "retrieval_rel": 1.0,   # how relevant the retrieved chunks were
    "policy": 1.0,          # synthetic flag present when needed, refusal when needed
    "tier_prior": 1.0,      # prior from the model tier vs task complexity
    "self_report": 0.5,     # the model's own confidence (weak, often over-confident)
}


class ConfidenceResult(BaseModel):
    score: float = Field(ge=0, le=1)
    raw_score: float = Field(ge=0, le=1)
    signals: dict[str, float]
    weights_used: dict[str, float]
    calibrated: bool


class Calibrator:
    """Piecewise-linear map from raw to calibrated confidence (isotonic fit output)."""

    def __init__(self, xs: list[float], ys: list[float]) -> None:
        if len(xs) != len(ys) or len(xs) < 2:
            raise ValueError("calibrator needs matching xs/ys with at least two points")
        self.xs, self.ys = xs, ys

    @classmethod
    def load(cls, path: Path) -> "Calibrator | None":
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["xs"], data["ys"])

    def __call__(self, x: float) -> float:
        xs, ys = self.xs, self.ys
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]
        for i in range(1, len(xs)):
            if x <= xs[i]:
                t = (x - xs[i - 1]) / (xs[i] - xs[i - 1]) if xs[i] > xs[i - 1] else 0
                return ys[i - 1] + t * (ys[i] - ys[i - 1])
        return ys[-1]


class ConfidenceEngine:
    def __init__(self, weights: dict[str, float] | None = None, calibrator: Calibrator | None = None,
                 uncorroborated_cap: float = 0.80) -> None:
        self.weights = DEFAULT_WEIGHTS | (weights or {})
        self.uncorroborated_cap = uncorroborated_cap
        self.calibrator = calibrator

    def score(self, signals: dict[str, float | None]) -> ConfidenceResult:
        present = {k: max(0.0, min(1.0, float(v))) for k, v in signals.items() if v is not None and k in self.weights}
        if not present:
            return ConfidenceResult(score=0.0, raw_score=0.0, signals={}, weights_used={}, calibrated=False)
        used = {k: self.weights[k] for k in present}
        raw = sum(present[k] * used[k] for k in present) / sum(used.values())
        # a failed hard check or a failed independent verification caps confidence
        hard_fail = present.get("check_pass", 1.0) == 0.0 or present.get("verifier", 1.0) == 0.0
        if hard_fail:
            raw = min(raw, 0.45)
        # nothing independent backs the answer (only the model's own view and the tier prior):
        # never accept outright; at most the "validate" band
        corroborating = {"verifier", "check_pass", "evidence_support", "retrieval_rel"}
        if not corroborating & present.keys():
            raw = min(raw, self.uncorroborated_cap)
        final = self.calibrator(raw) if self.calibrator else raw
        if hard_fail:
            # the cap is a rule, not a score: calibration must not lift a failed check back into
            # the accept or verify band (isotonic plateaus did exactly that before this line)
            final = min(final, 0.45)
        return ConfidenceResult(
            score=round(max(0.0, min(1.0, final)), 4),
            raw_score=round(raw, 4),
            signals={k: round(v, 4) for k, v in present.items()},
            weights_used=used,
            calibrated=self.calibrator is not None,
        )


def tier_prior(tier: int, complexity: float) -> float:
    """Prior that a tier handles a task of this complexity (higher tier, harder task tolerated)."""
    capacity = {1: 0.35, 2: 0.65, 3: 0.95}.get(tier, 0.5)
    gap = complexity - capacity
    return max(0.05, min(0.95, 0.85 - 1.5 * max(0.0, gap)))
