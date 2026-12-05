"""Orchestrator: classify → estimate complexity → plan → execute → respond."""
from __future__ import annotations

import base64
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from app.config import Settings
from app.core.budget import BudgetLimits, BudgetTracker
from app.core.classifier import InputClassifier, Severity, severity_for
from app.core.complexity import ComplexityEstimator
from app.core.confidence import Calibrator, ConfidenceEngine
from app.core.data_services import DataServices, NullDataServices
from app.core.escalation import EscalationEngine
from app.core.graph_executor import GraphExecutor, RunContext
from app.core.learned_router import LearnedRouter
from app.core.planner import Planner, load_routing_config, tuned_dir as tuned_dir_for
from app.models.base import ModelError
from app.models.registry import ModelRegistry
from app.schemas.query import AUDIO_PLACEHOLDER, QueryRequest, QueryResponse, Status, UsageSummary


class Orchestrator(Protocol):
    async def run(self, request: QueryRequest, *, sim_hints: dict[str, Any] | None = None,
                  data: DataServices | None = None, cues: dict[str, list[str]] | None = None,
                  context: dict[str, Any] | None = None, retrieve_with_sql: bool | None = None) -> QueryResponse: ...


def resolve_thresholds(settings: Settings, routing_cfg: dict[str, Any]) -> tuple[float, float, str]:
    """Confidence thresholds, by precedence: explicitly set (env / .env / override) > tuned in
    config/tuned/<provider mode>/routing_tuned.yaml (written by evaluation/train.py) > Settings defaults."""
    tuned = routing_cfg.get("confidence_thresholds") or {}
    explicit = settings.model_fields_set
    high = settings.nr_conf_high if "nr_conf_high" in explicit or "high" not in tuned else float(tuned["high"])
    low = settings.nr_conf_low if "nr_conf_low" in explicit or "low" not in tuned else float(tuned["low"])
    if "nr_conf_high" in explicit or "nr_conf_low" in explicit:
        source = "environment"
    elif tuned:
        source = "tuned on validation split"
    else:
        source = "defaults"
    if low > high:
        low = high
    return high, low, source


class NeuroRouteOrchestrator:
    def __init__(self, settings: Settings, registry: ModelRegistry | None = None,
                 data: DataServices | None = None, overrides: dict[str, Any] | None = None) -> None:
        """overrides: routing keys applied on top of the config (used by training to compare
        policies without writing files); "calibration": False turns calibration off."""
        self.settings = settings
        self.registry = registry or ModelRegistry(settings)
        self.data = data if data is not None else NullDataServices()
        overrides = dict(overrides or {})
        use_calibration = overrides.pop("calibration", True)
        mode = self.registry.provider_mode
        self.routing_cfg = load_routing_config(settings.nr_config_dir, settings.nr_use_tuned, mode) | overrides
        tuned_dir = tuned_dir_for(settings.nr_config_dir, mode)
        self.tuned_artifacts = tuned_dir if settings.nr_use_tuned and (tuned_dir / "routing_tuned.yaml").exists() else None
        self.classifier = InputClassifier()
        self._sync_entities()
        self.complexity = ComplexityEstimator(self.routing_cfg.get("complexity_weights"))
        self.learned_router = (LearnedRouter.load(tuned_dir / "router_model.json")
                               if self.routing_cfg.get("policy", "rules") == "learned" else None)
        self.planner = Planner(self.registry.specs, set(self.registry.providers), self.routing_cfg, self.learned_router)
        self.confidence = ConfidenceEngine(
            self.routing_cfg.get("confidence_weights"),
            Calibrator.load(tuned_dir / "calibration.json") if settings.nr_use_tuned and use_calibration else None,
        )
        self.conf_high, self.conf_low, self.threshold_source = resolve_thresholds(settings, self.routing_cfg)
        self.escalation = EscalationEngine(self.conf_high, self.conf_low, settings.nr_max_escalations)
        self.executor = GraphExecutor()

    def budget_for(self, request: QueryRequest, cx: Any = None, critical: bool = False) -> BudgetTracker:
        """The request's budget. A caller's explicit limits win; otherwise the configured default is scaled by how
        hard and how risky the question is (routing.yaml budget_scaling), so easy questions get a small allowance
        and high-risk ones room for several models and a verifier."""
        s, b = self.settings, request.budget
        f, note = 1.0, None
        sc = self.routing_cfg.get("budget_scaling") or {}
        if sc.get("enabled") and not (b and (b.max_usd or b.max_tokens or b.max_ms)) and cx is not None:
            f = float(sc.get("base", 0.6)) + float(sc.get("per_complexity", 1.2)) * cx.score
            if critical:
                f *= float(sc.get("critical_factor", 1.5))
            f = max(float(sc.get("min_factor", 0.6)), min(float(sc.get("max_factor", 2.0)), f))
            note = (f"budget ${s.nr_budget_usd_per_request * f:.4f} = default × {f:.2f} "
                    f"(complexity {cx.score:.2f}{', critical risk' if critical else ''})")
        return BudgetTracker(BudgetLimits(
            max_usd=(b.max_usd if b and b.max_usd else s.nr_budget_usd_per_request * f),
            max_tokens=(b.max_tokens if b and b.max_tokens else int(s.nr_budget_tokens_per_request * f)),
            max_ms=(b.max_ms if b and b.max_ms else int(s.nr_budget_ms_per_request * max(1.0, f))),
            reserve_fraction=self.routing_cfg.get("final_reserve_fraction", 0.15),
        ), allocation_note=note)

    async def _transcribe(self, request: QueryRequest) -> tuple[str, dict[str, Any] | None, str | None]:
        """Speech → text before classification. Returns (query, transcript record, reason audio was not processed)."""
        audio = [a for a in request.attachments if a.kind == "audio"]
        if request.input_modality == "voice" and not audio:
            return request.query, {"text": request.query, "source": "device", "role": None, "model": "browser speech recognition",
                                   "reason": "spoken question, transcribed on the user's device before it reached NeuroRoute"}, None
        if not audio:
            return request.query, None, None
        if not self.registry.has("audio"):
            why = "audio attached, but no speech-to-text model is configured (NR_MODEL_AUDIO); answering from the typed text only"
            return request.query, None, why
        a = audio[0]
        try:
            res = await self.registry.get("audio").transcribe(base64.b64decode(a.data), a.mime, a.name or "audio")
        except (ModelError, ValueError) as e:
            return request.query, None, f"audio attached, but transcription failed ({e}); answering from the typed text only"
        typed = "" if request.query == AUDIO_PLACEHOLDER else request.query
        query = f"{typed}\n{res.text}".strip() if typed else res.text
        return query, {"text": res.text, "source": "server", "role": "audio", "model": res.model_id, "latency_ms": round(res.latency_ms, 1),
                       "reason": "audio attached → speech-to-text first, so routing reads what was said"}, None

    async def run(self, request: QueryRequest, *, sim_hints: dict[str, Any] | None = None,
                  data: DataServices | None = None, cues: dict[str, list[str]] | None = None,
                  context: dict[str, Any] | None = None, retrieve_with_sql: bool | None = None) -> QueryResponse:
        """data: per-request data services (a department desk passes the asker's scoped data);
        cues: extra classifier cue words for that desk; context: stored with the routing record;
        retrieve_with_sql: override routing.yaml's setting for this request (None = use the config)."""
        t0 = time.perf_counter()
        query, transcript, audio_skipped = await self._transcribe(request)
        images = [a for a in request.attachments if a.kind == "image"]
        modal = {"images": [{"mime": a.mime, "name": a.name} for a in images], "transcript": transcript, "audio_skipped": audio_skipped}
        cls = self.classifier.classify(query, cues)
        cx = self.complexity.estimate(query, cls)
        cls.severity = severity_for(cx.score, cls.risk_flags)
        budget = self.budget_for(request, cx, critical=cls.severity == Severity.CRITICAL)
        plan = self.planner.plan(query, cls, cx, budget, policy=request.mode, retrieve_with_sql=retrieve_with_sql, modal=modal)
        fixed_estimate = (plan.decision.estimated_cost_usd if request.mode == "fixed"
                          else self.planner.plan(query, cls, cx, budget, policy="fixed", modal=modal).decision.estimated_cost_usd)
        ctx = RunContext(
            query=query, cls=cls, cx=cx, budget=budget, settings=self.settings,
            registry=self.registry, data=data if data is not None else self.data, planner=self.planner, confidence=self.confidence,
            escalation=self.escalation, policy=request.mode, sim_hints=sim_hints or {},
            images=[a.data_url() for a in images],
        )
        if audio_skipped:
            ctx.notes.append(audio_skipped)
        planning_ms = (time.perf_counter() - t0) * 1000
        await self.executor.run(plan.graph, ctx)

        calls = ctx.model_calls
        sim_latency = any(c["latency_simulated"] for c in calls)
        # with simulated models, latency = planning overhead + simulated model time on the critical path
        model_ms = sum(c["latency_ms"] for c in calls)
        wall_ms = (time.perf_counter() - t0) * 1000
        usage = UsageSummary(
            input_tokens=sum(c["input_tokens"] for c in calls),
            output_tokens=sum(c["output_tokens"] for c in calls),
            cost_usd=round(sum(c["cost_usd"] for c in calls), 8),
            latency_ms=round((planning_ms + model_ms) if sim_latency else wall_ms, 2),
            model_calls=len(calls),
            tool_calls=len(ctx.tool_calls),
            escalations=ctx.escalations,
        )
        status: Status
        conf = ctx.final_confidence
        if ctx.final_answer is None:
            status = "budget_exhausted" if budget.exhausted_reason else "error"
        elif budget.exhausted_reason and (conf or 0) < self.conf_low:
            status = "budget_exhausted"
        elif (conf or 0) < self.conf_low:
            status = "low_confidence"
        else:
            status = "ok"
        notes = list(ctx.notes)
        if self.registry.fallback_reasons:
            notes += [f"provider fallback to mock: {r}" for r in self.registry.fallback_reasons]
        if sim_latency:
            notes.append("SIMULATED: mock models; tokens estimated and model latency simulated")
        return QueryResponse(
            request_id=str(uuid.uuid4()),
            created_at=datetime.now(timezone.utc),
            query=query,
            mode=request.mode,
            provider_mode=self.registry.provider_mode,
            status=status,
            answer=ctx.final_answer,
            confidence=conf,
            complexity=cx.score,
            citations=list(ctx.citations.values()),
            graph=plan.graph,
            usage=usage,
            notes=notes,
            simulated=self.registry.provider_mode == "mock",
            routing={
                **plan.decision.model_dump(),
                "classification": cls.model_dump(mode="json"),
                "decisions": ctx.decisions,
                "executed_path": plan.graph.path(),
                "planning_ms": round(planning_ms, 3),
                "fixed_estimate_usd": fixed_estimate,
                "final_role": ctx.final_candidate.role if ctx.final_candidate else None,
                **({"desk": context} if context else {}),
            },
            confidence_detail=ctx.final_candidate.confidence_detail if ctx.final_candidate else {},
            model_calls=calls,
            tool_calls=ctx.tool_calls,
            budget=budget.snapshot(),
        )

    async def startup(self) -> None:
        starter = getattr(self.data, "startup", None)
        if starter:
            await starter()
        self._sync_entities()

    def _sync_entities(self) -> None:
        names = getattr(self.data, "entity_names", None)
        if names:
            self.classifier.set_entities(names())

    async def aclose(self) -> None:
        await self.registry.aclose()
