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

If staging does not answer on demo day (R-01, NFR-06), run the same build on one laptop with
Docker (Compose 2.24 or newer) and uv, from the commit you demo (on demo day the `v1.0.0`
release). Go through all steps once before demo day on that laptop: the first build downloads
the base images and packages, so it needs internet and takes several minutes. On the day,
step 2 starts everything again with the data and the account kept.

1. Copy `.env.example` to `.env` in the repository root and fill in the demo's `GEMINI_API_KEY`,
   `GROQ_API_KEY` and `ORS_API_KEY` (İbrahim keeps them, #47). The API container reads this file;
   Compose sets its `DATABASE_URL`. Set `JWT_SECRET_KEY` too (at least 32 characters, or the API
   does not start; `.env.example` has the command that makes one), or a restart of the API logs
   everybody out. Without the ORS key every leg is a straight-line estimate.
2. `docker compose up --build --detach --wait` starts PostGIS, the API (it runs the migrations
   first) and the trip planner, and returns when all three are healthy.
3. Run `uv sync`, then load the places into the local database. Name it in the command (with
   your `DB_PORT` instead of 5432 if you set one): a `DATABASE_URL` set in the shell (for example
   Neon's) wins over `.env`. The PowerShell line removes the variable again, so it does not stay
   set for later commands in that terminal.

   ```bash
   DATABASE_URL=postgresql+psycopg://rotala:rotala@localhost:5432/rotala uv run python -m data.scripts.load_places
   ```

   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://rotala:rotala@localhost:5432/rotala"; uv run python -m data.scripts.load_places; Remove-Item Env:DATABASE_URL
   ```

   The loader reports how many places it upserted; the missing coverage report warning is
   expected.
4. Open <http://localhost:8080> and register a demo account with a made-up e-mail address.
5. Plan a short trip and check that a route comes back. Healthy containers and a login do not
   show that the demo works. Each plan counts against the account's daily limit (FR-29, 5 by
   default) and the demo key's quota, a failed one too once the AI has been asked, so do this
   step the day before. To rehearse on demo day, use another account; the demo key's quota is
   still shared. Make the demo's routes in the trip planner, never by hand in the database: the
   API does not open a stored route that fails its checks (for example a day without stops).

The trip planner answers only on this laptop (`127.0.0.1`), so show it from here. The local
database keeps its data until `docker compose down -v`.
