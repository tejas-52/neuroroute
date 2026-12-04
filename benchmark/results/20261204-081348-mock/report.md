# NeuroRoute benchmark report — SIMULATED

> **SIMULATED.** These numbers come from the mock capability simulator, not from real models. Model answers, token counts and latencies are simulated; routing, data access (SQL, RAG, tools), confidence, escalation, budgets and scoring are the real code. Treat them as a test of the control logic, not as evidence of real-model quality. Re-run with `--real` for measured numbers.

Run `20261204-081348-mock` · split **test** (241 questions, never used for training or tuning) ·
provider mode **mock** · 8.2s · simulated spend (priced from estimated tokens) $0.8686.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** -77.7% per question (paired difference $-0.001582, 95% CI $-0.001694 to $-0.001474).
- **Task success:** +0.4 points (95% CI -2.9 to +3.3).
- **Accuracy:** +1.7 points (95% CI -2.1 to +5.4).
- **Latency:** p50 -66.4%, p95 +33.0%.
- **Tokens:** -28.0% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

| metric | A: fixed pipeline | B: NeuroRoute (tuned) | B ablation: untuned rules | B ablation: learned router |
|---|---|---|---|---|
| task success (correct + flags synthetic data + cites evidence) | 73.4% | 73.9% | 74.7% | 73.4% |
| answer accuracy | 82.2% | 83.8% | 85.1% | 84.2% |
| avg cost / question (USD) | $0.002037 | $0.000455 | $0.000423 | $0.000689 |
| avg tokens / question | 1,453 | 1,046 | 940 | 954 |
| p50 latency (ms) | 2,946 | 990 | 1,050 | 2,106 |
| p95 latency (ms) | 4,358 | 5,796 | 4,019 | 5,448 |
| model calls / question | 2.00 | 2.49 | 2.06 | 2.27 |
| escalation rate | 0.0% | 23.2% | 34.4% | 14.1% |
| unnecessary escalations (first answer was already right) | 0.0% | 44.6% | 51.8% | 52.9% |
| first model matches benchmark tier | 21.2% | 49.0% | 49.0% | 62.7% |
| first model below benchmark tier | 0.0% | 46.5% | 46.5% | 15.4% |
| first model above benchmark tier | 78.8% | 4.6% | 4.6% | 22.0% |
| confidence ECE (lower is better) | 0.063 | 0.035 | 0.186 | 0.052 |
| Brier score | 0.156 | 0.131 | 0.152 | 0.132 |
| retrieval ran | 100.0% | 45.6% | 45.6% | 45.6% |
| RAG hit rate (right document retrieved, when retrieval ran) | 93.7% | 93.4% | 93.4% | 93.4% |

Tuned vs untuned NeuroRoute: task success -0.8 points, cost +7.6%, ECE 0.035 vs 0.186. Tuning did not help on the test split: lower task success at a higher cost than the hand-set rules.

![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

| tier | n | A accuracy | B accuracy | A cost | B cost |
|---|---|---|---|---|---|
| 1 | 105 | 90.5% | 95.2% | $0.002061 | $0.000233 |
| 2 | 85 | 85.9% | 85.9% | $0.001995 | $0.000462 |
| 3 | 25 | 80.0% | 76.0% | $0.002075 | $0.000870 |
| 4 | 26 | 38.5% | 38.5% | $0.002042 | $0.000928 |

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

| question type | n | A success | B success | B cost vs A |
|---|---|---|---|---|
| complex_multi_step | 19 | 5.3% | 5.3% | 0.41× |
| document_retrieval | 27 | 74.1% | 81.5% | 0.20× |
| general_coding | 4 | 100.0% | 100.0% | 0.02× |
| general_factual | 3 | 100.0% | 100.0% | 0.01× |
| general_math | 14 | 100.0% | 100.0% | 0.05× |
| general_reasoning | 6 | 100.0% | 83.3% | 0.07× |
| general_summarization | 2 | 100.0% | 100.0% | 0.17× |
| multi_table_reasoning | 36 | 77.8% | 72.2% | 0.24× |
| numerical_reasoning | 29 | 72.4% | 75.9% | 0.08× |
| seed | 7 | 71.4% | 85.7% | 0.39× |
| simple_factual_retrieval | 40 | 87.5% | 87.5% | 0.08× |
| source_verification | 14 | 78.6% | 78.6% | 0.59× |
| temporal_reasoning | 21 | 71.4% | 66.7% | 0.36× |
| unanswerable | 19 | 63.2% | 68.4% | 0.36× |

Question types where B is more than 2 points below A: general_reasoning, multi_table_reasoning, temporal_reasoning.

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
- In mock mode the simulator decides correctness from each question's labelled tier (not NeuroRoute's own complexity estimate) with fixed per-tier curves, errors correlated across models, and a simulated judge of limited accuracy, so the size of every gap depends on those assumptions (config/mock_profiles.yaml).

## Tuned configuration used

```yaml
# Written by scripts/train_and_calibrate.py. Overrides config/routing.yaml; delete to go back to hand-set rules.
policy: rules
confidence_thresholds:
  high: 0.85
  low: 0.55
  source: tuned on the validation split
trained:
  provider_mode: mock
  train_n: 797
  val_n: 262
  note: SIMULATED (mock models)
```
