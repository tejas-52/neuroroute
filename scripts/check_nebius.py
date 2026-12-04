"""List the models your Nebius key can use and check NeuroRoute's model ids against them.

Usage (from the project root, with .env filled in):
    python scripts/check_nebius.py            # list models + check config
    python scripts/check_nebius.py --ping     # also send one tiny request to the T1 model

Prints model ids only; never prints the key.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ping", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    if not s.nebius_api_key:
        print("NEBIUS_API_KEY is not set (.env or environment).")
        return 2
    headers = {"Authorization": f"Bearer {s.nebius_api_key.get_secret_value()}"}
    base = s.nebius_base_url.rstrip("/")
    r = httpx.get(f"{base}/models", headers=headers, timeout=30)
    r.raise_for_status()
    available = sorted(m["id"] for m in r.json().get("data", []))
    print(f"{len(available)} models available.")
    wanted = ["llama-3.1-8b", "gpt-oss-120b", "deepseek-v4-pro", "glm-5.3", "qwen3-coder-30b", "bge"]
    for w in wanted:
        hits = [m for m in available if w in m.lower()]
        print(f"  {w:18} -> {hits or 'not found'}")
    ok = True
    for role, spec in s.model_specs().items():
        if not spec.model_id:
            print(f"[{'skip' if spec.optional else 'MISSING'}] {role}: no model id set")
            ok = ok and spec.optional
        elif spec.model_id not in available:
            print(f"[NOT AVAILABLE] {role}: {spec.model_id}")
            ok = False
        else:
            print(f"[ok] {role}: {spec.model_id}")
    if s.nr_embed_model:
        print(f"[{'ok' if s.nr_embed_model in available else 'NOT AVAILABLE'}] embedding: {s.nr_embed_model}")
    if args.ping and s.nr_model_t1:
        body = {"model": s.nr_model_t1, "max_tokens": 8,
                "messages": [{"role": "user", "content": "Reply with the word ready."}]}
        p = httpx.post(f"{base}/chat/completions", headers=headers, json=body, timeout=60)
        p.raise_for_status()
        data = p.json()
        print("ping:", data["choices"][0]["message"]["content"].strip(), "| usage:", data.get("usage"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
