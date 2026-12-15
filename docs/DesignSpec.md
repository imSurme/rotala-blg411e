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
| 0.2 | 2026-12-15 | Celil Aslan | §2, §3.1, §3.2 | Added | Architecture, packages, CMP-02, CMP-06, CMP-08 and account flows |
|  |  | Deniz İnan Doğan |  |  |  |
|  |  | İbrahim Mert Sürme |  |  |  |
|  |  | Mustafa Çağşak |  |  |  |
|  |  | Hikmet Gültekin |  |  |  |

---

## 1. Introduction

> **Owner:** Hikmet · **Cap:** 200 words · **Reviewer:** Celil

The introduction and cover share the 200-word cap.

<div style="break-before: page"></div>

## 2. System Architecture

### 2.1 System Architecture Diagram

![Rotala deployment and request paths](images/design/architecture.png)

#### Internal Components

Render’s content delivery network (CDN) serves the Web app. React manages the forms and Leaflet draws routes in the browser. The app sends JSON and access tokens directly to FastAPI over HTTPS. This preserves client addresses for login limits (NFR-11). Administrators use FastAPI’s interactive documentation to manage places and inspect usage.

We host the API and Neon in Frankfurt to reduce network delays on database queries. PostgreSQL stores accounts, routes, travel times and model calls. PostGIS stores coordinates. The maintainer runs the Place data pipeline separately to load places. Travelers avoid collection delays but may see outdated information (NFR-01, NFR-27).

<div style="break-before: page"></div>

#### External Components

Rotala requires internet access and handles each service’s limits differently.

| Service | What Rotala sends and receives | Limits and response |
| --- | --- | --- |
| Gemini and Groq | LiteLLM sends preferences and candidates to a large language model (LLM) for ordered visits and explanations. The text edit parser masks email addresses and phone numbers before sending requests (NFR-15). | Gemini allows 500 requests/day for 3.5 Flash Lite and 20 for 3.8 Flash (EI-01). We measured 1,000 requests/day in November for Groq’s `openai/gpt-oss-120b` (EI-02). [Groq’s public page](https://console.groq.com/docs/rate-limits) listed 100 on 15 December 2026. Both sources give 8,000 tokens/minute and 200,000/day. |
| OpenRouteService | The engine sends coordinates for walking and driving times. It reuses routed times between places by direction and mode. | EI-03 allows 500 requests/day and 40/minute. `Settings` limits each request to 3,500 elements and 5 s by default. After transient failures, `distance.py` pauses calls for 60 s and Rotala flags estimated times. |
| OpenStreetMap | Leaflet requests visible map tiles and credits contributors (NFR-29). | The browser caches tiles. The list still works without them. |
| Overpass and Wikidata | The pipeline collects OpenStreetMap features and adds Wikidata facts through SPARQL. | It caches responses and delays retries to limit traffic. |
| Google Places | The maintainer checks opening hours and business status for 100 places by default. | The script lists unchecked places when quota runs out. Rotala stores no Google content (NFR-30). |

**System architecture notes**

Our five developers maintain a modular layered monolith. Routers validate REST requests, services apply rules and SQLAlchemy sessions access PostgreSQL. For classroom use, a single deployment simplifies transactions and avoids network calls between microservices (NFR-05, NFR-25). Login and generation must scale together.

**Architectural decisions and constraints**

- **Correctness (NFR-14, NFR-27).** The LLM selects places from our database. Prompts omit account and accommodation data. Python rejects unknown or repeated IDs, checks for 1–13 visits per day and repairs schedules using stored hours and fees. LLM correction remains planned (#52).
- **Time and cost (NFR-01, NFR-04, NFR-26).** By default, `llm/client.py` tries Flash Lite first, then Groq and Flash if earlier calls fail. Text edits use only the first two. Each call has a default 10 s timeout. Rotala retries invalid answers twice with feedback (BR-12). If all models fail, Rotala orders places without explanations. `generation/service.py` applies the 25 s budget from `llm/route_generation.py`, reserving 3 s for repair. If preparation consumes 22 s, the API returns 503 without counting against the default five generations per traveler per day.
- **Security (NFR-07, NFR-10, FR-15).** Rotala stores Argon2id password hashes and signs 60-minute access tokens. The API checks ownership in every traveler route query and returns 404 for another owner’s route. Each protected request requires an account lookup.
- **Concurrent writes (NFR-05, BR-10).** `lock_route_for_change` locks the route before comparing versions. Writers wait for commit or rollback. A stale version returns 409 and requires reloading.
- **Availability (NFR-06).** [Render Free](https://render.com/docs/free) sleeps after 15 idle minutes and Neon after about five. Each deployed page load sends one `GET /health/ready` to wake both. Render may take a minute. We run `scripts/warm_up.py` ten minutes before the demo and keep Docker Compose available locally.

These examples show how we reuse code and data.

| Pattern | Example | Purpose |
| --- | --- | --- |
| Dependency injection | FastAPI `Depends(get_db)` | Each request reuses one session. |
| Strategy | `LLMClient.attempt` accepts `parse` | Validators reuse the same fallback logic. |
| Association table mapping | `RouteInterest` | Routes can share categories. |

<div style="break-before: page"></div>

### 2.2 Component (Package) Diagram

<img src="images/design/components.png" alt="Package imports and the browser interface" width="485">

**Component diagram notes**

Solid arrows point to imported packages. The dotted arrow shows HTTPS. Only §2.1 shows external services and the database. The API entry point groups `main.py` and `api/`. Shared support comprises `core/`, `schemas/errors.py` and `schemas/dates.py`. Paths without a top-level folder start under `backend/app/`.

Within Shared support, `core/` logs requests without personal data (NFR-32). The startup logger imports `ROUTE_MODELS` from 04, so it depends on the model client.

<div style="break-before: page"></div>

This table links each component to its code and Project Plan tasks.

| ID | Component | Code on main | Plan task |
| --- | --- | --- | --- |
| CMP-01 | Web app | `frontend/src/` | T-02, T-03, T-06–T-09 |
| CMP-02 | Accounts and administration | `auth/`, `admin/` | T-02 |
| CMP-03 | Candidate selection and place search | `candidates/`, `places/`, `geo/` | T-03, T-04, T-07 |
| CMP-04 | Route generation and text edits (LLM) | `generation/`, `llm/` | T-04, T-06 |
| CMP-05 | Route engine | `route_engine/` | T-05 |
| CMP-06 | Saved routes and manual edits | `saved_routes/`, `manual_edits/` | T-07, T-09 |
| CMP-07 | Place data pipeline | `data/scripts/` | T-01 |
| CMP-08 | Data model | `models/`, `db/`, `backend/migrations/` | T-01, T-02 |

#### Component and Service Responsibilities

This table identifies dependencies by component number.

| Component | Responsibility | Inputs | Outputs | Provided interface | Dependencies |
| --- | --- | --- | --- | --- | --- |
| CMP-01 | Collect trips and display routes | Forms, JSON, tiles | Requests, lists, maps | React pages | API, OpenStreetMap |
| CMP-02 | Authenticate and administer | Credentials, place state, dates | User, place, usage report | `authenticate`, `set_place_active`, `llm_usage` | 08, Shared support |
| CMP-03 | Find and rank places | Interests, name or category | Candidates, matches | `select_candidates`, `find_places_by_name` | 04, 05, Shared support, SQL |
| CMP-04 | Generate drafts and parse edits | Trip or edit text | Draft or change | `generate_route`, `parse_edit` | API, 03, 05, 06, 08, Shared support, Gemini, Groq |
| CMP-05 | Time, price and check visits | Ordered IDs, rules, place data | Schedule, costs, warnings | `build_timeline`, `repair_route` | 03, 04, 08, Shared support, OpenRouteService |
| CMP-06 | Store and amend itineraries | Route or change | Summaries, plans | `stored_route`, `recalculate` | 03, 04, 05, 08, Shared support |
| CMP-07 | Prepare place data | Source records, manual corrections | Places, discrepancies | Python scripts | 08, Overpass, Wikidata, Google Places |
| CMP-08 | Map rows and enforce constraints | Queries, changes, migrations | Sessions, rows, errors | `get_db`, models, Alembic | Shared support, PostgreSQL |
| API entry point | Validate and dispatch requests | HTTP requests | JSON or empty response | `/api/v1`, `/health`, `/health/ready` | 02–06, 08, Shared support |
| Shared support | Configure, validate and log | Configuration, requests | Settings, errors, logs | `Settings`, `RequestLogMiddleware` | 04 |

Schema imports count under their §3.1 owners. Five dependencies use schemas alone. CMP-03 uses trip and model types from 04 and route types from 05. CMP-05 uses 04’s day limit and place ID. CMP-06 uses constraints from 03 and trip types from 04. Schema changes can affect both sides of a cycle.

Generation calls `api.errors.field_error`, tying it to FastAPI. The engine imports `is_princes_island` from 03, so geography affects travel estimates. CMP-03 queries tables directly, so column changes in 08 can break it without an import.

The text edit endpoint and screen remain planned (#144, #149).

<div style="break-before: page"></div>

## 3. Low Level Design

### 3.1 Class Diagrams

> **Owner:** Hikmet · **Cap:** 40 words · **Reviewer:** Celil

#### 3.1.1 CMP-01 — Web app

> **Owner:** Hikmet · **Cap:** 120 words · **Reviewer:** Celil

`docs/images/design/cmp-01-class.mmd` · `docs/images/design/cmp-01-class.png`

#### 3.1.2 CMP-02 — Accounts and administration

A «utility» is a module of functions without instances. The white API entry point sits outside the component. Dashed arrows point to the code each box uses. A question mark allows `None`. The diagrams omit small helper schemas.

`RegisterRequest`, `LoginRequest` and `AccountDeletionRequest` validate inputs. `LoginThrottle` limits attempts per email and IP address. Restarting the process clears its counters. `auth.service` manages accounts and uses `auth.passwords` to hash and check passwords. `auth.tokens` signs and verifies tokens. `TokenResponse` carries the token and lifetime.

The API checks the user’s role before calling `admin.places` to control place availability or `admin.llm_usage` to build a `LlmUsageReport` with one `LlmUsageDay` per Istanbul date.

<div style="break-before: page"></div>

![CMP-02 Accounts and administration](images/design/cmp-02-class.png)

<div style="break-before: page"></div>

#### 3.1.3 CMP-03 — Candidate selection and place search

> **Owner:** Deniz · **Cap:** 120 words · **Reviewer:** İbrahim

`docs/images/design/cmp-03-class.mmd` · `docs/images/design/cmp-03-class.png`

#### 3.1.4 CMP-04 — Route generation and text edits (LLM)

> **Owner:** İbrahim · **Cap:** 120 words · **Reviewer:** Deniz

`docs/images/design/cmp-04-class.mmd` · `docs/images/design/cmp-04-class.png`

#### 3.1.5 CMP-05 — Route engine

> **Owner:** Mustafa · **Cap:** 120 words · **Reviewer:** Celil

`docs/images/design/cmp-05-class.mmd` · `docs/images/design/cmp-05-class.png`

<div style="break-before: page"></div>

#### 3.1.6 CMP-06 — Saved routes and manual edits

<img src="images/design/cmp-06-class.png" alt="CMP-06 Saved routes and manual edits" width="680">

The API uses `VisitAdd` and `VisitMove` to validate additions and moves. It locks the owner’s `models.Route` row and checks its version. In `manual_edits.service`, each `PlannedVisit` keeps a place and its cost. The service groups visits by day, applies the change and recalculates a `schemas.Route` plan without reordering visits.

The API asks `saved_routes.service` to store the plan and build the response before committing. `StoredRoute` combines the plan with a `DayTotal` for each day. `VisitDetails` compares planned costs with current fees and shows opening hours. `MyRoutes` separates drafts from saved routes, with one `RouteSummary` per route. Creating a draft also removes unlocked drafts unchanged for seven days across all accounts.

#### 3.1.7 CMP-07 — Place data pipeline

> **Owner:** Deniz · **Cap:** 120 words · **Reviewer:** İbrahim

`docs/images/design/cmp-07-class.mmd` · `docs/images/design/cmp-07-class.png`

<div style="break-before: page"></div>

#### 3.1.8 CMP-08 — Data model

<img src="images/design/cmp-08-class.png" alt="CMP-08 Data model" width="464">

Services write through SQLAlchemy and CMP-07 loads places. Diamonds mark rows that disappear when their owner is deleted. Each `User` can own routes. Each `Route` links interests through `RouteInterest` and orders visits and meals through `RouteStop`. Deleting a route preserves each `LlmCall` record without its route ID.

Each `Place` has one main `Category`. `PlaceExtraCategory` adds other categories. `PlaceOpeningHours` records opening intervals and `PlaceFee` stores at most one price per visitor type. A visit references a place and prevents deletion. A meal has no place. `TravelTime` records direction and mode. Deleting either place also deletes the travel time. The diagram omits the diamond because neither place owns the row alone.

<div style="break-before: page"></div>

### 3.2 Sequence or Collaboration Diagrams

#### 3.2.1 Use Case Design Coverage Matrix

> **Owner:** Hikmet · **Cap:** 250 words · **Reviewer:** Celil

The Product Owner excluded optional UC-12 to UC-14 from the Requirements Analysis. This matrix follows that scope.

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

1. The guest reads the notice and submits email and password.
2. The Web app sends both in `POST /api/v1/auth/register`. The API validates them.
3. CMP-02 checks the lowercase address, hashes the password and commits the traveler account.
4. The API returns 201 with a signed token. The app stores it and opens “Plan a trip”.

The Requirements Specification calls this page “New trip”. The privacy notice does not state the legal basis yet (NFR-16, open question Q-70).

**Alternative / exception flows**

**A1.** If the address already has an account, the API returns 422 `email_taken` and the app suggests logging in. The same applies to simultaneous duplicate requests.

**A2.** An invalid email or password returns 422. The form keeps the email and flags errors.

**A3.** The API rejects extra fields with 422. A1–A3 create no account.

**E1.** After 5xx or no reply, the app suggests retrying later. The Requirements Specification says no account is created. This holds for failed writes. A lost reply after commit leaves the account intact.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-01-sequence.png" alt="UC-01 account sequence" width="648">

<div style="break-before: page"></div>

<a id="uc-02"></a>

#### 3.2.3 UC-02 — Log in and log out

| Field | Description |
| --- | --- |
| **Use case ID** | UC-02 |
| **Use case name** | Log in and log out |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-11, FR-12, FR-13, FR-14, FR-17 |
| **Actor(s)** | UT-01 — Guest<br>UT-02 — Traveler<br>UT-03 — Administrator |
| **Participating components** | CMP-01 — Web app, CMP-02 — Accounts and administration, CMP-08 — Data model |
| **Pre-condition(s)** | The account is active. |
| **Post-condition(s)** | After login the browser holds a valid token. After logout or account deletion it holds none. |

**Main success flow**

1. The Web app sends the user’s email and password in `POST /api/v1/auth/login`.
2. The API counts the attempt. CMP-02 checks credentials and records login time.
3. The API resets the counter and returns 200 with a 60-minute token. The app stores it and opens “My routes”.
4. On logout the app removes the token. Copies remain valid until expiration.

**Alternative / exception flows**

**A1.** A wrong email or password produces the same 401 message.

**A2.** Ten failures per email and IP in 15 minutes block login and deletion for 15 minutes (Q-52). The 429 message gives the waiting time.

**A3.** Expiry or a protected request’s 401 requires login. Logging into the same account restores the previous page if still in memory.

**A4.** After password confirmation, deletion removes the account and routes. Only 204 clears the session. Refusals preserve both account and session for administrators (403), blocked attempts (429) and wrong passwords (422).

**E1.** After 5xx or no reply, the app suggests retrying later. A1, A2 and E1 start no session.

<div style="break-before: page"></div>

**Sequence diagram**

<img src="images/design/uc-02-sequence.png" alt="UC-02 login, logout and deletion" width="664">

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-03-sequence.mmd` · `docs/images/design/uc-03-sequence.png`

Planned work covers opening the generated route (#147) and choosing accommodation on the map (#150).

**Main success flow**

**Alternative / exception flows**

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-04-sequence.mmd` · `docs/images/design/uc-04-sequence.png`

Stop details and the transport estimate in the web app are planned under #147.

**Main success flow**

**Alternative / exception flows**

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-05-sequence.mmd` · `docs/images/design/uc-05-sequence.png`

The prompt is on main. The endpoint (#144) and screen (#149) are planned.

**Main success flow**

**Alternative / exception flows**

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-07-sequence.mmd` · `docs/images/design/uc-07-sequence.png`

Draft deletion in My routes is planned under #128. The API already accepts it.

**Main success flow**

**Alternative / exception flows**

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-09-sequence.mmd` · `docs/images/design/uc-09-sequence.png`

At step 7 the loader reports one combined count for inserts and updates.

**Main success flow**

**Alternative / exception flows**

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-10-sequence.mmd` · `docs/images/design/uc-10-sequence.png`

At step 3 the loader reads the cleaned file, so the cleaner runs first and applies the manual file. Permanent closures are a list in the cleaner's code (A3). A verified entry without a source or date stops the cleaner with an error (E1).

**Main success flow**

**Alternative / exception flows**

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
| **Pre-condition(s)** |  |
| **Post-condition(s)** |  |

**Sequence diagram**

`docs/images/design/uc-11-sequence.mmd` · `docs/images/design/uc-11-sequence.png`

At step 1 the search requires a route owned by the caller and excludes its existing visits.

**Main success flow**

**Alternative / exception flows**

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
| **Related Project Plan subtask** |  |
| **Related use case(s)** |  |
| **Related functional requirement(s)** |  |
| **Reason for decomposition** |  |

`docs/images/design/dfd-level-2-place-data.drawio` · `docs/images/design/dfd-level-2-place-data.png`

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
| --- | --- | --- | --- | --- |
| 1.1 | Collect raw places |  |  |  |
| 1.2 | Clean and enrich places |  |  |  |
| 1.3 | Load and reconcile places |  |  |  |
| 1.4 | Check live hours |  |  |  |

**Diagram notes**

For process 1.4, the Google Places check reads `cleaned_places.json` by default. The original diagram shows a read from D1.

#### 3.3.4 Level 2 — 2.0 Plan route

> **Owner:** İbrahim · **Cap:** 230 words · **Reviewer:** Deniz

| Field | Description |
| --- | --- |
| **Parent process ID and name** | 2.0 Plan route |
| **Related Project Plan subtask** |  |
| **Related use case(s)** |  |
| **Related functional requirement(s)** |  |
| **Reason for decomposition** |  |

`docs/images/design/dfd-level-2-plan-route.drawio` · `docs/images/design/dfd-level-2-plan-route.png`

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
| --- | --- | --- | --- | --- |
| 2.1 | Check trip request |  |  |  |
| 2.2 | Select candidate places |  |  |  |
| 2.3 | Generate draft itinerary |  |  |  |
| 2.4 | Store draft route |  |  |  |

**Diagram notes**

If Level 1 shows the returned route from process 2.0 to the traveler, show the same flow here so that the levels balance.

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
| Level 2 · 1.0 |  |  |  |
| Level 2 · 2.0 |  |  |  |
| Level 2 · 4.0 |  |  |  |
