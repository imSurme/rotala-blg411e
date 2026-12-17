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
|  |  | Deniz İnan Doğan |  |  |  |
|  |  | İbrahim Mert Sürme |  |  |  |
|  |  | Mustafa Çağşak |  |  |  |
| 0.2 | 2026-12-16 | Deniz İnan Doğan | §3.1.3, §3.1.7, §3.2.10, §3.2.11, §3.3.3, DFD Updates | Added | CMP-03 and CMP-07 class diagrams, UC-09 and UC-10 sequences, updated Level 2 DFD for 1.0 |
| 0.3 | 2026-12-16 | İbrahim Mert Sürme (with Claude) | §3.1.4, §3.2.4, §3.2.6, §3.2.12, §3.3.4, DFD Updates | Added | CMP-04 class diagrams, UC-03, UC-05 and UC-11 sequences, updated Level 2 DFD for 2.0 |
| 0.5 | 2026-12-17 | Hikmet Gültekin | §1, §3.1, §3.1.1, §3.2.1, §3.2.5, §3.2.8 | Added | Introduction, CMP-01 class diagrams, coverage matrix check, UC-04 and UC-07 sequences |

---

## 1. Introduction

> **Owner:** Hikmet · **Cap:** 200 words · **Reviewer:** Celil

Rotala plans day-by-day trips in Istanbul. A large language model (LLM) only selects, orders and explains places from Rotala's own database. Deterministic code then checks and repairs the route against opening hours, fees, travel times and the budget. Travelers can edit, save and reopen their routes.

This document turns the Requirements Specification into a design. §2 shows the architecture and the eight components, CMP-01 to CMP-08. §3.1 gives their classes, §3.2 follows each use case through them, and §3.3 shows how data flows between processes and stores.

The design describes the code on `main`. Parts that are not merged yet are marked "planned" with their issue number.

<div style="break-before: page"></div>

## 2. System Architecture

### 2.1 System Architecture Diagram

> **Owner:** Celil · **Cap:** 650 words · **Reviewer:** Mustafa

`docs/images/design/architecture.mmd` · `docs/images/design/architecture.png`

#### Internal Components

#### External Components

**System architecture notes**

**Architectural decisions and constraints**

| Pattern | Where it appears | Why |
| --- | --- | --- |
|  |  |  |

### 2.2 Component (Package) Diagram

> **Owner:** Celil · **Cap:** 550 words · **Reviewer:** Mustafa

`docs/images/design/components.mmd` · `docs/images/design/components.png`

**Component diagram notes** · The API entry point (`backend/app/main.py` and `backend/app/api/`) has no component ID. Under `backend/app/`, `core/`, `schemas/errors.py` and `schemas/dates.py` provide shared support. Short paths below start there.

| ID | Component | Code on main | Plan task |
| --- | --- | --- | --- |
| CMP-01 | Web app | `frontend/src/` | T-02, T-03, T-06–T-09 |
| CMP-02 | Accounts and administration | `backend/app/auth/`, `admin/` | T-02 |
| CMP-03 | Candidate selection and place search | `backend/app/candidates/`, `places/`, `geo/` | T-03, T-04, T-07 |
| CMP-04 | Route generation and text edits (LLM) | `backend/app/generation/`, `llm/` | T-04, T-06 |
| CMP-05 | Route engine | `backend/app/route_engine/` | T-05 |
| CMP-06 | Saved routes and manual edits | `backend/app/saved_routes/`, `manual_edits/` | T-07, T-09 |
| CMP-07 | Place data pipeline | `data/scripts/` | T-01 |
| CMP-08 | Data model | `backend/app/models/`, `db/`, `backend/migrations/` | T-01, T-02 |

#### Component and Service Responsibilities

| Component | Responsibility | Inputs | Outputs | Provided interface | Dependencies |
| --- | --- | --- | --- | --- | --- |
| CMP-01 |  |  |  |  |  |
| CMP-02 |  |  |  |  |  |
| CMP-03 |  |  |  |  |  |
| CMP-04 |  |  |  |  |  |
| CMP-05 |  |  |  |  |  |
| CMP-06 |  |  |  |  |  |
| CMP-07 |  |  |  |  |  |
| CMP-08 |  |  |  |  |  |
| API entry point |  |  |  |  |  |

<div style="break-before: page"></div>

## 3. Low Level Design

### 3.1 Class Diagrams

> **Owner:** Hikmet · **Cap:** 40 words · **Reviewer:** Celil

Each component has its own diagrams. `«utility»` marks a module of functions and `«React component»` a user interface component. `+` is public, `-` private and `?` optional. White boxes belong to another diagram.

#### 3.1.1 CMP-01 — Web app

> **Owner:** Hikmet · **Cap:** 120 words · **Reviewer:** Celil

![CMP-01 pages and their props](images/design/cmp-01-class.png)

`App` shows one page at a time and passes it data and callbacks as props. Pages never call the API themselves. `TripForm` stays mounted but hidden, so its values survive a new login to the same account. `RouteView` draws each day with `RouteMap`.

![CMP-01 session and API modules](images/design/cmp-01-class-support.png)

`withSession` sends a request with the current token and ends only the session that received a 401. The `api/*` modules turn every answer into a result such as `SubmitResult`, so pages handle no HTTP codes. They and the callbacks that use them return promises of the types shown. `StoredRoute` and `RouteSummary` are generated from the API's schema (CMP-06, NFR-23).

#### 3.1.2 CMP-02 — Accounts and administration

> **Owner:** Celil · **Cap:** 120 words · **Reviewer:** Mustafa

`docs/images/design/cmp-02-class.mmd` · `docs/images/design/cmp-02-class.png`

#### 3.1.3 CMP-03 — Candidate selection and place search

> **Owner:** Deniz · **Cap:** 120 words · **Reviewer:** İbrahim

![CMP-03 class diagram](images/design/cmp-03-class.png)

`CMP-03` groups three utilities (`candidates/selection.py`, `places/search.py`, `geo/istanbul.py`) and owns `schemas/candidate.py` and `schemas/place.py`. `CandidateSelection` queries active PostGIS places matching interests or `required_place_ids`, converts EUR fees via `Settings.eur_try_rate`, resolves districts and real `closed_weekdays`, filters `removed_place_ids` and mainland-trip islands, and ranks up to 60 `CandidatePlace` records city-wide (plus active required places; planned #183: at most 20 per district while other districts qualify; `select_candidates_for_route` enforces `user_id` ownership). `PlaceSearch` matches active places by folded name (`app.core.text.fold`) or main category, excluding route stops and reusing `resolve_district`. `IstanbulGeo` caches `istanbul_boundary.json` for database-free ray-casting in the trip request's accommodation check (`CMP-04`).

#### 3.1.4 CMP-04 — Route generation and text edits (LLM)

> **Owner:** İbrahim · **Cap:** 120 words · **Reviewer:** Deniz

CMP-04 also holds `text_edits/`. The first figure shows its operations, the second its schema files (`trip.py`, `llm_route.py`, `llm_edit.py`, `text_edit.py`), the prompt's `TripPreferences` and the parser's `RouteEdit` and `PlaceAddition`. Operations list domain parameters without defaults; the injected settings, session factory, `completion`, `started`, `now`, `deadline` and `clock` are left out.

`LLMClient.attempt` tries the models of a chain in order and returns `ok`, `invalid_output` or `no_provider`. `DbCallRecorder`, the client's `CallRecorder`, commits each attempt's `llm_calls` rows (FR-28). `generate_llm_route` and `parse_edit` send an invalid answer back with its error, at most twice (BR-12). `repair_or_own_route` hands the answer, or Rotala's own ordering, to CMP-05.

<div style="break-before: page"></div>

![CMP-04 operations](images/design/cmp-04-class.png)

![CMP-04 schemas](images/design/cmp-04-class-schemas.png)

<div style="break-before: page"></div>

#### 3.1.5 CMP-05 — Route engine

> **Owner:** Mustafa · **Cap:** 120 words · **Reviewer:** Celil

`docs/images/design/cmp-05-class.mmd` · `docs/images/design/cmp-05-class.png`

#### 3.1.6 CMP-06 — Saved routes and manual edits

> **Owner:** Celil · **Cap:** 120 words · **Reviewer:** Mustafa

`docs/images/design/cmp-06-class.mmd` · `docs/images/design/cmp-06-class.png`

#### 3.1.7 CMP-07 — Place data pipeline

> **Owner:** Deniz · **Cap:** 120 words · **Reviewer:** İbrahim

![CMP-07 class diagram](images/design/cmp-07-class.png)

`CMP-07` implements the four-stage offline pipeline in `data/scripts/`. `CollectPlaces` runs `OverpassCollector` (using `BoundingBox`, mirror fallback and dated caches) and `WikidataCollector` (batched SPARQL), audits Wikidata links, and writes `collected_places.json` and `coverage_report.json`. `CleanPlaces` filters to Istanbul's province polygon, deduplicates shared Wikidata IDs, parses OSM hours and fees, and overlays `verified_places.json` plus dual museum visitor fees. `LoadPlaces` upserts `CMP-08` `Place` tables in one transaction while preserving administrator deactivations and incomplete categories. `CheckGooglePlaces` queries Google Places through the `GooglePlacesLookup` interface (implemented by `GooglePlacesClient`) to check `cleaned_places.json` transiently without persisting Google data (`NFR-30`).

#### 3.1.8 CMP-08 — Data model

> **Owner:** Celil · **Cap:** 120 words · **Reviewer:** Mustafa

`docs/images/design/cmp-08-class.mmd` · `docs/images/design/cmp-08-class.png`

<div style="break-before: page"></div>

### 3.2 Sequence or Collaboration Diagrams

#### 3.2.1 Use Case Design Coverage Matrix

> **Owner:** Hikmet · **Cap:** 250 words · **Reviewer:** Celil

The matrix links each use case to its requirements, components and diagram. As in the Requirements Analysis, the Product Owner left out the optional UC-12 to UC-14.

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

<div style="break-before: page"></div>

<a id="uc-01"></a>

#### 3.2.2 UC-01 — Register an account

> **Owner:** Celil · **Cap:** 190 words · **Reviewer:** Mustafa

| Field | Description |
| --- | --- |
| **Use case ID** | UC-01 |
| **Use case name** | Register an account |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-08, FR-09, FR-10 |
| **Actor(s)** | UT-01 — Guest (primary) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-08 — Data model |
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-01-sequence.mmd` · `docs/images/design/uc-01-sequence.png`

The registration notice omits the legal basis required by NFR-16. Q-70 remains open.

**Main success flow**

**Alternative / exception flows**

<a id="uc-02"></a>

#### 3.2.3 UC-02 — Log in and log out

> **Owner:** Celil · **Cap:** 190 words · **Reviewer:** Mustafa

| Field | Description |
| --- | --- |
| **Use case ID** | UC-02 |
| **Use case name** | Log in and log out |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-11, FR-12, FR-13, FR-14, FR-17 |
| **Actor(s)** | UT-01 — Guest (log in)<br>UT-02 — Traveler (log out, delete account)<br>UT-03 — Administrator (log out) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-08 — Data model |
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-02-sequence.mmd` · `docs/images/design/uc-02-sequence.png`

**Main success flow**

**Alternative / exception flows**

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

1. `POST /api/v1/routes` carries the form; the API validates it (FR-19).
2. CMP-04 checks the daily count; CMP-03 selects candidates (FR-22, FR-23).
3. CMP-05 loads place data; the generation counts (FR-29).
4. `generate_llm_route` sends the prompt without personal data and checks the answer (FR-24, FR-25).
5. `repair_or_own_route` passes it to CMP-05 (UC-08).
6. CMP-06's `create_draft` stores it, deleting expired drafts (FR-27, FR-64).
7. CMP-04 links the LLM calls; the API returns 201.

The map pick (#150) is planned.

**Alternative / exception flows**

**A1, E2.** 422 names invalid fields; 401 asks to log in.

**A2.** All matches are used.

**A3.** 422 `too_few_places`, before any LLM call.

**A4, A5.** Invalid answers return with their error; failing models pass to the next. At most 3 attempts in 22 s (BR-12, Q-77).

**A6.** CMP-05 orders the candidates, without explanations (FR-26).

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

1. The app requests the route. The API checks token and owner.
2. CMP-06 builds `StoredRoute`; CMP-05 splits the total.
3. Day 1 appears as list and map, with warnings as text (FR-54, FR-56 to FR-58).
4. Another day needs no request.
5. Selecting a visit loads `VisitDetails` (FR-55).

Planned (#147): the screen for step 5 and the transport estimate.

**Alternative / exception flows**

**A1.** An inactive place gets an unstored warning.

**A2.** If no tile loads, the map says so and the list stays.

**A3.** Narrow screens stack map and list.

**E1.** 404 "Route not found".

**E2.** 401 asks for a login, then shows the route again.

<div style="break-before: page"></div>

**Sequence diagram**

![UC-04 route and map sequence](images/design/uc-04-sequence.png)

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

1. `POST /api/v1/routes/{route_id}/text-edits` carries `version` and `text`.
2. CMP-04 locks the route, checks the version and daily count, and counts the edit (FR-29).
3. `parse_edit` masks e-mail addresses and phone numbers (NFR-15) and returns a `RouteEdit` (FR-45).
4. A category weight or more days calls `regenerate`, which keeps the required places and, unless a weight rises, places of still-wanted categories (Q-82); other changes call `apply_without_llm`. Both repair through CMP-05 (UC-08).
5. CMP-06 stores the next version (BR-10); the API returns 200 `applied` with `changes` (FR-48).

The edit box (#149) is planned.

**Alternative / exception flows**

**A1.** `clarification` with a question and `options`; the answer returns with the original request and the question (BR-13).

**A2–A4, A6.** `rejected` with the supported changes; Turkish works like English (FR-49).

**A5.** `applied`, with a budget warning.

**E1.** 409 for another version, 404 for another traveler's route.

**E2.** 503; the edit still counts.

The Specification has no flow for 429 (FR-29) or `unchanged`, also 200 (Q-84 to Q-86).

<div style="break-before: page"></div>

**Sequence diagram**

![UC-05 text edit sequence](images/design/uc-05-sequence.png)

<div style="break-before: page"></div>

<a id="uc-06"></a>

#### 3.2.7 UC-06 — Edit route manually

> **Owner:** Mustafa · **Cap:** 190 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Use case ID** | UC-06 |
| **Use case name** | Edit route manually |
| **Related Project Plan task(s)** | T-07 (WBS-7.1, WBS-7.2) |
| **Related functional requirement(s)** | FR-43, FR-50, FR-51, FR-52, FR-53, FR-63 |
| **Actor(s)** | UT-02 — Traveler (primary)<br>UT-06 — Routing service (through UC-08) |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-03 — Candidate selection and place search, CMP-05 — Route engine, CMP-06 — Saved routes and manual edits, CMP-08 — Data model |
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-06-sequence.mmd` · `docs/images/design/uc-06-sequence.png`

The manual edit screen is planned under #148. The API is on main.

**Main success flow**

**Alternative / exception flows**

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
| **Post-condition(s)** | The route is saved, renamed or deleted. A1, E1 and cancelling change nothing. |

**Main success flow**

1. The traveler saves a draft under a title. `set_title` marks it saved and raises the version (FR-59).
2. "My routes" lists saved routes and drafts, newest change first (FR-60).
3. Opening a route continues in UC-04.

Every request first checks the token.

**Alternative / exception flows**

**A1.** 422 names the title.

**A2.** The empty list offers "Plan a trip".

**A3.** Renaming repeats step 1 from the list (FR-61).

**A4.** After confirmation, the API deletes the route and its stops (FR-62). Its button for drafts is planned (#128).

**A5.** Saved routes store edits automatically.

**E1.** An old version gets 409 and "Reload" (FR-63).

**E2.** 404 "Route not found" (FR-15).

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-07-sequence.png" alt="UC-07 save and manage routes" width="600">

<a id="uc-08"></a>

#### 3.2.9 UC-08 — Validate and repair route

> **Owner:** Mustafa · **Cap:** 300 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Use case ID** | UC-08 |
| **Use case name** | Validate and repair route |
| **Related Project Plan task(s)** | T-05 (WBS-5.1 to WBS-5.3) |
| **Related functional requirement(s)** | FR-30, FR-31, FR-32, FR-33, FR-34, FR-35, FR-36, FR-37, FR-38, FR-39, FR-40, FR-41, FR-42, FR-43 |
| **Actor(s)** | No primary actor (included by UC-03, UC-05 and UC-06)<br>UT-06 — Routing service and UT-05 — LLM provider (secondary) |
| **Participating components** | CMP-03 — Candidate selection and place search, CMP-04 — Route generation and text edits (LLM), CMP-05 — Route engine, CMP-08 — Data model |
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-08-sequence.mmd` · `docs/images/design/uc-08-sequence.png`

LLM correction and a reason for each unscheduled required place are planned under #52 (A4, FR-41).

**Main success flow**

**Alternative / exception flows**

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

### 3.3 Data Flow Diagram

#### 3.3.1 Level 0 — Context Diagram

> **Owner:** Mustafa · **Cap:** 100 words · **Reviewer:** Celil

`docs/images/design/dfd-level-0.drawio` · `docs/images/design/dfd-level-0.png`

**Diagram notes**

#### 3.3.2 Level 1 — Main System Processes

> **Owner:** Mustafa · **Cap:** 450 words · **Reviewer:** Celil

`docs/images/design/dfd-level-1.drawio` · `docs/images/design/dfd-level-1.png`

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
| --- | --- | --- | --- | --- | --- |
| 1.0 | Manage place data |  |  |  |  |
| 2.0 | Plan route |  |  |  |  |
| 3.0 | Edit route |  |  |  |  |
| 4.0 | Validate and repair route |  |  |  |  |
| 5.0 | Show and manage routes |  |  |  |  |
| 6.0 | Manage accounts |  |  |  |  |
| 7.0 | Administer places and LLM usage |  |  |  |  |

**Diagram notes**

Process 2.0 in the Requirements Analysis shows a planning notice. A successful `POST /api/v1/routes` also returns the full stored route.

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

Subprocess 1.4 reads `cleaned_places.json` from 1.2 (`Cleaned place hours`) rather than D1; Level 1 flow `D1 → 1.0` should drop `Stored top-place hours` to balance.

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

> **Owner:** Mustafa · **Cap:** 230 words · **Reviewer:** Celil

| Field | Description |
| --- | --- |
| **Parent process ID and name** | 4.0 Validate and repair route |
| **Related Project Plan subtask** |  |
| **Related use case(s)** |  |
| **Related functional requirement(s)** |  |
| **Reason for decomposition** |  |

`docs/images/design/dfd-level-2-validate-route.drawio` · `docs/images/design/dfd-level-2-validate-route.png`

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
| --- | --- | --- | --- | --- |
| 4.1 | Get travel times |  |  |  |
| 4.2 | Build timeline |  |  |  |
| 4.3 | Check route |  |  |  |
| 4.4 | Repair route |  |  |  |

**Diagram notes**

#### DFD Updates from Requirements Analysis

> **Owner:** All five members · **Cap:** 120 words · **Reviewer:** Each author’s reviewer in issue #163

| Diagram / process affected | Change from Requirements Analysis | Reason for change | Related requirement or design component |
| --- | --- | --- | --- |
| Level 0 |  |  |  |
| Level 1 |  |  |  |
| Level 2 · 1.0 | Replaced `D1 → 1.4` with `1.2 → 1.4` (`Cleaned place hours`) | `check_google_places.py` reads `cleaned_places.json` from 1.2; drop flow on Level 1 | FR-07, NFR-30, CMP-07 |
| Level 2 · 2.0 | Added `2.4 → D5` and `2.4 → Traveler` | The code links the LLM calls to the stored draft and returns it with 201 | FR-27, FR-28, CMP-04, CMP-06 |
| Level 2 · 4.0 |  |  |  |
