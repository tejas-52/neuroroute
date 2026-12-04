from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
import asyncio

from app.core.enterprise_services import EnterpriseDataServices
from app.core.orchestrator import NeuroRouteOrchestrator
from app.main import create_app


def make_settings(tmp_path: Path, **overrides) -> Settings:
    # nr_use_tuned=False: tests check the hand-set rules, not whatever the last training run produced
    base = {"neuroroute_mode": "mock", "database_url": f"sqlite:///{tmp_path / 'test.db'}", "nr_use_tuned": False}
    # _env_file=None: tests never read the developer's real .env
    return Settings(_env_file=None, **(base | overrides))


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never see the machine's real NEBIUS_*/NR_* variables (a CI box or cloud session may set them)."""
    import os

    for k in list(os.environ):
        if k.startswith(("NEBIUS_", "NR_", "NEUROROUTE_")):
            monkeypatch.delenv(k, raising=False)
    # engine tests run without the HR system's sign-in and sample data (HR tests set these themselves)
    monkeypatch.setenv("HR_PROTECT_ENGINE", "false")
    monkeypatch.setenv("HR_AUTO_SEED", "false")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture(scope="session")
def shared_data(tmp_path_factory) -> EnterpriseDataServices:
    """Enterprise DB + RAG index built once per test session (index build takes a few seconds)."""
    s = make_settings(tmp_path_factory.mktemp("shared"))
    data = EnterpriseDataServices(s)
    data.db_path = tmp_path_factory.mktemp("var") / "spectov.db"
    data.index_dir = data.db_path.parent / "index"
    asyncio.run(data.startup())
    return data


@pytest.fixture
def client(settings: Settings, shared_data: EnterpriseDataServices) -> Iterator[TestClient]:
    orch = NeuroRouteOrchestrator(settings, data=shared_data)
    orch.startup = _noop  # data already started
    with TestClient(create_app(settings, orchestrator=orch)) as c:
        yield c


async def _noop() -> None:
    return None
