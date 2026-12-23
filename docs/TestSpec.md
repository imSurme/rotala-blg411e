# Software Engineering — Test Specification

## Cover Page

> **Owner:** Celil · **Cap:** 350 words with the Change Log · **Reviewer:** Mustafa

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan — 150220115, İbrahim Mert Sürme — 150220052, Celil Aslan — 150210703, Mustafa Çağşak — 150220060, Hikmet Gültekin — 150220321 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-21 |
| **Document version** | 0.2 |

The cover names the course, the project, the group with each member's student ID, the instructors, and the date and version of this document.

---

## Change Log

> **Owner:** everyone fills their own row and adds one for each later version · **Cap:** shared with the cover

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-12-21 | Celil Aslan (with Claude) | All, §1, §2.1, §2.2, §2.4.3 | Added | Skeleton with every template heading; introduction, testing strategy, test subjects and testing tools |
| 0.2 | 2026-12-21 | Celil Aslan (with Claude) | All | Updated | Owner, word cap and reviewer under each heading; worked example in §2.3; empty tables of §2.4.1, §4.1, §4.2 and §4.3; §1, §2.1, §2.2 and §2.4.3 aligned with issue #237 |
|  |  | Deniz İnan Doğan |  |  |  |
| 0.3 | 2026-12-22 | İbrahim Mert Sürme (with Claude) | §2.3, §3.1 | Added | Black-box partitions and cases of UC-03, UC-05 and UC-13, scope of UC-14; security tests of the LLM input and output (SEC-10 to SEC-14) |
|  |  | Mustafa Çağşak |  |  |  |
|  |  | Hikmet Gültekin |  |  |  |

Each row is one revision: its version and date, who made it, which sections changed, whether they were added, removed or updated, and why. AI help is named in brackets.

---

## 1. Introduction

> **Owner:** Celil · **Cap:** 220 words · **Reviewer:** Mustafa

Rotala plans day-by-day trips in Istanbul. An LLM selects, orders and explains places from Rotala's own database; deterministic code checks and repairs the route against opening hours, fees, travel times and the budget. This document plans the tests of the agreed requirements and reports their results.

The build under test is the release `v1.0.0` on `main`, tagged at the Code Freeze on 24 December 2026 (moved from 25 December, the date in the Charter and the Project Plan). Section 4 reports only results observed on that build. A test that was not executed is **Not run**; a test that could not run is **Blocked**, with the reason.

Requirement, business rule, use case and external interface IDs (`FR-`, `NFR-`, `BR-`, `UC-`, `EI-`) come from the Requirements Specification v1.14 <!-- Celil: v1.13 if #230 is not in v1.0.0 -->, component IDs (`CMP-`) from the Design Specification v1.0, and risk IDs (`R-`) from the Project Plan. Tests have their own IDs: `UNIT-##` (unit test modules), `IT-##` (integration areas), `BB-##` (black-box cases), and `SEC-##`, `PERF-##`, `LOAD-##` and `UAT-##` for the additional tests. Each execution is a run, `RUN-##`. An ID keeps its meaning once used; a retest gets a new run ID.

The techniques follow the course slides on software testing (weeks 11 and 12), Schach (8th ed.), Ch. 6, and Pressman and Maxim (9th ed.), Ch. 19–21.

---

## 2. Test Plan

### 2.1 Testing Strategy

> **Owner:** Celil · **Cap:** 560 words · **Reviewer:** Mustafa

**Selected strategy:** incremental **sandwich integration** with test-first unit tests, regression testing of every change in continuous integration (CI), and system tests on the release build.

**Rationale:** Sandwich integration integrates the upper artifacts top-down and the lower ones bottom-up, then tests the interfaces between the two groups (week 11). Rotala's lower group, the backend, was integrated bottom-up: the called modules (CMP-08, CMP-05, CMP-03) before their callers (CMP-04, CMP-06) and the API, with test code as the driver through FastAPI's `TestClient`. The upper group, the web app (CMP-01), was integrated top-down against stubs: Vitest replaces `fetch`, and some end-to-end tests use fixed API answers. Two contract tests keep the frontend's API types equal to the backend's OpenAPI description (risk R-05). The interface between the groups is tested by an end-to-end test against the real API and by the Compose smoke test. Unit tests are written before the code (AGENTS.md), not after it as in the slides' test-last approach.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | Functions and classes of CMP-01 to CMP-08, the API entry point and shared support | pytest with hand-written fakes installed by `monkeypatch`; Vitest with jsdom, Testing Library and a stubbed `fetch` | The module and its tests are in a pull request | All unit tests pass in CI |
| Integration | API endpoints, SQL queries, schema rules, migrations and the data loader (IT-01 to IT-12) | PostgreSQL 17 with PostGIS 3.6; a scripted LLM and a fake routing client; Google and transit calls blocked | Migrations apply to an empty database | All integration tests pass in CI on the same commit; a skipped test is reported with its reason |
| System | Main flow in a browser; the composed system; the deployed system | Playwright in Chromium at 360 × 800, 1366 × 768 and 1920 × 1080 on the Vite frontend: against the Compose API, partly with fixed API answers, and once against an API with a scripted LLM and no routing or transit service; the Compose smoke test; staging on Render and Neon with the real LLM and routing service | `v1.0.0` tagged; staging deployed from the tag and warmed up. Runs before the tag are rehearsals: §4 reports only runs on `v1.0.0` | End-to-end tests pass with no serious or critical axe violation; the manual checks of NFR-20 and NFR-21 and the criteria of §3 are met |

CI runs on every pull request, every push to `main` and on demand, in four parallel jobs. The backend job runs lint and format checks, migrations on an empty database, and pytest over the unit, integration and Gherkin scenario tests, including the simulated LLM and routing failures of NFR-04. Its coverage gate requires 80% combined statement and branch coverage of `backend/app` and `data/scripts`; §4.1 reports branch and line coverage separately, as NFR-22 names line coverage. The other jobs run the frontend checks and unit tests, the gitleaks secret scan and the Compose smoke test. `main` accepts a merge only when all four jobs pass and a teammate approves (NFR-22), so every change is regression-tested. Tests that CI skips, such as the PDF export tests that need Microsoft Edge, are reported in §4 with the reason. The end-to-end tests, the manual security checks, and the performance, load and usability tests run outside CI, on `v1.0.0`.

Test data is reset as follows. Each pytest session creates, migrates and finally drops its own `*_test` database. Tests using the `db_session` fixture, including the scenario tests' places, run in an outer transaction that is rolled back; their own commits only release savepoints. Tests that must commit delete their rows, and the migration tests restore the schema. End-to-end tests that log in register an account and delete it at the end (FR-17); the real-API test recreates its own database. The performance run raises the daily limits of FR-29 where it needs more and restores them afterwards.

A defect becomes a GitHub issue. Its fix adds a test that fails before the fix; CI reruns the automated suite, and the affected out-of-CI tests run again. §4 records each retest under a new run ID.

### 2.2 Test Subjects

> **Owner:** Celil · **Cap:** 680 words · **Reviewer:** Mustafa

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

The Gherkin scenario tests (`tests/acceptance/`) and the end-to-end tests (`tests/e2e/`) implement the black-box cases of §2.3, which names the interface each case uses. External services are not test subjects: the LLM providers, the routing service, Google, the transit source, Overpass, Wikidata, the weather service (EI-10, CR-16) <!-- Celil: only if #230 is in v1.0.0; then add `weather/` to CMP-04 --> and the map tiles. The test setup removes the LLM keys and blocks Google and transit calls, and tests of code that calls a service use a fake of it. The end-to-end run with a scripted LLM leaves out routing and transit, the map tiles load live in the browser tests, and only the performance run on staging uses the real LLM and routing service.

<!-- Celil: traceability matrix (use case → requirements → test IDs → components) and the gaps; source `docs/test/requirement-matrix.md`. -->

### 2.3 Black Box Testing

> **Owners:** one block per owner in each subsection; the cap counts both subsections. Celil: UC-01, UC-02, UC-11; BB-80 to BB-99, 350 words, reviewer Mustafa · İbrahim: UC-03, UC-05, UC-13, UC-14; BB-01 to BB-39, 650 words, reviewer Deniz · Hikmet: UC-04, NFR-19 to NFR-21; BB-70 to BB-79, 250 words, reviewer Celil · Deniz: UC-06, UC-07, UC-09, UC-10, UC-12; BB-40 to BB-69, 600 words, reviewer İbrahim · Mustafa: UC-08; BB-100 to BB-109, 200 words, reviewer Celil. Copy the format of the worked example in the first block; measured: a partition row is about 30 words, a case row about 16.

#### 2.3.1 Equivalence Partitioning

<!-- Rules: issue #237, part 7. -->

**Accounts and administration**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Password at registration (UC-01, step 3) | NFR-08, NFR-09, FR-10 | V1: 8–128 characters, not a common password | I1: missing; I2: fewer than 8 characters; I3: more than 128 characters; I4: a common password of 8–128 characters; I5: not a string | 7, 8, 9 and 127, 128, 129 characters |

The classes do not overlap, and every value is in one of them: a string is in V1, I2, I3 or I4 by its length and the list of common passwords; I1 and I5 cover a missing value and a value of another type.

<!-- Celil: the other inputs of UC-01, UC-02 and UC-11 (e-mail, failed logins, token age, role). -->

**Trip planning, text edits, transit and museum card**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Start date | FR-19 | V1: from today (Istanbul) | I1: missing; I2: wrong type; I3: wrong format; I4: past | Yesterday, today, tomorrow |
| Days | FR-19 | V1: 1–7 | I1: missing; I2: wrong type; I3: under 1; I4: over 7 | 0/1/2; 6/7/8 |
| Budget | FR-19 | V1: above 0 TL | I1: missing; I2: not an amount; I3: 0 or less | −0.01/0/0.01 |
| Interests | FR-19 | V1: 1–8 | I1: none; I2: anything else | 0/1/2; 7/8 |
| Budget level, pace | FR-18 | V1: listed | I1: missing; I2: anything else | – |
| Visitor type, transport | FR-18, FR-69 | V1: listed; V2: missing | I1: anything else | – |
| Accommodation | FR-19 | V1: in Istanbul; V2: none | I1: elsewhere; I2: not a point | – |
| Matching places | FR-22 | V1: days–60, all used; V2: over 60 | I1: fewer than days | 2/3/4 (3 days); 59/60/61 |
| LLM answer | FR-25 | V1: right format, candidates once, 1–13 daily | I1: wrong format; I2: unknown place; I3: repeated place; I4: visit count | 0/1/2; 12/13/14 |
| Used today | FR-29 | V1: under 5 plans, 50 edits | I1: limit reached | 3/4/5; 48/49/50 |
| Edit request | FR-45, FR-46 | V1: supported change; V2: needing confirmation; V3: question | I1: unclear; I2: unsupported; I3: unknown place | – |
| Walking limit | BR-13 | V1: 0–20 minutes | I1: under 0; I2: over 20 | −1/0/1; 19/20/21 |
| Route version | FR-63 | V1: stored | I1: another | – |
| Transit answer | FR-69 | V1: a ride | I1: no connection; I2: walking as fast; I3: limit; I4: none | – |

The classes are disjoint. FR-19 caps neither date nor budget; storage and calendar do. <!-- İbrahim: only with #230 (CR-16): the transport input, edit requests V2 and V3, and the 50 edits a day (`main`: 20, so 18/19/20). -->

**Route view in the browser**

<!-- Hikmet: same columns as the example above. -->

**Manual edits, saved routes and place data**

<!-- Deniz: same columns as the example above. -->

**Validation and repair**

<!-- Mustafa: same columns as the example above. -->

#### 2.3.2 Black Box Test Cases

<!-- Rules: issue #237, part 7. -->

**Accounts and administration**

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-80 | UC-01 A2 | Password I2; e-mail V1 | `elena@example.com`, a password of 7 characters | 422 naming the field `password`; no account is created; the password is not repeated in the answer | `tests/integration/backend/auth/test_register.py::test_register_password_of_7_or_129_characters_is_rejected[7]` |

BB-80 changes only the password; the e-mail stays valid, so the rejection can only come from the length rule. The test column names the test as `file::function`, which `scripts/build_test_results.py` looks up in the runs on the tag; a case without one is run by hand and has its own run file.

<!-- Celil: the other cases of UC-01, UC-02 and UC-11. -->

**Trip planning, text edits, transit and museum card**

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-01 | UC-03 main | All V1 | 3-day trip | Draft of candidates, explained | `test_SC01_route_generation.py::test_SC01_elena_gets_a_3_day_route_made_only_of_database_places` |
| BB-02 | UC-03 A1 | Date I4, days I3–I4, budget I3, interests I1, accommodation I1 | Each alone | 422 on the field; form kept | `test_SC05_trip_request.py::test_SC05_an_invalid_trip_request_is_rejected_with_a_message_for_the_field`, `TripForm.test.tsx::TripForm > keeps the entered values and names the invalid field after a rejection (FR-20, SC-05)` |
| BB-03 | UC-03 A2 | Places V1, V2 | 14; 70 | 14; 60 used | `unit/backend/test_candidates.py::test_ranking_fewer_than_30_qualifying_uses_all_of_them`, `integration/backend/test_candidates.py::test_select_candidates_ranks_citywide_and_caps_at_60_suitable_places` |
| BB-04 | UC-03 A3 | Places I1 | 2; 3 days | 422, advice | `test_SC01_route_generation.py::test_SC01_fewer_matching_places_than_trip_days_give_no_route` |
| BB-05 | UC-03 A4 | Answer I4 | 14-visit day | Asked again | `test_SC01_route_generation.py::test_SC01_an_llm_day_with_more_than_13_visits_is_not_accepted` |
| BB-06 | UC-03 A5 | – | Model rate-limited | Fallback's route | `test_SC08_route_generation.py::test_SC08_the_fallback_provider_is_used_when_the_main_provider_is_rate_limited` |
| BB-07 | UC-03 A6 | Answer I2 | Three times | Own order, notice | `test_SC08_route_generation.py::test_SC08_invalid_llm_answers_are_retried_and_then_replaced_by_rotalas_own_ordering` |
| BB-08 | UC-03 A7 | Used V1, I1 | 3/4/5 plans | 429 at 5 | `test_generation_api.py::test_the_5th_generation_of_a_day_is_the_last` |
| BB-09 | UC-03 E1 | – | Database fails | 503; no draft | `test_generation_api.py::test_a_database_error_after_the_draft_is_flushed_stores_and_deletes_nothing` |
| BB-10 | UC-05 main | Request V1 | 2,600 TL without Galata Tower; a move | Applied | `test_SC02_natural_language_editing.py::test_SC02_caner_lowers_the_budget_and_removes_a_place_in_one_sentence`, `test_SC02_natural_language_editing.py::test_SC02_caner_moves_a_place_to_another_day` |
| BB-11 | UC-05 main | Request V2 | Start at 14:00 | Confirmed first | `test_SC02_natural_language_editing.py::test_SC02_a_change_that_meets_a_closed_place_is_applied_only_when_caner_confirms_it` |
| BB-12 | UC-05 main | Request V3 | Galata Tower's hours | Stored hours | `test_SC02_natural_language_editing.py::test_SC02_a_question_is_answered_with_the_opening_hours_of_the_database` |
| BB-13 | UC-05 main | Walking V1, I2 | 19/20/21 | 21 ignored | `test_llm_edit_parser.py::test_walking_limit_of_20_minutes_is_the_highest_kept` |
| BB-14 | UC-05 main | Used V1, I1 | 48/49/50 edits | 429 at 50 | `test_text_edit_api.py::test_the_50th_text_edit_of_a_day_is_the_last` |
| BB-15 | UC-05 A1 | Request I1 | “make it cheaper” | Question | `test_SC02_natural_language_editing.py::test_SC02_an_unclear_request_gets_a_clarification_question` |
| BB-16 | UC-05 A2 | Request I2 | Hotel booking | Changes listed | `test_llm_edit_parser.py::test_unsupported_and_manipulative_requests_list_the_supported_changes` |
| BB-17 | UC-05 A3 | Request I3 | Eiffel Tower | Rejected | `test_llm_edit_parser.py::test_place_not_in_the_database_is_rejected` |
| BB-18 | UC-05 A4 | Days I3–I4 | 0; 8 | Rejected | `test_llm_edit_parser.py::test_days_outside_1_to_7_change_nothing` |
| BB-19 | UC-05 A5 | Budget V1 | 1,000 | Applied; warning | `test_text_edit_api.py::test_a_budget_below_the_estimates_is_applied_with_a_warning` |
| BB-20 | UC-05 A6 | Request V1 | In Turkish | Applied | `test_SC02_natural_language_editing.py::test_SC02_an_edit_request_in_turkish_is_understood` |
| BB-21 | UC-05 A7 | Version V1 | Undo | Earlier plan | `test_SC02_natural_language_editing.py::test_SC02_caner_undoes_the_last_assistant_edit` |
| BB-22 | UC-05 E1 | Version I1 | Any edit | 409 | `test_text_edit_api.py::test_another_version_gets_409_without_an_llm_call_or_a_count` |
| BB-23 | UC-05 E2 | – | Models fail | 503 | `test_text_edit_api.py::test_no_provider_gives_503_and_changes_nothing` |
| BB-24 | UC-13 main | Transit V1 | Tram T1 | Line, stops | `test_SC11_public_transport.py::test_SC11_a_leg_gets_a_public_transport_suggestion_where_one_exists` |
| BB-25 | UC-13 A1 | Transit I1–I4 | Each alone | Reason shown | `test_SC11_public_transport.py::test_SC11_a_leg_without_a_suggestion_says_why` |
| BB-26 | UC-13 A2 | Transit V1 | Asked twice | One request | `test_SC11_public_transport.py::test_SC11_a_leg_asked_for_a_short_time_before_comes_from_the_cache` |
| BB-27 | UC-13 E1 | – | Source fails | One message | `test_SC11_public_transport.py::test_SC11_public_transport_information_is_not_available` |

Rejected edits and transit answers change no route. UC-03 E2 is UC-02 A3 (BB-91). Unit tests cover most other classes and points, not 59/60/61 places. **UC-14 (FR-70):** out of scope; museum cards are off in `v1.0.0`. <!-- İbrahim: these tests are on #230 (`6de499e`), not yet on `main`: BB-08, BB-13, BB-14, BB-19 and the CR-16 cases BB-10 (the move), BB-11, BB-12 and BB-21. If #230 is not in `v1.0.0`, delete the CR-16 cases and name the tests of `main`: BB-08 `test_generation_api.py::test_at_the_limit_the_answer_is_429_until_midnight_in_istanbul`, BB-13 `test_llm_edit_parser.py::test_walking_limit_above_20_minutes_is_ignored_and_said`, BB-14 `test_text_edit_api.py::test_the_daily_limit_of_text_edits_gives_429_with_retry_after` (20 edits), BB-19 `test_repair.py::test_a_budget_below_the_estimates_keeps_the_visits_and_warns`. If the cards are on at the Code Freeze, replace the UC-14 sentence with cases from BB-28. -->

**Route view in the browser**

<!-- Hikmet: same columns as the example above. -->

**Manual edits, saved routes and place data**

<!-- Deniz: same columns as the example above. -->

**Validation and repair**

<!-- Mustafa: same columns as the example above. -->

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

> **Owner:** Celil · **Cap:** 250 words · **Reviewer:** Mustafa

| Component | Packages and modules | Classes | Functions | Logic that needs verification |
|---|---|---:|---:|---|

<!-- Celil: packages, modules, classes and functions mapped to CMP-01 to CMP-08; the logic that needs the closest verification. -->

#### 2.4.2 Unit Tests and Required Mocks

> **Owner:** Mustafa · **Cap:** 1,000 words · **Reviewer:** Celil

<!-- Mustafa (issue #237, part 7): one row per UNIT-## grouped by component, with its code under test (`docs/test/unit-index.md`); test doubles and why; `lookup_fee` flow graph (PNG and source in `docs/images/test/`), V(G) three ways, basis paths with their tests. -->

#### 2.4.3 Testing Tools

> **Owner:** Celil · **Cap:** 230 words · **Reviewer:** Mustafa

The table lists the tools used to run the tests and the versions locked in `uv.lock`, `frontend/package-lock.json` and the CI workflow.

| Tool | Version | Used for |
|---|---|---|
| pytest | 9.2.0 | Unit, integration and scenario tests of the backend and the pipeline |
| coverage.py with pytest-cov | 7.17.0 / 7.1.0 | Statement and branch coverage, CI gate at 80% |
| Starlette `TestClient` (FastAPI) on `httpx2` | `httpx2` 2.16.0 | Driver for API tests without a server |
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

> **Owners:** Celil: accounts, access and supply chain, SEC-01 to SEC-09, 200 words, reviewer Mustafa · İbrahim: LLM input and output, SEC-10 to SEC-14, 120 words, reviewer Deniz · Hikmet: web app, SEC-15 to SEC-19, 100 words, reviewer Celil

| ID | Threat | Requirement | Test or tool | Pass criterion |
|---|---|---|---|---|
| SEC-10 | Instructions hidden in an edit request | NFR-14 | `test_SC02_natural_language_editing.py::test_SC02_an_unsupported_or_manipulative_request_changes_nothing`; same sentence on staging | Rejected; route unchanged |
| SEC-11 | Instructions in a place description | NFR-14 | `test_llm_prompts.py::test_place_text_appears_only_inside_the_json_data`, `test_llm_prompts.py::test_quotes_in_place_text_cannot_break_out_of_the_json` | Stays JSON data |
| SEC-12 | Invented places | NFR-14 | `test_llm_route_generation.py::test_check_names_every_place_that_is_not_a_candidate`, `test_llm_edit_parser.py::test_place_id_outside_the_route_is_asked_again_with_the_error` | Answer refused |
| SEC-13 | Contact data sent to an LLM | NFR-15 | `test_llm_edit_parser.py::test_email_never_reaches_a_provider_with_the_rate_limited_main_model`, `test_llm_edit_parser.py::test_phone_numbers_are_masked_in_every_field_of_a_clarification` | Masked in every call |
| SEC-14 | Accommodation or account sent to an LLM | NFR-15 | `test_generation_api.py::test_only_candidates_are_sent_and_the_accommodation_never_is`, `test_smart_assistant_safeguards.py::test_no_leg_from_the_accommodation_reaches_the_llm` | Absent from every prompt |

SEC-10 to SEC-14 run with pytest and a scripted LLM; the staging part of SEC-10 asks the real models and has its own run file. <!-- İbrahim: the second test of SEC-14 is on #230, not yet on `main`. If #230 is not in `v1.0.0`, name `test_text_edit_api.py::test_only_the_day_count_and_the_routes_places_reach_the_parser` instead. -->

<!-- Celil, then Hikmet: rows in ID order in the one table above, and one sentence each under it. -->

### 3.2 Performance Testing

> **Owner:** Mustafa · **Cap:** 180 words · **Reviewer:** Celil

<!-- Mustafa: PERF-## for NFR-01 to NFR-03 on staging deployed from the tag (issue #237, part 7). -->

### 3.3 Load/Stress Testing

> **Owner:** Mustafa · **Cap:** 120 words · **Reviewer:** Celil

<!-- Mustafa: LOAD-## Locust baseline on Docker Compose: users, duration, pass criterion. -->

### 3.4 User Acceptance Testing

> **Owner:** Deniz · **Cap:** 200 words · **Reviewer:** İbrahim

<!-- Deniz: UAT-## usability test with five users (NFR-17); client acceptance of the customer requests apart from it. -->

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

> **Owner:** Celil · **Cap:** 300 words · **Reviewer:** Mustafa

**Build:** 
**Test environment:** 
**Execution period and tester(s):** 

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration |  |  |  |  |  |  |
| Black box |  |  |  |  |  |  |
| Unit |  |  |  |  |  |  |
| Additional tests |  |  |  |  |  |  |
| **Total** |  |  |  |  |  |  |

<!-- Celil, after the tag: from `docs/test/results.md`; each test ID once, with its latest result on v1.0.0. -->

#### Option 1 — Code Coverage Using a Test Tool

**Tool, version, and command:** 
**Metric and scope:** 

**Code coverage (%) = covered items ÷ total measurable items × 100**

| Scope | Metric | Covered | Total | Coverage |
|---|---|---:|---:|---:|
| `backend/app`, `data/scripts` | Branches |  |  |  |
| `frontend/src` (own row, not added) | Lines |  |  |  |

<!-- Celil, after the tag: branch coverage of backend/app and data/scripts from coverage.xml; NFR-22's line coverage in one sentence; the frontend in its own row; N/A with the reason if a total is zero. -->

### 4.2 Test Execution Results

> **Owner:** Hikmet · **Cap:** 450 words · **Reviewer:** Celil (backup: İbrahim)

| Run ID | Test ID | Expected result | Actual result | Status | Evidence / defect ID |
|---|---|---|---|---|---|

**Failures, blockers, and retests:**

| Defect / issue ID | Affected test ID(s) | Observed problem and impact | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|

<!-- Hikmet, after the tag: every run with the test IDs it covers, from `docs/test/runs/`; one row for each failed, blocked or not-run test (issue #237, part 5). -->

### 4.3 Additional Test Results

> **Owner:** Deniz · **Cap:** 300 words · **Reviewer:** İbrahim

| Test ID | Run ID | Measured | Criterion (§3) | Status |
|---|---|---|---|---|

<!-- Deniz, after the tag: each test of §3 with its run ID, the measured value and its criterion; the runs' owners give the numbers. -->

**Interpretation and next steps:**

<!-- Deniz -->
