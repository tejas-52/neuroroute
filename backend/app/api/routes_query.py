"""Query and trace endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool

from app.api.deps import get_orchestrator, get_settings_dep, get_store
from app.config import Settings
from app.core.orchestrator import Orchestrator
from app.database.store import TraceStore
from app.monitoring.logging import get_logger
from app.monitoring.metrics import compute as compute_metrics
from app.schemas.query import QueryRequest, QueryResponse

router = APIRouter(prefix="/api", tags=["query"])
log = get_logger("api.query")


@router.post("/query", response_model=QueryResponse)
async def run_query(
    body: QueryRequest,
    settings: Settings = Depends(get_settings_dep),
    store: TraceStore = Depends(get_store),
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> QueryResponse:
    if len(body.query) > settings.nr_max_query_chars:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"query is {len(body.query)} characters; the limit is {settings.nr_max_query_chars}",
        )
    resp = await orchestrator.run(body)
    await run_in_threadpool(store.save_trace, resp)
    log.info("query.done", request_id=resp.request_id, status=resp.status, mode=resp.mode,
             provider_mode=resp.provider_mode, latency_ms=round(resp.usage.latency_ms, 2))
    return resp


@router.get("/traces")
def list_traces(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    store: TraceStore = Depends(get_store),
) -> list[dict[str, Any]]:
    return store.list_requests(limit=limit, offset=offset)


@router.get("/traces/{request_id}")
def get_trace(request_id: str, store: TraceStore = Depends(get_store)) -> dict[str, Any]:
    resp = store.get_response(request_id)
    if resp is None:
        raise HTTPException(status_code=404, detail="trace not found")
    return resp | {"model_calls": store.model_calls(request_id)}


@router.get("/metrics")
def metrics(limit: int = Query(1000, ge=1, le=10000), store: TraceStore = Depends(get_store)) -> dict[str, Any]:
    """Dashboard analytics over the most recent requests."""
    return compute_metrics(store.recent_responses(limit))


@router.get("/metrics/summary")
def metrics_summary(store: TraceStore = Depends(get_store)) -> dict[str, Any]:
    return store.summary()
