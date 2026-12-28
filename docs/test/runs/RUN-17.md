# RUN-17 Waking the staging system before a demo (NFR-06)

- Date and time (Istanbul): 26 Dec 2026, 16:25–16:26
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f), as deployed; `scripts/warm_up.py` as on the tag
- Environment: staging, `https://rotala-api.onrender.com` (Render free plan, Neon). The API was asleep: its first request got no answer within 60 s
- Command or procedure: `uv run python scripts/warm_up.py`. It asks the liveness check (`/health`) until the API answers and then the readiness check (`/health/ready`) until the database answers too, for at most 180 s
- Test IDs covered: none of §2 or §3; the check that §2.2 names for NFR-06
- Result: **Passed** (exit code 0): the API answered after 65 s, the database after 66 s. The deployed system therefore wakes well within the 10 minutes that NFR-06 plans before a demo.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-17/`
