# RUN-01 Backend and pipeline tests with coverage (pytest)

- Date and time (Istanbul): 26 Dec 2026, 11:08–11:13
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f)
- Environment: Windows 11 Pro, 8 threads, 16 GB; Python 3.13.18, pytest 9.2.0, coverage.py 7.17.0; PostgreSQL 17.11 with PostGIS 3.6 in Docker. No API key was set, so no test could reach a provider. Data: migrated `*_test` databases, created and dropped by the test session, and `data/processed/cleaned_places.json`.
- Command or procedure: `uv run pytest --cov`, split by folder into five parts that ran at the same time, each with its own database and coverage file: (a) `tests/unit`, (b) integration tests of accounts, generation and text edits, (c) of manual edits and saved routes, (d) all other integration tests, (e) `tests/acceptance`. Then `coverage combine`, `coverage xml` and `coverage report`.
- Test IDs covered: UNIT-01 to UNIT-71, UNIT-103 to UNIT-119, UNIT-138 to UNIT-144; IT-01 to IT-13; the pytest cases of BB-01 to BB-126 and SEC-01 to SEC-17.
- Result: 5,347 tests: **5,319 passed, 28 xfailed, 0 failed, 0 skipped**.
  - The 28 are recorded LLM answers that differ from the expected edit (`xfail`, #270). UNIT-43 therefore counts as **Failed**; every other ID above passed.
  - Coverage of `backend/app` and `data/scripts`: branches 3,153 of 3,392 (**92.95%**), lines 10,970 of 11,188 (98.05%), both combined 97%. The CI gate is 80%.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-01/` (five JUnit files and logs, `coverage.xml`, `coverage-report.txt`). [CI run of the tag](https://github.com/imSurme/rotala-blg411e/actions/runs/51665363559): 5,305 passed, 28 xfailed and the same coverage; CI skips 14 of the 15 PDF export tests (IT-12), because it runs on Linux without Edge; they passed here.
