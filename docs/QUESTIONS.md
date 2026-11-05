# Open questions

Questions that block or shape an implementation, written instead of guessing (AGENTS.md). Each
entry names the requirement or WBS task it belongs to, the question, the options we see and who
answers it. The requirements owner answers here (or in the linked PR/issue), and the answer is
copied into the Answer column with a date. The numbering continues after the schema questions
(`docs/design/DatabaseSchema.md`, Q-01 to Q-16), so an ID never means two things.

`docs/RequirementsSpec.md` is not in the repository yet (see Q-25), so the entries refer to WBS
IDs; FR-IDs are added once the spec is merged.

## Open

| ID | Task | Question | Options we see | Asked by → answers | Answer |
|---|---|---|---|---|---|
| Q-17 | WBS-5.2 (budget) | What is the meal cost per budget level (`economy`, `mid_range`, `high`), and how many meals per day are counted? The plan says "fixed per-tier meal estimates", but no value is written anywhere | (a) one lunch + one dinner per day at a fixed lira amount per level, (b) a single daily food amount per level, (c) per-meal amounts in `.env` so they can change without a release | Mustafa → İbrahim (PO) | |
| Q-18 | WBS-5.2 (daily load) | What is the daily load limit per pace (`relaxed`, `normal`, `intensive`)? Is it measured in minutes (visits + travel) or in number of stops? | (a) minutes of visits + travel per day, e.g. 360 / 480 / 600, (b) stops per day, e.g. 4 / 6 / 8, (c) both | Mustafa → İbrahim | |
| Q-19 | WBS-5.2 (timeline) | At what time does a day start and end (e.g. 09:00–20:00)? Is it the same for every pace? | (a) one fixed window for everybody, (b) a window per pace, (c) set by the user in the trip request | Mustafa → İbrahim | |
| Q-20 | WBS-5.2 / WBS-5.3 (meals) | In which time windows are lunch and dinner placed, and who inserts the meal break: the constraint checks (5.2) or the reordering step (5.3)? `LLMRoute` has no meals; its docstring says the route engine adds them | (a) 5.3 inserts meals, 5.2 only checks that they fit, (b) 5.2 inserts them while building the timeline | Mustafa → team | |
| Q-21 | WBS-5.2 (travel) | When does a leg use walking and when driving (e.g. driving when walking takes longer than 20 min)? Is there an upper limit for a single leg besides `constraints.max_walking_minutes`? | (a) walk if the walking time ≤ a threshold, else drive, (b) the user's `max_walking_minutes` is the threshold, (c) always the user's chosen mode | Mustafa → İbrahim | |
| Q-22 | WBS-5.1 (fallback, R-08) | Which speeds does the straight-line (Haversine) fallback use? | **Proposed and used in the code until answered:** walking 5 km/h, driving 25 km/h (city traffic), both on the straight-line distance × 1.3 (streets are not straight). Constants in `backend/app/route_engine/distance.py`; changing them is a one-line change | Mustafa (proposal) → team approves | |
| Q-23 | WBS-5.1, 5.2, 5.3 (architecture) | Where does the route engine code live? CONTRIBUTING says `schemas/` holds no logic | **Used for now:** a new package `backend/app/route_engine/` (`distance.py` first; checks and ordering later), tests under `tests/unit/backend/route_engine/` and `tests/integration/backend/route_engine/`. Alternative: `backend/app/services/` | Mustafa → Celil | |
| Q-24 | WBS-5.1 (dependencies) | May an HTTP client become a runtime dependency? `httpx2` is only in the `dev` group (FastAPI's test client), not in the Docker image | **Used for now:** no new dependency; the ORS client uses the standard library (`urllib.request`) and takes the HTTP call as a parameter, so tests mock it without `respx`. If the team prefers `httpx2` at runtime (e.g. for async calls in WBS-4.4), only `OrsClient._post` changes | Mustafa → Celil | |
| Q-25 | all | Where is `docs/RequirementsSpec.md`? It was due on 2 Nov but is not on `main` or on any branch we can see. Docstrings and Gherkin scenarios need its FR- and SC-IDs | (a) it is on a branch not pushed yet, (b) it is still being written; until then code names WBS IDs only | Mustafa → team | |

## Answered

| ID | Task | Question | Answer | Answered by, date |
|---|---|---|---|---|
| Q-26 | WBS-5.1 (R-08) | What are the OpenRouteService free-tier limits for the Matrix API (requests per day and minute, sources × destinations per request)? | Matrix V2: 500 requests per day, 40 per minute (ORS dashboard of Mustafa's key). The per-request limit is not shown on the dashboard, and the old restrictions page (openrouteservice.org/restrictions) returns 404; the default stays 3500 sources × destinations (`ORS_MATRIX_MAX_ELEMENTS`). If ORS rejects a request as too large, the service falls back to straight-line estimates and logs the HTTP status; then lower the setting | Mustafa, 5 Nov |
