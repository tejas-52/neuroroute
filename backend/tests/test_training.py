"""Phase 9: entity lookup, runtime SQL->RAG fallback, learned router, calibration, threshold precedence."""
import random
import shutil
from pathlib import Path

import pytest
import yaml

from app.core.classifier import InputClassifier
from app.core.confidence import Calibrator
from app.core.enterprise_services import EnterpriseDataServices
from app.core.learned_router import LearnedRouter
from app.core.orchestrator import NeuroRouteOrchestrator, resolve_thresholds
from app.core.planner import TUNED_DIR, load_routing_config
from app.evaluation.runner import load_items, split_of
from app.evaluation.train import fit_calibration, train_router
from app.schemas.graph import NodeKind, NodeStatus
from app.schemas.query import QueryRequest
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- entity lookup
@pytest.mark.parametrize("question, must_contain, context_only", [
    ("Which category does VentureXR fall under?", "category=Education", True),
    ("For SNH'26, what is the prize pool?", "PROJ-005", True),
    ("What was the 'New hires' figure in FY 2025-26?", "EMP-FY26-NEW_HIRES", False),
    ("What was the community training hours figure in 2025-26?", "ESG-FY26-COMMUNITY_TRAINING_HOURS", False),
])
def test_entity_lookup(shared_data: EnterpriseDataServices, question: str, must_contain: str, context_only: bool) -> None:
    res = shared_data.sql_tool.run_template(question)
    assert res.ok and res.template == "entity_lookup"
    assert must_contain in res.answer_text
    assert res.context_only is context_only
    assert all(rid in res.data_statuses for rid in res.record_ids)


def test_entity_lookup_ignores_general_questions(shared_data: EnterpriseDataServices) -> None:
    for q in ["What is the capital of Japan?", "Write a Python function that reverses a string."]:
        assert not shared_data.sql_tool.run_template(q).ok


def test_gazetteer_makes_named_entities_enterprise(shared_data: EnterpriseDataServices) -> None:
    plain = InputClassifier().classify("What lifecycle stage is Data Insights Workbench at?")
    named = InputClassifier(shared_data.entity_names()).classify("What lifecycle stage is Data Insights Workbench at?")
    assert not plain.is_enterprise and plain.data_need == "none"
    assert named.is_enterprise and named.data_need in ("sql", "both")
    assert "entity" in named.evidence
    general = InputClassifier(shared_data.entity_names()).classify("What is the capital of Japan?")
    assert not general.is_enterprise


async def test_sql_miss_inserts_retrieval_at_runtime(tmp_path: Path, shared_data: EnterpriseDataServices) -> None:
    orch = NeuroRouteOrchestrator(make_settings(tmp_path), data=shared_data)
    orch.planner.cfg = {**orch.planner.cfg, "retrieve_with_sql": False}  # the runtime fallback, not the planned search
    # SQL cue ("total") but no template or named entity -> SQL fails -> retrieval added while running
    resp = await orch.run(QueryRequest(query="What is the total number of drones SpectoV shipped?"))
    nodes = resp.graph.nodes.values()
    sql = [n for n in nodes if n.kind == NodeKind.SQL]
    fallback = [n for n in nodes if n.kind == NodeKind.RETRIEVE and n.inserted_at_runtime]
    assert sql and sql[0].status == NodeStatus.SKIPPED
    assert fallback and fallback[0].status == NodeStatus.DONE
    assert "falling back" in fallback[0].reason
    assert resp.citations


# ---------------------------------------------------------------- learned router
def _toy_items() -> list[dict]:
    qs = [("What is 12 + 7?", 1), ("What is the capital of France?", 1), ("How many bits are in a byte?", 1),
          ("Summarize this note about a library opening hours change.", 2),
          ("Compare FY 2024-25 and FY 2025-26 revenue growth for SpectoV and explain the drivers.", 3),
          ("Step by step, reconcile project revenue with total revenue across both years and explain the gap.", 3),
          ("What is the headcount by department?", 2), ("Explain the pattern and give the next number: 2, 6, 12, 20", 2)]
    return [{"question": q, "complexity_tier": t} for q, t in qs * 3]


def test_learned_router_round_trip(tmp_path: Path) -> None:
    router, info = train_router(_toy_items())
    assert info["train_n"] == 24 and 0 <= info["train_accuracy"] <= 1
    path = tmp_path / "router.json"
    router.save(path)
    loaded = LearnedRouter.load(path)
    clf = InputClassifier()
    from app.core.complexity import ComplexityEstimator
    c = clf.classify("What is 12 + 7?")
    cx = ComplexityEstimator().estimate("What is 12 + 7?", c)
    probs = loaded.probabilities(c, cx)
    assert abs(sum(probs.values()) - 1) < 1e-6
    assert loaded.predict_tier(c, cx)[0] in (1, 2, 3)
    assert LearnedRouter.load(tmp_path / "missing.json") is None


# ---------------------------------------------------------------- calibration
def test_fit_calibration_is_monotone_and_maps_to_accuracy() -> None:
    rng = random.Random(0)
    rows = []
    for _ in range(2000):
        raw = rng.random()
        rows.append({"raw_confidence": raw, "correct": rng.random() < raw ** 2})  # over-confident raw score
    cal = fit_calibration(rows)
    assert cal["n"] == 2000 and len(cal["xs"]) == len(cal["ys"]) == 41
    assert all(b > a for a, b in zip(cal["ys"], cal["ys"][1:]))  # strictly increasing: no flat steps that erase the ranking
    c = Calibrator(cal["xs"], cal["ys"])
    assert abs(c(0.5) - 0.25) < 0.08 and abs(c(0.9) - 0.81) < 0.08
    assert c(-1) == cal["ys"][0] and c(2) == cal["ys"][-1]


def test_calibrator_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        Calibrator([0.0], [0.0])


# ---------------------------------------------------------------- thresholds and tuned config
def test_threshold_precedence(tmp_path: Path) -> None:
    tuned = {"confidence_thresholds": {"high": 0.8, "low": 0.5}}
    assert resolve_thresholds(make_settings(tmp_path), {})[2] == "defaults"
    high, low, src = resolve_thresholds(make_settings(tmp_path), tuned)
    assert (high, low, src) == (0.8, 0.5, "tuned on validation split")
    high, low, src = resolve_thresholds(make_settings(tmp_path, nr_conf_high=0.9), tuned)
    assert (high, low, src) == (0.9, 0.5, "environment")


def test_tuned_config_overlays_routing_yaml(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    shutil.copytree(ROOT / "config", cfg_dir, ignore=shutil.ignore_patterns(TUNED_DIR))
    (cfg_dir / TUNED_DIR / "mock").mkdir(parents=True)
    (cfg_dir / TUNED_DIR / "mock" / "routing_tuned.yaml").write_text(yaml.safe_dump(
        {"policy": "rules", "confidence_thresholds": {"high": 0.75, "low": 0.45}, "trained": {"provider_mode": "mock"}}))
    assert load_routing_config(cfg_dir)["confidence_thresholds"]["high"] == 0.75
    assert "confidence_thresholds" not in load_routing_config(cfg_dir, use_tuned=False)
    orch = NeuroRouteOrchestrator(make_settings(tmp_path, nr_config_dir=cfg_dir, nr_use_tuned=True))
    assert (orch.conf_high, orch.conf_low) == (0.75, 0.45)
    orch = NeuroRouteOrchestrator(make_settings(tmp_path, nr_config_dir=cfg_dir, nr_use_tuned=True),
                                  overrides={"confidence_thresholds": {"high": 0.9, "low": 0.6}, "calibration": False})
    assert (orch.conf_high, orch.conf_low) == (0.9, 0.6) and orch.confidence.calibrator is None


def test_splits_are_stable_and_disjoint() -> None:
    items = load_items(ROOT)
    assert all(split_of(i["id"]) == i["split"] for i in items)
    counts = {s: sum(i["split"] == s for i in items) for s in ("train", "val", "test")}
    assert sum(counts.values()) == len(items)
    assert 0.5 < counts["train"] / len(items) < 0.7 and counts["test"] > 150


def test_mock_tuning_never_applies_to_real_models(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    shutil.copytree(ROOT / "config", cfg_dir, ignore=shutil.ignore_patterns(TUNED_DIR))
    (cfg_dir / TUNED_DIR / "mock").mkdir(parents=True)
    (cfg_dir / TUNED_DIR / "mock" / "routing_tuned.yaml").write_text(yaml.safe_dump(
        {"confidence_thresholds": {"high": 0.75, "low": 0.45}, "trained": {"provider_mode": "mock"}}))
    (cfg_dir / TUNED_DIR / "mock" / "calibration.json").write_text('{"xs": [0, 1], "ys": [0.5, 0.5]}')
    assert "confidence_thresholds" not in load_routing_config(cfg_dir, provider_mode="real")
    # a file in the wrong folder is still refused by its own provider_mode stamp
    (cfg_dir / TUNED_DIR / "real").mkdir()
    (cfg_dir / TUNED_DIR / "real" / "routing_tuned.yaml").write_text(yaml.safe_dump(
        {"confidence_thresholds": {"high": 0.75, "low": 0.45}, "trained": {"provider_mode": "mock"}}))
    assert "confidence_thresholds" not in load_routing_config(cfg_dir, provider_mode="real")
