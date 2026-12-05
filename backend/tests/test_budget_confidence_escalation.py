import time

import pytest

from app.core.budget import BudgetLimits, BudgetTracker
from app.core.confidence import Calibrator, ConfidenceEngine, tier_prior
from app.core.escalation import EscalationEngine


def tracker(usd: float = 0.01, tokens: int = 10_000, ms: int = 60_000) -> BudgetTracker:
    return BudgetTracker(BudgetLimits(max_usd=usd, max_tokens=tokens, max_ms=ms, reserve_fraction=0.2))


def test_budget_keeps_final_reserve() -> None:
    b = tracker(usd=0.01)
    assert b.can_afford(0.007, 100)[0]
    assert not b.can_afford(0.0085, 100)[0]          # would eat into the 20% reserve
    assert b.can_afford(0.0085, 100, use_reserve=True)[0]
    b.charge(0.009, 500)
    ok, why = b.can_afford(0.001, 10)
    assert not ok and "cost budget" in why


def test_budget_tokens_and_time() -> None:
    assert not tracker(tokens=1000).can_afford(0.0, 900)[0]
    b = tracker(ms=1)
    time.sleep(0.01)
    ok, why = b.can_afford(0.0, 1)
    assert not ok and "time budget" in why


def test_confidence_weighting_and_masking() -> None:
    e = ConfidenceEngine()
    strong = e.score({"verifier": 1, "check_pass": 1, "evidence_support": 1, "self_report": 0.5})
    assert strong.score > 0.9
    assert "retrieval_rel" not in strong.signals  # missing signals are masked, not zero
    failed_check = e.score({"check_pass": 0, "evidence_support": 1, "self_report": 1, "verifier": 1})
    assert failed_check.score <= 0.45
    only_self = e.score({"self_report": 0.99, "tier_prior": 0.95})
    assert only_self.score <= 0.80  # uncorroborated answers are never accepted outright
    assert e.score({}).score == 0.0


def test_self_report_alone_cannot_dominate() -> None:
    e = ConfidenceEngine()
    lo = e.score({"self_report": 1.0, "evidence_support": 0.0, "verifier": 0.0})
    assert lo.score < 0.6


def test_calibrator_interpolates_and_clamps() -> None:
    c = Calibrator([0.0, 0.5, 1.0], [0.1, 0.4, 0.9])
    assert c(-1) == 0.1 and c(2) == 0.9 and abs(c(0.75) - 0.65) < 1e-9
    with pytest.raises(ValueError):
        Calibrator([0.1], [0.2])
    assert ConfidenceEngine(calibrator=c).score({"verifier": 1.0}).calibrated


def test_tier_prior() -> None:
    assert tier_prior(1, 0.9) < tier_prior(3, 0.9)
    assert tier_prior(1, 0.1) == tier_prior(3, 0.1)


def decide(conf: float, **kw):
    e = EscalationEngine(0.85, 0.60, max_escalations=2)
    args = dict(confidence=conf, current_role="t1", next_role="t2", escalations_done=0, used_roles={"t1"},
                verified=False, verifier_available=True, budget=tracker(), est_next_usd=0.0001,
                est_next_tokens=100, est_verify_usd=0.0001, est_verify_tokens=100)
    return e.decide(**(args | kw))


def test_escalation_bands() -> None:
    assert decide(0.9).action == "accept"
    assert decide(0.7).action == "verify"
    assert decide(0.7, verified=True).action == "accept"
    d = decide(0.3)
    assert d.action == "escalate" and d.next_role == "t2"


def test_escalation_limits_prevent_loops() -> None:
    assert decide(0.3, next_role=None).action == "stop"
    assert decide(0.3, escalations_done=2).action == "stop"
    assert decide(0.3, used_roles={"t1", "t2"}).action == "stop"


def test_escalation_respects_budget() -> None:
    d = decide(0.3, budget=tracker(usd=0.001), est_next_usd=0.01)
    assert d.action == "stop" and "budget" in d.reason


def test_thresholds_validated() -> None:
    with pytest.raises(ValueError):
        EscalationEngine(0.5, 0.6, 1)


def test_time_estimates_count_against_the_time_budget():
    b = tracker(ms=1000)
    assert b.can_afford(0.0, 1, est_ms=700)[0]
    ok, why = b.can_afford(0.0, 1, est_ms=900)          # 900 ms > 1000 ms minus the reserve
    assert not ok and why.startswith("time budget")
    b.charge(0.0, 0, ms=600)                             # simulated model time counts as time used
    assert b.remaining()["ms"] <= 400 and not b.can_afford(0.0, 1, est_ms=300)[0]
