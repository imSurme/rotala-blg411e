# RUN-12 Main flow in installed browsers (BB-79)

- Date and time (Istanbul): 26 Dec 2026, 12:33–12:36
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f): the servers of RUN-04 (production build of the web app, API of the tag with the scripted LLM)
- Environment: Windows 11 Pro; the browsers installed on this computer, not Playwright's builds: Chrome 159.0.8154.113, Edge 159.0.4402.78, Firefox 159.0.1; window 1366 × 768
- Command or procedure: Playwright 1.65.1 starts the installed browser (`channel: 'chrome'`, `'msedge'`, `'moz-firefox'`) and runs the tag's unchanged `real_api.spec.ts` (log in, plan, move, text edits, undo, save, reopen, translate) and `smoke.spec.ts` with `E2E_SCRIPTED_API=1` and a waiting limit of 20 s
- Test IDs covered: BB-79 (Chrome, Edge, Firefox)
- Result: **Chrome 4 of 4 passed, Edge 4 of 4 passed, Firefox 0 of 4.** The Firefox result says nothing about Rotala: all four tests stop at the login. Playwright drives an installed Firefox over WebDriver BiDi, and there its `fill()` sets a field's text by script instead of typing it. React does not notice such a change, so the form was sent empty. With real key presses the whole main flow works in the same Firefox (RUN-16).
- Not covered: Safari, Chrome on Android and Safari on iOS. This computer cannot run them, so BB-79 needs a person with these devices.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-12/`
