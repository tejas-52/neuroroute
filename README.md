# SpectoV HR system, powered by NeuroRoute

**SpectoV HR system** is an enterprise HR platform: employees, recruitment, onboarding and exits,
attendance, leave, deterministic payroll, performance, learning, documents, announcements, reports and
settings, with seven roles enforced on the server and full organisation isolation.

**NeuroRoute** is the self-optimising AI inference engine underneath it (hackathon challenge 02SNH-AI-02,
SNH'26). It plans a different execution graph for every request (model size, retrieval, SQL, tools,
verification), checks the answer with a calibrated confidence score, and escalates to a stronger model only
when needed, within a budget. In the HR system it powers an HR Assistant that answers from each employee's own
records and the policies, CV extraction and transparent skills matching with interview questions, appraisal
preparation, predictive workforce analytics, letter drafting and certificate extraction, and a "find
expertise" search (details in [docs/05](docs/05_hrms_architecture.md#51-ai-features-apphrmsapiai_featurespy-plus-aiask)). AI output is always advisory; it never
calculates or approves payroll and never sees data the asking person may not see.

All people, salaries and documents in the HR system are fictional sample data, labelled as such.

Docs: [HR system architecture, security and status](docs/05_hrms_architecture.md) ·
[engine architecture as built](docs/02_architecture_as_built.md) · [engine results and limitations](docs/03_results.md) ·
[department desks](docs/04_department_desks.md) · [Phase 1 design](docs/01_phase1_architecture.md) ·
[dataset card](docs/spectov_dataset.md).

![Mission Control (open /#/mission, no sign-in): all 241 held-out questions of the real-model run replayed. NeuroRoute $0.53 vs the fixed pipeline $1.36; each route band thickens with its traffic, escalations arc in amber, and NeuroRoute's wrong answers are shown in red](docs/img/hr/mission_control.png)

![NeuroRoute live: measured result on real models (−61% cost, −56% typical response time, −2.1 pts task success, not significant) above the live route of each HR request](docs/img/hr/neuroroute_overview.png)

![An HR Assistant answer: the policy it rests on, and the route NeuroRoute took (small model, 1.7 s, $0.00008)](docs/img/hr/ai_assistant.png)

![HR admin dashboard](docs/img/hr/hr_admin_dashboard.png)

## Quick start (HR system)

```bash
cp .env.example .env          # optional: NEBIUS_API_KEY for real models, HR_* settings
make install                  # .venv with backend deps
make frontend                 # builds the web app into frontend/dist
make run                      # http://localhost:8000 ; first start creates the HR database and sample data
```

Or with Docker (PostgreSQL for HR records): set `HR_DB_PASSWORD` in `.env`, then `docker compose up --build`.

Sign in with a demo account (password `SpectoV-demo-2026` unless `HR_DEMO_PASSWORD` is set; the sign-in
page lists them and signs in with one click):

| Account | Role |
|---|---|
| `superadmin@spectov.example` | Super Admin (platform) |
| `admin@spectov.example` | Company Admin |
| `hr.admin@spectov.example` | HR Admin (salary and personal data) |
| `hr.exec@spectov.example` | HR Executive (no salary access) |
| `manager@spectov.example` | Department Manager |
| `payroll@spectov.example` / `finance@spectov.example` | Payroll Manager (prepares) / Finance Manager (approves) |
| `employee@spectov.example` | Employee |
| `admin@northwind.example` | Company Admin of a second organisation, for isolation checks |

Before showing it to anyone outside your team, set `HR_DEMO_PASSWORD` (or `HR_SHOW_DEMO_ACCOUNTS=false`).
HR commands: `make seed`, `make migrate`, `make reset-hr` (sample data only), `make test-hr`.
The engine console (routing, execution graphs, benchmarks) is at `/#how` for admins, and linked from
**AI Intelligence**. For a demo, open **NeuroRoute live** (`/#/neuroroute`, admins): it replays each AI
request as an animation (complexity → model chosen → confidence check → escalation → answer), plays new
requests live, re-routes a question as you move a cost cap, and compares it with the fixed pipeline.

| HR module | Status |
|---|---|
| Sign-in, roles and permissions, org isolation, audit log, settings | Complete (no SSO/MFA yet) |
| Employees, leave, attendance, payroll, recruitment, onboarding/exits, documents, announcements | Complete |
| Reports, performance, learning, personal-data tools | Partial, see the [status table](docs/05_hrms_architecture.md#6-status) |
| AI features, AI Intelligence, NeuroRoute live | Complete in demo mode (simulated models without `NEBIUS_API_KEY`) |

# NeuroRoute engine

## Result on real models (Nebius, run 20261205-093526)

On 241 held-out test questions, against a fixed pipeline that sends every question to the largest model plus a
checker, NeuroRoute cost **61% less** with a **56% lower typical response time**, and task success was
**2.1 points lower (95% CI −7.5 to +3.3, not a significant difference)**.

The run was re-graded without new model calls (`scripts/rescore_run.py`) after a grader fix: some models
write "PROJ‑011" with a non-breaking hyphen, spell numbers as words, or return code without fences, and the
first grader marked those correct answers wrong. The fix applies the same rules to both pipelines; 13
NeuroRoute and 1 fixed-pipeline answers changed, each checked by hand. The original grades are kept in
`rows.jsonl` (`correct_orig`) and the re-grade is recorded in `summary.json`.

Routing in that run: 59 questions stayed on the small model, 108 on the medium, 6 on the code model, 43
escalated to the large model. Watch all 241 replayed at `/#/mission`. Since that run the engine also routes
images through a vision model, transcribes audio, scales each request's budget with its complexity, lowers
the medium model's reasoning effort on easy questions, and sends record-linking and date questions to the
large model; those changes have been measured only on a 60-question validation sample so far.
To measure real models yourself: `make real` (capped by `NR_BENCH_MAX_USD`).

**Department desks.** The same engine runs an HR People Desk and a Customer Support Desk, each with its
own knowledge base, records, roles and workflows, and access control enforced in the data layer. See
[department desks](docs/04_department_desks.md).

![People Desk as an employee: leave balance from records, a refused salary question, a policy answer](docs/img/desk_hr_employee.png)

![How it works: example questions flow through NeuroRoute into route, cost and confidence panels](docs/img/how_it_works.gif)

![Playground: one request's execution graph, route reasons and confidence signals](docs/img/playground.png)

## Status

| Phase | State |
|---|---|
| 1–2 Research, architecture, tech selection | done |
| 3 Backend foundation | done: config, schemas, execution-graph model, trace store, API |
| 4 Model adapters | done: Nebius (OpenAI-compatible) adapter, mock capability simulator, registry |
| 5 Classification & complexity | done: rule classifier with entity gazetteer, explainable complexity score |
| 6 Routing planner | done: adaptive policy + fixed baseline, budget-aware, reasons for every node and skip |
| 7 Graph executor | done: async DAG, parallel nodes, runtime escalation / verification / SQL→RAG fallback |
| 8 Enterprise data & RAG | done: synthetic tables, SQLite, SQL templates + entity lookup + guarded SQL, hybrid RAG, code tool |
| 9 Learning & calibration | done: learned router, isotonic calibration, thresholds tuned on validation (`config/tuned/`) |
| 10 Monitoring | done: per-request traces, cost/latency/routing/RAG analytics |
| 11 Dashboard | done: React dashboard served by the API at `/`, with an animated "How it works" view |
| 12 Benchmark | done (mock): fixed vs adaptive + ablations on the test split, report and charts |
| 13 Packaging | done: Dockerfile, docker-compose, docs |
| 14 Department desks | done: HR and Support knowledge bases, ingestion and upload, scoped data per persona, desk workflows, dashboard pages, desk benchmark |
| 15 SpectoV HR system | done: 14 modules, 7 roles, PostgreSQL + Alembic, NeuroRoute as background AI service; see [HR docs](docs/05_hrms_architecture.md) |
| Open | real-model benchmark run (needs a machine that can reach Nebius) |

Tests: `cd backend && python -m pytest` (201 tests: 168 engine, 33 HR system).

## Install and run

Requires Python 3.11+ (developed on 3.13) and Node 20+ for the dashboard.

```bash
cd neuroroute
cp .env.example .env         # fill in NEBIUS_API_KEY and model ids; leave empty for mock mode
make install                 # .venv with backend deps
make frontend                # builds the dashboard into frontend/dist
make check-nebius            # lists your models, checks the ids, sends one tiny request
make test                    # backend test suite
make run                     # dashboard + API on http://localhost:8000  (API docs at /docs)
```

With Docker:

```bash
cp .env.example .env         # optional; without a key it runs on mock models
docker compose up --build    # http://localhost:8000
```

Dashboard development with hot reload: `make run` in one terminal, `cd frontend && npm run dev` in another
(http://localhost:5173, proxies `/api` to :8000).

## Train and benchmark

```bash
make train                   # router + calibration + thresholds from train/val splits -> config/tuned/
make bench                   # test split, fixed vs adaptive + ablations -> benchmark/results/<run>/
make bench-real              # real models, 120-question sample, capped by NR_BENCH_MAX_USD
(cd backend && python ../scripts/run_desk_benchmark.py [--set heldout])   # department desks
```

Delete `config/tuned/` to go back to the hand-set rules in `config/routing.yaml`.

## Modes

- `NEUROROUTE_MODE=real` uses Nebius Token Factory (OpenAI-compatible). If the key or a required
  model id is missing, NeuroRoute runs on mock models and says why in `/api/health` and the dashboard.
- `NEUROROUTE_MODE=mock` runs fully offline. Results from mock runs are labelled SIMULATED everywhere.

## API

| Method | Path | What |
|---|---|---|
| GET | `/api/health` | status, requested vs actual provider mode, fallback reasons |
| GET | `/api/config` | model roles, prices, budgets, thresholds in force and their source (never the key) |
| POST | `/api/query` | `{"query": "...", "mode": "adaptive"\|"fixed", "budget": {...}}` |
| GET | `/api/traces`, `/api/traces/{id}` | stored requests with graph, model calls and tool calls |
| GET | `/api/metrics`, `/api/metrics/summary` | live analytics |
| GET | `/api/demo/walkthrough` | six example questions run once per process for the "How it works" view (not stored) |
| GET/POST | `/api/desks`, `/api/desks/{hr\|support}/me`, `/ask`, `/documents` | department desks (persona in `X-NR-Persona`), see [desks](docs/04_department_desks.md) |
| GET | `/api/benchmark/latest`, `/api/benchmark/{run}/report`, `/api/benchmark/{run}/charts/{name}.png` | benchmark results |

## Layout

```
backend/app/{api,core,models,rag,tools,database,monitoring,schemas,evaluation,departments}   FastAPI backend
backend/tests/                                         pytest suite
frontend/                                              React dashboard (built to frontend/dist)
config/models.yaml, routing.yaml, mock_profiles.yaml   model roles, prices, routing rules, simulator
config/tuned/                                          learned router, calibration, tuned thresholds
data/spectov/                                          enterprise dataset (tables, knowledge base, hr/ and support/ desk packs)
benchmark/                                             questions, results/<run>/ reports and charts
scripts/                                               check_nebius, train_and_calibrate, run_benchmark
docs/                                                  architecture, results, dataset card
```

## Data honesty

SpectoV is a real company. Every record carries `data_status`; anything `MOCK_SYNTHETIC` is fictional
test data and NeuroRoute must say so when it uses it.
