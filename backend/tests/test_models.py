import json
from pathlib import Path

import httpx
import pytest

from app.models.base import (
    ChatMessage,
    GenRequest,
    ModelRateLimited,
    ModelResponseError,
    ModelTimeout,
    clean_model_text,
)
from app.models.mock import MockProvider, load_profiles
from app.models.nebius import OpenAICompatibleProvider
from app.models.registry import ModelRegistry
from tests.conftest import make_settings

IDS = {"nr_model_t1": "m1", "nr_model_t2": "m2", "nr_model_t3": "m3", "nr_model_verifier": "mv"}


def req(text: str = "What is 2+2?", **md) -> GenRequest:
    return GenRequest(messages=[ChatMessage(role="user", content=text)], metadata=md)


def ok_body(content: str, usage: dict | None = None) -> dict:
    body = {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}
    if usage is not None:
        body["usage"] = usage
    return body


def provider(tmp_path: Path, handler, retries: int = 2) -> OpenAICompatibleProvider:
    spec = make_settings(tmp_path, **IDS).model_specs()["t2"]
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleProvider(spec, base_url="https://x.test/v1/", api_key="k",
                                    client=client, max_retries=retries, backoff_s=0)


# ---- helpers -------------------------------------------------------------------
def test_clean_model_text_strips_think_and_confidence() -> None:
    text, conf = clean_model_text("<think>hmm</think>The answer is 4.\nCONFIDENCE: 0.92")
    assert text == "The answer is 4." and conf == 0.92
    assert clean_model_text("plain") == ("plain", None)


# ---- OpenAI-compatible adapter ------------------------------------------------------
async def test_nebius_success_uses_reported_usage_and_cost(tmp_path: Path) -> None:
    seen = {}

    def handler(r: httpx.Request) -> httpx.Response:
        seen["auth"] = r.headers["authorization"]
        seen["body"] = json.loads(r.content)
        return httpx.Response(200, json=ok_body("4\nCONFIDENCE: 0.8", {"prompt_tokens": 1000, "completion_tokens": 500}))

    p = provider(tmp_path, handler)
    out = await p.generate(req())
    assert out.text == "4" and out.self_confidence == 0.8
    assert seen["auth"] == "Bearer k" and seen["body"]["model"] == "m2"
    assert out.input_tokens == 1000 and not out.usage_estimated
    assert abs(out.cost_usd - (1000 * 0.15 + 500 * 0.60) / 1e6) < 1e-12


async def test_nebius_missing_usage_is_estimated(tmp_path: Path) -> None:
    p = provider(tmp_path, lambda r: httpx.Response(200, json=ok_body("four")))
    out = await p.generate(req())
    assert out.usage_estimated and out.output_tokens >= 1


async def test_nebius_retries_rate_limit_then_succeeds(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(r: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] == 1 else httpx.Response(200, json=ok_body("ok"))

    assert (await provider(tmp_path, handler).generate(req())).text == "ok"
    assert calls["n"] == 2


async def test_nebius_gives_up_after_retries(tmp_path: Path) -> None:
    p = provider(tmp_path, lambda r: httpx.Response(429), retries=1)
    with pytest.raises(ModelRateLimited):
        await p.generate(req())


async def test_nebius_timeout(tmp_path: Path) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    with pytest.raises(ModelTimeout):
        await provider(tmp_path, handler, retries=0).generate(req())


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(400, json={"error": "bad model"}),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json=ok_body("")),
        httpx.Response(200, content=b"not json"),
    ],
)
async def test_nebius_invalid_responses(tmp_path: Path, response: httpx.Response) -> None:
    with pytest.raises(ModelResponseError):
        await provider(tmp_path, lambda r: response).generate(req())


# ---- mock simulator -----------------------------------------------------------------
def mocks(tmp_path: Path) -> dict[str, MockProvider]:
    s = make_settings(tmp_path)
    prof = load_profiles(s.nr_config_dir)
    return {role: MockProvider(spec, prof) for role, spec in s.model_specs().items()}


def test_mock_accuracy_falls_with_complexity_and_rises_with_tier(tmp_path: Path) -> None:
    m = mocks(tmp_path)
    for c in (0.1, 0.5, 0.9):
        assert m["t1"].p_correct(c) <= m["t2"].p_correct(c) <= m["t3"].p_correct(c)
    assert m["t1"].p_correct(0.1) > m["t1"].p_correct(0.9)


async def test_mock_is_deterministic_and_flags_simulation(tmp_path: Path) -> None:
    m = mocks(tmp_path)["t1"]
    a = await m.generate(req(draft_answer="Revenue was 1,850,000", complexity=0.3))
    b = await m.generate(req(draft_answer="Revenue was 1,850,000", complexity=0.3))
    assert a.text == b.text and a.latency_ms == b.latency_ms
    assert a.latency_simulated and a.usage_estimated and a.provider == "mock"


async def test_mock_error_rate_matches_profile_roughly(tmp_path: Path) -> None:
    m = mocks(tmp_path)["t1"]
    n, right = 400, 0
    for i in range(n):
        out = await m.generate(req(f"q{i}", draft_answer="Total is 42", complexity=0.9))
        right += out.text == "Total is 42"
    assert abs(right / n - m.p_correct(0.9)) < 0.08


async def test_mock_failure_injection(tmp_path: Path) -> None:
    m = mocks(tmp_path)["t2"]
    m.fail_queue.append(ModelTimeout("simulated"))
    with pytest.raises(ModelTimeout):
        await m.generate(req())
    assert (await m.generate(req())).text


async def test_mock_verifier_detects_wrong_candidate(tmp_path: Path) -> None:
    v = mocks(tmp_path)["verifier"]
    good = await v.generate(req("check", purpose="verify", candidate="42", draft_answer="42", complexity=0.1))
    bad = await v.generate(req("check", purpose="verify", candidate="17", draft_answer="42", complexity=0.1))
    assert good.text.startswith("VERDICT: PASS") and bad.text.startswith("VERDICT: FAIL")


# ---- registry -----------------------------------------------------------------------
async def test_registry_mock_mode_and_escalation_order(tmp_path: Path) -> None:
    reg = ModelRegistry(make_settings(tmp_path))
    assert reg.provider_mode == "mock" and reg.tier_roles() == ["t1", "t2", "t3"]
    assert reg.next_role("t1") == "t2" and reg.next_role("t3") is None
    assert reg.next_role("code") == "t3"  # tier-2 specialist escalates to tier 3
    await reg.aclose()


async def test_registry_real_mode_uses_openai_adapter(tmp_path: Path) -> None:
    s = make_settings(tmp_path, neuroroute_mode="real", nebius_api_key="k", **IDS)
    reg = ModelRegistry(s, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=ok_body("hi"))))
    assert reg.provider_mode == "real" and not reg.has("code")  # optional role left unset
    out = await reg.get("t1").generate(req())
    assert out.provider == "nebius" and out.model_id == "m1"
    await reg.aclose()
