# RUN-20 Main flow in Safari (BB-79)

- Date and time (Istanbul): 28 Dec 2026, about 16:10
- Who: Hikmet Gültekin, by hand (report written with Claude)
- Build: v1.0.0 (8c2f17f) on staging, https://rotala-web.onrender.com, with the real models
- Environment: macOS 27.0, the installed Safari 27.0, not Playwright's WebKit
- Command or procedure: log in, plan a short trip, move a visit, change the route with a sentence to the assistant, save it and open it again
- Test IDs covered: BB-79 (Safari on macOS)
- Result: **every step worked.** The route opened after "Plan my trip" and the page did not crash, so the crash of Playwright's WebKit (#313) was not seen in Safari.
- Not covered: Safari on iOS and Chrome on Android, so BB-79 stays Blocked. The keyboard, the focus after a dialog (#314) and a screen reader were not tried.
- Evidence: the tester's report; no recording was made
