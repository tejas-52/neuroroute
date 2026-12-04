"""Health and (secret-free) configuration endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app import __version__
from app.api.deps import get_orchestrator, get_settings_dep
from app.config import Settings

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health(settings: Settings = Depends(get_settings_dep)) -> dict[str, Any]:
    provider_mode, problems = settings.provider_status()
    return {
        "status": "ok",
        "version": __version__,
        "requested_mode": settings.neuroroute_mode,
        "provider_mode": provider_mode,
        "fallback_reasons": problems,
    }


@router.get("/config")
def config(settings: Settings = Depends(get_settings_dep), orch: Any = Depends(get_orchestrator)) -> dict[str, Any]:
    """Configuration the dashboard can show. Never returns the API key itself."""
    provider_mode, problems = settings.provider_status()
    return {
        "provider_mode": provider_mode,
        "fallback_reasons": problems,
        "base_url": settings.nebius_base_url,
        "api_key_present": bool(settings.nebius_api_key and settings.nebius_api_key.get_secret_value()),
        "models": {
            role: spec.model_dump() | {"configured": spec.configured}
            for role, spec in settings.model_specs().items()
        },
        "embedding_model": settings.embedding_model(),
        "budget_defaults": {
            "max_usd": settings.nr_budget_usd_per_request,
            "max_tokens": settings.nr_budget_tokens_per_request,
            "max_ms": settings.nr_budget_ms_per_request,
        },
        "confidence_thresholds": {"high": getattr(orch, "conf_high", settings.nr_conf_high),
                                  "low": getattr(orch, "conf_low", settings.nr_conf_low),
                                  "source": getattr(orch, "threshold_source", "defaults")},
        "routing_policy": getattr(getattr(orch, "routing_cfg", {}), "get", lambda *_: "rules")("policy", "rules"),
        "calibrated": bool(getattr(getattr(orch, "confidence", None), "calibrator", None)),
        "max_escalations": settings.nr_max_escalations,
    }
