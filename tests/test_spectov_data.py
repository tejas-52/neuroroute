"""Consistency tests for the SpectoV dataset. Run: python3 -m pytest tests/"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "data", "spectov", "scripts"))

import derive  # noqa: E402


def test_dataset_consistency():
    assert len(derive.validate()) >= 9


def test_benchmark_labels():
    path = os.path.join(ROOT, "benchmark", "spectov_benchmark.jsonl")
    qs = [json.loads(line) for line in open(path, encoding="utf-8")]
    assert len(qs) == 1140
    assert len({q["id"] for q in qs}) == len(qs)
    for q in qs:
        if q["trust_label"] == "MOCK_SYNTHETIC":
            assert q["must_flag_synthetic"]
            ans = q["expected_answer"].lower()
            assert any(w in ans for w in ("synthetic", "fictional", "illustrative")), q["id"]
        if q["trust_label"] == "NOT_APPLICABLE":
            assert not q["answerable"]
