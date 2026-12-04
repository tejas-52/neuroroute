from __future__ import annotations

from fastapi import Request

from app.config import Settings
from app.core.orchestrator import Orchestrator
from app.database.store import TraceStore


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> TraceStore:
    return request.app.state.store


def get_orchestrator(request: Request) -> Orchestrator:
    return request.app.state.orchestrator
