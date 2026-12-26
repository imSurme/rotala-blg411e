# RUN-09 Load test (LOAD-01)

- Date and time (Istanbul): 26 Dec 2026, 11:58–12:01
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f)
- Environment: Windows 11 Pro, 8 threads, 16 GB; one API process (Uvicorn, `tests/e2e/api_with_scripted_llm.py`: scripted LLM, no routing service) and PostgreSQL 17 with PostGIS 3.6 in Docker Compose with 1,126 active places. Locust 2.48.0 ran on the same computer; no other test ran at that time.
- Command or procedure: `uvx locust@2.48.0 -f tests/performance/load/locustfile.py --headless --host http://127.0.0.1:8000 --users 20 --spawn-rate 20 --run-time 10m --stop-timeout 20 --only-summary --csv load-results` (the script itself ends the measurement after 3 minutes)
- Test IDs covered: LOAD-01
- Result: **Passed**. 20 travelers for 181 s, 1,784 measured requests, **0 failed**; highest 95th percentile of an endpoint **200 ms** (limit 2,000 ms).

  | Endpoint | Requests | Failed | Median (ms) | 95th percentile (ms) | Longest (ms) |
  |---|---:|---:|---:|---:|---:|
  | My routes | 385 | 0 | 11 | 36 | 196 |
  | Place search | 262 | 0 | 14 | 41 | 245 |
  | Route | 636 | 0 | 18 | 46 | 249 |
  | Visit details | 369 | 0 | 19 | 50 | 264 |
  | Moving a visit | 132 | 0 | 160 | 200 | 436 |

  Outside the measurement, each traveler registered, planned one trip and deleted the account: 60 requests, 0 failed.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-09/` (`locust.log` and the CSV files)
