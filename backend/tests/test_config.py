from pathlib import Path

from tests.conftest import make_settings

IDS = {
    "nr_model_t1": "meta/llama-8b",
    "nr_model_t2": "openai/gpt-oss-120b",
    "nr_model_t3": "deepseek/v4-pro",
    "nr_model_verifier": "zai/glm-5.3",
}


def test_model_specs_load_from_yaml_with_three_tiers(tmp_path: Path) -> None:
    specs = make_settings(tmp_path).model_specs()
    assert {"t1", "t2", "t3", "verifier"} <= specs.keys()
    assert [specs[r].tier for r in ("t1", "t2", "t3")] == [1, 2, 3]
    # tiers must get more expensive, otherwise routing has nothing to save
    assert specs["t1"].price_out_per_m < specs["t2"].price_out_per_m < specs["t3"].price_out_per_m
    # the verifier must be a different model family from the models it checks
    assert specs["verifier"].family not in {specs["t2"].family, specs["t3"].family}


def test_model_ids_come_from_env(tmp_path: Path) -> None:
    specs = make_settings(tmp_path, **IDS).model_specs()
    assert specs["t2"].model_id == "openai/gpt-oss-120b"
    assert specs["code"].model_id is None and specs["code"].optional


def test_cost_estimate(tmp_path: Path) -> None:
    t3 = make_settings(tmp_path).model_specs()["t3"]
    assert abs(t3.cost_usd(1_000_000, 0) - t3.price_in_per_m) < 1e-9
    assert t3.cost_usd(0, 0) == 0


def test_mock_mode_has_no_fallback(tmp_path: Path) -> None:
    assert make_settings(tmp_path).provider_status() == ("mock", [])


def test_real_mode_without_key_falls_back_to_mock_with_reasons(tmp_path: Path) -> None:
    mode, problems = make_settings(tmp_path, neuroroute_mode="real").provider_status()
    assert mode == "mock"
    assert "NEBIUS_API_KEY is not set" in problems
    assert any("t1" in p for p in problems)


def test_real_mode_with_key_and_ids(tmp_path: Path) -> None:
    s = make_settings(tmp_path, neuroroute_mode="real", nebius_api_key="test-key", **IDS)
    assert s.provider_status() == ("real", [])
