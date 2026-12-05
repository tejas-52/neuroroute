"""Mock model adapter: a seeded *capability simulator*, not a fake oracle.

What it does honestly:
- It answers from what the pipeline really computed and put in the request
  (`metadata["draft_answer"]`, an EVIDENCE block, or, in benchmark simulation only,
  `metadata["reference_answer"]`).
- A tier-dependent probability (config/mock_profiles.yaml) decides whether that answer
  is returned faithfully or corrupted (a changed number, a wrong entity, a hedge),
  so weaker tiers make more mistakes on harder questions. In benchmarks the difficulty is the
  item's labelled tier, not NeuroRoute's own complexity estimate.
- Errors are correlated across models through a shared per-question draw, so escalation is not
  an independent re-roll.
- The verifier is a simulated judge with an explicit, difficulty-dependent accuracy; its errors
  correlate with the answering models' errors.
- Tokens are estimated and latency is simulated; both are flagged as such.
Mock results show that routing, checks and escalation behave correctly. They say nothing
about how good real LLMs are.
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import random
import re
from pathlib import Path
from typing import Any

import yaml

from app.config import ModelSpec
from app.models.base import GenRequest, GenResult, ModelError, ModelProvider, TranscribeResult, estimate_tokens

_NUM_RE = re.compile(r"(?<![A-Za-z\-\d.,])(\d[\d,]*(?:\.\d+)?)")


def load_profiles(config_dir: Path) -> dict[str, Any]:
    return yaml.safe_load((config_dir / "mock_profiles.yaml").read_text())


class MockProvider(ModelProvider):
    provider_name = "mock"

    def __init__(self, spec: ModelSpec, profiles: dict[str, Any], sleep_scale: float = 0.0) -> None:
        super().__init__(spec)
        self.profile: dict[str, float] = profiles["profiles"][spec.tier]
        self.seed = int(profiles.get("seed", 0))
        self.rho = float(profiles.get("error_correlation", 0.0))
        self.judge = profiles.get("judge", {"base": 0.95, "slope": 0.0, "gamma": 1.0})
        self.sleep_scale = sleep_scale
        self.fail_queue: list[ModelError] = []  # tests push errors here to simulate failures
        self.calls = 0

    # ---- simulation helpers ----------------------------------------------------
    def _rng(self, request: GenRequest) -> random.Random:
        salt = request.metadata.get("sim_salt", "")
        key = f"{self.seed}|{self.spec.role}|{salt}|{request.prompt_text()}"
        return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16))

    def _question_z(self, request: GenRequest) -> float:
        """Shared standard-normal draw for this question (same for every model and the judge)."""
        md = request.metadata
        key = md.get("sim_salt") or request.messages[-1].content.split("\n", 1)[0]
        return random.Random(int(hashlib.sha256(f"{self.seed}|q|{key}".encode()).hexdigest()[:16], 16)).gauss(0, 1)

    def _correlated(self, request: GenRequest, rng: random.Random, p: float) -> bool:
        z = math.sqrt(self.rho) * self._question_z(request) + math.sqrt(1 - self.rho) * rng.gauss(0, 1)
        return 0.5 * (1 + math.erf(z / math.sqrt(2))) < p

    def p_judge(self, difficulty: float) -> float:
        j = self.judge
        return max(0.5, min(0.995, j["base"] - j["slope"] * max(0.0, min(1.0, difficulty)) ** j["gamma"]))

    def p_correct(self, complexity: float) -> float:
        p = self.profile["base"] - self.profile["slope"] * max(0.0, min(1.0, complexity)) ** self.profile["gamma"]
        return max(0.02, min(0.995, p))

    @staticmethod
    def _corrupt(answer: str, rng: random.Random) -> str:
        m = _NUM_RE.search(answer)
        if m and rng.random() < 0.75:
            raw = m.group(1)
            try:
                value = float(raw.replace(",", ""))
            except ValueError:
                value = 0.0
            factor = rng.choice([0.7, 0.8, 0.9, 1.1, 1.25, 1.5])
            new = value * factor
            new_s = f"{new:,.0f}" if "." not in raw else f"{new:,.2f}"
            if new_s == raw:
                new_s = f"{value + 1:,.0f}"
            return answer[: m.start(1)] + new_s + answer[m.end(1):]
        return rng.choice(
            [
                "I could not find enough information to answer this reliably.",
                "The answer is not available in the provided data.",
                answer.split(".")[0] + ", although other sources suggest otherwise.",
            ]
        )

    def _base_answer(self, request: GenRequest) -> str:
        md = request.metadata
        if md.get("draft_answer"):
            return str(md["draft_answer"])
        if md.get("reference_answer"):  # benchmark simulation only
            return str(md["reference_answer"])
        prompt = request.prompt_text()
        if "EVIDENCE:" in prompt:
            picked = _extract(request.messages[-1].content.split("\n", 1)[0], prompt.split("EVIDENCE:", 1)[1])
            if picked:
                return "Based on the evidence: " + " ".join(picked)
        question = request.messages[-1].content.strip().splitlines()[0][:160]
        return f"[Simulated tier-{self.tier} answer] A response to: {question}"

    def _verify(self, request: GenRequest, rng: random.Random, correct: bool) -> str:
        md = request.metadata
        candidate = str(md.get("candidate", ""))
        # the simulator's ground truth: an exactly computed value when the pipeline has one, else the
        # benchmark reference. The judge only *rules* correctly with probability p_judge (see generate)
        truth = md.get("draft_answer") or md.get("reference_answer")
        if truth is not None:
            ok = _normalise(candidate) == _normalise(str(truth)) or _normalise(str(truth)) in _normalise(candidate)
        else:
            nums = _NUM_RE.findall(candidate)
            evidence = request.prompt_text()
            ok = all(n in evidence for n in nums)
        if not correct:  # the verifier itself errs sometimes
            ok = not ok
        return "VERDICT: PASS" if ok else "VERDICT: FAIL - the answer is not supported by the evidence"

    # ---- interface ---------------------------------------------------------------
    async def generate(self, request: GenRequest) -> GenResult:
        self.calls += 1
        if self.fail_queue:
            raise self.fail_queue.pop(0)
        rng = self._rng(request)
        md = request.metadata
        # benchmark: the item's labelled difficulty; live use: the complexity estimate
        difficulty = float(md.get("difficulty", md.get("complexity", 0.5)))
        if md.get("purpose") == "verify":
            p = self.p_judge(difficulty)
        else:
            p = self.p_correct(difficulty)
            if md.get("evidence_hit") is False and not md.get("draft_answer"):
                p *= 0.35  # the needed company data never reached the model: it can mostly only guess
        correct = self._correlated(request, rng, p)
        if md.get("purpose") == "verify":
            text = self._verify(request, rng, correct)
        elif md.get("purpose") == "vision":
            # the simulator cannot see pixels: it says so, so nobody mistakes this for a real reading
            text = (f"[simulated vision] {len(request.images)} image(s) received. Mock mode cannot read images; "
                    "with NEUROROUTE_MODE=real a vision model describes the image and transcribes its text here.")
        else:
            base = self._base_answer(request)
            text = base if correct else self._corrupt(base, rng)
        in_tok = estimate_tokens(request.prompt_text())
        out_tok = estimate_tokens(text)
        jitter = math.exp(rng.gauss(0, 0.25))
        latency = (self.profile["base_ms"] + self.profile["ms_per_output_token"] * out_tok) * jitter
        if self.sleep_scale > 0:
            await asyncio.sleep(latency * self.sleep_scale / 1000)
        conf = rng.gauss(self.profile["self_conf_mean"] - (0.05 if not correct else 0.0), 0.07)
        return GenResult(
            text=text,
            role=self.role,
            tier=self.tier,
            provider="mock",
            model_id=f"mock-{self.spec.role}({self.spec.display_name})",
            input_tokens=in_tok,
            output_tokens=out_tok,
            usage_estimated=True,
            latency_ms=latency,
            latency_simulated=True,
            cost_usd=self.spec.cost_usd(in_tok, out_tok),
            finish_reason="stop",
            self_confidence=max(0.0, min(1.0, conf)),
        )


    async def transcribe(self, audio: bytes, mime: str, filename: str = "audio") -> TranscribeResult:
        """Simulated speech to text: a fixed transcript, flagged as simulated, so the route can be shown offline."""
        return TranscribeResult(text=f"[simulated transcript of {len(audio)} bytes of {mime}] What is the leave policy?",
                                model_id=f"mock-{self.spec.role}", provider="mock", latency_ms=self.profile["base_ms"])


_STOP = set("a an the of to in on for and or is are was were be do does did i my me we our you your it this that "
             "what which who whom how when where why can could should would will with from by at as about any have has "
             "there their they them if than then so much many".split())
_SRC_RE = re.compile(r"^-?\s*\[([A-Z]+-[A-Z0-9\-]+)[^\]]*\]\s*")


def _content_words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 2}


def _extract(question: str, evidence: str, k: int = 3) -> list[str]:
    """Extractive stand-in for reading: the evidence lines that share the most words with the
    question, in document order, each tagged with its source id. No knowledge is added."""
    q = _content_words(question.replace("QUESTION:", ""))
    scored: list[tuple[float, int, str]] = []
    source, heading = "", set()
    for n, raw in enumerate(evidence.strip().splitlines()):
        is_record = bool(re.match(r"^-?\s*\[SQL ", raw))
        raw = re.sub(r"^-?\s*\[SQL [^\]]*\]\s*", "", raw)
        m = _SRC_RE.match(raw)
        if m:
            source = m.group(1)
            raw = raw[m.end():]
        line = raw.strip("-* ").strip()
        if not line:
            continue
        if " — " in line and len(line) < 140 and m:  # "Title (ID) — Section" header of a chunk
            heading = _content_words(line)
            continue
        words = _content_words(line)
        # the asker's own records (SQL cards) come first, as any reader would use them
        score = len(q & words) + 0.5 * len(q & heading) + (100 if is_record else 0)
        scored.append((score, n, f"{line}" + (f" [{source}]" if source and source not in line else "")))
    if not scored:
        return []
    best = sorted(scored, key=lambda t: (-t[0], t[1]))[:k]
    if best[0][0] == 0:
        best = sorted(scored, key=lambda t: t[1])[:2]
    return [t[2] for t in sorted(best, key=lambda t: t[1])]


def _normalise(s: str) -> str:
    return re.sub(r"[^a-z0-9.]", "", s.lower())
