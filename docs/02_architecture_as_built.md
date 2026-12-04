# NeuroRoute — architecture as built

This describes the system as it exists in the code (Phases 2–13). The design rationale and the
alternatives considered are in [`01_phase1_architecture.md`](01_phase1_architecture.md).

## One request, end to end

```
query ─► classify ─► complexity ─► planner ─► execution graph (per request) ─► final answer
                                     │            │
                                     │            ├─ sql ─┐            (parallel when both needed)
                                     │            ├─ retrieve ─┤
                                     │            ├─ tool (calculator / code_exec / web_search)
                                     │            ├─ model_<role>
                                     │            ├─ confidence ─► accept │ verify │ escalate
                                     │            │                 (verify / escalate / fallback nodes
                                     │            │                  are inserted at runtime)
                                     │            └─ final (best candidate, citations, synthetic-data note)
                                     └─ budget tracker (USD, tokens, time, 15% reserved for the final step)
```

| Step | Code | What it decides, and why it is explainable |
|---|---|---|
| Input classifier | `core/classifier.py`, `core/text_features.py` | task type, data need (none / sql / rag / both), tools, risk flags. Every decision lists the cue words that fired. A gazetteer of product, project and metric names from the database marks questions that name them as company data. |
| Complexity estimator | `core/complexity.py` | score 0–1 from nine weighted features (length, reasoning, multi-hop, aggregation, temporal, domain, ambiguity, tools, task base). The top contributions are returned as "drivers". |
| Planner | `core/planner.py` | first model tier from complexity thresholds (or the learned router), raised for risky or SQL+RAG questions, lowered if the budget can't afford it. Builds the graph; every node and every skipped step carries a reason. |
| Graph executor | `core/graph_executor.py`, `schemas/graph.py` | async DAG; ready nodes run in parallel; node timeouts; max 40 nodes; failed or skipped nodes count as finished so the graph never hangs. Nodes can be inserted at runtime. |
| Data | `core/enterprise_services.py`, `tools/sql_tool.py`, `rag/` | SQL: 14 reviewed intent templates, an entity/metric lookup, and guarded text-to-SQL (real mode only: SELECT-only, single statement, known tables, row limit, read-only connection, time limit). RAG: dense (Nebius embeddings, or offline TF-IDF+SVD) + BM25 + exact-ID boost, FAISS index. If SQL can't answer and no retrieval was planned, a retrieval node is inserted at runtime. |
| Confidence | `core/confidence.py` | weighted mean of available signals (verifier verdict, deterministic check, evidence support, retrieval relevance, policy, tier prior, self-report at half weight). Missing signals are left out, not scored 0. A failed check or verifier caps the score at 0.45 (before and after calibration); an answer with no corroboration caps at 0.80. Isotonic calibration fitted on the train split. |
| Escalation | `core/escalation.py` | ≥ high: accept. Between low and high: verify once with a cheaper model from a different family. < low: escalate to the next tier, never reusing a model, at most `NR_MAX_ESCALATIONS`, only if the budget allows. |
| Final | `graph_executor.handle_final` | picks the best-scoring candidate, cites record and document ids that appear in both the answer and the evidence, and appends a note when any source is MOCK_SYNTHETIC. |
| Monitoring | `database/store.py`, `monitoring/metrics.py` | every request, model call and tool call is stored (SQLite via SQLAlchemy) with tokens, cost, latency and the full graph. `/api/metrics` aggregates them. |

## Models

Roles and prices are in `config/models.yaml`; model ids come from `.env`.

| Role | Default model (Nebius) | Used for |
|---|---|---|
| t1 | Meta-Llama-3.1-8B-Instruct | simple questions |
| t2 | gpt-oss-120b | moderate questions, SQL+RAG synthesis, text-to-SQL |
| t3 | DeepSeek-V4-Pro | complex questions; the fixed pipeline's only model |
| verifier | GLM-5.3 | PASS/FAIL checks (different family from the answer model) |
| code | Qwen coder (optional) | coding tasks |

With no API key, or a missing model id, every role falls back to the mock capability simulator and
every response says `SIMULATED`.

## Learning and tuning (Phase 9)

`scripts/train_and_calibrate.py` uses only the train and validation splits (`split = sha256(id) % 100`:
<60 train, <80 val, rest test):

1. trains a multinomial logistic-regression router on the same features (stored as JSON coefficients,
   no pickle);
2. compares rules vs learned routing on validation and keeps the better one (objective: task success
   minus 0.05 × cost relative to the fixed pipeline);
3. fits isotonic calibration of answer correctness on raw confidence (train split);
4. sweeps the confidence thresholds on validation.

Outputs go to `config/tuned/`. The hand-set `config/routing.yaml` is never rewritten, and deleting
`config/tuned/` returns to the hand-set rules. Threshold precedence: environment variables, then the
tuned file, then defaults. `/api/config` reports which one is in force.

## Dashboard (Phase 11)

React 19 + Vite + TypeScript + Tailwind 4 + Recharts + React Flow in `frontend/`, built to
`frontend/dist` and served by FastAPI at `/`. Pages: How it works (animated: six example questions run
through the real pipeline once per server start, via `/api/demo/walkthrough`, then cycled with particle flows
into route, cost and confidence panels; respects reduced-motion), Overview, Playground, Executions (every stored
request with its graph, model calls, tool calls, confidence signals and budget), Routing, Cost,
Performance, RAG. Benchmark panels read `/api/benchmark/latest` and carry a SIMULATED badge when the
run used mock models.

## API

| Method | Path | What |
|---|---|---|
| GET | `/api/health` | status, requested vs actual provider mode, fallback reasons |
| GET | `/api/config` | model roles, prices, budgets, thresholds in force and their source (never the key) |
| POST | `/api/query` | `{"query": "...", "mode": "adaptive"\|"fixed", "budget": {"max_usd", "max_tokens", "max_ms"}}` |
| GET | `/api/traces`, `/api/traces/{id}` | stored requests, with graph, model calls and tool calls |
| GET | `/api/metrics`, `/api/metrics/summary` | live analytics (cost by model, routing mix, RAG, series) |
| GET | `/api/benchmark/latest`, `/api/benchmark/runs`, `/api/benchmark/{run}`, `/{run}/report`, `/{run}/charts/{name}.png` | benchmark results |

## Department desks

`app/departments/` adds per-department knowledge bases, ingestion, personas, scoped data and SQL workflows on top of the same orchestrator (`orchestrator.run(..., data=scoped, cues=desk_cues)`). See [department desks](04_department_desks.md).

## Security and data rules

- API keys live only in `.env` / the environment. No endpoint, log line or script prints them.
- The enterprise database is opened read-only; generated SQL is checked before it runs.
- Code execution runs Python in an isolated subprocess (`-I`, temp dir, CPU/memory/file limits, timeout).
- Every record keeps its `data_status`. Answers that use MOCK_SYNTHETIC records say so.
- Synthetic people never use the real directors' names.
