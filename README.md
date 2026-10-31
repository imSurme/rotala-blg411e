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
