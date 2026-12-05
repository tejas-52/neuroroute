"""API request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.graph import ExecutionGraph

DataStatus = str  # PUBLICLY_REPORTED, MOCK_SYNTHETIC, ... (see docs/spectov_dataset.md)
AUDIO_PLACEHOLDER = "(question in the attached audio)"


class BudgetSpec(BaseModel):
    max_usd: float | None = Field(default=None, gt=0)
    max_tokens: int | None = Field(default=None, gt=0)
    max_ms: int | None = Field(default=None, gt=0)


_MAX_ATTACH_B64 = {"image": 6_000_000, "audio": 14_000_000}   # ~4.5 MB image, ~10 MB audio after base64


class Attachment(BaseModel):
    """An image or audio clip sent with the question, base64-encoded (no data: prefix)."""
    kind: Literal["image", "audio"]
    mime: str = Field(pattern=r"^(image/(png|jpeg|webp|gif)|audio/(mpeg|mp3|wav|x-wav|webm|ogg|mp4|m4a|x-m4a))$")
    data: str = Field(min_length=8)
    name: str | None = Field(default=None, max_length=200)

    @field_validator("data")
    @classmethod
    def _size(cls, v: str, info: Any) -> str:
        kind = info.data.get("kind", "image")
        if len(v) > _MAX_ATTACH_B64.get(kind, 6_000_000):
            raise ValueError(f"{kind} attachment is too large")
        return v

    def data_url(self) -> str:
        return f"data:{self.mime};base64,{self.data}"


class QueryRequest(BaseModel):
    query: str
    mode: Literal["adaptive", "fixed"] = "adaptive"
    budget: BudgetSpec | None = None
    attachments: list[Attachment] = Field(default_factory=list, max_length=3)
    # "voice": the question was spoken and transcribed on the user's device before it reached NeuroRoute
    input_modality: Literal["text", "voice"] = "text"

    @model_validator(mode="before")
    @classmethod
    def _audio_only(cls, v: Any) -> Any:
        # an audio-only request may come without typed text: the transcript becomes the question
        if isinstance(v, dict) and not str(v.get("query") or "").strip() and any(
                (a.get("kind") if isinstance(a, dict) else getattr(a, "kind", None)) == "audio" for a in (v.get("attachments") or [])):
            return {**v, "query": AUDIO_PLACEHOLDER}
        return v

    @field_validator("query")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("query must not be empty")
        return v


class Citation(BaseModel):
    source_id: str
    title: str | None = None
    data_status: DataStatus
    score: float | None = None


class UsageSummary(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    model_calls: int = 0
    tool_calls: int = 0
    escalations: int = 0


Status = Literal["ok", "low_confidence", "budget_exhausted", "error", "not_implemented"]


class QueryResponse(BaseModel):
    request_id: str
    created_at: datetime
    query: str
    mode: Literal["adaptive", "fixed"]
    provider_mode: Literal["real", "mock"]
    status: Status
    answer: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    complexity: float | None = Field(default=None, ge=0, le=1)
    citations: list[Citation] = Field(default_factory=list)
    graph: ExecutionGraph = Field(default_factory=ExecutionGraph)
    usage: UsageSummary = Field(default_factory=UsageSummary)
    notes: list[str] = Field(default_factory=list)
    simulated: bool = False
    routing: dict[str, Any] = Field(default_factory=dict)
    confidence_detail: dict[str, Any] = Field(default_factory=dict)
    model_calls: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    budget: dict[str, Any] = Field(default_factory=dict)
