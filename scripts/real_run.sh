#!/usr/bin/env bash
# One command for the real-model evaluation on Nebius. Run from the project root on a machine
# that can reach api.tokenfactory.nebius.com:   make real     (or: bash scripts/real_run.sh)
#
# Needs .env with NEBIUS_API_KEY and the NR_MODEL_* ids (copy .env.example; the check below lists
# the ids your key can use). Spending is capped by NR_BENCH_MAX_USD (default $5) per benchmark.
# Steps:
#   1. check the key and the model ids, and send one tiny request
#   2. general benchmark, stratified sample of the test split, fixed vs NeuroRoute   (~$0.5-2)
#   3. department desks, held-out set 2 (73 questions x 2 pipelines)                 (~$0.2-1)
# Results land in benchmark/results/<run_id>-real/ (report.md, summary.json, rows.jsonl, charts/).
# Real runs use the hand-set routing rules: the tuned files in config/tuned/mock/ are fitted on the
# simulator and are never applied to real models. To tune for real models afterwards: make train-real.
set -euo pipefail
export PYTHONUTF8=1   # Windows: default file encoding is cp1252 otherwise
cd "$(dirname "$0")/.."
SAMPLE="${SAMPLE:-120}"

if [ ! -f .env ]; then
  echo "No .env found. Copy .env.example to .env and fill in NEBIUS_API_KEY and the NR_MODEL_* ids." >&2
  exit 2
fi
PY="${PY:-$(command -v python3)}"
if [ -x .venv/bin/python ]; then PY="$PWD/.venv/bin/python"; fi
"$PY" -c "import fastapi, httpx, yaml, sklearn" 2>/dev/null || {
  echo "Python packages missing. Run: make install   (or: pip install -r backend/requirements-dev.txt)" >&2; exit 2; }

echo "== 1/3 checking Nebius key and model ids"
"$PY" scripts/check_nebius.py --ping

echo "== 2/3 general benchmark on real models (sample of $SAMPLE test questions)"
SKIP=""
# without real-model tuning the ablations equal plain NeuroRoute: skip them and save the money
[ -f config/tuned/real/routing_tuned.yaml ] || SKIP="--skip adaptive_untuned adaptive_learned"
(cd backend && "$PY" ../scripts/run_benchmark.py --real --sample "$SAMPLE" $SKIP)

echo "== 3/3 department desks, held-out set 2, on real models"
(cd backend && "$PY" ../scripts/run_desk_benchmark.py --real --set heldout2)

echo
echo "Done. Reports:"
ls -td benchmark/results/*real* 2>/dev/null | head -2 | sed 's|$|/report.md|'
