"""Vision and audio routing, complexity-scaled budgets, reasoning effort and relational routing (mock mode)."""
from __future__ import annotations

import base64

from fastapi.testclient import TestClient

# a 1×1 transparent PNG
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="


def test_an_attached_image_is_read_by_the_vision_model_first(client: TestClient) -> None:
    r = client.post("/api/query", json={"query": "What does this chart show about revenue?",
                                        "attachments": [{"kind": "image", "mime": "image/png", "data": PNG, "name": "chart.png"}]})
    assert r.status_code == 200, r.text
    g = r.json()["graph"]
    vision = g["nodes"]["vision"]
    assert vision["status"] == "done" and vision["kind"] == "vision" and "vision model" in vision["reason"]
    model = next(n for n in g["nodes"].values() if n["kind"] == "model")
    assert "vision" in model["depends_on"]  # the answering model waits for the image description
    assert any(c["role"] == "vision" for c in r.json()["model_calls"])


def test_text_only_requests_record_why_vision_and_audio_were_skipped(client: TestClient) -> None:
    g = client.post("/api/query", json={"query": "What is 12 * 7?"}).json()["graph"]
    assert "vision" not in g["nodes"] and "transcribe" not in g["nodes"]
    assert "no image" in g["skipped"]["vision"] and "no speech" in g["skipped"]["transcribe"]


def test_audio_is_transcribed_before_classification(client: TestClient) -> None:
    clip = base64.b64encode(b"RIFF....WAVEfmt fake audio").decode()
    body = client.post("/api/query", json={"query": "", "attachments": [{"kind": "audio", "mime": "audio/wav", "data": clip}]}).json()
    t = body["graph"]["nodes"]["transcribe"]
    assert t["status"] == "done" and t["output"]["source"] == "server" and t["output"]["text"]
    assert body["graph"]["nodes"]["classify"]["depends_on"] == ["transcribe"]
    assert body["query"] == t["output"]["text"]  # what was said is what got routed


def test_voice_input_transcribed_on_the_device_is_recorded(client: TestClient) -> None:
    body = client.post("/api/query", json={"query": "How many leave days do employees get?", "input_modality": "voice"}).json()
    t = body["graph"]["nodes"]["transcribe"]
    assert t["output"]["source"] == "device" and "device" in t["reason"]


def test_budget_scales_with_complexity_unless_the_caller_sets_one(client: TestClient) -> None:
    easy = client.post("/api/query", json={"query": "What is 2 + 2?"}).json()
    hard = client.post("/api/query", json={"query": "Explain step by step why SpectoV's EBITDA margin changed between FY24 "
                                                    "and FY25, compare it with revenue growth and justify the trade-offs."}).json()
    b_easy, b_hard = easy["budget"]["max_usd"], hard["budget"]["max_usd"]
    assert b_easy < 0.02 < b_hard and easy["budget"]["allocation"].startswith("budget $")
    fixed = client.post("/api/query", json={"query": "What is 2 + 2?", "budget": {"max_usd": 0.05}}).json()
    assert fixed["budget"]["max_usd"] == 0.05 and fixed["budget"]["allocation"] is None


def test_record_linking_questions_go_to_the_advanced_model(client: TestClient) -> None:
    body = client.post("/api/query", json={"query": "Which SpectoV products are linked to project Atlas?"}).json()
    assert body["routing"]["selected_role"] == "t3"
    assert any("links records" in r for r in body["routing"]["reasons"])


def test_reasoning_effort_is_low_only_for_easy_questions_on_reasoning_models(client: TestClient) -> None:
    from app.core.classifier import InputClassifier
    from app.core.complexity import ComplexityEstimator
    from app.core.budget import BudgetLimits, BudgetTracker
    from app.core.planner import Planner, load_routing_config
    from app.config import get_settings

    s = get_settings()
    specs = s.model_specs()
    cfg = load_routing_config(s.nr_config_dir)
    p = Planner(specs, set(specs), cfg)
    q = "How many employees joined SpectoV in FY25 and what was the attrition?"
    cls = InputClassifier().classify(q)
    cx = ComplexityEstimator().estimate(q, cls)
    budget = BudgetTracker(BudgetLimits(max_usd=1, max_tokens=100_000, max_ms=60_000))
    for score, want in ((0.10, "low"), (0.45, "medium")):
        plan = p.plan(q, cls, cx.model_copy(update={"score": score}), budget)
        node = next(n for n in plan.graph.nodes.values() if n.kind.value == "model")
        if node.params["role"] == "t2":
            assert node.params["effort"] == want
        else:
            assert "effort" not in node.params  # only models that accept it get it
