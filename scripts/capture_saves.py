"""Re-run a benchmark run's "saves" with full traces, for Mission Control's save card.

A save is a question where NeuroRoute's first model answered wrongly, the confidence check sent it on, and the
final answer was right. Benchmark rows before 2026-12-05 record only that the first answer was wrong, not its
text, so this re-runs those questions (NeuroRoute only, real models) and keeps what each step said.
Models are not deterministic: a re-run may not be a save again. Every re-run is written, with `reproduced`
saying whether it was, and the page shows only reproduced ones, labelled as a re-run.

    python scripts/capture_saves.py                 # latest run
    python scripts/capture_saves.py <run-id>
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.core.enterprise_services import EnterpriseDataServices  # noqa: E402
from app.core.orchestrator import NeuroRouteOrchestrator  # noqa: E402
from app.evaluation.runner import load_items, run_one  # noqa: E402
from app.models.registry import ModelRegistry  # noqa: E402

MAX_USD = 0.25  # hard stop for this script


async def main() -> None:
    results = ROOT / "benchmark" / "results"
    run_id = sys.argv[1] if len(sys.argv) > 1 else (results / "latest.txt").read_text(encoding="utf-8").strip()
    run = results / run_id
    rows = [json.loads(line) for line in (run / "rows.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    saves = [r for r in rows if r["arch"] == "adaptive" and r.get("variant", "adaptive") == "adaptive"
             and r["first_answer_correct"] is False and r["correct"]]
    print(f"{run_id}: {len(saves)} saves recorded")
    settings = Settings().model_copy(update={"nr_use_tuned": True})
    mode, problems = settings.provider_status()
    if mode != "real":
        sys.exit(f"real models are not configured: {problems}")
    registry = ModelRegistry(settings)
    data = EnterpriseDataServices(settings, registry)
    await data.startup()
    orch = NeuroRouteOrchestrator(settings, registry=registry, data=data)
    items = {i["id"]: i for i in load_items(ROOT)}
    out, spent = [], 0.0
    for r in saves:
        if spent >= MAX_USD:
            print("spending cap reached")
            break
        item = items[r["id"]]
        again = await run_one(orch, item, "adaptive")
        spent += again["cost_usd"]
        reproduced = again["first_answer_correct"] is False and again["correct"] and again["escalations"] > 0
        out.append({"id": r["id"], "question": item["question"], "expected": item["expected_answer"],
                    "reproduced": reproduced, "first_role": again["first_role"], "first_answer": again["first_answer"],
                    "decisions": again["decisions"], "final_role": again["final_role"], "final_answer": again["answer"],
                    "confidence": again["confidence"], "cost_usd": again["cost_usd"], "latency_ms": again["latency_ms"],
                    "rerun_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        print(f"  {r['id']}: {'save' if reproduced else 'not a save this time'}  ${again['cost_usd']:.5f}", flush=True)
    (run / "saves.jsonl").write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out), encoding="utf-8")
    print(f"wrote {run / 'saves.jsonl'}: {sum(o['reproduced'] for o in out)} of {len(out)} reproduced, ${spent:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
