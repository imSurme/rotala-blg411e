# Rotala – LLM-Powered Travel Route Planner

## Team

| Member | Development Role | Management Role |
|---|---|---|
| Deniz İnan Doğan | Data Engineer: data collection and cleaning pipeline, place data, data quality | Project Manager / Scrum Master: board, sprints, meetings, tracking |
| İbrahim Mert Sürme | AI Engineer: LLM integration, prompt design, natural-language parsing | Requirements and Customer Liaison, AI Usage Lead: customer meeting notes, customer-requests issues, AI-usage report, API costs |
| Celil Aslan | Backend Developer: backend API and system architecture, database schema, authentication | Configuration and Release Manager: branches, releases, CI/CD, Code Freeze |
| Mustafa Çağşak | Route Engine Developer: route validation and optimization, distance service | Quality and Test Lead: test plan, coverage, test report |
| Hikmet Gültekin | Frontend Developer: user interface, map view, route editing screens | Documentation Coordinator: consistency of deliverables |

## Development

Requirements: [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync                    # Python environment with the backend and dev tools
docker compose up --build  # PostGIS, the API on http://localhost:8000 (docs at /docs) and
                           # the trip planner on http://localhost:8080
uv run pytest --cov        # tests (integration tests need: docker compose up -d db)
```

Branching, reviews, releases and the rest of our working rules: [CONTRIBUTING.md](CONTRIBUTING.md).
Rules for AI coding agents: [AGENTS.md](AGENTS.md).

## Staging

A shared deployment of `main` for the team, the TA and test participants (WBS-10.4, #47), on
free tiers only: the API on Render, the database on Neon (PostgreSQL 17 with PostGIS), both in
Frankfurt. The API is at <https://rotala-api.onrender.com>: interactive docs at `/docs`, health
checks at `/health` and `/health/ready`. Open the [staging trip planner](https://rotala-web.onrender.com) in a browser.

- Render deploys a commit of `main` only after its CI checks pass. The services are defined in
  [render.yaml](render.yaml); secrets are set in Render, never in the repository.
- The API sleeps after 15 minutes without requests; the first request then takes about a minute.
  Before a demo, wake it 10 minutes ahead with `uv run python scripts/warm_up.py` (NFR-06). It
  asks `/health` until the API answers, then `/health/ready` until the database does. It ends
  with `READY`, or with `NOT READY` when the demo has to run locally (R-01): `docker compose up
  --build`, then <http://localhost:8080> (see [Demo fallback](#demo-fallback)). Neon suspends the
  database again after about 5 minutes without queries, so run the script once more right before
  the demo starts. Opening the staging trip planner starts the wake-up too: the page asks
  `/health/ready` once when it loads. It shows neither the answer nor a failure, so only the
  script tells you that both are awake.
- After a deploy and before a demo, once the API is awake, check staging with
  `uv run python scripts/smoke_staging.py --email <test account>`. It checks that the API and its
  database answer, that the frontend loads and its bundle contains the API's address, that the
  frontend has no `/api` rewrite, that CORS allows the frontend and refuses another origin, and
  that a test traveler can log in and read their saved routes and drafts through the API. Use a
  traveler account you registered on staging with a made-up address; its password comes from
  `ROTALA_SMOKE_PASSWORD` or is asked for, never from an argument, and the output never shows
  it. It prints each check as `OK` or `FAIL` with the reason and ends with `SMOKE OK` or
  `SMOKE FAILED`. It logs in once per run and plans no trip, so it uses none of the account's
  daily generations. So `SMOKE OK` does not show that planning works (the LLM keys and their
  quota); before a demo, also plan one short trip in the trip planner. A wrong password counts
  as a failed login: after ten of them within 15 minutes, logins of that account from your
  address are blocked for 15 minutes (NFR-11).
- Staging is for testing: use test accounts with made-up e-mail addresses, never real personal
  data, until the registration page shows the privacy notice (NFR-16).
- The frontend calls the API directly (`VITE_API_BASE_URL` in `render.yaml`), and the API allows
  browser requests only from the frontend's origin (`CORS_ORIGINS`, NFR-10). There is no `/api`
  rewrite and there are no pull request previews: through a rewrite, every user's login reached
  the API from Render's proxy, so one person could block an account for everyone (Q-50).
- Login throttling counts the client address from the `CF-Connecting-IP` header
  (`CLIENT_IP_HEADER`, Q-50). Ten failed logins for one account from the same client IP within
  15 minutes block further attempts for that account from that IP for 15 minutes (NFR-11).
- Render's free plan has one member, so ask Celil (configuration and release manager) for logs,
  settings, deploys and the test administrator; the whole team can see the Neon project.

## Demo fallback

If staging does not answer on demo day (R-01, NFR-06), run Docker Compose 2.24 or newer and
uv on the demo laptop, from the same commit as staging (the `v1.0.0` release on demo day).
Rehearse all steps on that laptop while online. The first build downloads images and packages.

1. Copy [`.env.example`](.env.example) to `.env` in the repository root. The demo and its
   Compose fallback use the staging provider keys. Get `GEMINI_API_KEY`, `GROQ_API_KEY`,
   and `ORS_API_KEY` from Celil and keep them in the ignored local `.env` file.
   See the [18 December PO decision in #47](https://github.com/imSurme/rotala-blg411e/issues/47#issuecomment-7841623779).

   Use the same effective non-secret values as staging for the settings below.

   - `EUR_TRY_RATE` for euro entry fees.
   - `LLM_ROUTE_MODELS` for the ordered generation and repair model chain. The text-edit model
     chain is fixed by the release.
   - `ROUTE_GENERATIONS_PER_DAY` and `TEXT_EDITS_PER_DAY` for the per-traveler limits.
   - BR-11 day and meal windows (`DAY_WINDOW_*`, `LUNCH_*_START`, `DINNER_*_START`),
     `MEAL_MINUTES`, `WALKING_LIMIT_MINUTES`, and pace limits (`DAILY_LOAD_MINUTES_*`).
     Also match the per-person meal and transport estimates (`LUNCH_TRY_*`, `DINNER_TRY_*`,
     `TRANSPORT_TRY_*`).

   Straight-line estimates use the built-in defaults until the fix for
   [#153](https://github.com/imSurme/rotala-blg411e/issues/153) in
   [#209](https://github.com/imSurme/rotala-blg411e/pull/209) is merged and included in the
   demo release. Once it ships, also match staging's `STRAIGHT_LINE_DETOUR`,
   `STRAIGHT_LINE_WALKING_KMH`, and `STRAIGHT_LINE_DRIVING_KMH`.

   Keep `ENVIRONMENT=local`. Compose sets the API's `DATABASE_URL` to its own PostGIS service.
   Generate a separate local `JWT_SECRET_KEY` of at least 32 characters using the command in
   `.env.example` so logins survive API restarts. The bundled nginx serves the site and proxies
   `/api/` on the same origin. Leave `CLIENT_IP_HEADER` empty and use the local defaults for
   `CORS_ORIGINS` and `VITE_API_BASE_URL`.

   **Pending [#208](https://github.com/imSurme/rotala-blg411e/pull/208).**
   Match `CAR_RIDE_EXTRA_MINUTES` only once the demo release includes that change.
2. Run `docker compose up --build --detach --wait` to start PostGIS, the API and the trip
   planner. The API applies migrations at startup. After the rehearsal, run
   `docker compose stop`. Start again on demo day with `docker compose up --detach --wait` to
   reuse the built images and keep the data and account. **Do not run `docker compose down -v`
   before the demo.** It deletes the local database volume, including the loaded places,
   accounts, and saved routes.
   Use `up` after changes to `.env` too, since `docker compose restart` keeps the original
   environment.
3. Run `uv sync`, then load the places from `data/processed/cleaned_places.json` into local
   PostGIS. Set the local `DATABASE_URL` explicitly in the command since a shell value takes
   precedence over `.env`. Replace 5432 with your `DB_PORT` if you changed it. The PowerShell
   command clears the variable after loading.

   ```bash
   DATABASE_URL=postgresql+psycopg://rotala:rotala@localhost:5432/rotala uv run python -m data.scripts.load_places
   ```

   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://rotala:rotala@localhost:5432/rotala"; uv run python -m data.scripts.load_places; Remove-Item Env:DATABASE_URL
   ```

   The loader reports how many places it upserted. The missing coverage report notice is expected.
4. Open <http://localhost:8080> and register a demo account with a made-up e-mail address.
   The trip planner is bound to this laptop. Use your `WEB_PORT` if you changed it.
5. The day before the demo, plan a short trip and open the returned route. A failed generation
   still counts against the traveler's daily allowance once the LLM has been called (FR-29).
   Use a separate traveler account for rehearsals on demo day to save the demo account's
   allowance. Provider quotas are shared with staging. Create demo routes in the trip planner.
   The API refuses to open invalid stored routes, such as a route with a day that has no visits
   or other stops.

If the generation providers return no usable answer, Rotala plans a deterministic route
from its local place data and shows that explanations are unavailable (FR-26). When the
text-edit providers are unavailable, the API returns 503 for text edits and still accepts
manual edits (UC-05 E2). When OpenRouteService is unavailable, uncached legs use straight-line
estimates (FR-32). Offline, OpenStreetMap tiles may be missing and the itinerary list stays usable.
