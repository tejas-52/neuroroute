# NeuroRoute — Phase 1: Research, Requirements and Architecture

Version 0.2 · 3 Dec 2026 (model tiers set to Nebius) · Status: **for Tejas's review** (no application code written yet)

Challenge 02SNH-AI-02 · SNH'26 build phase runs 1–6 Dec 2026, evaluation 7–13 Dec.

---

## 0. The one-paragraph pitch

NeuroRoute is a request-level inference planner. For every query it builds a small, explainable execution graph (which model tier, whether to retrieve, whether to query the database, which tools, whether to verify), runs it, scores the answer with a calibrated confidence model built from several independent signals, and either stops or escalates within a hard budget. Every node, decision and token is traced, and a benchmark runs the same 1,140+ questions through a fixed pipeline and through NeuroRoute to show the quality / cost / latency trade-off honestly.

---

## 1. What we already have (inventory, 3 Dec)

| Asset | State | Use in NeuroRoute |
|---|---|---|
| `data/spectov/` 9 tables (CSV/XLSX/JSON), single source `scripts/spectov_data.py` | Built, consistency-checked, every row labelled (`data_status`, `verification_status`) | Enterprise SQL store + RAG source |
| `data/spectov/kb/` 35 docs, 73 chunks | Built, synthetic docs carry a SYNTHETIC banner | Vector index |
| `benchmark/spectov_benchmark.jsonl` 1,140 Qs | Expected answers, `evidence_ids`, `complexity_tier` 1–4, `answerable`, `must_flag_synthetic` | Routing ground truth, confidence calibration, A/B benchmark |
| Application code | **None.** `neuroroute/neuroroute/static/` is an empty leftover folder | Everything from Phase 3 on |

**Gaps against the brief (section 8):**

| Required dataset | Today | Plan |
|---|---|---|
| Company info | ✅ `01_company` | keep |
| Employees | ⚠️ aggregate metrics only (headcount per dept per FY), no people | add `employee_roster` (MOCK_SYNTHETIC), counts must match existing headcounts (12 in FY25, 10 in FY26) |
| Departments | ⚠️ only as metric names | add `departments` dimension with budgets/expenses that reconcile with P&L opex |
| Products/services | ✅ `04_products` | keep |
| Customers | ❌ | add `customers` (~60, MOCK_SYNTHETIC) |
| Sales transactions | ❌ | add `sales_transactions` (~700, monthly), **must sum to mock revenue per FY** (₹18.5 L FY25, ₹42.8 L FY26) and tie to projects/products |
| Support tickets | ❌ | add `support_tickets` (~350 with free-text complaints) — gives "summarise recent complaints" a real RAG+SQL target |
| Financial records | ✅ `02_financials` | keep |
| Operational records | ❌ | add `operations_monthly` (cloud spend, uptime, incidents, deliveries) |

All additions go into `spectov_data.py` so `build_dataset.py` rebuilds and re-checks everything, and every new row is `MOCK_SYNTHETIC / SYNTHETIC`. The benchmark grows by ~250 questions over the new tables (sales trends, department expenses, complaint summaries) using the same template generator, so answers stay computed, not typed.

**Integrity note:** SpectoV is a real company. Synthetic employees get obviously fictional names, never the real directors, and the API always returns the `data_status` of every cited record. The answer composer must say "synthetic" whenever `must_flag_synthetic` applies.

---

## 2. Research summary (what the field says, and what we take from it)

**Routing vs. cascading.** Two families exist. *Routers* predict up front which model should answer (RouteLLM, learned classifiers on query features). *Cascades* try a cheap model first and escalate if a quality check fails (FrugalGPT). Recent work (2026 surveys and the Stanford review below) converges on a hybrid: route first to skip obviously hopeless cheap attempts, then cascade on a *calibrated* confidence signal. The main lesson is that a cascade is only as good as its stop/escalate signal; uncalibrated self-reported confidence makes cascades worse than always using the big model.

→ **NeuroRoute = predictive router + confidence-gated cascade + budget guard.** That is exactly the brief's diagram, and it is what the evidence supports.

**Confidence.** LLM verbalised confidence is badly calibrated. Signals that hold up better: agreement between independent samples or models, evidence overlap (is every number/entity in the answer present in the retrieved evidence?), deterministic checks (recompute arithmetic, run code tests, re-run the SQL), and retrieval scores. These are combined by a small logistic model and then calibrated (Platt/isotonic) on a held-out split, reporting ECE and reliability diagrams.

**Graph execution.** LangGraph (v1.x, stable since late 2025) compiles a `StateGraph` with conditional edges and checkpointing. It handles branching well, but the *topology* is fixed at compile time; per-request graphs mean compiling a graph per request or modelling everything as one big conditional graph, which hides the "different path per query" story. A custom async executor of ~300 lines gives per-request DAGs, runtime node insertion (escalation appends nodes), and a trace format we fully control for the dashboard.

Sources: [Stanford review: route or verify?](https://web.stanford.edu/~shuhuiq/blog/review-routing-cascades.html) · [Dynamic model routing and cascading (arXiv 2603.04445)](https://arxiv.org/html/2603.04445) · [arXiv 2604.23577](https://arxiv.org/html/2604.23577) · [arXiv 2605.07395](https://arxiv.org/html/2605.07395v1) · [LangGraph 1.0 release notes](https://blog.langchain.com/langchain-langgraph-1dot0) · [LangGraph on PyPI mirror (1.2.x)](https://simple-repository.app.cern.ch/project/langgraph) · [FAISS vs Chroma comparison](https://theneuralbase.com/compare/chromadb-vs-faiss/) · [Vector DB comparison 2026](https://www.analyticsvidhya.com/blog/2026/06/vector-database-comparison/)

---

## 3. Requirements

### 3.1 Functional (traceable to the brief)

| ID | Requirement | Acceptance check |
|---|---|---|
| F1 | Classify query: task type (factual, numerical, coding, math, reasoning, summarisation, document, enterprise-data) and severity (simple / moderate / complex / critical) | ≥ 85 % task-type accuracy on labelled set |
| F2 | Complexity score in [0,1] from explainable features | Spearman ρ with benchmark `complexity_tier` reported |
| F3 | Planner emits a per-request DAG with a written reason for every included **and skipped** node | Two different queries → two different graphs (tested) |
| F4 | ≥ 3 model tiers behind one provider interface; swap via env/config only | Mock, OpenAI-compatible and Ollama adapters pass the same contract tests |
| F5 | Data-access decision: SQL, semantic RAG, both, or neither | Measured against benchmark evidence types |
| F6 | RAG with embeddings + vector search + source citations carrying `data_status` | Recall@5 on `evidence_ids` |
| F7 | Tools: calculator, SQL (read-only), document search, code execution (sandboxed subprocess, timeout), web-search adapter (stub unless a key is configured) | Run only when planned; failures handled |
| F8 | Confidence from ≥ 4 signals, calibrated on held-out data | ECE reported before/after calibration |
| F9 | Escalation: up one tier, max depth, never repeats a tier, respects budget | Loop/budget tests |
| F10 | Budget manager: tokens, wall time, money; reserve for final answer | Exhaustion tests produce a graceful partial answer |
| F11 | Cost/latency monitor + per-request trace stored in SQLite | Every model call has tokens, cost, latency, tier |
| F12 | Dashboard: overview, routing graph, cost, performance, RAG, execution details, playground | Demo script |
| F13 | Benchmark A (fixed) vs B (adaptive) with charts and report | Results labelled *simulated* when mock models are used |

### 3.2 Non-functional

- Runs end-to-end with **no API key and no internet** (mock models + offline embeddings). One command to start.
- No secrets in code; `.env.example` only.
- p95 overhead of NeuroRoute's own planning < 50 ms (excluding model calls).
- Deterministic mock mode (seeded) so benchmark runs are reproducible.
- Python 3.11+, typed (mypy-clean core), pytest.

---

## 4. Architecture

### 4.1 Component view

```
                         ┌──────────────── FastAPI ────────────────┐
  React dashboard  ───►  │ /query  /query/stream(SSE)  /traces      │
  (Vite + Tailwind +     │ /metrics  /benchmark  /config            │
   Recharts + ReactFlow) └───────────────┬──────────────────────────┘
                                         │
                       ┌─────────────────▼─────────────────┐
                       │          Orchestrator              │
                       │  1 Classifier  → 2 Complexity      │
                       │  3 Planner (rules | learned policy)│
                       │  4 Graph Executor (async DAG)      │
                       │  5 Confidence  → 6 Escalation      │
                       │        ▲ Budget Manager (guard)    │
                       └──┬──────────┬───────────┬──────────┘
                          │          │           │
             ┌────────────▼┐  ┌──────▼─────┐ ┌───▼──────────────┐
             │ Model layer │  │ Data layer │ │ Tool layer       │
             │ ModelProvider│ │ SQL (RO    │ │ calculator, code │
             │ mock / OAI- │  │ SQLite)    │ │ sandbox, doc     │
             │ compatible /│  │ Vector idx │ │ search, web stub │
             │ Ollama / HF │  │ (FAISS)    │ │                  │
             └─────────────┘  └────────────┘ └──────────────────┘
                          │
                ┌─────────▼──────────┐
                │ Monitor + Tracer   │ → SQLite (traces, model_calls, tool_calls)
                └────────────────────┘
```

### 4.2 Request lifecycle

1. **Classify** (rules + a tiny scikit-learn model): task type, needs-data flags, risk flags (financial figures, "verify", legal/compliance words → *critical*).
2. **Estimate complexity**: weighted features → score ∈ [0,1]. Features: token length, number of entities/periods, comparison/aggregation verbs, multi-hop cues ("then", "and compare"), ambiguity (pronouns without referent, vague time), domain terms, required tools. Weights start hand-set, then fitted against `complexity_tier`.
3. **Plan**: the planner turns (task, complexity, risk, budget) into a DAG spec: `[nodes], [edges], {reason per node}, {reason per skipped node}`. Two interchangeable policies:
   - `RulePolicy` (day one, fully explainable)
   - `LearnedPolicy` (logistic regression / gradient-boosted trees trained on the benchmark's train split, predicting cheapest tier likely to pass; falls back to rules when unsure)
4. **Execute**: async topological execution; independent nodes (e.g. SQL and RAG) run in parallel; every node is wrapped by budget and timeout checks and writes a trace span.
5. **Score confidence** (section 4.5).
6. **Decide**: ≥ τ_high → answer; τ_low..τ_high → add a verification node if budget allows; < τ_low → escalation node inserts `model(tier+1) → verify → confidence` into the *live* graph. Max 2 escalations, each tier used once.
7. **Compose**: final answer + citations (with `data_status`) + synthetic-data disclaimer + full trace id.

### 4.3 Graph model

```python
class Node(BaseModel):
    id: str; kind: NodeKind        # classify|complexity|retrieve|sql|tool|model|verify|confidence|escalate|final
    params: dict; depends_on: list[str]
    reason: str                    # why the planner included it
    status: Literal["pending","running","done","skipped","failed"]
class ExecutionGraph(BaseModel):
    nodes: dict[str, Node]; skipped: dict[NodeKind, str]  # skipped node kinds with reasons
    def insert_after(self, node_id, new_nodes): ...       # used by escalation at runtime
```

Example graphs the system will actually produce:

| Query | Graph |
|---|---|
| "What is SpectoV's CIN?" | classify → T1 model (with KB lookup of 1 chunk) → confidence → final |
| "Which department has the highest expenses in FY26?" | classify → complexity → **SQL** → T1 compose → deterministic check (re-run SQL) → final |
| "Summarise recent customer complaints about the reading app" | classify → complexity → **SQL filter + RAG over ticket text** (parallel) → T2 → confidence → final |
| "Write a Python function to compute monthly revenue growth and test it" | classify → complexity → T3 → **code exec** → verify (tests) → confidence → final |
| Low-confidence path | … T1 → confidence 0.48 → escalate → T2 → verify (T3 judge) → final |

### 4.4 Model tiers and providers

```python
class ModelProvider(Protocol):
    name: str; tier: int
    async def generate(self, req: GenRequest) -> GenResult  # text, input/output tokens, latency, raw, finish_reason
```

**Primary path: real models on Nebius Token Factory** (OpenAI-compatible, base URL `https://api.tokenfactory.nebius.com/v1/`, `Authorization: Bearer $NEBIUS_API_KEY`). Mock models are the offline fallback and the CI/test path only. Chosen from Tejas's catalog (prices USD per 1M input/output tokens, from nebius.com and a 30 Nov 2026 third-party snapshot; **re-checked on first run against `GET /v1/models` and the console price list**):

| Role | Model | ~Price in / out | Why |
|---|---|---|---|
| T1 light | Meta-Llama-3.1-8B-Instruct (fast) | $0.03 / $0.09 | cheapest, lowest latency, fine for single-fact lookups and templated SQL answers |
| T2 medium | gpt-oss-120b | $0.15 / $0.60 | strong reasoning per dollar; general coding, multi-table questions |
| T3 advanced | DeepSeek-V4-Pro | ~$1.32 / $3.96 | hardest multi-step and coding; escalation target |
| Verifier | GLM-5.3 | ~$1.40 / $4.40 | **different model family** from T2/T3, so verification is genuinely independent |
| Code specialist (optional) | Qwen3-Coder-30B-A3B-Instruct | $0.10 / $0.30 | cheap code path the planner can pick for coding tasks |
| Embeddings | bge-multilingual-gemma2 (alt: bge-en-icl, e5-mistral-7b-instruct) | check console | served by Nebius, so it also removes the huggingface.co block; local TF-IDF/BM25 stays as the offline fallback |

Roughly 44× price spread between T1 and T3, which is what gives routing room to save money. Exact model IDs (e.g. `openai/gpt-oss-120b`) are read from env vars and validated at startup against `/v1/models`, so a renamed model fails loudly, not silently.

**Environment variables** (`.env`, never committed; `.env.example` ships with blanks):

```
NEUROROUTE_MODE=real            # real | mock
NEBIUS_API_KEY=                 # from Token Factory console > API keys
NEBIUS_BASE_URL=https://api.tokenfactory.nebius.com/v1/
NR_MODEL_T1=                    # e.g. the Llama-3.1-8B-Instruct id from /v1/models
NR_MODEL_T2=
NR_MODEL_T3=
NR_MODEL_VERIFIER=
NR_MODEL_CODE=                  # optional
NR_EMBED_MODEL=
NR_BUDGET_USD_PER_REQUEST=0.02
NR_BENCH_MAX_USD=5              # hard cap for any benchmark run
```

**Benchmark cost control:** a full real run (fixed T3 pipeline over ~1,600 questions) is estimated before it starts and refuses to exceed `NR_BENCH_MAX_USD`; the default real run is a stratified sample, and batch pricing (50 %) is used where the API offers it.

| Tier | Mock profile (fallback) |
|---|---|
| T1 | fast, cheap, weak on multi-hop |
| T2 | moderate |
| T3 / verifier | slow, expensive, strong |

Configured in `config/models.yaml` (endpoint, model id from env, `$ / 1M` input & output tokens, timeout). Adapters: `MockProvider`, `OpenAICompatibleProvider` (covers OpenAI, Groq, Together, OpenRouter, vLLM, LM Studio, Ollama's `/v1`), optional `HFLocalProvider`. Prices are inputs, not claims; the report prints the price table used.

**How the mock models stay honest.** A mock cannot really "know" anything, so the mock is a *capability simulator*:
- The parts that are genuinely computed stay real: SQL results, calculator, retrieval, code execution, answer composition from evidence (extractive templates).
- What is simulated is the generative model's reliability: each tier has a published capability profile `P(correct | tier, task type, difficulty)`; a seeded RNG decides whether the mock returns the evidence-grounded answer or a plausible corruption (wrong number, wrong entity, missing synthetic flag, hallucinated citation). Latency and token counts are drawn from per-tier distributions.
- Consequence: mock benchmark numbers demonstrate that **the routing machinery works** (routes, escalates, catches corruptions with its checks), not how good real LLMs are. Every mock chart is stamped **SIMULATED**. The headline results come from the real Nebius run.

### 4.5 Confidence engine

Signals (each in [0,1], missing ones are masked, not zero-filled):

| Signal | How |
|---|---|
| `retrieval_rel` | max/mean similarity of cited chunks, rerank margin |
| `evidence_support` | fraction of numbers/entities in the answer that appear in SQL rows or chunks |
| `consistency` | agreement of 2 cheap samples (T1 only, if budget) |
| `check_pass` | deterministic: SQL re-run, calculator recompute, code tests |
| `verifier` | independent higher-tier judge verdict (only when planned) |
| `policy` | synthetic flag present when required; refusal when the data says not applicable |
| `self_report` | model's own confidence; **low weight, never decisive** |

`p = calibrate(logistic(w · signals))`. Weights fitted on the benchmark train split, calibrated (isotonic) on the validation split, reported on the test split (60/20/20, stratified by tier and type, fixed seed). Thresholds τ_high = 0.85, τ_low = 0.60 start as the brief suggests and are then swept on validation to pick the best cost/quality point.

### 4.6 Budget manager

Per-request budget `{max_tokens, max_ms, max_usd}` from defaults or the request. Before each node: estimate its cost from the provider profile; refuse nodes that would eat the **final-answer reserve** (default 15 %). Escalation needs `remaining ≥ estimated(next tier) + reserve`. On exhaustion: return the best answer so far with `confidence`, `budget_exhausted=true` and an explanation.

### 4.7 Data access: SQL vs RAG vs both vs neither

- **SQL**: aggregations, rankings, time comparisons, filters on structured fields. Two-layer: (1) intent → parameterised query templates (safe, fast, used by T1), (2) text-to-SQL by T2/T3 against a read-only SQLite connection with a table allowlist, `SELECT`-only check, row limit and timeout.
- **RAG**: policies, descriptions, complaint text, anything answered only in KB documents.
- **Both**: "summarise complaints from enterprise customers in Q3" (SQL filter → RAG over the filtered ticket ids).
- **Neither**: general coding/maths/reasoning not about SpectoV.

### 4.8 Storage

- `spectov.db` (SQLite, read-only at runtime) built from the CSVs.
- `neuroroute.db` (SQLite via SQLAlchemy 2): `requests, graph_nodes, model_calls, tool_calls, retrievals, benchmark_runs`. Same models work on PostgreSQL by changing `DATABASE_URL`.
- `index/` FAISS flat index + chunk metadata (73 KB chunks + ticket texts; flat index is exact and instant at this size).

---

## 5. Technology choices (with trade-offs)

| Area | Choice | Why | Limitation / alternative |
|---|---|---|---|
| API | FastAPI + Pydantic v2 + asyncio | async fan-out for parallel nodes, typed schemas, auto OpenAPI docs, SSE for live graph | — |
| Graph engine | **Custom async DAG executor** | per-request topology, runtime node insertion, own trace format, zero heavy deps | we own the bugs; LangGraph adapter can be added later if judges ask |
| LangGraph | Evaluated, not used for core | great for persistent agent state & human-in-the-loop | static compiled topology hides the per-query graph story; adds the LangChain dependency tree |
| Embeddings | **Nebius embeddings API** (bge-multilingual-gemma2); offline TF-IDF/LSA fallback | no PyTorch, no model download, same key as the LLMs | network dependency; vectors cached to disk so the index is built once |
| Vector store | FAISS (`faiss-cpu`, verified installable) | in-process, exact, tiny corpus | no metadata filtering → we filter in Python; Chroma is the alternative if persistence/filtering matters more than deps |
| Lexical | BM25 (`rank-bm25`) hybrid | IDs like "PRD-009" and "FY 2025-26" are matched badly by pure embeddings | — |
| Learned routing/calibration | scikit-learn | small, explainable, fast | — |
| Code tool | subprocess sandbox (timeout, no network, temp dir, resource limits) | simple, works in Docker | not a real security boundary; documented |
| DB | SQLite → PostgreSQL via URL | zero setup | concurrency limits, fine for demo |
| Frontend | **React + Vite + TypeScript + Tailwind + Recharts + React Flow (@xyflow/react)** | SPA built to static files and served by FastAPI = one process, one port; React Flow draws the execution graph with executed/skipped/escalated styling | Next.js adds SSR we don't need |
| Logging | `structlog` JSON + trace ids | request-level tracing | OpenTelemetry export is optional later |
| Packaging | `uv`/pip + `docker-compose` | one-command run | — |
| Token counting | provider-reported usage; `len/4` estimate in mock mode | no tokenizer downloads | estimates labelled as such |

---

## 6. Proposed directory structure

Kept close to the brief; two deliberate changes: the existing `data/spectov` stays where it is (its build scripts and the other thread depend on those paths), and config lives in YAML so swapping models never touches code.

```
neuroroute/
├── backend/
│   ├── app/
│   │   ├── main.py  config.py
│   │   ├── api/            routes_query.py routes_traces.py routes_metrics.py routes_benchmark.py
│   │   ├── core/           classifier.py complexity.py planner.py policies.py graph.py
│   │   │                   graph_executor.py confidence.py escalation.py budget.py composer.py
│   │   ├── models/         base.py mock.py openai_compat.py hf_local.py registry.py
│   │   ├── rag/            embedder.py index.py retriever.py loaders.py (pdf/txt/csv/docx)
│   │   ├── tools/          calculator.py sql_tool.py code_exec.py doc_search.py web_search.py
│   │   ├── database/       enterprise.py (read-only spectov.db) store.py (traces) models.py
│   │   ├── monitoring/     tracer.py costs.py metrics.py
│   │   └── schemas/
│   ├── tests/              unit/ integration/ e2e/
│   └── pyproject.toml
├── frontend/               Vite React app (src/pages, src/components)
├── config/                 models.yaml routing.yaml budgets.yaml
├── data/spectov/           ← existing dataset (+ new tables)
├── benchmark/              ← existing questions + general_tasks.jsonl + runner + results/
├── docs/                   ← this file, data card, final report
├── scripts/                build_index.py build_db.py run_benchmark.py demo_seed.py
├── .env.example  README.md  docker-compose.yml  Makefile
```

---

## 7. Benchmark design (Architecture A vs B)

- **Datasets:** SpectoV benchmark (1,140 + ~250 new) **plus** a new `general_tasks` set (~200) of coding (with unit tests), arithmetic/maths (checkable), reasoning and summarisation items, because the routing story needs non-enterprise queries too.
- **A — Fixed:** every query → T3 model, always RAG, always verify. This is the "equivalent quality" baseline. A second cheap baseline (always T1) shows the quality floor.
- **B — NeuroRoute:** adaptive.
- **Split:** 60/20/20 train/val/test, fixed seed; policies and calibration never see test.
- **Metrics:** accuracy (exact / numeric tolerance / LLM-judge for free text), synthetic-flag compliance, refusal correctness on unanswerable, avg/p50/p95 latency, tokens in/out, cost per request, routing accuracy vs `complexity_tier`, escalation rate, unnecessary escalation rate (escalated though T_lower answer was already correct), ECE + reliability diagram, task success, retrieval Recall@5 / MRR on `evidence_ids`.
- **Output:** `benchmark/results/<run_id>/` JSON + CSV + PNG charts + `report.md`, every page stamped *SIMULATED (mock models)* or *REAL (provider, date)*. Pareto plot (cost vs accuracy) is the headline chart.

---

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Time: build phase ends 6 Dec (3 days)**, 13 phases | High | Compressed plan below; phases 2–10 are backend days; frontend is one focused day; cut list ready |
| Mock results look "rigged" to judges | Low now | Headline numbers come from real Nebius models; mock only for offline tests |
| `api.tokenfactory.nebius.com` and huggingface.co are blocked from the cloud build sandbox (checked: proxy 403) | High | Either a project cloud environment that allows `api.tokenfactory.nebius.com` with `NEBIUS_API_KEY` as a secret, or real runs happen on Tejas's laptop. Code and mock tests are built here either way |\n| API spend during benchmarking | Medium | pre-run cost estimate, `NR_BENCH_MAX_USD` hard cap, stratified sample |
| Overfitting the router to our own benchmark templates | Medium | held-out test split; paraphrase questions; report per-type results |
| Text-to-SQL safety | Medium | read-only connection, SELECT allowlist, row/time limits, templates first |
| Code-exec sandbox | Medium | subprocess + timeout + no network in Docker; documented as demo-grade |
| Calibration with small classes (tier 4 = 124 Qs) | Low | isotonic only when n is large enough, else Platt; report CIs |
| Real company + synthetic data confusion | Medium | labels end-to-end, disclaimer in every synthetic answer, fictional names |

---

## 9. Compressed delivery plan

| When | Phases | Outcome |
|---|---|---|
| Wed 3 Dec | 1 (this doc) → review | Agreed architecture |
| Thu 4 Dec | 2–7 + data extension | Backend skeleton, providers + mocks, classifier, complexity, planner, graph executor; `/query` works in mock mode with traces; tests |
| Fri 5 Dec | 8–10, 12 (benchmark part) | SQL + RAG, confidence + calibration, escalation, budget, cost monitor; first A/B run |
| Sat 6 Dec | 11, 12 (tests), 13 | Dashboard + playground, final benchmark, README, docker-compose, demo script |

**Cut list if time runs short (in order):** HF local provider → web-search adapter (keep stub) → DOCX/PDF loaders beyond TXT/CSV/MD → PostgreSQL docker service → learned policy (keep rule policy + learned calibration).

---

## 10. Decisions taken (unless you object)

1. Custom graph executor, not LangGraph.
2. React + Vite SPA served by FastAPI (one port).
3. FAISS + hybrid BM25; offline embedding fallback.
4. Keep `data/spectov/`, `benchmark/`, `docs/` paths; add `backend/`, `frontend/`, `config/`, `scripts/`.
5. Fixed baseline = always T3 + RAG + verify.
6. Synthetic employees get fictional names; every new row `MOCK_SYNTHETIC`.
7. Employee-cost realism (open item from the dataset thread): left unchanged for now, since changing it alters seed answers.

## 11. Open questions for Tejas

1. ~~Real model access~~ Decided 3 Dec: Nebius Token Factory, real models primary, mock fallback.
2. Should the code go into a **GitHub repository** (private, under your account) as we build, or stay in the project folder until submission? Recommended: a private repo from Phase 3, so judges can see commit history.
