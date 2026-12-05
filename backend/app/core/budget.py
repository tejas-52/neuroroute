"""Budget manager: tokens, wall time and money for one request.

A fraction of the budget is reserved for composing the final answer, so the system
never spends everything on intermediate steps and ends with nothing to say.
"""
from __future__ import annotations

import time

from pydantic import BaseModel


class BudgetLimits(BaseModel):
    max_usd: float
    max_tokens: int
    max_ms: int
    reserve_fraction: float = 0.15


class BudgetTracker:
    def __init__(self, limits: BudgetLimits, allocation_note: str | None = None) -> None:
        self.limits = limits
        self.spent_usd = 0.0
        self.spent_tokens = 0
        self.model_ms = 0.0  # model time charged so far (simulated models report time they never sleep)
        self._t0 = time.perf_counter()
        self.exhausted_reason: str | None = None
        self.allocation_note = allocation_note  # how this request's budget was sized, shown in the route reasons

    # ---- accounting ----------------------------------------------------
    def charge(self, usd: float, tokens: int, ms: float = 0.0) -> None:
        self.spent_usd += usd
        self.spent_tokens += tokens
        self.model_ms += ms

    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._t0) * 1000

    def remaining(self) -> dict[str, float]:
        return {
            "usd": self.limits.max_usd - self.spent_usd,
            "tokens": self.limits.max_tokens - self.spent_tokens,
            # wall time, or the model time charged when that is larger (simulated models don't sleep)
            "ms": self.limits.max_ms - max(self.elapsed_ms(), self.model_ms),
        }

    # ---- decisions -----------------------------------------------------
    def can_afford(self, est_usd: float, est_tokens: int, *, est_ms: float = 0.0,
                   use_reserve: bool = False) -> tuple[bool, str]:
        """Would a step costing this (money, tokens and, when given, expected time) still leave the final-answer
        reserve intact?"""
        keep = 0.0 if use_reserve else self.limits.reserve_fraction
        rem = self.remaining()
        if rem["ms"] <= (self.limits.max_ms * keep):
            return False, f"time budget: {self.limits.max_ms - rem['ms']:.0f} of {self.limits.max_ms} ms used"
        if est_ms and est_ms > rem["ms"] - self.limits.max_ms * keep:
            return False, f"time budget: needs ~{est_ms:.0f} ms, {max(rem['ms'], 0):.0f} ms left (reserve {keep:.0%})"
        if est_usd > rem["usd"] - self.limits.max_usd * keep:
            return False, f"cost budget: needs ~${est_usd:.5f}, ${max(rem['usd'], 0):.5f} left (reserve {keep:.0%})"
        if est_tokens > rem["tokens"] - self.limits.max_tokens * keep:
            return False, f"token budget: needs ~{est_tokens}, {max(int(rem['tokens']), 0)} left"
        return True, "within budget"

    def mark_exhausted(self, reason: str) -> None:
        self.exhausted_reason = self.exhausted_reason or reason

    def snapshot(self) -> dict[str, float | int | str | None]:
        return {
            "max_usd": self.limits.max_usd,
            "spent_usd": round(self.spent_usd, 6),
            "max_tokens": self.limits.max_tokens,
            "spent_tokens": self.spent_tokens,
            "max_ms": self.limits.max_ms,
            "elapsed_ms": round(self.elapsed_ms(), 1),
            "model_ms": round(self.model_ms, 1),
            "exhausted_reason": self.exhausted_reason,
            "allocation": self.allocation_note,
        }
