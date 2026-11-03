# CLAUDE.md

Claude Code reads this file, not AGENTS.md, so it imports AGENTS.md: every agent works under
the same rules, and they are written in one place. Change the rules in AGENTS.md, not here.

@AGENTS.md

## Claude Code only

- Before calling a task done, run the same checks as CI from the repository root:
  `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest --cov`. Integration
  tests need `docker compose up -d db`; without it they are skipped, not failed, so say so when
  they were skipped.
- End each task with a ready-to-paste row for the AI-usage log of the member who ran you
  (`docs/ai-usage/<name>.md`, columns in `docs/ai-usage/README.md`), including every error you
  made and how it was caught.
- Personal settings stay out of the repository: `CLAUDE.local.md` for your own notes and
  `.claude/settings.local.json` for permissions and hooks. Add both to `.git/info/exclude`.
