# Contributing to Rotala

How we set up, branch, review, release and run the code. Questions about these rules go to the
configuration and release manager (Celil Aslan).

## 1. Set up once

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
[Docker Desktop](https://www.docker.com/products/docker-desktop/). uv installs the right Python
version (3.13, from `.python-version`) by itself.

```bash
uv sync                    # creates .venv with the backend and dev tools
cp .env.example .env       # local settings; never commit .env
docker compose up -d db    # PostGIS on localhost:5432
```

## 2. Everyday commands (from the repository root)

| Task | Command |
|---|---|
| Run the API with auto-reload | `uv run uvicorn app.main:app --reload --app-dir backend` → http://localhost:8000/docs |
| Run the whole stack in Docker | `docker compose up --build` → the trip planner on http://localhost:8080, from this machine only (the frontend's production build, as on Render; `WEB_PORT` changes the port), the API on http://localhost:8000; also the demo's local fallback (NFR-06, R-01) |
| Apply migrations | `uv run alembic -c backend/alembic.ini upgrade head` |
| New migration | `uv run alembic -c backend/alembic.ini revision --autogenerate -m "add places" --rev-id 0002` |
| Create or remove an administrator | `uv run python backend/manage.py create-admin` (reads `ADMIN_EMAIL`, `ADMIN_PASSWORD`) · `remove-admin` (reads `ADMIN_EMAIL`); for Neon, run it locally with its `DATABASE_URL` |
| Wake the deployed API before a demo | `uv run python scripts/warm_up.py`, 10 minutes before (NFR-06); if it ends with `NOT READY`, run the demo locally (R-01): `docker compose up --build`, then http://localhost:8080 (first-time setup: "Demo fallback" in README.md) |
| Check staging after a deploy and before a demo | `uv run python scripts/smoke_staging.py --email <test account>`, once the API is awake; the password comes from `ROTALA_SMOKE_PASSWORD` or is asked for. It prints each check as `OK` or `FAIL` and ends with `SMOKE OK` or `SMOKE FAILED` (README.md, "Staging") |
| Tests with coverage | `uv run pytest --cov` |
| Lint and format | `uv run ruff check . --fix` and `uv run ruff format .` |
| Frontend checks (as in CI) | in `frontend/`: `npm ci`, then `npm run typecheck`, `npm run lint`, `npm test` and `npm run build` |
| Regenerate the frontend's API types (after any API change) | in `frontend/`, after `npm ci`: `npm run api-types`, then commit `frontend/src/api/openapi.json` and `frontend/src/api/schema.d.ts`. CI fails while they differ from the API, and `npm run typecheck` fails while the frontend sends a field the API no longer has or lacks one it requires |
| End-to-end smoke tests (`tests/e2e/`) | `docker compose up -d --build`, then in `frontend/`: `npx playwright install chromium` (once) and `npm run e2e`; see [tests/e2e/README.md](tests/e2e/README.md) |
| Add a dependency | `uv add <package>` (backend) · `uv add --group dev <package>` · `uv add --group data <package>` |

Integration tests (`tests/integration/`) need the database from `docker compose up -d db`, except
`tests/integration/compose/`, which needs only the Docker CLI, and `tests/integration/scripts/`,
whose export tests need Microsoft Edge and `pdftotext` (§7). Without them they are skipped
locally; in CI they always run, except the export tests (CI has no Edge). The database tests
create and drop their own `<db>_test` database, so your local data is never touched.

## 3. Repository layout

| Path | Contents |
|---|---|
| `backend/app/` | FastAPI app: `api/routes/` (endpoints), `api/deps.py` (login and route-ownership dependencies), `auth/` (passwords, tokens, accounts; no FastAPI imports), `candidates/` (candidate place selection and scoring; WBS-4.2), `core/` (settings), `db/` (engine, sessions), `models/` (ORM, the database tables), `schemas/` (Pydantic data shapes for the API, the LLM and the route engine; no logic), `route_engine/` (travel times, constraint checks and ordering; WBS-5.x), `llm/` (prompts, the LiteLLM client and the LLM call log; WBS-4.x, 6.x) |
| `backend/migrations/` | Database migrations (Alembic) |
| `data/` | Data pipeline: `scripts/`, `manual/` corrections, `processed/` exports. Tests for the scripts go to `tests/unit/data/` and import from the `data.scripts` package, e.g. `from data.scripts.<script_name> import ...` |
| `frontend/` | React (Vite) app |
| `scripts/` | Repository tools, not part of the app: `export_openapi.py` (the API description for the frontend's generated types, §2), `export_pdf.py` (a course document to an A4 PDF with its word count, see §7), `warm_up.py` (wakes the deployed API before the demo, §2) and `smoke_staging.py` (checks staging after a deploy, §2). Tests go to `tests/unit/scripts/` and `tests/integration/scripts/` |
| `tests/` | **All** tests (course rule): `unit/<module>/`, `integration/<module>/`, `acceptance/` (the Requirements Spec's Gherkin scenarios in `features/*.feature`, with tests named after their scenario IDs, e.g. `test_SC06_...`), later `e2e/`, `performance/`, `security/` |
| `AGENTS.md` | Rules and commands for AI coding agents (source of truth, test-first, ask instead of guessing) |
| `docs/` | **All** course documents, with the exact file names from the course guide |

Feature endpoints are mounted under `/api/v1`. Health checks are `/health` (liveness) and
`/health/ready` (database).

## 4. Branches

`main` is protected: nobody pushes to it directly, AI agents included. Every change goes
**branch → PR → teammate review → merge**.

| Work | Branch name |
|---|---|
| Feature | `feature/<issue>-<short-name>` (e.g. `feature/12-auth-jwt`) |
| Bug fix | `fix/<issue>-<short-name>` |
| Tooling, CI, config | `chore/<short-name>` |
| Course documents | exactly as in the guide: `docs/charter`, `docs/project-plan`, `docs/requirements-spec`, `docs/requirements-analysis`, `docs/design-spec`, `docs/test-spec` |

Keep branches short-lived (a few days). Before asking for a review, update the branch with
`main` (`git pull origin main`) and make sure CI is green.

## 5. Pull requests and reviews

- One topic per PR; fill in the template (`Closes #N`, WBS ID, how to test, checklist).
- Tests come first: write them from the acceptance criteria, then the code. Backend coverage
  must stay at or above 80% (CI fails below it).
- At least **one teammate approves** before merging. Default reviewer: the backup in the Project
  Plan (§4.1), requested automatically by area from `.github/CODEOWNERS`. Reviews count as
  individual contribution, so review carefully and leave comments.
- Reviewer checks: correctness against the acceptance criteria and edge cases, tests for the
  critical cases, security (input validation, authorization, no secrets), readability. For
  AI-generated code, also check that the libraries and APIs it uses really exist.
- Every review comment gets a reply saying what changed. Resolve a conversation only after the
  fix, or after replying with reasoning when we disagree.
- Merge: **Create a merge commit** for every PR, code and documents. Each commit stays on `main`
  with its author, and the commits that document releases point to stay in `main`'s history. Do
  not use squash or rebase merging.
- After the merge, delete the branch on GitHub (except `docs/...` branches, which releases point
  to) and locally with `git branch -d <branch>`; start new work on a new branch from `main`.

## 6. Database migrations

- One migration per PR, created with `--autogenerate` and then **read and edited by hand**
  (`env.py` writes the GeoAlchemy2 import for PostGIS columns). A migration may also be frozen
  SQL compiled from the models, as `0002` is.
- Either way, the models and the migrations must agree: `test_schema_matches_models.py` fails when
  they differ, for example when a model changed without a new migration.
- Never edit a migration that is already on `main`; add a new one.
- If someone merged a migration before you, re-point yours (`down_revision`) to theirs. The test
  `test_migration_history_has_a_single_head` fails until you do.
- Every migration has a working `downgrade()`; CI checks the full round trip.
- A migration must work with the code of the release before it. On staging, the old API keeps
  serving for up to a minute after a deploy has migrated the database, and keeps serving if the
  new one fails to start. So add a column or table in one PR and remove the old one in a later
  PR, never both at once. A deployed database is fixed with a new migration, not downgraded.

## 7. Course documents and releases

1. Write the document on its branch (`docs/...`) and open a PR to `main` early, as a draft.
2. A teammate reviews and approves the PR.
3. **By the deadline** (Sunday 23:59 of the due week), publish a release with the exact name
   (`requirements-spec-v1.0`, ...) and **Target = the PR branch, not `main`**. Open the release
   page and check that the document is in it.
4. Add the TA as reviewer.
5. **Never delete and recreate a release**: it moves the publication time and can count as late.
6. Revision: commit the fixes to the **same PR**, reply to each comment, resolve it, and merge
   before the next document's deadline.

**PDF and word count.** Since the 19 Nov assignment, a document has a word limit (7,500) counted
on its A4 PDF. Export it from the repository root with Microsoft Edge and `pdftotext`, to a
folder outside the repository so that the export is not committed. Git for Windows has
`pdftotext` in `C:\Program Files\Git\mingw64\bin`; if `Get-Command pdftotext` finds nothing, add
that folder to `PATH` for the session with `$env:Path += ';C:\Program Files\Git\mingw64\bin'`.

```powershell
uv run --with markdown python scripts/export_pdf.py docs/<Document>.md ..\export
```

It writes `<Document>.pdf`, `.html` and `.txt`, then prints `TOTAL <words>`, the same count as
`pdftotext -enc UTF-8 <Document>.pdf - | wc -w` in Git Bash, and the words under each heading
(levels 1 to 4). Keep `-enc UTF-8` when you count by hand: without it, Git for Windows'
`pdftotext` drops characters such as a standalone em dash, and the count comes out lower. Images
resolve from the document's folder; a missing one stops the export and names its path. A failed
run keeps the previous export. For a page break, put `<div style="break-before: page"></div>` on
a line of its own between blank lines (GitHub shows nothing). If Edge is not in
`C:\Program Files (x86)\Microsoft\Edge\Application`, point to it with
`$env:EDGE = '<path>\msedge.exe'`.

The only release on `main` is **`v1.0.0` at Code Freeze (25 Dec)**; the final demo runs from it.

## 8. Customer requests

Within **48 hours** of each customer (TA) meeting, open one issue per request with the
*Customer request* template (it adds the `customer-requests` label). Assign it and set its board
status. Close it with the PR that implements it (`Closes #N`) or as *not planned* with the
reasoning written in the issue.

## 9. Secrets and personal data

- Real keys and passwords live only in your `.env`, GitHub Actions secrets and Render settings.
  When you add a setting, add its name (without a value) to `.env.example`.
- CI scans every PR and the full history with gitleaks. If a secret reaches GitHub, deleting it
  is not enough: **rotate the key immediately** and tell the team.
- No personal data in prompts sent to LLM providers, in logs or in test fixtures.

## 10. AI teammates

AI agents (Claude, ChatGPT, Gemini) write code, tests and drafts; the member who uses them
reviews the output, commits it from their own account and logs it in their own file
`docs/ai-usage/<name>.md`, **in the same PR as the work** (columns and error categories:
[docs/ai-usage/README.md](docs/ai-usage/README.md)). No agent reviews its own output, and every
action on GitHub (push, PRs, issues, review comments, releases) is done by a person.
Add the `ai-assisted` label to PRs with substantial AI-generated content.
Coding agents read [AGENTS.md](AGENTS.md); when an agent hits an unclear or TBD requirement it
writes a question to `docs/QUESTIONS.md` instead of guessing, and the requirements owner answers.
