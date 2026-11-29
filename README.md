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
docker compose up --build  # PostGIS + API on http://localhost:8000 (docs at /docs)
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
- A frontend pull request can get its own preview: add the `render-preview` label and Render
  builds that branch's frontend at `https://rotala-web-pr-<number>.onrender.com` within a few
  minutes (link on the PR under "Deployments"). The preview uses the staging API and database
  through the same `/api` rewrite, so test accounts and data are shared with staging. The API
  has no previews: a preview would run its migrations on the staging database. Render deletes
  the preview when the pull request is merged or closed. Each preview build uses Render's free
  build minutes (500 a month), so add the label only when a reviewer wants to try the change.
- The API sleeps after 15 minutes without requests; the first request then takes about a minute.
- Staging is for testing: use test accounts with made-up e-mail addresses, never real personal
  data, until the registration page shows the privacy notice (NFR-16).
- Login throttling counts the client address from the `CF-Connecting-IP` header
  (`CLIENT_IP_HEADER`, Q-50). Ten failed logins for one account from the same client IP within
  15 minutes block further attempts for that account from that IP for 15 minutes (NFR-11).
- Render's free plan has one member, so ask Celil (configuration and release manager) for logs,
  settings, deploys and the test administrator; the whole team can see the Neon project.
