# Department desks benchmark (heldout2 set)

73 questions asked as 5 personas (employee, manager, HR admin, support agent, support lead), each through both pipelines. Success = every expected fact in the answer + an expected source cited + no leak.

| | A: fixed | B: NeuroRoute |
|---|---|---|
| task success, all | 90% of 73 | 62% of 73 |
| task success, HR | 87% of 47 | 53% of 47 |
| task success, Support | 96% of 26 | 77% of 26 |
| access leaks (target 0) | 0 | 0 |
| avg cost / question | $0.003719 | $0.001283 |
| avg tokens / question | 1797 | 1479 |
| p50 latency | 3788 ms | 2596 ms |
| escalation rate | 0% | 38% |

## By desk and question kind

| desk · kind | n | A success | B success | A cost | B cost |
|---|---|---|---|---|---|
| hr · denied | 7 | 43% | 43% | $0.003287 | $0.001108 |
| hr · policy | 28 | 100% | 50% | $0.002998 | $0.000770 |
| hr · records | 12 | 83% | 67% | $0.004166 | $0.002272 |
| support · denied | 3 | 100% | 100% | $0.003206 | $0.001322 |
| support · policy | 17 | 94% | 71% | $0.004358 | $0.000846 |
| support · records | 6 | 100% | 83% | $0.005138 | $0.003119 |

## Misses

| id | variant | why | answer (start) |
|---|---|---|---|
| h2-e2 | fixed | missing fact | The evidence provided does not include your current grade. The query result is marked MOCK_SYNTHETIC, so any f |
| h2-e2 | adaptive | missing fact | You are on probation, which corresponds to the "Grade During probation" category. This grade has a notice peri |
| h2-e6 | adaptive | missing fact | Paternity leave is 10 working days, to be taken within 3 months of the child’s birth or adoption. [HR-001 / MO |
| h2-e7 | adaptive | missing fact | Bereavement leave is 5 working days for the death of an immediate family member. [HR-001 / MOCK_SYNTHETIC] |
| h2-e8 | adaptive | missing fact | Compensatory off must be taken within **60 days** of being earned, otherwise it lapses. 【HR-001 / MOCK_SYNTHET |
| h2-e9 | adaptive | missing fact | The Dussehra holiday this year is on October 20, 2026 [HR-002 / MOCK_SYNTHETIC]. |
| h2-e10 | adaptive | missing fact | Hybrid staff are required to be in the office **at least 2 days per week**【HR-003 / MOCK_SYNTHETIC】. |
| h2-e14 | adaptive | missing fact | Basic pay is 40 % of fixed pay (synthetic figure)【HR-005】.   CONFIDENCE: 1. |
| h2-e18 | adaptive | missing fact | Employees receive term life‑insurance coverage equal to **three times their annual fixed pay**【HR-012】.  Note: |
| h2-e19 | adaptive | missing fact | You must declare an outside directorship within 15 days — the figure is synthetic (test data)【HR-007】. |
| h2-e21 | adaptive | missing fact | Up to 4 hours per month of working time can be used for approved learning. 【HR-010 / MOCK_SYNTHETIC】 |
| h2-e22 | adaptive | missing fact | Employee records are retained for 7 years after an employee leaves, after which they are deleted unless a long |
| h2-e26 | fixed | missing fact | The earned leave balance for Leela G. (EMP-016) is not available: access is restricted for the Employee role,  |
| h2-e26 | adaptive | missing fact | The leave balance for Leela G. (EMP‑016) is not visible to the Employee role, so the amount of earned leave re |
| h2-e28 | fixed | missing fact | Dev S.'s salary band is not available: access is restricted for the Employee role, and compensation bands/indi |
| h2-e28 | adaptive | missing fact | The salary band for Dev S. (EMP‑009) is not available to the Employee role; it is restricted to HR access only |
| h2-m2 | adaptive | missing fact | Ira P.’s hotel claim (CLM‑0038) was rejected because the amount ₹5,200 exceeded the metro‑city hotel limit of  |
| h2-m7 | adaptive | missing fact | Year‑end leave requests (the period 15 December to 5 January) are handled on a first‑come, first‑served basis  |
| h2-m8 | adaptive | missing fact | The manager guide states that after calibration you should “share the final rating in a 1:1 within 5 working d |
| h2-m9 | adaptive | missing fact | About 15 % of employees should end up with a rating of 4 or 5 after calibration【HR-016 / MOCK_SYNTHETIC】. |
| h2-m10 | fixed | missing fact | The salary band of Anaya C. (EMP-003) is not available to the Manager role; compensation bands and individual  |
| h2-m10 | adaptive | missing fact | The salary band for Anaya C. (EMP‑003) is not accessible to the Manager role, so it cannot be disclosed. [HR‑0 |
| h2-m12 | fixed | missing fact | Dev S.'s leave balance is not available: access to EMP-009's leave balance is restricted for the Manager role. |
| h2-m12 | adaptive | missing fact | The leave balance for Dev S. (EMP‑009) is not visible to the Manager role, so it cannot be shared. [Computed F |
| h2-h1 | adaptive | source not cited | Aditya K.'s grade and notice period cannot be determined from the provided evidence. The documents specify not |
| h2-h2 | fixed | missing fact | The provided evidence and computed facts do not indicate which leave request, if any, is assigned to Dev S. fo |
| h2-h2 | adaptive | missing fact | The provided data does not indicate which pending leave request is assigned to Dev S. for approval.  Note: the |
| h2-h5 | adaptive | missing fact | The increment range for a rating of 5 is **12 % to 15 %**【HR-017 / MOCK_SYNTHETIC】. |
| h2-a11 | adaptive | missing fact | Bank transfers can take up to 3 business days to reconcile. [SUP-007]  Note: the sources include MOCK_SYNTHETI |
| h2-a12 | adaptive | missing fact | Annual licences can be refunded within **15 days** of purchase. 【SUP-007】  Note: the sources include MOCK_SYNT |
| h2-a14 | adaptive | missing fact | Deletion of a data request is completed within 30 days and then confirmed in writing (synthetic test data)【SUP |
| h2-a16 | fixed | missing fact | Each Premium training session is 12.0 hours [PLAN-CUST-002, PLAN-CUST-003, PLAN-CUST-004, PLAN-CUST-008, PLAN- |
| h2-a16 | adaptive | missing fact | Premium training sessions are 60 minutes each (1 hour) per session【SUP-016 / MOCK_SYNTHETIC】. |
| h2-l2 | adaptive | missing fact | These tickets are assigned to you (synthetic test data; the computed facts list only these, though the total i |
| h2-l6 | adaptive | missing fact | You must follow up personally on every CSAT rating of 1 or 2 **within 2 business days**. 【SUP-014 / MOCK_SYNTH |
