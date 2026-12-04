# NeuroRoute benchmark report — SIMULATED

> **SIMULATED.** These numbers come from the mock capability simulator, not from real models. Model answers, token counts and latencies are simulated; routing, data access (SQL, RAG, tools), confidence, escalation, budgets and scoring are the real code. Treat them as a test of the control logic, not as evidence of real-model quality. Re-run with `--real` for measured numbers.

Run `20261203-211156-mock` · split **test** (241 questions, never used for training or tuning) ·
provider mode **mock** · 8.2s · simulated spend (priced from estimated tokens) $0.7198.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** -88.6% per question (paired difference $-0.001814, 95% CI $-0.001915 to $-0.001714).
- **Task success:** +3.3 points (95% CI +0.8 to +6.2).
- **Accuracy:** +5.0 points (95% CI +2.5 to +7.9).
- **Latency:** p50 -86.3%, p95 -13.9%.
- **Tokens:** -52.6% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

| metric | A: fixed pipeline | B: NeuroRoute (tuned) | B ablation: untuned rules | B ablation: learned router |
|---|---|---|---|---|
| task success (correct + flags synthetic data + cites evidence) | 71.8% | 75.1% | 74.7% | 74.3% |
| answer accuracy | 80.9% | 85.9% | 85.1% | 84.2% |
| avg cost / question (USD) | $0.002048 | $0.000234 | $0.000327 | $0.000378 |
| avg tokens / question | 1,456 | 690 | 812 | 627 |
| p50 latency (ms) | 2,956 | 405 | 770 | 721 |
| p95 latency (ms) | 4,680 | 4,030 | 3,863 | 3,814 |
| model calls / question | 2.00 | 1.52 | 1.74 | 1.38 |
| escalation rate | 0.0% | 15.4% | 24.9% | 8.3% |
| unnecessary escalations (first answer was already right) | 0.0% | 18.9% | 50.0% | 20.0% |
| first model matches benchmark tier | 21.2% | 49.0% | 49.0% | 62.7% |
| first model below benchmark tier | 0.0% | 46.5% | 46.5% | 15.4% |
| first model above benchmark tier | 78.8% | 4.6% | 4.6% | 22.0% |
| confidence ECE (lower is better) | 0.117 | 0.024 | 0.184 | 0.029 |
| Brier score | 0.099 | 0.118 | 0.167 | 0.121 |
| retrieval ran | 100.0% | 45.6% | 45.6% | 45.6% |
| RAG hit rate (right document retrieved, when retrieval ran) | 93.7% | 93.4% | 93.4% | 93.4% |

Tuned vs untuned NeuroRoute: task success +0.4 points, cost -28.6%, ECE 0.024 vs 0.184. Tuning improved or held task success.

![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

| tier | n | A accuracy | B accuracy | A cost | B cost |
|---|---|---|---|---|---|
| 1 | 105 | 91.4% | 96.2% | $0.002067 | $0.000140 |
| 2 | 85 | 77.6% | 83.5% | $0.002010 | $0.000180 |
| 3 | 25 | 84.0% | 88.0% | $0.002075 | $0.000391 |
| 4 | 26 | 46.2% | 50.0% | $0.002072 | $0.000636 |

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

| question type | n | A success | B success | B cost vs A |
|---|---|---|---|---|
| complex_multi_step | 19 | 5.3% | 5.3% | 0.33× |
| document_retrieval | 27 | 70.4% | 81.5% | 0.10× |
| general_coding | 4 | 100.0% | 100.0% | 0.05× |
| general_factual | 3 | 100.0% | 100.0% | 0.00× |
| general_math | 14 | 100.0% | 100.0% | 0.04× |
| general_reasoning | 6 | 100.0% | 100.0% | 0.04× |
| general_summarization | 2 | 100.0% | 100.0% | 0.01× |
| multi_table_reasoning | 36 | 77.8% | 77.8% | 0.07× |
| numerical_reasoning | 29 | 55.2% | 58.6% | 0.08× |
| seed | 7 | 85.7% | 85.7% | 0.01× |
| simple_factual_retrieval | 40 | 87.5% | 90.0% | 0.05× |
| source_verification | 14 | 78.6% | 85.7% | 0.13× |
| temporal_reasoning | 21 | 61.9% | 71.4% | 0.32× |
| unanswerable | 19 | 78.9% | 78.9% | 0.09× |

B is within 2 points of A or better on every question type.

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
