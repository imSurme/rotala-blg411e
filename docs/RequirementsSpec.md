# Software Engineering — Requirements Specification

## Changelog

| Date | Version | Author(s) | Description of Changes / Project Plan Alignment |
|---|---|---|---|
| 2026-11-06 | 1.0 | Group enAI (Deniz İnan Doğan, İbrahim Mert Sürme, Celil Aslan, Mustafa Çağşak, Hikmet Gültekin) | Initial release of Requirements Specification matching `ProjectPlan.md` v1.1. Includes: (1) Added `Cost` NFR (`NFR-02`) and `FR-14` for Google Places API live verification (`WBS-1.4`); (2) Linked all functional requirements (`FR-01` to `FR-14`) to Parent Tasks (`T-01` to `T-10`) and Deliverables (`D-01` to `D-04`); (3) Defined User Types (`UT-01` to `UT-03`), Personas (`P-01`, `P-02`), Scenarios with Gherkin acceptance criteria (`SC-01` to `SC-08`), and detailed Use Cases (`UC-01` to `UC-08`); (4) Aligned User Stories with WBS activities from Section 2 of the Project Plan. |

---

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Requirements Specification |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | Group enAI (Group 1) |
| **Group members** | Deniz İnan Doğan (150220115), İbrahim Mert Sürme (150220052), Celil Aslan (150210703), Mustafa Çağşak (150220060), Hikmet Gültekin (150220321) |
| **Instructor** | Prof. Dr. Sanem Sarıel |
| **Submission date** | 2026-11-06 |
| **Document version** | 1.0 |

---

## 1. Introduction

Rotala is a web-based, personalized, day-by-day city travel itinerary generator and route optimization platform. The system enables travelers to plan multi-day trips in Istanbul by specifying duration (1–7 days), total budget and budget tier, pace, visitor nationality (foreign/citizen), and interests.

The software architecture combines an internal database of curated places (collected from OpenStreetMap and Wikidata), a Large Language Model (Google Gemini / Groq) that selects and orders candidate attractions with contextual explanations, and a deterministic route validation and repair engine that enforces strict physical constraints (budget, opening hours, travel times via OpenRouteService, and daily load).

The purpose of this document is to establish the formal baseline of functional and non-functional requirements, user scenarios, and detailed use case specifications for the Rotala system. It serves as the primary contractual and verification reference for system implementation, acceptance testing (`tests/acceptance/`), and future design deliverables.

---

## 2. System Requirements

### 2.1 Functional Requirements

Every functional requirement traces directly to the parent tasks (`T-01` to `T-10`) and deliverables (`D-01` to `D-04`) defined in Section 1.3 and Section 2 of `ProjectPlan.md`. Following lecture guidelines (Lecture 4 Slide 13), mandatory requirements use **shall** and desirable requirements use **should**.

| Requirement ID | Related Task ID(s) | Related Deliverable ID(s) | Functional Requirement (Natural Language) | Priority | Verification / Acceptance Condition |
|---|---|---|---|---|---|
| **FR-01** | T-01 | D-01 | The system shall maintain an internal database of at least 300 verified Istanbul points of interest across 8 categories (`museum`, `palace`, `historic`, `place_of_worship`, `viewpoint`, `park`, `market`, `attraction`) with geographic coordinates, opening hours, and admission fees. | Must | Automated data pipeline inspection and PostGIS table count (`SELECT count(*) FROM places WHERE is_active >= 300`). |
| **FR-02** | T-01 | D-01 | The system shall assign each place an opening hours status (`verified`, `osm`, `default`, `unknown`) and fee status (`verified`, `osm`, `default`, `synthetic`, `unknown`), displaying source URLs and dates for manually verified records. | Must | Schema check enforcing database constraints (`hours_status`, `fee_status`, `verified_hours_have_source`). |
| **FR-03** | T-02 | D-02 | The system shall allow users to register an account using a valid email and password, authenticate via JWT access tokens, and protect user routes with role-based access control. | Must | Automated authentication integration tests verifying password hashing (Argon2id), token issuance, and 401/403 protections on unauthorized routes. |
| **FR-04** | T-03 | D-02 | The system shall provide an interactive trip request form where the user submits city (Istanbul), start date, duration (1–7 days), total budget, budget level, pace, visitor type, interests, and optional accommodation. | Must | End-to-end API test validating Pydantic input models and rejection of invalid trip boundaries (e.g. duration > 7 days, coordinates outside Istanbul). |
| **FR-05** | T-04 | D-02 | The system shall query candidate places matching the user's selected interests (including secondary categories) and proximity to accommodation, returning 30–60 scored candidates for LLM generation. | Must | Spatial query test verifying that candidates match selected interests, exclude removed places, prioritize required places, and return between 30 and 60 places. |
| **FR-06** | T-04 | D-02 | The system shall prompt the LLM to select from the candidate list and organize stops into days with rationale explanations, strictly forbidding invented place IDs. | Must | Automated mock and live LLM integration tests verifying that all returned `place_id` values belong to the candidate set and match `LLMRoute` schema. |
| **FR-07** | T-05 | D-02 | The system shall calculate walking and driving travel times between stops using OpenRouteService with persistent caching in `travel_times`, falling back to Haversine straight-line estimates when ORS is unreachable. | Must | Route engine tests verifying matrix caching, element batch limits, and straight-line fallback warnings when ORS returns 502/timeout. |
| **FR-08** | T-05 | D-02 | The system shall validate route feasibility against total budget (including fixed per-tier meal estimates), venue opening hours on each specific date, and daily pace limits, attaching warning codes to violating stops. | Must | Validation engine unit tests checking closed-day detection (e.g. Topkapı on Tuesday), budget overflow warnings, and last-entry violations. |
| **FR-09** | T-05 | D-02 | The system shall optimize the geographic sequence of stops within each day using nearest-neighbor and 2-opt heuristics to minimize travel duration. | Must | Optimization unit tests verifying that reordered routes achieve equal or lower total travel time without breaking fixed time-window stops. |
| **FR-10** | T-06 | D-03 | The system shall parse natural-language edit requests (budget change, category emphasis/suppression, walking limit, days adjustment, add/remove place) into structured constraints and re-optimize the route. | Must | Natural-language parser test suite verifying translation of user utterances into `RouteConstraints` and re-running validation. |
| **FR-11** | T-07 | D-03 | The system shall allow travelers to manually add, remove, and swap the order of stops with immediate recalculation of timeline, costs, and feasibility warnings. | Must | Manual edit API test checking deferred unique constraints (`uq_route_stops_order`, `uq_route_stops_place`) and atomic recalculation. |
| **FR-12** | T-08 | D-03 | The system shall render an interactive day-by-day itinerary view and Leaflet map displaying numbered stops, travel legs, accommodation, warnings, and mandatory `© OpenStreetMap contributors` attribution. | Must | Playwright automated UI test checking stop rendering, map markers, polyline legs, and ODbL attribution banner. |
| **FR-13** | T-09 | D-03 | The system shall allow logged-in users to save generated draft itineraries with a custom title, list their saved routes, and reopen or delete saved routes. | Must | CRUD API tests verifying route ownership isolation, draft auto-expiration after 7 days, and optimistic locking via `version`. |
| **FR-14** | T-01 | D-01 | The system should provide a Google Places live verification helper to cross-check real-time venue status and opening hours without storing raw Google Places API data permanently in the database. | Should | Live verification helper test confirming ephemeral API lookup, quota limit adherence, and compliance with Google Terms of Service. |

### 2.2 Non-functional Requirements

| Requirement ID | Quality Attribute | Non-functional Requirement (Natural Language) | Applies To | Verification / Measurement |
|---|---|---|---|---|
| **NFR-01** | Performance | The system shall generate and validate an initial multi-day itinerary within 30 seconds under normal network conditions. | Route generation endpoint (`FR-04`–`FR-08`) | Benchmark test measuring end-to-end API latency across 20 synthetic trip requests; 90th percentile must be ≤ 30.0 s. |
| **NFR-02** | Cost | The system shall operate entirely within the free tiers of all external services (Google Gemini API, Groq, OpenRouteService, Overpass API, Render, Neon PostgreSQL) at zero monetary cost. | Whole system | Token and request monitoring in `llm_calls`; sprint audit showing $0.00 invoiced across all providers. |
| **NFR-03** | Data Correctness | Every planned visit stop in a generated or edited itinerary shall reference a valid, active place existing in the internal database. | Route generation and editing (`FR-06`, `FR-10`, `FR-11`) | Automated test asserting `FOREIGN KEY (place_id) REFERENCES places(id)` enforcement and 0 unrecognized place IDs in LLM outputs. |
| **NFR-04** | Security | The system shall never log, transmit to external LLMs, or expose sensitive personal data (passwords, JWT secrets, user accommodation address/coordinates). | Auth and LLM clients (`FR-03`, `FR-06`) | Static code analysis, automated log scanning, and test asserting that accommodation coordinates are excluded from LLM prompt payloads. |
| **NFR-05** | Reliability | The system shall remain operational when external third-party services (ORS or Gemini API) fail, gracefully falling back to secondary providers (Groq) or straight-line calculations with user warnings. | Route engine & LLM client (`FR-06`, `FR-07`) | Fault-injection tests simulating HTTP 429/500/timeout on primary endpoints; system must return degraded route with warning code. |
| **NFR-06** | Usability | The user interface shall be fully responsive across mobile and desktop viewports, plain-text sanitized against XSS, and usable without errors by first-time users in under 3 minutes. | Frontend UI (`FR-04`, `FR-12`) | Usability test with 5 target users completing a 3-day itinerary generation without facilitator assistance; WCAG AA contrast check. |

---

## 3. Use Cases

### 3.1 User Types

Following Lecture 5 Slide 27, actors are classified as Primary (Human), Secondary (Automated Worker), or Secondary (External System).

| User Type ID | User Type / Actor | Type | Description and Responsibilities | Goals / Typical Actions | Related Requirement ID(s) |
|---|---|---|---|---|---|
| **UT-01** | Registered Traveler | Primary (Human) | Authenticated individual planning, viewing, or modifying a personalized city trip in Istanbul. | Register/login, submit trip parameters, view itinerary and map, edit routes via text or manual buttons, save routes. | FR-03, FR-04, FR-10, FR-11, FR-12, FR-13 |
| **UT-02** | System Administrator | Primary (Human) | Internal team member responsible for data pipeline execution, venue verification, and service health monitoring. | Run data collection/cleaning scripts, verify top 100 places, monitor system health and LLM quota consumption. | FR-01, FR-02, FR-14 |
| **UT-03** | System Scheduler | Secondary (Automated) | Periodic background worker executing maintenance tasks without human intervention. | Purge expired draft routes older than 7 days, refresh stale travel times cache entries. | FR-07, FR-13 |
| **UT-04** | External API Service | Secondary (External System) | Third-party cloud systems providing routing, AI generation, and geocoding services. | OpenRouteService (matrix travel times), Google Gemini / Groq (itinerary generation), OpenStreetMap/Wikidata (raw place data). | FR-01, FR-06, FR-07, FR-14 |

---

### 3.2 Personas and User Scenarios

#### Personas

- **P-01 — Elena Rostova (Cultural Explorer, 28):** Elena is an architect visiting Istanbul from Germany for a 3-day weekend. She wants rich cultural depth (historic sites, palaces, museums), values accurate opening hours so she does not get locked out of historic venues, and stays in a boutique hotel in Sultanahmet. She prefers walking over taxis and wants a relaxed pace.
- **P-02 — Caner Yılmaz (Budget University Student, 22):** Caner is an undergraduate student visiting from Ankara with friends. He has a tight budget (economy tier), wants to visit scenic viewpoints, parks, and traditional bazaars, and plans his trip on his smartphone. He needs to adjust costs easily and avoid expensive admission fees.

#### Scenarios with BDD / Gherkin Acceptance Criteria (Lecture 4 Slides 27–29)

##### SC-01 — First-Time Tourist Multi-Day Itinerary Generation
**Persona:** P-01 — Elena Rostova  
**Related Requirements:** FR-03, FR-04, FR-05, FR-06, FR-07, FR-08, FR-12  
Elena opens Rotala on her laptop, registers, and submits a 3-day request for Istanbul with a mid-range budget, foreign visitor tier, relaxed pace, and her Sultanahmet hotel coordinates. Rotala selects nearby cultural candidates, prompts Gemini, checks opening hours, optimizes walking routes, and displays a complete schedule.

```gherkin
Feature: Multi-Day Route Generation
  Scenario: Elena generates a 3-day cultural itinerary
    Given Elena is logged in as a registered traveler
    And she selects start date "2026-12-26", duration 3 days, and foreign visitor tier
    And she selects interests "museum" and "palace" with accommodation in Sultanahmet
    When Elena clicks "Generate Route"
    Then the system returns a valid 3-day itinerary within 30 seconds
    And Topkapı Sarayı is scheduled on a day it is open and before its last entry time
    And all visited stops exist in the internal places database
    And the Leaflet map displays numbered markers and walking paths with ODbL attribution
```

##### SC-02 — Budget Reduction via Natural-Language Editing
**Persona:** P-02 — Caner Yılmaz  
**Related Requirements:** FR-04, FR-08, FR-10, FR-13  
Caner generates a 2-day student budget trip. After reviewing the initial route, he realizes the entry fee for a private tower exceeds his student spending budget. In the natural-language edit box, he writes *"Lower the budget to 1500 TL and remove Galata Tower"*.

```gherkin
Feature: Natural-Language Itinerary Editing
  Scenario: Caner reduces budget and removes an expensive attraction
    Given Caner has a generated 2-day itinerary displayed on his screen
    When he submits the edit request "Lower the budget to 1500 TL and remove Galata Tower"
    Then the system parses the budget constraint change to 1500.00 TRY
    And removes Galata Tower from the candidate and scheduled stop sets
    And re-validates the route so that total_cost_try does not exceed 1500.00 TRY
    And displays the updated daily schedule with incremented route version
```

##### SC-03 — Manual Stop Reordering by Traveler
**Persona:** P-01 — Elena Rostova  
**Related Requirements:** FR-08, FR-11, FR-12  
While reviewing Day 2, Elena prefers visiting the Spice Bazaar before the archaeology museum. She clicks the "Move Up" button on the bazaar stop.

```gherkin
Feature: Manual Stop Reordering
  Scenario: Elena swaps stop sequence on Day 2
    Given Elena is viewing Day 2 of her generated itinerary
    When she clicks "Move Up" on the Spice Bazaar stop at position 2
    Then the system swaps positions of stop 1 and stop 2 atomically
    And recalculates travel minutes and arrival times from the accommodation
    And confirms the Spice Bazaar is open at the new earlier arrival minute
    And refreshes the map polyline to match the new visit order
```

##### SC-04 — Saving and Reopening an Itinerary
**Persona:** P-01 — Elena Rostova  
**Related Requirements:** FR-03, FR-13  
Elena is satisfied with her planned trip and wants to access it during her travels.

```gherkin
Feature: Saved Routes Management
  Scenario: Elena saves her draft trip and reopens it later
    Given Elena is viewing a valid draft route
    When she enters the title "Elena's Cultural Istanbul 2026" and clicks "Save Route"
    Then the system updates the route status from "draft" to "saved"
    And associates the route permanently with Elena's user account
    When Elena logs in two days later and opens "My Routes"
    Then "Elena's Cultural Istanbul 2026" appears in her list with full stops and notes
```

---

### 3.3 User Stories Linked to Project Plan (Lecture 4 Slide 25)

The table below provides user stories for each user-facing and architectural WBS activity in the Project Plan:

| Scenario ID | Project Plan WBS Activity ID | User Story | Related Requirement ID(s) |
|---|---|---|---|
| SC-05 | WBS-1.1 | As a traveler, I want the system to have a rich database of Istanbul places across diverse categories so that my routes feature real, exciting attractions. | FR-01 |
| SC-06 | WBS-1.2 | As a traveler, I want accurate opening hours and entry fee estimates so that I do not arrive at closed venues or get surprised by ticket costs. | FR-01, FR-02 |
| SC-07 | WBS-1.3 | As a cultural traveler, I want verified opening hours and fees for major landmarks with official source links so that I can trust the generated schedule. | FR-02 |
| SC-08 | WBS-1.4 | As a system administrator, I want to cross-check venue operating status via Google Places API so that stale OSM records are flagged without violating API terms. | FR-14 |
| SC-01 | WBS-2.2 | As a traveler, I want to securely register and log into my account so that my custom trip plans are protected and accessible only to me. | FR-03 |
| SC-01 | WBS-3.1 & 3.2 | As a traveler, I want an intuitive trip request form so that I can easily configure my trip parameters (days, budget, pace, interests). | FR-04 |
| SC-01 | WBS-4.2 | As a traveler, I want candidate places selected based on my interests and hotel location so that my itinerary stays geographically coherent. | FR-05 |
| SC-01 | WBS-4.3 & 4.4 | As a traveler, I want an LLM to organize places into an engaging multi-day narrative so that my trip feels thoughtfully curated. | FR-06 |
| SC-01 | WBS-5.1 | As a traveler, I want realistic walking and driving travel times between stops so that my daily schedule is physically achievable. | FR-07 |
| SC-01 | WBS-5.2 | As a traveler, I want automated constraint checks so that I receive immediate warnings if a route exceeds my budget or misses opening hours. | FR-08 |
| SC-01 | WBS-5.3 | As a traveler, I want my daily stop order optimized so that I spend less time commuting and more time exploring. | FR-09 |
| SC-02 | WBS-6.1 & 6.2 | As a traveler, I want to modify my route in plain conversational English so that I can adapt my plans without filling out complex forms. | FR-10 |
| SC-03 | WBS-7.1 & 7.2 | As a traveler, I want manual controls to add, delete, or reorder stops so that I have final personal authority over my day. | FR-11 |
| SC-01 | WBS-8.1 & 8.2 | As a traveler, I want a day-by-day timeline view and Leaflet map so that I can clearly visualize my itinerary on the street. | FR-12 |
| SC-04 | WBS-9.1 & 9.2 | As a traveler, I want to save and retrieve my favorite trips under "My Routes" so that I can access them anytime during my trip. | FR-13 |

---

### 3.4 Use Case Diagrams

#### 3.4.1 Whole-System Use Case Diagram

```mermaid
flowchart LR
    Traveler["UT-01: Traveler"]
    Admin["UT-02: Administrator"]
    Scheduler["UT-03: System Scheduler"]
    ExtAPI["UT-04: External APIs (ORS / Gemini / Google)"]

    subgraph Rotala["Rotala System Boundary"]
        UC01(["UC-01: Authenticate Account"])
        UC02(["UC-02: Generate Itinerary"])
        UC03(["UC-03: View Route & Map"])
        UC04(["UC-04: Edit Itinerary (Natural Language)"])
        UC05(["UC-05: Edit Route Manually"])
        UC06(["UC-06: Save & Manage Routes"])
        UC07(["UC-07: Ingest & Clean Place Data"])
        UC08(["UC-08: Verify Places via Google API"])
        UC09(["UC-09: Purge Expired Draft Routes"])
    end

    Traveler --> UC01
    Traveler --> UC02
    Traveler --> UC03
    Traveler --> UC04
    Traveler --> UC05
    Traveler --> UC06

    Admin --> UC07
    Admin --> UC08

    Scheduler --> UC09

    UC02 -.->|«include»| ExtAPI
    UC04 -.->|«include»| ExtAPI
    UC07 -.->|«include»| ExtAPI
    UC08 -.->|«include»| ExtAPI
```

#### 3.4.2 Functionality-Specific Use Case Diagram — Route Generation & Validation

```mermaid
flowchart LR
    Traveler["UT-01: Traveler"]
    ORS["OpenRouteService"]
    LLM["Google Gemini API"]

    subgraph GenerationFlow["Trip Planning & Optimization"]
        UC02(["UC-02: Generate Itinerary"])
        QueryCandidates(["Select Candidate Places"])
        PromptLLM(["Generate LLM Itinerary"])
        ValidateConstraints(["Validate Hours & Budget"])
        OptimizeRoute(["Optimize Stop Sequence"])
    end

    Traveler --> UC02
    UC02 --> QueryCandidates
    QueryCandidates --> PromptLLM
    PromptLLM --> ValidateConstraints
    ValidateConstraints --> OptimizeRoute

    PromptLLM -.-> LLM
    ValidateConstraints -.-> ORS
    OptimizeRoute -.-> ORS
```

---

### 3.5 Detailed Use Cases

#### 3.5.1 Use Case Coverage Matrix

| Parent Task ID | Functional Requirement(s) | Use Case ID | Scenario ID |
|---|---|---|---|
| **T-01** | FR-01, FR-02, FR-14 | UC-07, UC-08 | SC-05, SC-06, SC-07, SC-08 |
| **T-02** | FR-03 | UC-01 | SC-01, SC-04 |
| **T-03** | FR-04 | UC-02 | SC-01, SC-02 |
| **T-04** | FR-05, FR-06 | UC-02 | SC-01, SC-02 |
| **T-05** | FR-07, FR-08, FR-09 | UC-02, UC-04, UC-05 | SC-01, SC-02, SC-03 |
| **T-06** | FR-10 | UC-04 | SC-02 |
| **T-07** | FR-11 | UC-05 | SC-03 |
| **T-08** | FR-12 | UC-03 | SC-01, SC-03 |
| **T-09** | FR-13 | UC-06, UC-09 | SC-04 |

---

#### 3.5.2 UC-01 — Authenticate Account
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-03
- **Related Task:** T-02
- **Pre-conditions:** User has access to a modern web browser.
- **Main Success Scenario (MSS):**
  1. Traveler navigates to the login/register screen.
  2. Traveler enters email address and password.
  3. System validates email format and verifies password hash using Argon2id (or registers new account if registering).
  4. System generates and issues a secure signed JWT token.
  5. System stores token in browser storage and redirects traveler to the trip planning dashboard.
- **Alternative / Error Flows:**
  - **3a. Invalid Credentials:** System displays "Invalid email or password" error message without disclosing which field was incorrect.
  - **3b. Password Too Weak:** System displays validation requirements (minimum 8 characters).
- **Post-conditions:** Traveler session is authenticated with role `traveler`.

---

#### 3.5.3 UC-02 — Generate Personalized Route (CRITICAL)
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-04, FR-05, FR-06, FR-07, FR-08, FR-09
- **Related Tasks:** T-03, T-04, T-05
- **Pre-conditions:** Traveler is authenticated; places database contains active venues.
- **Main Success Scenario (MSS):**
  1. Traveler fills in trip form: duration (1–7 days), start date, budget, budget tier, pace, visitor type, interests, and optional accommodation.
  2. Traveler clicks "Generate Route".
  3. System executes spatial candidate query matching interests and proximity, returning 30–60 scored candidates.
  4. System formats structured prompt and calls Gemini LLM to select and allocate stops across days with explanations.
  5. System verifies all LLM `place_id` values match candidate set.
  6. System checks venue opening hours on each day's exact date and flags closed venues.
  7. System computes travel matrix legs using OpenRouteService with local DB caching in `travel_times`.
  8. System checks total budget (admissions + tier meals) and pace limits, appending warning codes if violated.
  9. System applies 2-opt reordering heuristic to minimize total travel time per day.
  10. System persists itinerary in `routes` table with status `draft` and renders the interactive timeline.
- **Alternative / Error Flows:**
  - **4a. LLM Failure / Rate Limit:** System attempts secondary model (Groq). If Groq is unavailable, system falls back to a nearest-neighbor candidate schedule with reliability warning.
  - **7a. OpenRouteService 502/Timeout:** System falls back to Haversine straight-line estimates and flags route with warning code `TRAVEL_ESTIMATED`.
- **Post-conditions:** New draft itinerary is created and displayed to traveler.

---

#### 3.5.4 UC-03 — View Itinerary and Map
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-12
- **Related Task:** T-08
- **Pre-conditions:** Route has been generated or opened from saved trips.
- **Main Success Scenario (MSS):**
  1. System renders day-by-day tabs showing stop arrival/departure times, visit length, entry fees, and rationale.
  2. System displays interactive Leaflet map with numbered markers for each stop and polyline paths for travel legs.
  3. System displays warning badges for unverified hours or budget overruns.
  4. System shows `© OpenStreetMap contributors` attribution notice.
- **Post-conditions:** Traveler can review full route details and visual spatial layout.

---

#### 3.5.5 UC-04 — Edit Route in Natural Language
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-10, FR-08, FR-09
- **Related Task:** T-06
- **Pre-conditions:** Active draft or saved route is loaded.
- **Main Success Scenario (MSS):**
  1. Traveler enters a modification request (e.g., *"Make day 2 more relaxed and add Galata Tower"*).
  2. System calls edit parser to translate utterance into `RouteConstraints` (`required_place_ids`, `category_weights`, `pace`).
  3. System updates route constraints in database.
  4. System re-selects candidates and regenerates the affected days.
  5. System validates and re-optimizes the daily sequence.
  6. System increments route `version` and displays updated schedule.
- **Alternative / Error Flows:**
  - **2a. Ambiguous Request:** System asks a clarification question instead of making false assumptions.
  - **6a. Version Conflict (409):** If another session modified the route, system notifies traveler and prompts to reload.
- **Post-conditions:** Route is updated with new constraints while maintaining database consistency.

---

#### 3.5.6 UC-05 — Edit Route Manually
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-11, FR-08, FR-09
- **Related Task:** T-07
- **Pre-conditions:** Route is displayed in the itinerary view.
- **Main Success Scenario (MSS):**
  1. Traveler clicks "Remove", "Move Up", "Move Down", or "Add Place" on a stop.
  2. System validates constraint change, swaps stop positions atomically (using deferred unique constraint `uq_route_stops_order`), and recalculates travel times.
  3. System updates timeline and warns traveler if a stop now falls outside opening hours.
  4. System increments route `version` and re-renders view.
- **Post-conditions:** Stop ordering is updated and optimistic locking `version` is incremented.

---

#### 3.5.7 UC-06 — Save and Manage Itineraries
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-13
- **Related Task:** T-09
- **Pre-conditions:** Traveler is viewing a generated `draft` route.
- **Main Success Scenario (MSS):**
  1. Traveler clicks "Save Itinerary", inputs a custom title (e.g. *"Istanbul 3-Day Highlights"*), and confirms.
  2. System verifies title length (1–200 characters).
  3. System updates route status to `saved` and binds it permanently to the user account.
  4. Traveler can later open "My Routes", browse past trips, or delete unwanted plans.
- **Post-conditions:** Route `status` changes from `draft` to `saved`.

---

#### 3.5.8 UC-07 — Ingest and Clean Place Data
- **Actor:** UT-02 System Administrator
- **Related Requirements:** FR-01, FR-02
- **Related Task:** T-01
- **Pre-conditions:** Overpass API and Wikidata SPARQL endpoints are available.
- **Main Success Scenario (MSS):**
  1. Administrator executes data collection script (`collect_places.py`).
  2. Pipeline fetches raw OSM elements and Wikidata entities across Istanbul.
  3. Pipeline executes cleaning and deduplication (`clean_places.py`), resolving duplicate Q-IDs (`uq_places_wikidata_active`) and normalizing addresses.
  4. Database loader (`load_places.py`) upserts places and child tables into PostgreSQL/PostGIS.
- **Post-conditions:** Database contains at least 300 verified active places meeting all schema constraints.

---

#### 3.5.9 UC-08 — Verify Places via Google Places API
- **Actor:** UT-02 System Administrator
- **Related Requirements:** FR-14
- **Related Task:** T-01
- **Pre-conditions:** Google Places API key is configured with active free quota.
- **Main Success Scenario (MSS):**
  1. Administrator executes live verification helper (`verify_places.py`).
  2. Helper performs ephemeral Place Search / Place Details lookup for target places to verify current operating hours and venue status.
  3. Verification findings are compared with OSM/official data.
  4. Helper terminates without writing raw Google response objects to the permanent repository database.
- **Post-conditions:** Venue data accuracy is verified in full compliance with Google Places terms of service.

---

#### 3.5.10 UC-09 — Purge Expired Draft Routes
- **Actor:** UT-03 System Scheduler
- **Related Requirements:** FR-13
- **Related Task:** T-09
- **Pre-conditions:** Draft routes exist in `routes` table where `updated_at < now() - interval '7 days'`.
- **Main Success Scenario (MSS):**
  1. Scheduler worker executes (or route creation triggers cleanup query).
  2. System executes `DELETE FROM routes WHERE status = 'draft' AND updated_at < now() - interval '7 days'`.
  3. Foreign key cascades automatically remove associated `route_stops` and `route_interests`.
- **Post-conditions:** Unsaved stale drafts are cleaned up, preserving storage within free-tier quotas.
