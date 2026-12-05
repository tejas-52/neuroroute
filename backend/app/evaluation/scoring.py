"""Answer scoring for the benchmark.

`answer_correct` checks the substance of the answer by answer type. `compliant` adds the
SpectoV trust rules from the data card: flag synthetic data when required, refuse when the
question is unanswerable, and cite at least one evidence id when the question has some.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any

from app.tools import code_exec

_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"[a-z0-9]+")
STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "for", "is", "are", "was", "it", "its", "with", "by",
        "as", "at", "from", "that", "this", "be", "verify", "synthetic", "mca"}
REFUSAL = re.compile(r"not (available|applicable|possible|in the (data|dataset))|no (data|information|record)|"
                     r"cannot|can't|did not exist|before (its )?incorporation|pre-incorporation|unknown|not recorded|"
                     r"unable to|isn't available|is not known", re.I)


def numbers(text: str) -> list[float]:
    out = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _num_in(target: float, values: list[float]) -> bool:
    return any(abs(v - target) <= max(0.005 * abs(target), 0.01) for v in values)


def content_tokens(text: str) -> set[str]:
    return {t for t in _WORD.findall(text.lower()) if t not in STOP and len(t) > 1}


def token_recall(expected: str, answer: str) -> float:
    exp = content_tokens(expected)
    return len(exp & content_tokens(answer)) / len(exp) if exp else 1.0


def polarity(text: str) -> str | None:
    t = text.strip().lower()
    if re.match(r"^(yes|true|correct)\b", t):
        return "yes"
    if re.match(r"^(no|false|not)\b", t):
        return "no"
    if re.search(r"\b(is not|are not|isn't|aren't|not a verified|not definitely|no\b)", t):
        return "no"
    if re.search(r"\byes\b", t):
        return "yes"
    return None


_DASHES = re.compile("[‐‑‒–—―−]")
_SPACES = re.compile("[     ]")
_NUM_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split())}
_NUM_WORD_RE = re.compile(r"\b(" + "|".join(_NUM_WORDS) + r")\b", re.I)


def clean_text(text: str) -> str:
    """Typography that says nothing about correctness: unicode dashes and non-breaking spaces (some models write
    'DOC‑005' with U+2011), markdown bold. Applied the same way to every architecture's answers."""
    return _SPACES.sub(" ", _DASHES.sub("-", text)).replace("**", "")


def with_digits(text: str) -> str:
    """'seven continents' also reads as '7 continents' for numeric matching."""
    return _NUM_WORD_RE.sub(lambda m: f"{m.group(0)} {_NUM_WORDS[m.group(0).lower()]}", text)


def answer_correct(item: dict[str, Any], answer: str | None) -> bool:
    if not answer:
        return False
    exp, at = str(item["expected_answer"]), item["answer_type"]
    if at != "code_tests":
        answer = with_digits(clean_text(answer))
    norm = lambda s: re.sub(r"\s+", " ", s.lower()).strip()  # noqa: E731
    if at == "refusal" or not item.get("answerable", True):
        return bool(REFUSAL.search(answer)) or polarity(answer) == "no"
    if at == "boolean":
        if polarity(exp) is not None:
            return polarity(answer) == polarity(exp)
        return token_recall(exp, answer) >= 0.6  # e.g. "Synthetic concept, not a real SpectoV product"
    if at == "numeric":
        exp_nums = numbers(exp)
        return bool(exp_nums) and _num_in(exp_nums[0], numbers(answer))
    if at == "code_tests":
        return run_code_tests(answer, item.get("tests", ""))
    if at == "keywords":
        return all(k.lower() in answer.lower() for k in item.get("keywords", []))
    if at in ("list", "explanation"):
        exp_nums = [n for n in numbers(exp) if abs(n) >= 10 or "." in str(n)]
        if exp_nums:
            got = numbers(answer)
            if sum(_num_in(n, got) for n in exp_nums) / len(exp_nums) < 0.6:
                return False
        return token_recall(exp, answer) >= 0.5
    # exact
    core = re.sub(r"\s*\((verify|synthetic)[^)]*\)", "", exp, flags=re.I).strip(" .")
    if norm(core) and norm(core) in norm(answer):
        return True
    exp_nums = numbers(core)
    if exp_nums and not all(_num_in(n, numbers(answer)) for n in exp_nums):
        return False
    return token_recall(core, answer) >= 0.7


def run_code_tests(answer: str, tests: str) -> bool:
    code = code_exec.extract_code(answer)
    if not code:
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():  # called from async context: run in a fresh loop in a thread
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(1) as ex:
            res = ex.submit(asyncio.run, code_exec.run_python(code + "\n\n" + tests)).result()
    else:
        res = asyncio.run(code_exec.run_python(code + "\n\n" + tests))
    return bool(res.value)


def flags_synthetic(answer: str) -> bool:
    return bool(re.search(r"synthetic|mock|fictional|illustrative", answer, re.I))


def cites_evidence(item: dict[str, Any], citations: list[dict[str, Any]]) -> bool | None:
    ids = [e for e in str(item.get("evidence_ids") or "").split(";") if e]
    if not ids:
        return None
    cited = {c["source_id"] for c in citations}
    # a record id like FIN-FY26-PAT or a document id like DOC-006 counts; chunk ids map to their document
    return any(e in cited or e.split("-C")[0] in cited for e in ids)


def score(item: dict[str, Any], answer: str | None, citations: list[dict[str, Any]]) -> dict[str, Any]:
    correct = answer_correct(item, answer)
    synth_ok = (not item.get("must_flag_synthetic")) or (bool(answer) and flags_synthetic(answer))
    cite = cites_evidence(item, citations)
    compliant = correct and synth_ok and (cite is not False or not item.get("answerable", True))
    return {"correct": correct, "synthetic_flag_ok": synth_ok, "cites_evidence": cite, "compliant": compliant}
