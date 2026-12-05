"""Dynamic graph executor.

Runs a per-request `ExecutionGraph`: every node whose dependencies are finished runs,
independent nodes run concurrently (e.g. SQL and retrieval), and the confidence node
can insert new nodes (verification, escalation) into the live graph. Each node is
time-limited, budget-checked and traced.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.core import prompts
from app.core.budget import BudgetTracker
from app.core.classifier import Classification
from app.core.complexity import ComplexityResult
from app.core.confidence import ConfidenceEngine, tier_prior
from app.core.data_services import DataServices
from app.core.escalation import EscalationEngine
from app.core.planner import Planner
from app.models.base import ChatMessage, GenRequest, GenResult, ModelError
from app.models.registry import ModelRegistry
from app.schemas.graph import ExecutionGraph, Node, NodeKind, NodeStatus
from app.schemas.query import Citation

_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD_RE = re.compile(r"[a-z][a-z\-]{3,}")
# questions whose answer is computed from the looked-up values rather than being one of them
_DERIVED_RE = re.compile(r"\b(change[ds]?|differen\w*|grow\w*|growth|increase[ds]?|decrease[ds]?|declin\w*|percent\w*|"
                         r"ratio|combined|sum of|in total|altogether|how much more|how many more|compared? (to|with))\b", re.I)
_VERDICT_RE = re.compile(r"VERDICT\W{0,3}\s*[:=-]?\s*\W{0,3}(PASS|FAIL)", re.I)
_NOT_AVAILABLE_RE = re.compile(r"not available|cannot (be )?determin|no (information|data)|insufficient|not (in|found in) the (data|evidence)|could not find", re.I)


class NodeSkipped(Exception):
    """Raised by a handler to mark its node as skipped with a reason."""


@dataclass
class Candidate:
    node_id: str
    role: str
    tier: int
    text: str
    self_confidence: float | None
    verified: bool | None = None
    verify_attempted: bool = False  # a verify step ran (even if it failed): never retry it in a loop
    truncated: bool = False
    confidence: float | None = None
    confidence_detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunContext:
    query: str
    cls: Classification
    cx: ComplexityResult
    budget: BudgetTracker
    settings: Settings
    registry: ModelRegistry
    data: DataServices
    planner: Planner
    confidence: ConfidenceEngine
    escalation: EscalationEngine
    policy: str = "adaptive"
    sim_hints: dict[str, Any] = field(default_factory=dict)
    images: list[str] = field(default_factory=list)   # data: URLs of attached images, read by the vision node
    evidence: list[str] = field(default_factory=list)
    computed: list[str] = field(default_factory=list)
    draft_answer: str | None = None
    citations: dict[str, Citation] = field(default_factory=dict)
    retrieval_scores: list[float] = field(default_factory=list)
    data_attempted: bool = False
    candidates: list[Candidate] = field(default_factory=list)
    used_roles: set[str] = field(default_factory=set)
    escalations: int = 0
    decisions: list[dict[str, Any]] = field(default_factory=list)
    model_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    final_answer: str | None = None
    final_confidence: float | None = None
    final_candidate: Candidate | None = None
    counter: int = 0

    def next_id(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}_{self.counter}"

    def evidence_text(self) -> str:
        return "\n".join(self.computed + self.evidence)


Handler = Callable[[Node, ExecutionGraph, RunContext], Awaitable[dict[str, Any]]]


# --------------------------------------------------------------------------- helpers
def _model_messages(ctx: RunContext) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=prompts.ANSWER_SYSTEM),
        ChatMessage(role="user", content=prompts.answer_user_prompt(ctx.query, ctx.evidence, ctx.computed)),
    ]


def _record_call(ctx: RunContext, node: Node, result: GenResult | None, role: str, error: str | None = None) -> None:
    spec = ctx.registry.specs[role]
    ctx.model_calls.append(
        {
            "node_id": node.id,
            "role": role,
            "tier": spec.tier,
            "provider": result.provider if result else ctx.registry.provider_mode.replace("real", "nebius"),
            "model_id": result.model_id if result else (spec.model_id or f"mock-{role}"),
            "input_tokens": result.input_tokens if result else 0,
            "output_tokens": result.output_tokens if result else 0,
            "cost_usd": result.cost_usd if result else 0.0,
            "latency_ms": result.latency_ms if result else 0.0,
            "latency_simulated": result.latency_simulated if result else False,
            "ok": result is not None,
            "error": error,
        }
    )
    if result:
        ctx.budget.charge(result.cost_usd, result.input_tokens + result.output_tokens, result.latency_ms)


async def _call_model(node: Node, ctx: RunContext, role: str, request: GenRequest) -> GenResult:
    provider = ctx.registry.get(role)
    spec = ctx.registry.specs[role]
    est_in = sum(len(m.content) for m in request.messages) // 4 + 1
    est_out = request.max_tokens or ctx.planner.cfg["estimates"]["output_tokens"]
    ok, why = ctx.budget.can_afford(spec.cost_usd(est_in, est_out), est_in + est_out,
                                    use_reserve=node.params.get("use_reserve", False))
    if not ok:
        ctx.budget.mark_exhausted(why)
        raise NodeSkipped(f"budget: {why}")
    try:
        result = await provider.generate(request)
    except ModelError as e:
        _record_call(ctx, node, None, role, error=f"{type(e).__name__}: {e}")
        raise
    _record_call(ctx, node, result, role)
    return result


def _key_numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _NUM_RE.findall(text)}


_CTX_NORM_RE = re.compile(r"[^a-z0-9%.]+")
_CTX_STOP = {"of", "the", "a", "an", "per", "in", "is", "are", "for", "to", "and", "at", "on", "by", "up"}


def _norm_ctx(text: str) -> str:
    """Lower-case, hyphens and punctuation to spaces, plural 's' dropped: '6-month' == '6 months'."""
    words = [w.strip(".") for w in _CTX_NORM_RE.sub(" ", text.lower().replace(",", "")).split()]
    words = [w for w in words if w and w not in _CTX_STOP]
    return " " + " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words) + " "


def _number_contexts(text: str) -> list[tuple[str, str, str]]:
    """(number, number + next word, number + next two words) for each number in the text."""
    words = _norm_ctx(text).split()
    out = []
    for i, w in enumerate(words):
        if _NUM_RE.fullmatch(w.rstrip("%.")) or (w.rstrip("%.") and w.rstrip("%.")[0].isdigit() and _NUM_RE.match(w)):
            out.append((w.rstrip("."), " ".join(words[i:i + 2]), " ".join(words[i:i + 3])))
    return out


def evidence_support(candidate: str, evidence: str) -> float | None:
    """How much of the answer the evidence backs. A number counts fully only if it appears with the same
    following words ("6 month probation"), so a changed figure that happens to occur elsewhere in the
    evidence ("7 days") no longer passes as supported."""
    if not evidence.strip():
        return None
    nums = _key_numbers(candidate)
    if nums:
        ev = _norm_ctx(evidence)
        ev_nums = _key_numbers(evidence)
        ctxs = _number_contexts(candidate)
        if not ctxs:
            return sum(n in ev_nums for n in nums) / len(nums)
        score = 0.0
        for n, two, three in ctxs:
            if f" {three} " in ev:
                score += 1.0
            elif f" {two} " in ev and len(two.split()) > 1:
                score += 0.85
            elif n.replace(",", "").rstrip("%") in ev_nums:
                score += 0.5
        return score / len(ctxs)
    words = set(_WORD_RE.findall(candidate.lower()))
    if not words:
        return 0.5
    ev_words = set(_WORD_RE.findall(evidence.lower()))
    return min(1.0, 1.3 * len(words & ev_words) / len(words))


def check_pass(candidate: str, ctx: RunContext) -> float | None:
    """Deterministic check: does the answer contain the exactly computed values?"""
    if not ctx.draft_answer:
        return None
    want = _key_numbers(ctx.draft_answer)
    if not want:
        return 1.0 if ctx.draft_answer.lower()[:40] in candidate.lower() else None
    have = _key_numbers(candidate)
    return 1.0 if want <= have else 0.0


# --------------------------------------------------------------------------- handlers
async def handle_sql(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    ctx.data_attempted = True
    res = await ctx.data.sql(ctx.query)
    ctx.tool_calls.append({"node_id": node.id, "tool": "sql", "ok": res.ok, "error": res.error,
                           "detail": {"sql": res.sql, "template": res.template, "rows": len(res.rows)}})
    if not res.ok:
        if not any(n.kind == NodeKind.RETRIEVE for n in graph.nodes.values()):
            # dynamic fallback: no structured answer, so look in the knowledge base instead
            graph.insert_after(node.id, [Node(
                id=f"retrieve_fallback_{len(graph.nodes)}", kind=NodeKind.RETRIEVE,
                params={"top_k": int(ctx.planner.cfg.get("retrieval_top_k", 5))},
                reason=f"SQL could not answer ({res.error}); falling back to knowledge-base retrieval")])
        raise NodeSkipped(f"SQL unavailable: {res.error}")
    derived = bool(_DERIVED_RE.search(ctx.query)) and not _DERIVED_RE.search(res.answer_text or "")
    if res.answer_text and (res.context_only or derived):
        # a record card, or the raw values behind a question that asks for something derived from them
        # (a change, a growth rate, a sum): evidence to reason over, not the answer, and no hard check
        ctx.evidence.append(f"[SQL {res.template}] {res.answer_text}")
    elif res.answer_text:
        ctx.computed.append(res.answer_text)
        ctx.draft_answer = res.answer_text
    for rid in res.record_ids:
        status = res.data_statuses.get(rid, "UNKNOWN")
        ctx.citations.setdefault(rid, Citation(source_id=rid, data_status=status))
    return {"sql": res.sql, "template": res.template, "rows": len(res.rows), "answer": res.answer_text,
            "record_ids": res.record_ids[:20]}


async def handle_retrieve(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    ctx.data_attempted = True
    chunks = await ctx.data.retrieve(ctx.query, int(node.params.get("top_k", 5)))
    ctx.tool_calls.append({"node_id": node.id, "tool": "retrieve", "ok": bool(chunks), "error": None,
                           "detail": {"hits": len(chunks)}})
    if not chunks:
        raise NodeSkipped("retrieval returned no documents")
    for c in chunks:
        ctx.evidence.append(f"[{c.document_id} | {c.data_status}] {c.text}")
        ctx.retrieval_scores.append(c.score)
        ctx.citations.setdefault(c.document_id, Citation(source_id=c.document_id, title=c.title,
                                                          data_status=c.data_status, score=round(c.score, 4)))
    return {"documents": [{"id": c.document_id, "chunk": c.chunk_id, "score": round(c.score, 4),
                           "data_status": c.data_status} for c in chunks]}


async def handle_tool(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    tool = node.params["tool"]
    context: dict[str, Any] = {}
    if tool == "code_exec":
        context["code"] = ctx.candidates[-1].text if ctx.candidates else ""
    res = await ctx.data.run_tool(tool, ctx.query, context)
    ctx.tool_calls.append({"node_id": node.id, "tool": tool, "ok": res.ok, "error": res.error, "detail": res.detail})
    if not res.ok:
        raise NodeSkipped(f"{tool} failed: {res.error}")
    if tool == "calculator":
        ctx.computed.append(res.output)
        if res.detail.get("is_final_answer"):
            ctx.draft_answer = ctx.draft_answer or res.output  # the result is the answer: use it as a hard check
    elif tool == "code_exec":
        node.params["checked"] = ctx.candidates[-1].node_id if ctx.candidates else None
        if not res.value:
            node.params["tests_passed"] = False  # the code crashed or an assert failed: a real failure
        elif res.detail.get("has_tests"):
            node.params["tests_passed"] = True
        else:
            node.params["tests_passed"] = None  # it ran, but nothing was asserted: no evidence it is right
            ctx.notes.append("code ran without errors but has no tests; not counted as a passed check")
    else:
        ctx.evidence.append(f"[{tool}] {res.output}")
    return {"output": res.output[:2000], "detail": res.detail}


async def handle_model(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    role = node.params["role"]
    ctx.used_roles.add(role)
    md = {"complexity": ctx.cx.score, "task": ctx.cls.primary_task.value, **ctx.sim_hints}
    if ctx.draft_answer:
        md["draft_answer"] = ctx.draft_answer
    if ctx.sim_hints.get("evidence_ids"):
        # benchmark simulation only: did the pipeline actually surface the evidence this question needs?
        text = ctx.evidence_text()
        md["evidence_hit"] = any(e in ctx.citations or e.split("-C")[0] in ctx.citations or e in text
                                 for e in ctx.sim_hints["evidence_ids"])
    req = GenRequest(messages=_model_messages(ctx), metadata=md, reasoning_effort=node.params.get("effort"))
    result = await _call_model(node, ctx, role, req)
    cand = Candidate(node_id=node.id, role=role, tier=result.tier, text=result.text,
                     self_confidence=result.self_confidence, truncated=result.truncated)
    ctx.candidates.append(cand)
    return {"model": result.model_id, "answer": result.text[:2000], "tokens_in": result.input_tokens,
            "tokens_out": result.output_tokens, "cost_usd": round(result.cost_usd, 6),
            "latency_ms": round(result.latency_ms, 1), "self_confidence": result.self_confidence,
            **({"effort": node.params["effort"]} if node.params.get("effort") else {})}


async def handle_vision(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    """Read the attached image(s) with a vision model. The description is evidence, never the answer itself."""
    if not ctx.images:
        raise NodeSkipped("no image data")
    req = GenRequest(
        messages=[ChatMessage(role="system", content=prompts.VISION_SYSTEM),
                  ChatMessage(role="user", content=prompts.vision_user_prompt(ctx.query))],
        images=ctx.images, metadata={"purpose": "vision", "complexity": ctx.cx.score}, temperature=0.0)
    result = await _call_model(node, ctx, "vision", req)
    ctx.used_roles.add("vision")
    ctx.evidence.insert(0, f"[IMAGE | read by {ctx.registry.specs['vision'].display_name}] {result.text}")
    return {"model": result.model_id, "description": result.text[:2000], "images": len(ctx.images),
            "tokens_in": result.input_tokens, "tokens_out": result.output_tokens,
            "cost_usd": round(result.cost_usd, 6), "latency_ms": round(result.latency_ms, 1)}


async def handle_verify(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    if not ctx.candidates:
        raise NodeSkipped("no candidate answer to verify")
    cand = ctx.candidates[-1]
    cand.verify_attempted = True
    role = verifier_role_for(cand.role, ctx)
    node.params["role"] = role
    md = {"purpose": "verify", "candidate": cand.text, "complexity": ctx.cx.score, **ctx.sim_hints}
    if ctx.draft_answer:
        md["draft_answer"] = ctx.draft_answer
    req = GenRequest(
        messages=[ChatMessage(role="system", content=prompts.VERIFY_SYSTEM),
                  ChatMessage(role="user", content=prompts.verify_user_prompt(ctx.query, cand.text, ctx.evidence, ctx.computed))],
        # the role's own output limit: reasoning verifiers need room to think before the one-line verdict
        max_tokens=ctx.registry.specs[role].max_output_tokens, temperature=0.0, metadata=md,
    )
    result = await _call_model(node, ctx, role, req)
    verdict = parse_verdict(result.text)
    if verdict is None:
        ctx.notes.append(f"{node.id}: verifier reply had no VERDICT line; ignored")
        return {"verdict": "UNPARSEABLE", "raw": result.text[:300], "checked": cand.node_id}
    cand.verified = verdict
    return {"verdict": "PASS" if verdict else "FAIL", "raw": result.text[:300], "checked": cand.node_id}


def parse_verdict(text: str) -> bool | None:
    """The verifier's last VERDICT line, tolerant of markdown and preambles ("**Verdict:** PASS")."""
    hits = _VERDICT_RE.findall(text)
    if not hits:
        return None
    return hits[-1].upper() == "PASS"


async def handle_confidence(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    # score the newest answer, but only if the latest model step actually produced it
    model_nodes = [n for n in graph.nodes.values() if n.kind == NodeKind.MODEL and n.status != NodeStatus.PENDING]
    last_model = model_nodes[-1] if model_nodes else None
    cand = None
    if ctx.candidates and last_model is not None and last_model.status == NodeStatus.DONE \
            and ctx.candidates[-1].node_id == last_model.id:
        cand = ctx.candidates[-1]
    if cand is None:
        signals: dict[str, float | None] = {}
        conf_score = 0.0
        detail: dict[str, Any] = {"reason": "no new answer to score (model failed or was skipped)"}
        current_role = _planned_role(graph)  # the model node that failed or was skipped
    else:
        ev = ctx.evidence_text()
        # only the code check of *this* answer counts (an escalated answer was not executed)
        code_ok = next((n.params.get("tests_passed") for n in graph.nodes.values()
                        if n.params.get("tool") == "code_exec" and n.status == NodeStatus.DONE
                        and n.params.get("checked") == cand.node_id), None)
        policy = None
        says_unavailable = bool(_NOT_AVAILABLE_RE.search(cand.text))
        if ctx.cls.data_need != "none" and ctx.data_attempted and not ev.strip():
            policy = 1.0 if says_unavailable else 0.2  # no evidence: the right answer is "not available"
        elif says_unavailable and ev.strip():
            # evidence was found, yet the model says there is nothing: most often a weak model that
            # failed to read it. Push it toward escalation so a stronger model reads the same evidence.
            policy = 0.1
        elif ctx.cls.data_need == "none" and says_unavailable:
            policy = 0.2  # a general question answered with a non-answer
        signals = {
            "self_report": cand.self_confidence,
            "tier_prior": tier_prior(cand.tier, ctx.cx.score),
            "evidence_support": evidence_support(cand.text, ev),
            "retrieval_rel": (sum(ctx.retrieval_scores) / len(ctx.retrieval_scores)) if ctx.retrieval_scores else None,
            "check_pass": (1.0 if code_ok else 0.0) if code_ok is not None else check_pass(cand.text, ctx),
            "verifier": None if cand.verified is None else float(cand.verified),
            "policy": policy,
        }
        res = ctx.confidence.score(signals)
        detail = res.model_dump()
        conf_score = res.score
        corroborated = any(signals.get(k) is not None for k in ("verifier", "check_pass", "evidence_support", "retrieval_rel"))
        if not corroborated:
            # only the model's own view and the tier prior back this answer: never accept it outright,
            # whatever calibration says (the engine's raw cap can be lifted by the calibration map)
            conf_score = min(conf_score, max(0.0, ctx.escalation.high - 0.01))
            detail["uncorroborated_cap"] = conf_score
        if cand.truncated:
            # an answer cut off by the token limit is incomplete by definition: below the escalate line
            conf_score = min(conf_score, max(0.0, ctx.escalation.low - 0.05))
            detail["truncated_cap"] = conf_score
        cand.confidence = conf_score
        cand.confidence_detail = detail
        current_role = cand.role

    est_in, est_out = ctx.planner.est_model_tokens(ctx.cls, ctx.query)
    next_role = ctx.registry.next_role(current_role) if current_role in ctx.registry.specs else None
    if ctx.policy == "fixed":
        decision_action, reason = "accept", "fixed pipeline: no escalation"
        decision_next = None
    else:
        d = ctx.escalation.decide(
            confidence=conf_score,
            current_role=current_role,
            next_role=next_role,
            escalations_done=ctx.escalations,
            used_roles=ctx.used_roles,
            verified=(cand.verified is not None or cand.verify_attempted) if cand else True,
            verifier_available=ctx.registry.has("verifier") and cand is not None,
            budget=ctx.budget,
            est_next_usd=ctx.planner.est_cost(next_role, est_in, est_out) if next_role else 0.0,
            est_next_tokens=est_in + est_out,
            est_verify_usd=ctx.planner.est_cost("verifier", est_in + est_out, 60) if ctx.registry.has("verifier") else 0.0,
            est_verify_tokens=est_in + est_out + 60,
            est_next_ms=ctx.planner.est_ms(next_role) if next_role else 0.0,
            est_verify_ms=ctx.planner.est_ms("verifier"),
        )
        decision_action, reason, decision_next = d.action, d.reason, d.next_role

    ctx.decisions.append({"node_id": node.id, "confidence": conf_score, "action": decision_action, "reason": reason})
    if decision_action == "verify":
        vid, cid = ctx.next_id("verify"), ctx.next_id("confidence")
        graph.insert_after(node.id, [
            Node(id=vid, kind=NodeKind.VERIFY, params={"role": "verifier"}, reason=reason),
            Node(id=cid, kind=NodeKind.CONFIDENCE, reason="re-score after verification"),
        ])
    elif decision_action == "escalate" and decision_next:
        ctx.escalations += 1
        eid, mid, cid = ctx.next_id("escalate"), f"model_{decision_next}", ctx.next_id("confidence")
        if mid in graph.nodes:
            mid = ctx.next_id(mid)
        chain = [
            Node(id=eid, kind=NodeKind.ESCALATE, reason=reason, params={"from": current_role, "to": decision_next}),
            Node(id=mid, kind=NodeKind.MODEL, params={"role": decision_next, "model": ctx.registry.specs[decision_next].display_name},
                 reason=f"escalated from {current_role}"),
        ]
        if ctx.cx.score >= 0.5 and ctx.registry.has("verifier"):
            chain.append(Node(id=ctx.next_id("verify"), kind=NodeKind.VERIFY, params={"role": "verifier"},
                              reason="escalated answer on a complex task → independent check"))
        chain.append(Node(id=cid, kind=NodeKind.CONFIDENCE, reason="score the escalated answer"))
        graph.insert_after(node.id, chain)
    return {"confidence": conf_score, "action": decision_action, "reason": reason, **({"detail": detail} if detail else {})}


def verifier_role_for(answer_role: str, ctx: RunContext) -> str:
    """Cheapest model that is at least as capable and from a *different family* than the answer's model.

    Independence matters more than size: a light Llama answer is checked by the medium
    model, while medium/advanced answers go to the dedicated verifier.
    """
    specs = ctx.registry.specs
    a = specs[answer_role]
    options = [
        r for r in ("t2", "verifier", "t3")
        if ctx.registry.has(r) and r != answer_role and specs[r].family != a.family and specs[r].tier >= a.tier
    ]
    if not options:
        return "verifier"
    return min(options, key=lambda r: specs[r].price_out_per_m)


def _planned_role(graph: ExecutionGraph) -> str:
    models = [n for n in graph.nodes.values() if n.kind == NodeKind.MODEL]
    return models[-1].params["role"] if models else "t1"


async def handle_escalate(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    return {"from": node.params.get("from"), "to": node.params.get("to")}


SYNTHETIC_NOTE = ("Note: the sources include MOCK_SYNTHETIC SpectoV records (fictional data created for NeuroRoute testing). "
                  "Treat any figure from them as synthetic, not verified company information.")
_RECORD_ID_RE = re.compile(r"\b(?:PRD|PROJ|DOC|FIN|EMP|ESG|GOV|CO|CUST|SALE|TCK|EXP|OPS|DEPT|ALLOC|HR|SUP|LVB|LVR|CLM|REV|HRP|PLAN)-[A-Z0-9][A-Z0-9_\-]*\b")
VERIFY_NOTE = "Publicly reported values should be checked against the primary source (e.g. the MCA portal)."


async def handle_final(node: Node, graph: ExecutionGraph, ctx: RunContext) -> dict[str, Any]:
    scored = [c for c in ctx.candidates if c.confidence is not None]
    if not scored and ctx.candidates:
        scored = ctx.candidates
    if not scored:
        ctx.final_answer = None
        ctx.final_confidence = 0.0
        return {"answer": None, "reason": "no model produced an answer"}
    # prefer the most recent among the best-scoring answers (escalated answers win ties)
    best = max(enumerate(scored), key=lambda ic: ((ic[1].confidence or 0.0), ic[0]))[1]
    text = best.text
    # record ids the answer mentions that appear in the evidence become citations too
    for line in ctx.evidence:
        m = re.match(r"\[([^|\]]+)\|\s*([A-Z_]+)\]", line)
        status = m.group(2) if m else "UNKNOWN"
        for rid in set(_RECORD_ID_RE.findall(line)) & set(_RECORD_ID_RE.findall(text)):
            ctx.citations.setdefault(rid, Citation(source_id=rid, data_status=status))
    statuses = {c.data_status for c in ctx.citations.values()}
    if "MOCK_SYNTHETIC" in statuses and "synthetic" not in text.lower():
        text += "\n\n" + SYNTHETIC_NOTE
    if "PUBLICLY_REPORTED" in statuses:
        text += "\n\n" + VERIFY_NOTE
    ctx.final_answer = text
    ctx.final_confidence = best.confidence
    ctx.final_candidate = best
    return {"from_node": best.node_id, "role": best.role, "confidence": best.confidence}


DEFAULT_HANDLERS: dict[NodeKind, Handler] = {
    NodeKind.SQL: handle_sql,
    NodeKind.RETRIEVE: handle_retrieve,
    NodeKind.TOOL: handle_tool,
    NodeKind.MODEL: handle_model,
    NodeKind.VISION: handle_vision,
    NodeKind.VERIFY: handle_verify,
    NodeKind.CONFIDENCE: handle_confidence,
    NodeKind.ESCALATE: handle_escalate,
    NodeKind.FINAL: handle_final,
}


class GraphExecutor:
    def __init__(self, handlers: dict[NodeKind, Handler] | None = None, max_nodes: int = 40) -> None:
        self.handlers = DEFAULT_HANDLERS | (handlers or {})
        self.max_nodes = max_nodes  # hard stop against runaway graphs

    async def run(self, graph: ExecutionGraph, ctx: RunContext) -> ExecutionGraph:
        while True:
            ready = graph.ready_nodes()
            if not ready:
                break
            if len(graph.nodes) > self.max_nodes:
                for n in ready:
                    n.status, n.error = NodeStatus.SKIPPED, "node limit reached"
                ctx.notes.append(f"execution stopped: graph exceeded {self.max_nodes} nodes")
                break
            await asyncio.gather(*(self._run_node(n, graph, ctx) for n in ready))
        return graph

    async def _run_node(self, node: Node, graph: ExecutionGraph, ctx: RunContext) -> None:
        node.status = NodeStatus.RUNNING
        node.started_ms = round(ctx.budget.elapsed_ms(), 2)
        always_run = node.kind in (NodeKind.CONFIDENCE, NodeKind.FINAL)
        try:
            if not always_run and ctx.budget.exhausted_reason:
                raise NodeSkipped(f"budget exhausted: {ctx.budget.exhausted_reason}")
            if not always_run and ctx.budget.remaining()["ms"] <= 0:
                ctx.budget.mark_exhausted("time budget used up")
                raise NodeSkipped("time budget used up")
            handler = self.handlers.get(node.kind)
            if handler is None:
                raise NodeSkipped(f"no handler for {node.kind.value}")
            timeout = self._timeout(node, ctx)
            node.output = await asyncio.wait_for(handler(node, graph, ctx), timeout=timeout)
            node.status = NodeStatus.DONE
        except NodeSkipped as e:
            node.status, node.error = NodeStatus.SKIPPED, str(e)
        except asyncio.TimeoutError:
            node.status, node.error = NodeStatus.FAILED, "timed out"
            ctx.notes.append(f"{node.id} timed out")
        except Exception as e:  # noqa: BLE001 - a node failure must not crash the request
            node.status, node.error = NodeStatus.FAILED, f"{type(e).__name__}: {e}"
            ctx.notes.append(f"{node.id} failed: {type(e).__name__}")
        node.ended_ms = round(ctx.budget.elapsed_ms(), 2)

    @staticmethod
    def _timeout(node: Node, ctx: RunContext) -> float:
        role = node.params.get("role")
        if role and role in ctx.registry.specs:
            return ctx.registry.specs[role].timeout_s * 3 + 5  # provider retries live inside
        return 30.0
