"""Input classifier: task type, data needs, tool needs and risk flags.

Rules first (fast, explainable). Every decision carries the cues that triggered it,
so the dashboard can say *why* a query was routed the way it was.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.core import text_features as tf


class TaskType(str, Enum):
    FACTUAL = "factual"
    MATH = "math"
    CODING = "coding"
    REASONING = "reasoning"
    SUMMARIZATION = "summarization"
    DOCUMENT = "document"
    ENTERPRISE_DATA = "enterprise_data"


class Severity(str, Enum):
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"
    CRITICAL = "critical"


DataNeed = Literal["sql", "rag", "both", "none"]


class Classification(BaseModel):
    primary_task: TaskType
    task_scores: dict[str, float]
    is_enterprise: bool
    data_need: DataNeed
    needs_calculator: bool
    needs_code_exec: bool
    needs_web: bool
    risk_flags: list[str] = Field(default_factory=list)
    evidence: dict[str, list[str]] = Field(default_factory=dict, description="cues behind each decision")
    severity: Severity | None = None  # set once complexity is known

    def explain(self) -> str:
        parts = [f"task={self.primary_task.value}", f"data={self.data_need}"]
        if self.needs_calculator:
            parts.append("calculator")
        if self.needs_code_exec:
            parts.append("code-exec")
        if self.risk_flags:
            parts.append("risk=" + ",".join(self.risk_flags))
        return "; ".join(parts)


# arithmetic like "12 * 7" or "100 - 3"; a bare hyphen in "2024-25" is not arithmetic
_ARITH_RE = re.compile(r"\d\s*[\+\*/×÷^]\s*\d|\d\s+-\s+\d")


class InputClassifier:
    def __init__(self, entities: dict[str, str] | None = None) -> None:
        self.set_entities(entities or {})

    def set_entities(self, entities: dict[str, str]) -> None:
        """Gazetteer of names the enterprise data knows (product/project/metric -> kind)."""
        self.entities = entities
        names = sorted(entities, key=len, reverse=True)
        self._entity_re = (re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(n) for n in names) + r")(?![a-z0-9])")
                           if names else None)

    def _entity_hits(self, query: str) -> list[str]:
        if self._entity_re is None:
            return []
        q = re.sub(r"\s+", " ", re.sub(r"[‘’'\"“”]", "", query.lower()))
        return list(dict.fromkeys(m.group(1) for m in self._entity_re.finditer(q)))

    def classify(self, query: str, extra_cues: dict[str, list[str]] | None = None) -> Classification:
        """extra_cues: desk-specific cue words added to the enterprise / sql / rag lists
        (a department desk knows that "leave balance" is company data, the general router does not)."""
        ev: dict[str, list[str]] = {}
        extra = extra_cues or {}

        def hits(name: str, patterns: list[str]) -> list[str]:
            h = tf.count_hits(query, patterns)
            if h:
                ev[name] = h
            return h

        enterprise = hits("enterprise", tf.ENTERPRISE + extra.get("enterprise", []))
        sql = hits("sql", tf.SQL_CUES + extra.get("sql", []))
        named = self._entity_hits(query)
        if named:
            # a product, project or metric the database knows by name: an exact record lookup
            ev["entity"] = [f"{n} ({self.entities[n]})" for n in named]
            enterprise = enterprise + named
            sql = sql + named
        rag = hits("rag", tf.RAG_CUES + extra.get("rag", []))
        coding = hits("coding", tf.CODING)
        math_ = hits("math", tf.MATH)
        reasoning = hits("reasoning", tf.REASONING)
        summ = hits("summarization", tf.SUMMARIZATION)
        doc = hits("document", tf.DOCUMENT)
        code_exec = hits("code_exec", tf.CODE_EXEC)
        web = hits("web", tf.WEB)

        is_enterprise = len(enterprise) >= 1 and not (coding and len(enterprise) < 2)
        if not is_enterprise and extra.get("default_enterprise") and not coding and not _ARITH_RE.search(query):
            # on a department desk, a question with no other signal is about that department's knowledge
            is_enterprise = True
            ev["enterprise"] = ["(department desk default)"]
        scores = {
            TaskType.CODING.value: 1.4 * len(coding),
            TaskType.MATH.value: 1.0 * len(math_) + (1.5 if _ARITH_RE.search(query) else 0),
            TaskType.REASONING.value: 0.9 * len(reasoning),
            TaskType.SUMMARIZATION.value: 1.2 * len(summ),
            TaskType.DOCUMENT.value: 0.9 * len(doc),
            TaskType.ENTERPRISE_DATA.value: (0.8 * len(enterprise) + 0.5 * len(sql)) if is_enterprise else 0.0,
            TaskType.FACTUAL.value: 0.5,
        }
        primary = TaskType(max(scores, key=lambda k: scores[k]))

        # data access decision
        data_need: DataNeed = "none"
        if is_enterprise:
            wants_sql = bool(sql)
            wants_rag = bool(rag) or bool(doc)
            if wants_sql and wants_rag:
                data_need = "both"
            elif wants_sql:
                data_need = "sql"
            else:
                data_need = "rag"  # enterprise lookups default to the knowledge base
        elif doc and not coding:
            data_need = "rag"

        risk: list[str] = []
        for flag, pats in tf.RISK.items():
            h = tf.count_hits(query, pats)
            if h:
                risk.append(flag)
                ev[f"risk:{flag}"] = h

        needs_calc = bool(_ARITH_RE.search(query)) or (primary == TaskType.MATH)
        return Classification(
            primary_task=primary,
            task_scores={k: round(v, 2) for k, v in scores.items()},
            is_enterprise=is_enterprise,
            data_need=data_need,
            needs_calculator=needs_calc,
            needs_code_exec=primary == TaskType.CODING and bool(code_exec),
            needs_web=bool(web) and not is_enterprise,
            risk_flags=risk,
            evidence=ev,
        )


def severity_for(complexity: float, risk_flags: list[str]) -> Severity:
    if risk_flags and complexity >= 0.25:
        return Severity.CRITICAL
    if complexity < 0.3:
        return Severity.SIMPLE
    if complexity < 0.55:
        return Severity.MODERATE
    return Severity.COMPLEX
