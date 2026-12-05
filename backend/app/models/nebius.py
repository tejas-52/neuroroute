"""OpenAI-compatible chat adapter (Nebius Token Factory by default).

Works with any endpoint that speaks `/v1/chat/completions`: change NEBIUS_BASE_URL.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.config import ModelSpec
from app.models.base import (
    GenRequest,
    GenResult,
    ModelError,
    ModelProvider,
    ModelRateLimited,
    ModelResponseError,
    ModelTimeout,
    TranscribeResult,
    clean_model_text,
    estimate_tokens,
)


class OpenAICompatibleProvider(ModelProvider):
    provider_name = "nebius"

    def __init__(
        self,
        spec: ModelSpec,
        *,
        base_url: str,
        api_key: str,
        client: httpx.AsyncClient | None = None,
        max_retries: int = 2,
        backoff_s: float = 0.5,
    ) -> None:
        super().__init__(spec)
        if not spec.model_id:
            raise ValueError(f"model id for role {spec.role!r} is not configured")
        self.base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._client = client or httpx.AsyncClient()
        self._owns_client = client is None
        self.max_retries = max_retries
        self.backoff_s = backoff_s

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        attempt = 0
        while True:
            try:
                r = await self._client.post(
                    f"{self.base_url}/chat/completions",
                    json=body,
                    headers=self._headers,
                    timeout=self.spec.timeout_s,
                )
                if r.status_code == 429:
                    raise ModelRateLimited("rate limited (429)")
                if r.status_code >= 500:
                    raise ModelTimeout(f"server error {r.status_code}")
                if r.status_code >= 400:
                    raise ModelResponseError(f"HTTP {r.status_code}: {r.text[:300]}")
                return r.json()
            except httpx.TimeoutException as e:
                err: ModelError = ModelTimeout(f"timed out after {self.spec.timeout_s}s")
                err.__cause__ = e
            except httpx.TransportError as e:
                err = ModelTimeout(f"connection error: {e.__class__.__name__}")
            except ValueError as e:  # invalid JSON body
                raise ModelResponseError("response was not valid JSON") from e
            except ModelError as e:
                err = e
            if not err.retryable or attempt >= self.max_retries:
                raise err
            attempt += 1
            await asyncio.sleep(self.backoff_s * 2 ** (attempt - 1))

    @staticmethod
    def _parse(data: dict[str, Any]) -> tuple[str, str, str | None]:
        """(content, reasoning, finish_reason). Reasoning models (gpt-oss, GLM, DeepSeek) put their
        thinking in `reasoning_content` / `reasoning` and only the final answer in `content`."""
        try:
            choice = data["choices"][0]
            msg = choice["message"]
            content = msg.get("content") or ""
            reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise ModelResponseError("response has no choices[0].message") from e
        return str(content), str(reasoning), choice.get("finish_reason")

    async def transcribe(self, audio: bytes, mime: str, filename: str = "audio") -> TranscribeResult:
        """OpenAI-compatible speech to text (/audio/transcriptions)."""
        t0 = time.perf_counter()
        try:
            r = await self._client.post(f"{self.base_url}/audio/transcriptions", headers=self._headers,
                                        data={"model": self.spec.model_id or ""}, files={"file": (filename, audio, mime)},
                                        timeout=self.spec.timeout_s)
        except httpx.HTTPError as e:
            raise ModelTimeout(f"transcription failed: {e.__class__.__name__}") from e
        if r.status_code >= 400:
            raise ModelResponseError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            text = str(r.json().get("text") or "").strip()
        except ValueError as e:
            raise ModelResponseError("transcription response was not valid JSON") from e
        if not text:
            raise ModelResponseError("the audio produced no transcript")
        return TranscribeResult(text=text, model_id=self.spec.model_id or "", provider="nebius",
                                latency_ms=(time.perf_counter() - t0) * 1000)

    def _messages(self, request: GenRequest) -> list[dict[str, Any]]:
        msgs: list[dict[str, Any]] = [m.model_dump() for m in request.messages]
        if request.images:  # OpenAI-style multimodal content on the last user message
            for m in reversed(msgs):
                if m["role"] == "user":
                    m["content"] = [{"type": "text", "text": m["content"]}] + [
                        {"type": "image_url", "image_url": {"url": u}} for u in request.images]
                    break
        return msgs

    async def generate(self, request: GenRequest) -> GenResult:
        max_tokens = request.max_tokens or self.spec.max_output_tokens
        body: dict[str, Any] = {
            "model": self.spec.model_id,
            "messages": self._messages(request),
            "max_tokens": max_tokens,
            "temperature": request.temperature,
        }
        if request.reasoning_effort and self.spec.reasoning_effort:
            body["reasoning_effort"] = request.reasoning_effort
        t0 = time.perf_counter()
        data = await self._post(body)
        content, reasoning, finish = self._parse(data)
        usages = [data.get("usage") or {}]
        if not clean_model_text(content)[0] and finish == "length":
            # a reasoning model spent the whole budget thinking: retry once with a larger budget
            body["max_tokens"] = max(max_tokens * 4, self.spec.max_output_tokens)
            data = await self._post(body)
            content, reasoning, finish = self._parse(data)
            usages.append(data.get("usage") or {})
        latency_ms = (time.perf_counter() - t0) * 1000
        raw = content
        text, conf = clean_model_text(raw)
        if not text:
            why = "ran out of output tokens while reasoning" if finish == "length" else "returned an empty answer"
            raise ModelResponseError(f"model {why}")
        estimated = not all(usages)
        in_tok = sum(int(u.get("prompt_tokens") or 0) for u in usages) or estimate_tokens(request.prompt_text()) * len(usages)
        out_tok = sum(int(u.get("completion_tokens") or 0) for u in usages) or estimate_tokens(raw + reasoning)
        return GenResult(
            text=text,
            role=self.role,
            tier=self.tier,
            provider="nebius",
            model_id=self.spec.model_id or "",
            input_tokens=in_tok,
            output_tokens=out_tok,
            usage_estimated=estimated,
            latency_ms=latency_ms,
            cost_usd=self.spec.cost_usd(in_tok, out_tok),
            finish_reason=finish,
            truncated=finish == "length",
            self_confidence=conf,
        )
