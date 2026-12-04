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

## Light theme and motion (follow-up, 4 Dec)

- **Light theme.** A Light / Dark button sits in the page header (and in the phone top bar). The choice is saved in `localStorage` (`nr-theme`) and applied before first paint by a small script in `index.html`, so there is no flash. Dark stays the default. Every colour is now a CSS variable: `src/index.css` keeps the dark values in `@theme static` and overrides them under `:root[data-theme="light"]`. Chip text tints darken in light mode to keep contrast, and the model-size ramp flips so the largest model is still the strongest colour. Charts, the graph SVG and inline styles read the same variables through `theme.ts`, which also adds `alpha()` (a `color-mix` helper) in place of hex alpha suffixes. The theme switch cross-fades where the browser supports view transitions.
- **Motion that explains something.** Each one is short, runs once, and is off under `prefers-reduced-motion`:
  - Page sections settle in from top to bottom in reading order.
  - KPI numbers count up from zero, so their size registers.
  - Sparklines draw left to right.
  - Chart bars grow from the baseline and lines draw in direction of time (550 ms).
  - Budget meters grow from zero.
  - In the execution graph, each edge draws itself from source to target as the replay reaches it, showing direction of travel.
  - Step status marks pop in when a step finishes. An escalation gets a single amber ring and the final answer a single green ring.
  - The confidence-by-pass line draws segment by segment as each pass completes.
- **Checks.** `tsc` and `vite build` pass. Playwright at 1440 and 390 in both themes: no console errors, no sideways scroll. The toggle persists across a reload, and `theme-color` follows the theme. No backend files changed. Fixed: on 2- and 3-column layouts, the five-item run summary on Start here now fills its last row.

Light screenshots are in `light/`. `light/replay-mid-dark.png` is a frame from the middle of a replay.
