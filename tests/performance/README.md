# Performance, reliability, security and usability tests (WBS-10.3, #151)

The tests of #151 run on staging, deployed from the tag `v1.0.0` (Code Freeze, 24 Dec). Each result
names its requirement for the Test Specification. Only a run on the tag is evidence; an earlier run
is a rehearsal (#237). The performance run on the tag is RUN-13 (`docs/test/runs/`). The local load
baseline is in [`load/`](load/README.md).

## Performance (NFR-01, NFR-02, NFR-03)

`sample_trips.json` holds the 20 three-day trip requests of NFR-01 (all paces, budget levels and
visitor types, balanced with and without accommodation: 5 foreign with accommodation, 5 foreign
without, 5 citizen with accommodation, 5 citizen without); `start_in_days` becomes the start date
on the day of the run and is recorded in the results JSON. `sample_edits.json` holds 20 supported
FR-45 text edits (English and Turkish) applied one after another to the first generated route,
with expected application-level `TextEditResult.status` values covering regeneration and BR-13 /
UC-05 validation cases.

Before the run:

1. The run needs 21 generations and 20 text edits of one account on one day. FR-29 allows 5 and 50,
   so `ROUTE_GENERATIONS_PER_DAY` must be at least 21 on staging (it is 30 there since 24 Dec, #47).
   Set it back afterwards.
2. Wake the API: `uv run python scripts/warm_up.py`. A cold start is excluded from the targets
   (EI-08).

Then, from the repository root, with the test account's password in `ROTALA_PERF_PASSWORD` or
typed when asked:

```powershell
uv run python scripts/measure_performance.py `
  --email <test account> `
  --output perf-results.json `
  --commit <deployed sha or tag> `
  --version <app version> `
  --config ROUTE_GENERATIONS_PER_DAY=30 `
  --config TEXT_EDITS_PER_DAY=50 `
  --config LLM_ROUTE_MODELS=<staging chain>
```

Optional non-3-day trip samples can be supplied with `--other-trips <file.json>`. They are timed
and recorded under `NFR-01 other`, separately from NFR-01's 3-day acceptance calculation. Only
allowlisted non-secret configuration keys are accepted by `--config`.

The script sends one untimed warm-up generation (a failed warm-up invalidates the overall run),
then the 20 trips (NFR-01), the 20 edits (NFR-02) and `--rounds` (default 5, must be >= 1) rounds
of other requests (NFR-03: reading a route, the route list, a place search, a place's details)
together with manual edits (move down/up on the first day with at least two visits, and add/remove
when place search returns a candidate). NFR-03 evaluates all other requests including manual edits,
and `NFR-03 manual` also evaluates manual edits on their own.

- Each NFR-02 request records `http_status`, `edit_status` and whether the outcome matched
  `expected_statuses` (not just HTTP 2xx). An `applied` edit must return the same route at the
  next version to count as successful and advance the tracked route version.
- A failed GET preserves the latest known route version; a failed initial move skips the reverse
  move; a failed manual add skips the remove. Malformed JSON responses are recorded safely as
  `malformed_json`.
- Valid fallback routes carrying `EXPLANATIONS_UNAVAILABLE` remain acceptable under FR-26 and are
  summarized separately under `fallback_summary`.
- A 429 stops the run, writes partial results marked `"status": "aborted"` with `"aborted": true`
  and `aborted_at`, and exits nonzero. Missing measurement groups are reported as `INCOMPLETE` and
  also return a nonzero exit code. The expected counts are recorded in the JSON: 20 fixed trips,
  20 fixed edits, eight other requests per round (including four manual edits). A partial group
  cannot pass by measuring only the requests that could be sent.
- Output and results JSON never contain the e-mail address, password, token, raw error text or
  response body.

## CR-16 compatibility (PR #230)

PR #230 adapted the harness to CR-16 (#229):

- `measure_performance.py` accepts the `reply` status (a grounded answer that leaves the route
  as it is) in `EDIT_STATUSES`.
- `sample_edits.json` keeps 20 edits and the six core FR-45 actions, and replaces four repeats
  with CR-16 cases: `set_pace`, `set_day_hours` (a `schedule_conflict` clarification is an
  accepted answer), `swap_days` in Turkish, and a question answered with `reply`.
- `sample_trips.json` plans four of the 20 trips with `transport_mode: "transit"`, one for each
  visitor type and accommodation combination. Trip 1, whose route the edits change, stays a
  driving trip, so NFR-02 times stay comparable with earlier runs. A transit generation asks
  Google Routes for its legs (Stage 2) and counts against the account's daily transit calls;
  edits use only cached Google answers.
- Record `LLM_EDIT_MODELS` and `WEATHER_ENABLED` with `--config`. CR-16 raises the default
  `TEXT_EDITS_PER_DAY` from 20 to 50 (FR-29).
- `RouteStop.kind == "accommodation"` stops are ignored by the `kind == "visit"` filter.

## Evidence for the other requirements of #151

| Requirement | Evidence | Status |
| --- | --- | --- |
| NFR-04 (failures of external services) | `tests/integration/backend/generation/test_generation_api.py`, `tests/integration/backend/text_edits/test_text_edit_api.py` (mocked provider errors, timeouts and rate limits) | automated, runs in CI |
| NFR-07 (passwords) | `tests/unit/backend/auth/test_passwords.py`, `tests/integration/backend/auth/test_login.py` (`test_logs_contain_no_email_password_hash_or_token`), `tests/integration/backend/auth/test_register.py`, `tests/unit/backend/test_request_log.py` | automated; staging logs searched in RUN-07 (`docs/test/runs/`) |
| NFR-15 (privacy, prompt minimization, masking, logs and route ownership) | Prompt privacy: `tests/unit/backend/test_llm_prompts.py`, `tests/unit/backend/test_llm_edit_prompts.py`; masking (incl. retries and fallback): `tests/unit/backend/test_llm_masking.py`, `tests/unit/backend/test_llm_edit_parser.py`; log checks: `tests/unit/backend/test_request_log.py`, `tests/integration/backend/auth/test_login.py`, `tests/integration/backend/manual_edits/test_edit_routing.py`; route ownership: `tests/integration/backend/auth/test_route_ownership.py`, `tests/integration/backend/manual_edits/test_edit_access.py`, `tests/integration/backend/generation/test_generation_api.py` | automated, runs in CI; staging logs searched in RUN-07 (`docs/test/runs/`) |
| NFR-17 (usability, 5 users) | Task list, think-aloud notes, completion and time per participant | UAT-01: guide and form in `tests/usability/`; result in the Test Specification §4 |
| NFR-26 (cost) | `tests/integration/backend/test_llm_call_log.py`; the LLM calls of the performance run | automated, runs in CI; calls and tokens recorded in RUN-13 (`docs/test/runs/`) |
