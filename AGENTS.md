# AGENTS.md: instructions for coding agents

README.md and CONTRIBUTING.md are written for people; this file is for AI coding agents
(Claude Code, Codex, Copilot, Gemini CLI, ...) working in this repository. The team member who
runs an agent reviews its output and is accountable for it.

## Source of truth

- Requirements: `docs/RequirementsSpec.md` (FR-, NFR-, US-, UC- IDs) and its Gherkin scenarios in
  `tests/acceptance/features/*.feature` (tagged `@SC-xx`). Scope: `docs/Charter.md`. Plan and task
  IDs (WBS-x.y): `docs/ProjectPlan.md`.
- Do not add behaviour that is not in the requirements or in the issue you are working on.
- If a requirement is ambiguous, missing or marked TBD, do not guess. Add an entry to
  `docs/QUESTIONS.md` (requirement ID, question, the options you see) and leave that part
  unimplemented.
- Do not edit course documents in `docs/` or feature files unless the task is that document or an
  approved change request (CR-xx).

## Workflow (test-first)

1. Turn the acceptance criteria (Gherkin scenarios or the issue's criteria) into pytest tests
   first. Acceptance tests go to `tests/acceptance/` and are named `test_SC<nn>_<short_name>`;
   unit and integration tests go to `tests/unit/<module>/` and `tests/integration/<module>/`.
2. Run them and confirm they fail.
3. Implement until they pass. Backend coverage must stay at or above 80%.
4. Name the requirement IDs a function implements in its docstring, e.g. `Implements FR-07.`

## Commands (from the repository root)

- Install: `uv sync`
- Database for integration tests: `docker compose up -d db`
- Tests: `uv run pytest --cov`
- Lint and format: `uv run ruff check . --fix` and `uv run ruff format .`
- Migrations: `uv run alembic -c backend/alembic.ini upgrade head`; a new one:
  `uv run alembic -c backend/alembic.ini revision --autogenerate -m "<message>" --rev-id <nnnn>`,
  then read and edit the generated file.

## Constraints

- Stack (charter): FastAPI, SQLAlchemy 2 + Alembic, PostgreSQL/PostGIS, Pydantic; React (Vite) +
  Leaflet; LiteLLM with Gemini (Groq as fallback). Do not add a framework or external service
  without the team's agreement.
- The LLM only selects and orders places from our database. It never invents places, opening
  hours or prices; those always come from the database.
- Never commit to `main`. Work on a branch named as in CONTRIBUTING.md; a human opens, reviews and
  merges the PR.
- Never put secrets, API keys or personal data in code, tests, prompts or logs. New settings go
  to `.env.example` without values.
- Do not change `.github/workflows/`, lower the coverage threshold, or skip or delete failing
  tests to make CI pass. Report the problem instead.
