# NeuroRoute — results and limitations

> **All numbers below are SIMULATED.** They come from the mock capability simulator, because the
> development sandbox cannot reach Nebius. Routing, SQL, retrieval, tools, confidence, escalation,
> budgets and scoring are the real code. Model answers, token counts and latencies are simulated.
> Run `python ../scripts/run_benchmark.py --real --sample 120` (from `backend/`) to measure real models.
> That run stops at `NR_BENCH_MAX_USD`.

Full report with charts: [`benchmark/results/20261204-081348-mock/report.md`](../benchmark/results/20261204-081348-mock/report.md).

> **The simulator was rebuilt on 4 Dec 2026, and the numbers changed.** The earlier runs (kept in
> `benchmark/results/2026120*-mock`) graded NeuroRoute in a world it defined: the simulated models'
> difficulty came from NeuroRoute's own complexity estimate, errors were independent across models, and
> the simulated verifier was close to an oracle. So escalation was a free, independent re-roll with a
> near-perfect check, and that produced the earlier "+3.3 points" quality gain. The simulator now takes
> difficulty from each question's labelled tier, correlates errors across models and the judge, and gives
> the judge a realistic accuracy (about 0.92 on easy questions, 0.6 on the hardest). See
> `config/mock_profiles.yaml` and [the review](reviews/2026-12-04_engineering_review.md).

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
| cost per question | $0.00204 | $0.00046 | **−78%** (95% CI of the difference −$0.00169 to −$0.00147) |
| task success | 73.4% | 73.9% | +0.4 pts (95% CI −2.9 to +3.3): **parity** |
| accuracy | 82.2% | 83.8% | +1.7 pts (95% CI −2.1 to +5.4) |
| p50 latency | 2,946 ms | 990 ms | −66% |
| p95 latency | 4,359 ms | 5,797 ms | +33% (escalated questions run several models in a row) |
| tokens per question | 1,453 | 1,046 | −28% |
| confidence ECE | 0.063 | 0.035 | |

The honest claim from the simulator is **the same quality at about a fifth of the cost**, not better
quality. The quality intervals include zero. Whether real models keep this trade-off is what `make real`
measures.

### What else changed on 4 Dec

- **Calibration** is now Platt scaling (a logistic curve). The isotonic map it replaced had flat steps that
  sent most raw scores to the same value, so the router could not tell weak answers from strong ones.
  When raw confidence does not predict correctness on the train split, training now keeps the raw score
  instead of shipping a map that flattens or inverts the ranking.
- **Confidence signals.** Code that merely runs no longer counts as a passed test; an answer that says
  "not available" when evidence was found is pushed to escalate; a number only counts as supported when
  it appears in the evidence with the same unit ("6-month", not just "6"); an answer backed only by the
  model's own view is never accepted outright; a cut-off (truncated) answer always escalates.
- **Database lookups behind derived questions** ("how much did X change", "growth", "combined") are now
  evidence for the model to compute from, not a ready answer with a hard check.
- **Tuned files are per provider mode** (`config/tuned/mock/`, `config/tuned/real/`): simulator-fitted
  thresholds and calibration are never applied to real models.

## Ablations (same test questions)

| variant | task success | cost / question | escalation rate | ECE |
|---|---|---|---|---|
| B tuned (shipped) | 73.9% | $0.00046 | 23.2% | 0.035 |
| B untuned rules (no calibration, thresholds 0.85 / 0.60) | 74.7% | $0.00042 | 34.4% | 0.186 |
| B learned router | 73.4% | $0.00069 | 14.1% | 0.052 |

- **Tuning did not help on the test split** under the new simulator: the hand-set rules were slightly
  better and cheaper. Calibration still improves the confidence scale (ECE 0.19 → 0.04), which matters for
  the confidence numbers shown to users, but not for routing quality here.
- **Learned router** cut under-provisioning (first model below the benchmark's tier label) from 47% to 15%,
  at a higher cost and no gain in task success.

## Department desks

The HR and Support desks have their own question sets. On the new 73-question held-out set (written
4 Dec, after the fixes), NeuroRoute scored **84% vs 90%** for the fixed pipeline on its first run, at
about 1.4% of the cost, with no access leaks. After two later fixes found by looking at its misses
(calibration, uncorroborated answers), it scored 85% vs 90% at about 20% of the cost; that second
number is no longer a held-out result. See [department desks](04_department_desks.md).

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
- **Confidence ranks poorly in the simulator.** The confidence score barely separates right from wrong
  answers here (AUC about 0.5). The largest single cause: the SQL template matcher sometimes answers the
  nearest field rather than the one asked (e.g. operating expenses including employee costs when the
  question excludes them), and that answer then passes its own hard check. Fixing the matcher's
  precision is the next most valuable change.
- **Unnecessary escalations.** About 40% of NeuroRoute's escalations happened when the first answer was
  already right. They are the main lever for further savings.
- **Tools differ between pipelines.** The fixed pipeline does SQL + retrieval + the largest model + a
  verifier, but no calculator; NeuroRoute adds the calculator when a question needs one. Part of its
  tier-1 accuracy edge comes from that.
- **Web search** is an adapter with no provider configured. It reports "not configured" and does not invent results.
- **Cost estimates.** In mock mode, cost comes from estimated tokens × the listed prices.
