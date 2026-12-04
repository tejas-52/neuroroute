# NeuroRoute — results and limitations

> **All numbers below are SIMULATED.** They come from the mock capability simulator, because the
> development sandbox cannot reach Nebius. Routing, SQL, retrieval, tools, confidence, escalation,
> budgets and scoring are the real code. Model answers, token counts and latencies are simulated.
> Run `python ../scripts/run_benchmark.py --real --sample 120` (from `backend/`) to measure real models.
> That run stops at `NR_BENCH_MAX_USD`.

Full report with charts: [`benchmark/results/20261203-211156-mock/report.md`](../benchmark/results/20261203-211156-mock/report.md).

## Setup

- 1,300 benchmark questions: 1,140 SpectoV enterprise questions (financials, projects, products,
  ESG, documents, unanswerable, source checks) and 160 general tasks (maths, coding with unit tests,
  reasoning, summaries, facts).
- Fixed split by hash of the question id: 797 train, 262 validation, 241 test. Training and tuning used
  only train and validation. The table below is the test split.
- A (fixed pipeline): SQL + retrieval + the largest model + a verifier, for every question.
- B (NeuroRoute): per-question graph with the tuned configuration (`config/tuned/`).
- "Task success" is strict: correct answer **and** flags synthetic data when the evidence is synthetic
  **and** cites a correct source record or document.

## Headline (test split, 241 questions)

| | A: fixed | B: NeuroRoute | change |
|---|---|---|---|
| cost per question | $0.00205 | $0.00023 | **−89%** (95% CI of the difference −$0.00192 to −$0.00171) |
| task success | 71.8% | 75.1% | **+3.3 pts** (95% CI +0.8 to +6.2) |
| accuracy | 80.9% | 85.9% | +5.0 pts (95% CI +2.5 to +7.9) |
| p50 latency | 2,956 ms | 405 ms | −86% |
| p95 latency | 4,680 ms | 4,030 ms | −14% |
| tokens per question | 1,456 | 690 | −53% |
| confidence ECE | 0.117 | 0.024 | calibrated |

In simulation, NeuroRoute now answers **better at about a ninth of the cost**: the task-success and
accuracy intervals exclude zero. The gain comes from the cascade: when the deterministic check or the
verifier fails, the adaptive graph escalates to another model, while the fixed pipeline has nothing to
escalate to. Treat it as a result about the control logic until a real-model run confirms it.

### What changed since the previous run (20261203-191614)

The earlier run showed parity (72.2% vs 71.8%, interval including zero) at −91% cost. Building the
department desks exposed a bug: a failed hard check capped the raw confidence at 0.45, but isotonic
calibration ran after the cap and could lift it back to about 0.75, where the answer was accepted after
verification. The cap now also applies after calibration. The fix came from desk testing, not from the
test split, and training and threshold tuning were re-run on train and validation only (they chose the
same thresholds, 0.80 / 0.55). The previous run is kept for comparison.

## Ablations (same test questions)

| variant | task success | cost / question | escalation rate | ECE |
|---|---|---|---|---|
| B tuned (shipped) | 75.1% | $0.00023 | 15.4% | 0.024 |
| B untuned rules (no calibration, thresholds 0.85 / 0.60) | 74.7% | $0.00033 | 24.9% | 0.184 |
| B learned router | 74.3% | $0.00038 | 8.3% | 0.029 |

- **Calibration** fixed the confidence scale (ECE 0.18 → 0.02 on test) and cut cost by 29% against the
  untuned rules with no loss of task success.
- **Learned router** cut under-provisioning (first model below the benchmark's tier label) from 47% to
  15%. It did not beat the rules on the validation objective, because in the simulator the cheap-first
  cascade recovers most under-provisioned questions by escalating. Real models may behave differently,
  so it is worth re-checking with `--real`.

## Department desks

The HR and Support desks have their own question sets and results, including a held-out set where
NeuroRoute scored below the fixed pipeline (79% vs 92%) at about 2% of its cost. See
[department desks](04_department_desks.md).

## What training found and fixed

Running the cascade on the train and validation splits exposed three problems with the hand-set rules.
They were fixed in code, not tuned away:

1. Questions that named a product, project or metric ("Which category does VentureXR fall under?") were
   not recognised as company questions and got no data. Now a gazetteer built from the database marks
   them, and an exact record lookup answers them.
2. When SQL had no template for a question, the model answered with no evidence. Now a retrieval node is
   inserted into the graph at runtime.
3. Cue-word gaps and false positives, for example "capital of Japan" being read as share capital.

Validation task success for the adaptive system rose from 45% to 79% (the fixed pipeline from 57% to 78%).

## Limitations

- **Simulated models.** The simulator's per-tier accuracy curves (`config/mock_profiles.yaml`) set the
  size of every gap. Treat the numbers as a test of the control logic until a real run exists.
- **Some test exposure.** Early development probes used a stratified sample over all splits, before the
  split protocol existed, so indirect exposure of a few test questions cannot be ruled out. Fixes after
  that point were made from train and validation errors only.
- **Hardest questions.** Complex multi-step enterprise questions (tier 4) stay weak for both architectures
  (≈46% accuracy, 5% task success). They need multi-step tool use that neither pipeline does yet.
- **Calibration plateaus.** The isotonic calibration maps a wide range of raw scores to a few values (most
  accepted answers show 0.85). The middle band (0.55–0.80) has few answers and is poorly calibrated.
  Hard-check failures are now capped after calibration, so a plateau can no longer accept them.
- **Unnecessary escalations.** 19% of NeuroRoute's escalations happened when the first answer was
  already right. They cost little here, but they are the main lever for further savings.
- **Web search** is an adapter with no provider configured. It reports "not configured" and does not invent results.
- **Cost estimates.** In mock mode, cost comes from estimated tokens × the listed prices.
