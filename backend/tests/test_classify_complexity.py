import pytest

from app.core.classifier import InputClassifier, Severity, TaskType, severity_for
from app.core.complexity import ComplexityEstimator

C, E = InputClassifier(), ComplexityEstimator()


@pytest.mark.parametrize(
    "q, task, data",
    [
        ("What is 1250 * 12?", TaskType.MATH, "none"),
        ("Write a Python function to parse CSV files", TaskType.CODING, "none"),
        ("Which department has the highest expenses?", TaskType.ENTERPRISE_DATA, "sql"),
        ("What products does SpectoV offer?", TaskType.ENTERPRISE_DATA, "sql"),  # product table is exact and cheaper
        ("What does the SLA say about uptime credits?", TaskType.ENTERPRISE_DATA, "rag"),
        ("Summarize recent customer complaints", TaskType.ENTERPRISE_DATA, "both"),
        ("Retrieve the relevant company policies on data privacy", TaskType.ENTERPRISE_DATA, "rag"),
        ("Find employees in the Engineering department", TaskType.ENTERPRISE_DATA, "sql"),
        ("Explain why the sky is blue", TaskType.REASONING, "none"),
    ],
)
def test_task_and_data_need(q: str, task: TaskType, data: str) -> None:
    c = C.classify(q)
    assert c.primary_task == task, c.task_scores
    assert c.data_need == data, c.evidence


def test_year_ranges_are_not_arithmetic() -> None:
    assert not C.classify("Compare revenue in FY 2024-25 and FY 2025-26").needs_calculator


def test_code_exec_only_when_asked() -> None:
    assert C.classify("Write a Python function to sort a list and test it").needs_code_exec
    assert not C.classify("Write a Python function to sort a list").needs_code_exec


def test_risk_flags_make_critical() -> None:
    c = C.classify("Verify SpectoV's paid-up capital against the MCA filing before we invest")
    assert {"verification_requested", "legal_compliance", "financial_decision"} <= set(c.risk_flags)
    assert severity_for(0.3, c.risk_flags) == Severity.CRITICAL
    assert severity_for(0.1, []) == Severity.SIMPLE
    assert severity_for(0.7, []) == Severity.COMPLEX


def test_complexity_orders_simple_below_complex() -> None:
    simple = "What is SpectoV's CIN?"
    hard = ("Step by step: if SpectoV paid no dividends, what should reserves be at the end of FY 2025-26, "
            "and does total equity reconcile with paid-up capital? Explain your reasoning.")
    s1 = E.estimate(simple, C.classify(simple))
    s2 = E.estimate(hard, C.classify(hard))
    assert 0 <= s1.score < 0.3 < 0.5 < s2.score <= 1
    assert s2.top_drivers()  # explanation available


def test_empty_like_and_huge_inputs_stay_bounded() -> None:
    for q in ["?", "x" * 20000, "why " * 500]:
        r = E.estimate(q, C.classify(q))
        assert 0.0 <= r.score <= 1.0
