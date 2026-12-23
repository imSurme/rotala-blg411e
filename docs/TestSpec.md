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
| 0.3 | 2026-12-23 | Deniz İnan Doğan (with Gemini) | §2.3, §3.4 | Added | Black-box partitions and cases (UC-06, UC-07, UC-09, UC-10; UC-12 status) and UAT plan |
|  |  | İbrahim Mert Sürme |  |  |  |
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

<!-- İbrahim: same columns as the example above. -->

**Route view in the browser**

<!-- Hikmet: same columns as the example above. -->

**Manual edits, saved routes and place data**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Visits/day (UC-06) | FR-50, FR-52, BR-04 | V1: 1–13 | I1: 0; I2: 14+ | 0/1/2; 12/13/14 |
| Edit target (UC-06) | FR-51–FR-52, Q-69 | V1: movable; active unvisited, day 1–d, ≤48:00 | I1: 1st up/last down; I2: bad/visited place; I3: bad day; I4: >48:00; I5: wrong type | Day 0/1/2, d−1/d/d+1; 2879/2880/2881 |
| Place search (UC-06) | FR-52, Q-71 | V1: q XOR category, limit 1–20, ≥1 match; V2: valid, 0 matches | I1: both/neither; I2: bad category; I3: limit ≤0/>20 | 0/1/2; 19/20/21 |
| Route title (UC-07) | FR-59, FR-61, BR-09 | V1: 1–200 visible, no NUL | I1: missing/blank; I2: >200; I3: NUL/invisible; I4: non-string | 0/1/2; 199/200/201 |
| Access, version, draft (UC-06–UC-07) | FR-15, FR-63–FR-64, BR-07 | V1: owner, version = stored ≥1, draft <7 d/saved | I1: other user; I2: wrong version; I3: version <1/non-int; I4: draft ≥7 d | 7d−1µs/7d/8d; 0/1/2, v−1/v/v+1 |
| Place, report (UC-09) | FR-01–FR-02, FR-06 | V1: Istanbul, valid fields, ≥300 active, complete report | I1: outside Istanbul; I2: bad name/category/URL; I3: incomplete/no report | Name 0/1/2, 199/200/201; active 299/300/301 |
| Verified, Google (UC-10) | FR-03, FR-05, FR-07, NFR-30 | V1: non-Google URL+date; synthetic >0; visit 1–32767; ≤300 m | I1: missing/Google URL; I2: bad synthetic/visit; I3: >300 m | 299/300/301 m; visit 0/1/2, 32766/32767/32768 |

In rows with several inputs, each input has its own disjoint, exhaustive classes; three boundaries per ordered limit.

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

<!-- İbrahim: same columns as the example above. -->

**Route view in the browser**

<!-- Hikmet: same columns as the example above. -->

**Manual edits, saved routes and place data**

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-40 | UC-06 main, A1 | Target V1 | Move up | Order kept, warning | `test_SC03_manual_editing.py::test_SC03_moving_a_visit_up_keeps_the_travelers_order` |
| BB-41 | UC-06 main | Visit V1, I2 | 13th/14th visit | Added; 14th 422 | `test_add_visit_api.py::test_a_13th_visit_is_accepted_and_a_14th_gets_422` |
| BB-42 | UC-06 A1 (Q-69) | Target I4 | >48:00 | 422 | `test_edit_recalculation.py::test_an_edit_that_would_end_a_day_after_48_00_is_refused` |
| BB-43 | UC-06 A2 | Search V2 | Unmatched query | Empty list | `test_place_search_api.py::test_no_match_gives_an_empty_list` |
| BB-44 | UC-06 A3 | Target I1 | 1st up/last down | 422 `cannot_move` | `test_move_visit_api.py::test_the_first_visit_cannot_move_up_and_the_last_cannot_move_down` |
| BB-45 | UC-06 A4 | Visit I1 | Last visit | 422 `last_visit_of_day` | `test_SC03_manual_editing.py::test_SC03_the_api_rejects_removing_the_last_visit_of_a_day` |
| BB-46 | UC-06 E1 | Version I2 | Wrong version | 409 | `test_edit_access.py::test_an_edit_based_on_another_version_gets_409_and_changes_nothing` |
| BB-47 | UC-06 E2 | Target V1 | Routing fails | Stored, estimated | `test_edit_routing.py::test_an_edit_is_stored_once_when_the_routing_service_fails` |
| BB-48 | UC-07 main | Title V1 | 1/200-char title | Saved, v2 | `test_saved_routes_api.py::test_titles_of_1_and_200_characters_after_trimming_are_accepted` |
| BB-49 | UC-07 main | Owner V1 | List & open | Listed, same stops | `test_SC04_saved_routes.py::test_SC04_elena_saves_her_route_and_opens_it_on_her_phone` |
| BB-50 | UC-07 A1 | Title I1–I4 | Bad title | 422 | `test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing` |
| BB-51 | UC-07 A2 | Owner V1 | No routes | Empty lists | `test_saved_routes_api.py::test_a_traveler_without_routes_gets_two_empty_lists` |
| BB-52 | UC-07 A3 | Title V1 | New title | Renamed | `test_saved_routes_api.py::test_renaming_a_saved_route_changes_only_its_title_and_version` |
| BB-53 | UC-07 A4 | Owner V1 | Confirm delete | Deleted | `test_SC04_saved_routes.py::test_SC04_confirming_the_deletion_deletes_a_saved_route` |
| BB-54 | UC-07 A5 | Owner V1 | Edit saved | Auto-stored | `test_edit_recalculation.py::test_each_edit_increases_the_version_by_one_and_moves_updated_at` |
| BB-55 | UC-07 E1 | Version I2 | Wrong version | 409 | `test_saved_routes_api.py::test_a_change_based_on_another_version_gets_409_and_changes_nothing` |
| BB-56 | UC-07 E2 | Owner I1 | Other's route | 404 | `test_saved_routes_api.py::test_a_route_of_another_user_gets_the_same_404_as_an_unknown_one` |
| BB-57 | UC-07 post | Draft V1, I4 | 7d−1µs, 7d | Old purged | `test_draft_cleanup.py::test_drafts_unchanged_for_7_days_are_deleted_and_saved_routes_kept` |
| BB-58 | UC-09 main | Place V1 | Complete load | Missing inactive | `test_SC06_place_data.py::test_SC06_place_missing_from_complete_run_is_deactivated` |
| BB-59 | UC-09 A1 | Place I3 | Incomplete report | Kept active | `test_SC06_place_data.py::test_SC06_place_missing_from_incomplete_run_stays_active` |
| BB-60 | UC-09 A2 | Place I2 | Unknown category | Rejected; kept | `data/test_load_places.py::test_load_places_to_db_skips_deactivation_for_rejected_categories_per_fr06` |
| BB-61 | UC-09 A3 | Place V1 | Repeat load | No duplicates | `test_SC06_place_data.py::test_SC06_loading_same_data_twice_creates_no_duplicates` |
| BB-62 | UC-09 E1 | Place V1 | Stop DB mid-load | Count, `updated_at` unchanged | by hand (`RUN-96`): note count/max `updated_at`, run `load_places.py`, stop DB mid-load, restart, compare |
| BB-63 | UC-10 main | Verify V1 | Google check | None stored | `test_SC06_google_check.py::test_SC06_google_check_lists_differences_without_storing_google_data` |
| BB-64 | UC-10 A1 | Verify V1 | Unpriced museum | Synthetic fees | `test_verified_places.py::test_all_active_museums_have_foreign_and_citizen_fees_per_fr05` |
| BB-65 | UC-10 A2 | Verify V1 | Quota 429 | Lists unchecked | `test_check_google_places.py::test_check_places_stops_cleanly_on_quota_error_and_lists_unchecked` |
| BB-66 | UC-10 A3 | Verify V1 | Closed venues | Inactive | `test_clean_places.py::test_processed_cleaned_places_artifact_complies_with_all_schema_constraints` |
| BB-67 | UC-10 A4 | Verify V1 | No official hours | Honest fallback | `test_verified_places.py::test_verified_entries_and_top100_places_have_honest_hours_and_fees` |
| BB-68 | UC-10 E1 | Verify I1, I2 | Bad/Google URL | `ValueError` | `test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |

Invalid cases vary one input; IT-03, IT-07–IT-09, `MyRoutesPage.test.tsx` and BB-102 test other rules; exact 299/300/301 m, visit 1/2/32766/32767, active 299/300/301, 2879/2880/2881, limit 19, name 1/2/199–201 and title 2/199 points are not tested. **UC-12 (FR-67–FR-68):** out of scope for `v1.0.0` (#225 unmerged). <!-- Deniz: if #225 merges before Code Freeze, replace the UC-12 sentence with BB-69+ covering UC-12 main/A1/A2/A3/E1 (`test_SC10_place_reviews.py`, `test_reviews_api.py`, `test_community_schemas.py`, `placeCommunity.test.tsx`, Q-98). -->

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

<!-- Celil, then İbrahim, then Hikmet: rows in ID order in the one table above, and one sentence each under it. -->

### 3.2 Performance Testing

> **Owner:** Mustafa · **Cap:** 180 words · **Reviewer:** Celil

<!-- Mustafa: PERF-## for NFR-01 to NFR-03 on staging deployed from the tag (issue #237, part 7). -->

### 3.3 Load/Stress Testing

> **Owner:** Mustafa · **Cap:** 120 words · **Reviewer:** Celil

<!-- Mustafa: LOAD-## Locust baseline on Docker Compose: users, duration, pass criterion. -->

### 3.4 User Acceptance Testing

> **Owner:** Deniz · **Cap:** 200 words · **Reviewer:** İbrahim

| ID | Scope and setup | Tasks or items | Pass criterion |
|---|---|---|---|
| UAT-01 | Usability (NFR-17): 5 non-team users (P1–P5) on staging (`v1.0.0`, real data), think-aloud, 24–26 Dec (`RUN-90`–`RUN-94`) | 1) Register/log in; 2) Plan 2-day trip; 3) Lower budget by text; 4) Move visit manually; 5) Save route | All 5 finish all 5 tasks without facilitator help; any prompt fails that step with cause and fix logged |
| UAT-02 | Client acceptance at final demo (Fri 25 Dec, 17:00–20:00, `2026-F-23`), `v1.0.0` (`RUN-95`) | Shipped customer requests: R1 (data, Google check), R3 (museum fees), R15 (TR/EN UI), R16 (cards if enabled), R17 (transit), R18 (dishes), R19 (no past dates); R4 if #225 merges | Explicit jury/TA acceptance per request; any request without a decision stays pending, never accepted |

Notes go in `tests/usability/` (P1–P5, no names or e-mails) with completion, time and help given; without physical phones, NFR-21 phone checks are *Blocked* with emulation noted. Client acceptance (UAT-02) is separate from NFR-17 usability (UAT-01).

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
