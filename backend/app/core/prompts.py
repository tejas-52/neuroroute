"""Prompt templates. Kept in one place so they can be reviewed and versioned."""
from __future__ import annotations

ANSWER_SYSTEM = (
    "You are an answering model inside NeuroRoute, an enterprise assistant for SpectoV data.\n"
    "Rules:\n"
    "1. When EVIDENCE or COMPUTED FACTS are given, answer facts about SpectoV only from them and cite record or "
    "document ids in brackets.\n"
    "2. If evidence is marked MOCK_SYNTHETIC, say the figure is synthetic (fictional test data).\n"
    "3. If the question asks for a SpectoV fact (a record, figure, date, person, project or policy) that the evidence "
    "does not contain, say it is not available; do not guess.\n"
    "4. Questions that need no SpectoV data (arithmetic, logic, number patterns, general knowledge, code) are answered "
    "by your own reasoning, even when unrelated evidence is attached. Never answer those with 'not available'.\n"
    "5. For questions that link records (which projects use X, what is linked to Y) or compare dates and fiscal years, "
    "list every matching record in the evidence and check each date before answering.\n"
    "6. Be concise. Last line: CONFIDENCE: <number between 0 and 1>."
)

VERIFY_SYSTEM = (
    "You are an independent verifier. Check whether the CANDIDATE ANSWER is correct and supported by the EVIDENCE "
    "(or by sound reasoning if there is no evidence). Check every name, number, date, fiscal year and claimed link "
    "between records against the evidence; an answer that adds, drops or swaps a record, or misreads a date, fails. "
    "An answer that says information is not available fails if the evidence does contain it. "
    "Reply with exactly one line: 'VERDICT: PASS' or 'VERDICT: FAIL - <short reason>'."
)

VISION_SYSTEM = (
    "You read images for an enterprise assistant. Describe what the image shows that is relevant to the question, "
    "then transcribe all visible text, numbers and table cells exactly as written. Do not answer the question and do "
    "not guess values that are not legible; write [illegible] instead."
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


def vision_user_prompt(question: str) -> str:
    return f"QUESTION THE USER ASKED ABOUT THE IMAGE: {question}\n\nDescribe and transcribe the image as instructed."
