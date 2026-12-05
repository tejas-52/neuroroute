"""Benchmark grading: typography and formatting must not decide whether an answer is correct."""
from __future__ import annotations

from app.evaluation.scoring import answer_correct
from app.tools.code_exec import extract_code


def test_non_breaking_hyphens_and_spaces_do_not_fail_a_correct_answer() -> None:
    item = {"expected_answer": "FY 2025-26 (synthetic)", "answer_type": "exact"}
    assert answer_correct(item, "Learning Analytics Dashboard began in fiscal year **FY 2025‑26**.")
    lst = {"expected_answer": "PROJ-011 Invoice Workflow Automation", "answer_type": "list"}
    assert answer_correct(lst, "The only linked project is **PROJ‑011** Invoice Workflow Automation.")


def test_number_words_count_as_numbers() -> None:
    item = {"expected_answer": "7", "answer_type": "numeric"}
    assert answer_correct(item, "There are seven continents.")
    assert not answer_correct(item, "There are six continents.")


def test_wrong_answers_still_fail() -> None:
    assert not answer_correct({"expected_answer": "FY 2025-26", "answer_type": "exact"}, "It began in FY 2024‑25.")
    assert not answer_correct({"expected_answer": "PROJ-011 Invoice Workflow Automation", "answer_type": "list"},
                              "The linked project is PROJ‑018 XR Museum Experience.")


def test_unfenced_code_is_extracted_and_prose_is_not() -> None:
    code = extract_code("Here you go:\ndef add(a, b):\n    return a + b")
    assert code and code.startswith("def add")
    assert extract_code("Use the def keyword to define a function.") is None
    fenced = extract_code("```python\ndef f():\n    return 1\n```")
    assert fenced == "def f():\n    return 1"
