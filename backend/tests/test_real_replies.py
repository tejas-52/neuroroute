"""Real-model reply shapes: reasoning fields, token-limit truncation, loose verdict lines."""
import json
from pathlib import Path

import httpx
import pytest

from app.core.graph_executor import parse_verdict
from app.models.base import ModelResponseError
from tests.test_models import provider, req

FIX = json.loads((Path(__file__).parent / "fixtures" / "nebius_replies.json").read_text())


def replies(*names: str):
    queue = [FIX[n] for n in names]
    sent: list[dict] = []

    def handler(r: httpx.Request) -> httpx.Response:
        sent.append(json.loads(r.content))
        return httpx.Response(200, json=queue.pop(0))
    return handler, sent


async def test_reasoning_content_is_ignored_and_answer_kept(tmp_path: Path) -> None:
    h, _ = replies("reasoning_ok")
    out = await provider(tmp_path, h).generate(req())
    assert out.text == "4" and out.self_confidence == 0.9 and not out.truncated


async def test_ran_out_while_reasoning_retries_with_bigger_budget(tmp_path: Path) -> None:
    h, sent = replies("reasoning_ran_out", "verify_markdown")
    out = await provider(tmp_path, h).generate(req(max_tokens=80))
    assert len(sent) == 2 and sent[1]["max_tokens"] > sent[0]["max_tokens"]
    assert out.input_tokens == 420 and out.output_tokens == 100  # both calls are paid for
    assert parse_verdict(out.text) is True


async def test_ran_out_twice_is_an_error_not_an_empty_answer(tmp_path: Path) -> None:
    h, _ = replies("reasoning_ran_out", "reasoning_ran_out")
    with pytest.raises(ModelResponseError, match="ran out of output tokens"):
        await provider(tmp_path, h).generate(req())


async def test_truncated_answer_is_flagged(tmp_path: Path) -> None:
    h, _ = replies("truncated_answer")
    out = await provider(tmp_path, h).generate(req())
    assert out.truncated and out.finish_reason == "length"


@pytest.mark.parametrize("text,want", [
    ("VERDICT: PASS", True),
    ("VERDICT: FAIL - wrong total", False),
    ("**Verdict:** PASS", True),
    ("Looking at it again.\nverdict - fail: number differs", False),
    ("Earlier I said VERDICT: FAIL but on reflection VERDICT: PASS", True),
    ("The answer looks fine.", None),
])
def test_parse_verdict(text: str, want: bool | None) -> None:
    assert parse_verdict(text) is want
