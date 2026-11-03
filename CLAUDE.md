# CLAUDE.md

Shared agent rules live in AGENTS.md. This file imports them explicitly so they also load
when Claude-specific project or local instructions are present. Change shared rules in
AGENTS.md, not here. Claude Code can also load AGENTS.md directly; see the
[instruction-loading rules](https://code.claude.com/docs/en/memory#agents-md).

@AGENTS.md

## Claude Code only

- Personal settings stay out of the repository: `CLAUDE.local.md` for your own notes and
  `.claude/settings.local.json` for permissions and hooks. Add both to `.git/info/exclude`.
