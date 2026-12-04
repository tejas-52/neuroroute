# NeuroRoute benchmark report — SIMULATED

> **SIMULATED.** These numbers come from the mock capability simulator, not from real models. Model answers, token counts and latencies are simulated; routing, data access (SQL, RAG, tools), confidence, escalation, budgets and scoring are the real code. Treat them as a test of the control logic, not as evidence of real-model quality. Re-run with `--real` for measured numbers.

Run `20261203-191614-mock` · split **test** (241 questions, never used for training or tuning) ·
provider mode **mock** · 5.8s · simulated spend (priced from estimated tokens) $0.7004.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** -90.9% per question (paired difference $-0.001861, 95% CI $-0.001951 to $-0.001771).
- **Task success:** +0.4 points (95% CI -3.3 to +4.1).
- **Accuracy:** +1.7 points (95% CI -2.1 to +5.4).
- **Latency:** p50 -86.3%, p95 -39.4%.
- **Tokens:** -56.1% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

| metric | A: fixed pipeline | B: NeuroRoute (tuned) | B ablation: untuned rules | B ablation: learned router |
|---|---|---|---|---|
| task success (correct + flags synthetic data + cites evidence) | 71.8% | 72.2% | 74.7% | 73.0% |
| answer accuracy | 80.9% | 82.6% | 85.1% | 82.6% |
| avg cost / question (USD) | $0.002048 | $0.000187 | $0.000327 | $0.000344 |
| avg tokens / question | 1,456 | 639 | 812 | 592 |
| p50 latency (ms) | 2,956 | 405 | 770 | 718 |
| p95 latency (ms) | 4,680 | 2,838 | 3,862 | 3,442 |
| model calls / question | 2.00 | 1.43 | 1.74 | 1.32 |
| escalation rate | 0.0% | 7.5% | 24.9% | 4.1% |
| unnecessary escalations (first answer was already right) | 0.0% | 11.1% | 50.0% | 20.0% |
| first model matches benchmark tier | 21.2% | 49.0% | 49.0% | 62.7% |
| first model below benchmark tier | 0.0% | 46.5% | 46.5% | 15.4% |
| first model above benchmark tier | 78.8% | 4.6% | 4.6% | 22.0% |
| confidence ECE (lower is better) | 0.187 | 0.072 | 0.184 | 0.054 |
| Brier score | 0.128 | 0.131 | 0.167 | 0.134 |
| retrieval ran | 100.0% | 45.6% | 45.6% | 45.6% |
| RAG hit rate (right document retrieved, when retrieval ran) | 93.7% | 93.4% | 93.4% | 93.4% |

Tuned vs untuned NeuroRoute: task success -2.5 points, cost -42.8%, ECE 0.072 vs 0.184. Tuning bought lower cost with some task success: the validation objective weighs both, so this is the chosen trade-off, not a free gain.

![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

| tier | n | A accuracy | B accuracy | A cost | B cost |
|---|---|---|---|---|---|
| 1 | 105 | 91.4% | 92.4% | $0.002067 | $0.000075 |
| 2 | 85 | 77.6% | 81.2% | $0.002010 | $0.000154 |
| 3 | 25 | 84.0% | 84.0% | $0.002075 | $0.000364 |
| 4 | 26 | 46.2% | 46.2% | $0.002072 | $0.000580 |

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

| question type | n | A success | B success | B cost vs A |
|---|---|---|---|---|
| complex_multi_step | 19 | 5.3% | 5.3% | 0.29× |
| document_retrieval | 27 | 70.4% | 77.8% | 0.05× |
| general_coding | 4 | 100.0% | 100.0% | 0.08× |
| general_factual | 3 | 100.0% | 100.0% | 0.00× |
| general_math | 14 | 100.0% | 100.0% | 0.04× |
| general_reasoning | 6 | 100.0% | 83.3% | 0.03× |
| general_summarization | 2 | 100.0% | 100.0% | 0.01× |
| multi_table_reasoning | 36 | 77.8% | 75.0% | 0.06× |
| numerical_reasoning | 29 | 55.2% | 58.6% | 0.08× |
| seed | 7 | 85.7% | 85.7% | 0.01× |
| simple_factual_retrieval | 40 | 87.5% | 85.0% | 0.05× |
| source_verification | 14 | 78.6% | 85.7% | 0.13× |
| temporal_reasoning | 21 | 61.9% | 66.7% | 0.17× |
| unanswerable | 19 | 78.9% | 73.7% | 0.08× |

Question types where B is more than 2 points below A: general_reasoning, multi_table_reasoning, simple_factual_retrieval, unanswerable.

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
- In mock mode the simulator decides correctness from the complexity score with fixed per-tier curves, so the size of every gap depends on those curves (config/mock_profiles.yaml).

## Tuned configuration used

```yaml
# Written by scripts/train_and_calibrate.py. Overrides config/routing.yaml; delete to go back to hand-set rules.
policy: rules
confidence_thresholds:
  high: 0.8
  low: 0.55
  source: tuned on the validation split
trained:
  provider_mode: mock
  train_n: 797
  val_n: 262
  note: SIMULATED (mock models)
```
