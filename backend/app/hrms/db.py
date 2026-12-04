"""Database plumbing for the HR system.

The HR system has its own database, separate from NeuroRoute's trace store, so the AI engine
can run (and be deployed) without it. SQLite by default for zero-setup local runs and tests;
PostgreSQL in docker-compose. Only portable column types are used, so the same Alembic
migrations run on both.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, datetime, timezone
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, MetaData, Numeric, String, create_engine, event)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_URL = f"sqlite:///{PROJECT_ROOT / 'var' / 'hrms.db'}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# deterministic constraint names, so migrations are stable across databases
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {Decimal: Numeric(14, 2), datetime: DateTime(timezone=True), date: Date}


class IdMixin:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class OrgMixin(IdMixin):
    """Every tenant-owned row carries its organisation. All reads go through `scoped()`."""
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)


class SampleMixin:
    # seed rows are marked so the UI can label them "Sample data"
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)


def database_url() -> str:
    return os.environ.get("HR_DATABASE_URL") or DEFAULT_URL


def get_engine(url: str | None = None) -> Engine:
    # resolve the URL first so a changed HR_DATABASE_URL gets its own engine (cache is keyed on the real URL)
    return _engine(url or database_url())


@lru_cache(maxsize=8)
def _engine(url: str) -> Engine:
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        path = url.split("///", 1)[-1]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_con, _):  # SQLite ignores foreign keys unless asked
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    return engine


def get_sessionmaker(url: str | None = None) -> sessionmaker[Session]:
    return _sessionmaker(url or database_url())


@lru_cache(maxsize=8)
def _sessionmaker(url: str) -> sessionmaker[Session]:
    return sessionmaker(bind=_engine(url), expire_on_commit=False, future=True)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the handlers that write."""
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


__all__ = ["Base", "IdMixin", "OrgMixin", "SampleMixin", "utcnow", "get_engine", "get_sessionmaker", "get_db",
           "database_url", "String", "Boolean"]
