# Software Engineering — Design Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Design Specification |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan (150220115), İbrahim Mert Sürme (150220052), Celil Aslan (150210703), Mustafa Çağşak (150220060), Hikmet Gültekin (150220321) |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-20 |
| **Document version** | 1.0 |

---

## Change Log

> **Owner:** All five members · **Cap:** 200 words · **Reviewer:** Each author’s reviewer in issue #163

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
| --- | --- | --- | --- | --- | --- |
| 0.1 | 2026-12-15 | Celil Aslan | All | Added | Document skeleton, component list and use case mapping |
| 0.2 | 2026-12-16 | Deniz İnan Doğan | §3.1.3, §3.1.7, §3.2.10, §3.2.11, §3.3.3, DFD Updates | Added | CMP-03 and CMP-07 class diagrams, UC-09 and UC-10 sequences, updated Level 2 DFD for 1.0 |
| 0.3 | 2026-12-16 | İbrahim Mert Sürme (with Claude) | §3.1.4, §3.2.4, §3.2.6, §3.2.12, §3.3.4, DFD Updates | Added | CMP-04 class diagrams, UC-03, UC-05 and UC-11 sequences, updated Level 2 DFD for 2.0 |
| 0.4 | 2026-12-17 | Celil Aslan | §2, §3.1, §3.2 | Added | Integrated the 15 Dec draft of the architecture, CMP-02, CMP-06, CMP-08 and account flows |
| 0.5 | 2026-12-17 | Celil Aslan | §2, CMP-06, UC-01 | Revised | Text edit status, dependencies, quota risk and CR-13, draft cleanup and registration retry |
| 0.6 | 2026-12-19 | Celil Aslan (with Claude) | §2, CMP-02, CMP-06, CMP-08, UC-01, UC-02 | Revised | Seven diagrams redrawn, text updated to `c5fa52d` and Requirements Specification v1.12 |
| 0.7 | 2026-12-19 | Mustafa Çağşak (with Claude) | §3.1.5, §3.2.7, §3.2.9, §3.3.1, §3.3.2, §3.3.5, DFD Updates | Added | CMP-05 operations and data types, UC-06 and UC-08 with sequences, DFD Level 0 and Level 1 notes and table, Level 2 table of 4.0 (repaired itinerary into 4.2), Level 1 flow D1 → 1.0 updated |
| 0.8 | 2026-12-20 | Celil Aslan (with Gemini and Claude) | §2, §3.1.3–§3.1.6, §3.1.8, §3.2.1, §3.2.4, §3.2.6, §3.2.7, §3.2.13, §3.2.14, §3.3 | Updated | Aligned with `main` `c380d76` (CR-05, CR-06, CR-08, CR-10, CR-11, CR-15, #209); UC-13 (with DFD flows) and planned UC-14 added, UC-12 out of scope, stale planned markers removed, diagram labels enlarged |
| 0.9 | 2026-12-20 | Hikmet Gültekin, Celil Aslan (with Claude) | §1, §2.1, §3.1, §3.1.1, §3.2.1, §3.2.5, §3.2.8, §3.2.14 | Added | Introduction, CMP-01 class diagrams, coverage matrix check, UC-04 and UC-07 with sequences (17 Dec), aligned with `main` `c380d76`; UC-14 card start day, Groq limit |

---

## 1. Introduction

> **Owner:** Hikmet · **Cap:** 200 words · **Reviewer:** Celil

Rotala plans day-by-day trips in Istanbul. A large language model (LLM) only selects, orders and explains places from Rotala's own database and turns typed edit requests into structured changes. Deterministic code then checks and repairs the route against opening hours, fees, travel times and the budget. Travelers can edit, save and reopen their routes.

This document turns the Requirements Specification into a design. §2 shows the architecture and the eight components, CMP-01 to CMP-08. §3.1 gives their classes, §3.2 follows each use case through them, and §3.3 shows how data flows between processes and stores.

The design describes the code on `main`. Parts that are not merged yet are marked "planned" with their issue number.

<div style="break-before: page"></div>

## 2. System Architecture

### 2.1 System Architecture Diagram

> **Owner:** Celil · **Cap:** 645 words · **Reviewer:** Mustafa

<img src="images/design/architecture.png" alt="Rotala deployment and request paths" width="580">

#### Internal Components

Render’s content delivery network (CDN) serves the Web app. React manages the forms and Leaflet draws routes. The app sends JSON and access tokens directly to FastAPI over HTTPS. Direct calls preserve client addresses for login limits (NFR-11). Administrators manage places and check usage through FastAPI’s documentation. Dashed boxes are external services.

We host the API and Neon in Frankfurt to reduce network delays on database queries. PostgreSQL stores accounts, routes, travel times and model calls. PostGIS stores coordinates. The maintainer runs the Place data pipeline separately to load places. Travelers avoid collection delays but may see outdated information (NFR-01, NFR-27).

<div style="break-before: page"></div>

#### External Components

| Service | What Rotala sends and receives | Limits and response |
| --- | --- | --- |
| Gemini and Groq (EI-01, EI-02) | LiteLLM sends preferences and candidates to a large language model (LLM) for ordered visits and explanations in the chosen language (CR-05, NFR-31). The text edit parser masks e-mail addresses and phone numbers before sending (NFR-15). | Measured free limits per day: 500 requests for 3.5 Flash Lite, 20 for 3.8 Flash (EI-01), 100 for Groq’s `openai/gpt-oss-120b` (checked 20 Dec; EI-02 still says 1,000). See R-08. |
| OpenRouteService (EI-03) | The engine sends coordinates for walking and driving times. It caches times between places by direction and mode. | EI-03 allows 500 requests/day and 40/minute. `Settings` limits each request to 3,500 elements and 5 s by default, configures BR-11 straight-line fallback speeds/detour (#209), and holds `car_ride_extra_minutes` (default 0, CR-08). After transient failures, `distance.py` pauses calls for 60 s and Rotala flags estimated times. |
| Google Routes (EI-09, UT-10) | CMP-06 sends a leg’s coordinates (including the accommodation) and departure time for transit suggestions (FR-69, CR-11). | Optional, informational and free-tier capped (NFR-26): 4 concurrent / 96 pending calls per process, 100/account/Istanbul day, 8 s deadline (5 s/call), 60 s pause on 429; memory cache < 24 h (10-min sweep). |
| OpenStreetMap (EI-07, UT-09) | Leaflet requests visible map tiles and credits contributors (NFR-29). | The browser caches tiles. The list works without them. |
| Overpass and Wikidata (EI-04, EI-05, UT-07) | The pipeline collects OpenStreetMap features and adds Wikidata facts through SPARQL. | It caches responses and delays retries. |
| Google Places (EI-06, UT-08) | The maintainer checks opening hours and business status for 100 places by default. | The script lists unchecked places when quota runs out. Rotala stores no Google content (NFR-30). |

**System architecture notes**

Rotala is a modular layered monolith. Routers validate REST requests, services apply rules and SQLAlchemy accesses PostgreSQL. One deployment simplifies transactions (NFR-05, NFR-25), but login and generation scale together. Rotala requires internet access.

**Architectural decisions and constraints**

- **Correctness (NFR-14, NFR-27).** The LLM selects places from our database. Prompts omit account and accommodation data. Python rejects unknown or repeated IDs, checks for 1–13 visits per day and repairs schedules using stored hours and fees. LLM correction remains planned (#52).
- **Time and cost (NFR-01, NFR-04, NFR-26).** Generation defaults to 3.5 Flash Lite, Groq, then 3.8 Flash. The text edit parser uses the first two; regeneration uses the route chain with the attempts left. Route calls time out after 15 s and edit parsing after 10 s, with two retries for invalid answers (BR-12, CR-15). Without a usable answer, Rotala orders visits itself, without explanations. The 25 s budget reserves 3 s for repair. Preparation taking 22 s returns 503 without using the traveler’s five-per-day allowance. Staging and the demo start with 3.8 Flash on a capped paid tier (CR-13). Everything else uses free tiers.
- **Security and localization (NFR-07, NFR-10, NFR-31, FR-15).** Rotala stores Argon2id password hashes and signs 60-minute access tokens. The API checks ownership in every traveler route query and returns 404 for another owner’s route. Each protected request reads the account, so deletion takes effect immediately. Travelers pick English or Turkish in the browser; amounts stay in TL and times in 24-hour Istanbul time (CR-05, #201, #204, #213).
- **Concurrent writes (NFR-05, BR-10).** `lock_route_for_change` locks the route before comparing versions. Writers wait for commit or rollback. A stale version returns 409 and requires reloading.
- **Availability (NFR-06, EI-08).** [Render Free](https://render.com/docs/free) sleeps after 15 idle minutes and Neon after about five. On staging, page load sends `GET /health/ready` to wake both (Q-93). We run `scripts/warm_up.py` ten minutes before the demo and keep Docker Compose available locally.

Design patterns:

| Pattern | Example | Purpose |
| --- | --- | --- |
| Dependency injection | FastAPI `Depends(get_db)` | Each request reuses one session. |
| Strategy | `LLMClient.attempt` accepts `parse` | Validators reuse the same fallback logic. |
| Association table mapping | `RouteInterest` | Routes can share categories. |

<div style="break-before: page"></div>

### 2.2 Component (Package) Diagram

> **Owner:** Celil · **Cap:** 440 words · **Reviewer:** Mustafa

<img src="images/design/components.png" alt="Package imports and the browser interface" width="410">

**Component diagram notes**

The thick arrow is HTTPS. The other arrows are the 30 directed import dependencies at `c380d76`. An arrow at a group’s border stands for every component inside. Six pairs import each other, and dotted arrows mark the reverse direction. §2.1 shows external services. The API entry point contains `main.py` and `api/`. Shared support contains `core/`, `schemas/errors.py` and `schemas/dates.py`. Unqualified paths start under `backend/app/`.

`core/` logs requests without personal data (NFR-32). Its startup logger imports `ROUTE_MODELS` and `EDIT_MODELS` from CMP-04.

<div style="break-before: page"></div>

This table maps components to code and Project Plan tasks.

| ID | Component | Code on main | Plan task |
| --- | --- | --- | --- |
| CMP-01 | Web app | `frontend/src/` | T-02, T-03, T-06–T-09, T-13 |
| CMP-02 | Accounts and administration | `auth/`, `admin/` | T-02 |
| CMP-03 | Candidate selection and place search | `candidates/`, `places/`, `geo/` | T-03, T-04, T-07 |
| CMP-04 | Route generation and text edits (LLM) | `generation/`, `llm/`, `text_edits/` | T-04, T-06 |
| CMP-05 | Route engine | `route_engine/` | T-05 |
| CMP-06 | Saved routes and manual edits | `saved_routes/`, `manual_edits/`, `meals/`, `transit/` | T-07, T-09, T-13 |
| CMP-07 | Place data pipeline | `data/scripts/` | T-01 |
| CMP-08 | Data model | `models/`, `db/`, `backend/migrations/` | T-01, T-02 |

#### Component and Service Responsibilities

Dependencies use component numbers.

| Component | Responsibility | Inputs | Outputs | Provided interface | Dependencies |
| --- | --- | --- | --- | --- | --- |
| CMP-01 | Collect trips and display routes | Forms, JSON, tiles | Requests, lists, maps | React pages | API, OpenStreetMap |
| CMP-02 | Authenticate and administer | Credentials, place state, dates | User, place, usage report | `authenticate`, `set_place_active`, `llm_usage` | 08, Shared support |
| CMP-03 | Find and rank places | Interests, name or category | Candidates, matches | `select_candidates`, `find_places_by_name` | 04, 05, CMP-08 (SQL), Shared support |
| CMP-04 | Generate drafts and apply text edits | Trip or edit text, language | Draft or edit result | `generate_route`, `edit_route_by_text` | API, 03, 05, 06, 08, Shared support, Gemini, Groq |
| CMP-05 | Time, price and check visits | Ordered IDs, rules, place data | Schedule, costs, warnings | `build_timeline`, `repair_route` | 03, 04, 08, Shared support, OpenRouteService |
| CMP-06 | Store and amend itineraries, suggest dishes and transit | Route or change | Summaries, plans, transit legs | `stored_route`, `recalculate`, `suggest_transit` | 03, 04, 05, 08, Shared support, Google Routes |
| CMP-07 | Prepare place data | Source records, manual corrections | Places, discrepancies | Python scripts | 08, Overpass, Wikidata, Google Places |
| CMP-08 | Map rows and enforce constraints | Queries, changes, migrations | Sessions, rows, errors | `get_db`, models, Alembic | Shared support, PostgreSQL |
| API entry point | Validate and dispatch requests | HTTP requests | JSON or empty response | `/api/v1`, `/health`, `/health/ready` | 02–06, 08, Shared support |
| Shared support | Configure, validate and log | Configuration, requests | Settings, errors, logs | `Settings`, `RequestLogMiddleware` | 04 |

Only schema imports connect CMP-03 to 04 and 05, CMP-05 to 04, and CMP-06 to 03. CMP-06 also calls `area_of` from 04, and CMP-04 uses API helpers. The cycles exist only between components, not between Python modules. CMP-03 reaches CMP-08 through SQL, without an import.

<div style="break-before: page"></div>

## 3. Low Level Design

### 3.1 Class Diagrams

> **Owner:** Hikmet · **Cap:** 40 words · **Reviewer:** Celil

Each component has its own diagrams. `«utility»` marks a module of functions and `«React component»` a user interface component. `+` is public, `-` private and `?` optional or nullable. White boxes belong to another diagram.

#### 3.1.1 CMP-01 — Web app

> **Owner:** Hikmet · **Cap:** 120 words · **Reviewer:** Celil

<img src="images/design/cmp-01-class.png" alt="CMP-01 pages and their main props" width="665">

`App` shows one page at a time and passes it data and callbacks as props. Only `RouteView` and its dialogs also call API modules directly. `TripForm` stays mounted but hidden, so its values survive a new login to the same account. `RouteView` draws the selected day with `RouteMap`. In CMP-01, `?` means optional and `| null` nullable.

<img src="images/design/cmp-01-class-support.png" alt="CMP-01 session and API modules" width="620">

`App` and `api/visits`, whose `send` the text-edit and transit modules reuse, call `withSession`. It sends a request with the current token; a 401 ends only the session that sent it. The `api/*` modules turn every answer into a result such as `SubmitResult` or `Result<T>`, so pages handle no HTTP codes. They and the callbacks that use them return promises of the types shown. `StoredRoute` and `RouteSummary` are generated from the API's schema (CMP-06, NFR-23).

#### 3.1.2 CMP-02 — Accounts and administration

> **Owner:** Celil · **Cap:** 120 words · **Reviewer:** Mustafa

A «utility» is a module of functions without instances. White «router» boxes sit outside the component. Dashed arrows point to the code each box uses. A question mark allows `None`. The diagrams omit small helper schemas. `*` precedes keyword-only parameters.

`RegisterRequest`, `LoginRequest` and `AccountDeletionRequest` validate inputs. `LoginThrottle` limits attempts per e-mail and IP address. Restarting the process clears its counters. `auth.service` manages accounts and uses `auth.passwords` to hash and check passwords. `auth.tokens` signs and verifies the tokens that `TokenResponse` carries.

The API checks the user’s role before `admin.places` changes place availability or `admin.llm_usage` builds a `LlmUsageReport` with one `LlmUsageDay` per Istanbul date.

<div style="break-before: page"></div>

![CMP-02 Accounts and administration](images/design/cmp-02-class.png)

<div style="break-before: page"></div>

#### 3.1.3 CMP-03 — Candidate selection and place search

> **Owner:** Deniz · **Cap:** 120 words · **Reviewer:** İbrahim

<img src="images/design/cmp-03-class.png" alt="CMP-03 class diagram" width="520">

`CMP-03` groups three utilities (`candidates/selection.py`, `places/search.py`, `geo/istanbul.py`) and owns `schemas/candidate.py` and `schemas/place.py`. `CandidateSelection` queries active PostGIS places matching interests or `required_place_ids`, converts EUR fees via `Settings.eur_try_rate`, resolves districts and real `closed_weekdays`, filters `removed_place_ids` and mainland-trip islands, and ranks `CandidatePlace` records, 60 by default. Active required places always stay, even beyond 60, and count toward their district; other places are limited to `max_per_district` = 20 per district while other districts qualify (CR-10, #183). `select_candidates_for_route` enforces `user_id` ownership. `PlaceSearch` matches active places by folded name (`app.core.text.fold`) or main category, excluding route stops and reusing `resolve_district`. `IstanbulGeo` caches `istanbul_boundary.json` for database-free ray-casting in the trip request's accommodation check (`CMP-04`).

#### 3.1.4 CMP-04 — Route generation and text edits (LLM)

> **Owner:** İbrahim · **Cap:** 120 words · **Reviewer:** Deniz

CMP-04 also holds `text_edits/`, `generation/route_inputs.py` (entry budget, day visit minutes, #189/Q-94) and `llm/areas.py` (`area_of`, shared with CMP-06). The first figure shows its operations, the next two its schema files (`trip.py`, `llm_route.py`, `llm_edit.py`, `text_edit.py`), `TripPreferences`, `RouteEdit` and `PlaceAddition`. `language` flows from requests into prompts (CR-05). Operations omit injected settings, session factory, `completion`, `started`, `now`, `deadline` and `clock`.

`LLMClient.attempt` tries chain models in order (`15 s` route, `10 s` edit parse; BR-12, CR-15) and returns `ok`, `invalid_output` or `no_provider`. `DbCallRecorder` commits each attempt's `llm_calls` row (FR-28). `generate_llm_route` and `parse_edit` retry invalid answers twice; `repair_or_own_route` delegates to CMP-05.

<div style="break-before: page"></div>

![CMP-04 operations](images/design/cmp-04-class.png)

<img src="images/design/cmp-04-class-schemas.png" alt="CMP-04 trip, LLM route and LLM edit schemas" width="655">

<img src="images/design/cmp-04-class-text-edit.png" alt="CMP-04 text edit schemas" width="655">

<div style="break-before: page"></div>

#### 3.1.5 CMP-05 — Route engine

> **Owner:** Mustafa · **Cap:** 115 words · **Reviewer:** Celil

Dashed arrows point to imported modules. `validate_route` builds each day (`build_timeline`; FR-30, FR-33, FR-37) and runs hours, cost and load checks (FR-34 to FR-36); `violations` counts failures. `load_place_data` reads place data and gets legs from `get_travel_matrix`, which reuses stored times, asks OpenRouteService for missing pairs and falls back to `StraightLine` (FR-31, FR-32, BR-11, #209). Island–mainland legs are always estimates; legs from the accommodation (`get_travel_from_point`) are never stored. `choose_leg` adds `car_ride_minutes` (default 0, CR-08, #208/#224). `split_total`, `lookup_fee` and `classify_visit` also serve CMP-06, and `lookup_fee` CMP-04. `repair_route` reorders (`reorder_day`, FR-38) and repairs toward FR-40 until its deadline (FR-39, BR-12); `correct` is planned (#52). `own_route` handles missing LLM answers (FR-26). `RouteStop.suggestion` carries `MealSuggestion` (CR-06, #220). Manual edits skip reordering and repair (FR-53).

<img src="images/design/cmp-05-class.png" alt="CMP-05 operations" width="680">

<div style="break-before: page"></div>

<img src="images/design/cmp-05-class-types.png" alt="CMP-05 data types" width="545">

<div style="break-before: page"></div>

#### 3.1.6 CMP-06 — Saved routes and manual edits

> **Owner:** Celil · **Cap:** 115 words · **Reviewer:** Mustafa

`VisitAdd` and `VisitMove` validate additions and moves. The API locks the owner’s `models.Route` row and checks its version. `manual_edits.service` changes the `PlannedVisit` lists and recalculates a `schemas.Route` plan without reordering visits.

`saved_routes.service` stores the plan and builds `StoredRoute` before commit. `replace_route_plan` also stores updated budget, day count and interests. `meals.suggestions` adds local dishes from the fixed EN/TR list in `meals/dishes.py` on read without storing them (CR-06, #220). `transit.service` queries Google through `TransitClient` after releasing the route lock (CR-11, EI-09); the diagram abridges minor fields of `StoredRoute`, `StoredTrip`, `StoredPlace`, `DayTotal`, `TransitLeg`, `TransitSuggestion` and omits `TransitLine` and tuning parameters. Route generation removes all accounts’ drafts unchanged for seven days, skipping locked rows (FR-64, BR-07).

<img src="images/design/cmp-06-class.png" alt="CMP-06 Saved routes and manual edits" width="680">

#### 3.1.7 CMP-07 — Place data pipeline

> **Owner:** Deniz · **Cap:** 120 words · **Reviewer:** İbrahim

![CMP-07 class diagram](images/design/cmp-07-class.png)

`CMP-07` implements the four-stage offline pipeline in `data/scripts/`. `CollectPlaces` runs `OverpassCollector` (using `BoundingBox`, mirror fallback and dated caches) and `WikidataCollector` (batched SPARQL), audits Wikidata links, and writes `collected_places.json` and `coverage_report.json`. `CleanPlaces` filters to Istanbul's province polygon, deduplicates shared Wikidata IDs, parses OSM hours and fees, and overlays `verified_places.json` plus dual museum visitor fees. `LoadPlaces` upserts `CMP-08` `Place` tables in one transaction while preserving administrator deactivations and incomplete categories. `CheckGooglePlaces` queries Google Places through the `GooglePlacesLookup` interface (implemented by `GooglePlacesClient`) to check `cleaned_places.json` transiently without persisting Google data (`NFR-30`).

#### 3.1.8 CMP-08 — Data model

> **Owner:** Celil · **Cap:** 125 words · **Reviewer:** Mustafa

Services write through SQLAlchemy and CMP-07 loads places. Diamonds mark rows that disappear when their owner is deleted. Plain arrows follow the other foreign keys. Each `Route` links interests through `RouteInterest` and orders visits and meals through `RouteStop`. Deleting a route preserves each `LlmCall` record without its route ID. The diagram abridges non-structural columns; `docs/design/DatabaseSchema.md` v1.7 (migration head `0005`) gives the full DDL.

Each `Place` has one main `Category`. `PlaceExtraCategory` adds other categories. `PlaceOpeningHours` records opening intervals and `PlaceFee` stores at most one price per visitor type. A visit references a place and prevents deletion. A meal has no place. `TravelTime` records direction and mode. Deleting either place also deletes the travel time. It has no diamond because neither place owns it alone.

<img src="images/design/cmp-08-class.png" alt="CMP-08 Data model" width="640">

<div style="break-before: page"></div>

### 3.2 Sequence or Collaboration Diagrams

#### 3.2.1 Use Case Design Coverage Matrix

> **Owner:** Hikmet · **Cap:** 250 words · **Reviewer:** Celil

UC-01 to UC-11 are implemented core use cases. UC-13 (CR-11, #219) is a merged stretch feature. UC-14 (R16, #176) is approved and designed here but not merged (#221). UC-12 (reviews, #173) is optional and outside the scope of this design, so it has no section. The CR-12 meal repair (#226) is also planned.

| Use case ID | Use case name | Related functional requirement ID(s) | Participating component ID(s) | Diagram reference |
| --- | --- | --- | --- | --- |
| UC-01 | Register an account | FR-08, FR-09, FR-10 | CMP-01, CMP-02, CMP-08 | <a href="#uc-01">§3.2.2</a> |
| UC-02 | Log in and log out | FR-11, FR-12, FR-13, FR-14, FR-17 | CMP-01, CMP-02, CMP-08 | <a href="#uc-02">§3.2.3</a> |
| UC-03 | Plan a trip route | FR-18 to FR-29, FR-64<br>FR-30 to FR-43 through UC-08 | CMP-01, CMP-02, CMP-03, CMP-04, CMP-05, CMP-06, CMP-08 | <a href="#uc-03">§3.2.4</a> |
| UC-04 | View route and map | FR-54, FR-55, FR-56, FR-57, FR-58, FR-60 | CMP-01, CMP-02, CMP-05, CMP-06, CMP-08 | <a href="#uc-04">§3.2.5</a> |
| UC-05 | Edit route in natural language | FR-23, FR-43, FR-44, FR-45, FR-46, FR-47, FR-48, FR-49, FR-63 | CMP-01, CMP-02, CMP-03, CMP-04, CMP-05, CMP-06, CMP-08 | <a href="#uc-05">§3.2.6</a> |
| UC-06 | Edit route manually | FR-43, FR-50, FR-51, FR-52, FR-53, FR-63 | CMP-01, CMP-02, CMP-03, CMP-05, CMP-06, CMP-08 | <a href="#uc-06">§3.2.7</a> |
| UC-07 | Save and manage routes | FR-15, FR-59, FR-60, FR-61, FR-62, FR-63, FR-64 | CMP-01, CMP-02, CMP-05, CMP-06, CMP-08 | <a href="#uc-07">§3.2.8</a> |
| UC-08 | Validate and repair route | FR-30, FR-31, FR-32, FR-33, FR-34, FR-35, FR-36, FR-37, FR-38, FR-39, FR-40, FR-41, FR-42, FR-43 | CMP-03, CMP-04, CMP-05, CMP-08 | <a href="#uc-08">§3.2.9</a> |
| UC-09 | Collect and load place data | FR-01, FR-02, FR-04, FR-06, FR-65 | CMP-07, CMP-08 | <a href="#uc-09">§3.2.10</a> |
| UC-10 | Verify place hours and fees | FR-03, FR-05, FR-07 | CMP-07, CMP-08 | <a href="#uc-10">§3.2.11</a> |
| UC-11 | Administer places and LLM usage | FR-16, FR-60, FR-65, FR-66 | CMP-02, CMP-03, CMP-08 | <a href="#uc-11">§3.2.12</a> |
| UC-13 | See public transport suggestions *(merged #219)* | FR-69 | CMP-01, CMP-02, CMP-06, CMP-08 | <a href="#uc-13">§3.2.13</a> |
| UC-14 | Get a museum card suggestion *(planned, #221)* | FR-05, FR-70 | CMP-01, CMP-04, CMP-05, CMP-06, CMP-08 | <a href="#uc-14">§3.2.14</a> |

<div style="break-before: page"></div>

<a id="uc-01"></a>

#### 3.2.2 UC-01 — Register an account

> **Owner:** Celil · **Cap:** 245 words · **Reviewer:** Mustafa

| Field | Description |
| --- | --- |
| **Use case ID** | UC-01 |
| **Use case name** | Register an account |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-08, FR-09, FR-10 |
| **Actor(s)** | UT-01 — Guest (primary) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-08 — Data model |
| **Pre-condition(s)** | The guest is signed out. |
| **Post-condition(s)** | The traveler is signed in. |

**Main success flow**

1. The guest reads the notice and submits e-mail and password.
2. The Web app sends both in `POST /api/v1/auth/register`. The API validates them.
3. CMP-02 checks the lowercase address, hashes the password and commits the traveler account.
4. The API returns 201 with a signed token. The app stores it and opens “Plan a trip”.

The Requirements Specification calls this page “New trip”. The privacy notice names the legal basis, KVKK Art. 5(2)(c), and the Art. 11 rights (NFR-16).

**Alternative / exception flows**

**A1.** An existing address returns 422 `email_taken`, including concurrent duplicates. The app offers login.

**A2.** An invalid e-mail or password returns 422. The form keeps the e-mail and flags errors.

**A3.** The API rejects extra fields with 422. A1–A3 create no account.

**E1.** After 5xx or no reply, the app suggests retrying. The spec’s no-account outcome holds for a failed write. If the reply was lost after commit, retrying returns 422 `email_taken` (A1). The guest can log in.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-01-sequence.png" alt="UC-01 account sequence" width="680">

<div style="break-before: page"></div>

<a id="uc-02"></a>

#### 3.2.3 UC-02 — Log in and log out

> **Owner:** Celil · **Cap:** 250 words · **Reviewer:** Mustafa

| Field | Description |
| --- | --- |
| **Use case ID** | UC-02 |
| **Use case name** | Log in and log out |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-11, FR-12, FR-13, FR-14, FR-17 |
| **Actor(s)** | UT-01 — Guest<br>UT-02 — Traveler<br>UT-03 — Administrator |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-08 — Data model |
| **Pre-condition(s)** | The account is active. |
| **Post-condition(s)** | Login stores a token. Logout or deletion clears it. |

**Main success flow**

1. The Web app sends the user’s e-mail and password in `POST /api/v1/auth/login`.
2. The API counts the attempt. CMP-02 checks credentials and records login time.
3. The API resets the counter and returns 200 with a 60-minute token. The app stores it and opens “My routes”.
4. On logout the app removes the token. Copies remain valid until expiration.

**Alternative / exception flows**

**A1.** A wrong e-mail or password produces the same 401 message.

**A2.** Ten failures per e-mail and IP within 15 minutes block login and deletion for 15 minutes (Q-52). HTTP 429 gives the wait.

**A3.** An expired token or protected request’s 401 prompts login. The same account returns to a remembered page.

**A4.** Deletion confirms the password and removes the account and routes. HTTP 204 clears the session. Administrator (403), throttle (429) and password (422) refusals preserve both.

**E1.** After 5xx or no reply, the app suggests retrying. A1, A2 and E1 start no session.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-02-sequence.png" alt="UC-02 login, logout and deletion" width="680">

<div style="break-before: page"></div>

<a id="uc-03"></a>

#### 3.2.4 UC-03 — Plan a trip route

> **Owner:** İbrahim · **Cap:** 300 words · **Reviewer:** Deniz

| Field | Description |
| --- | --- |
| **Use case ID** | UC-03 |
| **Use case name** | Plan a trip route |
| **Related Project Plan task(s)** | T-03 (WBS-3.1, WBS-3.2), T-04 (WBS-4.2 to WBS-4.4)<br>T-05 through UC-08 |
| **Related functional requirement(s)** | FR-18 to FR-29, FR-64<br>FR-30 to FR-43 through UC-08 |
| **Actor(s)** | UT-02 — Traveler (primary)<br>UT-05 — LLM provider, UT-06 — Routing service (secondary, through UC-08) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-03 — Candidate selection and place search, CMP-04 — Route generation and text edits (LLM), CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | The traveler is logged in; active places exist. |
| **Post-condition(s)** | A draft is stored with its LLM calls linked; after A1, A3, A7 or E1 no draft is. |

**Main success flow**

1. `POST /api/v1/routes` carries the form and optional `language` (CR-05); the API validates it (FR-19).
2. CMP-04 checks the daily count; CMP-03 selects candidates (FR-22, FR-23).
3. CMP-05 loads place data; the generation counts (FR-29).
4. `generate_llm_route` sends entry budget, visit minutes, areas (#189, Q-94), explanation language (CR-05) and no personal data, then checks the answer (FR-24, FR-25).
5. `repair_or_own_route` passes it to CMP-05 (UC-08).
6. CMP-06's `create_draft` stores it, deleting expired drafts (FR-27, FR-64).
7. CMP-04 links the LLM calls; the API returns 201.

The accommodation map pick (#150) is merged (#165).

**Alternative / exception flows**

**A1, E2.** 422 names invalid fields; 401 asks to log in.

**A2.** With fewer than 30 matches, all are used.

**A3.** 422 `too_few_places`, before any LLM call.

**A4, A5.** Invalid answers return with their error; failing models pass to the next. At most 3 attempts in 22 s, 15 s per call (BR-12, CR-15, Q-77).

**A6.** CMP-05 orders the candidates, without explanations (FR-26), also when a day of the LLM’s route still does not fit after repair (Q-87).

**A7.** 429 with `Retry-After`.

**E1.** 503, also for an overlong day in Rotala's own route (Q-87, beyond the Specification).

<div style="break-before: page"></div>

**Sequence diagram**

![UC-03 route generation sequence](images/design/uc-03-sequence.png)

<div style="break-before: page"></div>

<a id="uc-04"></a>

#### 3.2.5 UC-04 — View route and map

> **Owner:** Hikmet · **Cap:** 190 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Use case ID** | UC-04 |
| **Use case name** | View route and map |
| **Related Project Plan task(s)** | T-08 (WBS-8.1, WBS-8.2) |
| **Related functional requirement(s)** | FR-54, FR-55, FR-56, FR-57, FR-58, FR-60 |
| **Actor(s)** | UT-02 — Traveler (primary)<br>UT-09 — Map tile server (secondary) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | The traveler is logged in and owns the route. |
| **Post-condition(s)** | No data has changed. |

**Main success flow**

1. The app requests the route. The API checks token and owner and locks the row for reading.
2. CMP-06 builds `StoredRoute`; CMP-05 splits the total.
3. Day 1 appears as list and map, with warnings as text (FR-54, FR-56 to FR-58).
4. Another day needs no new route request; the map may load tiles.
5. Selecting a visit loads `VisitDetails` in its own request, with the same checks (FR-55).

**Alternative / exception flows**

**A1.** An inactive place gets a warning that is not stored.

**A2.** If no tile loads, the map says so and the list stays.

**A3.** Narrow screens stack map and list.

**E1.** 404 "Route not found"; step 5 also has "Place not found in this route".

**E2.** 401 asks for a login, then shows the route again.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-04-sequence.png" alt="UC-04 route and map sequence" width="624">

<div style="break-before: page"></div>

<a id="uc-05"></a>

#### 3.2.6 UC-05 — Edit route in natural language

> **Owner:** İbrahim · **Cap:** 300 words · **Reviewer:** Deniz

| Field | Description |
| --- | --- |
| **Use case ID** | UC-05 |
| **Use case name** | Edit route in natural language |
| **Related Project Plan task(s)** | T-06 (WBS-6.1 to WBS-6.3) |
| **Related functional requirement(s)** | FR-23, FR-43, FR-44, FR-45, FR-46, FR-47, FR-48, FR-49, FR-63 |
| **Actor(s)** | UT-02 — Traveler (primary)<br>UT-05 — LLM provider (secondary)<br>UT-06 — Routing service (through UC-08) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-03 — Candidate selection and place search, CMP-04 — Route generation and text edits (LLM), CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | The traveler has opened their route at its current version. |
| **Post-condition(s)** | The route is stored at the next version, or stays unchanged. |

**Main success flow**

1. `POST /api/v1/routes/{route_id}/text-edits` carries `version`, `text`, and optional `clarification` and `language` (CR-05).
2. CMP-04 locks the route, checks the version and daily count, and counts the edit (FR-29).
3. `parse_edit` masks e-mail addresses and phone numbers (NFR-15) and returns a `RouteEdit` (FR-45, 10 s/call, CR-15).
4. A category weight or more days calls `regenerate` (15 s/call, CR-15) with the attempts and time left. It keeps required places and, unless a weight rises or drops to one, places of still-wanted categories (Q-82). Other changes call `apply_without_llm`, which repairs if a check fails (UC-08).
5. CMP-06 stores the next version (BR-10); the API returns 200 `applied` with `changes` (FR-48).

**Alternative / exception flows**

**A1.** `clarification` with a question and `options`; the answer returns with the original request and the question (BR-13).

**A2–A4, A6.** `rejected` with the supported changes; Turkish works like English (FR-49).

**A5.** `applied`, with a budget warning.

**E1.** 409 for another version, 404 for another traveler's route.

**E2.** 503; the edit still counts.

The Specification has no flow for 429 (FR-29) or `unchanged`, also 200 (Q-84 to Q-86).

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-05-sequence.png" alt="UC-05 text edit sequence" width="520">

<div style="break-before: page"></div>

<a id="uc-06"></a>

#### 3.2.7 UC-06 — Edit route manually

> **Owner:** Mustafa · **Cap:** 270 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Use case ID** | UC-06 |
| **Use case name** | Edit route manually |
| **Related Project Plan task(s)** | T-07 (WBS-7.1, WBS-7.2) |
| **Related functional requirement(s)** | FR-43, FR-50, FR-51, FR-52, FR-53, FR-63 |
| **Actor(s)** | UT-02 — Traveler (primary)<br>UT-06 — Routing service (through UC-08) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-03 — Candidate selection and place search, CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | The traveler's route is open at version v. |
| **Post-condition(s)** | Version v + 1 in the traveler's order (FR-53, BR-10); additions required, removals excluded (BR-06). |

**Main success flow**

1. The traveler removes, moves or adds a visit (FR-50 to FR-52).
2. For an addition, `GET /api/v1/places/search` (CMP-03) lists active places not in the route; the traveler picks one and a day.
3. The Web app sends `DELETE …/visits/{place_id}?version=`, `POST …/move` or `POST …/visits` with `version`; the API's `lock_route_for_change` locks the owner's route.
4. CMP-06 applies the change, keeping planned costs and explanations (FR-43).
5. `recalculate` rebuilds the days through CMP-05, without reordering or repair (UC-08 A2).
6. `replace_route_plan`, `stored_route`, one commit: 200 (NFR-05).

**Alternative / exception flows**

**A1.** Closed visit or full day: a warning; the change stays.

**A2.** No search result: the Web app says so.

**A3.** First visit up or last down: disabled; 422 `cannot_move`.

**A4.** A day's only visit: disabled; 422 `last_visit_of_day`.

**E1.** Not the owner's route: 404; old version: 409 (FR-63).

**E2.** Routing down: marked estimates (FR-32).

**E3.** A day past 48:00: `DayDoesNotFitError`, 422 (Q-69).

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-06-sequence.png" alt="UC-06 manual edit sequence" width="680">

<div style="break-before: page"></div>

<a id="uc-07"></a>

#### 3.2.8 UC-07 — Save and manage routes

> **Owner:** Hikmet · **Cap:** 190 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Use case ID** | UC-07 |
| **Use case name** | Save and manage routes |
| **Related Project Plan task(s)** | T-09 (WBS-9.1, WBS-9.2) |
| **Related functional requirement(s)** | FR-15, FR-59, FR-60, FR-61, FR-62, FR-63, FR-64 |
| **Actor(s)** | UT-02 — Traveler (primary) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | The traveler is logged in. |
| **Post-condition(s)** | The route is saved, renamed or deleted. A1, E1, E2 and cancelling change nothing. |

**Main success flow**

1. The traveler saves a draft: `PATCH` with `version` and `title`. `set_title` marks it saved and raises the version (FR-59).
2. "My routes" lists saved routes and drafts, newest change first (FR-60).
3. Opening a route continues in UC-04.

Every request checks the token first (401); a change then checks owner and version before it writes.

**Alternative / exception flows**

**A1.** 422 if the trimmed title does not have 1–200 characters, one of them visible.

**A2.** Without saved routes, the list offers "Plan a trip".

**A3.** Renaming sends the same `PATCH` from the list (FR-61); the same title changes nothing.

**A4.** After confirmation, `DELETE` with `version` removes a saved route or draft and its stops (FR-62).

**A5.** Saved routes store edits automatically.

**E1.** Another version gets 409 and "Reload" (FR-63).

**E2.** 404 "Route not found" (FR-15).

**Draft cleanup.** Before a new draft is stored for any traveler, drafts unchanged for 7 days are deleted, except locked ones (FR-64).

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-07-sequence.png" alt="UC-07 save and manage routes" width="567">

<div style="break-before: page"></div>

<a id="uc-08"></a>

#### 3.2.9 UC-08 — Validate and repair route

> **Owner:** Mustafa · **Cap:** 325 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Use case ID** | UC-08 |
| **Use case name** | Validate and repair route |
| **Related Project Plan task(s)** | T-05 (WBS-5.1 to WBS-5.3) |
| **Related functional requirement(s)** | FR-30, FR-31, FR-32, FR-33, FR-34, FR-35, FR-36, FR-37, FR-38, FR-39, FR-40, FR-41, FR-42, FR-43 |
| **Actor(s)** | No primary actor (included by UC-03, UC-05 and UC-06)<br>UT-06 — Routing service and UT-05 — LLM provider (secondary) |
| **Participating components** | CMP-03 — Candidate selection and place search, CMP-04 — Route generation and text edits (LLM), CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | Visits per day or none, candidates, required places, rules and a deadline. |
| **Post-condition(s)** | Timeline, meals, totals and warnings agree on the best route by FR-40. |

**Main success flow**

1. `load_place_data` reads hours, fees, visit times and legs, stored or from the routing service (FR-31).
2. CMP-04's `repair_or_own_route` calls `repair_route` with its deadline (BR-12).
3. `validate_route` builds days, legs and meals (FR-30, FR-33, FR-37) and checks hours, costs, load and day window (FR-34 to FR-36).
4. `reorder_day` shortens travel (FR-38); while violations remain and time is left, the repair moves, replaces or removes an optional visit, keeping the best route by FR-40 (FR-39).
5. The best route returns with totals and warnings (FR-42).

**Alternative / exception flows**

**A1.** Routing down, unroutable or island leg: marked estimates (FR-32, Q-79).

**A2.** Manual edit: steps 1 and 3 only (FR-53).

**A3.** Unrepairable: the best route with warnings (FR-40).

**A4.** Unschedulable required place: reason planned (#52, FR-41).

**A5.** Unknown hours or fee: a warning, never closed or free (FR-34).

**A6.** No usable LLM answer, or a day past 48:00 after repair: `own_route`, then step 4 (FR-26, Q-87).

**A7.** Planned (#52): CMP-04's `correct` callback, at most twice; CMP-05 never calls the LLM.

**E1.** Database down: nothing stored (NFR-05).

**E2.** Own route past 48:00: `DayDoesNotFit`; generation 503, text edit 200 unchanged.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-08-sequence.png" alt="UC-08 validate and repair sequence" width="620">

<div style="break-before: page"></div>

<a id="uc-09"></a>

#### 3.2.10 UC-09 — Collect and load place data

> **Owner:** Deniz · **Cap:** 190 words · **Reviewer:** İbrahim

| Field | Description |
| --- | --- |
| **Use case ID** | UC-09 |
| **Use case name** | Collect and load place data |
| **Related Project Plan task(s)** | T-01 (WBS-1.1, WBS-1.2) |
| **Related functional requirement(s)** | FR-01, FR-02, FR-04, FR-06, FR-65 |
| **Actor(s)** | UT-04 — Data maintainer (primary)<br>UT-07 — Place data sources (secondary) |
| **Participating components** | CMP-07 — Place data pipeline, CMP-08 — Data model |
| **Pre-condition(s)** | Migrations applied; database credentials and network access available. |
| **Post-condition(s)** | At least 300 active places span eight categories; incomplete categories keep active state (A1, A2); E1 leaves no partial place. |

**Sequence diagram**

![UC-09 collect and load place data](images/design/uc-09-sequence.png)

The loader reports inserted and updated places as one number (`places_upserted`); the spec counts them separately.

**Main success flow**

UT-04 runs `collect_istanbul_places`, `run_clean_pipeline` and `run_load_pipeline`. `LoadPlaces` upserts places, replaces child tables, keeps administrator deactivations (FR-65), deactivates missing places in complete categories, and prints upserted, deactivated, rejected and admin-kept counts.

**Alternative / exception flows**

- **A1:** Source errors reuse caches and mark categories incomplete (no deactivation).
- **A2:** Invalid records are rejected and block category deactivation.
- **A3:** Re-runs upsert without duplicates.
- **E1:** Database errors roll back cleanly.

<a id="uc-10"></a>

#### 3.2.11 UC-10 — Verify place hours and fees

> **Owner:** Deniz · **Cap:** 190 words · **Reviewer:** İbrahim

| Field | Description |
| --- | --- |
| **Use case ID** | UC-10 |
| **Use case name** | Verify place hours and fees |
| **Related Project Plan task(s)** | T-01 (WBS-1.3, WBS-1.4) |
| **Related functional requirement(s)** | FR-03, FR-05, FR-07 |
| **Actor(s)** | UT-04 — Data maintainer (primary)<br>UT-08 — Google Places API (secondary) |
| **Participating components** | CMP-07 — Place data pipeline, CMP-08 — Data model |
| **Pre-condition(s)** | Places loaded (UC-09); top 100 ranked. |
| **Post-condition(s)** | Top-100 hours and fees verified with source and date where an official page publishes them, else osm, default, synthetic (museums) or unknown; every active museum has both fees; no Google data stored. |

**Sequence diagram**

![UC-10 verify place hours and fees](images/design/uc-10-sequence.png)

A place closed for good is listed in the cleaner's `_DEACTIVATED_OVERRIDES`, not in the manual file as the spec says.

**Main success flow**

UT-04 edits `verified_places.json` from official sites; `CleanPlaces` applies it, `LoadPlaces` upserts, and `CheckGooglePlaces` reports transient UT-08 discrepancies.

**Alternative / exception flows**

- **A1:** Unpublished museum fees are synthetic, unsourced.
- **A2:** Quota stops checks, listing unchecked places.
- **A3:** Closures use `_DEACTIVATED_OVERRIDES` or UC-11.
- **A4:** Unpublished hours stay `osm`, `default`, `unknown`.
- **E1:** Missing source or date halts cleaner (CR-09).

<div style="break-before: page"></div>

<a id="uc-11"></a>

#### 3.2.12 UC-11 — Administer places and LLM usage

> **Owner:** İbrahim · **Cap:** 190 words · **Reviewer:** Deniz

| Field | Description |
| --- | --- |
| **Use case ID** | UC-11 |
| **Use case name** | Administer places and LLM usage |
| **Related Project Plan task(s)** | T-02 (WBS-2.2)<br>supports T-01 and T-11 |
| **Related functional requirement(s)** | FR-16, FR-60, FR-65, FR-66 |
| **Actor(s)** | UT-03 — Administrator (primary) |
| **Participating components** | CMP-02 — Accounts and administration, CMP-03 — Candidate selection and place search, CMP-08 — Data model |
| **Pre-condition(s)** | The caller has the role `admin` (BR-08). |
| **Post-condition(s)** | The place's active state is changed; the usage summary holds no personal data. |

**Main success flow**

1. On the API documentation page, `GET /api/v1/places/search` finds the place.
2. `PATCH /api/v1/admin/places/{place_id}` with `is_active` false deactivates it (FR-65).
3. CMP-03 stops offering it; its routes warn (FR-60).
4. `GET /api/v1/admin/llm-usage` takes `from` and `to`.
5. It returns daily requests by provider and outcome, and tokens (FR-66).

The search at step 1 needs the caller's route and excludes its visits.

**Alternative / exception flows**

**A1.** `?deactivated=true` lists deactivated places; `PATCH` reactivates (409 on a Wikidata conflict).

**A2.** Zeros; over 31 days: 422.

**E1.** 401 without a token, 403 for a traveler.

<div style="break-before: page"></div>

**Sequence diagram**

![UC-11 administration sequence](images/design/uc-11-sequence.png)

<div style="break-before: page"></div>

<a id="uc-13"></a>

#### 3.2.13 UC-13 — See public transport suggestions

| Field | Description |
| --- | --- |
| **Use case ID** | UC-13 |
| **Use case name** | See public transport suggestions *(merged #219, stretch feature)* |
| **Related Project Plan task(s)** | T-13 (WBS-13.1) |
| **Related functional requirement(s)** | FR-69 (NFR-04, NFR-26) |
| **Actor(s)** | UT-02 — Traveler (primary)<br>UT-10 — Google Routes (secondary, EI-09) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | The traveler has opened their route (UC-04). |
| **Post-condition(s)** | Route order, times, costs and warnings are unchanged; nothing is written to PostgreSQL. |

**Main success flow**

1. `RouteView` shows the route first, then calls `GET /api/v1/routes/{route_id}/transit?version=N` (CR-11).
2. The API checks the token (CMP-02), loads the owner’s route with a read lock, verifies `version`, calls `stored_route`, and commits to release the lock before calling Google.
3. `suggest_transit` builds each leg (from the accommodation or previous visit to each visit, skipping meals) and asks `TransitCalls` under one 8 s deadline, within the limits of §2.1.
4. The API returns `200 RouteTransit` with `Cache-Control: private, no-store`. The UI shows lines, stops, duration, colored paths (`"via Google"`) and a browser-only Google Maps directions link.

**Alternative / exception flows**

**A1.** Per-leg notice: `walking_shorter`, `no_transit`, `limit_reached` (incl. 60 s pause after 429) or `unavailable` (full queue, deadline or error).

**A2.** Cache hit (`23 h 50 min`, 10-min sweep) or shared in-flight call skips Google and the account count. Departures outside now + 5 min to + 100 days shift by whole weeks and set `estimated`.

**E1.** `200` with `available: false` when the key is missing, or when calls were needed and none was answered. Wrong token/owner/version returns `401`/`404`/`409` before calling Google.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-13-sequence.png" alt="UC-13 public transport suggestions sequence" width="580">

<div style="break-before: page"></div>

<a id="uc-14"></a>

#### 3.2.14 UC-14 — Get a museum card suggestion *(planned, #221)*

| Field | Description |
| --- | --- |
| **Use case ID** | UC-14 |
| **Use case name** | Get a museum card suggestion |
| **Related Project Plan task(s)** | T-14 (WBS-14.1) |
| **Related functional requirement(s)** | FR-05, FR-70 (NFR-28; extends UC-08) |
| **Actor(s)** | No primary actor; the route’s content triggers it. UT-05 — LLM provider words the result only until CR-07 (A2). |
| **Participating components** | CMP-01 — Web app, CMP-04 — Route generation and text edits (LLM), CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** | One card covers two or more visits, or a Turkish citizen’s route has a museum that accepts only the MüzeKart. The coverage is stored; a comparison also needs the card’s price, official source and check date. |
| **Post-condition(s)** | The total cost and budget check use the cheaper option or the mandatory card. CMP-05 computes all amounts. |

**Main success flow (planned)**

1. At UC-08’s total cost step, `check_costs` calls `price_admissions`.
2. It applies shared tickets (#167), adds up the single tickets for the visitor type and, for two or more covered visits, compares them with the card option: the card price plus any lost shared ticket or partly covered admission. Only verified fees count.
3. The cheaper option, or the mandatory card (A3), enters the total and the budget check. A card is charged on the day of its first entry.
4. CMP-06 stores the result as a versioned JSONB snapshot, so edits and reloads keep the planned prices. The web app shows the option, any saving, and the card price with its official source and check date.

**Alternative / exception flows (planned)**

**A1.** Single tickets cost the same or less: the route keeps them and says so.

**A2.** Under today’s FR-70, a fixed sentence replaces a failed LLM answer. CR-07 removes the LLM call, so the text is always fixed.

**A3.** Even one museum that accepts only the MüzeKart adds one MüzeKart at its official price, without single tickets there and without a claimed saving.

**E1.** Card data is missing, or the card covers fewer than two visits: no comparison, single tickets.

**E2.** The mandatory card has no official price, or a card-only visit is after the card’s or that place’s card cutoff, or at 19:00 or later: that fee is unknown, and the total reads “at least …” (FR-35).

**Product Owner decisions (#176, #221; CR-07 (#231) not merged)**

- The MuseumPass covers five calendar days in Istanbul time and ends at midnight after day five. It starts at the first visit entered with the card, even one a shared ticket could cover. Planned later: the best start day on 6–7 day trips (#231).
- The Basilica Cistern is an ordinary covered place, not card-only.
- A late card-only visit does not stop the comparison of the other visits. Repairing a closed visit comes before avoiding a late card-only visit.

**Still open:** the final verified coverage list, the card line on the route page and switching the feature on in production.

<div style="break-before: page"></div>

**Sequence diagram (planned, #221)**

![UC-14 planned museum card sequence](images/design/uc-14-sequence.png)

<div style="break-before: page"></div>

### 3.3 Data Flow Diagram

#### 3.3.1 Level 0 — Context Diagram

> **Owner:** Mustafa · **Cap:** 85 words · **Reviewer:** Celil

![DFD Level 0](images/design/dfd-level-0.png)

**Diagram notes**

Rotala exchanges data with ten external entities: the nine of Requirements Analysis §3.1 plus UT-10 Google Routes (§2.1, CR-11, #219). The correction prompt and corrected itinerary with UT-05 are planned (#52, §3.3.5).

#### 3.3.2 Level 1 — Main System Processes

> **Owner:** Mustafa · **Cap:** 370 words · **Reviewer:** Celil

<img src="images/design/dfd-level-1.png" alt="DFD Level 1" width="560">

<div style="break-before: page"></div>

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
| --- | --- | --- | --- | --- | --- |
| 1.0 | Manage place data | Collection command, verified top-100 hours & fees, verification request (UT-04); raw places (UT-07); live hours (UT-08); category defaults & admin-deactivation flags | Load & coverage summary, hours discrepancy list (UT-04); place data query (UT-07); place lookup query (UT-08); upserted places | D1 | FR-01 to FR-07, FR-65; UC-09, UC-10 |
| 2.0 | Plan route | Trip request (UT-02); proposed itinerary (UT-05); active places; daily usage; checked route (4.0) | Planning notice (UT-02); route prompt (UT-05); draft itinerary, candidates (4.0); draft route, expired-draft deletion; LLM call record | D1, D2, D3, D5 | FR-18 to FR-29, FR-64; UC-03 |
| 3.0 | Edit route | Edit request (UT-02); parsed changes, proposed itinerary (UT-05); stored route; active places; daily usage; checked route (4.0) | Edit reply (UT-02); edit and route prompts (UT-05); edited itinerary, candidates (4.0); edited route; LLM call record | D1, D2, D3, D5 | FR-23, FR-29, FR-43 to FR-53, FR-63; UC-05, UC-06 |
| 4.0 | Validate and repair route | Itinerary, candidates (2.0, 3.0); hours, fees & visit times; cached travel times; walking and driving times (UT-06); corrected itinerary (UT-05) | Checked route (2.0, 3.0); travel time request (UT-06); new travel times; correction prompt (UT-05); LLM call record | D1, D4, D5 | FR-30 to FR-43; UC-08 |
| 5.0 | Show and manage routes | Route request (UT-02); stored routes; place details; map tiles (UT-09); transit suggestions (UT-10) | Route view (UT-02); title and status, route deletion; tile request (UT-09); leg ends & departure time (UT-10) | D1, D2 | FR-54 to FR-62, FR-64, FR-69; UC-04, UC-07, UC-13 |
| 6.0 | Manage accounts | Credentials (UT-01); account deletion request (UT-02); stored account | Access token or error (UT-01); deletion result (UT-02); new or deleted account; route deletion | D2, D3 | FR-08 to FR-14, FR-17; UC-01, UC-02 |
| 7.0 | Administer places and LLM usage | Admin request (UT-03); places by name or status; LLM call records | Admin reply (UT-03); place status change | D1, D5 | FR-16, FR-60, FR-65, FR-66; UC-11 |

**Diagram notes**

Process 2.0 in the Requirements Analysis shows a planning notice. A successful `POST /api/v1/routes` also returns the full stored route.

Stores: D1 Places (five tables), D2 Routes (three tables), D3 Users, D4 Travel times, D5 LLM calls. Transit answers stay in memory only (< 24 h, never in D1–D5); local dish suggestions come from code on read (CR-06). 4.0's correction flows, including their LLM call record, are planned (#52).

<div style="break-before: page"></div>

#### 3.3.3 Level 2 — 1.0 Manage place data

> **Owner:** Deniz · **Cap:** 230 words · **Reviewer:** İbrahim

| Field | Description |
| --- | --- |
| **Parent process ID and name** | 1.0 Manage place data |
| **Related Project Plan subtask** | T-01 (WBS-1.1 to WBS-1.4) |
| **Related use case(s)** | UC-09, UC-10 |
| **Related functional requirement(s)** | FR-01 to FR-07, FR-65 |
| **Reason for decomposition** | Separates collection, offline cleaning and verification, transactional database loading, and transient live hour checks. |

![DFD Level 2 of 1.0 Manage place data](images/design/dfd-level-2-place-data.png)

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
| --- | --- | --- | --- | --- |
| 1.1 | Collect raw places | Collection command; Raw OSM elements & Wikidata Q-IDs | Place data query; Raw places & coverage report | Query UT-07, cache snapshots, report coverage. |
| 1.2 | Clean and enrich places | Raw places & coverage report; Verified top-100 hours & fees | Cleaned places & completeness flags; Cleaned place hours | Filter to Istanbul, deduplicate, normalize, apply verified and museum data. |
| 1.3 | Load and reconcile places | Cleaned places & completeness flags; Category defaults & admin-deactivation flags | Upserted places, hours, fees & deactivations; Load & coverage summary | Upsert places transactionally; guard incomplete and admin-deactivated places. |
| 1.4 | Check live hours | Verification request; Cleaned place hours; Live hours & business status | Place lookup query; Hours discrepancy list | Compare `cleaned_places.json` with UT-08 transiently (NFR-30). |

**Diagram notes**

Subprocess 1.4 reads `cleaned_places.json` from 1.2 (`Cleaned place hours`) rather than D1; Level 1 flow `D1 → 1.0` drops `Stored top-place hours` to balance.

#### 3.3.4 Level 2 — 2.0 Plan route

> **Owner:** İbrahim · **Cap:** 230 words · **Reviewer:** Deniz

| Field | Description |
| --- | --- |
| **Parent process ID and name** | 2.0 Plan route |
| **Related Project Plan subtask** | T-03 (WBS-3.1, WBS-3.2), T-04 (WBS-4.2 to WBS-4.4) |
| **Related use case(s)** | UC-03 |
| **Related functional requirement(s)** | FR-18 to FR-29, FR-64 |
| **Reason for decomposition** | Separates the request checks, candidate selection (CMP-03), the LLM calls (CMP-04) and storing (CMP-06), each with its own data stores. |

![DFD Level 2 of 2.0 Plan route](images/design/dfd-level-2-plan-route.png)

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
| --- | --- | --- | --- | --- |
| 2.1 | Check trip request | Trip request; Daily usage | Checked trip request; Planning notice | Validate the form (FR-19); refuse over the daily limit (FR-29). |
| 2.2 | Select candidate places | Checked trip request; Active places | Candidates, trip values; Planning notice | Rank up to 60 candidates (FR-22, FR-23). |
| 2.3 | Generate draft itinerary | Candidates, trip values; Proposed itinerary | Route prompt; Daily usage; LLM call record; Draft itinerary; Candidates | Count the generation, ask the LLM and check its answer (FR-24 to FR-26). |
| 2.4 | Store draft route | Checked route | Draft route; Expired-draft deletion; LLM call record; Planning notice | Store the draft, link its LLM calls (FR-27, FR-28, FR-64). |

**Diagram notes**

Planning notice is a refusal (422, 429, 503) or, from 2.4, the stored route of the 201 answer; Level 1 balances with one flow. Without a usable answer (FR-26) 2.3 sends no itinerary and 4.0 orders the candidates itself.

<div style="break-before: page"></div>

#### 3.3.5 Level 2 — 4.0 Validate and repair route

> **Owner:** Mustafa · **Cap:** 225 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Parent process ID and name** | 4.0 Validate and repair route |
| **Related Project Plan subtask** | T-05 (WBS-5.1 to WBS-5.3) |
| **Related use case(s)** | UC-08 |
| **Related functional requirement(s)** | FR-30 to FR-43 |
| **Reason for decomposition** | Separates travel times, loaded once, from the timeline, checks and repair loop. |

![DFD Level 2 of 4.0 Validate and repair route](images/design/dfd-level-2-validate-route.png)

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
| --- | --- | --- | --- | --- |
| 4.1 | Get travel times | Draft or edited itinerary, candidates; cached travel times; walking and driving times | Itinerary with leg times; travel time request; new travel times | Reuse D4, ask UT-06 for missing pairs, estimate the rest (FR-31, FR-32). |
| 4.2 | Build timeline | Itinerary with leg times; repaired itinerary; hours, fees & visit times | Timed route | Choose walking or driving, place meals (FR-30, FR-33, FR-37). |
| 4.3 | Check route | Timed route; hours, fees & visit times | Checked route; violations, candidates | Check hours, costs, load and day window (FR-34 to FR-36). |
| 4.4 | Repair route | Violations, candidates; corrected itinerary | Repaired itinerary; correction prompt; LLM call record | Reorder, move, replace or remove visits; keep the best route (FR-38 to FR-40). |

**Diagram notes**

4.1 loads legs for visits and candidates once; 4.4 sends repaired itineraries to 4.2 without new travel times. Without a usable itinerary, 4.4 starts from `own_route` (FR-26). Corrections and their LLM call record are planned (#52); CR-12 meal repair (#226) is open and not shown. Manual edits stop at 4.3 (FR-53).

#### DFD Updates from Requirements Analysis

> **Owner:** All five members · **Cap:** 120 words · **Reviewer:** Each author’s reviewer in issue #163

| Diagram / process affected | Change from Requirements Analysis | Reason for change | Related requirement or design component |
| --- | --- | --- | --- |
| Level 0 | Added UT-10 Google Routes | Information-only transit suggestions merged (#219) | CR-11, FR-69, EI-09, UC-13, CMP-06 |
| Level 1 | Dropped *stored top-place hours*; added UT-10 on 5.0 | Balances §3.3.3; transit stays in memory only | FR-07, FR-69, EI-09, UC-13 |
| Level 2 · 1.0 | Replaced `D1 → 1.4` with `1.2 → 1.4` (`Cleaned place hours`) | `check_google_places.py` reads `cleaned_places.json` from 1.2; drop flow on Level 1 | FR-07, NFR-30, CMP-07 |
| Level 2 · 2.0 | Added `2.4 → D5` and `2.4 → Traveler` | The code links the LLM calls to the stored draft and returns it with 201 | FR-27, FR-28, CMP-04, CMP-06 |
| Level 2 · 4.0 | *Repaired itinerary* into 4.2 | Reuses loaded legs | FR-39 |
