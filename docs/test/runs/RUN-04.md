# RUN-04 End-to-end tests with the scripted LLM (Playwright)

- Date and time (Istanbul): 26 Dec 2026, 12:02–12:26
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f): the production build of the web app (`vite preview` on port 5173) and one API process of the tag, `tests/e2e/api_with_scripted_llm.py`, with its own database `rotala_e2e_test` (migrated, 1,126 active places) in the PostgreSQL of Docker Compose. Only the LLM's answers are scripted; there is no routing service, so travel times are estimates.
- Environment: as in RUN-03
- Command or procedure: in `frontend/`, one browser setup after another: `E2E_SCRIPTED_API=1 npm run e2e -- --project=<setup> --workers=1 --reporter=list,html,junit`
- Test IDs covered: BB-36, BB-71, BB-75, BB-78, SEC-15, the whole trip (`real_api.spec.ts`: plan, move, text edits, undo, save, reopen, translate) and the page tests of RUN-03
- Result: 145 tests: **126 passed, 19 failed**, 0 skipped.

  | Setup | Passed | Failed |
  |---|---:|---:|
  | Chromium 360 × 800 | 29 | 0 |
  | Chromium 1366 × 768 | 29 | 0 |
  | Chromium 1920 × 1080 | 29 | 0 |
  | Firefox 1366 × 768 | 15 | 14 |
  | WebKit 1366 × 768 | 24 | 5 |

  The same 18 tests failed as in RUN-03, at the same steps. New is the whole trip: it passes in Chromium at all three sizes and in Firefox, and fails in WebKit, where the page crashes after "Plan my trip" (as in BB-75). The reasons are in RUN-15.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-04/` (JUnit file of each setup, `console.log`, the error file of each failed test)
