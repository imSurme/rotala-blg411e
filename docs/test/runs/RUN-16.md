# RUN-16 Main flow with the keyboard alone (BB-78, BB-79)

- Date and time (Istanbul): 26 Dec 2026, 12:52–12:58
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f): the servers of RUN-04. The test files are those of `docs/test-spec`, whose product code equals the tag
- Environment: as in RUN-03 and RUN-12
- Command or procedure: `keyboard.spec.ts` in nine browser setups, one after another, with `E2E_SCRIPTED_API=1`, one worker and a waiting limit of 20 s. Its first test is the one of the tag (login and trip form). Its second test is new: log in, plan a trip, move a visit, change the route with a sentence, save it and open it again, with key presses only. Every Tab stop must show its focus, except one known line on the map (#314); inside the date field the browser does not tell a script which part has the focus, so the test cannot check it there
- Test IDs covered: BB-78; BB-79 (Chrome, Edge, Firefox)
- Result: 18 tests: **17 passed, 1 failed**.

  | Setup | Login and trip form | Main flow |
  |---|---|---|
  | Chromium 360 × 800, 1366 × 768 and 1920 × 1080 | Passed | Passed |
  | Playwright's Firefox | Passed | Passed |
  | Playwright's WebKit | Passed | **Failed**: the page crashes after "Plan my trip" (#313) |
  | The same with reduced motion | Passed | Passed |
  | Installed Chrome 159, Edge 159 and Firefox 159 | Passed | Passed |

  BB-78 fails because of WebKit. The known line is the wide invisible one over a path of the map: Chromium stops there without a visible focus; the list has a button for the same way.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-16/`
