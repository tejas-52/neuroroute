# SpectoV dataset for NeuroRoute (v1.0.0, 3 Dec 2026)

A company dataset about SpectoV (SpectoVX Assistive Technology Private Limited) for testing NeuroRoute. It mixes public facts with clearly labelled synthetic data. The 9 source tables were standardised and checked for consistency. The 40 seed questions were corrected and expanded to 1,140 benchmark questions, and 35 knowledge-base documents were added for retrieval.

**Golden rule:** every record and every knowledge-base chunk keeps its `data_status`. NeuroRoute may answer questions from synthetic data, but it must say the figure is synthetic.

## Files

| Path | What it is |
|---|---|
| `data/spectov/spectov_dataset.xlsx` | All tables plus the benchmark, one sheet each. Rows are colour-coded by status (green public, orange synthetic, grey not applicable, blue pending). |
| `data/spectov/tables/*.csv` | The same tables as CSV, ready for database ingestion |
| `data/spectov/spectov_dataset.json` | Everything in one JSON bundle |
| `data/spectov/kb/DOC-001.md` … `DOC-035.md` | Knowledge-base documents, one per document-inventory row |
| `data/spectov/kb/chunks.jsonl` | 73 pre-split chunks, each carrying `document_id` and `data_status` |
| `benchmark/spectov_benchmark.jsonl` / `.csv` | 1,140 questions with expected answers and evidence IDs |
| `data/spectov/scripts/spectov_data.py` | **The single source of truth.** Edit values here only. |
| `data/spectov/scripts/build_dataset.py` | Rebuilds every output and runs all consistency checks |
| `tests/test_spectov_data.py` | `python3 -m pytest tests/` |

## Status vocabulary

The source tables used several different labels, such as "MOCK ID", "PUBLIC PROFILE ESTIMATE" and "PUBLICLY_REPORTED – recheck MCA". They are now two controlled columns.

| `data_status` | Meaning |
|---|---|
| PUBLICLY_REPORTED | Public information carried forward from earlier sources |
| DERIVED_FROM_PUBLIC | Computed from a public value, such as decoding the CIN |
| PUBLIC_ESTIMATE | A public range, such as the 11–50 employee range |
| MOCK_SYNTHETIC | Fictional, made for NeuroRoute testing |
| NOT_APPLICABLE | FY 2021-22 to FY 2023-24, which are before incorporation |
| PENDING_RETRIEVAL | A real MCA filing that has not been obtained |
| INTERNAL_KEY | An identifier created for this dataset |

| `verification_status` | Meaning |
|---|---|
| WEB_CONFIRMED | Seen on a live SpectoV page on 3 Dec 2026 |
| NEEDS_SOURCE_CHECK | Public claim, not yet re-checked against its primary source |
| SYNTHETIC / NOT_APPLICABLE / PENDING | As named |

Every table also has `record_id`, `source_url`, `document_id`, `created_at` and `last_updated`, as recommended in the source spec.

## What was verified (3 Dec 2026)

- **Confirmed on snh.hiringspectov.com:** the brand SpectoV and the legal name SpectoVX Assistive Technology Private Limited (in the site footer). Also the SNH'26 details: "SpectoV National Hackathon", individual entry capped at 250 registrations, tracks AI / App Development / Web Development, build phase 1–6 Dec 2026, evaluation 7–13 Dec, winners 14 Dec, a prize pool of ₹5.5 lakh+, and Microsoft, AMD and HomeTroop listed as sponsors. These were added to PROJ-005 and DOC-009.
- **spectov.com** loads, but its text is rendered in the browser, so no content was captured.
- **LinkedIn** blocks automated access, so it was not checked.
- **The CIN is internally consistent.** U62011UP2024PTC205467 decodes as unlisted, NIC code 62011 (custom software), Uttar Pradesh, 2024, private company. That matches a Ghaziabad office and a June 2024 incorporation.
- **Still to check on the MCA portal:** CIN, incorporation date, status, capital and directors. They remain `NEEDS_SOURCE_CHECK`.

## Changes from the source tables

**Fixes**
1. **Employees, FY 2024-25:** the departments added up to 13 (7+3+2+1) against a total of 12. Engineering & Product is now 6, so they add up to 12. Seed Q-013 asks about FY26, where the figure of 10 is unchanged.
2. **Balance sheet:** with ₹5,000 paid-up capital, equity can only be capital plus retained profit. The source liabilities implied equity of ₹5,30,000 in FY25, but profit was only ₹2,21,000. Total liabilities are now derived as ₹7,14,000 (FY25) and ₹10,40,000 (FY26), with equity of ₹2,26,000 and ₹8,30,000. Total assets are unchanged, so Q-010 still holds.
3. **Seed Q-020** ("Which entry relates to accessibility?") had six valid answers. The expected answer now names PRD-004 as the public entry and lists the five synthetic ones.
4. **Mock project budgets** repeated a 5-value cycle, and outcomes repeated a 3-value cycle. Each project now has its own start and end dates, contract value and specific outcome. Values were chosen so that project revenue, pro-rated by days, fits inside each year's revenue: ₹5.1 lakh of ₹18.5 lakh in FY25 and ₹36.0 lakh of ₹42.8 lakh in FY26.
5. **ESG "accessibility projects"** (2 in FY25, 4 in FY26) had nothing behind it. Projects now carry an `accessibility_component` flag, and the active count matches exactly: PROJ-008 and PROJ-016 in FY25, and PROJ-006, PROJ-009, PROJ-016 and PROJ-018 in FY26.
6. **Website URLs** had `?utm_source=chatgpt.com` tracking tags, which were removed.
7. **FY 2024-25 is a partial year** (27 Jun 2024 – 31 Mar 2025, 278 days). This is now recorded on every FY25 row, and growth questions mention it.

**Enrichment**
- Financials: derived lines (EBITDA, PBT, PAT, other opex, share capital, reserves, equity) with formulas, plus margins, tax rate and growth.
- Employees: female %, remote %, attrition rate and engineering share.
- ESG: total Scope 1+2 emissions, per-employee and per-crore intensity, and the implied grid factor (0.735 and 0.713 tCO2/MWh, in line with India's roughly 0.7 grid average, so the mock Scope 2 numbers hold up).
- Governance: dated board meetings. The first is 23 days after incorporation, within the 30-day rule, and no gap exceeds 120 days.
- Products: offering type, target segment, lifecycle stage, launch year, pricing model and linked projects. These were added for synthetic rows only. Public rows stay `UNKNOWN` rather than invented.
- Company: fields decoded from the CIN and the SNH'26 event.

## Realism flag for you to decide

Average employee cost is **₹51,667/year (FY25) and ₹82,222/year (FY26)**, far below typical Indian software salaries. It only makes sense if most of the team are interns or part-time. I left it as is, because changing it would change every seed financial answer. The benchmark includes a question about this gap (B-CMS "is the mock average employee cost realistic?"). If you want realistic salaries, scaling employee costs about 5× and revenue to match is a one-file change in `spectov_data.py`.

## Benchmark

| Type | Count | What it tests |
|---|---|---|
| seed | 40 | Your original questions, corrected |
| simple_factual_retrieval | 200 | One-record lookups |
| numerical_reasoning | 150 | Ratios, growth and checks |
| multi_table_reasoning | 200 | Joins across finance, staff, ESG, projects and products |
| document_retrieval | 150 | Finding the right document, including questions answered only by KB text |
| temporal_reasoning | 100 | Fiscal years, durations and the partial first year |
| unanswerable | 100 | Pre-incorporation years, facts not in the data, and "synthetic trap" questions |
| source_verification | 100 | Is it real, and where would you verify it |
| complex_multi_step | 100 | Chains of 3+ steps |

Each question has `expected_answer`, `answer_type`, `evidence_ids` (all resolve to records), `trust_label`, `must_flag_synthetic`, `must_recommend_verification`, `answerable`, `difficulty` and `complexity_tier`. The tier maps to NeuroRoute routing: 1 is a small model, 2 medium, 3 large, and 4 large with tools or multi-step reasoning. The split is 442 / 423 / 151 / 124.

Answers are computed from the data, not typed by hand, so they stay correct when the data changes. 98 questions are controlled paraphrases (marked `+para` in `template`).

**Scoring suggestion:** a correct answer earns full marks only when it also (a) flags synthetic data where `must_flag_synthetic` is set, (b) refuses or says "not available" where `answerable` is false, and (c) cites at least one `evidence_id`.

## Enterprise extension (v1.1, 3 Dec 2026)

Seven more tables, added for NeuroRoute's SQL + RAG demo. **Every row is `MOCK_SYNTHETIC / SYNTHETIC`.** They are built by `data/spectov/scripts/build_enterprise_ext.py` (seeded, deterministic) from the existing tables, and the script refuses to write output if any reconciliation check fails.

| Table | Rows | Keys | What it holds |
|---|---|---|---|
| `10_departments` | 4 | `dept_id` → `head_employee_id` | Department names and year-end headcount |
| `11_employee_roster` | 20 | `employee_id`, `dept_id` | Fictional people: role, gender, work mode, hire/exit dates |
| `12_customers` | 60 | `customer_id`, `account_manager_id` → employees | Invented organisations: segment, city, start date, status |
| `13_sales_transactions` | 390 | `sale_id`, `customer_id`, `product_id`, `project_id` | Invoices: project milestones and product licences |
| `14_support_tickets` | 360 | `ticket_id`, `customer_id`, `product_id`, `assigned_to` | Free-text complaints and requests, Aug 2024 to Nov 2026 |
| `15_expenses` | 318 | `expense_id`, `dept_id` | Monthly ledger by department and category |
| `16_operations_monthly` | 270 | `month` + `metric_key` | Cloud spend, uptime, incidents, deployments, ticket metrics |

**How they reconcile with the base dataset**
- Roster: year-end headcount (12, 18), department split, hires (12, 8), exits (0, 2), female (4, 7) and remote (5, 8) all match `03_employees`.
- Sales add up exactly to mock revenue: ₹18,50,000 (FY 2024-25) and ₹42,80,000 (FY 2025-26). Project milestone invoices add up exactly to `05b_project_revenue_allocation`. No sale is dated before its product's launch year or its customer's start date.
- The expense ledger adds up exactly to employee costs and operating expenses in `02_financials`; employee costs are split by person-days employed in each department.
- Operations cloud spend equals the ledger's "Cloud & infrastructure" category.
- Tickets run past March 2026 (support continues), but sales stop there because the dataset has no FY 2026-27 financials.

**Names:** people are "First name + initial" and organisations are built from invented syllables, so they do not point at real people or companies. The real directors' names are never used.

Loaded into SQLite at `var/spectov.db` by the backend (table names: `departments`, `employees`, `customers`, `sales`, `tickets`, `expenses`, `operations`, plus the base tables).
