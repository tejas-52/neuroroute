"""Application settings.

Everything configurable comes from environment variables (or a `.env` file at the
project root) and from `config/models.yaml`. No credentials live in code.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ModelSpec(BaseModel):
    """One model role (t1, t2, t3, verifier, code) resolved from YAML + env."""

    role: str
    tier: int = Field(ge=1, le=3)
    family: str
    display_name: str
    model_id: str | None = None
    price_in_per_m: float = Field(ge=0)
    price_out_per_m: float = Field(ge=0)
    timeout_s: float = Field(default=60, gt=0)
    max_output_tokens: int = Field(default=1024, gt=0)
    optional: bool = False
    # the provider accepts reasoning_effort (gpt-oss): the planner lowers it for easy questions
    reasoning_effort: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.model_id)

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.price_in_per_m + output_tokens * self.price_out_per_m) / 1_000_000


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    neuroroute_mode: Literal["real", "mock"] = "mock"
    nebius_api_key: SecretStr | None = None
    nebius_base_url: str = "https://api.tokenfactory.nebius.com/v1/"

    nr_model_t1: str | None = None
    nr_model_t2: str | None = None
    nr_model_t3: str | None = None
    nr_model_verifier: str | None = None
    nr_model_code: str | None = None
    # images: a vision-language model on the same provider (Nebius serves Gemma 3 27B with image input)
    nr_model_vision: str | None = "google/gemma-3-27b-it"
    # speech: an OpenAI-compatible /audio/transcriptions model. Nebius has none, so it is unset by default and
    # spoken questions are transcribed on the user's device (input_modality="voice") instead.
    nr_model_audio: str | None = None
    nr_embed_model: str | None = None

    nr_budget_usd_per_request: float = Field(default=0.02, gt=0)
    nr_budget_tokens_per_request: int = Field(default=20_000, gt=0)
    nr_budget_ms_per_request: int = Field(default=60_000, gt=0)
    nr_bench_max_usd: float = Field(default=5.0, ge=0)

    nr_conf_high: float = Field(default=0.85, ge=0, le=1)
    nr_conf_low: float = Field(default=0.60, ge=0, le=1)
    nr_max_escalations: int = Field(default=2, ge=0, le=5)
    nr_max_query_chars: int = Field(default=8_000, gt=0)
    nr_enterprise_data: bool = True
    nr_mock_sleep_scale: float = Field(default=0.0, ge=0, le=1)

    nr_log_level: str = "INFO"
    nr_log_json: bool = False
    nr_config_dir: Path = PROJECT_ROOT / "config"
    # use the learned router / calibration / thresholds in config/tuned/ when present
    nr_use_tuned: bool = True
    # Desk sign-in. When nr_persona_secret is set, the X-NR-Persona header must carry a signed token
    # ("desk:role:EMP-000.<hmac>") issued by POST /api/desks/login for the right passcode.
    # Unset (the default) keeps the open demo: anyone can pick any persona.
    nr_persona_secret: SecretStr | None = None
    nr_demo_passcode: SecretStr | None = None
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'var' / 'neuroroute.db'}"

    # ---- derived -------------------------------------------------------
    def model_specs(self) -> dict[str, ModelSpec]:
        raw = yaml.safe_load((self.nr_config_dir / "models.yaml").read_text(encoding="utf-8"))
        specs: dict[str, ModelSpec] = {}
        for role, entry in raw["models"].items():
            entry = dict(entry)
            env_name = entry.pop("model_id_env")
            model_id = getattr(self, env_name.lower(), None)
            specs[role] = ModelSpec(role=role, model_id=model_id or None, **entry)
        return specs

    def embedding_model(self) -> str | None:
        return self.nr_embed_model or None

    def provider_status(self) -> tuple[Literal["real", "mock"], list[str]]:
        """Return the mode NeuroRoute will actually run in, plus reasons for any fallback.

        Asking for `real` without a key or model ids does not fail silently: the
        app runs on mock models and reports exactly why.
        """
        if self.neuroroute_mode == "mock":
            return "mock", []
        problems: list[str] = []
        if not self.nebius_api_key or not self.nebius_api_key.get_secret_value():
            problems.append("NEBIUS_API_KEY is not set")
        for spec in self.model_specs().values():
            if not spec.optional and not spec.configured:
                problems.append(f"model id for role '{spec.role}' is not set")
        return ("mock", problems) if problems else ("real", [])

    def sqlite_path(self) -> Path | None:
        prefix = "sqlite:///"
        return Path(self.database_url[len(prefix):]) if self.database_url.startswith(prefix) else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
