# Open questions

Questions that block or shape an implementation, written instead of guessing (AGENTS.md). Each
entry names the requirement or WBS task it belongs to, the question, the options we see and who
answers it. The requirements owner answers here (or in the linked PR/issue), and the answer is
copied into the Answer column with a date. The numbering continues after the schema questions
(`docs/design/DatabaseSchema.md`, Q-01 to Q-16), so an ID never means two things.

Entries name WBS IDs and, from `requirements-spec-v1.0` (8 Nov) on, the Requirements Spec's IDs
(FR-, NFR-, BR-, EI-). Q-27 to Q-37 belong to the Requirements Spec's review (#19) and are
recorded in the spec.

## Open

| ID | Task | Question | Options we see | Asked by → answers | Answer |
|---|---|---|---|---|---|

## Answered

| ID | Task | Question | Answer | Answered by, date |
|---|---|---|---|---|
| Q-38 | WBS-4.2 (candidates), FR-31/FR-32 | The Princes' Islands have 14 active places (#17's data); there are no cars and the crossing is a ferry. ORS cannot route those pairs, so they are asked again on every call (quota) and the fallback plans a 25 km/h drive across the sea. How are they handled? | Option (a) for the MVP: Candidate selection (`WBS-4.2`, `exclude_islands=True`) leaves Princes' Islands (`Adalar`) places out of candidates for mainland trips unless the traveler's accommodation is on the islands or the place is explicitly in `required_place_ids` | Deniz, 7 Nov (WBS-4.2) |
| Q-17 | WBS-5.2 (budget) | What is the meal cost per budget level (`economy`, `mid_range`, `high`), and how many meals per day are counted? The plan says "fixed per-tier meal estimates", but no value is written anywhere | Two meals per day, lunch and dinner (breakfast at the accommodation): economy 350 / 500, mid_range 800 / 1200, high 1800 / 3000 TRY (lunch / dinner). The budget also covers a fixed daily transport estimate: economy 200, mid_range 500, high 1000 TRY. All amounts are settings. If the budget does not cover them, the route gets a warning, not an error (BR-11, BR-05) | İbrahim, 6 Nov (PR #16) |
| Q-18 | WBS-5.2 (daily load) | What is the daily load limit per pace (`relaxed`, `normal`, `intensive`)? Is it measured in minutes (visits + travel) or in number of stops? | Minutes of visits + travel per day; meals and waiting are not counted: relaxed 300, normal 420, intensive 480. The 15-stops-per-day limit of #12 still applies (BR-11) | İbrahim, 6 Nov (PR #16) |
| Q-19 | WBS-5.2 (timeline) | At what time does a day start and end (e.g. 09:00–20:00)? Is it the same for every pace? | One window for every pace: 09:00–22:00. Pace changes the daily load (Q-18), not the window (BR-11) | İbrahim, 6 Nov (PR #16) |
| Q-20 | WBS-5.2 / WBS-5.3 (meals) | In which time windows are lunch and dinner placed, and who inserts the meal break: the constraint checks (5.2) or the reordering step (5.3)? `LLMRoute` has no meals; its docstring says the route engine adds them | Time windows: lunch starts between 12:00 and 14:00, dinner between 18:00 and 20:00, 60 minutes each (BR-11). Which step inserts the meal breaks is the route engine's choice (Mustafa), decided in WBS-5.2 | İbrahim, 6 Nov (PR #16) |
| Q-21 | WBS-5.2 (travel) | When does a leg use walking and when driving (e.g. driving when walking takes longer than 20 min)? Is there an upper limit for a single leg besides `constraints.max_walking_minutes`? | Per leg: walk if the walking time is ≤ 20 minutes, otherwise drive. A "less walking" edit lowers this limit through `constraints.max_walking_minutes` (per leg, not per day). Legs have no cost; transport is covered by the daily estimate of Q-17 (FR-33, BR-11) | İbrahim, 6 Nov (PR #16) |
| Q-22 | WBS-5.1 (fallback, R-08) | Which speeds does the straight-line (Haversine) fallback use? | Approved: walking 5 km/h, driving 25 km/h, straight-line distance × 1.3 (BR-11) | İbrahim, 6 Nov (PR #16) |
| Q-23 | WBS-5.1, 5.2, 5.3 (architecture) | Where does the route engine code live? CONTRIBUTING says `schemas/` holds no logic | Keep `backend/app/route_engine/`: one package per subsystem, like `backend/app/llm/` (#21); `schemas/` stays logic-free. `llm` and `route_engine` do not import each other; they meet in `schemas/` (`LLMRoute`, `Route`), and the generation endpoint (WBS-4.4) orchestrates them. An `app/services/` module is added only if that orchestration outgrows the route handler. Added to CONTRIBUTING §3 | Celil, 6 Nov (PR #16) |
| Q-24 | WBS-5.1 (dependencies) | May an HTTP client become a runtime dependency? `httpx2` is only in the `dev` group (FastAPI's test client), not in the Docker image | Keep `urllib.request`, no new runtime dependency. `httpx` is in the image after #21 as a dependency of litellm, but our code does not import it unless it is declared in `pyproject.toml`; revisited only if WBS-4.4 goes async | Celil, 6 Nov (PR #16) |
| Q-25 | all | Where is `docs/RequirementsSpec.md`? It was due on 2 Nov but is not on `main` or on any branch we can see. Docstrings and Gherkin scenarios need its FR- and SC-IDs | The Requirements Spec is in #18 (Deniz) and is released as `requirements-spec-v1.0` on 8 Nov. From then on code cites its IDs (here FR-31, FR-32, BR-11, EI-03) | İbrahim and Celil, 6 Nov (PR #16) |
| Q-26 | WBS-5.1 (R-08) | What are the OpenRouteService free-tier limits for the Matrix API (requests per day and minute, sources × destinations per request)? | Matrix V2: 500 requests per day, 40 per minute (ORS dashboard of Mustafa's key). The per-request limit is not shown on the dashboard, and the old restrictions page (openrouteservice.org/restrictions) returns 404; the default stays 3500 sources × destinations (`ORS_MATRIX_MAX_ELEMENTS`). If ORS rejects a request as too large, the service falls back to straight-line estimates and logs the HTTP status; then lower the setting | Mustafa, 5 Nov |
