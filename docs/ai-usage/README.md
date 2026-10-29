# AI Usage Log

Each member logs their AI-assisted work in their own file (`docs/ai-usage/<name>.md`), in the same PR as the work. Create your file with your first AI-assisted task. Log only AI-assisted work.

## Columns

| Column | Content |
|---|---|
| Date | Date of the work |
| WBS / PR | e.g. WBS-4.1 / #5 |
| Agent | Claude (incl. Claude Code), ChatGPT or Gemini |
| Task | What the AI was asked to do |
| Effort (AI / review) | AI effort: tokens and cost (Claude Code `/cost`) or number of messages. Review effort: time spent reviewing and fixing the output |
| Errors | Error category and short description; "None" if there were no errors |
| Detected by | One of: test, review, running the code, another agent |
| Fix | How the error was fixed |

## Error categories

- Hallucination (non-existent function, API or library)
- Logic error
- Requirement mismatch
- Missing or wrong test
- Security issue
- Missing error handling
- Style or project convention violation

## Template

```markdown
# AI Usage Log – <Name>

| Date | WBS / PR | Agent | Task | Effort (AI / review) | Errors | Detected by | Fix |
|---|---|---|---|---|---|---|---|
```
