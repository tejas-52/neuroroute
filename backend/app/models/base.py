"""Provider-neutral model interface.

The routing engine only talks to `ModelProvider`; swapping Nebius for any other
OpenAI-compatible endpoint, a local server or the mock needs no routing changes.
"""
from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.config import ModelSpec


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class GenRequest(BaseModel):
    messages: list[ChatMessage]
    max_tokens: int | None = None
    temperature: float = 0.2
    # Hints for routing/simulation (complexity, task type, evidence...). Real providers ignore them.
    metadata: dict[str, Any] = Field(default_factory=dict)
    # data: URLs of images for a vision model; attached to the last user message
    images: list[str] = Field(default_factory=list)
    # "low" | "medium" | "high", sent only to models that accept it (spec.reasoning_effort)
    reasoning_effort: str | None = None

    def prompt_text(self) -> str:
        return "\n".join(m.content for m in self.messages)


class TranscribeResult(BaseModel):
    text: str
    model_id: str
    provider: Literal["nebius", "mock"]
    latency_ms: float
    cost_usd: float = 0.0


class GenResult(BaseModel):
    text: str
    role: str
    tier: int
    provider: Literal["nebius", "mock"]
    model_id: str
    input_tokens: int
    output_tokens: int
    usage_estimated: bool = False
    latency_ms: float
    latency_simulated: bool = False
    cost_usd: float
    finish_reason: str | None = None
    truncated: bool = False  # the answer was cut off by the output-token limit
    self_confidence: float | None = Field(default=None, ge=0, le=1)


class ModelError(Exception):
    """Base error for model calls. `retryable` tells the executor whether to retry."""

    retryable = False


class ModelTimeout(ModelError):
    retryable = True


class ModelRateLimited(ModelError):
    retryable = True


class ModelResponseError(ModelError):
    pass


class ModelProvider(ABC):
    provider_name: Literal["nebius", "mock"]

    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec

    @property
    def role(self) -> str:
        return self.spec.role

    @property
    def tier(self) -> int:
        return self.spec.tier

    @abstractmethod
    async def generate(self, request: GenRequest) -> GenResult: ...

    async def transcribe(self, audio: bytes, mime: str, filename: str = "audio") -> TranscribeResult:
        raise ModelResponseError(f"role {self.role!r} cannot transcribe audio")

    async def aclose(self) -> None:  # pragma: no cover - default no-op
        return None


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 characters per token) used only when a provider reports no usage."""
    return max(1, math.ceil(len(text) / 4))


_CONF_RE = re.compile(r"\n?\s*CONFIDENCE\s*[:=]\s*([01](?:\.\d+)?)\s*$", re.IGNORECASE)
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def clean_model_text(text: str) -> tuple[str, float | None]:
    """Strip hidden reasoning blocks and a trailing `CONFIDENCE: 0.x` line.

    The self-reported confidence is returned separately; the confidence engine
    treats it as one weak signal, never as ground truth.
    """
    text = _THINK_RE.sub("", text).strip()
    m = _CONF_RE.search(text)
    conf: float | None = None
    if m:
        conf = min(1.0, max(0.0, float(m.group(1))))
        text = text[: m.start()].rstrip()
    return text, conf
