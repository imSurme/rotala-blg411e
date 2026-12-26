# Software Engineering — Test Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan (150220115), İbrahim Mert Sürme (150220052), Celil Aslan (150210703), Mustafa Çağşak (150220060), Hikmet Gültekin (150220321) |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-27 |
| **Document version** | 1.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-12-21 | Celil Aslan | All | Added | Skeleton and first text |
| 0.2 | 2026-12-21 | Celil Aslan | All | Updated | Worked example |
| 0.3 | 2026-12-22 | Celil Aslan | §2, §3.1 | Added, updated | Traceability matrix, code structure, account cases and security tests |
| 0.4 | 2026-12-22 | İbrahim Mert Sürme | §2.3, §3.1 | Added | Cases of UC-03, UC-05 and UC-13; SEC-10–SEC-14 |
| 0.5 | 2026-12-22 | Mustafa Çağşak | §2.3, §2.4.2, §3.2, §3.3 | Added | Cases of UC-08, unit tests, test doubles, white-box example, performance and load plans |
| 0.6 | 2026-12-23 | Hikmet Gültekin | §2.3, §3.1 | Added | Cases of UC-04 and NFR-19–NFR-21; SEC-15–SEC-17 |
| 0.7 | 2026-12-23 | Celil Aslan | §1, §2, §3.1 | Updated | Aligned with `main`; IT-13 |
| 0.8 | 2026-12-23 | Deniz İnan Doğan | §2.2, §2.3, §3.4 | Added | Cases of UC-06, UC-07, UC-09, UC-10 and UC-12; acceptance plan |
| 0.9 | 2026-12-24 | Celil Aslan | All but §4 | Updated | Cases of UC-14 and late features |
| 0.10 | 2026-12-25 | Celil Aslan | §1, §2 | Updated | Aligned with `v1.0.0` |
| 1.0 | 2026-12-26 | Celil Aslan | All | Added, updated | Results on `v1.0.0`; non-functional requirements traced; a test for every class and boundary value |

---

## 1. Introduction

Rotala plans day-by-day trips in Istanbul. A large language model (LLM) selects, orders and explains places from Rotala's own database; deterministic code checks and repairs the route against opening hours, fees, travel times and the budget. This document plans the tests of the agreed requirements and reports their results.

The build under test is the release `v1.0.0`, tagged on `main` at the Code Freeze on 24 December 2026. Section 4 reports only results observed on it: **Not run** marks a test not executed, **Blocked** one that could not run, with the reason.

The IDs `FR-`, `NFR-`, `BR-`, `UC-` and `EI-` come from the Requirements Specification v1.27, `CMP-` from the Design Specification v1.0, `R-` from the Project Plan and `Q-` from `docs/QUESTIONS.md`. Test IDs are `UNIT-##` (unit test modules), `IT-##` (integration areas), `BB-##` (black-box cases), `SEC-##`, `PERF-##`, `LOAD-##` and `UAT-##` (additional tests). Each execution is a run, `RUN-##`; a retest gets a new one.

The techniques follow the slides of weeks 11–12, Schach (Ch. 6) and Pressman and Maxim (Ch. 19–21).

---

## 2. Test Plan

### 2.1 Testing Strategy

**Selected strategy:** incremental **sandwich integration** with test-first unit tests (test-driven development), regression testing of every change in continuous integration (CI), and system tests on the release build.

**Rationale:** The data model and the route engine carry every route and had to be tested first; the pages show design faults first and could not wait for the backend. Sandwich integration serves both and, unlike big-bang integration, shows which added part causes a fault. The backend, which holds the operations, went bottom-up, driven by pytest and, for the API, FastAPI's `TestClient`: data model (CMP-08), then place data, accounts, route engine and candidate selection (CMP-07, CMP-02, CMP-05, CMP-03), then generation, saved routes and edits (CMP-04, CMP-06). The web app (CMP-01), which controls the flow, went top-down with stubs of the API. Between them, contract tests keep the web app's API types equal to the backend's OpenAPI description (R-05); some end-to-end tests and the Compose smoke test use the real API.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | Functions and classes of CMP-01–CMP-08, API entry point, shared support | pytest with hand-written fakes installed by `monkeypatch`; Vitest with jsdom, Testing Library and stubbed `fetch` | Module and tests in a pull request | All unit tests pass in CI |
| Integration | API endpoints, SQL queries, schema rules, migrations, data loader (IT-01–IT-13) | PostgreSQL 17 with PostGIS 3.6; scripted LLM, fake routing client; Google and transit calls blocked | Migrations apply to an empty database | All integration tests pass in CI |
| System | Main flow in a browser; composed system; deployed system | Playwright in Chromium (360, 1366 and 1920 px wide), Firefox and WebKit (1366 px) against the Compose API, partly with fixed answers, once with a scripted LLM; staging on Render and Neon with the real LLM and routing service | `v1.0.0` tagged; staging deployed from it and warmed up | End-to-end tests pass with no serious or critical accessibility violation (axe); the manual checks of NFR-20 and NFR-21 and the criteria of §3 are met |

CI runs on every pull request and push to `main`: backend (lint, format, migrations, pytest), frontend (type check, lint, unit tests, build), gitleaks and the Compose smoke test. It requires 80% combined statement and branch coverage of `backend/app` and `data/scripts` (NFR-22: 80% of the lines). A merge needs all four jobs and a teammate's approval.

- **Order on `v1.0.0`:** unit, integration and scenario tests; browser and load tests on Compose; the others on staging.
- **Test data:** each pytest session creates and drops its own `*_test` database; integration tests roll back or delete their rows, end-to-end tests delete their account (FR-17).
- **After a change:** a defect becomes a GitHub issue, and its fix adds a test that failed before. CI repeats all its tests; affected tests outside CI get a new run.

### 2.2 Test Subjects

The test subjects are the Design Specification's eight components and their shared code.

| ID | Component | Code under test | Tests | Main requirements |
|---|---|---|---|---|
| CMP-01 | Web app | `frontend/src/` | Unit (Vitest); end-to-end | FR-13, FR-18–FR-21, FR-44, FR-48, FR-54–FR-58, FR-69–FR-81 (display), NFR-16, NFR-18–NFR-21, NFR-31 |
| CMP-02 | Accounts and administration | `auth/`, `admin/`, `account/`, `../manage.py` | Unit; IT-01, IT-02 | FR-08–FR-12, FR-14–FR-17, FR-65, FR-66, FR-71–FR-78, NFR-07–NFR-11 |
| CMP-03 | Candidate selection and place search | `candidates/`, `places/`, `geo/` | Unit; IT-03 | FR-22, FR-23, FR-52 |
| CMP-04 | Route generation and text edits | `generation/`, `llm/`, `text_edits/`, `explanations/`, `weather/` | Unit; IT-04, IT-05 | FR-18, FR-19, FR-24–FR-29, FR-45–FR-49, FR-79, NFR-14, NFR-15 |
| CMP-05 | Route engine | `route_engine/`, `route_paths/` | Unit; IT-06, IT-08 | FR-30–FR-43, FR-69 (timeline), FR-70, FR-80, NFR-28 |
| CMP-06 | Saved routes and manual edits | `saved_routes/`, `manual_edits/`, `meals/`, `transit/`, `community/` | Unit; IT-07, IT-08, IT-13 | FR-37 (dishes), FR-43 (after manual edits), FR-50–FR-53, FR-55, FR-59–FR-64, FR-67, FR-68, FR-69 (suggestions), FR-81 |
| CMP-07 | Place data pipeline | `data/scripts/` | Unit; IT-09 | FR-01–FR-07, NFR-30 |
| CMP-08 | Data model | `models/`, `db/`, `backend/migrations/` | Unit; IT-09, IT-10 | Storage rules of FR-01, FR-63 (route version) and BR-09; NFR-27 |
| – | API entry point and shared support | `main.py`, `api/`, `core/`, `schemas/` | Unit; IT-11 | FR-63 (stale version rejected), NFR-04, NFR-10, NFR-23, NFR-32 |
| – | Test tooling | `scripts/`, `backend/scripts/` | Unit; IT-12 | None; produces evidence for §4 |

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

Paths are relative to `tests/integration/backend/`; brackets count test files.

Scenario tests (`tests/acceptance/`) and end-to-end tests (`tests/e2e/`) implement black-box cases. External services (LLM providers, routing, Google, transit, Overpass, Wikidata, weather and maps) are not test subjects; only staging uses the real LLM and routing service.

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
| UC-08 | FR-30–FR-43 | IT-06 | BB-100–BB-107, BB-121, BB-123–BB-126 |
| UC-09 | FR-01, FR-02, FR-04, FR-06, FR-65 | IT-09 | BB-58–BB-62, BB-116 |
| UC-10 | FR-03, FR-05, FR-07 | – | BB-63–BB-68, BB-116 |
| UC-11 | FR-16, FR-60, FR-65, FR-66 | IT-02, IT-08 | BB-93–BB-97 |
| UC-12 | FR-67, FR-68 | IT-13 | BB-69, BB-110–BB-114 |
| UC-13 | FR-69 | IT-08 | BB-24–BB-27 |
| UC-14 | FR-05, FR-70 | IT-05, IT-06 | BB-28–BB-36 |
| UC-02–UC-07 | None; NFR-20, NFR-21 | – | BB-78, BB-79 |

Every functional requirement has a black-box case (`docs/test/black-box-coverage.md`); `docs/test/requirement-matrix.md` lists all tests that name a requirement. Known gap: of the 104 Gherkin scenarios, 38 have a scenario test for the API's part only and 10 have none (`check_traceability` lists them); other tests cover all but parts of four.

Other non-functional requirements: §3 tests NFR-01–NFR-03, NFR-12, NFR-13 and NFR-17. IT-04, IT-05, IT-07 and IT-08 make a change fail midway (NFR-05). IT-11 and CI's Compose smoke test check the local system, `warm_up.py` and `smoke_staging.py` the deployed one (NFR-06, NFR-25). The CI gate checks NFR-22, reviews and `check_traceability` NFR-24. IT-04 tests usage log and quota limits (NFR-26), UNIT-77 and UNIT-136 map credit and tile address (NFR-29).

### 2.3 Black Box Testing

#### 2.3.1 Equivalence Partitioning

**Accounts and administration**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| New password | NFR-08, NFR-09, FR-10, FR-76 | V1: 8–128 characters | I1: missing; I2: not text; I3: under 8; I4: over 128; I5: common | 7/8/9; 127/128/129 |
| E-mail | FR-10, BR-09 | V1: valid, new, up to 254 characters | I1: missing; I2: not text; I3: wrong format; I4: over 254; I5: has an account | 253/254/255 |
| Other fields | FR-09, NFR-12 | V1: none | I1: `role`; I2: any other |  |
| Credentials | FR-11, FR-12 | V1: match an active account | I1: missing; I2: not text; I3: empty; I4: too long; I5: no account; I6: wrong password; I7: deactivated account | 0/1/2; e-mail 253/254/255, password 127/128/129 |
| Failed logins, same account and IP address | NFR-11 | V1: 0–9 in 15 minutes | I1: 10 or more | 9/10/11 |
| Access token | FR-11, FR-14, NFR-10 | V1: ours, under 60 minutes old | I1: missing; I2: altered or foreign; I3: 60 minutes or older; I4: account deleted or deactivated; I5: password changed since | 59/60/61 minutes |
| Role | FR-16 | V1: `admin` | I1: `traveler` |  |
| Current password | FR-17, FR-76 | V1: right | I1: missing; I2: not text; I3: empty; I4: over 128; I5: wrong | 0/1/2; 127/128/129 |

In all tables the classes of an input cover every value and are disjoint: the first invalid class that fits counts, otherwise the first valid one. Unordered inputs have no boundary values.

**Trip planning, text edits, transit and museum card**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Start date | FR-19, Q-80 | V1: from today (Istanbul) | I1: missing; I2: wrong type; I3: wrong format; I4: past; I5: trip ends after 9999-12-31 | Yesterday, today, tomorrow; 7 days from 9999-12-24/25/26 |
| Days | FR-19, FR-45 | V1: 1–7 | I1: missing; I2: wrong type; I3: under 1; I4: over 7 | 0/1/2; 6/7/8 |
| Budget in Turkish lira (TL) | FR-19 | V1: 0.01–99,999,999.99 | I1: missing; I2: not an amount; I3: 0 or less; I4: more | −0.01/0/0.01; 99,999,999.98/99,999,999.99/100,000,000 |
| Interests | FR-19 | V1: 1–8 | I1: none; I2: anything else | 0/1/2; 7/8 of 8 |
| Budget level, pace | FR-18 | V1: listed | I1: missing; I2: anything else |  |
| Visitor type, transport | FR-18, FR-69 | V1: listed; V2: missing | I1: anything else |  |
| Accommodation | FR-19 | V1: in Istanbul; V2: none | I1: not a point; I2: elsewhere |  |
| Its name | FR-18, BR-09 | V1: 1–200 characters; V2: none | I1: not text; I2: empty; I3: over 200; I4: NUL character | 0/1/2; 199/200/201 |
| Matching places | FR-22 | V1: days–60, all used; V2: over 60 | I1: fewer than days | 2/3/4 (3 days); 59/60/61 |
| Places of one district | FR-22 | V1: up to 20; V2: over 20, no others left | I1: over 20, others left | 19/20/21 |
| Place on an island | FR-22 | V1: accommodation on an island; V2: required place | I1: neither |  |
| Chosen places | FR-41, FR-79 | V1: 1–10; V2: none | I1: invalid ID; I2: over 10; I3: unknown; I4: inactive or closed: left out | Count 0/1/2; 9/10/11 |
| LLM answer | FR-24, FR-25 | V1: right format, trip's days, candidates once, 1–13 daily | I1: wrong format; I2: other days; I3: not a candidate; I4: repeated place; I5: over 13 daily; I6: day without visits | 0/1/2; 12/13/14 |
| Its explanations | FR-24, BR-09 | V1: 1–200 characters | I1: missing; I2: empty; I3: over 200; I4: NUL | 0/1/2; 199/200/201 |
| Used today | FR-29 | V1: under 5 plans, 50 edits, 30 translations | I1: limit reached | 3/4/5; 48/49/50; 28/29/30 |
| Edit request | FR-45, FR-46 | V1: change without a conflict; V2: with one, to confirm; V3: question | I1: unclear; I2: unsupported; I3: unknown place |  |
| Its text | NFR-12 | V1: 1–1,000 characters (our limit) | I1: missing; I2: not text; I3: empty; I4: over 1,000; I5: NUL | 0/1/2; 999/1000/1001 |
| Walking limit | BR-13 | V1: 0–20 minutes | I1: under 0; I2: over 20 | −1/0/1; 19/20/21 |
| Route version | FR-63 | V1: stored (v) | I1: missing; I2: not an integer; I3: under 1; I4: any other | 0/1/2; v−1/v/v+1 |
| Transit answer | FR-69 | V1: a ride | I1: no connection; I2: walking as fast; I3: limit reached; I4: no answer |  |
| Museum card | FR-70 | V1: the only way into a museum; V2: cheaper than the tickets; V3: neither | I1: no official price | Tickets 1,999.99/2,000/2,000.01 TL, card 2,000 |
| Entry with the card | FR-70 | V1: before 19:00, by the last entry | I1: from 19:00; I2: after the last entry | 18:59/19:00/19:01; 18:44/18:45/18:46 (last entry 18:45) |
| Trip days, MuseumPass | FR-70 | V1: 1–5; V2: 6–7, best start day | – | 5/6/7 |

The upper limits of date and budget are technical. 30 matching places are no boundary: fewer are all used (FR-22). Places of an invalid district or island class are left out.

**Route view in the browser**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Route | FR-14, FR-15 | V1: own | I1: no login; I2: any other |  |
| Place | FR-60 | V1: active | I1: inactive |  |
| Map tiles | FR-56 | V1: some load | I1: none | 0/1/2 |
| Way along the streets | FR-80 | V1: found | I1: leg estimated; I2: service fails; I3: none found |  |
| Mark "visited" | FR-81 | V1: visit of the route | I1: invalid ID; I2: other place |  |
| Explanations | FR-24 | V1: in the page's language; V2: translated into it | I1: neither |  |
| Link | NFR-12 | V1: `http(s)`; V2: none | I1: other |  |
| Width (px) | NFR-19 | V1: 360–1920 | – | 360, 1920 |
| Browser | NFR-21 | V1: Chrome, Edge, Firefox, Safari; Chrome on Android, Safari on iOS | – |  |

No requirement covers other widths and browsers.

**Manual edits, saved routes and place data**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Visits/day after the edit | FR-50, FR-52, BR-04 | V1: 1–13 | I1: 0; I2: 14+ | 0/1/2; 12/13/14 |
| Visit to move or remove | FR-50, FR-51 | V1: in the route | I1: invalid ID; I2: not in the route |  |
| Move | FR-51 | V1: up or down | I1: other word; I2: first visit up, last down |  |
| Place to add | FR-52 | V1: active, not in the route | I1: missing; I2: invalid ID; I3: unknown or inactive; I4: already in the route |  |
| Its day | FR-52 | V1: 1–d (d: trip days) | I1: missing; I2: wrong type; I3: any other | 0/1/2; d−1/d/d+1 |
| End of the edited day | Q-69 | V1: up to 48:00 | I1: later | 47:59/48:00/48:01 |
| Place search | FR-52 | V1: area; V2: other name or category, a match; V3: no match | I1: neither; I2: both; I3: unknown category |  |
| Search limit | FR-52 | V1: 1–20 (our limit) | I1: not an integer; I2: under 1; I3: over 20 | 0/1/2; 19/20/21 |
| Route title | FR-59, FR-61, BR-09 | V1: 1–200 characters | I1: missing; I2: not text; I3: over 200; I4: NUL; I5: nothing visible | 0/1/2; 199/200/201 |
| Draft's age | FR-64, BR-07 | V1: under 7 days | I1: 7 days or older | 7 days − 1 µs/7 days/7 days + 1 µs |
| Place record | FR-01, FR-02, BR-09 | V1: in Istanbul, known category, named | I1: outside Istanbul; I2: unknown category; I3: no name | Name 0/1/2, 199/200/201 |
| Collection report | FR-06 | V1: complete | I1: incomplete or missing |  |
| Verified value | FR-03, FR-05, FR-07 | V1: official URL and date | I1: one missing; I2: Google URL |  |
| Synthetic fee | FR-05 | V1: above 0 | I1: non-museum; I2: 0 or less; I3: with a source or date | −0.01/0/0.01 |
| Visit time (minutes) | FR-01 | V1: 1–32767 | I1: not an integer; I2: any other | 0/1/2; 32766/32767/32768 |
| Google match | FR-07 | V1: within 300 m | I1: farther | 299/300/301 |
| Rating | FR-67 | V1: 1–5 | I1: missing; I2: not an integer; I3: under 1; I4: over 5 | 0/1/2; 4/5/6 |
| Comment | FR-67, NFR-12 | V1: 1–1,000 characters; V2: none | I1: not text; I2: over 1,000; I3: NUL | 0/1/2; 999/1000/1001 |
| Review | FR-67, FR-68, Q-98 | V1: anyone reads; V2: traveler writes; V3: reads or deletes their own | I1: guest writes or deletes; I2: extra field; I3: unknown or inactive place, public read or write; I4: deletes without having one |  |

The loader cuts longer names to 200 characters. A synthetic fee is our estimate for an unpriced museum.

**Validation and repair**

| Input | Rule | Valid classes | Invalid classes | Boundary values |
|---|---|---|---|---|
| Visit times | FR-34, BR-02 | V1: inside one interval, by the last entry | I1: no hours known; I2: closed that day; I3: before opening; I4: after the last entry; I5: past a closing | Arrival 8:59/9:00/9:01, 15:59/16:00/16:01 (last entry); departure 16:44/16:45/16:46 |
| Minutes of visits and travel | FR-36, BR-11 | V1: up to the pace's limit | I1: more | Relaxed 299/300/301; normal 419/420/421; intensive 479/480/481 |
| End of the day | FR-36, BR-11 | V1: up to 22:00 | I1: later | 21:59/22:00/22:01 |
| Start of a meal | FR-37, BR-11 | V1: lunch by 14:00, dinner by 20:00 | I1: later | 13:59/14:00/14:01; 19:59/20:00/20:01 |
| Known costs, 1,050 TL | FR-35 | V1: up to the budget | I1: over it | Budget 1,049.99/1,050/1,050.01 |
| Fees of the visits | FR-35 | V1: all known | I1: any unknown | 0/1 unknown |
| Walk of a leg | FR-33 | V1: up to 20 minutes | I1: more (drive) | 19/20/21 |

Here an invalid class gives a warning or a drive.

#### 2.3.2 Black Box Test Cases

**Accounts and administration**

| ID | Flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| **UC-01** |  |  |  |  |  |
| BB-80 | A2 | Password I3 | 7 characters | 422 on `password`; no account | `test_register.py::test_register_password_of_7…[7]` |
| BB-81 | main | All V1 | New e-mail, valid password | 201; role `traveler`; token | `test_SC01_a_guest_registers_and_is_logged…` |
| BB-82 | A1 | E-mail I5 | `ELENA@example.com`, already registered | 422 on `email`; one account | `test_register.py::test_register_duplicate…[ELENA@example.com]` |
| BB-83 | A2 | E-mail I3 | `elena.example.com` | 422 on `email` | `test_register.py::test_register_invalid_email…` |
| BB-84 | A2 | Password I5 | `Password123` | 422 on `password`; no account | `test_register.py::test_register_common…[Password123]` |
| BB-85 | A3 | Other I1 | `"role": "admin"` | 422; no account | `test_register.py::test_register_with_an_extra…[role-admin]` |
| BB-86 | E1, UC-02 E1 |  | API unavailable | Message of E1 on both forms | `AuthPage.test.tsx::on "Register"…`, `AuthPage.test.tsx::on "Log…` |
| **UC-02** |  |  |  |  |  |
| BB-87 | main | Credentials V1 | Right password | 200; token for 60 minutes | `test_login.py::test_login_returns_a_token_valid…` |
| BB-88 | main |  | "Log out" | Token gone; login page | `App.test.tsx::logs out: the…` |
| BB-89 | A1 | Credentials I5; I6 | One wrong value | The same 401 | `test_login.py::test_unknown_email_and_wrong…` |
| BB-90 | A2 | Failed logins I1 | 11th attempt | 429, `Retry-After: 900` | `test_login_throttling.py::test_the_eleventh…` |
| BB-91 | A3 | Token I3 | 60; 61 minutes old | Rejected; draft and entered trip still there after a new login | `test_tokens.py::test_token_rejected_from_60…`, `test_SC04_an_access_token_expires_after_60_minutes`, `App.test.tsx::keeps the entered…` |
| BB-92 | A4 | Current password V1 | Delete the account | Account, routes gone; token 401 | `test_SC04_deleting_the_account_deletes…` |
| BB-98 | A5 | Token V1 | Next trip, places, limits, favorites, reviews, preferences, download; list fails | Own data only, no password hash; "Log out" works | `accountTrips.test.tsx::shows the…`, `test_SC04_the_account_page_shows_each_place…`, `test_SC04_the_account_page_shows_what…`, `test_SC04_a_favorite…`, `test_SC04_the_account_page_lists_only…`, `test_SC04_trip_preferences_are_kept_for_the_next…`, `test_SC04_a_traveler_downloads_their_own_data`, `accountTrips.test.tsx::still logs…` |
| BB-99 | A6 | Current password V1, I5; new password I3–I5; token I5 | Each alone | New token, older ones 401; otherwise 422, nothing changes | `test_password_change.py::test_a_change_logs_out…`, `test_password_change.py::test_a_wrong_current…`, `test_password_change.py::test_the_new_password_follows…` |
| **UC-11** |  |  |  |  |  |
| BB-93 | main | Role V1 | Deactivate "Museum B" | Not planned; `PLACE_INACTIVE` on the saved route | `test_SC07_a_deactivated_place_is_no_longer_planned` |
| BB-94 | main | Role V1 | Usage, 1–3 December | Totals per day | `test_llm_usage_api.py::test_an_administrator_sees…` |
| BB-95 | A1 | Role V1 | Find and reactivate a place | Listed; active again | `test_admin_places_api.py::test_the_list_shows…`, `test_admin_places_api.py::test_an_administrator_reactivates…` |
| BB-96 | A2 | Role V1 | Days without requests | 0 requests per day | `test_llm_usage_api.py::test_a_range_without_calls…` |
| BB-97 | E1 | Role I1 | Same operations | 403; nothing changes | `test_SC07_a_traveler_cannot_use_administrator…` |

In all tables, an invalid case changes one input; a case without classes checks a behavior. `test_SC##` tests are in `tests/acceptance/`; “…” cuts a long name, given in full in `docs/test/results.md`. `docs/test/class-coverage.md` names a test for every class and boundary value.

**Trip planning, text edits, transit and museum card**

| ID | Flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| **UC-03** |  |  |  |  |  |
| BB-01 | main | All V1 | 3-day trip | Sent once, progress shown; draft of candidates, explained | `TripForm.test.tsx::shows progress…`, `test_SC01_elena_gets_a_3_day_route_made_only…` |
| BB-02 | A1 | Date I4, days I3–I4, budget I3, interests I1, accommodation I2 | Each alone | 422 on the field; form kept | `test_SC05_an_invalid_trip_request_is_rejected…`, `TripForm.test.tsx::keeps the…` |
| BB-03 | A2 | Places V1, V2 | 14; 70 | 14; 60 used | `unit/backend/test_candidates.py::test_ranking_fewer…`, `integration/backend/test_candidates.py::test_select_candidates_ranks…` |
| BB-04 | A3 | Places I1 | 2 places for 3 days | 422, advice | `test_SC01_fewer_matching_places_than_trip_days…` |
| BB-05 | A4 | Answer I5 | 14-visit day | Asked again | `test_SC01_an_llm_day_with_more_than_13_visits…` |
| BB-06 | A5 |  | Model rate-limited | Fallback's route; calls logged without text | `test_SC08_the_fallback_provider_is_used…`, `test_llm_client.py::test_record_has_no_text…` |
| BB-07 | A6 | Answer I3 | Three times | Own order, notice | `test_SC08_invalid_llm_answers_are_retried…` |
| BB-08 | A7 | Used V1, I1 | 3/4/5 plans used | 429 at 5 | `test_generation_api.py::test_the_5th_generation…` |
| BB-09 | E1 |  | Database fails | 503; no draft | `test_generation_api.py::test_a_database_error_after…` |
| BB-37 | main, A1 | Chosen V1, I1–I3 | A market found by name; 11, "x", unknown place | Planned; 422 | `test_SC01_a_place_found_by_name_is_part…`, `test_generation_required_places.py::test_wrong_places…` |
| BB-38 | main | District V2, I1 | 25 places in Fatih | 20 used; 25 if no others are left | `integration/backend/test_candidates.py::test_select_candidates_caps…` |
| BB-39 | main | Island V1, I1 | Church on an island | Candidate only with an island accommodation | `unit/backend/test_candidates.py::test_rank_and_select_candidates_excludes…` |
| **UC-05** |  |  |  |  |  |
| BB-10 | main | Request V1 | 2,600 TL without Galata Tower; a move | Applied, changes listed | `test_SC02_caner_lowers_the_budget_and_removes…`, `test_SC02_caner_moves_a_place_to_another_day`, `TextEditor.test.tsx::keeps the original…` |
| BB-11 | main | Request V2 | Start at 14:00 | Confirmed first | `test_SC02_a_change_that_meets_a_closed_place…` |
| BB-12 | main | Request V3 | Galata Tower's hours | Stored hours | `test_SC02_a_question_is_answered_with_the_opening…` |
| BB-13 | main | Walking V1, I2 | 19/20/21 | 21 ignored | `test_llm_edit_parser.py::test_walking_limit_of_20…` |
| BB-14 | main | Used V1, I1 | 48/49/50 edits used | 429 at 50 | `test_text_edit_api.py::test_the_50th_text_edit…` |
| BB-15 | A1 | Request I1 | “make it cheaper” | Question | `test_SC02_an_unclear_request_gets_a_clarification…` |
| BB-16 | A2 | Request I2 | Hotel booking | Supported changes listed | `test_llm_edit_parser.py::test_unsupported_and…` |
| BB-17 | A3 | Request I3 | Eiffel Tower | Rejected | `test_llm_edit_parser.py::test_place_not_in…` |
| BB-18 | A4 | Days I3–I4 | 0; 8 | Rejected | `test_llm_edit_parser.py::test_days_outside_1_to_7…` |
| BB-19 | A5 | Budget V1 | 1,000 | Applied; warning | `test_text_edit_api.py::test_a_budget_below…` |
| BB-20 | A6 | Request V1 | In Turkish | Applied, or asked back in Turkish | `test_SC02_an_edit_request_in_turkish_is_understood`, `test_text_edit_api.py::test_a_question_of_the_parser…` |
| BB-21 | A7 | Version V1 | Undo | Earlier plan | `test_SC02_caner_undoes_the_last_assistant_edit` |
| BB-22 | E1 | Version I4 | Any edit | 409 | `test_text_edit_api.py::test_another_version…` |
| BB-23 | E2 |  | Models fail | 503 | `test_text_edit_api.py::test_no_provider_gives_503…` |
| BB-122 | main | Request V1 | Slower pace; one visit marked as visited | It stays on its day | `test_apply_without_llm.py::test_a_slower_pace…` |
| **UC-13** |  |  |  |  |  |
| BB-24 | main | Transit V1 | Tram T1 | Line, stops | `test_SC11_a_leg_gets_a_public_transport…` |
| BB-25 | A1 | Transit I1–I4 | Each alone | Reason shown | `test_SC11_a_leg_without_a_suggestion_says_why` |
| BB-26 | A2 | Transit V1 | Asked twice | One request | `test_SC11_a_leg_asked_for_a_short_time_before…` |
| BB-27 | E1 |  | Source fails | One message | `test_SC11_public_transport_information_is_not…` |
| **UC-14** |  |  |  |  |  |
| BB-28 | main | Card V2 | Tickets 2,400 TL, card 2,000 | Card; saving 400 | `test_SC09_a_museum_card_is_chosen…` |
| BB-29 | A1 | Card V3 | Two museums, 1,700 or 2,000 TL; card 2,000 | Tickets; both sums | `test_SC09_single_tickets_are_kept_when_the_card…` |
| BB-30 | main, A1 | Card V2, V3 | One museum, 200, 300 or 2,250 TL; card 300 | Card only at 2,250; otherwise no comparison | `test_SC09_a_card_for_one_covered_museum_is_used…` |
| BB-31 | A2 | Card V1 | Two card-only museums, one other | One card for all; no saving claimed | `test_SC09_a_museum_that_opens_only…` |
| BB-32 | A3 | Entry I1 | Card-only visit at 19:00 | "At least"; others still compared | `test_SC09_a_card_only_visit_without…[at 19:00]`, `test_SC09_a_late_card_only_visit_does_not_hide…` |
| BB-33 | A4 | Trip days V2 | 7 days, dearest museums on day 7 | Card from day 7; earlier ticket kept | `test_SC09_the_museumpass_starts_on_its_best_day…` |
| BB-34 | E1 | Card I1 | Card-only visit | No card; "at least" | `test_SC09_a_card_only_visit…[no official price]` |
| BB-35 | main |  | Palace tickets | Second museum free; Hagia Irene only on the same day | `test_SC09_a_palace_ticket_pays_for_its_second…`, `test_SC09_the_ticket_of_topkapi_palace_pays…` |
| BB-36 | main | Card V2 | Route page | Saving and card purchase, also in Turkish | `journey.spec.ts::the museum…` |

UC-03 E2 is BB-91; the traveler then sends the trip again. Museum cards (`ADMISSION_PRICING_ENABLED`) are on in tests and on staging.

**Route view in the browser**

| ID | Flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| **UC-04** |  |  |  |  |  |
| BB-70 | main | All V1 | Stored route | Dates, totals, budget left; warnings as text | `RouteView.test.tsx::shows the route…`, `RouteView.test.tsx::shows every…` |
| BB-71 | main | All V1 | Another day, a marker | Pins in order; marker selects its visit | `journey.spec.ts::seven dates…` |
| BB-72 | main | Link I1 | Visit details | Hours, fee; no link | `Experience.test.tsx::loads visit…` |
| BB-73 | A1 | Place I1 | Day 2 | "Currently not available" | `RouteView.test.tsx::switches days…` |
| BB-74 | A2 | Tiles I1 | No tiles | List works; map credit stays | `RouteView.test.tsx::keeps the…`, `RouteMap.test.tsx::says when…` |
| BB-75 | A3 | Width V1 | 360, 1366, 1920 | No sideways scrolling | `journey.spec.ts::plan, move…` |
| BB-76 | E1 | Route I2 | 404 | "Route not found" | `RouteView.test.tsx::says "Route…` |
| BB-77 | E2 | Route I1 | Session ended | Login, then the route | `App.test.tsx::asks for a login…`, `test_protected_endpoints.py::test_every_other_api_v1_endpoint_answers…` |
| BB-115 | main, A4 | Way V1, I2 | Way found; service fails | Its points; otherwise a straight line | `test_route_paths_api.py::test_a_day_gets_the_ways…`, `test_route_paths_api.py::test_a_failing_service…` |
| BB-117 | A5 | Mark V1, I1, I2 | Mark; other device; other place | Shown there, version unchanged; 404 or 422 | `test_SC04_a_place_marked_as_visited_on_the_phone…`, `test_visited_places_api.py::test_only_a_visit…` |
| BB-118 | A6 | Explanations V2, I1 | English route in Turkish; model fails | Translated by one request, stored; original stays | `test_SC01_the_explanations_are_shown…`, `test_explanation_language_api.py::test_a_failing_llm…` |
| BB-119 | A6 | Used V1, I1 | 28/29/30 translations used | At 30 no request; original stays | `test_explanation_language_api.py::test_the_30th…` |
| **UC-02–UC-07** |  |  |  |  |  |
| BB-78 | main |  | Keyboard only | Focus always visible; missing fields named; trip planned, changed, saved, reopened | `keyboard.spec.ts::the login…`, `keyboard.spec.ts::the main…` |
| BB-79 | main | Browser V1 | Main flow in all six browsers | Works | `real_api.spec.ts`, `keyboard.spec.ts` in installed browsers; Safari, phones by hand |

**Manual edits, saved routes and place data**

| ID | Flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| **UC-06** |  |  |  |  |  |
| BB-40 | main, A1 | Target V1, move V1 | Move up | Order kept, warning | `test_SC03_moving_a_visit_up_keeps_the_travelers…` |
| BB-41 | main | Visit V1, I2 | 13th; 14th visit | Added; 422 | `test_add_visit_api.py::test_a_13th_visit…` |
| BB-42 | E3 (design, Q-69) | End I1 | Day would end after 48:00 | 422 | `test_edit_recalculation.py::test_an_edit_that…` |
| BB-43 | A2 | Search V3 | Unmatched query | Empty list | `test_place_search_api.py::test_no_match_gives…` |
| BB-44 | A3 | Move I2 | First visit up; last down | Buttons disabled; 422 `cannot_move` | `Experience.test.tsx::cannot move…`, `test_move_visit_api.py::test_the_first_visit…` |
| BB-45 | main, A4 | Visit V1, I1 | One of several; last visit | Gone; 422 `last_visit_of_day` | `test_remove_visit_api.py::test_a_removed_visit…`, `test_SC03_the_api_rejects_removing_the_last_visit…` |
| BB-46 | E1 | Version I4 | Wrong version | 409 | `test_edit_access.py::test_an_edit_based…` |
| BB-47 | E2 | Move V1 | Routing fails | Stored, estimated | `test_edit_routing.py::test_an_edit_is_stored_once…` |
| BB-120 | main | Search V1 | "galata" | The tower first, then places of the area | `test_place_search_api.py::test_an_area_gives…` |
| **UC-07** |  |  |  |  |  |
| BB-48 | main | Title V1 | Title of 1; 200 characters | Saved, version 2 | `test_saved_routes_api.py::test_titles_of_1_and…` |
| BB-49 | main | Route V1 | List, then open | Listed, same stops | `test_SC04_elena_saves_her_route_and_opens…` |
| BB-50 | A1 | Title I1–I5 | Each alone | 422 | `test_saved_routes_api.py::test_an_invalid_change…` |
| BB-51 | A2 | Route V1 | No routes | Empty lists | `test_saved_routes_api.py::test_a_traveler_without…` |
| BB-52 | A3 | Title V1 | New title | Renamed | `test_saved_routes_api.py::test_renaming_a_saved…` |
| BB-53 | A4 | Route V1 | Confirm; cancel | Deleted; kept | `test_SC04_confirming_the_deletion_deletes_a_saved…`, `MyRoutesPage.test.tsx::keeps a…` |
| BB-54 | A5 | Route V1 | Edit a saved route | Stored at once, next version | `test_edit_recalculation.py::test_each_edit…` |
| BB-55 | E1 | Version I4 | Wrong version | 409 | `test_saved_routes_api.py::test_a_change_based…` |
| BB-56 | E2 | Route I2 | Another user's route | 404 | `test_saved_routes_api.py::test_a_route_of_another…` |
| BB-57 | post | Draft V1, I1 | 7 days − 1 µs; 7 days old | Kept; deleted | `test_draft_cleanup.py::test_drafts_unchanged…` |
| **UC-09** |  |  |  |  |  |
| BB-58 | main | Report V1 | Complete run without a stored place | Place inactive | `test_SC06_place_missing_from_complete_run…` |
| BB-59 | A1 | Report I1 | Incomplete report | Kept active | `test_SC06_place_missing_from_incomplete_run_stays…` |
| BB-60 | A2 | Record I2 | Unknown category | Not loaded; its category stays active | `data/test_load_places.py::test_load_places_to_db_skips…` |
| BB-61 | A3 | Record V1 | Repeat load | No duplicates | `test_SC06_loading_same_data_twice_creates…` |
| BB-62 | E1 | Record V1 | Database stops during the load | No place stored | By hand (`RUN-10`) |
| BB-116 | main, UC-10 main | Record V1, verified V1 | Full load, then queries (FR-01–FR-03) | 300 or more complete active places in all categories; top-100 hours and fees with source and date, or marked unverified | By hand (`RUN-11`); `test_SC06_top_100_places_and_active…`, `test_clean_places.py::test_processed_cleaned…` |
| **UC-10** |  |  |  |  |  |
| BB-63 | main | Match V1 | Google check | Differences listed; nothing of Google stored | `test_SC06_google_check_lists_differences_without…` |
| BB-64 | A1 | Synthetic fee V1 | Unpriced museum | Synthetic fees | `test_verified_places.py::test_all_active_museums…` |
| BB-65 | A2 | Match V1 | Quota ends (429) | Unchecked places listed | `test_check_google_places.py::test_check_places_stops…` |
| BB-66 | A3 |  | Closed venues | Inactive | `test_clean_places.py::test_processed_cleaned…` |
| BB-67 | A4 |  | No official hours | OpenStreetMap value, category default or `unknown`, never verified | `test_verified_places.py::test_verified_entries…`, `test_clean_places.py::test_clean_places_marks…` |
| BB-68 | E1 | Verified I1–I2, synthetic fee I1–I3, visit time I1–I2 | Each alone | Data run stops | `test_verified_places.py::test_apply_verified…`, `test_verified_places.py::test_a_synthetic_fee_has…` |
| **UC-12** |  |  |  |  |  |
| BB-69 | main | Review V1 | Guest reads | Reviews, average 4.5 | `test_SC10_anyone_can_read_reviews` |
| BB-110 | A1 | Review I1 | Guest writes | 401, none stored | `test_SC10_writing_a_review_needs_a_login` |
| BB-111 | A2, A3, post | Rating I2–I4, comment V1, I2–I3, review I2, I4 | Bad input; deletion without an own review; instructions in the text | 422; 404; text not logged, not in the assistant's prompt | `test_reviews_api.py::test_review_validation…`, `test_smart_assistant_api.py::test_the_assistant_sees_average…` |
| BB-112 | main, A3 | Review V2, V3 | Write, change, delete | One per user, neutral author, average updated | `test_reviews_api.py::test_public_reviews…` |
| BB-113 | Q-98, UC-02 A4 | Review I3, V3 | Inactive place; account deleted | 404, own review can be deleted; reviews gone | `test_reviews_api.py::test_inactive_place_delete…` |
| BB-114 | E1 | Review V2 | 503 on sending | Error; text kept | `placeCommunity.test.tsx::preserves…` |

**Validation and repair**

| ID | Flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| **UC-08** |  |  |  |  |  |
| BB-100 | main | Costs I1 | 3,250 TL, budget 3,000 | A free place replaces the paid one | `test_SC05_a_route_over_budget_is_repaired…` |
| BB-101 | main, A1 |  | Known legs; routing answers 503 | Stored times; marked estimates | `test_distance_cache.py::test_a_fully_cached…`, `test_edit_routing.py::test_an_edit_is_stored_once…` |
| BB-102 | A2 | Load I1; day end I1 | Additions: too many minutes; past 22:00 | Stored with the warning | `test_edit_recalculation.py::test_a_day_too_long…`, `test_edit_recalculation.py::test_a_day_that_ends_after…` |
| BB-103 | A3 | Costs I1 | Budget below the estimates | Warning, meals kept | `test_SC05_a_budget_that_cannot_be_met_gives…` |
| BB-104 | A4 | Chosen I4 | Required places, one closed, one inactive | Two warnings naming them | `test_required_places.py::test_two_required_places…` |
| BB-105 | A5 | Times I1, fees I1 | Unknown hours and fee | Warnings only | `test_validate.py::test_unknown_hours…` |
| BB-106 | E1 |  | Database fails while storing | 503, no route | `test_generation_sessions.py::test_a_generation_that_fails…` |
| BB-107 | main | Load, day end, meal V1, I1 | Boundary values | Warning only past the limit | `test_load.py::test_a_day_above_the_limit_gets_day…`, `test_load.py::test_the_day_window_ends…`, `test_timeline.py::test_a_meal_may_start_up…` |
| BB-121 | main | Meal I1 | Late lunch, two full days | Two visits exchanged | `test_repair.py::test_two_full_days_exchange…` |
| BB-123 | main | Walk V1, I1 | Three visits; walks of 19/20/21 minutes | From 9:00, each after visit and leg; at 21 a drive | `test_timeline.py::test_a_day_starts_at_nine…`, `test_timeline.py::test_choose_leg_walks…` |
| BB-124 | main |  | Badly ordered day | Same visits, travel not longer, none closed | `test_SC01_reordering_a_day…` |
| BB-125 | main | Meal V1 | Route validated again; edited | One lunch and dinner a day; edited, each with a dish | `test_SC01_validating_a_route_again_does_not…`, `test_SC01_after_an_edit_every_day_still…` |
| BB-126 | A3 |  | LLM correction without a required place; with fewer visits only | Not taken | `test_repair.py::test_a_route_with_more_required…`, `test_repair.py::test_a_correction_that_only_drops…` |

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

| Component | Packages and modules | Classes | Functions | Logic that needs verification |
|---|---|---:|---:|---|
| CMP-01 | `frontend/src/` (90 modules) | 0 | 401 | Session and form state; warnings; map failures |
| CMP-02 | `auth/`, `admin/`, `account/`, `../manage.py` (10) | 9 | 49 | Password rules and change, tokens, throttling, roles, export of own data only |
| CMP-03 | `candidates/`, `places/`, `geo/` (3) | 1 | 30 | Ranking, district cap, name search |
| CMP-04 | `generation/`, `llm/`, `text_edits/`, `explanations/`, `weather/` (25) | 63 | 265 | Checking LLM answers, retries, fallback, merging and undoing edits |
| CMP-05 | `route_engine/`, `route_paths/` (15) | 37 | 173 | Timeline, hours, fees, museum cards, budget, repair |
| CMP-06 | `saved_routes/`, `manual_edits/`, `meals/`, `transit/`, `community/` (8) | 13 | 102 | Versions, recalculation, draft cleanup, one review per place |
| CMP-07 | `data/scripts/` (4) | 16 | 73 | Deduplication, opening hours, deactivation |
| CMP-08 | `models/`, `db/`, `backend/migrations/` (23) | 16 | 39 | Constraints, migration order |
| Shared | `main.py`, `api/`, `core/`, `schemas/` (34) | 119 | 133 | Input validation, error answers |
| Test tooling | `scripts/`, `backend/scripts/` (10) | 29 | 176 | Scenario tracing, measurements |

Brackets count modules, excluding declaration files, `__init__.py` and the third-party `frontend/vendor/`. Classes include schemas and models; functions include methods, inner functions and React components. `docs/test/source-structure.md` lists every module with its classes and functions. CMP-04 and CMP-05 need the closest verification: LLM answers are not deterministic, and every route passes the engine's checks.

#### 2.4.2 Unit Tests and Required Mocks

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

Each row is a unit test module with the main code it tests (paths without `tests/unit/`, `backend/app/`, `frontend/src/`, `data/scripts/`). `docs/test/unit-index.md` lists all their code and test functions.

| Test double | Replaces | Reason |
|---|---|---|
| Scripted LLM | `litellm.completion` | No cost or quota; invalid answers, timeouts and rate limits on demand |
| Fake routing, transit and weather clients | OpenRouteService, Google, Open-Meteo, MET Norway | Fixed travel times and failures; no network |
| Fake clock | `time.monotonic`, `utcnow` | Deadlines, throttling and dates without waiting |
| Fake session | Database session | Failures of the database |
| Stubbed `fetch` | The API | Web app alone, with every status code |

With these stubs a unit test depends only on the code it examines; pytest and Vitest are the drivers.

**White-box example: `lookup_fee`** (`route_engine/costs.py`, BR-01, FR-35) chooses the fee of a visit. Each node of the graph is a statement or a simple condition: `or` gives nodes 5 and 6, `and` nodes 17 and 18.

<img src="images/test/lookup-fee-flow-graph.png" alt="Flow graph of lookup_fee" width="470">

The graph has 21 nodes and 29 edges, so V(G) = E − N + 2 = 29 − 21 + 2 = 10, as its 9 decisions + 1 and its 10 regions (R1–R10) confirm.

| Path | Nodes | Case |
|---|---|---|
| 1 | 1-2-21 | Rate not a `Decimal` |
| 2 | 1-3-4-21 | Kept quote |
| 3 | 1-3-5-7-8-9-11-21 | Own row in EUR |
| 4 | 1-3-5-7-8-10-11-21 | Own row in TL |
| 5 | 1-3-5-6-7-8-10-11-21 | Standard row |
| 6 | 1-3-5-6-7-12-13-14-16-21 | Monument without a gate |
| 7 | 1-3-5-6-7-12-13-15-16-21 | Category default |
| 8 | 1-3-5-6-7-12-17-18-19-21 | Known status, default but no row |
| 9 | 1-3-5-6-7-12-17-18-20-21 | Neither row nor default |
| 10 | 1-3-5-6-7-12-17-20-21 | Status unknown |

`test_lookup_fee_basis_paths` (UNIT-15) runs each path once (`path-1` to `path-10`). Before the graph, no unit test ran paths 2, 8 and 9.

#### 2.4.3 Testing Tools

| Tool | Version | Used for |
|---|---|---|
| pytest | 9.2.0 | Unit, integration and scenario tests of backend and pipeline |
| coverage.py with pytest-cov | 7.17.0 / 7.1.0 | Statement and branch coverage, CI gate at 80% |
| Starlette `TestClient` (FastAPI) on `httpx2` | `httpx2` 2.16.0 | Driver for API tests without a server |
| PostgreSQL with PostGIS | 17 / 3.6 | Database of integration tests (`postgis/postgis:17-3.6`) |
| Vitest, jsdom, `@testing-library/react` | 5.1.0 / 26.1.0 / 16.3.0 | Unit tests of the web app |
| Playwright, `@axe-core/playwright` | 1.65.1 / 4.14.0 | End-to-end tests and accessibility checks |
| Ruff, with the bandit (`S`) rules | 0.17.3 | Lint and static security checks |
| gitleaks | 8.30.1 | Secret scan of every pull request (NFR-13) |

The versions are locked in `uv.lock`, `frontend/package-lock.json` and the CI workflow. §3 and §4 also use Locust, `@vitest/coverage-v8`, pip-audit 2.10.1 and npm 11.6.2 (`npm audit`).

---

## 3. Additional Tests (Plan)

### 3.1 Security Testing

| ID | Threat | Requirement | Test or tool | Pass criterion |
|---|---|---|---|---|
| SEC-01 | Stolen password store | NFR-07 | `test_register.py::test_register_stores_an…` | Argon2id hash only |
| SEC-02 | Personal data in logs | NFR-07, NFR-15 | `test_login.py::test_logs_contain_no_email…`; staging logs searched for e-mail addresses and tokens | No match |
| SEC-03 | Forged token | NFR-10 | `test_current_user.py::test_tampered_token_gets_401`, `test_current_user.py::test_token_signed…`, `test_tokens.py::test_alg_none_rejected` | Rejected |
| SEC-04 | Route access without login | FR-14 | `test_protected_endpoints.py::test_every_other_api_v1_endpoint_answers…` | 401 except on registration, login and reading reviews (FR-67) |
| SEC-05 | Reading another traveler's route | FR-15 | `test_SC04_a_traveler_cannot_open_another…` | 404 |
| SEC-06 | Raised privileges | FR-16 | `test_admin_role.py::test_the_role_comes…`, `test_admin_places_api.py::test_a_traveler_gets…` | 403 |
| SEC-07 | Password guessing with a forged IP address | NFR-11 | `test_login_throttling_behind_proxy.py::test_a_forged…` | 429 |
| SEC-08 | Foreign website, unencrypted traffic | NFR-10 | `test_app.py::test_cors_rejects_other_origins`; on staging `smoke_staging.py` (origin) and `curl` (HTTPS) | Foreign origin not allowed; HTTP redirects to HTTPS |
| SEC-09 | Leaked secret, vulnerable package | NFR-13 | gitleaks, `pip-audit`, `npm audit --omit=dev` on the tag | No secret; no known high or critical vulnerability in shipped packages (our criterion) |
| SEC-10 | Instructions hidden in an edit request | NFR-14 | `test_SC02_an_unsupported_or_manipulative_request…`; same sentence on staging | Rejected; route unchanged |
| SEC-11 | Instructions in a place description | NFR-14 | `test_llm_prompts.py::test_place_text_appears_only…`, `test_llm_prompts.py::test_quotes_in_place_text…` | Stays JSON data |
| SEC-12 | Invented places | NFR-14 | `test_llm_route_generation.py::test_check_names_every…`, `test_llm_edit_parser.py::test_place_id_outside…` | Answer refused |
| SEC-13 | Contact data sent to an LLM | NFR-15 | `test_llm_edit_parser.py::test_email_never_reaches…`, `test_llm_edit_parser.py::test_phone_numbers…` | Masked in every call |
| SEC-14 | Accommodation or account sent to an LLM | NFR-15 | `test_generation_api.py::test_only_candidates…`, `test_smart_assistant_safeguards.py::test_no_leg_from…` | Absent from every prompt |
| SEC-15 | Script in place or LLM text | NFR-12 | `web_security.spec.ts::a place name and an explanation…` | Plain text |
| SEC-16 | Unsafe link from OpenStreetMap | NFR-12 | `Experience.test.tsx::loads visit facts…`, `cardLine.test.tsx::does not link…` | No `javascript:` link |
| SEC-17 | Unknown or oversized input | NFR-12, BR-09 | `test_trip_request.py::test_an_unknown_field_is…`, `test_saved_routes_api.py::test_an_invalid_change…` | Rejected |

Setup as in §2.1; SEC-09 and the staging parts of SEC-02, SEC-08 and SEC-10 (real models) are run by hand.

### 3.2 Performance Testing

| ID | Requirement | Requests | Pass criterion |
|---|---|---|---|
| PERF-01 | NFR-01 | 20 sample trips of 3 days | At least 18 within 30 s |
| PERF-02 | NFR-02 | 20 text edits | At least 18 within 30 s |
| PERF-03 | NFR-03 | 5 rounds of 8 other requests, 4 of them manual edits | 95% within 2 s, also for the manual edits alone |

**Tool and setup:** `scripts/measure_performance.py` sends the requests one after another to staging (`v1.0.0`, real LLM and routing service). `warm_up.py` wakes the services first, since cold starts are outside the targets (EI-08); one trip is planned untimed (staging allows 30 plans a day, not 5). Time runs until the whole answer has arrived; a failed request counts as too slow.

### 3.3 Load/Stress Testing

| ID | Load | Pass criterion |
|---|---|---|
| LOAD-01 | 20 travelers for 3 minutes, 1–3 s between requests: route, route list, visit details, place search, moving a visit | No failed request; 95th percentile of each endpoint at most 2 s |

**Tool and setup:** Locust 2.48.0 (`tests/performance/load/`) against one local API process with the scripted LLM, without routing, and PostgreSQL in Docker Compose. Each traveler first plans one trip outside the measurement. The criterion is ours, taken from NFR-03. Stress beyond this load is not applicable: no requirement sets a capacity target.

### 3.4 User Acceptance Testing

| ID | Scope and setup | Tasks or items | Pass criterion |
|---|---|---|---|
| UAT-01 | Usability (NFR-17): 5 non-team users (P1–P5) on staging (`v1.0.0`, real data), think-aloud | Register/log in; plan 2-day trip; lower budget by text; move visit manually; save route | All 5 finish all 5 tasks without facilitator help; any prompt fails that step with cause and fix logged |
| UAT-02 | Client acceptance at final demo (Fri 25 Dec, 17:00–20:00), `v1.0.0` | Shipped customer requests: R1 (data, Google check), R2/R17 (transit), R3 (museum fees), R4 (reviews), R5/R16 (cards), R15 (TR/EN UI), R18 (dishes), R19 (no past dates) | Explicit jury/TA acceptance per request; any request without a decision stays pending, never accepted |

`tests/usability/` holds the guide of UAT-01, the checklist of UAT-02 and the notes, without names.

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

**Build:** `v1.0.0`, commit `8c2f17f`. RUN-14, RUN-16, RUN-18 and RUN-19 used tests written after the tag, on its unchanged code.<br>
**Test environment:** Windows 11 Pro (8 threads, 16 GB RAM); Python 3.13.18, Node 24.12.0, PostgreSQL 17.11 with PostGIS 3.6 in Docker, tools of §2.4.3; scripted LLM; the repository's place data (1,126 active places). Staging: the same build on Render and Neon with the real models.<br>
**Execution period and tester(s):** 26 December 2026; Celil Aslan (with Claude).

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration | 13 | 13 | 13 | 0 | 0 | 0 |
| Black box | 124 | 124 | 120 | 3 | 1 | 0 |
| Unit | 148 | 148 | 147 | 1 | 0 | 0 |
| Additional tests | 23 | 23 | 21 | 0 | 0 | 2 |
| **Total** | 308 | 308 | 301 | 4 | 1 | 2 |

Each ID counts once, with its latest result; it passes only if all its parts pass in every setup.

#### Option 1 — Code Coverage Using a Test Tool

**Tool, version, and command:** coverage.py 7.17.0 with pytest-cov 7.1.0, `uv run pytest --cov` (RUN-01); `@vitest/coverage-v8` 5.1.0, `npx vitest run --coverage` (RUN-02).<br>
**Metric and scope:** branch coverage of `backend/app/` and `data/scripts/`. The web app (`frontend/src/`) has its own row: its tool counts branches differently. Excluded: migrations (IT-10 runs them); test tooling and `frontend/vendor/` (not our product code).

**Code coverage (%) = covered items ÷ total measurable items × 100**

| Scope | Covered branches | All branches | Coverage |
|---|---:|---:|---:|
| CMP-02 | 76 | 78 | 97.4% |
| CMP-03 | 125 | 126 | 99.2% |
| CMP-04 | 1,102 | 1,234 | 89.3% |
| CMP-05 | 660 | 684 | 96.5% |
| CMP-06 | 328 | 350 | 93.7% |
| CMP-07 | 561 | 602 | 93.2% |
| CMP-08 | 2 | 2 | 100% |
| Shared | 299 | 316 | 94.6% |
| **Total** | 3,153 | 3,392 | **93.0%** |
| CMP-01 (web app) | 2,724 | 3,295 | 82.7% |

In the backend, CMP-04 is lowest, because rare LLM answers have no test; CMP-08 mostly declares tables. The backend's line coverage is 98.1% (10,970 of 11,188; NFR-22 requires 80%), its combined coverage 96.9% (the CI gate).

### 4.2 Test Execution Results

`docs/test/runs/` has a report of each run, `docs/test/results.md` the result of each ID, and `test-evidence-v1.0.0.zip` at the release `test-spec-v1.0` the raw outputs.

| Run ID | Test ID | Expected result | Actual result | Status | Evidence / defect ID |
|---|---|---|---|---|---|
| RUN-01 | UNIT-01–71, UNIT-103–119, UNIT-138–144 | All tests pass | 4,115 of 4,143 pass; 28 recorded LLM answers differ | Passed; UNIT-43 **Failed** | #270 |
| RUN-01 | IT-01–13 | All tests pass | 1,089 of 1,089 pass | Passed | `RUN-01.md`, [CI run](https://github.com/imSurme/rotala-blg411e/actions/runs/51665363559) |
| RUN-02 | UNIT-72–102, UNIT-120–137, UNIT-145–148 | All tests pass | 808 of 808 pass | Passed | `RUN-02.md`, same CI run |
| RUN-01, RUN-02, RUN-14, RUN-18, RUN-19 | BB-01–35, BB-37–61, BB-63–70, BB-72–74, BB-76–77, BB-80–107, BB-110–115, BB-117–126 | §2.3.2 | As expected; all 115 scenario tests pass | Passed | `results.md` |
| RUN-03, RUN-04 | BB-36, BB-71, BB-75 | §2.3.2 in five browser setups | Pass in Chromium; Firefox and WebKit fail | **Failed** | #313–#315 |
| RUN-15 | BB-36, BB-71, BB-75 | §2.3.2 in Firefox and WebKit, waiting 20 s | Firefox passes; WebKit fails BB-71, BB-75 | BB-36 Passed; BB-71, BB-75 **Failed** | #313, #314 |
| RUN-16 | BB-78 | §2.3.2 | Firefox passes; Chromium too, except one map line without visible focus; WebKit crashes | **Failed** | #313, #314 |
| RUN-12, RUN-16 | BB-79 | Main flow works | Works in Chrome and Edge, by keyboard in Firefox 159 | **Blocked**: no Safari or phone at hand | `RUN-12.md` |
| RUN-10 | BB-62 | No place stored | 0 places, hours, fees | Passed | `RUN-10.md` |
| RUN-01, RUN-11 | BB-116 | 300 or more places | 1,126 in 8 categories, with sources and dates | Passed | `RUN-11.md` |
| RUN-14, RUN-18, RUN-19 | 18 unit modules, IT-13, parts of IT-04 and IT-07–09 | All tests pass | All 728, 811 and 243 pass; 132 tests are new | Passed | `results.md` |

No axe check found a serious or critical violation; in WebKit 3 of 11 axe tests stop earlier (#313, #314). Staging woke in 66 s (`warm_up.py`, RUN-17) and passed all nine checks of `smoke_staging.py` (RUN-08). CI's Compose smoke test passed.

**Failures, blockers, and retests:**

| Defect / issue ID | Affected test ID(s) | Observed problem and impact | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|
| #270 | UNIT-43 | 28 of 342 recorded answers give a different edit than expected; 5 change a route wrongly or not at all | Three checks in the edit parser; edits can be undone | – | Open |
| #313 | BB-75, BB-78 | WebKit crashes in the animated page turn after "Plan my trip", not with reduced motion | Check Safari; leave the animation out in WebKit | `v1.0.0`: RUN-15, RUN-16 | Open |
| #314 | BB-71, BB-78 | WebKit loses the focus when a dialog opened with the mouse closes; Chromium stops at an invisible map line | Hand the button to the dialog; take the line out of the Tab order | `v1.0.0`: RUN-15, RUN-16 | Open |
| #315 | BB-36, BB-71, BB-75, SEC-15 | Firefox on Windows compiles the glass effect first: a route opened right after a page load takes 5.3 s (Chrome 0.9 s) | Start the effect later | `v1.0.0`: RUN-15 | Open; Firefox passes |
| – | BB-79 | No Safari or phone at hand | Test on a Mac, iPhone and Android phone | – | Blocked |

The main risk is Safari: its engine crashed, and nobody has tried the browser itself. UAT-01 (no session yet) and UAT-02 (no written decisions) are not run, so the system stage of §2.1 is incomplete. `RUN-15.md` explains four more WebKit failures outside the planned cases.

### 4.3 Additional Test Results

| Test ID | Run ID | Measured or observed | Criterion (§3) | Status |
|---|---|---|---|---|
| SEC-01, SEC-03–07, SEC-11–14, SEC-16–17 | RUN-01, RUN-02, RUN-18, RUN-19 | All tests pass | §3.1 | Passed |
| SEC-02 | RUN-01, RUN-07 | Test passes; no match in 7 days of staging logs, 36 hours of them on `v1.0.0` | No match | Passed |
| SEC-08 | RUN-01, RUN-06 | Foreign origin 400; `http://` 301 | Refused, redirected | Passed |
| SEC-09 | RUN-05 | No secret in 698 commits; no vulnerability in shipped packages, 2 in test tools | None in shipped packages | Passed |
| SEC-10 | RUN-01, RUN-08 | Test passes; on staging rejected, route unchanged | Rejected, unchanged | Passed |
| SEC-15 | RUN-03, RUN-04, RUN-15 | Plain text in five setups, in Firefox waiting 20 s | Plain text | Passed |
| LOAD-01 | RUN-09 | 1,784 requests, 0 failed; highest 95th percentile 0.2 s | 0 failed; 2 s | Passed |
| PERF-01 | RUN-13 | 20 of 20; median 12.7 s, slowest 20.4 s; server log (25 Dec): 5-day trip 23.5 s, 7-day 25.4 s | 18 within 30 s | Passed |
| PERF-02 | RUN-13 | 19 of 20; median 3.1 s, slowest 15.8 s | 18 within 30 s | Passed |
| PERF-03 | RUN-13 | 40 of 40, also 20 of 20 manual edits; slowest 0.4 s | 95% within 2 s | Passed |
| UAT-01–02 | – | – | §3.4 | **Not run** |

**Interpretation and next steps:** The security and performance criteria are met, the load criterion on a local computer. For one PERF-01 trip Gemini's answers failed the checks three times, so Rotala ordered the places itself (FR-25, FR-26). One PERF-02 edit got a question instead: it would have moved the Grand Bazaar to a Sunday, when it is closed (FR-45). Next: run UAT-01–02, try Safari, then fix #313 and the five answers of #270.
