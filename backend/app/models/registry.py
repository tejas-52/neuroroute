"""Builds one provider per model role from settings. The only place that knows which
adapter class backs a role."""
from __future__ import annotations

import httpx

from app.config import ModelSpec, Settings
from app.models.base import ModelProvider
from app.models.mock import MockProvider, load_profiles
from app.models.nebius import OpenAICompatibleProvider


class ModelRegistry:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self.provider_mode, self.fallback_reasons = settings.provider_status()
        self.specs: dict[str, ModelSpec] = settings.model_specs()
        self._client: httpx.AsyncClient | None = None
        self.providers: dict[str, ModelProvider] = {}
        if self.provider_mode == "real":
            self._client = httpx.AsyncClient(transport=transport) if transport else httpx.AsyncClient()
            key = settings.nebius_api_key.get_secret_value() if settings.nebius_api_key else ""
            for role, spec in self.specs.items():
                if spec.configured:
                    self.providers[role] = OpenAICompatibleProvider(
                        spec, base_url=settings.nebius_base_url, api_key=key, client=self._client
                    )
        else:
            profiles = load_profiles(settings.nr_config_dir)
            for role, spec in self.specs.items():
                self.providers[role] = MockProvider(spec, profiles, settings.nr_mock_sleep_scale)

    def get(self, role: str) -> ModelProvider:
        if role not in self.providers:
            raise KeyError(f"no provider configured for role {role!r}")
        return self.providers[role]

    def has(self, role: str) -> bool:
        return role in self.providers

    def tier_roles(self) -> list[str]:
        """Answering roles ordered from cheapest to most capable (t1, t2, t3)."""
        return [r for r in ("t1", "t2", "t3") if r in self.providers]

    def next_role(self, role: str) -> str | None:
        order = self.tier_roles()
        if role not in order:
            # specialists (e.g. code, tier 2) escalate to the role after their tier
            tier = self.specs[role].tier
            higher = [r for r in order if self.specs[r].tier > tier]
            return higher[0] if higher else None
        i = order.index(role)
        return order[i + 1] if i + 1 < len(order) else None

    async def aclose(self) -> None:
        if self._client:
            await self._client.aclose()
