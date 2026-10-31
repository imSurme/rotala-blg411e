## What and why

<!-- One or two sentences. -->

Closes #  <!-- issue number; use "Part of #N" if this PR does not finish the issue -->
WBS:      <!-- e.g. WBS-2.2 -->
Requirements: <!-- FR-/NFR-/SC- IDs this PR implements or tests, e.g. FR-03, SC-07 -->

## How to test

<!-- Commands or steps the reviewer runs, e.g. `uv run pytest tests/unit/backend` -->

## Checklist

- [ ] Tests added or updated in `tests/` (written before the code), and CI is green
- [ ] No secrets or personal data in the diff; new settings added to `.env.example`
- [ ] Docs updated if behavior changed (README, CONTRIBUTING, `docs/`, OpenAPI descriptions)
- [ ] AI use logged in the AI-usage log (tool, what it produced, review effort, errors found); `ai-assisted` label if substantial
- [ ] Document deliverable only: release published with the guide's exact name, **target = this branch**; a teammate approved before the TA was added as reviewer
