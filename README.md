# Rotala – LLM-Powered Travel Route Planner

[![CI](https://github.com/imSurme/rotala-blg411e/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imSurme/rotala-blg411e/actions/workflows/ci.yml)

**Rotala plans a day-by-day trip in Istanbul that you can really follow.** You give your dates,
budget, pace and interests. A language model chooses and orders the places, and only from our own
database. Our route engine then checks every day against opening hours, travel times, daily load
and budget, and repairs what does not fit.

**[Open the trip planner](https://rotala-web.onrender.com)** · [API documentation](https://rotala-api.onrender.com/docs) · [Releases](https://github.com/imSurme/rotala-blg411e/releases)

The live version runs on free hosting that sleeps when nobody uses it, so the first request can
take about a minute. It is a test deployment: register with a made-up e-mail address.

![A three-day route in Rotala: costs, days and stops on the left, the walk through Sultanahmet on the map on the right](docs/images/readme/desktop.webp)

| Describe the trip | Follow the day | Ask for changes |
|:---:|:---:|:---:|
| <img src="docs/images/readme/phone-form.webp" alt="Trip form on a phone: dates, number of days, budget and pace" width="250"> | <img src="docs/images/readme/phone-list.webp" alt="Stops of a day on a phone, with times, fees, warnings and a visited mark" width="250"> | <img src="docs/images/readme/phone-assistant.webp" alt="The assistant answers a question about rain and suggests an indoor museum" width="250"> |

## Contents

[Features](#features) · [How it works](#how-it-works) · [Quick start](#quick-start) ·
[Development](#development) · [Documents](#documents) · [Team](#team) ·
[Data and credits](#data-and-credits) · [Staging](#staging) · [Demo fallback](#demo-fallback)

## Features

- **Plans that are checked.** Every visit has an arrival time, a fee and a short reason. If opening
  hours or a fee are not verified, the route says so next to the stop.
- **Changes in your own words.** Write "move the Galata Tower to day 1" or "remove the Pera Museum"
  in English or Turkish, and undo a change. Ask about the weather, the tram to take or the ratings
  of a place. You can also add, move and remove stops by hand.
- **The places you want.** Search by name or by neighbourhood, such as Karaköy, and the route keeps
  the places you choose.
- **A detailed map.** Walks and drives follow the streets, with public transport suggestions.
- **The real cost.** Entry fees for foreign visitors or citizens, meals and transport add up against
  your budget, and the route tells you whether a museum card is cheaper than single tickets.
- **Useful on the way.** A local dish for each meal, photos of well-known places, ratings and
  reviews, and "Visited" marks on the stops.
- **Your account.** Saved routes, favorite places, trip preferences, a download of your stored data,
  and deletion of the account with all its routes.
- **English and Turkish**, also for the reason of each visit, on a computer and on a phone.

## How it works

```mermaid
flowchart LR
    Form["Trip form"] --> Select["Choose 30–60<br/>candidate places"]
    DB[("Places<br/>PostgreSQL + PostGIS")] --> Select
    Select --> LLM["Language model<br/>selects and orders"]
    LLM --> Engine["Route engine<br/>checks and repairs"]
    Engine --> Route["Route with times,<br/>costs and warnings"]
    Route -->|"change by text or by hand"| Engine
```

- **The language model never invents places, opening hours or prices.** For a route it returns the
  IDs of candidate places and a short explanation for each. Names, hours and fees always come from
  the database, and an answer with an unknown place is refused.
- **It keeps working when a service fails.** Gemini is the main model and Groq the fallback. If
  neither answers, Rotala plans the route itself, without explanations. Without the routing
  service, travel times are estimated from straight-line distances.
- **Your choices stay yours.** After a change by hand, the engine keeps your order and reports
  problems as warnings instead of moving stops around.

| Part | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Pydantic |
| Database | PostgreSQL with PostGIS |
| Frontend | React, TypeScript, Vite, Leaflet with MapLibre GL |
| Language models | Google Gemini and Groq through LiteLLM |
| Tests | pytest, Vitest, Playwright |
| Delivery | Docker Compose, GitHub Actions, Render, Neon |

The components, class diagrams and sequences are in the [Design Specification](docs/DesignSpec.md).

## Quick start

You need [Docker](https://www.docker.com/products/docker-desktop/) with Compose 2.24 or newer and
[uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the right Python version
by itself.

```bash
git clone https://github.com/imSurme/rotala-blg411e.git
cd rotala-blg411e
cp .env.example .env                       # local settings, never committed
docker compose up --build --detach --wait  # database, API and trip planner
uv sync                                    # Python environment for the next step
uv run python -m data.scripts.load_places  # the Istanbul places
```

Open <http://localhost:8080>, register with any made-up e-mail address and plan a trip. The API is
at <http://localhost:8000>, with its documentation at `/docs`.

**No API key is needed to try it.** Without keys, Rotala plans routes with its own planner and
estimates travel times. Text changes, explanations and street-accurate paths need keys in `.env`:

| Setting | Gives you |
|---|---|
| `GEMINI_API_KEY` or `GROQ_API_KEY` | routes chosen and explained by the language model, the assistant and changes in your own words |
| `ORS_API_KEY` | walking and driving times and paths along the streets |
| `GOOGLE_ROUTES_API_KEY` | public transport suggestions |
| `ADMISSION_PRICING_ENABLED=true` (no key) | the comparison of a museum card with single tickets |

[`.env.example`](.env.example) explains every setting. After a change to `.env`, run
`docker compose up --detach --wait` again.

## Development

After the quick start above:

```bash
docker compose stop api web                          # frees the API's port
docker compose up -d db                              # only the database
uv run alembic -c backend/alembic.ini upgrade head   # create or update the tables
uv run uvicorn app.main:app --reload --app-dir backend
```

In a second terminal, the frontend with hot reload on <http://localhost:5173>:

```bash
cd frontend
npm ci
npm run dev
```

| Check | Command |
|---|---|
| Backend tests with coverage | `uv run pytest --cov` (integration tests need the database) |
| Backend lint and format | `uv run ruff check .` and `uv run ruff format --check .` |
| Frontend | in `frontend/`: `npm run typecheck`, `npm run lint`, `npm test` and `npm run build` |

CI runs these checks on every pull request and requires at least 80% backend coverage.

| Folder | Contents |
|---|---|
| [`backend/`](backend) | the API: route generation, route engine, accounts, saved routes, migrations |
| [`frontend/`](frontend) | the web app |
| [`data/`](data/README.md) | the pipeline that collects, cleans and loads the places |
| [`tests/`](tests) | unit, integration, acceptance, end-to-end and performance tests |
| [`docs/`](docs) | the course documents, design notes and AI-usage logs |
| [`scripts/`](scripts) | tools for the repository, staging and the demo |

Branches, reviews, releases and all other commands: [CONTRIBUTING.md](CONTRIBUTING.md). Rules for
AI coding agents: [AGENTS.md](AGENTS.md).

## Documents

Rotala is the term project of BLG 411E Software Engineering at Istanbul Technical University.

| Document | What it answers |
|---|---|
| [Charter](docs/Charter.md) | Why the project exists, and what is in and out of scope |
| [Project Plan](docs/ProjectPlan.md) | Who does what and when, risks and milestones |
| [Requirements Specification](docs/RequirementsSpec.md) | What the system must do, with acceptance scenarios |
| [Requirements Analysis](docs/RequirementsAnalysis.md) | Use cases, screens and flow diagrams |
| [Design Specification](docs/DesignSpec.md) | Architecture, classes and sequences |
| [Database schema](docs/design/DatabaseSchema.md) · [Museum card prices](docs/design/AdmissionPricing.md) | Detailed design notes |
| [Open questions](docs/QUESTIONS.md) | Questions about the requirements and their answers |
| [AI-usage logs](docs/ai-usage/README.md) | Where we used AI, its errors and how we found them |

## Team

| Member | Development Role | Management Role |
|---|---|---|
| Deniz İnan Doğan | Data Engineer: data collection and cleaning pipeline, place data, data quality | Project Manager / Scrum Master: board, sprints, meetings, tracking |
| İbrahim Mert Sürme | AI Engineer: LLM integration, prompt design, natural-language parsing | Requirements and Customer Liaison, AI Usage Lead: customer meeting notes, customer-requests issues, AI-usage report, API costs |
| Celil Aslan | Backend Developer: backend API and system architecture, database schema, authentication | Configuration and Release Manager: branches, releases, CI/CD, Code Freeze |
| Mustafa Çağşak | Route Engine Developer: route validation and optimization, distance service | Quality and Test Lead: test plan, coverage, test report |
| Hikmet Gültekin | Frontend Developer: user interface, map view, route editing screens | Documentation Coordinator: consistency of deliverables |

## Data and credits

- **Places:** © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors (ODbL), with facts
  from [Wikidata](https://www.wikidata.org) and opening hours and fees we checked on official pages.
  How we collect and clean them: [data/README.md](data/README.md).
- **Map:** [OpenFreeMap](https://openfreemap.org) with © [OpenMapTiles](https://openmaptiles.org) and data
  from OpenStreetMap.
- **Travel times and paths:** © [openrouteservice](https://openrouteservice.org) by HeiGIT. Public
  transport suggestions come from Google Routes.
- **Weather:** [Open-Meteo](https://open-meteo.com) and [MET Norway](https://www.met.no/en)
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
- **Photos:** Unsplash and Wikimedia Commons; the author, license and source of each photo are in
  [photos.md](frontend/src/assets/photos.md).

## Staging

The live version is a shared deployment of `main` for the team, the TA and test participants
(WBS-10.4, #47), on free hosting: the API and the web app on Render, the database on Neon
(PostgreSQL 17 with PostGIS), the API and the database in Frankfurt. The health checks are
[`/health`](https://rotala-api.onrender.com/health) and
[`/health/ready`](https://rotala-api.onrender.com/health/ready) (with the database).

- **Test data only.** Use test accounts with made-up e-mail addresses, never real personal data.
- **Deploys.** Render deploys a commit of `main` only after its CI checks pass. The services are
  defined in [render.yaml](render.yaml); secrets are set in Render, never in the repository.
- **Access.** Render's free plan has one member, so ask Celil (configuration and release manager)
  for logs, settings, deploys and the test administrator. The whole team can see the Neon project.

**Wake it before a demo.** The API sleeps after 15 minutes without requests, and the first request
then takes about a minute. Ten minutes before a demo (NFR-06), run:

```bash
uv run python scripts/warm_up.py
```

It waits until the API and the database answer and ends with `READY`, or with `NOT READY` when the
demo has to run locally (R-01, see [Demo fallback](#demo-fallback)). Neon suspends the database
again after about 5 minutes without queries, so run the script once more right before the demo.
Opening the trip planner starts the wake-up too, but only the script tells you that both are awake.

**Check it after a deploy and before a demo**, once the API is awake:

```bash
uv run python scripts/smoke_staging.py --email <test account>
```

- It checks the API and its database, the frontend and the API address in its bundle, that the
  frontend has no `/api` rewrite, that CORS allows the frontend and refuses another origin, and that
  a test traveler can log in and read their routes. Each check prints `OK` or `FAIL` with the
  reason, and the run ends with `SMOKE OK` or `SMOKE FAILED`.
- Use a traveler account you registered on staging. Its password comes from
  `ROTALA_SMOKE_PASSWORD` or is asked for, never from an argument, and the output never shows it.
- It plans no trip, so `SMOKE OK` does not show that planning works (the LLM keys and their quota).
  Before a demo, also plan one short trip in the trip planner.

**Security settings to keep:**

- The frontend calls the API directly (`VITE_API_BASE_URL` in `render.yaml`), and the API allows
  browser requests only from the frontend's origin (`CORS_ORIGINS`, NFR-10). There is no `/api`
  rewrite and there are no pull request previews: through a rewrite, every user's login reached
  the API from Render's proxy, so one person could block an account for everyone (Q-50).
- Ten failed logins for one account from the same client address within 15 minutes block further
  attempts for that account from that address for 15 minutes (NFR-11). The address comes from the
  `CF-Connecting-IP` header (`CLIENT_IP_HEADER`, Q-50).

## Demo fallback

If staging does not answer on demo day (R-01, NFR-06), run Docker Compose 2.24 or newer and
uv on the demo laptop, from the same commit as staging (the `v1.0.0` release on demo day).
Rehearse all steps on that laptop while online. The first build downloads images and packages.

1. Copy [`.env.example`](.env.example) to `.env` in the repository root. The demo and its
   Compose fallback use the staging provider keys. Get `GEMINI_API_KEY`, `GROQ_API_KEY`,
   `ORS_API_KEY` and `GOOGLE_ROUTES_API_KEY` (public transport suggestions) from Celil and keep
   them in the ignored local `.env` file.
   See the [18 December PO decision in #47](https://github.com/imSurme/rotala-blg411e/issues/47#issuecomment-7841623779).

   Use the same effective non-secret values as staging for the settings below.

   - `EUR_TRY_RATE` for euro entry fees.
   - `ADMISSION_PRICING_ENABLED` (`true` on staging, never empty) for the museum card prices. It
     goes with the place data: load the same `cleaned_places.json` as staging.
   - `WEATHER_ENABLED` for the assistant's weather answers.
   - `LLM_ROUTE_MODELS` for the ordered generation and repair model chain, and `LLM_EDIT_MODELS`
     for the text-edit and assistant chain.
   - `ROUTE_GENERATIONS_PER_DAY`, `TEXT_EDITS_PER_DAY` and `TRANSLATIONS_PER_DAY` for the
     per-traveler limits.
   - BR-11 day and meal windows (`DAY_WINDOW_*`, `LUNCH_*_START`, `DINNER_*_START`),
     `MEAL_MINUTES`, `WALKING_LIMIT_MINUTES`, the extra minutes per car ride
     (`CAR_RIDE_EXTRA_MINUTES`, 10 on staging), and pace limits (`DAILY_LOAD_MINUTES_*`).
     Also match the per-person meal and transport estimates (`LUNCH_TRY_*`, `DINNER_TRY_*`,
     `TRANSPORT_TRY_*`).

   Also match the straight-line estimates: `STRAIGHT_LINE_DETOUR`, `STRAIGHT_LINE_WALKING_KMH`
   and `STRAIGHT_LINE_DRIVING_KMH`.

   Keep `ENVIRONMENT=local`. Compose sets the API's `DATABASE_URL` to its own PostGIS service.
   Generate a separate local `JWT_SECRET_KEY` of at least 32 characters using the command in
   `.env.example` so logins survive API restarts. The bundled nginx serves the site and proxies
   `/api/` on the same origin. Leave `CLIENT_IP_HEADER` empty and use the local defaults for
   `CORS_ORIGINS` and `VITE_API_BASE_URL`.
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
estimates (FR-32). Offline, the map may be missing (it comes
from OpenFreeMap, with OpenStreetMap as the fallback) and the itinerary list stays usable.
