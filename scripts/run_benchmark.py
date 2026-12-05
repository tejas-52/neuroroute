"""Phase 12b: final benchmark, Architecture A (fixed pipeline) vs Architecture B (NeuroRoute adaptive).

Usage (from backend/):
    python ../scripts/run_benchmark.py                      # test split, mock models (SIMULATED), free
    python ../scripts/run_benchmark.py --real --sample 120  # real Nebius models, capped by NR_BENCH_MAX_USD

Variants (same questions, models, data and tools):
    fixed            A: SQL + retrieval + largest model + verifier, every time
    adaptive         B: NeuroRoute with the tuned config (config/tuned/), the system as shipped
    adaptive_untuned B ablation: hand-set rules, no calibration, default thresholds
    adaptive_learned B ablation: learned router instead of rules (tuned calibration + thresholds)
Only the test split is used; training and tuning never see it.
Writes benchmark/results/<run_id>/: rows.jsonl, summary.json, report.md and charts/*.png.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.core.enterprise_services import EnterpriseDataServices  # noqa: E402
from app.core.orchestrator import NeuroRouteOrchestrator  # noqa: E402
from app.core.planner import tuned_dir as tuned_dir_for  # noqa: E402
from app.evaluation.runner import compare, load_items, run_benchmark, stratified_sample, summarise  # noqa: E402
from app.models.registry import ModelRegistry  # noqa: E402

VARIANTS: dict[str, dict[str, Any]] = {
    "adaptive": {},
    "adaptive_untuned": {"policy": "rules", "calibration": False, "confidence_thresholds": {}},
    "adaptive_learned": {"policy": "learned"},
}
LABELS = {"fixed": "A: fixed pipeline", "adaptive": "B: NeuroRoute (tuned)",
          "adaptive_untuned": "B ablation: untuned rules", "adaptive_learned": "B ablation: learned router"}
# reference categorical palette (dataviz skill), fixed order: one colour per variant, never cycled
COLORS = {"fixed": "#257de0", "adaptive": "#f47230", "adaptive_untuned": "#00b894", "adaptive_learned": "#6a4ce2"}
ROLE_COLORS = {"t1": "#257de0", "t2": "#f47230", "t3": "#00b894", "code": "#f2a600", "None": "#9c9c9c"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


def paired_bootstrap(a: list[float], b: list[float], n: int = 2000, seed: int = 11) -> tuple[float, float, float]:
    """Mean of b - a over paired items, with a 95% bootstrap interval."""
    rng = random.Random(seed)
    d = [y - x for x, y in zip(a, b)]
    means = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(n))
    return sum(d) / len(d), means[int(0.025 * n)], means[int(0.975 * n)]


async def run(args: argparse.Namespace) -> Path:
    settings = Settings() if args.real else Settings(neuroroute_mode="mock")
    settings = settings.model_copy(update={"nr_use_tuned": True})
    mode, problems = settings.provider_status()
    if args.real and mode != "real":
        sys.exit(f"--real requested but models are not configured: {problems}")
    sim = mode == "mock"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + f"-{mode}"
    out = ROOT / "benchmark" / "results" / run_id
    (out / "charts").mkdir(parents=True)

    registry = ModelRegistry(settings)
    data = EnterpriseDataServices(settings, registry)
    await data.startup()
    items = [i for i in load_items(ROOT) if i["split"] == args.split]
    if args.sample:
        items = stratified_sample(items, args.sample)
    cap = settings.nr_bench_max_usd if not sim else None
    print(f"{len(items)} {args.split} questions, provider mode {mode}{' (SIMULATED)' if sim else ''}", flush=True)

    rows: list[dict[str, Any]] = []
    t0 = time.time()
    try:
        base = NeuroRouteOrchestrator(settings, registry=registry, data=data)
        for r in await run_benchmark(base, items, archs=("fixed", "adaptive"), max_usd=cap, progress=False):
            rows.append(r | {"variant": r["arch"]})
        for name, ov in VARIANTS.items():
            if name == "adaptive" or name in args.skip:
                continue
            ov = dict(ov)
            if ov.get("confidence_thresholds") == {}:
                ov["confidence_thresholds"] = {"high": settings.nr_conf_high, "low": settings.nr_conf_low}
            orch = NeuroRouteOrchestrator(settings, registry=registry, data=data, overrides=ov)
            spent = sum(r["cost_usd"] for r in rows)
            left = None if cap is None else max(cap - spent, 0)
            if left == 0:
                print(f"skipping {name}: spending cap reached")
                continue
            rows += [r | {"variant": name} for r in await run_benchmark(orch, items, archs=("adaptive",),
                                                                        max_usd=left, progress=False)]
    finally:
        await registry.aclose()
    secs = time.time() - t0

    variants = [v for v in ("fixed", "adaptive", "adaptive_untuned", "adaptive_learned") if any(r["variant"] == v for r in rows)]
    by_v = {v: [r for r in rows if r["variant"] == v] for v in variants}
    summary = {v: summarise(by_v[v]) for v in variants}
    ids = sorted(set.intersection(*(set(r["id"] for r in by_v[v]) for v in ("fixed", "adaptive"))))
    fa = {r["id"]: r for r in by_v["fixed"]}
    ad = {r["id"]: r for r in by_v["adaptive"]}
    stats = {
        "task_success_diff": paired_bootstrap([float(fa[i]["compliant"]) for i in ids], [float(ad[i]["compliant"]) for i in ids]),
        "accuracy_diff": paired_bootstrap([float(fa[i]["correct"]) for i in ids], [float(ad[i]["correct"]) for i in ids]),
        "cost_diff_usd": paired_bootstrap([fa[i]["cost_usd"] for i in ids], [ad[i]["cost_usd"] for i in ids]),
    }
    tuned_cfg = tuned_dir_for(ROOT / "config", mode) / "routing_tuned.yaml"
    meta = {"run_id": run_id, "provider_mode": mode, "simulated": sim, "split": args.split, "n_items": len(items),
            "paired_items": len(ids), "seconds": round(secs, 1), "spending_cap_usd": cap,
            "total_cost_usd": sum(r["cost_usd"] for r in rows),
            "tuned_config": tuned_cfg.read_text(encoding="utf-8") if tuned_cfg.exists() else None,
            "models": {k: v.model_id for k, v in settings.model_specs().items()}}
    with (out / "rows.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
    (out / "summary.json").write_text(json.dumps({"meta": meta, "summary": summary,
                                                  "comparison": compare({"fixed": summary["fixed"], "adaptive": summary["adaptive"]}),
                                                  "paired_bootstrap": stats}, indent=1, default=str), encoding="utf-8")
    charts(out / "charts", summary, by_v, variants, sim)
    (out / "report.md").write_text(report(meta, summary, stats, variants), encoding="utf-8")
    latest = ROOT / "benchmark" / "results" / "latest.txt"
    latest.write_text(run_id + "\n", encoding="utf-8")
    print(f"done in {secs:.0f}s -> {out}")
    return out


# ---------------------------------------------------------------- charts
def _style(ax, title: str, sim: bool) -> None:
    ax.set_title(title + ("  [SIMULATED]" if sim else ""), loc="left", fontsize=11, color=INK, pad=10)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def charts(d: Path, summary: dict, by_v: dict, variants: list[str], sim: bool) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK2})
    names = [LABELS[v] for v in variants]

    # 1. cost vs task success (Pareto view)
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    for v in variants:
        s = summary[v]
        ax.scatter(s["avg_cost_usd"] * 1000, s["task_success_rate"] * 100, s=90, color=COLORS[v], edgecolor="white",
                   linewidth=2, zorder=3, label=LABELS[v])
        ax.annotate(LABELS[v], (s["avg_cost_usd"] * 1000, s["task_success_rate"] * 100), textcoords="offset points",
                    xytext=(8, 4), fontsize=8, color=INK2)
    ax.set_xlabel("average cost per question (USD per 1,000 questions)")
    ax.set_ylabel("task success (%)")
    ax.set_xlim(0, max(summary[v]["avg_cost_usd"] for v in variants) * 1000 * 1.35)
    _style(ax, "Cost vs task success (up and left is better)", sim)
    ax.legend(frameon=False, fontsize=8, loc="center right")
    fig.tight_layout()
    fig.savefig(d / "pareto_cost_vs_success.png")
    plt.close(fig)

    # 2. latency p50 / p95 (two panels, one scale each)
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.6), dpi=150, sharey=False)
    for ax, key, title in zip(axes, ("p50_latency_ms", "p95_latency_ms"), ("p50 latency (ms)", "p95 latency (ms)")):
        vals = [summary[v][key] for v in variants]
        bars = ax.bar(range(len(variants)), vals, color=[COLORS[v] for v in variants], width=0.6, edgecolor="white", linewidth=2)
        ax.bar_label(bars, labels=[f"{x:,.0f}" for x in vals], fontsize=8, color=INK2, padding=2)
        ax.set_xticks(range(len(variants)), [LABELS[v].split(": ")[-1] for v in variants], rotation=20, ha="right")
        _style(ax, title, sim)
    fig.tight_layout()
    fig.savefig(d / "latency.png")
    plt.close(fig)

    # 3. cost per question
    fig, ax = plt.subplots(figsize=(7, 3.6), dpi=150)
    vals = [summary[v]["avg_cost_usd"] * 1000 for v in variants]
    bars = ax.barh(range(len(variants)), vals, color=[COLORS[v] for v in variants], height=0.6, edgecolor="white", linewidth=2)
    ax.bar_label(bars, labels=[f"${x:.3f}" for x in vals], fontsize=8, color=INK2, padding=3)
    ax.set_yticks(range(len(variants)), names)
    ax.invert_yaxis()
    ax.set_xlabel("USD per 1,000 questions")
    _style(ax, "Cost per 1,000 questions", sim)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID)
    fig.tight_layout()
    fig.savefig(d / "cost.png")
    plt.close(fig)

    # 4. accuracy by complexity tier
    tiers = sorted({t for v in variants for t in summary[v]["by_tier"]})
    fig, ax = plt.subplots(figsize=(7.5, 3.8), dpi=150)
    w = 0.8 / len(variants)
    for i, v in enumerate(variants):
        vals = [summary[v]["by_tier"].get(t, {}).get("accuracy", 0) * 100 for t in tiers]
        ax.bar([k + i * w - 0.4 + w / 2 for k in range(len(tiers))], vals, width=w, color=COLORS[v],
               edgecolor="white", linewidth=1.5, label=LABELS[v])
    ax.set_xticks(range(len(tiers)), [f"tier {t}\n(n={summary['fixed']['by_tier'].get(t, {}).get('n', 0)})" for t in tiers])
    ax.set_ylabel("accuracy (%)")
    ax.set_ylim(0, 105)
    _style(ax, "Accuracy by benchmark complexity tier", sim)
    ax.legend(frameon=False, fontsize=8, ncol=2, loc="upper right")
    fig.tight_layout()
    fig.savefig(d / "accuracy_by_tier.png")
    plt.close(fig)

    # 5. which model gave the final answer
    roles = ["t1", "code", "t2", "t3", "None"]
    fig, ax = plt.subplots(figsize=(7.5, 3.4), dpi=150)
    for i, v in enumerate(variants):
        left = 0.0
        mix = summary[v]["final_role_mix"]
        for r in roles:
            share = mix.get(r, 0) * 100
            if share:
                ax.barh(i, share, left=left, color=ROLE_COLORS[r], edgecolor="white", linewidth=2, height=0.6,
                        label=r if i == 0 or r not in [x.get_label() for x in ax.patches] else None)
                if share >= 7:
                    ax.text(left + share / 2, i, f"{r} {share:.0f}%", ha="center", va="center", fontsize=7.5, color="white")
                left += share
    handles = [plt.Rectangle((0, 0), 1, 1, color=ROLE_COLORS[r]) for r in roles]
    ax.legend(handles, ["t1 small", "code", "t2 medium", "t3 large", "no answer"], frameon=False, fontsize=8, ncol=5,
              loc="upper center", bbox_to_anchor=(0.5, -0.18))
    ax.set_yticks(range(len(variants)), names)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("share of final answers (%)")
    _style(ax, "Model that produced the final answer", sim)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(d / "routing_mix.png")
    plt.close(fig)

    # 6. reliability diagram (adaptive): raw vs calibrated confidence
    from app.evaluation.runner import reliability

    fig, ax = plt.subplots(figsize=(5, 4.6), dpi=150)
    ax.plot([0, 1], [0, 1], color="#9c9c9c", linewidth=1, linestyle="--", label="perfect calibration")
    rows = by_v["adaptive"]
    for key, color, label in (("raw_confidence", "#9887ef", "raw score"), ("confidence", COLORS["adaptive"], "calibrated score")):
        rel = reliability(rows, key=key)
        ax.plot([b["confidence"] for b in rel], [b["accuracy"] for b in rel], color=color, linewidth=2, label=label)
        ax.scatter([b["confidence"] for b in rel], [b["accuracy"] for b in rel], s=[12 + 2 * b["n"] ** 0.9 for b in rel],
                   color=color, edgecolor="white", linewidth=1.5, zorder=3)
        for b in rel:
            ax.annotate(f"n={b['n']}", (b["confidence"], b["accuracy"]), textcoords="offset points", xytext=(5, -10),
                        fontsize=6.5, color=INK2)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("stated confidence")
    ax.set_ylabel("observed accuracy")
    _style(ax, "Reliability, NeuroRoute (dot size = answers in bin)", sim)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(d / "reliability.png")
    plt.close(fig)


# ---------------------------------------------------------------- report
def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def _ablation_note(summary: dict) -> str:
    t, u = summary.get("adaptive"), summary.get("adaptive_untuned")
    if not t or not u:
        return ""
    ds = (t["task_success_rate"] - u["task_success_rate"]) * 100
    dc = (t["avg_cost_usd"] / u["avg_cost_usd"] - 1) * 100 if u["avg_cost_usd"] else 0
    if ds >= 0 and dc <= 0:
        trade = "Tuning improved or held task success and did not raise cost."
    elif ds < 0 and dc < 0:
        trade = ("Tuning bought lower cost with some task success: the validation objective weighs both, "
                 "so this is the chosen trade-off, not a free gain.")
    elif ds >= 0:
        trade = "Tuning raised task success at a higher cost."
    else:
        trade = "Tuning did not help on the test split: lower task success at a higher cost than the hand-set rules."
    return (f"Tuned vs untuned NeuroRoute: task success {ds:+.1f} points, cost {dc:+.1f}%, "
            f"ECE {t['ece']:.3f} vs {u['ece']:.3f}. {trade}")


def report(meta: dict, summary: dict, stats: dict, variants: list[str]) -> str:
    sim = meta["simulated"]
    f, a = summary["fixed"], summary["adaptive"]
    cmp = compare({"fixed": f, "adaptive": a})
    head = "# NeuroRoute benchmark report" + (" — SIMULATED" if sim else "")
    warn = ("> **SIMULATED.** These numbers come from the mock capability simulator, not from real models. "
            "Model answers, token counts and latencies are simulated; routing, data access (SQL, RAG, tools), "
            "confidence, escalation, budgets and scoring are the real code. Treat them as a test of the control "
            "logic, not as evidence of real-model quality. Re-run with `--real` for measured numbers.\n"
            if sim else "> Real models (Nebius). Costs are computed from token usage and the prices in config/models.yaml.\n")
    rows = ["| metric | " + " | ".join(LABELS[v] for v in variants) + " |", "|---|" + "---|" * len(variants)]
    metrics = [("task success (correct + flags synthetic data + cites evidence)", "task_success_rate", _pct),
               ("answer accuracy", "accuracy", _pct),
               ("avg cost / question (USD)", "avg_cost_usd", lambda x: f"${x:.6f}"),
               ("avg tokens / question", None, None),
               ("p50 latency (ms)", "p50_latency_ms", lambda x: f"{x:,.0f}"),
               ("p95 latency (ms)", "p95_latency_ms", lambda x: f"{x:,.0f}"),
               ("model calls / question", "avg_model_calls", lambda x: f"{x:.2f}"),
               ("escalation rate", "escalation_rate", _pct),
               ("unnecessary escalations (first answer was already right)", "unnecessary_escalation_rate", _pct),
               ("first model matches benchmark tier", "routing_accuracy", _pct),
               ("first model below benchmark tier", "under_provisioned_rate", _pct),
               ("first model above benchmark tier", "over_provisioned_rate", _pct),
               ("confidence ECE (lower is better)", "ece", lambda x: f"{x:.3f}"),
               ("Brier score", "brier", lambda x: "n/a" if x is None else f"{x:.3f}"),
               ("retrieval ran", "retrieval_rate", _pct),
               ("RAG hit rate (right document retrieved, when retrieval ran)", "rag_retrieval_accuracy", _pct)]
    for label, key, fmt in metrics:
        if key is None:
            rows.append(f"| {label} | " + " | ".join(f"{summary[v]['avg_input_tokens'] + summary[v]['avg_output_tokens']:,.0f}"
                                                     for v in variants) + " |")
        else:
            rows.append(f"| {label} | " + " | ".join(fmt(summary[v][key]) if summary[v][key] is not None else "n/a"
                                                     for v in variants) + " |")
    ts, ac, co = stats["task_success_diff"], stats["accuracy_diff"], stats["cost_diff_usd"]
    tiers = sorted(f["by_tier"])
    tier_rows = ["| tier | n | A accuracy | B accuracy | A cost | B cost |", "|---|---|---|---|---|---|"]
    for t in tiers:
        x, y = f["by_tier"][t], a["by_tier"].get(t, {})
        tier_rows.append(f"| {t} | {x['n']} | {_pct(x['accuracy'])} | {_pct(y.get('accuracy'))} | ${x['avg_cost_usd']:.6f} | ${y.get('avg_cost_usd', 0):.6f} |")
    type_rows = ["| question type | n | A success | B success | B cost vs A |", "|---|---|---|---|---|"]
    for t in sorted(f["by_type"]):
        x, y = f["by_type"][t], a["by_type"].get(t, {})
        rel = y.get("avg_cost_usd", 0) / x["avg_cost_usd"] if x["avg_cost_usd"] else float("nan")
        type_rows.append(f"| {t} | {x['n']} | {_pct(x['task_success_rate'])} | {_pct(y.get('task_success_rate'))} | {rel:.2f}× |")
    weaker = [t for t in sorted(f["by_type"]) if a["by_type"].get(t, {}).get("task_success_rate", 0) + 0.02 < f["by_type"][t]["task_success_rate"]]
    return f"""{head}

{warn}
Run `{meta['run_id']}` · split **{meta['split']}** ({meta['n_items']} questions, never used for training or tuning) ·
provider mode **{meta['provider_mode']}** · {meta['seconds']}s · {'simulated spend (priced from estimated tokens)' if sim else 'total spend'} ${meta['total_cost_usd']:.4f}.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** {cmp['cost_change_pct']:+.1f}% per question (paired difference ${co[0]:.6f}, 95% CI ${co[1]:.6f} to ${co[2]:.6f}).
- **Task success:** {ts[0] * 100:+.1f} points (95% CI {ts[1] * 100:+.1f} to {ts[2] * 100:+.1f}).
- **Accuracy:** {ac[0] * 100:+.1f} points (95% CI {ac[1] * 100:+.1f} to {ac[2] * 100:+.1f}).
- **Latency:** p50 {cmp['p50_latency_change_pct']:+.1f}%, p95 {cmp['p95_latency_change_pct']:+.1f}%.
- **Tokens:** {cmp['tokens_change_pct']:+.1f}% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

{chr(10).join(rows)}

{_ablation_note(summary)}

![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

{chr(10).join(tier_rows)}

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

{chr(10).join(type_rows)}

{('Question types where B is more than 2 points below A: ' + ', '.join(weaker) + '.') if weaker else 'B is within 2 points of A or better on every question type.'}

## Routing and confidence

![routing mix](charts/routing_mix.png)
![reliability](charts/reliability.png)

## How to read this honestly

- "Task success" is strict: the answer must be correct, must flag MOCK_SYNTHETIC data when the evidence is
  synthetic, and must cite a correct source record or document.
- The ablations separate what each part adds: *untuned rules* is the hand-set policy with no calibration
  and default thresholds; *learned router* swaps the rule thresholds for the logistic-regression router
  trained on the train split.
- "First model below benchmark tier" counts questions that started on a smaller model than the benchmark's
  tier label suggests. The cascade can still recover them by escalating, so it is not an error rate.
- Rule fixes (entity lookup, SQL-to-RAG fallback, cue words) were made after inspecting errors on the
  train and validation splits. Early development probes used a stratified sample over all splits before
  the split protocol existed, so a small amount of indirect exposure of test questions cannot be ruled out.
{"- In mock mode the simulator decides correctness from each question's labelled tier (not NeuroRoute's own complexity estimate) with fixed per-tier curves, errors correlated across models, and a simulated judge of limited accuracy, so the size of every gap depends on those assumptions (config/mock_profiles.yaml)." if sim else ""}

## Tuned configuration used

```yaml
{(meta['tuned_config'] or 'none (hand-set rules)').strip()}
```
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--real", action="store_true", help="use the configured Nebius models (costs money)")
    ap.add_argument("--split", default="test", choices=["train", "val", "test"])
    ap.add_argument("--sample", type=int, default=0, help="stratified sample size (0 = whole split)")
    ap.add_argument("--skip", nargs="*", default=[], choices=["adaptive_untuned", "adaptive_learned"])
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
