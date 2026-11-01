# AI Usage Log – Celil Aslan

| Date | WBS / PR | Agent | Task | Effort (AI / review) | Errors | Detected by | Fix |
|---|---|---|---|---|---|---|---|
| 2026-10-31 | WBS-10.1 / #5 | Claude | Plan my WBS tasks from the Project Plan | AI: part of a ~3 h claude.ai session (token count not shown) / review: _fill in_ | Requirement mismatch: first task list used the 22 Oct draft of the plan, not the released `project-plan-v1.0` (different WBS IDs and dates) | review | Re-planned from the released plan in `docs/ProjectPlan.md` |
| 2026-10-31 | WBS-10.1 / #5 | Claude | Acceptance criteria and tests first, then backend skeleton (FastAPI, settings, health checks), Alembic baseline (PostGIS), Dockerfile, Docker Compose, CI workflow, PR/issue templates, CONTRIBUTING.md, AGENTS.md | AI: ~1.5 h of the session; 31 tests, 100% coverage / review: _fill in_ | Logic error: the migrations folder `backend/alembic` shadowed the installed `alembic` package | running the code (ruff import check) | Renamed the folder to `backend/migrations` |
| 2026-10-31 | WBS-10.1 / #5 | Claude | (same task) | – | Hallucination: a test imported a helper module (`tests_helpers`) that did not exist | review | Helper written inside the test file |
| 2026-10-31 | WBS-10.1 / #5 | Claude | (same task) | – | Logic error: an integration test imported from `conftest.py` with a relative import, which fails in pytest's importlib mode | review | Turned the helper into a pytest fixture |
| 2026-10-31 | WBS-10.1 / #5 | Claude | (same task) | – | Style or project convention violation: test client used `httpx`, which Starlette now marks as deprecated | running the code (test warning) | Switched the dev dependency to `httpx2` |
| 2026-10-31 | WBS-10.1 / #5 | Claude | Add agent limits and the AI-usage log rule to AGENTS.md and CONTRIBUTING.md (review comment by İbrahim) | AI: a few minutes / review: _fill in_ | None | – | – |
| 2026-11-01 | WBS-10.1 / chore/pytest-data-path | Claude | Add `data/scripts` to pytest's pythonpath (requested by Deniz), checked with a sample data test; one line in CONTRIBUTING.md | AI: ~5 min / review: _fill in_ | None | – | – |
