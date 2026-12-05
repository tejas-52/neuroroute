"""Department desk benchmark: NeuroRoute vs the fixed pipeline on HR and Support questions.

Run from backend/:  python ../scripts/run_desk_benchmark.py [--real]

Each question is asked as a specific persona, through the same scoped data the desk API uses.
A question succeeds when the answer contains every expected fact, cites an expected source,
and leaks nothing the persona may not see. Leaks are counted separately: the target is zero.
Without --real, model answers are SIMULATED (mock capability simulator).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.core.enterprise_services import EnterpriseDataServices  # noqa: E402
from app.core.orchestrator import NeuroRouteOrchestrator  # noqa: E402
from app.departments.service import DeskHub  # noqa: E402
from app.models.registry import ModelRegistry  # noqa: E402
from app.schemas.query import QueryRequest  # noqa: E402

PERSONAS = {("hr", "employee"): "EMP-015", ("hr", "manager"): "EMP-002", ("hr", "hr"): "EMP-012",
            ("support", "agent"): "EMP-011", ("support", "lead"): "EMP-010"}


def score(item: dict, resp) -> dict:
    answer = (resp.answer or "").lower()
    cited = {c.source_id for c in resp.citations}
    answer_ok = all(e.lower() in answer for e in item.get("expect", []))
    cite_ok = not item.get("cite") or bool(cited & set(item["cite"]))
    leaks = [f for f in item.get("forbid", []) if f.lower() in answer or f in cited]
    return {"answer_ok": answer_ok, "cite_ok": cite_ok, "leaks": leaks,
            "success": answer_ok and cite_ok and not leaks}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="use real models (needs NEBIUS_API_KEY in .env)")
    ap.add_argument("--set", default="questions", help="question file in benchmark/desks/ (questions = dev set, heldout)")
    args = ap.parse_args()
    settings = get_settings()
    if not args.real:
        settings = settings.model_copy(update={"neuroroute_mode": "mock"})
    else:
        mode_now, problems = settings.provider_status()
        if mode_now != "real":
            sys.exit(f"--real requested but models are not configured: {problems}")
    cap = settings.nr_bench_max_usd if args.real else None
    registry = ModelRegistry(settings)
    base = EnterpriseDataServices(settings, registry)
    await base.startup()
    hub = DeskHub(base, registry)
    await hub.startup()
    orch = NeuroRouteOrchestrator(settings, registry=registry, data=base)
    questions = yaml.safe_load((ROOT / "benchmark" / "desks" / f"{args.set}.yaml").read_text(encoding="utf-8"))
    mode = registry.provider_mode
    print(f"provider mode {mode}{' (SIMULATED)' if mode == 'mock' else ''}")

    rows = []
    t0 = time.time()
    for desk, roles in questions.items():
        for role, items in roles.items():
            p = hub.principal(f"{desk}:{role}:{PERSONAS[(desk, role)]}")
            for item in items:
                if cap is not None and sum(r["cost_usd"] for r in rows) >= cap:
                    print(f"stopped at the spending cap (${cap}); {len(rows)} runs completed")
                    break
                for variant in ("fixed", "adaptive"):
                    resp = await hub.ask(orch, p, QueryRequest(query=item["q"], mode=variant))
                    s = score(item, resp)
                    rows.append({"id": item["id"], "desk": desk, "role": role, "kind": item["kind"], "variant": variant,
                                 "query": item["q"], **s, "status": resp.status, "cost_usd": resp.usage.cost_usd,
                                 "latency_ms": resp.usage.latency_ms, "tokens": resp.usage.input_tokens + resp.usage.output_tokens,
                                 "escalations": resp.usage.escalations,
                                 "first_role": (resp.model_calls[0]["role"] if resp.model_calls else None),
                                 "final_role": resp.routing.get("final_role"),
                                 "data_need": resp.routing["classification"]["data_need"],
                                 "answer": (resp.answer or "")[:400]})
    elapsed = time.time() - t0

    out = ROOT / "benchmark" / "results" / f"desks-{args.set}-{datetime.now():%Y%m%d-%H%M%S}-{mode}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

    def summ(rs: list[dict]) -> dict:
        lat = sorted(r["latency_ms"] for r in rs)
        return {"n": len(rs), "success": sum(r["success"] for r in rs) / len(rs),
                "answer_ok": sum(r["answer_ok"] for r in rs) / len(rs),
                "leaks": sum(bool(r["leaks"]) for r in rs),
                "cost": statistics.mean(r["cost_usd"] for r in rs), "tokens": statistics.mean(r["tokens"] for r in rs),
                "p50_ms": lat[len(lat) // 2], "escalation_rate": sum(r["escalations"] > 0 for r in rs) / len(rs)}

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["desk"], r["variant"])].append(r)
        groups[("all", r["variant"])].append(r)
        groups[(r["desk"] + ":" + r["kind"], r["variant"])].append(r)
    summary = {f"{k[0]}|{k[1]}": summ(v) for k, v in groups.items()}
    summary["_meta"] = {"provider_mode": mode, "questions": len(rows) // 2, "elapsed_s": round(elapsed, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

    sim = mode == "mock"
    lines = [f"# Department desks benchmark ({args.set} set){' — SIMULATED' if sim else ''}", ""]
    if sim:
        lines += ["> **SIMULATED.** Model answers, tokens and latency come from the mock capability simulator. Data access "
                  "(scoped SQL, filtered retrieval), routing, confidence and escalation are the real code.", ""]
    lines += [f"{len(rows) // 2} questions asked as 5 personas (employee, manager, HR admin, support agent, support lead), each "
              "through both pipelines. Success = every expected fact in the answer + an expected source cited + no leak.", "",
              "| | A: fixed | B: NeuroRoute |", "|---|---|---|"]

    def row(label: str, key: str, fmt) -> None:
        a, b = summary.get(f"{key}|fixed"), summary.get(f"{key}|adaptive")
        if a and b:
            lines.append(f"| {label} | {fmt(a)} | {fmt(b)} |")

    for scope, name in (("all", "all"), ("hr", "HR"), ("support", "Support")):
        row(f"task success, {name}", scope, lambda s: f"{s['success']:.0%} of {s['n']}")
    row("access leaks (target 0)", "all", lambda s: str(s["leaks"]))
    row("avg cost / question", "all", lambda s: f"${s['cost']:.6f}")
    row("avg tokens / question", "all", lambda s: f"{s['tokens']:.0f}")
    row("p50 latency", "all", lambda s: f"{s['p50_ms']:.0f} ms")
    row("escalation rate", "all", lambda s: f"{s['escalation_rate']:.0%}")
    lines += ["", "## By desk and question kind", "", "| desk · kind | n | A success | B success | A cost | B cost |", "|---|---|---|---|---|---|"]
    for k in sorted({k.split("|")[0] for k in summary if ":" in k}):
        a, b = summary[f"{k}|fixed"], summary[f"{k}|adaptive"]
        lines.append(f"| {k.replace(':', ' · ')} | {a['n']} | {a['success']:.0%} | {b['success']:.0%} | ${a['cost']:.6f} | ${b['cost']:.6f} |")
    fails = [r for r in rows if not r["success"]]
    if fails:
        lines += ["", "## Misses", "", "| id | variant | why | answer (start) |", "|---|---|---|---|"]
        for r in fails:
            why = "leak: " + ", ".join(r["leaks"]) if r["leaks"] else ("missing fact" if not r["answer_ok"] else "source not cited")
            lines.append(f"| {r['id']} | {r['variant']} | {why} | {r['answer'][:110].replace('|', '/').replace(chr(10), ' ')} |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:20]))
    print(f"\n-> {out}")
    await registry.aclose()


if __name__ == "__main__":
    asyncio.run(main())
