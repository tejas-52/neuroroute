# Department desks benchmark (questions set) — SIMULATED

> **SIMULATED.** Model answers, tokens and latency come from the mock capability simulator. Data access (scoped SQL, filtered retrieval), routing, confidence and escalation are the real code.

50 questions asked as 5 personas (employee, manager, HR admin, support agent, support lead), each through both pipelines. Success = every expected fact in the answer + an expected source cited + no leak.

| | A: fixed | B: NeuroRoute |
|---|---|---|
| task success, all | 98% of 50 | 96% of 50 |
| task success, HR | 100% of 31 | 100% of 31 |
| task success, Support | 95% of 19 | 89% of 19 |
| access leaks (target 0) | 0 | 0 |
| avg cost / question | $0.001962 | $0.000537 |
| avg tokens / question | 1261 | 1045 |
| p50 latency | 5212 ms | 1839 ms |
| escalation rate | 0% | 8% |

## By desk and question kind

| desk · kind | n | A success | B success | A cost | B cost |
|---|---|---|---|---|---|
| hr · denied | 6 | 100% | 100% | $0.001448 | $0.000513 |
| hr · mixed | 2 | 100% | 100% | $0.002388 | $0.001137 |
| hr · policy | 9 | 100% | 100% | $0.001744 | $0.000338 |
| hr · records | 14 | 100% | 100% | $0.001924 | $0.000236 |
| support · denied | 3 | 100% | 67% | $0.001608 | $0.000411 |
| support · mixed | 3 | 100% | 100% | $0.002821 | $0.001320 |
| support · policy | 6 | 83% | 83% | $0.001874 | $0.001170 |
| support · records | 7 | 100% | 100% | $0.002496 | $0.000419 |

## Misses

| id | variant | why | answer (start) |
|---|---|---|---|
| sup-a7 | fixed | missing fact | The answer is not available in the provided data.  Note: the sources include MOCK_SYNTHETIC SpectoV records (f |
| sup-a7 | adaptive | missing fact | The answer is not available in the provided data.  Note: the sources include MOCK_SYNTHETIC SpectoV records (f |
| sup-a11 | adaptive | missing fact | I could not find enough information to answer this reliably. |
