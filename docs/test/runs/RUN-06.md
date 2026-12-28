# RUN-06 Foreign origins and encrypted traffic on staging (SEC-08)

- Date and time (Istanbul): 26 Dec 2026, 11:16; headers read again at 12:01
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f), as deployed; the API reports version 1.0.0
- Environment: staging, `https://rotala-api.onrender.com` and `https://rotala-web.onrender.com` (Render, Neon)
- Command or procedure: the checks of `scripts/smoke_staging.py` up to its login, then one request each to `http://rotala-api.onrender.com/health` and `http://rotala-web.onrender.com/` without following the redirect. At 12:01 `curl` sent the same preflight request from both origins to show its headers.
- Test IDs covered: SEC-08 (staging part; the automated part is in RUN-01)
- Result: **Passed**.
  - A request from the web app's address is allowed (200); one from `https://example.com` is refused (400) without an `Access-Control-Allow-Origin` header, so a browser blocks it.
  - Both `http://` addresses answer 301 to `https://`.
  - Also seen: the API is ready, and the route list answers 401 without a login.
  - Not part of SEC-08 and not run here: the script's login and its list of the account's routes (RUN-08 has them).
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-06/`. A first try a few minutes earlier timed out, because the free service was asleep (EI-08); this is the complete repeat.
