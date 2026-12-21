# Software Engineering — Test Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan — 150220115, İbrahim Mert Sürme — 150220052, Celil Aslan — 150210703, Mustafa Çağşak — 150220060, Hikmet Gültekin — 150220321 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-21 |
| **Document version** | 0.1 |

The cover names the course, the project, the group with each member's student ID, the instructors, and the date and version of this document.

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-12-21 | Celil Aslan (with Claude) | All, §1, §2.1, §2.2, §2.4.3 | Added | Skeleton with every template heading; introduction, testing strategy, test subjects and testing tools |

Each row is one revision: its version and date, who made it, which sections changed, whether they were added, removed or updated, and why. AI help is named in brackets.

---

## 1. Introduction

Rotala plans day-by-day trips in Istanbul. An LLM selects, orders and explains places from Rotala's own database; deterministic code checks and repairs the route against opening hours, fees, travel times and the budget. This document plans the tests of the agreed requirements and reports their results.

The build under test is the release `v1.0.0` on `main`, tagged at the Code Freeze on 24 December 2026 (moved from 25 December, the date in the Charter and the Project Plan). Section 4 reports only results observed on that build. A test that was not executed is **Not run**; a test that could not run is **Blocked**, with the reason.

Requirement, business rule, use case and external interface IDs (`FR-`, `NFR-`, `BR-`, `UC-`, `EI-`) come from the Requirements Specification v1.14, component IDs (`CMP-`) from the Design Specification v1.0, and risk IDs (`R-`) from the Project Plan. Tests have their own IDs: `UNIT-##` (unit test modules), `IT-##` (integration areas), `BB-##` (black-box cases), and `SEC-##`, `PERF-##`, `LOAD-##` and `UAT-##` for the additional tests. Each execution is a run, `RUN-##`. An ID keeps its meaning once used; a retest gets a new run ID.

The techniques follow the course slides on software testing (weeks 11 and 12), Schach (8th ed.), Ch. 6, and Pressman and Maxim (9th ed.), Ch. 19–21.

---

## 2. Test Plan

### 2.1 Testing Strategy

**Selected strategy:** incremental **sandwich integration** with test-first unit tests, regression testing of every change in continuous integration (CI), and system tests on the release build.

**Rationale:** Sandwich integration integrates the upper artifacts top-down and the lower ones bottom-up, then tests the interfaces between the two groups (week 11). Rotala's lower group, the backend, was integrated bottom-up: the called modules (CMP-08, CMP-05, CMP-03) before their callers (CMP-04, CMP-06) and the API, with test code as the driver through FastAPI's `TestClient`. The upper group, the web app (CMP-01), was integrated top-down against stubs: Vitest replaces `fetch`, and some end-to-end tests use fixed API answers. Two contract tests keep the frontend's API types equal to the backend's OpenAPI description (risk R-05). The interface between the groups is tested by an end-to-end test against the real API and by the Compose smoke test. Unit tests are written before the code (AGENTS.md), not after it as in the slides' test-last approach.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | Functions and classes of CMP-01 to CMP-08, the API entry point and shared support | pytest with hand-written fakes installed by `monkeypatch`; Vitest with jsdom, Testing Library and a stubbed `fetch` | The module and its tests are in a pull request | All unit tests pass in CI |
| Integration | API endpoints, SQL queries, schema rules, migrations and the data loader (IT-01 to IT-12) | PostgreSQL 17 with PostGIS 3.6; a scripted LLM and a fake routing client; Google and transit calls blocked | Migrations apply to an empty database | All integration tests pass in CI on the same commit; a skipped test is reported with its reason |
| System | Main flow in a browser; the composed system; the deployed system | Playwright in Chromium at 360 × 800, 1366 × 768 and 1920 × 1080 on the Vite frontend: against the Compose API, partly with fixed API answers, and once against an API with a scripted LLM and no routing or transit service; the Compose smoke test; staging on Render and Neon with the real LLM and routing service | `v1.0.0` tagged; staging deployed from the tag and warmed up. A test run earlier records its commit and is repeated on `v1.0.0` if the code it covers changed | End-to-end tests pass with no serious or critical axe violation; the manual checks of NFR-20 and NFR-21 and the criteria of §3 are met |

CI runs on every pull request, every push to `main` and on demand, in four parallel jobs. The backend job runs lint and format checks, migrations on an empty database, and pytest over the unit, integration and Gherkin scenario tests, including the simulated LLM and routing failures of NFR-04. Its coverage gate requires 80% combined statement and branch coverage of `backend/app` and `data/scripts`; §4.1 reports branch and line coverage separately, as NFR-22 names line coverage. The other jobs run the frontend checks and unit tests, the gitleaks secret scan and the Compose smoke test. `main` accepts a merge only when all four jobs pass and a teammate approves (NFR-22), so every change is regression-tested. Tests that CI skips, such as the PDF export tests that need Microsoft Edge, are reported in §4 with the reason. The end-to-end tests, the manual security checks, and the performance, load and usability tests run outside CI, on `v1.0.0`.

Test data is reset as follows. Each pytest session creates, migrates and finally drops its own `*_test` database. Tests using the `db_session` fixture, including the scenario tests' places, run in an outer transaction that is rolled back; their own commits only release savepoints. Tests that must commit delete their rows, and the migration tests restore the schema. End-to-end tests that log in register an account and delete it at the end (FR-17); the real-API test recreates its own database. The performance run raises the daily limits of FR-29 where it needs more and restores them afterwards.

A defect becomes a GitHub issue. Its fix adds a test that fails before the fix; CI reruns the automated suite, and the affected out-of-CI tests run again. §4 records each retest under a new run ID.

### 2.2 Test Subjects

The test subjects are the eight components of the Design Specification and the code they share. The table names, for each, the code under test, the test levels and the requirements it implements.

| ID | Component | Code under test | Tests | Main requirements |
|---|---|---|---|---|
| CMP-01 | Web app | `frontend/src/` | Unit (Vitest); end-to-end | FR-13, FR-18–FR-21, FR-44, FR-48, FR-54–FR-58, FR-69 (display), NFR-16, NFR-18–NFR-21, NFR-31 |
| CMP-02 | Accounts and administration | `auth/`, `admin/` | Unit; IT-01, IT-02 | FR-08–FR-12, FR-14–FR-17, FR-65, FR-66, NFR-07–NFR-11 |
| CMP-03 | Candidate selection and place search | `candidates/`, `places/`, `geo/` | Unit; IT-03 | FR-22, FR-23, FR-52 |
| CMP-04 | Route generation and text edits | `generation/`, `llm/`, `text_edits/` | Unit; IT-04, IT-05 | FR-18, FR-19, FR-24–FR-29, FR-45–FR-49, NFR-14, NFR-15 |
| CMP-05 | Route engine | `route_engine/` | Unit; IT-06 | FR-30–FR-43, FR-69 (timeline), FR-70, NFR-28 |
| CMP-06 | Saved routes and manual edits | `saved_routes/`, `manual_edits/`, `meals/`, `transit/` | Unit; IT-07, IT-08 | FR-37 (dishes), FR-43 (after manual edits), FR-50–FR-53, FR-55, FR-59–FR-64, FR-69 (suggestions) |
| CMP-07 | Place data pipeline | `data/scripts/` | Unit; IT-09 | FR-01–FR-07, NFR-30 |
| CMP-08 | Data model | `models/`, `db/`, `backend/migrations/` | Unit; IT-09, IT-10 | Storage rules of FR-01, FR-63 (route version) and BR-09; NFR-27 |
| – | API entry point and shared support | `main.py`, `api/`, `core/`, `schemas/errors.py`, `schemas/dates.py` | Unit; IT-11 | FR-63 (stale version rejected), NFR-04, NFR-10, NFR-23, NFR-32 |
| – | Test tooling | `scripts/` | Unit; IT-12 | None; produces evidence for §4 |

Paths without a folder prefix are under `backend/app/`. A requirement that several components share is listed under each, with its part in brackets. The test tooling is not part of the product, but its scripts measure performance and check traceability for §4, so they have unit tests of their own.

| ID | Area | Test files | Component |
|---|---|---|---|
| IT-01 | Registration, login, tokens, throttling, ownership, admin role, account deletion | `auth/` (10) | CMP-02 |
| IT-02 | Administrator place and usage endpoints | `test_admin_places_api.py`, `test_llm_usage_api.py` | CMP-02 |
| IT-03 | Candidate selection and place search | `test_candidates.py`, `places/` | CMP-03 |
| IT-04 | Trip request, generation, LLM call log | `generation/` (3), `test_trip_request_api.py`, `test_llm_call_log.py` | CMP-04 |
| IT-05 | Text edits | `text_edits/` (3) | CMP-04 |
| IT-06 | Hours, fees, travel times and admission prices with SQL | `route_engine/` (5), `test_admission_pricing_api.py`, `test_car_ride_minutes.py`, `test_configured_straight_line.py` | CMP-05 |
| IT-07 | Manual edits | `manual_edits/` (10) | CMP-06 |
| IT-08 | Drafts, saved routes, visit details, transit | `saved_routes/` (7) | CMP-06 |
| IT-09 | Loading places and category defaults | `test_load_places.py`, `test_category_defaults.py` | CMP-07, CMP-08 |
| IT-10 | Schema rules, example queries, migrations | `test_schema_*.py` (3), `test_migrations.py` | CMP-08 |
| IT-11 | Database health check; Compose configuration | `test_health_db.py`, `../compose/` | Shared support |
| IT-12 | PDF export of the documents | `../scripts/test_export_pdf_cli.py` | Test tooling |

The integration tests are grouped into these twelve areas. Paths are relative to `tests/integration/backend/`; a number in brackets counts the test files of a folder, and a folder without one has one file. Each area is one test ID; §4 reports it as passed only when all its tests pass.

The Gherkin scenario tests (`tests/acceptance/`) and the end-to-end tests (`tests/e2e/`) implement the black-box cases of §2.3, which names the interface each case uses. External services are not test subjects: the LLM providers, the routing service, Google, the transit source, Overpass, Wikidata, the weather service (EI-10, CR-16) and the map tiles. The test setup removes the LLM keys and blocks Google and transit calls, and tests of code that calls a service use a fake of it. The end-to-end run with a scripted LLM leaves out routing and transit, the map tiles load live in the browser tests, and only the performance run on staging uses the real LLM and routing service.

<!-- Phase 2: traceability matrix (UC → FR → test IDs → CMP) and the list of requirements without a test. -->

### 2.3 Black Box Testing

#### 2.3.1 Equivalence Partitioning

<!-- Phase 2: valid and invalid classes and three-point boundary values (week 12) per input. -->

#### 2.3.2 Black Box Test Cases

<!-- Phase 2: BB-## cases mapped to the flows of Requirements Specification §3.4. -->

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

<!-- Phase 2: packages and modules of v1.0.0 mapped to CMP-01 to CMP-08; logic that needs verification. -->

#### 2.4.2 Unit Tests and Required Mocks

<!-- Phase 2: one UNIT-## per test module, generated index, test doubles; lookup_fee flow graph, V(G) and basis paths. -->

#### 2.4.3 Testing Tools

The table lists the tools used to run the tests and the versions locked in `uv.lock`, `frontend/package-lock.json` and the CI workflow.

| Tool | Version | Used for |
|---|---|---|
| pytest | 9.2.0 | Unit, integration and scenario tests of the backend and the pipeline |
| coverage.py with pytest-cov | 7.17.0 / 7.1.0 | Statement and branch coverage, CI gate at 80% |
| Starlette `TestClient` (FastAPI) on `httpx2` | 2.16.0 | Driver for API tests without a server |
| PostgreSQL with PostGIS | 17 / 3.6 | Database of integration tests (`postgis/postgis:17-3.6`) |
| Vitest, jsdom, `@testing-library/react` | 5.1.0 / 26.1.0 / 16.3.0 | Unit tests of the web app |
| Playwright, `@axe-core/playwright` | 1.65.1 / 4.14.0 | End-to-end tests and accessibility checks |
| Ruff, with the bandit (`S`) rules | 0.17.3 | Lint and static security checks |
| gitleaks | 8.30.1 | Secret scan of every pull request (NFR-13) |
| Docker Compose, GitHub Actions | – | Local system and CI |
| `scripts/measure_performance.py`, `check_traceability.py`, `warm_up.py`, `smoke_staging.py` | – | Performance measurement, scenario traceability, warm-up and staging smoke test |

pytest and Vitest run the tests, coverage.py measures them, Playwright with axe drives the browser, and Ruff and gitleaks check the code without running it. The test doubles are mostly hand-written classes, such as a scripted LLM, a fake routing client and a fake clock, installed with pytest's `monkeypatch`; §2.4.2 lists them. Planned for §3 and §4 and not used yet: Locust (load test), `@vitest/coverage-v8` (frontend coverage), and `pip-audit` and `npm audit` (dependency audit). Their versions are recorded with the runs.

---

## 3. Additional Tests (Plan)

### 3.1 Security Testing

<!-- Phase 2: SEC-## cases, tools, setup and pass criteria. -->

### 3.2 Performance Testing

<!-- Phase 2: PERF-01 to PERF-04 (NFR-01 to NFR-03). -->

### 3.3 Load/Stress Testing

<!-- Phase 2: LOAD-## Locust baseline on Docker Compose. -->

### 3.4 User Acceptance Testing

<!-- Phase 2: UAT-## usability test with five users (NFR-17), jury demo, customer requests. -->

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

<!-- Phase 3: build, environment, testers, summary table. -->

#### Option 1 — Code Coverage Using a Test Tool

<!-- Phase 3: branch coverage from coverage.xml on v1.0.0; frontend row from @vitest/coverage-v8. -->

### 4.2 Test Execution Results

<!-- Phase 3: RUN-## rows, failures, blockers and retests. -->

### 4.3 Additional Test Results

<!-- Phase 3 and 4: results of §3; interpretation and next steps. -->
