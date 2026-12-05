# Ledger: the SpectoV HR visual identity

Picked by Tejas on 5 Dec 2026 from four directions (Ledger, Control Room, Studio, Blueprint).
Mockups: https://claude.ai/artifact/MJqtDHbZGytjbuNdtabUXr

**Idea:** an editorial, print-inspired system. Warm paper, black ink and one vermilion signal colour.
Hairline and heavy rules replace cards; big serif numerals carry the figures; small mono capitals label them.

| Token | Paper edition (default) | Night edition |
|---|---|---|
| page | `#F4F0E8` | `#12110E` |
| ink | `#16140F` | `#F1ECE2` |
| ink2 | `#5B564B` | `#ADA696` |
| rules | `#CFC8B8` / heavy = ink | `#3A362F` / heavy = ink |
| accent (s1) | vermilion `#C2391F` | `#E5633F` |

- Type: Fraunces (display, headlines, numerals), Inter Tight (body), JetBrains Mono (labels, `.kicker`). Self-hosted via @fontsource.
- Corners are square (Tailwind radius tokens set to 1–4 px); pills and avatars stay round.
- Helpers in `index.css`: `.display`, `.kicker`, `.leader` (dot leaders), `text-on-accent`.
- Shell: masthead with one menu per nav group (desktop ≥1280 px), grouped sheet on smaller screens, dateline strip under it.
- Shared kit: `PageHeader` (serif headline over a heavy rule), `Panel` (heavy top rule, no card), `Kpi` (mono label + serif numeral).
- Colour still follows meaning: vermilion = interaction and NeuroRoute; model sizes are an ink ramp (Small light → Large darkest).
- Measured and estimated savings stay separate figures with their own labels.

Screenshots: `ledger-dashboard.png`, `ledger-neuroroute.png`, `ledger-night-*.png`, `ledger-390-dashboard.png`.
