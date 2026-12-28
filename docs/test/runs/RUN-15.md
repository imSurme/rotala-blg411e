# RUN-15 Retest of the browser tests in Firefox and WebKit, and why they failed

- Date and time (Istanbul): 26 Dec 2026, 12:58–13:25; the measurements at 12:26–12:32 and 14:03–14:16
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f), with the servers of RUN-04 (scripted LLM) and then those of RUN-03 (Compose API)
- Environment: as in RUN-03
- Command or procedure: all tests of the tag, unchanged, in Firefox and WebKit, once with each of the two servers. Only the waiting limits differ from RUN-03 and RUN-04: 20 s instead of Playwright's default of 5 s for an expected change of the page, and 120 s instead of 30 s for a test. No requirement sets these limits. In addition the route tests (`journey.spec.ts`, `real_api.spec.ts`) in WebKit with the system setting "reduce motion"
- Test IDs covered: BB-36, BB-71, BB-75, BB-78, SEC-15, the whole trip and the page tests
- Result:

  | Setup | Server | Passed | Failed | Skipped |
  |---|---|---:|---:|---:|
  | Firefox | Scripted LLM | 29 | 0 | 0 |
  | WebKit | Scripted LLM | 24 | 5 | 0 |
  | Firefox | Compose API | 28 | 0 | 1 |
  | WebKit | Compose API | 23 | 5 | 1 |
  | WebKit, reduced motion | Scripted LLM | 4 | 1 | 0 |

  The skipped test needs the scripted LLM (`real_api.spec.ts`).

**Why the tests failed.** Small scripts measured each cause on the same build:

1. **Firefox shows a route late** (#315). From the click on "Open" to the heading of the route, right after the login: 5.3 s in Firefox, 0.9 s in Chrome, 1.0 s in Edge. 15 s later it is 2.7 s, 0.5 s and 0.7 s. Firefox on Windows compiles the shader of the glass effect first (#287).
2. **WebKit crashes after "Plan my trip"** (#313): 3 of 3 times. With reduced motion, which skips the animated page turn, 0 of 3 times.
3. **WebKit does not focus a button on a mouse click**, on a plain page too. A dialog opened with the mouse therefore cannot give the focus back to its button (#314). Opened with the keyboard, it does.
4. **WebKit takes two `history.back()` calls in one script as one**, on a plain page too; 150 ms apart both count. So `history.spec.ts` fails there because of the test, not because of Rotala.
5. **The check of the login picture also measures the glass effect.** "The login picture grows with larger text" (`layout.spec.ts`) passed in three WebKit runs and failed in the last one; repeated ten times alone it failed four times. No text is cut. When the window gets narrower, the empty drawing of the glass behind the sample card keeps its old width (529 px for a card of 330 px) while the card is below the window, and the check counts it. Scrolled into the window, it has the right width again (346 px). It fails only if the effect is already drawn, so the test needs a correction, not the page.

- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-15/`
