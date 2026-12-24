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
| **Submission date** | 2026-12-25 (draft) |
| **Document version** | 0.10 |

The cover identifies the course, the project, the group and this version of the document.

---

## Change Log

> **Owner:** everyone fills their own row and adds one for each later version · **Cap:** shared with the cover

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-12-21 | Celil Aslan (with Claude) | All, §1, §2.1, §2.2, §2.4.3 | Added | Skeleton and first text |
| 0.2 | 2026-12-21 | Celil Aslan (with Claude) | All | Updated | Word caps, worked example, alignment with #237 |
| 0.3 | 2026-12-22 | Celil Aslan (with Claude) | §2.1, §2.2, §2.3, §2.4.1, §3.1 | Added, updated | Traceability matrix, code structure, account cases and security tests |
| 0.4 | 2026-12-22 | İbrahim Mert Sürme (with Claude) | §2.3, §3.1 | Added | Cases of UC-03, UC-05 and UC-13; SEC-10 to SEC-14 |
| 0.5 | 2026-12-22 | Mustafa Çağşak (with Claude) | §2.3, §2.4.2, §3.2, §3.3 | Added | Cases of UC-08, unit tests, test doubles, white-box example, performance and load plans |
| 0.6 | 2026-12-23 | Hikmet Gültekin (with Claude) | §2.3, §3.1 | Added | Cases of UC-04 and NFR-19 to NFR-21; SEC-15 to SEC-17 |
| 0.7 | 2026-12-23 | Celil Aslan (with Claude) | §1, §2.1, §2.2, §2.4.1, §2.4.3, §3.1 | Updated | Aligned with `main`: weather and review modules, IT-13, counts |
| 0.8 | 2026-12-23 | Deniz İnan Doğan (with Gemini) | §2.2, §2.3, §3.4 | Added | Cases of UC-06, UC-07, UC-09, UC-10 and UC-12; acceptance plan |
| 0.9 | 2026-12-24 | Celil Aslan (with Claude) | All but §4 | Updated | Checked against `main`: cases for UC-14, account page, chosen places, street paths and candidate limits; new unit modules, graph and counts |
| 0.10 | 2026-12-25 | Celil Aslan (with Claude) | §1, §2 | Updated | Aligned with `v1.0.0`: visited places, translated explanations, area search; counts |

Each row is one revision; AI help is named in brackets.

---

## 1. Introduction

> **Owner:** Celil · **Cap:** 220 words · **Reviewer:** Mustafa

Rotala plans day-by-day trips in Istanbul. An LLM selects, orders and explains places from Rotala's own database; deterministic code checks and repairs the route against opening hours, fees, travel times and the budget. This document plans the tests of the agreed requirements and reports their results.

The build under test is the release `v1.0.0` on `main`, tagged at the Code Freeze on 24 December 2026. Section 4 reports only results observed on that build: **Not run** marks a test that was not executed, **Blocked** one that could not run, with the reason.

Requirement, business rule, use case and external interface IDs (`FR-`, `NFR-`, `BR-`, `UC-`, `EI-`) come from the Requirements Specification v1.27, component IDs (`CMP-`) from the Design Specification v1.0, risk IDs (`R-`) from the Project Plan. Tests have their own IDs: `UNIT-##` (unit test modules), `IT-##` (integration areas), `BB-##` (black-box cases), and `SEC-##`, `PERF-##`, `LOAD-##` and `UAT-##` (additional tests). Each execution is a run, `RUN-##`; a retest gets a new one. No ID changes its meaning.

The techniques follow the course slides on software testing (weeks 11 and 12), Schach (8th ed.), Ch. 6, and Pressman and Maxim (9th ed.), Ch. 19–21.

---

## 2. Test Plan

### 2.1 Testing Strategy

> **Owner:** Celil · **Cap:** 560 words · **Reviewer:** Mustafa

**Selected strategy:** incremental **sandwich integration** with test-first unit tests, regression testing of every change in continuous integration (CI), and system tests on the release build.

**Rationale:** Sandwich integration tests the upper artifacts top-down and the lower ones bottom-up, then the interfaces between them (week 11). The backend was integrated bottom-up: the data model, route engine and candidate selection (CMP-08, CMP-05, CMP-03) before the generation, saved routes and edits that call them (CMP-04, CMP-06), with FastAPI's `TestClient` as the driver. The web app (CMP-01) was integrated top-down against stubs of the API. Two contract tests keep its API types equal to the backend's OpenAPI description (risk R-05), and an end-to-end test and the Compose smoke test use the real API.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | Functions and classes of CMP-01 to CMP-08, the API entry point and shared support | pytest with hand-written fakes installed by `monkeypatch`; Vitest with jsdom, Testing Library and a stubbed `fetch` | The module and its tests are in a pull request | All unit tests pass in CI |
| Integration | API endpoints, SQL queries, schema rules, migrations and the data loader (IT-01 to IT-13) | PostgreSQL 17 with PostGIS 3.6; a scripted LLM and a fake routing client; Google and transit calls blocked | Migrations apply to an empty database | All integration tests pass in CI on the same commit; a skipped test is reported with its reason |
| System | Main flow in a browser; the composed system; the deployed system | Playwright in Chromium (360 × 800, 1366 × 768, 1920 × 1080), Firefox and WebKit (1366 × 768) against the Compose API, partly with fixed answers, once with a scripted LLM; staging on Render and Neon with the real LLM and routing service | `v1.0.0` tagged; staging deployed from it and warmed up | End-to-end tests pass with no serious or critical axe violation; the manual checks of NFR-20 and NFR-21 and the criteria of §3 are met |

CI runs on every pull request and push to `main`: backend (lint, format, migrations, pytest), frontend (type check, lint, unit tests, build), gitleaks and the Compose smoke test. The gate is 80% combined statement and branch coverage of `backend/app` and `data/scripts` (NFR-22). A merge needs all four jobs and a teammate's approval.

**Order on `v1.0.0`:** unit, integration and scenario tests; browser and load tests on Compose; then on staging the smoke, security, performance, usability and acceptance tests.

**Test data:** a pytest session creates, migrates and drops its own `*_test` database; most integration tests roll back, the others delete their rows. End-to-end tests delete their account (FR-17).

**After a change:** a defect becomes a GitHub issue, and its fix adds a test that failed before. CI repeats all its tests; affected tests outside CI get a new run.

### 2.2 Test Subjects

> **Owner:** Celil · **Cap:** 680 words · **Reviewer:** Mustafa

The test subjects are the eight components of the Design Specification and the code they share.

| ID | Component | Code under test | Tests | Main requirements |
|---|---|---|---|---|
| CMP-01 | Web app | `frontend/src/` | Unit (Vitest); end-to-end | FR-13, FR-18–FR-21, FR-44, FR-48, FR-54–FR-58, FR-69–FR-81 (display), NFR-16, NFR-18–NFR-21, NFR-31 |
| CMP-02 | Accounts and administration | `auth/`, `admin/`, `account/` | Unit; IT-01, IT-02 | FR-08–FR-12, FR-14–FR-17, FR-65, FR-66, FR-71–FR-78, NFR-07–NFR-11 |
| CMP-03 | Candidate selection and place search | `candidates/`, `places/`, `geo/` | Unit; IT-03 | FR-22, FR-23, FR-52 |
| CMP-04 | Route generation and text edits | `generation/`, `llm/`, `text_edits/`, `explanations/`, `weather/` | Unit; IT-04, IT-05 | FR-18, FR-19, FR-24–FR-29, FR-45–FR-49, FR-79, NFR-14, NFR-15 |
| CMP-05 | Route engine | `route_engine/`, `route_paths/` | Unit; IT-06, IT-08 | FR-30–FR-43, FR-69 (timeline), FR-70, FR-80, NFR-28 |
| CMP-06 | Saved routes and manual edits | `saved_routes/`, `manual_edits/`, `meals/`, `transit/`, `community/` | Unit; IT-07, IT-08, IT-13 | FR-37 (dishes), FR-43 (after manual edits), FR-50–FR-53, FR-55, FR-59–FR-64, FR-67, FR-68, FR-69 (suggestions), FR-81 |
| CMP-07 | Place data pipeline | `data/scripts/` | Unit; IT-09 | FR-01–FR-07, NFR-30 |
| CMP-08 | Data model | `models/`, `db/`, `backend/migrations/` | Unit; IT-09, IT-10 | Storage rules of FR-01, FR-63 (route version) and BR-09; NFR-27 |
| – | API entry point and shared support | `main.py`, `api/`, `core/`, `schemas/errors.py`, `schemas/dates.py` | Unit; IT-11 | FR-63 (stale version rejected), NFR-04, NFR-10, NFR-23, NFR-32 |
| – | Test tooling | `scripts/` | Unit; IT-12 | None; produces evidence for §4 |

Paths without a prefix are under `backend/app/`. Brackets name the part of a shared requirement.

| ID | Area | Test files |
|---|---|---|
| IT-01 | Registration, login, tokens, throttling, ownership, admin role, password, account page and deletion | `auth/` (11), `test_account_*.py` (6) |
| IT-02 | Administrator place and usage endpoints | `test_admin_places_api.py`, `test_llm_usage_api.py` |
| IT-03 | Candidate selection and place search | `test_candidates.py`, `places/` |
| IT-04 | Trip request, generation, LLM call log | `generation/` (4), `test_trip_request_api.py`, `test_llm_call_log.py` |
| IT-05 | Text edits | `text_edits/` (10), `test_admission_pricing_text_edits.py` |
| IT-06 | Hours, fees, travel times and admission prices with SQL | `route_engine/` (7), `test_admission_pricing_api.py`, `test_museum_card_routes.py`, `test_car_ride_minutes.py`, `test_configured_straight_line.py` |
| IT-07 | Manual edits | `manual_edits/` (12) |
| IT-08 | Drafts, saved routes, visit details, transit, street paths, marks, translations | `saved_routes/` (10) |
| IT-09 | Loading places and category defaults | `test_load_places.py`, `test_category_defaults.py` |
| IT-10 | Schema rules, example queries, migrations | `test_schema_*.py` (3), `test_migrations.py` |
| IT-11 | Database health check; Compose configuration | `test_health_db.py`, `../compose/` |
| IT-12 | PDF export of the documents | `../scripts/test_export_pdf_cli.py` |
| IT-13 | Place reviews | `test_reviews_api.py` |

Paths are relative to `tests/integration/backend/`; brackets count test files. An area passes only when all its tests pass.

The scenario tests (`tests/acceptance/`) and the end-to-end tests (`tests/e2e/`) implement black-box cases of §2.3. External services are not test subjects: LLM providers, routing, Google, transit, Overpass, Wikidata, weather (EI-10) and maps. Tests use fakes for them; only the staging runs use the real LLM and routing service.

**Traceability matrix**

| Use case | Functional requirements | Integration | Black box |
|---|---|---|---|
| UC-01 | FR-08–FR-10 | IT-01 | BB-80–BB-86 |
| UC-02 | FR-11–FR-14, FR-17, FR-71–FR-78 | IT-01 | BB-86–BB-92, BB-98, BB-99 |
| UC-03 | FR-18–FR-43, FR-64, FR-77, FR-79 | IT-03, IT-04, IT-06 | BB-01–BB-09, BB-37–BB-39 |
| UC-04 | FR-24, FR-29, FR-54–FR-58, FR-60, FR-80, FR-81 | IT-08 | BB-70–BB-77, BB-115, BB-117–BB-119 |
| UC-05 | FR-23, FR-43–FR-49, FR-63, FR-81 | IT-05 | BB-10–BB-23, BB-122 |
| UC-06 | FR-43, FR-50–FR-53, FR-63 | IT-03, IT-07 | BB-40–BB-47, BB-120 |
| UC-07 | FR-15, FR-59–FR-64 | IT-01, IT-08 | BB-48–BB-57 |
| UC-08 | FR-30–FR-43 | IT-06 | BB-100–BB-107, BB-121 |
| UC-09 | FR-01, FR-02, FR-04, FR-06, FR-65 | IT-09 | BB-58–BB-62, BB-116 |
| UC-10 | FR-03, FR-05, FR-07 | – | BB-63–BB-68, BB-116 |
| UC-11 | FR-16, FR-60, FR-65, FR-66 | IT-02, IT-08 | BB-93–BB-97 |
| UC-12 | FR-67, FR-68 | IT-13 | BB-69, BB-110–BB-114 |
| UC-13 | FR-69 | IT-08 | BB-24–BB-27 |
| UC-14 | FR-05, FR-70 | IT-05, IT-06 | BB-28–BB-36 |

The first table links the requirements to components. BB-78 and BB-79 test NFR-20 and NFR-21, not a use case. `docs/test/requirement-matrix.md` lists the tests that name each requirement; those of FR-71 (UNIT-126) and FR-80 (UNIT-112, UNIT-135, IT-08) do not name it. Known gap: 10 of the 104 Gherkin scenarios have no scenario test. Six describe the page, which Vitest and Playwright test; other backend tests cover parts of the other four. <!-- Celil: counted on `v1.0.0` with `uv run python -m scripts.check_traceability` -->

### 2.3 Black Box Testing

> **Owners:** one block per owner in each subsection; the cap counts both subsections. Celil: UC-01, UC-02, UC-11; BB-80 to BB-99, 350 words, reviewer Mustafa · İbrahim: UC-03, UC-05, UC-13, UC-14; BB-01 to BB-39, 650 words, reviewer Deniz · Hikmet: UC-04, NFR-19 to NFR-21; BB-70 to BB-79, 250 words, reviewer Celil · Deniz: UC-06, UC-07, UC-09, UC-10, UC-12; BB-40 to BB-69, 600 words, reviewer İbrahim · Mustafa: UC-08; BB-100 to BB-109, 200 words, reviewer Celil. Copy the format of the worked example in the first block; measured: a partition row is about 30 words, a case row about 16.

#### 2.3.1 Equivalence Partitioning

<!-- Rules: issue #237, part 7. -->

**Accounts and administration**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| New password (UC-01, UC-02) | NFR-08, NFR-09, FR-10, FR-76 | V1: 8–128 characters, not common | I1: missing; I2: under 8; I3: over 128; I4: 8–128, common; I5: not a string | 7/8/9; 127/128/129 |
| E-mail (UC-01) | FR-10, BR-09 | V1: valid, up to 254 characters, no account | I1: missing; I2: wrong format; I3: right format, over 254; I4: has an account; I5: not a string | 253/254/255 |
| Other fields (UC-01, UC-02) | FR-09, NFR-12 | V1: none | I1: `role`; I2: any other | – |
| Credentials (UC-02) | FR-11, FR-12 | V1: match an active account | I1: missing, empty, too long or not a string; I2: no account; I3: wrong password; I4: right password, deactivated account | – |
| Failed logins, same account and IP address (UC-02) | NFR-11 | V1: 0–9 in 15 minutes | I1: 10 or more | 9/10/11 |
| Access token (UC-02) | FR-11, FR-14, NFR-10 | V1: ours, under 60 minutes old, active account | I1: missing; I2: altered or foreign; I3: ours, 60 minutes or older; I4: ours, newer, account deleted or deactivated | 59/60/61 minutes |
| Role (UC-11) | FR-16 | V1: `admin` | I1: `traveler` | – |
| Current password (UC-02) | FR-76 | V1: right | I1: wrong | – |

The classes of an input are disjoint and cover every value: any password string is in V1, I2, I3 or I4.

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
| Places of one district | FR-22 | V1: up to 20; V2: over 20, no others left | I1: over 20, others left | 19/20/21 |
| Place on an island | FR-22 | V1: accommodation on an island; V2: required place | I1: neither | – |
| Chosen places | FR-79 | V1: 1–10; V2: none | I1: over 10; I2: wrong type; I3: unknown or inactive | 9/10/11 |
| LLM answer | FR-25 | V1: right format, candidates once, 1–13 daily | I1: wrong format; I2: unknown place; I3: repeated place; I4: visit count | 0/1/2; 12/13/14 |
| Used today | FR-29 | V1: under 5 plans, 50 edits, 30 translations | I1: limit reached | 3/4/5; 48/49/50; 29/30 |
| Edit request | FR-45, FR-46 | V1: supported change; V2: needing confirmation; V3: question | I1: unclear; I2: unsupported; I3: unknown place | – |
| Walking limit | BR-13 | V1: 0–20 minutes | I1: under 0; I2: over 20 | −1/0/1; 19/20/21 |
| Route version | FR-63 | V1: stored | I1: another | – |
| Transit answer | FR-69 | V1: a ride | I1: no connection; I2: walking as fast; I3: limit; I4: none | – |
| Museum card (UC-14) | FR-70 | V1: cheaper than the tickets; V2: not cheaper; V3: needed by a card-only museum | I1: no official price | 1 TL below, on and above the tickets |
| Entry with the card (UC-14) | FR-70 | V1: before 19:00, by the last entry | I1: from 19:00; I2: earlier, after the last entry | 18:59/19:00/19:01; 18:44/18:45/18:46 (last entry 18:45) |
| Trip days, MuseumPass (UC-14) | FR-70 | V1: 1–5; V2: 6–7, best start day | – | 5/6/7 |

FR-19 sets no upper limit for the date or the budget, and 30 matching places are no boundary, because fewer are all used, too (FR-22). An invalid district, island or card class is left out or priced as unknown, not refused.

**Route view in the browser**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Route | FR-15 | V1: own | I1: missing or another's; I2: no login | – |
| Place | FR-60 | V1: active | I1: inactive | – |
| Map tiles | FR-56 | V1: some load | I1: none | 0, 1 |
| Way along the streets | FR-80 | V1: found | I1: none, service fails or leg estimated | – |
| Mark "visited" | FR-81 | V1: visit of the route | I1: other place; I2: no place ID | – |
| Explanations | FR-24 | V1: in the page's language; V2: in the other | I1: no usable translation | – |
| Link | NFR-12 | V1: `http(s)`; V2: none | I1: other | – |
| Width (px) | NFR-19 | V1: 360–1920 | I1: narrower; I2: wider | 360, 1920 |
| Browser | NFR-21 | V1: Chrome, Edge, Firefox, Safari | I1: other | – |

No requirement covers other widths and browsers, so they have no case.

**Manual edits, saved routes and place data**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Visits/day (UC-06) | FR-50, FR-52, BR-04 | V1: 1–13 | I1: 0; I2: 14+ | 0/1/2; 12/13/14 |
| Edit target (UC-06) | FR-51–FR-52, Q-69 | V1: movable visit, or active place not in the route, day 1–d, day ends by 48:00 | I1: first visit up, last down; I2: unknown, inactive or visited place; I3: no such day; I4: day ends after 48:00; I5: wrong type | Day 0/1/2, d−1/d/d+1; minute 2879/2880/2881 |
| Place search (UC-06) | FR-52, Q-71 | V1: name or category, limit 1–20, a match; V2: the same, no match; V3: name of an area | I1: both or neither; I2: unknown category; I3: limit under 1; I4: limit over 20 | Limit 0/1/2; 19/20/21 |
| Route title (UC-07) | FR-59, FR-61, BR-09 | V1: 1–200 characters, one visible, no NUL | I1: missing or blank; I2: over 200; I3: NUL or only invisible characters; I4: not a string | 0/1/2; 199/200/201 |
| Access, version, draft (UC-06–UC-07) | FR-15, FR-63–FR-64, BR-07 | V1: owner, stored version, saved or draft under 7 days old | I1: other user; I2: another version; I3: version under 1 or no integer; I4: draft 7 days or older | 7 days − 1 µs, 7, 8 days; version 0/1/2, v−1/v/v+1 |
| Place, report (UC-09) | FR-01–FR-02, FR-06 | V1: in Istanbul, valid fields, complete report | I1: outside Istanbul; I2: bad name, category or URL; I3: incomplete or no report | Name 0/1/2, 199/200/201; active places 299/300/301 |
| Verified, Google (UC-10) | FR-03, FR-05, FR-07, NFR-30 | V1: official URL and date, synthetic fee above 0, visit 1–32767 minutes, match within 300 m | I1: missing or Google URL; I2: other fee or visit; I3: match farther | 299/300/301 m; minutes 0/1/2, 32766/32767/32768 |
| Review (UC-12) | FR-67–FR-68, NFR-12, Q-98 | V1: whole rating 1–5, comment up to 1,000 characters or none, active place (inactive: own review, delete only) | I1: rating under 1, over 5 or not whole; I2: comment over 1,000 or with NUL; I3: guest writes; I4: extra field; I5: inactive place | Rating 0/1/2, 4/5/6; comment 999/1000/1001 |

Each input of a row has its own disjoint classes.

**Validation and repair**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Visit times | FR-34, BR-02 | V1: inside one interval, by the last entry | I1: outside, or after the last entry (closed); I2: no hours for the date (unknown) | 15:30/16:00/16:10 (last entry 16:00) |
| Day's visits and travel | FR-36, BR-11 | V1: up to the pace's limit | I1: more | 299/300/301; 419/420/421; 479/480/481 |
| Known costs, 1,050 TL | FR-35 | V1: up to the budget | I1: over it | Budget 1,049.99/1,050/1,050.01 |
| Fees of the visits | FR-35 | V1: all known | I1: one or more unknown | None, one unknown |
| Walk of a leg | FR-33 | V1: up to 20 minutes | I1: more (drive) | 19/20/21 |

An invalid class here is a violation or a warning, not a refused request.

#### 2.3.2 Black Box Test Cases

<!-- Rules: issue #237, part 7. -->

**Accounts and administration**

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-80 | UC-01 A2 | Password I2 | 7 characters | 422 on `password`; no account | `test_register.py::test_register_password_of_7_or_129_characters_is_rejected[7]` |
| BB-81 | UC-01 main | All V1 | New e-mail, valid password | 201; role `traveler`; token | `test_SC01_accounts.py::test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler` |
| BB-82 | UC-01 A1 | E-mail I4 | `ELENA@example.com`, already registered | 422 on `email`; one account | `test_register.py::test_register_duplicate_email_in_any_case_is_rejected_on_the_email_field[ELENA@example.com]` |
| BB-83 | UC-01 A2 | E-mail I2 | `elena.example.com` | 422 on `email` | `test_register.py::test_register_invalid_email_is_rejected_on_the_email_field` |
| BB-84 | UC-01 A2 | Password I4 | `Password123` | 422 on `password`; no account | `test_register.py::test_register_common_password_is_rejected_on_the_password_field[Password123]` |
| BB-85 | UC-01 A3 | Other I1 | `"role": "admin"` | 422; no account | `test_register.py::test_register_with_an_extra_field_is_rejected_and_creates_no_account[role-admin]` |
| BB-86 | UC-01 E1, UC-02 E1 | – | API unavailable | Message of E1 on both forms | `AuthPage.test.tsx::AuthPage > on "Register", says that the service is unavailable (UC-01 E1, UC-02 E1)`, `AuthPage.test.tsx::AuthPage > on "Log in", says that the service is unavailable (UC-01 E1, UC-02 E1)` |
| BB-87 | UC-02 main | Credentials V1 | Right password | 200; token for 60 minutes | `test_login.py::test_login_returns_a_token_valid_for_60_minutes` |
| BB-88 | UC-02 main | – | "Log out" | Token gone; login page | `App.test.tsx::App > logs out: the token is gone, the form too, and the login page shows (FR-13)` |
| BB-89 | UC-02 A1 | Credentials I2; I3 | One wrong value | The same 401 | `test_login.py::test_unknown_email_and_wrong_password_get_the_same_answer` |
| BB-90 | UC-02 A2 | Failed logins I1 | 11th attempt | 429, `Retry-After: 900` | `test_login_throttling.py::test_the_eleventh_attempt_gets_429_with_retry_after` |
| BB-91 | UC-02 A3 | Token I3 | 60 and 61 minutes old | Both rejected; at 61 also 401, and the draft is there after a new login | `test_tokens.py::test_token_rejected_from_60_minutes_after_issue`, `test_SC04_accounts.py::test_SC04_an_access_token_expires_after_60_minutes` |
| BB-92 | UC-02 A4 | Credentials V1 | Delete the account | Account, routes gone; token 401 | `test_SC04_accounts.py::test_SC04_deleting_the_account_deletes_the_travelers_routes_and_access` |
| BB-93 | UC-11 main | Role V1 | Deactivate "Museum B" | Not planned; `PLACE_INACTIVE` on the saved route | `test_SC07_administration.py::test_SC07_a_deactivated_place_is_no_longer_planned` |
| BB-94 | UC-11 main | Role V1 | Usage, 1–3 December | Totals per day | `test_llm_usage_api.py::test_an_administrator_sees_the_usage_per_istanbul_day` |
| BB-95 | UC-11 A1 | Role V1 | Find and reactivate a place | Listed; active again | `test_admin_places_api.py::test_the_list_shows_only_places_an_administrator_deactivated_most_recent_first`, `test_admin_places_api.py::test_an_administrator_reactivates_a_place` |
| BB-96 | UC-11 A2 | Role V1 | Days without requests | 0 requests per day | `test_llm_usage_api.py::test_a_range_without_calls_has_zero_days` |
| BB-97 | UC-11 E1 | Role I1 | Same operations | 403; nothing changes | `test_SC07_administration.py::test_SC07_a_traveler_cannot_use_administrator_operations` |
| BB-98 | UC-02 A5 | Token V1 | Reviews, preferences, download; list fails | Own data only, no password hash; "Log out" works | `test_SC04_account_page.py::test_SC04_the_account_page_lists_only_the_travelers_own_reviews`, `test_SC04_account_page.py::test_SC04_trip_preferences_are_kept_for_the_next_trip`, `test_SC04_account_page.py::test_SC04_a_traveler_downloads_their_own_data`, `accountTrips.test.tsx::the account page with the summary > still logs out and deletes the account when the list fails (FR-13, FR-17)` |
| BB-99 | UC-02 A6 | Current password V1, I1; new password I2–I4 | Each alone | New token, older ones 401; otherwise 422 on the field, nothing changes | `test_SC04_account_page.py::test_SC04_changing_the_password_logs_out_the_other_devices`, `test_password_change.py::test_a_wrong_current_password_changes_nothing`, `test_password_change.py::test_the_new_password_follows_the_registration_rules` |

In all tables, an invalid case changes one input. IT-01, UNIT-04, UNIT-07, UNIT-09 and UNIT-10 test the other classes and points.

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
| BB-122 | UC-05 main | Request V1 | Slower pace; one visit marked as visited | It stays on its day | `test_apply_without_llm.py::test_a_slower_pace_moves_no_visited_place_to_another_day` |
| BB-24 | UC-13 main | Transit V1 | Tram T1 | Line, stops | `test_SC11_public_transport.py::test_SC11_a_leg_gets_a_public_transport_suggestion_where_one_exists` |
| BB-25 | UC-13 A1 | Transit I1–I4 | Each alone | Reason shown | `test_SC11_public_transport.py::test_SC11_a_leg_without_a_suggestion_says_why` |
| BB-26 | UC-13 A2 | Transit V1 | Asked twice | One request | `test_SC11_public_transport.py::test_SC11_a_leg_asked_for_a_short_time_before_comes_from_the_cache` |
| BB-27 | UC-13 E1 | – | Source fails | One message | `test_SC11_public_transport.py::test_SC11_public_transport_information_is_not_available` |
| BB-28 | UC-14 main | Card V1 | Tickets 2,400 TL, card 2,000 | Card; saving 400 | `test_SC09_museum_card.py::test_SC09_a_museum_card_is_chosen_when_it_is_cheaper` |
| BB-29 | UC-14 A1 | Card V2 | Two museums, 1,700 or 2,000 TL; card 2,000 | Tickets; both sums | `test_SC09_museum_card.py::test_SC09_single_tickets_are_kept_when_the_card_is_not_cheaper` |
| BB-30 | UC-14 A1 | Card V1, V2 | One museum, 200, 300 or 2,250 TL; card 300 | Card only at 2,250; otherwise no comparison | `test_SC09_museum_card.py::test_SC09_a_card_for_one_covered_museum_is_used_only_when_it_is_cheaper` |
| BB-31 | UC-14 A2 | Card V3 | Two card-only museums, one other | One card for all; no saving claimed | `test_SC09_museum_card.py::test_SC09_a_museum_that_opens_only_with_the_muzekart_adds_one_card` |
| BB-32 | UC-14 A3 | Entry I1 | Card-only visit at 19:00 | "At least"; others still compared | `test_SC09_museum_card.py::test_SC09_a_card_only_visit_without_a_price_makes_the_total_a_lower_bound[at 19:00]`, `test_SC09_museum_card.py::test_SC09_a_late_card_only_visit_does_not_hide_the_comparison_of_the_other_museums` |
| BB-33 | UC-14 A4 | Trip days V2 | 7 days, dearest museums on day 7 | Card from day 7; earlier ticket kept | `test_SC09_museum_card.py::test_SC09_the_museumpass_starts_on_its_best_day_on_a_seven_day_trip` |
| BB-34 | UC-14 E1 | Card I1 | Card-only visit | No card; "at least" | `test_SC09_museum_card.py::test_SC09_a_card_only_visit_without_a_price_makes_the_total_a_lower_bound[no official price]` |
| BB-35 | UC-14 main | – | Palace tickets | Second museum free; Hagia Irene only on the same day | `test_SC09_museum_card.py::test_SC09_a_palace_ticket_pays_for_its_second_museum_before_the_card_is_compared`, `test_SC09_museum_card.py::test_SC09_the_ticket_of_topkapi_palace_pays_for_hagia_irene_on_the_same_day_only` |
| BB-36 | UC-14 main | Card V1 | Route page | Price and saving, also in Turkish | `journey.spec.ts::the museum card is shown with its price, saving and charge, in both languages (FR-70, NFR-19, NFR-20)` |
| BB-37 | UC-03 main | Chosen V1, I1–I3 | A market found by name; 11, "x", unknown place | Planned; 422 | `test_SC01_chosen_places.py::test_SC01_a_place_found_by_name_is_part_of_the_new_trip`, `test_generation_required_places.py::test_wrong_places_get_422_without_an_llm_call` |
| BB-38 | UC-03 main | District V2, I1 | 25 places in Fatih | 20 used; 25 if no others are left | `integration/backend/test_candidates.py::test_select_candidates_caps_district_at_20_and_backfills_when_needed` |
| BB-39 | UC-03 main | Island V1, I1 | Church on an island | Candidate only with an island accommodation | `unit/backend/test_candidates.py::test_rank_and_select_candidates_excludes_islands_and_korugan_keeps_maltepe` |

A rejected edit or a missing transit answer changes no route. UC-03 E2 is BB-91. The museum cards need `ADMISSION_PRICING_ENABLED`, which is on in these tests and on staging; UNIT-128 tests their texts. Unit tests cover the other classes and points, but none uses 59, 60 or 61 matching places, 7 interests, a 12-visit day, 9 chosen places, or tickets 1 TL from the card price.

**Route view in the browser**

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-70 | UC-04 main | All V1 | Stored route | Day 1, totals | `RouteView.test.tsx::RouteView > shows the route with its dates, totals and remaining budget (FR-54)` |
| BB-71 | UC-04 main | All V1 | Another day, a marker | Pins in order | `journey.spec.ts::seven dates, keyboard markers, mobile list and place search (FR-52, FR-56–57)` |
| BB-72 | UC-04 main | Link I1 | Visit details | Hours, fee; no link | `Experience.test.tsx::loads visit facts and filters unsafe URLs (FR-55)` |
| BB-73 | UC-04 A1 | Place I1 | Day 2 | "Currently not available" | `RouteView.test.tsx::RouteView > switches days and marks estimated legs and places no longer available (FR-32, FR-60)` |
| BB-74 | UC-04 A2 | Tiles I1 | No tiles | List works | `RouteView.test.tsx::RouteView > keeps the list usable when the map is not available, and on the next day (UC-04 A2)` |
| BB-75 | UC-04 A3 | Width V1 | 360, 1366, 1920 | No sideways scrolling | `journey.spec.ts::plan, move a visit, save and reopen on any screen` |
| BB-76 | UC-04 E1 | Route I1 | 404 | "Route not found" | `RouteView.test.tsx::RouteView > says "Route not found" and leads back to My routes (UC-04 E1)` |
| BB-77 | UC-04 E2 | Route I2 | Session ended | Login, then the route | `App.test.tsx::App > after planning a trip (UC-03 step 9) > closes the open route for another account and keeps it for the same one (NFR-15, UC-02 A3)` |
| BB-78 | NFR-20 | – | Keyboard only | Trip requested | `keyboard.spec.ts::the login and the trip form work with the keyboard alone (NFR-20)` |
| BB-79 | NFR-21 | Browser V1 | Main flow, also on Android and iOS | Works | Manual |
| BB-115 | UC-04 main, A4 | Way V1, I1 | Way found; service fails | Its points; none and no error, so the line stays straight | `test_route_paths_api.py::test_a_day_gets_the_ways_of_its_walks_and_drives`, `test_route_paths_api.py::test_a_failing_service_is_not_an_error_and_no_position_is_logged` |
| BB-117 | UC-04 A5 | Mark V1, I1, I2 | Mark; other device; other place | Shown there, version unchanged; 404 or 422 | `test_SC04_visited_places.py::test_SC04_a_place_marked_as_visited_on_the_phone_is_marked_on_every_device`, `test_visited_places_api.py::test_only_a_visit_of_the_route_can_be_marked` |
| BB-118 | UC-04 A6 | Explanations V2, I1 | English route in Turkish; model fails | Translated by one request, stored; original stays | `test_SC01_explanation_language.py::test_SC01_the_explanations_are_shown_in_the_chosen_language`, `test_explanation_language_api.py::test_a_failing_llm_leaves_the_original_and_the_next_time_it_is_asked_again` |
| BB-119 | UC-04 A6 | Used I1 | 31st translation | No request; original stays | `test_explanation_language_api.py::test_the_limit_is_30_a_day_and_stored_translations_stay_available` |

BB-79 is run by hand in installed browsers, because Playwright drives only their engines. UNIT-135 tests how the map draws BB-115.

**Manual edits, saved routes and place data**

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-40 | UC-06 main, A1 | Target V1 | Move up | Order kept, warning | `test_SC03_manual_editing.py::test_SC03_moving_a_visit_up_keeps_the_travelers_order` |
| BB-41 | UC-06 main | Visit V1, I2 | 13th; 14th visit | Added; 422 | `test_add_visit_api.py::test_a_13th_visit_is_accepted_and_a_14th_gets_422` |
| BB-42 | UC-06 A1 (Q-69) | Target I4 | Day would end after 48:00 | 422 | `test_edit_recalculation.py::test_an_edit_that_would_end_a_day_after_48_00_is_refused` |
| BB-43 | UC-06 A2 | Search V2 | Unmatched query | Empty list | `test_place_search_api.py::test_no_match_gives_an_empty_list` |
| BB-44 | UC-06 A3 | Target I1 | First visit up; last down | 422 `cannot_move` | `test_move_visit_api.py::test_the_first_visit_cannot_move_up_and_the_last_cannot_move_down` |
| BB-45 | UC-06 A4 | Visit I1 | Last visit | 422 `last_visit_of_day` | `test_SC03_manual_editing.py::test_SC03_the_api_rejects_removing_the_last_visit_of_a_day` |
| BB-46 | UC-06 E1 | Version I2 | Wrong version | 409 | `test_edit_access.py::test_an_edit_based_on_another_version_gets_409_and_changes_nothing` |
| BB-47 | UC-06 E2 | Target V1 | Routing fails | Stored, estimated | `test_edit_routing.py::test_an_edit_is_stored_once_when_the_routing_service_fails` |
| BB-120 | UC-06 main | Search V3 | "galata" | The tower first, then places of the area | `test_place_search_api.py::test_an_area_gives_matching_names_first_and_then_its_places` |
| BB-48 | UC-07 main | Title V1 | Title of 1; 200 characters | Saved, version 2 | `test_saved_routes_api.py::test_titles_of_1_and_200_characters_after_trimming_are_accepted` |
| BB-49 | UC-07 main | Owner V1 | List, then open | Listed, same stops | `test_SC04_saved_routes.py::test_SC04_elena_saves_her_route_and_opens_it_on_her_phone` |
| BB-50 | UC-07 A1 | Title I1–I4 | Bad title | 422 | `test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing` |
| BB-51 | UC-07 A2 | Owner V1 | No routes | Empty lists | `test_saved_routes_api.py::test_a_traveler_without_routes_gets_two_empty_lists` |
| BB-52 | UC-07 A3 | Title V1 | New title | Renamed | `test_saved_routes_api.py::test_renaming_a_saved_route_changes_only_its_title_and_version` |
| BB-53 | UC-07 A4 | Owner V1 | Confirm; cancel | Deleted; kept | `test_SC04_saved_routes.py::test_SC04_confirming_the_deletion_deletes_a_saved_route`, `MyRoutesPage.test.tsx::MyRoutesPage > keeps a saved route when the deletion is cancelled (FR-62, SC-04)` |
| BB-54 | UC-07 A5 | Owner V1 | Edit a saved route | Stored at once, version + 1 | `test_edit_recalculation.py::test_each_edit_increases_the_version_by_one_and_moves_updated_at` |
| BB-55 | UC-07 E1 | Version I2 | Wrong version | 409 | `test_saved_routes_api.py::test_a_change_based_on_another_version_gets_409_and_changes_nothing` |
| BB-56 | UC-07 E2 | Owner I1 | Another user's route | 404 | `test_saved_routes_api.py::test_a_route_of_another_user_gets_the_same_404_as_an_unknown_one` |
| BB-57 | UC-07 post | Draft V1, I4 | 7 days − 1 µs; 7 days old | Kept; deleted | `test_draft_cleanup.py::test_drafts_unchanged_for_7_days_are_deleted_and_saved_routes_kept` |
| BB-58 | UC-09 main | Place V1 | Complete run without a stored place | Place inactive | `test_SC06_place_data.py::test_SC06_place_missing_from_complete_run_is_deactivated` |
| BB-59 | UC-09 A1 | Place I3 | Incomplete report | Kept active | `test_SC06_place_data.py::test_SC06_place_missing_from_incomplete_run_stays_active` |
| BB-60 | UC-09 A2 | Place I2 | Unknown category | Rejected; kept | `data/test_load_places.py::test_load_places_to_db_skips_deactivation_for_rejected_categories_per_fr06` |
| BB-61 | UC-09 A3 | Place V1 | Repeat load | No duplicates | `test_SC06_place_data.py::test_SC06_loading_same_data_twice_creates_no_duplicates` |
| BB-62 | UC-09 E1 | Place V1 | Database stops during the load | No place stored | By hand (`RUN-96`): start `data.scripts.load_places` on an empty migrated local database, stop the database after 20 s (a load takes over 60 s), restart it, count |
| BB-116 | UC-09, UC-10 main | Place V1, verified V1 | Queries after a full load (FR-02, FR-03) | 300 or more active places, in all categories; top-100 hours and fees with source and date, or marked unverified | By hand (`RUN-97`) |
| BB-63 | UC-10 main | Verify V1 | Google check | Differences listed; nothing of Google stored | `test_SC06_google_check.py::test_SC06_google_check_lists_differences_without_storing_google_data` |
| BB-64 | UC-10 A1 | Verify V1 | Unpriced museum | Synthetic fees | `test_verified_places.py::test_all_active_museums_have_foreign_and_citizen_fees_per_fr05` |
| BB-65 | UC-10 A2 | Verify V1 | Quota ends (429) | Unchecked places listed | `test_check_google_places.py::test_check_places_stops_cleanly_on_quota_error_and_lists_unchecked` |
| BB-66 | UC-10 A3 | Verify V1 | Closed venues | Inactive | `test_clean_places.py::test_processed_cleaned_places_artifact_complies_with_all_schema_constraints` |
| BB-67 | UC-10 A4 | Verify V1 | No official hours | Not marked verified | `test_verified_places.py::test_verified_entries_and_top100_places_have_honest_hours_and_fees` |
| BB-68 | UC-10 E1 | Verify I1, I2 | Bad; Google URL | Data run stops | `test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
| BB-69 | UC-12 main | Review V1 | Guest reads | Reviews, average 4.5 | `test_SC10_place_reviews.py::test_SC10_anyone_can_read_reviews` |
| BB-110 | UC-12 A1 | Review I3 | Guest writes | 401, none stored | `test_SC10_place_reviews.py::test_SC10_writing_a_review_needs_a_login` |
| BB-111 | UC-12 A2, A3, post | Review I1–I2, I4 | Bad input; instructions in the text | 422; text not logged, not sent to the LLM | `test_reviews_api.py::test_review_validation_ownership_and_no_log_or_prompt_leak`, `test_smart_assistant_api.py::test_the_assistant_sees_average_ratings_but_never_a_review_or_its_author` |
| BB-112 | UC-12 main, A3 | Review V1 | Write, change, delete | One per user, neutral author, average updated | `test_reviews_api.py::test_public_reviews_and_guest_write_401` |
| BB-113 | UC-12 A3 (Q-98) | Review I5, V1 | Inactive place; account deleted | 404, own review can be deleted; reviews gone | `test_reviews_api.py::test_inactive_place_delete_own_review_and_account_delete_cascade` |
| BB-114 | UC-12 E1 | Review V1 | 503 on sending | Error; text kept | `placeCommunity.test.tsx::PlaceCommunity (reviews, #173) > preserves unsent review text when submission fails` |

IT-03, IT-07 to IT-09, IT-13, UNIT-27, UNIT-71 and UNIT-115 cover the other classes and points. No test uses 299–301 m; visits of 1, 2, 32766 and 32767 minutes; 299–301 active places; minute 2879; a search limit of 19; names of 1, 2 and 199–201 characters; titles of 2 and 199; or comments of 999.

**Validation and repair**

| ID | Flow of UC-08 | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-100 | main | Costs I1 | 3,250 TL, budget 3,000 | A free place replaces the paid one | `test_SC05_validation.py::test_SC05_a_route_over_budget_is_repaired_with_free_places` |
| BB-101 | A1 | – | Routing answers 503 | Marked estimates | `test_edit_routing.py::test_an_edit_is_stored_once_when_the_routing_service_fails` |
| BB-102 | A2 | Day I1 | Manual addition | Stored with the warning | `test_edit_recalculation.py::test_a_day_too_long_for_the_pace_is_stored_with_its_warning` |
| BB-103 | A3 | Costs I1 | Budget below the estimates | Warning, meals kept | `test_SC05_validation.py::test_SC05_a_budget_that_cannot_be_met_gives_a_warning` |
| BB-104 | A4 | – | Required places, one closed, one inactive | Two warnings naming them | `test_required_places.py::test_two_required_places_that_cannot_be_scheduled_give_two_warnings_that_name_them` |
| BB-105 | A5 | Times I2, fees I1 | Unknown hours and fee | Warnings only | `test_validate.py::test_unknown_hours_and_an_unknown_fee_are_warnings_not_violations` |
| BB-106 | E1 | – | Database fails while storing | 503, no route | `test_generation_sessions.py::test_a_generation_that_fails_after_the_first_llm_call_is_still_counted` |
| BB-107 | main | Day V1, I1 | Boundary values | Warning only above | `test_load.py::test_a_day_above_the_limit_gets_day_overloaded` |
| BB-121 | main | – | Late lunch, two full days | Two visits exchanged | `test_repair.py::test_two_full_days_exchange_a_visit_for_a_late_lunch` |

UNIT-15, UNIT-18 and UNIT-24 test the boundaries of the other inputs.

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

> **Owner:** Celil · **Cap:** 250 words · **Reviewer:** Mustafa

| Component | Packages and modules | Classes | Functions | Logic that needs verification |
|---|---|---:|---:|---|
| CMP-01 | `frontend/src/` (90 modules) | 0 | 401 | Session and form state; warnings; map failures |
| CMP-02 | `auth/`, `admin/`, `account/` (9) | 9 | 49 | Password rules and change, tokens, throttling, roles, export of own data only |
| CMP-03 | `candidates/`, `places/`, `geo/` (3) | 1 | 30 | Ranking, district cap, name search |
| CMP-04 | `generation/`, `llm/`, `text_edits/`, `explanations/`, `weather/` (25) | 63 | 265 | Checking LLM answers, retries, fallback, merging and undoing edits |
| CMP-05 | `route_engine/`, `route_paths/` (15) | 37 | 173 | Timeline, hours, fees, museum cards, budget, repair |
| CMP-06 | `saved_routes/`, `manual_edits/`, `meals/`, `transit/`, `community/` (8) | 13 | 102 | Versions, recalculation, draft cleanup, one review per place |
| CMP-07 | `data/scripts/` (4) | 16 | 73 | Deduplication, opening hours, deactivation |
| CMP-08 | `models/`, `db/`, `backend/migrations/` (23) | 16 | 39 | Constraints, migration order |
| Shared | `main.py`, `api/`, `core/`, `schemas/` (34) | 119 | 133 | Input validation, error answers |
| Test tooling | `scripts/` (8) | 25 | 146 | Scenario tracing, measurements |

<!-- Celil: counted on `v1.0.0` with Python's `ast` and the TypeScript compiler. -->

Brackets count modules, without declaration files and `__init__.py`. Classes include Pydantic schemas, dataclasses and database models; functions include methods, named inner functions and React components. `frontend/vendor/` is third-party code and not counted. CMP-04 and CMP-05 need the closest verification: LLM answers are not deterministic, and every route passes the engine's checks.

#### 2.4.2 Unit Tests and Required Mocks

> **Owner:** Mustafa · **Cap:** 1,000 words · **Reviewer:** Celil

| ID | Test module | Code under test |
|---|---|---|
| **CMP-01** |  |  |
| UNIT-72 | `AccountPage.test.tsx` | `auth/AccountPage.tsx` |
| UNIT-73 | `App.test.tsx` | `App.tsx` |
| UNIT-74 | `AuthPage.test.tsx` | `auth/AuthPage.tsx` |
| UNIT-75 | `Experience.test.tsx` | `routes/RouteView.tsx` |
| UNIT-76 | `MyRoutesPage.test.tsx` | `routes/MyRoutesPage.tsx` |
| UNIT-77 | `RouteMap.test.tsx` | `routes/RouteMap.tsx` |
| UNIT-78 | `RouteView.test.tsx` | `routes/RouteView.tsx` |
| UNIT-79 | `StayPicker.test.tsx` | `trip/StayPicker.tsx` |
| UNIT-80 | `TextEditor.test.tsx` | `routes/TextEditor.tsx` |
| UNIT-81 | `TripForm.test.tsx` | `trip/TripForm.tsx` |
| UNIT-82 | `accountApi.test.ts` | `api/account.ts` |
| UNIT-83 | `apiSchema.test.ts` | `api/schema.d.ts` |
| UNIT-84 | `authApi.test.ts` | `api/auth.ts` |
| UNIT-85 | `fieldErrors.test.ts` | `api/fieldErrors.ts` |
| UNIT-86 | `http.test.ts` | `api/http.ts` |
| UNIT-87 | `i18n.test.tsx` | `i18n/` |
| UNIT-88 | `main.test.ts` | `main.tsx` |
| UNIT-89 | `mealDishes.test.tsx` | `routes/RouteView.tsx` |
| UNIT-90 | `placePhoto.test.tsx` | `assets/placePhoto.ts` |
| UNIT-91 | `plainControls.test.tsx` | `components/ui/controls.ts` |
| UNIT-92 | `quickEdits.test.tsx` | `routes/quickEdits.ts` |
| UNIT-93 | `savedRoutesApi.test.ts` | `api/savedRoutes.ts` |
| UNIT-94 | `session.test.ts` | `auth/session.ts` |
| UNIT-95 | `sheet.test.ts` | `routes/useSheet.ts` |
| UNIT-96 | `summary.test.ts` | `trip/summary.ts` |
| UNIT-97 | `textEdits.test.tsx` | `api/textEdits.ts` |
| UNIT-98 | `transit.test.tsx` | `api/transit.ts` |
| UNIT-99 | `transitTrace.test.tsx` | `routes/RouteMap.tsx` |
| UNIT-100 | `tripApi.test.ts` | `api/trips.ts` |
| UNIT-101 | `wakeApi.test.ts` | `api/wakeApi.ts` |
| UNIT-102 | `warnings.test.ts` | `routes/warnings.ts` |
| UNIT-120 | `accountDataPrivacy.test.tsx` | `account/DataPrivacy.tsx` |
| UNIT-121 | `accountFavorites.test.tsx` | `account/Favorites.tsx` |
| UNIT-122 | `accountPassword.test.tsx` | `account/PasswordForm.tsx` |
| UNIT-123 | `accountPlaces.test.tsx` | `account/SavedPlaces.tsx` |
| UNIT-124 | `accountPreferences.test.tsx` | `account/PreferencesForm.tsx` |
| UNIT-125 | `accountReviews.test.tsx` | `account/MyReviews.tsx` |
| UNIT-126 | `accountTrips.test.tsx` | `account/TripSummary.tsx` |
| UNIT-127 | `accountUsage.test.tsx` | `account/DailyUsage.tsx` |
| UNIT-128 | `cardLine.test.tsx` | `routes/RouteView.tsx` |
| UNIT-129 | `glassEngine.test.tsx` | `../vendor/liquid-glass/` |
| UNIT-130 | `mapNames.test.ts` | `routes/mapNames.ts` |
| UNIT-131 | `placeCommunity.test.tsx` | `routes/PlaceCommunity.tsx` |
| UNIT-132 | `planningShow.test.tsx` | `trip/TripForm.tsx` |
| UNIT-133 | `requiredPlaceWarnings.test.tsx` | `routes/warnings.ts` |
| UNIT-134 | `sessionRenewal.test.tsx` | `account/changePassword.ts` |
| UNIT-135 | `streetPaths.test.tsx` | `routes/RouteMap.tsx` |
| UNIT-136 | `tileLayer.test.ts` | `routes/tileLayer.ts` |
| UNIT-137 | `tripPlaces.test.tsx` | `trip/TripForm.tsx` |
| UNIT-145 | `explanationLanguage.test.tsx` | `routes/RouteView.tsx` |
| UNIT-146 | `privacyParagraphs.test.tsx` | `auth/PrivacyParagraphs.tsx` |
| UNIT-147 | `ratingPromise.test.ts` | `i18n/` |
| UNIT-148 | `visitedPlaces.test.tsx` | `routes/VisitedButton.tsx` |
| **CMP-02** |  |  |
| UNIT-01 | `test_llm_usage.py` | `admin/llm_usage.py` |
| UNIT-02 | `test_llm_usage_endpoint.py` | `admin/llm_usage.py` |
| UNIT-03 | `test_admin_setup.py` | `auth/admin_setup.py` |
| UNIT-04 | `test_auth_schemas.py` | `schemas/auth.py` |
| UNIT-05 | `test_auth_settings.py` | `core/config.py` |
| UNIT-06 | `test_client_ip.py` | `api/deps.py` |
| UNIT-07 | `test_passwords.py` | `auth/passwords.py` |
| UNIT-08 | `test_protected_endpoints.py` | `api/deps.py` |
| UNIT-09 | `test_throttle.py` | `auth/throttle.py` |
| UNIT-10 | `test_tokens.py` | `auth/tokens.py` |
| **CMP-03** |  |  |
| UNIT-13 | `test_place_search.py` | `places/search.py` |
| UNIT-29 | `test_candidates.py` | `candidates/` |
| UNIT-37 | `test_istanbul_boundary.py` | `geo/istanbul.py` |
| **CMP-04** |  |  |
| UNIT-33 | `test_generation_checked_route.py` | `generation/checked_route.py` |
| UNIT-34 | `test_generation_route_inputs.py` | `generation/route_inputs.py` |
| UNIT-35 | `test_generation_usage.py` | `generation/usage.py` |
| UNIT-38 | `test_llm_areas.py` | `llm/areas.py` |
| UNIT-39 | `test_llm_call_log.py` | `llm/call_log.py` |
| UNIT-40 | `test_llm_client.py` | `llm/client.py` |
| UNIT-41 | `test_llm_edit_parser.py` | `llm/edit_parser.py` |
| UNIT-42 | `test_llm_edit_prompts.py` | `llm/edit_prompts.py` |
| UNIT-43 | `test_llm_edit_recorded.py` | `llm/edit_parser.py` |
| UNIT-44 | `test_llm_edit_schema.py` | `schemas/llm_edit.py` |
| UNIT-45 | `test_llm_env_isolation.py` | `llm/client.py` |
| UNIT-46 | `test_llm_language.py` | `llm/prompts.py` |
| UNIT-47 | `test_llm_masking.py` | `llm/masking.py` |
| UNIT-48 | `test_llm_prompts.py` | `llm/prompts.py` |
| UNIT-49 | `test_llm_route.py` | `schemas/llm_route.py` |
| UNIT-50 | `test_llm_route_generation.py` | `llm/route_generation.py` |
| UNIT-57 | `test_text_edit_merge.py` | `text_edits/apply.py` |
| UNIT-58 | `test_text_edit_named_days.py` | `text_edits/regenerate.py` |
| UNIT-60 | `test_trip_endpoint.py` | `api/routes/routes.py` |
| UNIT-61 | `test_trip_request.py` | `schemas/trip.py` |
| UNIT-113 | `test_assistant_hours.py` | `text_edits/service.py` |
| UNIT-114 | `test_assistant_museum_card.py` | `text_edits/museum_card.py` |
| UNIT-116 | `test_llm_repair.py` | `llm/repair_prompts.py` |
| UNIT-117 | `test_smart_assistant.py` | `llm/edit_parser.py` |
| UNIT-118 | `test_text_edit_planned_fees.py` | `text_edits/apply.py` |
| UNIT-119 | `test_weather_service.py` | `weather/service.py` |
| UNIT-140 | `test_assistant_topics.py` | `text_edits/topics.py` |
| UNIT-141 | `test_llm_translation.py` | `llm/translation.py` |
| UNIT-143 | `test_transit_question.py` | `text_edits/transit_lines.py` |
| UNIT-144 | `test_met_norway.py` | `weather/met_norway.py` |
| **CMP-05** |  |  |
| UNIT-14 | `test_admissions.py` | `route_engine/admissions.py` |
| UNIT-15 | `test_costs.py` | `route_engine/costs.py` |
| UNIT-16 | `test_distance.py` | `route_engine/distance.py` |
| UNIT-17 | `test_fallback.py` | `route_engine/fallback.py` |
| UNIT-18 | `test_hours.py` | `route_engine/hours.py` |
| UNIT-19 | `test_load.py` | `route_engine/load.py` |
| UNIT-20 | `test_ors_cooldown.py` | `route_engine/distance.py` |
| UNIT-21 | `test_reorder.py` | `route_engine/reorder.py` |
| UNIT-22 | `test_repair.py` | `route_engine/repair.py` |
| UNIT-23 | `test_route_totals.py` | `route_engine/costs.py` |
| UNIT-24 | `test_timeline.py` | `route_engine/timeline.py` |
| UNIT-25 | `test_validate.py` | `route_engine/validate.py` |
| UNIT-55 | `test_route.py` | `schemas/route.py` |
| UNIT-109 | `test_accommodation_stops.py` | `route_engine/timeline.py` |
| UNIT-110 | `test_admission_catalog.py` | `route_engine/admission_catalog.py` |
| UNIT-111 | `test_directions_client.py` | `route_engine/directions.py` |
| UNIT-112 | `test_route_paths_service.py` | `route_paths/service.py` |
| **CMP-06** |  |  |
| UNIT-11 | `test_routing_client.py` | `api/deps.py` |
| UNIT-12 | `test_suggestions.py` | `meals/suggestions.py` |
| UNIT-26 | `test_saved_routes_endpoints.py` | `api/routes/routes.py` |
| UNIT-27 | `test_title.py` | `schemas/stored_route.py` |
| UNIT-63 | `test_polyline.py` | `transit/polyline.py` |
| UNIT-64 | `test_tests_never_call_google.py` | `transit/client.py` |
| UNIT-65 | `test_transit_client.py` | `transit/client.py` |
| UNIT-66 | `test_transit_service.py` | `transit/service.py` |
| UNIT-115 | `test_community_schemas.py` | `schemas/community.py` |
| **CMP-07** |  |  |
| UNIT-67 | `test_check_google_places.py` | `check_google_places.py` |
| UNIT-68 | `test_clean_places.py` | `clean_places.py` |
| UNIT-69 | `test_collect_places.py` | `collect_places.py` |
| UNIT-70 | `test_load_places.py` | `load_places.py` |
| UNIT-71 | `test_verified_places.py` | `clean_places.py` |
| **CMP-08** |  |  |
| UNIT-32 | `test_db.py` | `db/` |
| UNIT-51 | `test_migration_scripts.py` | `migrations/` |
| UNIT-52 | `test_models.py` | `models/` |
| **Shared** |  |  |
| UNIT-28 | `test_app.py` | `main.py` |
| UNIT-30 | `test_clock.py` | `core/clock.py` |
| UNIT-31 | `test_config.py` | `core/config.py` |
| UNIT-36 | `test_health.py` | `api/routes/health.py` |
| UNIT-53 | `test_render_blueprint.py` | `render.yaml` |
| UNIT-54 | `test_request_log.py` | `core/log_setup.py` |
| UNIT-56 | `test_text.py` | `core/text.py` |
| UNIT-59 | `test_too_many_attempts.py` | `api/errors.py` |
| UNIT-62 | `test_validation_errors.py` | `api/errors.py` |
| UNIT-142 | `test_text_language.py` | `core/text_language.py` |
| **Test tooling** |  |  |
| UNIT-103 | `test_check_traceability.py` | `scripts/check_traceability.py` |
| UNIT-104 | `test_export_openapi.py` | `scripts/export_openapi.py` |
| UNIT-105 | `test_export_pdf.py` | `scripts/export_pdf.py` |
| UNIT-106 | `test_measure_performance.py` | `scripts/measure_performance.py` |
| UNIT-107 | `test_smoke_staging.py` | `scripts/smoke_staging.py` |
| UNIT-108 | `test_warm_up.py` | `scripts/warm_up.py` |
| UNIT-138 | `test_build_test_index.py` | `scripts/build_test_index.py` |
| UNIT-139 | `test_build_test_results.py` | `scripts/build_test_results.py` |

Each row is one of the 148 unit test modules with the main code it tests; the paths leave out `tests/unit/`, `backend/app/`, `frontend/src/` and `data/scripts/`. `docs/test/unit-index.md` lists all their code and test functions. <!-- Celil: IDs from `docs/test/unit-ids.csv`, on `v1.0.0` -->

| Test double | Replaces | Reason |
|---|---|---|
| Scripted LLM | `litellm.completion` | No cost or quota; invalid answers, timeouts and rate limits on demand |
| Fake routing, transit and weather clients | OpenRouteService, Google, Open-Meteo | Fixed travel times and failures; no network |
| Fake clock | `time.monotonic`, `utcnow` | Deadlines, throttling and dates without waiting |
| Fake session | Database session | Failures of the database |
| Stubbed `fetch` | The API | Web app alone, with every status code |

With these hand-written doubles, installed with `monkeypatch` or passed as arguments, a unit test depends only on the code it examines. The integration tests run the real SQL.

**White-box example: `lookup_fee`** (`route_engine/costs.py`, BR-01, FR-35) chooses the fee of a visit. Each number in the graph is a statement or a simple condition.

<img src="images/test/lookup-fee-flow-graph.png" alt="Flow graph of lookup_fee" width="560">

Compound conditions are split: nodes 5 and 6 are one expression with `or`, nodes 17 and 18 one with `and`. The graph has 21 nodes and 29 edges, so V(G) = E − N + 2 = 29 − 21 + 2 = 10. It has 9 decisions, so V(G) = 9 + 1 = 10, and it divides the plane into 10 regions.

| Path | Nodes | Case |
|---|---|---|
| 1 | 1-2-21 | Rate is a float |
| 2 | 1-3-4-21 | Kept quote |
| 3 | 1-3-5-7-8-9-11-21 | Own row in EUR |
| 4 | 1-3-5-7-8-10-11-21 | Own row in TRY |
| 5 | 1-3-5-6-7-8-10-11-21 | Standard row |
| 6 | 1-3-5-6-7-12-13-14-16-21 | Monument without a gate |
| 7 | 1-3-5-6-7-12-13-15-16-21 | Category default |
| 8 | 1-3-5-6-7-12-17-18-19-21 | Known status, no row |
| 9 | 1-3-5-6-7-12-17-18-20-21 | Neither row nor default |
| 10 | 1-3-5-6-7-12-17-20-21 | Status unknown |

`test_lookup_fee_basis_paths` (UNIT-15) runs each path once, as `path-1` to `path-10`. No unit test ran paths 2, 8 and 9 before the graph was drawn.

#### 2.4.3 Testing Tools

> **Owner:** Celil · **Cap:** 230 words · **Reviewer:** Mustafa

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

The versions are those locked in `uv.lock`, `frontend/package-lock.json` and the CI workflow. §3 and §4 also use Locust 2.48.0 (load test), `@vitest/coverage-v8` 5.1.0 (frontend coverage), and `pip-audit` and `npm audit` (dependency audit), whose versions are recorded with the runs.

---

## 3. Additional Tests (Plan)

### 3.1 Security Testing

> **Owners:** Celil: accounts, access and supply chain, SEC-01 to SEC-09, 200 words, reviewer Mustafa · İbrahim: LLM input and output, SEC-10 to SEC-14, 120 words, reviewer Deniz · Hikmet: web app, SEC-15 to SEC-19, 100 words, reviewer Celil

| ID | Threat | Requirement | Test or tool | Pass criterion |
|---|---|---|---|---|
| SEC-01 | Stolen password store | NFR-07 | `test_register.py::test_register_stores_an_argon2id_hash_not_the_password` | Argon2id hash only |
| SEC-02 | Personal data in logs | NFR-07, NFR-15 | `test_login.py::test_logs_contain_no_email_password_hash_or_token`; search of the staging logs for the test account's address and token | No match |
| SEC-03 | Forged token | NFR-10 | `test_current_user.py::test_tampered_token_gets_401`, `test_current_user.py::test_token_signed_with_another_key_gets_401`, `test_tokens.py::test_alg_none_rejected` | Rejected |
| SEC-04 | Route access without login | FR-14 | `test_protected_endpoints.py::test_every_other_api_v1_endpoint_answers_401_without_a_token` | 401 on every `/api/v1` endpoint except registration, login and reading place reviews (FR-67) |
| SEC-05 | Reading another traveler's route | FR-15 | `test_SC04_accounts.py::test_SC04_a_traveler_cannot_open_another_travelers_route` | 404 |
| SEC-06 | Raised privileges | FR-16 | `test_admin_role.py::test_the_role_comes_from_the_database_not_from_the_token`, `test_admin_places_api.py::test_a_traveler_gets_403_and_the_place_does_not_change` | 403 |
| SEC-07 | Password guessing with a forged address | NFR-11 | `test_login_throttling_behind_proxy.py::test_a_forged_x_forwarded_for_does_not_lift_the_block` | 429 |
| SEC-08 | Foreign website, unencrypted traffic | NFR-10 | `test_app.py::test_cors_rejects_other_origins`; on staging `smoke_staging.py` (CORS) and `curl` (HTTPS) | No CORS header; HTTP redirects to HTTPS |
| SEC-09 | Leaked secret, vulnerable package | NFR-13 | gitleaks, `pip-audit`, `npm audit --omit=dev` on the tag | No secret; no known high or critical vulnerability in shipped packages (our own criterion) |
| SEC-10 | Instructions hidden in an edit request | NFR-14 | `test_SC02_natural_language_editing.py::test_SC02_an_unsupported_or_manipulative_request_changes_nothing`; same sentence on staging | Rejected; route unchanged |
| SEC-11 | Instructions in a place description | NFR-14 | `test_llm_prompts.py::test_place_text_appears_only_inside_the_json_data`, `test_llm_prompts.py::test_quotes_in_place_text_cannot_break_out_of_the_json` | Stays JSON data |
| SEC-12 | Invented places | NFR-14 | `test_llm_route_generation.py::test_check_names_every_place_that_is_not_a_candidate`, `test_llm_edit_parser.py::test_place_id_outside_the_route_is_asked_again_with_the_error` | Answer refused |
| SEC-13 | Contact data sent to an LLM | NFR-15 | `test_llm_edit_parser.py::test_email_never_reaches_a_provider_with_the_rate_limited_main_model`, `test_llm_edit_parser.py::test_phone_numbers_are_masked_in_every_field_of_a_clarification` | Masked in every call |
| SEC-14 | Accommodation or account sent to an LLM | NFR-15 | `test_generation_api.py::test_only_candidates_are_sent_and_the_accommodation_never_is`, `test_smart_assistant_safeguards.py::test_no_leg_from_the_accommodation_reaches_the_llm` | Absent from every prompt |
| SEC-15 | Script in place or LLM text | NFR-12 | `web_security.spec.ts::a place name and an explanation with a script are shown as plain text (NFR-12)` | Plain text |
| SEC-16 | Unsafe link from OpenStreetMap | NFR-12 | `Experience.test.tsx::loads visit facts and filters unsafe URLs (FR-55)`, `cardLine.test.tsx::the card line > does not link an unsafe source URL while keeping the checked date` | No `javascript:` link |
| SEC-17 | Unknown or oversized input | NFR-12, BR-09 | `test_trip_request.py::test_an_unknown_field_is_rejected`, `test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing` | Rejected |

The setup is that of §2.1: pytest with a scripted LLM, Vitest and Playwright. SEC-09 and the staging parts of SEC-02, SEC-08 and SEC-10 (real models) are run by hand. An ID passes only if all its parts pass. §4.3 lists vulnerabilities in development-only packages.

### 3.2 Performance Testing

> **Owner:** Mustafa · **Cap:** 180 words · **Reviewer:** Celil

| ID | Requirement | Requests | Pass criterion |
|---|---|---|---|
| PERF-01 | NFR-01 | 20 sample trips of 3 days | At least 18 within 30 s |
| PERF-02 | NFR-02 | 20 text edits | At least 18 within 30 s |
| PERF-03 | NFR-03 | 5 rounds of 8 other requests, 4 of them manual edits | 95% within 2 s, also for the manual edits alone |

**Tool and setup:** `scripts/measure_performance.py` sends the requests one after another to staging deployed from `v1.0.0`, with the real LLM and routing service. `warm_up.py` wakes the services first, since a cold start is outside the targets (EI-08), and one trip is planned untimed. The run needs 21 plans, so staging allows 30 a day instead of FR-29's 5. The time runs until the whole answer has arrived; a failed request counts as too slow. An answer 429 stops the run, which is then incomplete, not passed.

### 3.3 Load/Stress Testing

> **Owner:** Mustafa · **Cap:** 120 words · **Reviewer:** Celil

| ID | Load | Pass criterion |
|---|---|---|
| LOAD-01 | 20 travelers for 3 minutes, 1–3 s between requests: route, route list, visit details, place search, moving a visit | No failed request; 95th percentile of each endpoint at most 2 s |

**Tool and setup:** Locust 2.48.0 (`tests/performance/load/`) against one local API process with the scripted LLM, without routing, and PostgreSQL in Docker Compose. Each traveler first plans one trip, one after another, outside the measurement. The criterion is ours, taken from NFR-03; the result says nothing about staging. Stress beyond this load is not applicable: no requirement sets a capacity target.

### 3.4 User Acceptance Testing

> **Owner:** Deniz · **Cap:** 200 words · **Reviewer:** İbrahim

| ID | Scope and setup | Tasks or items | Pass criterion |
|---|---|---|---|
| UAT-01 | Usability (NFR-17): 5 non-team users (P1–P5) on staging (`v1.0.0`, real data), think-aloud, 24–26 Dec (`RUN-90`–`RUN-94`) | 1) Register/log in; 2) Plan 2-day trip; 3) Lower budget by text; 4) Move visit manually; 5) Save route | All 5 finish all 5 tasks without facilitator help; any prompt fails that step with cause and fix logged |
| UAT-02 | Client acceptance at final demo (Fri 25 Dec, 17:00–20:00, `2026-F-23`), `v1.0.0` (`RUN-95`) | Shipped customer requests: R1 (data, Google check), R2/R17 (transit), R3 (museum fees), R4 (reviews), R5/R16 (cards), R15 (TR/EN UI), R18 (dishes), R19 (no past dates) | Explicit jury/TA acceptance per request; any request without a decision stays pending, never accepted |

Notes go in `tests/usability/` (P1–P5, no names or e-mails) with completion, time and help given; without physical phones, the phone checks of BB-79 (NFR-21) are **Blocked**, and emulation is noted.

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
