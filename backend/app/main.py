"""FastAPI entry point: `uvicorn app.main:app --reload` from backend/."""
from __future__ import annotations

import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import routes_benchmark, routes_demo, routes_desk, routes_query, routes_system
from app.config import PROJECT_ROOT, Settings, get_settings
from app.hrms.api import ROUTERS as HR_ROUTERS
from app.core.enterprise_services import EnterpriseDataServices
from app.core.orchestrator import NeuroRouteOrchestrator, Orchestrator
from app.departments.service import DeskHub
from app.models.registry import ModelRegistry
from app.database.store import TraceStore
from app.monitoring.logging import configure_logging, get_logger


def create_app(settings: Settings | None = None, orchestrator: Orchestrator | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.nr_log_level, settings.nr_log_json)
    log = get_logger("app")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if os.environ.get("HR_AUTO_SEED", "true").lower() != "false":
            from app.hrms.seed import ensure_seeded
            if ensure_seeded():
                log.info("hr.seeded", note="sample data created")
        starter = getattr(app.state.orchestrator, "startup", None)
        if starter:
            await starter()
        base = getattr(app.state.orchestrator, "data", None)
        if isinstance(base, EnterpriseDataServices) and getattr(base, "con", None) is not None:
            app.state.desks = DeskHub(base, getattr(app.state.orchestrator, "registry", None))
            await app.state.desks.startup()
        yield
        closer = getattr(app.state.orchestrator, "aclose", None)
        if closer:
            await closer()

    app = FastAPI(title="SpectoV HR system", version=__version__, lifespan=lifespan,
                  description="Enterprise HR management (/api/v1) with the NeuroRoute adaptive AI engine (/api) underneath")
    app.state.settings = settings
    app.state.store = TraceStore(settings.database_url)
    if orchestrator is None:
        registry = ModelRegistry(settings)
        data = EnterpriseDataServices(settings, registry) if settings.nr_enterprise_data else None
        orchestrator = NeuroRouteOrchestrator(settings, registry=registry, data=data)
    app.state.orchestrator = orchestrator
    app.state.desks = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(http_request_id=rid)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        response.headers["x-request-id"] = rid
        log.debug("http", method=request.method, path=request.url.path,
                  status=response.status_code, ms=round((time.perf_counter() - t0) * 1000, 2))
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        return JSONResponse(status_code=500, content={"detail": "internal error", "type": type(exc).__name__})

    app.include_router(routes_system.router)
    from fastapi import Depends
    from app.hrms.security import engine_guard, engine_platform_guard
    guarded = [Depends(engine_guard)]  # benchmark evidence: anyone who may open AI Intelligence
    app.include_router(routes_query.router, dependencies=[Depends(engine_platform_guard)])  # cross-org traces
    app.include_router(routes_benchmark.router, dependencies=guarded)
    app.include_router(routes_demo.router, dependencies=guarded)
    app.include_router(routes_desk.router)
    for r in HR_ROUTERS:  # SpectoV HR system (/api/v1/...)
        app.include_router(r)

    # the built dashboard (frontend/dist), served from the same origin as the API
    dist = Path(os.environ.get("NR_FRONTEND_DIST", PROJECT_ROOT / "frontend" / "dist"))
    if (dist / "index.html").exists():
        @app.middleware("http")
        async def revalidate_index(request, call_next):  # type: ignore[no-untyped-def]
            # index.html names the hashed bundles, so the browser must re-check it or it keeps running an old build;
            # /assets/* files carry a content hash in their name and stay cacheable
            response = await call_next(request)
            path = request.url.path
            if not path.startswith(("/api", "/assets")) and response.headers.get("content-type", "").startswith("text/html"):
                response.headers["Cache-Control"] = "no-cache"
            return response

        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")

    provider_mode, problems = settings.provider_status()
    log.info("startup", version=__version__, requested_mode=settings.neuroroute_mode,
             provider_mode=provider_mode, fallback_reasons=problems)
    return app


app = create_app()
