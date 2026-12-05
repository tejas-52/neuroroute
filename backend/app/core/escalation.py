"""Escalation engine: accept, verify, escalate or stop, with hard loop limits."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.core.budget import BudgetTracker

Action = Literal["accept", "verify", "escalate", "stop"]


class EscalationDecision(BaseModel):
    action: Action
    reason: str
    next_role: str | None = None


class EscalationEngine:
    def __init__(self, conf_high: float, conf_low: float, max_escalations: int) -> None:
        if conf_low > conf_high:
            raise ValueError("conf_low must not exceed conf_high")
        self.high, self.low, self.max_escalations = conf_high, conf_low, max_escalations

    def decide(
        self,
        *,
        confidence: float,
        current_role: str,
        next_role: str | None,
        escalations_done: int,
        used_roles: set[str],
        verified: bool,
        verifier_available: bool,
        budget: BudgetTracker,
        est_next_usd: float,
        est_next_tokens: int,
        est_verify_usd: float,
        est_verify_tokens: int,
        est_next_ms: float = 0.0,
        est_verify_ms: float = 0.0,
    ) -> EscalationDecision:
        if confidence >= self.high:
            return EscalationDecision(action="accept", reason=f"confidence {confidence:.2f} ≥ {self.high:.2f}")

        can_escalate = (
            next_role is not None
            and next_role not in used_roles
            and escalations_done < self.max_escalations
        )
        if confidence < self.low:
            if not can_escalate:
                why = (
                    "already at the most capable tier" if next_role is None
                    else f"escalation limit reached ({self.max_escalations})"
                    if escalations_done >= self.max_escalations else f"{next_role} already used"
                )
                return EscalationDecision(action="stop", reason=f"confidence {confidence:.2f} < {self.low:.2f}, but {why}")
            ok, why = budget.can_afford(est_next_usd, est_next_tokens, est_ms=est_next_ms)
            if not ok:
                budget.mark_exhausted(why)
                return EscalationDecision(action="stop", reason=f"would escalate to {next_role}, but {why}")
            return EscalationDecision(
                action="escalate", next_role=next_role,
                reason=f"confidence {confidence:.2f} < {self.low:.2f}: escalate {current_role} → {next_role}",
            )

        # middle band: validate once if useful and affordable
        if not verified and verifier_available:
            ok, why = budget.can_afford(est_verify_usd, est_verify_tokens, est_ms=est_verify_ms)
            if ok:
                return EscalationDecision(
                    action="verify",
                    reason=f"confidence {confidence:.2f} in [{self.low:.2f}, {self.high:.2f}): add independent verification",
                )
            return EscalationDecision(action="accept", reason=f"moderate confidence {confidence:.2f}; verification skipped ({why})")
        return EscalationDecision(action="accept", reason=f"moderate confidence {confidence:.2f}; already verified")
