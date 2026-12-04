# SpectoV Workplace and the NeuroRoute engine, kept apart (4 Dec)

Tejas wanted the company system and NeuroRoute kept separate. The product is what gets showcased, NeuroRoute works underneath it, and how NeuroRoute works lives on its own pages.

## The two areas

**SpectoV Workplace** opens by default at `#home`, with `#hr` and `#support`.
- It is the company assistant, with its own name, mark, top navigation and footer.
  - Home has a greeting and two desk cards with example questions.
  - HR help and Customer support are chat assistants. Each shows suggested questions, answers with their sources (document chips open the policy; records are counted) and the company document library.
  - "Signed in as" picks whose account to use, as a stand-in for real sign-in. "What you can see" shows that person's data scope. Access-restricted answers show a lock note.
- It shows no models, routing, confidence numbers, costs or execution graphs.
- When an answer is not clean, the assistant says so in plain words. Examples: "I couldn't fully confirm this, check the sources", or that it had to stop.
- The footer says the company and data are made up, and whether the AI models are simulated. It ends with one link, "Powered by NeuroRoute · How it works".
- Code is in `src/workplace/`:
  - `Workplace.tsx`: the shell and Home.
  - `Assistant.tsx`: the chat.
  - `parts.tsx`: the library, document viewer, upload and access chips, moved from the old `pages/Desk.tsx`.

**NeuroRoute engine console** opens at `#how`, or `#engine`, and covers `#playground`, `#overview`, `#executions`, `#routing`, `#benchmark` and `#rag`.
- It is the previous dashboard without the HR and Support pages. The sidebar is subtitled "Engine console" and links back to SpectoV Workplace.
- Questions asked in Workplace are still stored as traces, so they show up in Executions with their full graph. To demo: ask in Workplace, then show how it was routed in the engine.

## Routing

`main.tsx` chooses the app from the hash:
- `''`, `home`, `hr` and `support` open Workplace. Old `#hr` and `#support` links still work.
- Everything else opens the engine.

`#hr?q=…` asks that question on arrival. The Home example links use it.

## Checks

- `tsc` and `vite build` pass.
- Backend tests pass. No backend files changed.
- Playwright at 1440 (light and dark) and 390: no console errors and no sideways scroll. The HR "Someone else's salary" question still returns the access-restricted answer.
