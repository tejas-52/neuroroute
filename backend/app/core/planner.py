"""Dynamic routing planner.

Turns (classification, complexity, budget) into a per-request execution graph. Every
node carries the reason it was planned, and every node kind left out carries the reason
it was skipped. Two policies share the same output format:

- `AdaptivePolicy`: NeuroRoute (Architecture B).
- `FixedPolicy`: the baseline (Architecture A): always SQL + RAG + top model + verifier.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.config import ModelSpec
from app.core.budget import BudgetTracker
from app.core.classifier import Classification, Severity, TaskType
from app.core.complexity import ComplexityResult
from app.schemas.graph import ExecutionGraph, Node, NodeKind, NodeStatus

TIER_ROLE = {1: "t1", 2: "t2", 3: "t3"}
ROLE_TIER = {"t1": 1, "t2": 2, "t3": 3}


TUNED_DIR = "tuned"


def tuned_dir(config_dir: Path, provider_mode: str) -> Path:
    """Tuned artifacts are kept per provider mode (config/tuned/mock/, config/tuned/real/):
    thresholds and a calibration map fitted on simulated models say nothing about real ones."""
    return config_dir / TUNED_DIR / provider_mode


def load_routing_config(config_dir: Path, use_tuned: bool = True, provider_mode: str = "mock") -> dict[str, Any]:
    """routing.yaml (hand-set), then config/tuned/<mode>/routing_tuned.yaml (written by training) on top,
    but only when it was trained in the same provider mode."""
    cfg = yaml.safe_load((config_dir / "routing.yaml").read_text(encoding="utf-8")) or {}
    tuned = tuned_dir(config_dir, provider_mode) / "routing_tuned.yaml"
    if use_tuned and tuned.exists():
        t = yaml.safe_load(tuned.read_text(encoding="utf-8")) or {}
        if (t.get("trained") or {}).get("provider_mode", provider_mode) == provider_mode:
            cfg |= t
    return cfg


class RoutingDecision(BaseModel):
    policy: str
    selected_role: str
    selected_model: str
    reasons: list[str]
    estimated_cost_usd: float
    estimated_tokens: int
    complexity: float
    severity: str
    drivers: list[str] = Field(default_factory=list)


class PlanResult(BaseModel):
    graph: ExecutionGraph
    decision: RoutingDecision


class Planner:
    def __init__(self, specs: dict[str, ModelSpec], available_roles: set[str], cfg: dict[str, Any],
                 learned: Any = None) -> None:
        self.specs = specs
        self.available = available_roles
        self.cfg = cfg
        self.learned = learned  # LearnedRouter or None (rule policy)

    # ---- cost estimates ---------------------------------------------------
    def est_model_tokens(self, cls: Classification, query: str) -> tuple[int, int]:
        e = self.cfg["estimates"]
        ctx = 0
        if cls.data_need in ("sql", "both"):
            ctx += e["context_tokens"]["sql"]
        if cls.data_need in ("rag", "both"):
            ctx += e["context_tokens"]["rag_per_chunk"] * self.cfg["retrieval_top_k"]
        if cls.needs_calculator:
            ctx += e["context_tokens"]["tool"]
        inp = e["prompt_overhead_tokens"] + len(query) // 4 + ctx
        return inp, e["output_tokens"]

    def est_cost(self, role: str, inp: int, out: int) -> float:
        return self.specs[role].cost_usd(inp, out)

    def est_ms(self, role: str | None) -> float:
        """Typical time for one call to this role (routing.yaml estimates.latency_ms; 0 when unknown)."""
        return float((self.cfg.get("estimates", {}).get("latency_ms") or {}).get(role or "", 0.0))

    # ---- policies -----------------------------------------------------------
    def choose_role(self, cls: Classification, cx: ComplexityResult, reasons: list[str]) -> str:
        th = self.cfg["tier_thresholds"]
        c = cx.score
        if self.learned is not None:
            tier, probs = self.learned.predict_tier(cls, cx)
            reasons.append("learned router: P(tier) = " + ", ".join(f"t{k} {v:.2f}" for k, v in sorted(probs.items()))
                           + f" → cheapest tier with ≥{self.learned.min_prob:.0%} cumulative probability: t{tier}")
        elif c < th["t1"]:
            tier = 1
            reasons.append(f"complexity {c:.2f} < {th['t1']} → light model is enough")
        elif c < th["t2"]:
            tier = 2
            reasons.append(f"complexity {c:.2f} in [{th['t1']}, {th['t2']}) → medium model")
        else:
            tier = 3
            reasons.append(f"complexity {c:.2f} ≥ {th['t2']} → advanced model")
        mins = self.cfg["min_tier_for"]
        if cls.severity == Severity.CRITICAL and tier < ROLE_TIER[mins["critical"]]:
            tier = ROLE_TIER[mins["critical"]]
            reasons.append(f"risk flags {cls.risk_flags} → at least {mins['critical']}")
        if cls.data_need == "both" and tier < ROLE_TIER[mins["data_both"]]:
            tier = ROLE_TIER[mins["data_both"]]
            reasons.append(f"needs SQL + document synthesis → at least {mins['data_both']}")
        if mins.get("relational") and cx.features.get("relational", 0) > 0 and cls.data_need != "none" \
                and tier < ROLE_TIER[mins["relational"]]:
            tier = ROLE_TIER[mins["relational"]]
            reasons.append(f"links records or reasons over dates → at least {mins['relational']} "
                           "(lighter models answered these confidently and wrongly)")
        role = TIER_ROLE[tier]
        if (
            cls.primary_task == TaskType.CODING
            and "code" in self.available
            and tier <= 2
            and c >= self.cfg["code_role_min_complexity"]
        ):
            role = "code"
            reasons.append("coding task → code specialist model")
        while role not in self.available and ROLE_TIER.get(role, 3) < 3:
            role = TIER_ROLE[ROLE_TIER.get(role, 2) + 1]
        return role

    def plan(
        self,
        query: str,
        cls: Classification,
        cx: ComplexityResult,
        budget: BudgetTracker,
        policy: str = "adaptive",
        retrieve_with_sql: bool | None = None,
        modal: dict[str, Any] | None = None,
    ) -> PlanResult:
        """modal: {"images": [...], "transcript": {...} | None, "audio_skipped": str | None} from the orchestrator."""
        if policy == "fixed":
            return self._plan_fixed(query, cls, cx, modal)
        reasons: list[str] = []
        if budget.allocation_note:
            reasons.append(budget.allocation_note)
        # Company questions sent to SQL also search the documents: on real models, 29 of 45 answers lost to the
        # fixed pipeline skipped retrieval while the right figure sat in a document. Search adds only context
        # tokens on the chosen model; a wrong record from SQL costs the whole answer.
        if retrieve_with_sql is None:
            retrieve_with_sql = bool(self.cfg.get("retrieve_with_sql", True))
        widened = cls.data_need == "sql" and cls.is_enterprise and retrieve_with_sql
        if widened:
            cls = cls.model_copy(update={"data_need": "both"})
        role = self.choose_role(cls, cx, reasons)
        inp, out = self.est_model_tokens(cls, query)

        verify_cfg = self.cfg["verify_when"]
        want_verify = (
            (cls.severity and cls.severity.value in verify_cfg["severities"])
            or cx.score >= verify_cfg["min_complexity"]
            or (cls.needs_code_exec and verify_cfg["code_exec"])
        ) and "verifier" in self.available
        v_in, v_out = inp + out, 60

        # budget-aware downgrade: keep the plan inside the budget (minus the final reserve)
        n_img = len((modal or {}).get("images") or []) if "vision" in self.available else 0
        vision_usd = self.est_cost("vision", 260 + 600 * n_img, 400) if n_img else 0.0
        if n_img:
            inp += 400  # the image description arrives as evidence

        def plan_cost(r: str, verify: bool) -> float:
            return vision_usd + self.est_cost(r, inp, out) + (self.est_cost("verifier", v_in, v_out) if verify else 0.0)

        def plan_ms(r: str, verify: bool) -> float:
            return self.est_ms(r) + (self.est_ms("verifier") if verify else 0.0)

        while True:
            ok, why = budget.can_afford(plan_cost(role, want_verify), inp + out + (v_in + v_out) * want_verify,
                                        est_ms=plan_ms(role, want_verify))
            if ok:
                break
            kind = "time budget" if why.startswith("time") else "budget"
            if want_verify:
                want_verify = False
                reasons.append(f"verification dropped to stay within {kind}")
                continue
            lower = TIER_ROLE.get(ROLE_TIER.get(role, 2) - 1)
            if lower and lower in self.available:
                reasons.append(f"{kind} too small for {role} → downgraded to {lower}")
                role = lower
                continue
            reasons.append("budget is tighter than the cheapest plan; running it anyway with the final reserve")
            break

        g = ExecutionGraph()
        self._add_front(g, cls, cx, modal)
        deps = ["complexity"]
        data_nodes: list[str] = self._add_vision(g, modal, deps)
        if cls.data_need in ("sql", "both"):
            g.add(Node(id="sql", kind=NodeKind.SQL, depends_on=deps,
                       reason=f"structured question (cues: {', '.join(cls.evidence.get('sql', [])[:3]) or 'enterprise data'})"))
            data_nodes.append("sql")
        if cls.data_need in ("rag", "both"):
            g.add(Node(id="retrieve", kind=NodeKind.RETRIEVE, depends_on=deps,
                       params={"top_k": self.cfg["retrieval_top_k"]},
                       reason=("documents searched alongside SQL: they often hold figures the tables lack" if widened
                               else "needs company knowledge-base text" if cls.is_enterprise else "refers to documents")))
            data_nodes.append("retrieve")
        if cls.data_need == "none":
            g.skip(NodeKind.SQL, "no company data needed")
            g.skip(NodeKind.RETRIEVE, "general question; retrieval would add cost without evidence value")
        elif cls.data_need == "sql":
            g.skip(NodeKind.RETRIEVE, "answer is in structured tables; SQL is cheaper and exact")
        elif cls.data_need == "rag":
            g.skip(NodeKind.SQL, "no aggregation or filtering over tables needed")

        tool_nodes: list[str] = []
        if cls.needs_calculator:
            g.add(Node(id="calculator", kind=NodeKind.TOOL, depends_on=deps, params={"tool": "calculator"},
                       reason="arithmetic detected; computed exactly instead of by the model"))
            tool_nodes.append("calculator")
        if cls.needs_web:
            g.add(Node(id="web_search", kind=NodeKind.TOOL, depends_on=deps, params={"tool": "web_search"},
                       reason="question needs current external information"))
            tool_nodes.append("web_search")

        # how hard the model should think: reasoning models get a low effort on easy questions (faster, fewer tokens)
        effort = None
        if self.specs[role].reasoning_effort:
            low_below = float(self.cfg.get("low_effort_below", 0.25))
            effort = "low" if cx.score < low_below and cls.severity != Severity.CRITICAL else "medium"
            reasons.append(f"reasoning effort {effort} (complexity {cx.score:.2f} {'<' if effort == 'low' else '≥'} {low_below})")
        g.add(Node(id=f"model_{role}", kind=NodeKind.MODEL, depends_on=deps + data_nodes + tool_nodes,
                   params={"role": role, "model": self.specs[role].display_name, **({"effort": effort} if effort else {})},
                   reason="; ".join(reasons)))
        last = f"model_{role}"
        if cls.needs_code_exec:
            g.add(Node(id="code_exec", kind=NodeKind.TOOL, depends_on=[last], params={"tool": "code_exec"},
                       reason="the request asks for runnable/tested code"))
            last = "code_exec"
        elif not tool_nodes:
            g.skip(NodeKind.TOOL, "no tool needed")
        if want_verify:
            g.add(Node(id="verify", kind=NodeKind.VERIFY, depends_on=[last], params={"role": "verifier"},
                       reason=f"severity {cls.severity.value if cls.severity else '?'} / complexity {cx.score:.2f} → independent check"))
            last = "verify"
        else:
            g.skip(NodeKind.VERIFY, "low risk and low complexity; confidence check is enough")
        g.add(Node(id="confidence", kind=NodeKind.CONFIDENCE, depends_on=[last],
                   reason="score the answer from independent signals"))
        g.add(Node(id="final", kind=NodeKind.FINAL, depends_on=["confidence"], reason="compose answer with citations"))
        g.skip(NodeKind.ESCALATE, "only added at runtime if confidence is too low")

        est_tokens = inp + out + (v_in + v_out if want_verify else 0)
        return PlanResult(
            graph=g,
            decision=RoutingDecision(
                policy="adaptive", selected_role=role, selected_model=self.specs[role].display_name,
                reasons=reasons, estimated_cost_usd=round(plan_cost(role, want_verify), 6),
                estimated_tokens=est_tokens, complexity=cx.score,
                severity=cls.severity.value if cls.severity else "unknown", drivers=cx.top_drivers(),
            ),
        )

    def _add_front(self, g: ExecutionGraph, cls: Classification, cx: ComplexityResult, modal: dict[str, Any] | None = None) -> None:
        modal = modal or {}
        front: list[str] = []
        t = modal.get("transcript")
        if t:
            # speech was turned into text before anything else read the question
            g.add(Node(id="transcribe", kind=NodeKind.TRANSCRIBE, status=NodeStatus.DONE, params={"role": t.get("role"), "model": t.get("model")},
                       reason=t["reason"], output={"text": t["text"], "latency_ms": t.get("latency_ms"), "source": t.get("source")}))
            front = ["transcribe"]
        else:
            g.skip(NodeKind.TRANSCRIBE, modal.get("audio_skipped") or "typed question; no speech to transcribe")
        g.add(Node(id="classify", kind=NodeKind.CLASSIFY, reason="identify task type, data needs and risk", depends_on=front,
                   status=NodeStatus.DONE, output={"summary": cls.explain(), "task_scores": cls.task_scores}))
        g.add(Node(id="complexity", kind=NodeKind.COMPLEXITY, depends_on=["classify"],
                   reason="estimate difficulty to size the model", status=NodeStatus.DONE,
                   output={"score": cx.score, "drivers": cx.top_drivers(), "features": cx.features}))

    def _add_vision(self, g: ExecutionGraph, modal: dict[str, Any] | None, deps: list[str], fixed: bool = False) -> list[str]:
        """An attached image is read by a vision model first; its description becomes evidence. Returns the node ids added."""
        images = (modal or {}).get("images") or []
        if not images:
            g.skip(NodeKind.VISION, "no image attached; text-only route")
            return []
        if "vision" not in self.available:
            g.skip(NodeKind.VISION, f"{len(images)} image(s) attached but no vision model is configured (NR_MODEL_VISION)")
            return []
        g.add(Node(id="vision", kind=NodeKind.VISION, depends_on=deps,
                   params={"role": "vision", "model": self.specs["vision"].display_name, "images": len(images)},
                   reason=("fixed pipeline: images always go through the vision model" if fixed else
                           f"{len(images)} image(s) attached → a vision model reads them first; its description and the exact "
                           "text it transcribes become evidence for the answering model")))
        return ["vision"]

    def _plan_fixed(self, query: str, cls: Classification, cx: ComplexityResult, modal: dict[str, Any] | None = None) -> PlanResult:
        """Architecture A: the same pipeline for every request."""
        g = ExecutionGraph()
        self._add_front(g, cls, cx, modal)
        g.add(Node(id="sql", kind=NodeKind.SQL, depends_on=["complexity"], reason="fixed pipeline: always query the database"))
        g.add(Node(id="retrieve", kind=NodeKind.RETRIEVE, depends_on=["complexity"],
                   params={"top_k": self.cfg["retrieval_top_k"]}, reason="fixed pipeline: always retrieve"))
        vis = self._add_vision(g, modal, ["complexity"], fixed=True)
        role = "t3"
        g.add(Node(id="model_t3", kind=NodeKind.MODEL, depends_on=["sql", "retrieve"] + vis,
                   params={"role": role, "model": self.specs[role].display_name},
                   reason="fixed pipeline: always the most capable model"))
        last = "model_t3"
        if "verifier" in self.available:
            g.add(Node(id="verify", kind=NodeKind.VERIFY, depends_on=[last], params={"role": "verifier"},
                       reason="fixed pipeline: always verify"))
            last = "verify"
        g.add(Node(id="confidence", kind=NodeKind.CONFIDENCE, depends_on=[last], reason="score the answer"))
        g.add(Node(id="final", kind=NodeKind.FINAL, depends_on=["confidence"], reason="compose answer"))
        g.skip(NodeKind.ESCALATE, "fixed pipeline never escalates")
        inp, out = self.est_model_tokens(cls.model_copy(update={"data_need": "both"}), query)
        cost = self.est_cost(role, inp, out) + (self.est_cost("verifier", inp + out, 60) if "verifier" in self.available else 0)
        return PlanResult(
            graph=g,
            decision=RoutingDecision(
                policy="fixed", selected_role=role, selected_model=self.specs[role].display_name,
                reasons=["fixed pipeline: SQL + RAG + T3 + verifier for every request"],
                estimated_cost_usd=round(cost, 6), estimated_tokens=inp + out, complexity=cx.score,
                severity=cls.severity.value if cls.severity else "unknown",
            ),
        )
