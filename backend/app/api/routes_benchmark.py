"""Latest benchmark results for the dashboard (read from benchmark/results/, written by scripts/run_benchmark.py)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from app.config import PROJECT_ROOT

router = APIRouter(prefix="/api/benchmark", tags=["benchmark"])
RESULTS = PROJECT_ROOT / "benchmark" / "results"
_RUN_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-(mock|real)$")


def _run_dir(run_id: str | None, results: Path = RESULTS) -> Path:
    if run_id is None:
        latest = results / "latest.txt"
        if not latest.exists():
            raise HTTPException(404, "no benchmark has been run yet (scripts/run_benchmark.py)")
        run_id = latest.read_text(encoding="utf-8").strip()
    if not _RUN_RE.match(run_id) or not (results / run_id / "summary.json").exists():
        raise HTTPException(404, f"unknown benchmark run {run_id!r}")
    return results / run_id


@router.get("/runs")
def runs() -> list[str]:
    return sorted((p.name for p in RESULTS.glob("*") if _RUN_RE.match(p.name)), reverse=True) if RESULTS.exists() else []


@router.get("/latest")
def latest() -> dict[str, Any]:
    return json.loads((_run_dir(None) / "summary.json").read_text(encoding="utf-8"))


@router.get("/{run_id}")
def run(run_id: str) -> dict[str, Any]:
    return json.loads((_run_dir(run_id) / "summary.json").read_text(encoding="utf-8"))


@router.get("/{run_id}/report", response_class=PlainTextResponse)
def report(run_id: str) -> str:
    return (_run_dir(run_id) / "report.md").read_text(encoding="utf-8")


@router.get("/{run_id}/charts/{name}")
def chart(run_id: str, name: str) -> FileResponse:
    if not re.fullmatch(r"[a-z0-9_]+\.png", name):
        raise HTTPException(404, "unknown chart")
    path = _run_dir(run_id) / "charts" / name
    if not path.exists():
        raise HTTPException(404, "unknown chart")
    return FileResponse(path, media_type="image/png")
