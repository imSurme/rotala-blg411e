# Performance, reliability, security and usability tests (WBS-10.3, #151)

The tests of #151 run against `v1.0.0`'s code before the Code Freeze (25 Dec), on staging, by
Mustafa and Deniz. Each result names its requirement for the Test Specification.

## Performance (NFR-01, NFR-02, NFR-03)

`sample_trips.json` holds the 20 three-day trip requests of NFR-01 (all paces, budget levels and
visitor types, with and without accommodation); `start_in_days` becomes the start date on the
day of the run. `sample_edits.json` holds the 20 text edits of NFR-02, applied one after another
to the first generated route.

Before the run:

1. On staging, set `ROUTE_GENERATIONS_PER_DAY` and `TEXT_EDITS_PER_DAY` to 25: the run needs 21
   generations and 20 text edits of one account, more than FR-29 allows a day. Set them back
   afterwards.
2. Wake the API: `uv run python scripts/warm_up.py`. A cold start is excluded from the targets
   (EI-08).

Then, from the repository root, with the test account's password in `ROTALA_PERF_PASSWORD` or
typed when asked:

```powershell
uv run python scripts/measure_performance.py --email <test account> --output perf-results.json
```

The script sends one untimed warm-up generation, then the 20 trips (NFR-01), the 20 edits
(NFR-02) and five rounds of other requests (NFR-03: reading a route, the route list, a place
search, a place's details) with manual edits counted on their own (a move down and back up). A
failed or timed-out request counts as slower than the target; a 429 stops the run. It prints one
verdict per requirement, for example `NFR-01: 19 of 20 within 30 s (target 18): PASS`, and writes
the timings without any personal data.

## Evidence for the other requirements of #151

| Requirement | Evidence | Status |
| --- | --- | --- |
| NFR-04 (failures of external services) | `tests/integration/backend/generation/test_generation_api.py`, `tests/integration/backend/text_edits/test_text_edit_api.py` (mocked provider errors, timeouts and rate limits) | automated, runs in CI |
| NFR-07 (passwords) | `tests/unit/backend/auth/test_passwords.py`, `tests/integration/backend/auth/test_login.py`, `tests/integration/backend/auth/test_register.py` | automated; the log scan on staging is still to do |
| NFR-15 (privacy, another traveler's route) | `tests/integration/backend/auth/test_route_ownership.py`, `tests/integration/backend/manual_edits/test_edit_access.py`, `tests/integration/backend/generation/test_generation_api.py` | automated, runs in CI |
| NFR-17 (usability, 5 users) | Task list, think-aloud notes, completion and time per participant | to do on 23–24 Dec |
| NFR-26 (cost) | `tests/integration/backend/test_llm_call_log.py`; the LLM usage of the run from `GET /api/v1/admin/llm-usage` | to record after the run |
