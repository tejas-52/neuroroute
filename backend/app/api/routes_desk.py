"""Department desk endpoints: HR People Desk and Customer Support Desk.

The asker is identified by the `X-NR-Persona` header (`desk:role:EMP-000`), a demo stand-in
for SSO claims. Every answer runs through the same NeuroRoute orchestrator as /api/query,
with that person's scoped data, and is stored as a trace with the desk and persona.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import get_orchestrator, get_settings_dep, get_store
from app.config import Settings
from app.core.orchestrator import Orchestrator
from app.database.store import TraceStore
from app.departments.access import ROLE_LABELS, Principal
from app.departments.service import WORKFLOWS, DeskHub
from app.monitoring.logging import get_logger
from app.schemas.query import BudgetSpec, QueryRequest, QueryResponse

router = APIRouter(prefix="/api/desks", tags=["desks"])
# Every handler and dependency here is async on purpose: the per-persona SQLite connections are then
# only used from the event loop, never from two threadpool workers at once.
log = get_logger("api.desks")
DeskName = Literal["hr", "support"]


async def get_hub(request: Request) -> DeskHub:
    hub = getattr(request.app.state, "desks", None)
    if hub is None or not hub.ready:
        raise HTTPException(status_code=503, detail="department desks need the enterprise data layer (NR_ENTERPRISE_DATA=true)")
    return hub


def sign_persona(secret: str, persona: str) -> str:
    return persona + "." + hmac.new(secret.encode(), persona.encode(), hashlib.sha256).hexdigest()[:32]


def check_persona(settings: Settings, header: str) -> str:
    """The persona id from the header; with a persona secret configured, only a valid signed token passes."""
    if not settings.nr_persona_secret:
        return header.rsplit(".", 1)[0] if header.count(".") == 1 and len(header.rsplit(".", 1)[1]) == 32 else header
    persona, _, _sig = header.rpartition(".")
    if not persona or not hmac.compare_digest(sign_persona(settings.nr_persona_secret.get_secret_value(), persona), header):
        raise HTTPException(status_code=401, detail="sign in: this desk needs a signed persona token (POST /api/desks/login)")
    return persona


async def get_principal(desk: DeskName, x_nr_persona: str | None = Header(default=None), hub: DeskHub = Depends(get_hub),
                        settings: Settings = Depends(get_settings_dep)) -> Principal:
    if not x_nr_persona:
        raise HTTPException(status_code=401, detail="pick a persona: send X-NR-Persona: desk:role:EMP-000")
    x_nr_persona = check_persona(settings, x_nr_persona)
    try:
        p = hub.principal(x_nr_persona)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    if p.desk != desk:
        raise HTTPException(status_code=403, detail=f"persona {x_nr_persona} does not belong to the {desk} desk")
    return p


class AskBody(BaseModel):
    query: str = Field(min_length=1)
    mode: Literal["adaptive", "fixed"] = "adaptive"
    budget: BudgetSpec | None = None


class UploadBody(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str
    title: str = Field(default="", max_length=200)
    access: str


class LoginBody(BaseModel):
    persona: str = Field(min_length=3, max_length=60)
    passcode: str = Field(default="", max_length=200)


@router.post("/login")
async def login(body: LoginBody, hub: DeskHub = Depends(get_hub), settings: Settings = Depends(get_settings_dep)) -> dict[str, Any]:
    """Issue a persona token. Open demo (no secret): the token is the persona id itself."""
    try:
        hub.principal(body.persona)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    if not settings.nr_persona_secret:
        return {"token": body.persona, "signed": False}
    want = settings.nr_demo_passcode.get_secret_value() if settings.nr_demo_passcode else ""
    if not want or not hmac.compare_digest(body.passcode.encode(), want.encode()):
        raise HTTPException(status_code=401, detail="wrong passcode")
    return {"token": sign_persona(settings.nr_persona_secret.get_secret_value(), body.persona), "signed": True}


@router.get("")
async def desks(hub: DeskHub = Depends(get_hub)) -> dict[str, Any]:
    return hub.overview()


@router.get("/{desk}/me")
async def me(desk: DeskName, p: Principal = Depends(get_principal), hub: DeskHub = Depends(get_hub)) -> dict[str, Any]:
    return {"employee_id": p.employee_id, "name": p.name, "role": p.role, "role_label": ROLE_LABELS[p.role],
            "desk": p.desk, "dept_id": p.dept_id, "scope": hub.scope_summary(p),
            "workflows": WORKFLOWS[desk].get(p.role, [])}


@router.post("/{desk}/ask", response_model=QueryResponse)
async def ask(desk: DeskName, body: AskBody, p: Principal = Depends(get_principal), hub: DeskHub = Depends(get_hub),
              settings: Settings = Depends(get_settings_dep), store: TraceStore = Depends(get_store),
              orchestrator: Orchestrator = Depends(get_orchestrator)) -> QueryResponse:
    if len(body.query) > settings.nr_max_query_chars:
        raise HTTPException(status_code=413, detail=f"the limit is {settings.nr_max_query_chars} characters")
    resp = await hub.ask(orchestrator, p, QueryRequest(query=body.query, mode=body.mode, budget=body.budget))
    await run_in_threadpool(store.save_trace, resp)
    log.info("desk.ask", desk=desk, role=p.role, status=resp.status, cost=resp.usage.cost_usd)
    return resp


@router.get("/{desk}/documents")
async def documents(desk: DeskName, p: Principal = Depends(get_principal), hub: DeskHub = Depends(get_hub)) -> list[dict[str, Any]]:
    return hub.library(p)


@router.get("/{desk}/documents/{doc_id}")
async def document(desk: DeskName, doc_id: str, p: Principal = Depends(get_principal), hub: DeskHub = Depends(get_hub)) -> dict[str, Any]:
    try:
        doc = hub.document(p, doc_id.upper())
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return doc


@router.post("/{desk}/documents", status_code=201)
async def upload(desk: DeskName, body: UploadBody, p: Principal = Depends(get_principal),
                 hub: DeskHub = Depends(get_hub)) -> dict[str, Any]:
    try:
        data = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(status_code=400, detail="content_base64 is not valid base64") from e
    try:
        rec = await hub.ingest_upload(p, filename=body.filename, data=data, title=body.title, access=body.access)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return rec.model_dump()


@router.delete("/{desk}/documents/{doc_id}", status_code=204)
async def delete(desk: DeskName, doc_id: str, p: Principal = Depends(get_principal), hub: DeskHub = Depends(get_hub)) -> None:
    try:
        await hub.delete_upload(p, doc_id.upper())
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
