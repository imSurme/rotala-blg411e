# RUN-03 End-to-end tests against the Compose API (Playwright)

- Date and time (Istanbul): 26 Dec 2026, 11:34–11:56
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f): the production build of the web app (`npm run build`, `vite preview` on port 5173) and the API and database of Docker Compose, without LLM keys
- Environment: Windows 11 Pro, 8 threads, 16 GB, Radeon RX 570; Playwright 1.65.1 with its Chromium (build 1255), Firefox 159.0 and WebKit 27.2; axe 4.14.0
- Command or procedure: in `frontend/`, one browser setup after another: `npm run e2e -- --project=<setup> --workers=1 --reporter=list,html,junit`
- Test IDs covered: BB-36, BB-71, BB-75, BB-78, SEC-15, and page tests without an ID of their own (glass look, history, layout, language, map, visited places)
- Result: 145 tests: **122 passed, 18 failed, 5 skipped**. The skipped one is the whole trip (`real_api.spec.ts`), which needs the scripted LLM (RUN-04).

  | Setup | Passed | Failed | Skipped |
  |---|---:|---:|---:|
  | Chromium 360 × 800 | 28 | 0 | 1 |
  | Chromium 1366 × 768 | 28 | 0 | 1 |
  | Chromium 1920 × 1080 | 28 | 0 | 1 |
  | Firefox 1366 × 768 | 14 | 14 | 1 |
  | WebKit 1366 × 768 | 24 | 4 | 1 |

  - **Firefox:** all 14 failed tests open a route or the accommodation map in the first seconds after a page load. The page then waits about 6 s, because Firefox on Windows does no other WebGL work until the shader of the glass look is compiled; Playwright stops waiting after 5 s. #287 names this limitation. Affected: BB-36, BB-71, BB-75, SEC-15 and ten page tests.
  - **WebKit:** in `glass.spec.ts` ("a saved cover travels…") and in BB-71 the focus does not return to "Add a place" after Escape closes the dialog; in `history.spec.ts` two quick Back presses go back only one page; in BB-75 the page crashed while the new route was opening. The reasons are in RUN-15.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-03/` (JUnit file of each setup, `console.log`, the error file of each failed test). A first attempt at 11:32 with Playwright's default of four workers overloaded the computer and was stopped after a minute; it is kept in `stopped-attempt/` and not counted.
