"""Re-grade a saved benchmark run with the current scoring rules, without calling any model.

Every answer is stored in rows.jsonl, so a grader fix can be applied to past runs exactly. The original grade is
kept in each row ("correct_orig", "compliant_orig") and the re-grade is recorded in summary.json meta, so the
change is auditable. Summary, paired bootstrap, charts and report are rebuilt with run_benchmark's own code.

    python scripts/rescore_run.py 20261205-093526-real [more run ids]
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
spec = importlib.util.spec_from_file_location("run_benchmark", ROOT / "scripts" / "run_benchmark.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)  # type: ignore[union-attr]

from app.evaluation.runner import load_items  # noqa: E402
from app.evaluation.scoring import answer_correct, flags_synthetic  # noqa: E402

NOTE = ("grader v2: unicode dashes and non-breaking spaces normalised, number words read as numbers, "
        "unfenced code extracted for the unit tests; same rules for every architecture")


def rescore(run_id: str) -> None:
    out = ROOT / "benchmark" / "results" / run_id
    items = {i["id"]: i for i in load_items(ROOT)}
    rows = [json.loads(x) for x in (out / "rows.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    changed = 0
    for r in rows:
        it = items[r["id"]]
        r.setdefault("correct_orig", r["correct"])
        r.setdefault("compliant_orig", r["compliant"])
        correct = answer_correct(it, r.get("answer"))
        synth_ok = (not it.get("must_flag_synthetic")) or (bool(r.get("answer")) and flags_synthetic(r["answer"]))
        compliant = correct and synth_ok and (r.get("cites_evidence") is not False or not it.get("answerable", True))
        changed += (correct != r["correct"]) or (compliant != r["compliant"])
        r.update(correct=correct, synthetic_flag_ok=synth_ok, compliant=compliant)

    old = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    meta = old["meta"] | {"rescored": {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "grader": NOTE,
                                       "rows_changed": changed,
                                       "before": {"comparison": old.get("comparison"), "paired_bootstrap": old.get("paired_bootstrap")}}}
    variants = [v for v in ("fixed", "adaptive", "adaptive_untuned", "adaptive_learned") if any(r.get("variant", r["arch"]) == v for r in rows)]
    by_v = {v: [r for r in rows if r.get("variant", r["arch"]) == v] for v in variants}
    summary = {v: rb.summarise(by_v[v]) for v in variants}
    ids = sorted(set.intersection(*(set(r["id"] for r in by_v[v]) for v in ("fixed", "adaptive"))))
    fa, ad = {r["id"]: r for r in by_v["fixed"]}, {r["id"]: r for r in by_v["adaptive"]}
    stats = {
        "task_success_diff": rb.paired_bootstrap([float(fa[i]["compliant"]) for i in ids], [float(ad[i]["compliant"]) for i in ids]),
        "accuracy_diff": rb.paired_bootstrap([float(fa[i]["correct"]) for i in ids], [float(ad[i]["correct"]) for i in ids]),
        "cost_diff_usd": rb.paired_bootstrap([fa[i]["cost_usd"] for i in ids], [ad[i]["cost_usd"] for i in ids]),
    }
    with (out / "rows.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
    comparison = rb.compare({"fixed": summary["fixed"], "adaptive": summary["adaptive"]})
    (out / "summary.json").write_text(json.dumps({"meta": meta, "summary": summary, "comparison": comparison,
                                                  "paired_bootstrap": stats}, indent=1, default=str), encoding="utf-8")
    rb.charts(out / "charts", summary, by_v, variants, bool(meta.get("simulated")))
    (out / "report.md").write_text(rb.report(meta, summary, stats, variants), encoding="utf-8")
    b = old.get("comparison", {})
    print(f"{run_id}: {changed} rows re-graded; task success {b.get('task_success_change_pts', 0):+.1f} → "
          f"{comparison['task_success_change_pts']:+.1f} pts (95% CI {100*stats['task_success_diff'][1]:+.1f} to "
          f"{100*stats['task_success_diff'][2]:+.1f}); cost {comparison['cost_change_pct']:+.0f}%")


if __name__ == "__main__":
    for rid in sys.argv[1:] or [(ROOT / "benchmark" / "results" / "latest.txt").read_text().strip()]:
        rescore(rid)
