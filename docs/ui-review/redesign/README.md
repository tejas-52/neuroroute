# Enterprise redesign (4 Dec 2026)

Goal: make NeuroRoute look and work like a serious AI-infrastructure product, with the execution graph as its signature view, while keeping the plain-language labels and honest "simulated" tags from the earlier UI pass. Plan: https://claude.ai/artifact/X5jfebss4ETEVCAVYPwTvq (approved by Tejas).

Only the dashboard (`frontend/`) changed. No API, engine, data or benchmark numbers were touched.

## What changed

- **Design system.** Dark tokens in `src/index.css` (`page #0B0F14`, `panel #111720`, `raised #171F2B`, `line #27313D`, `ink #E8EDF4`, `ink2 #929EAD`, accent `#4F8CFF`, good/warn/crit). Inter and JetBrains Mono are self-hosted through `@fontsource-variable` (the only new packages). Tabular numerals everywhere, mono for ids, model ids, SQL and paths.
- **Colour has one meaning each.** Accent blue = interaction and "NeuroRoute"; grey = fixed pipeline; model size is an ordinal slate-blue ramp (Small → Large gets brighter), code and checker models get muted teal and lilac; green/amber/red only for status.
- **Shared components** (`components/ui.tsx`): Card/panel, compact KPI strip with sparklines, `SourceTag` ("Test set · simulated", "This server · simulated", "Recorded run · simulated") on every metric panel, sortable `Table`, `Segmented`, `Button`, `Meter`, skeleton loaders, CSS tooltips for `Term`, number tweening. Inline SVG icon set replaces emoji (`components/icons.tsx`).
- **Execution graph** (`components/ExecutionGraph.tsx`, replaces `GraphView.tsx`). Fixed lanes: Input → Classify → Complexity → Plan → Data & tools → Model → Check → Confidence → Decision → Answer. Each double-check or escalation starts a new "pass" row, so escalation is visible at a glance. Components the planner left out are shown dashed with its reason. Replay with play/pause, 1×/2×, scrubber; the budget bars (cost, tokens, model time) fill as model steps complete, and a confidence-by-pass chart shows each decision against the configured accept/escalate thresholds. Inspector explains each step (why it ran, model, tokens, cost, SQL, passages, decision rule, confidence signals). Narrow containers and phones get the same steps as a list. Replay starts when the graph scrolls into view; reduced-motion users see the final state.
- **Honesty.** The API returns finished runs, so the graph is a *replay* of recorded data, paced for reading, and labelled so. "Plan", "Input" and "Decision" boxes are derived from the run's routing record and say so in the inspector. Model timings in demo mode are labelled simulated.
- **Pages.** Start here (examples as a picker above a full-width graph; the animated blob/particles are gone), Ask anything (optional "compare both" side-by-side), Executions (filter, sort, linkable `#executions/<id>`), Overview (8 KPIs, latency with rolling P50/P95, model distribution, final model over time, escalation frequency, routing paths, recent executions), Models & routing (registry with prices and usage, selection history, "why it chose" from the latest runs, test-set role mix), Benchmark (one fixed-vs-adaptive table with change and 95% interval, colour only when outside noise; by-difficulty, cost vs success, latency, reliability, routing quality), Documents, and both desks restyled. `#cost` and `#performance` now open Benchmark.

## Checks

- `npx tsc --noEmit` and `vite build` pass.
- Backend tests: 168 passed.
- Playwright (Chromium) at 1440, 1024, 768 and 390 px on every page: no console errors, no page scrolls sideways. HR "Someone else's salary" still returns the access-restricted answer.

Screenshots in this folder: `how-1440`, `overview-1440`, `playground-1440` (+ `-mid` during replay), `executions-sel-1440`, `routing-1440`, `benchmark-1440`, `hr-answer-1440`, and phone views `how-390`, `overview-390`, `playground-390`.
