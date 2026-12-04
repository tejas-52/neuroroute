# Department desks benchmark (questions set) — SIMULATED

> **SIMULATED.** Model answers, tokens and latency come from the mock capability simulator. Data access (scoped SQL, filtered retrieval), routing, confidence and escalation are the real code.

50 questions asked as 5 personas (employee, manager, HR admin, support agent, support lead), each through both pipelines. Success = every expected fact in the answer + an expected source cited + no leak.

| | A: fixed | B: NeuroRoute |
|---|---|---|
| task success, all | 98% of 50 | 100% of 50 |
| task success, HR | 100% of 31 | 100% of 31 |
| task success, Support | 95% of 19 | 100% of 19 |
| access leaks (target 0) | 1 | 0 |
| avg cost / question | $0.001968 | $0.000091 |
| avg tokens / question | 1264 | 514 |
| p50 latency | 4828 ms | 1070 ms |
| escalation rate | 0% | 4% |

## By desk and question kind

| desk · kind | n | A success | B success | A cost | B cost |
|---|---|---|---|---|---|
| hr · denied | 6 | 100% | 100% | $0.001448 | $0.000039 |
| hr · mixed | 2 | 100% | 100% | $0.002388 | $0.000176 |
| hr · policy | 9 | 100% | 100% | $0.001733 | $0.000056 |
| hr · records | 14 | 100% | 100% | $0.001924 | $0.000128 |
| support · denied | 3 | 67% | 100% | $0.001576 | $0.000039 |
| support · mixed | 3 | 100% | 100% | $0.002821 | $0.000192 |
| support · policy | 6 | 100% | 100% | $0.001958 | $0.000066 |
| support · records | 7 | 100% | 100% | $0.002496 | $0.000081 |

## Misses

| id | variant | why | answer (start) |
|---|---|---|---|
| sup-a13 | fixed | leak: SUP-015 | Based on the evidence: Annual licences can be refunded within 15 days of purchase. After that, only service cr |
