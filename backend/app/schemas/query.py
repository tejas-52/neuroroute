"""API request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.graph import ExecutionGraph

DataStatus = str  # PUBLICLY_REPORTED, MOCK_SYNTHETIC, ... (see docs/spectov_dataset.md)


class BudgetSpec(BaseModel):
    max_usd: float | None = Field(default=None, gt=0)
    max_tokens: int | None = Field(default=None, gt=0)
    max_ms: int | None = Field(default=None, gt=0)


class QueryRequest(BaseModel):
    query: str
    mode: Literal["adaptive", "fixed"] = "adaptive"
    budget: BudgetSpec | None = None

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
