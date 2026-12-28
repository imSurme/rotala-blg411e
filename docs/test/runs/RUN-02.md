# RUN-02 Unit tests of the web app with coverage (Vitest)

- Date and time (Istanbul): 26 Dec 2026, 11:13–11:17
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f)
- Environment: Windows 11 Pro, 8 threads, 16 GB; Node 24.12.0, Vitest 5.1.0 with jsdom 26.1.0 and `@vitest/coverage-v8` 5.1.0; `fetch` is stubbed, no API runs.
- Command or procedure: in `frontend/`: `npx vitest run --maxWorkers=3 --coverage --reporter=default --reporter=junit --outputFile.junit=RUN-02.xml`
- Test IDs covered: UNIT-72 to UNIT-102, UNIT-120 to UNIT-137, UNIT-145 to UNIT-148; the Vitest cases of BB-02 to BB-114, SEC-16.
- Result: 53 files, 808 tests: **808 passed**, 0 failed, 0 skipped. Coverage of `frontend/src`: lines 3,112 of 3,535 (**88.03%**), branches 2,724 of 3,295 (82.67%), functions 1,068 of 1,224 (87.25%), statements 3,533 of 4,076 (86.67%).
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-02/` (JUnit file, log, `coverage-summary.json`). The same 808 tests passed in the [CI run of the tag](https://github.com/imSurme/rotala-blg411e/actions/runs/51665363559), which measures no frontend coverage.
