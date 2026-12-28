# RUN-07 Personal data in the staging logs (SEC-02)

- Date and time (Istanbul): 26 Dec 2026, 11:51–11:54
- Who: Celil Aslan (with Claude), in the Render dashboard
- Build: v1.0.0 (8c2f17f), the live deploy of `rotala-api` since 25 Dec, 00:00
- Environment: staging (Render); the application logs of the last 7 days, all that Render keeps
- Command or procedure: searched the logs with regular expressions for any e-mail address (`/[A-Za-z0-9._%-]+(@|%40)[A-Za-z0-9.-]+/`), any access token (`/eyJ[A-Za-z0-9_-]+/`) and `/(argon2|Bearer|password)/`. As a check that the search works, `/auth.log[a-z]+/` was searched too.
- Test IDs covered: SEC-02 (staging part; the automated part is in RUN-01)
- Result: **Passed**.
  - No line with an e-mail address and none with a token, although travelers logged in 9 times on this build (25 Dec, 01:34 to 19:03).
  - The third search found two harmless lines: the name of a database migration and a request `GET /api/v1/account/password`.
  - The control search found the login requests, which show only method, path, status and duration.
- Evidence: the searches can be repeated in Render until about 1 Jan 2027, when it deletes these logs. No screenshot is attached, because the dashboard shows account data.
