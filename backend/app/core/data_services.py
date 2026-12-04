"""Interfaces between the graph executor and the data/tool layer.

Phase 8 provides the real implementations (SQLite enterprise DB, vector index, code
sandbox). `NullDataServices` keeps the pipeline runnable before that, and reports
honestly that no data was available.
"""
from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, Field


class SqlResult(BaseModel):
    ok: bool
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    answer_text: str | None = None  # deterministic statement of the result, e.g. "Engineering has the highest ..."
    record_ids: list[str] = Field(default_factory=list)
    data_statuses: dict[str, str] = Field(default_factory=dict)  # record_id -> data_status
    template: str | None = None
    error: str | None = None
    # True when answer_text is a record card to reason over, not a direct answer to the question
    context_only: bool = False


class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    title: str | None = None
    text: str
    score: float
    data_status: str


class ToolResult(BaseModel):
    ok: bool
    tool: str
    output: str = ""
    value: Any = None
    error: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class DataServices(Protocol):
    async def sql(self, question: str) -> SqlResult: ...
    async def retrieve(self, question: str, top_k: int) -> list[RetrievedChunk]: ...
    async def run_tool(self, tool: str, question: str, context: dict[str, Any]) -> ToolResult: ...


class NullDataServices:
    async def sql(self, question: str) -> SqlResult:
        return SqlResult(ok=False, error="enterprise database not connected")

    async def retrieve(self, question: str, top_k: int) -> list[RetrievedChunk]:
        return []

    async def run_tool(self, tool: str, question: str, context: dict[str, Any]) -> ToolResult:
        from app.tools import registry

        return await registry.run_builtin(tool, question, context)
