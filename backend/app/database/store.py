"""Trace store: every request, model call and tool call, in SQLite (or PostgreSQL).

Switching to PostgreSQL only needs a different DATABASE_URL.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    func,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.schemas.query import QueryResponse


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class RequestRecord(Base):
    __tablename__ = "requests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    query: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(16))
    provider_mode: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(24), index=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    complexity: Mapped[float | None] = mapped_column(Float, nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    escalations: Mapped[int] = mapped_column(Integer, default=0)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON)


class ModelCallRecord(Base):
    __tablename__ = "model_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id"), index=True)
    node_id: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    tier: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(16))
    model_id: Mapped[str] = mapped_column(String(128))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ToolCallRecord(Base):
    __tablename__ = "tool_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id"), index=True)
    node_id: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str] = mapped_column(String(32))
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TraceStore:
    def __init__(self, database_url: str) -> None:
        if database_url.startswith("sqlite:///"):
            Path(database_url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(database_url, future=True)
        Base.metadata.create_all(self.engine)
        self._session = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Session:
        return self._session()

    # ---- writes -------------------------------------------------------
    def save_response(self, resp: QueryResponse) -> None:
        payload = json.loads(resp.model_dump_json())
        rec = RequestRecord(
            id=resp.request_id,
            created_at=resp.created_at,
            query=resp.query,
            mode=resp.mode,
            provider_mode=resp.provider_mode,
            status=resp.status,
            answer=resp.answer,
            confidence=resp.confidence,
            complexity=resp.complexity,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            cost_usd=resp.usage.cost_usd,
            latency_ms=resp.usage.latency_ms,
            escalations=resp.usage.escalations,
            response_json=payload,
        )
        with self.session() as s, s.begin():
            s.merge(rec)

    def save_trace(self, resp: QueryResponse) -> None:
        """Save the request plus every model and tool call it made."""
        self.save_response(resp)
        model_cols = {c.key for c in ModelCallRecord.__table__.columns} - {"id", "created_at"}
        with self.session() as s, s.begin():
            for call in resp.model_calls:
                s.add(ModelCallRecord(request_id=resp.request_id, **{k: v for k, v in call.items() if k in model_cols}))
            for call in resp.tool_calls:
                s.add(ToolCallRecord(request_id=resp.request_id, node_id=call["node_id"], tool=call["tool"],
                                     ok=bool(call.get("ok")), error=call.get("error"),
                                     latency_ms=float(call.get("latency_ms", 0.0)), detail=call.get("detail")))

    def add_model_call(self, **fields: Any) -> None:
        with self.session() as s, s.begin():
            s.add(ModelCallRecord(**fields))

    def add_tool_call(self, **fields: Any) -> None:
        with self.session() as s, s.begin():
            s.add(ToolCallRecord(**fields))

    # ---- reads --------------------------------------------------------
    def get_response(self, request_id: str) -> dict[str, Any] | None:
        with self.session() as s:
            rec = s.get(RequestRecord, request_id)
            return rec.response_json if rec else None

    def list_requests(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(
                select(RequestRecord).order_by(RequestRecord.created_at.desc()).limit(limit).offset(offset)
            ).all()
            return [
                {
                    "request_id": r.id,
                    "created_at": r.created_at.isoformat(),
                    "query": r.query,
                    "mode": r.mode,
                    "provider_mode": r.provider_mode,
                    "status": r.status,
                    "confidence": r.confidence,
                    "complexity": r.complexity,
                    "cost_usd": r.cost_usd,
                    "latency_ms": r.latency_ms,
                    "escalations": r.escalations,
                }
                for r in rows
            ]

    def model_calls(self, request_id: str) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(select(ModelCallRecord).where(ModelCallRecord.request_id == request_id)).all()
            return [
                {c.key: getattr(r, c.key) for c in ModelCallRecord.__table__.columns if c.key != "created_at"}
                for r in rows
            ]

    def recent_responses(self, limit: int = 1000) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(select(RequestRecord).order_by(RequestRecord.created_at.desc()).limit(limit)).all()
            return [r.response_json for r in rows]

    def summary(self) -> dict[str, Any]:
        with self.session() as s:
            total, ok, tokens, cost, lat, esc = s.execute(
                select(
                    func.count(RequestRecord.id),
                    func.sum((RequestRecord.status == "ok").cast(Integer)),
                    func.coalesce(func.sum(RequestRecord.input_tokens + RequestRecord.output_tokens), 0),
                    func.coalesce(func.avg(RequestRecord.cost_usd), 0.0),
                    func.coalesce(func.avg(RequestRecord.latency_ms), 0.0),
                    func.sum((RequestRecord.escalations > 0).cast(Integer)),
                )
            ).one()
        total = total or 0
        return {
            "total_requests": total,
            "successful_requests": ok or 0,
            "total_tokens": int(tokens or 0),
            "avg_cost_usd": float(cost or 0.0),
            "avg_latency_ms": float(lat or 0.0),
            "escalation_rate": (esc or 0) / total if total else 0.0,
        }
