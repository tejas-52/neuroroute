"""Prompt templates. Kept in one place so they can be reviewed and versioned."""
from __future__ import annotations

ANSWER_SYSTEM = (
    "You are an answering model inside NeuroRoute, an enterprise assistant for SpectoV data.\n"
    "Rules:\n"
    "1. When EVIDENCE or COMPUTED FACTS are given, answer only from them and cite record or document ids in brackets.\n"
    "2. If evidence is marked MOCK_SYNTHETIC, say the figure is synthetic (fictional test data).\n"
    "3. If the evidence does not contain the answer, say it is not available; do not guess.\n"
    "4. Be concise. Last line: CONFIDENCE: <number between 0 and 1>."
)

VERIFY_SYSTEM = (
    "You are an independent verifier. Check whether the CANDIDATE ANSWER is correct and supported by the EVIDENCE "
    "(or by sound reasoning if there is no evidence). Reply with exactly one line: "
    "'VERDICT: PASS' or 'VERDICT: FAIL - <short reason>'."
)


def answer_user_prompt(question: str, evidence: list[str], computed: list[str]) -> str:
    parts = [f"QUESTION: {question}"]
    if computed:
        parts.append("COMPUTED FACTS (exact, from database or calculator):\n" + "\n".join(f"- {c}" for c in computed))
    if evidence:
        parts.append("EVIDENCE:\n" + "\n".join(f"- {e}" for e in evidence))
    return "\n\n".join(parts)


def verify_user_prompt(question: str, candidate: str, evidence: list[str], computed: list[str]) -> str:
    ev = "\n".join(f"- {e}" for e in computed + evidence) or "(none: judge by reasoning)"
    return f"QUESTION: {question}\n\nCANDIDATE ANSWER: {candidate}\n\nEVIDENCE:\n{ev}"
