"""Phase 9 CLI: train the router, fit calibration and tune thresholds on train/val splits.

Usage (from backend/):  python ../scripts/train_and_calibrate.py            # mock models (SIMULATED), free
                        python ../scripts/train_and_calibrate.py --real --sample 200
Real mode calls Nebius many times (one pass per threshold pair), so it needs --real and is
sampled; NR_BENCH_MAX_USD still caps each pass. The test split is never used here.
Writes config/tuned/{router_model.json, calibration.json, routing_tuned.yaml, training_report.json}.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.core.enterprise_services import EnterpriseDataServices  # noqa: E402
from app.evaluation.runner import load_items, stratified_sample  # noqa: E402
from app.evaluation.train import run_training  # noqa: E402
from app.models.registry import ModelRegistry  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--real", action="store_true", help="use the configured Nebius models (costs money)")
    ap.add_argument("--sample", type=int, default=0, help="stratified sample size per split (0 = all)")
    ap.add_argument("--no-sweep", action="store_true", help="skip the threshold sweep")
    args = ap.parse_args()

    settings = Settings() if args.real else Settings(neuroroute_mode="mock")
    mode, problems = settings.provider_status()
    if args.real and mode != "real":
        sys.exit(f"--real requested but models are not configured: {problems}")
    print(f"provider mode: {mode}{' (SIMULATED results)' if mode == 'mock' else ''}")

    registry = ModelRegistry(settings)
    data = EnterpriseDataServices(settings, registry)
    await data.startup()
    items = [i for i in load_items(ROOT) if i["split"] in ("train", "val")]
    if args.sample:
        items = (stratified_sample([i for i in items if i["split"] == "train"], args.sample)
                 + stratified_sample([i for i in items if i["split"] == "val"], args.sample))
    try:
        report = await run_training(settings, items, data, registry=registry, sweep=not args.no_sweep)
    finally:
        await registry.aclose()
    pc = report["policy_comparison_val"]
    print("\nvalidation split (uncalibrated, default thresholds):")
    for k, v in pc.items():
        print(f"  {k:8} success {v['task_success_rate']:.3f}  acc {v['accuracy']:.3f}  cost ${v['avg_cost_usd']:.5f}  "
              f"under-prov {v['under_provisioned_rate'] or 0:.3f}  esc {v['escalation_rate']:.3f}")
    fv = report["final_val"]
    print(f"\nchosen: policy={report['policy']} thresholds={report['thresholds']}")
    print(f"  final val: success {fv['task_success_rate']:.3f}  acc {fv['accuracy']:.3f}  cost ${fv['avg_cost_usd']:.5f}  "
          f"ECE {fv['ece']:.3f} (raw ECE on train {report['calibration']['ece_raw_train']:.3f})")
    print(f"wrote {settings.nr_config_dir / 'tuned' / settings.provider_status()[0]}")


if __name__ == "__main__":
    asyncio.run(main())
