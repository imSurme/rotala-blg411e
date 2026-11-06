# Software Engineering — Requirements Specification

## Changelog

| Date | Version | Author(s) | Description of Changes / Project Plan Alignment |
|---|---|---|---|
| 2026-11-06 | 1.0 | Group enAI (Deniz İnan Doğan, İbrahim Mert Sürme, Celil Aslan, Mustafa Çağşak, Hikmet Gültekin) | Initial release of Requirements Specification matching `ProjectPlan.md` v1.1. Includes: (1) Added `Cost` NFR and `FR-14` for Google Places API live verification (`WBS-1.4`); (2) Linked all functional requirements (`FR-01` to `FR-14`) to Parent Tasks (`T-01` to `T-10`) and Deliverables (`D-01` to `D-04`); (3) Defined User Types (`UT-01` Traveler, `UT-02` Admin, `UT-03` External API Services), Personas (`P-01`, `P-02`), Scenarios (`SC-01` to `SC-08`), and detailed Use Cases (`UC-01` to `UC-08`). |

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

Every functional requirement traces directly to the parent tasks (`T-01` to `T-10`) and deliverables (`D-01` to `D-04`) defined in Section 1.3 and Section 2 of `ProjectPlan.md`.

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
| **FR-14** | T-01 | D-01 | The system shall provide a Google Places live verification helper to cross-check real-time venue status and opening hours without storing raw Google Places API data permanently in the database. | Should | Live verification helper test confirming ephemeral API lookup, quota limit adherence, and compliance with Google Terms of Service. |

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

| User Type ID | User Type / Actor | Description and Responsibilities | Goals / Typical Actions | Related Requirement ID(s) |
|---|---|---|---|---|
| **UT-01** | Registered Traveler | Authenticated individual planning or modifying a vacation or weekend trip in Istanbul. | Register/login, submit trip parameters, view itinerary and map, edit routes via text or manual buttons, save routes. | FR-03, FR-04, FR-10, FR-11, FR-12, FR-13 |
| **UT-02** | System Administrator | Internal team member responsible for data pipeline execution, venue verification, and service health monitoring. | Run data collection/cleaning scripts, verify top 100 places, monitor system health and LLM quota consumption. | FR-01, FR-02, FR-14 |
| **UT-03** | External API Service | Third-party cloud systems providing routing, AI generation, and geocoding services. | OpenRouteService (matrix travel times), Google Gemini / Groq (itinerary generation), OpenStreetMap/Wikidata (raw place data). | FR-01, FR-06, FR-07, FR-14 |

---

### 3.2 User Scenarios

#### SC-01 — First-Time Tourist Weekend Trip
**Persona:** P-01 — Elena Rostova (Cultural Traveler from Germany, 28)  
**Related Requirements:** FR-03, FR-04, FR-05, FR-06, FR-07, FR-08, FR-12  
Elena is visiting Istanbul for a 3-day weekend. She registers on Rotala, selects 3 days, a moderate budget (mid-range), foreign visitor tier, relaxed pace, and selects "museums" and "historic sites" as interests. She specifies her boutique hotel in Sultanahmet. The system queries nearby active attractions, prompts Gemini to compose a structured schedule, verifies opening hours (ensuring Topkapı Palace is scheduled on Saturday rather than its closed Tuesday), calculates walking legs, and displays an interactive day-by-day plan with Leaflet map markers and total estimated costs in TRY.

#### SC-02 — Budget Traveler Natural-Language Adjustment
**Persona:** P-02 — Caner Yılmaz (University Student from Ankara, 22)  
**Related Requirements:** FR-04, FR-08, FR-10, FR-13  
Caner generates a 2-day student budget trip focusing on viewpoints and parks. After reviewing the generated route, he realizes the entry fee for a private attraction exceeds his student spending limit. In the natural-language edit box, he types: *"Lower the budget to 1500 TL and remove Galata Tower"*. The system parses the budget constraint change and removed place ID, queries replacement candidate parks, re-optimizes the daily sequence, validates budget compliance, and updates his itinerary view.

#### SC-03 — Manual Reordering of Daily Stops
**Persona:** P-01 — Elena Rostova  
**Related Requirements:** FR-08, FR-11, FR-12  
While viewing Day 2, Elena prefers visiting the Spice Bazaar before the archaeology museum. She clicks the "Move Up" button on the bazaar stop. The system atomically swaps stop positions, recalculates travel time from the hotel, confirms the bazaar is open in the morning, updates arrival/departure times, and refreshes the map polyline route.

#### SC-04 — Saving and Reopening an Itinerary
**Persona:** P-01 — Elena Rostova  
**Related Requirements:** FR-03, FR-13  
Elena is satisfied with her 3-day plan. She clicks "Save Route", names it *"Elena's Cultural Istanbul 2026"*, and logs out. Two days later from her phone, she logs in, navigates to "My Routes", and opens her saved itinerary with full stop details, notes, and offline-compatible map information.

---

### 3.3 Use Case Diagrams

#### 3.3.1 Whole-System Use Case Diagram

```mermaid
flowchart LR
    Traveler["UT-01: Traveler"]
    Admin["UT-02: Administrator"]
    ExtAPI["UT-03: External APIs (ORS / Gemini)"]

    subgraph Rotala["Rotala System Boundary"]
        UC01(["UC-01: Authenticate Account"])
        UC02(["UC-02: Generate Itinerary"])
        UC03(["UC-03: View Route & Map"])
        UC04(["UC-04: Edit Itinerary (Natural Language)"])
        UC05(["UC-05: Edit Route Manually"])
        UC06(["UC-06: Save & Manage Routes"])
        UC07(["UC-07: Ingest & Clean Place Data"])
        UC08(["UC-08: Verify Places via Google API"])
    end

    Traveler --> UC01
    Traveler --> UC02
    Traveler --> UC03
    Traveler --> UC04
    Traveler --> UC05
    Traveler --> UC06

    Admin --> UC07
    Admin --> UC08

    UC02 -.->|«include»| ExtAPI
    UC04 -.->|«include»| ExtAPI
    UC07 -.->|«include»| ExtAPI
    UC08 -.->|«include»| ExtAPI
```

#### 3.3.2 Functionality-Specific Use Case Diagram — Route Generation & Validation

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

### 3.4 Detailed Use Cases

#### 3.4.1 Use Case Coverage Matrix

| Parent Task ID | Functional Requirement(s) | Use Case ID | Scenario ID |
|---|---|---|---|
| **T-01** | FR-01, FR-02, FR-14 | UC-07, UC-08 | SC-01 |
| **T-02** | FR-03 | UC-01 | SC-01, SC-04 |
| **T-03** | FR-04 | UC-02 | SC-01, SC-02 |
| **T-04** | FR-05, FR-06 | UC-02 | SC-01, SC-02 |
| **T-05** | FR-07, FR-08, FR-09 | UC-02, UC-04, UC-05 | SC-01, SC-02, SC-03 |
| **T-06** | FR-10 | UC-04 | SC-02 |
| **T-07** | FR-11 | UC-05 | SC-03 |
| **T-08** | FR-12 | UC-03 | SC-01, SC-03 |
| **T-09** | FR-13 | UC-06 | SC-04 |

---

#### 3.4.2 UC-01 — Authenticate Account
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-03
- **Pre-conditions:** User has access to web browser and internet connection.
- **Main Success Flow:**
  1. Traveler navigates to the login/register screen.
  2. Traveler enters email address and password.
  3. System validates email format, hashes password (or verifies Argon2id hash), and issues a secure JWT token.
  4. System redirects traveler to the main trip request dashboard.
- **Alternative Flows:**
  - **A1 — Invalid Credentials:** System displays clear error notification without revealing whether email or password was incorrect.
- **Post-conditions:** Traveler session is authenticated with role `traveler`.

---

#### 3.4.3 UC-02 — Generate Personalized Route
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-04, FR-05, FR-06, FR-07, FR-08, FR-09
- **Pre-conditions:** Traveler is authenticated and database contains active places.
- **Main Success Flow:**
  1. Traveler selects duration (e.g. 3 days), budget (e.g. 4000 TL), budget tier, pace, visitor type, interests, and accommodation.
  2. Traveler clicks "Generate Route".
  3. System filters and ranks 30–60 candidate places matching selected interests within proximity to accommodation.
  4. System prompts the LLM with candidate place data and itinerary constraints.
  5. System validates LLM output against budget, opening hours, and travel time limits.
  6. System optimizes daily stop ordering via 2-opt heuristic.
  7. System saves the generated itinerary as a `draft` route and displays the interactive view.
- **Alternative / Exception Flows:**
  - **E1 — LLM Timeout / Rate Limit:** System automatically retries with secondary model (Groq) or returns nearest-neighbor candidate plan with reliability warning.
- **Post-conditions:** A valid multi-day itinerary is rendered and stored with status `draft`.

---

#### 3.4.4 UC-03 — View Itinerary and Map
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-12
- **Pre-conditions:** Route has been generated or opened from saved trips.
- **Main Success Flow:**
  1. System renders day-by-day tabs showing stop arrival/departure times, visit length, entry fees, and rationale.
  2. System displays interactive Leaflet map with numbered markers for each stop and polyline paths for travel legs.
  3. System shows `© OpenStreetMap contributors` attribution notice.
- **Post-conditions:** Traveler can review full route details and visual spatial layout.

---

#### 3.4.5 UC-04 — Edit Route in Natural Language
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-10, FR-08, FR-09
- **Pre-conditions:** Active draft or saved route is loaded.
- **Main Success Flow:**
  1. Traveler enters a modification request (e.g., *"Make day 2 more relaxed and add Galata Tower"*).
  2. System parses utterance into `RouteConstraints` (`required_place_ids`, `category_weights`, `pace`).
  3. System regenerates and re-validates the affected days, preserving all unchanged constraints.
  4. System increments route `version` and displays updated schedule.
- **Alternative Flows:**
  - **A1 — Ambiguous Request:** System asks a clarification question instead of making false assumptions.
- **Post-conditions:** Route is updated with new constraints while maintaining database consistency.

---

#### 3.4.6 UC-05 — Edit Route Manually
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-11, FR-08, FR-09
- **Pre-conditions:** Route is displayed in the itinerary view.
- **Main Success Flow:**
  1. Traveler clicks "Remove", "Move Up", "Move Down", or "Add Place" on a stop.
  2. System validates constraint change, swaps stop positions atomically, and recalculates travel times.
  3. System updates timeline and warns traveler if a stop now falls outside opening hours.
- **Post-conditions:** Stop ordering is updated and optimistic locking `version` is incremented.

---

#### 3.4.7 UC-06 — Save and Manage Itineraries
- **Actor:** UT-01 Traveler
- **Related Requirements:** FR-13
- **Pre-conditions:** Traveler is viewing a generated `draft` route.
- **Main Success Flow:**
  1. Traveler clicks "Save Itinerary", inputs a custom title (e.g. *"Istanbul 3-Day Highlights"*), and confirms.
  2. System updates route status to `saved` and binds it permanently to the user account.
  3. Traveler can later open "My Routes", browse past trips, or delete unwanted plans.
- **Post-conditions:** Route `status` changes from `draft` to `saved`.

---

#### 3.4.8 UC-07 — Ingest and Clean Place Data
- **Actor:** UT-02 System Administrator
- **Related Requirements:** FR-01, FR-02
- **Pre-conditions:** Overpass API and Wikidata SPARQL endpoints are available.
- **Main Success Flow:**
  1. Administrator executes data collection script (`collect_places.py`).
  2. Pipeline fetches raw OSM elements and Wikidata entities across Istanbul.
  3. Pipeline executes cleaning and deduplication (`clean_places.py`), resolving duplicate Q-IDs (`uq_places_wikidata_active`) and normalizing addresses.
  4. Database loader (`load_places.py`) upserts places and child tables into PostgreSQL/PostGIS.
- **Post-conditions:** Database contains verified active places meeting schema constraints.

---

#### 3.4.9 UC-08 — Verify Places via Google Places API
- **Actor:** UT-02 System Administrator
- **Related Requirements:** FR-14
- **Pre-conditions:** Google Places API key is configured with active free quota.
- **Main Success Flow:**
  1. Administrator executes live verification helper (`verify_places.py`).
  2. Helper performs ephemeral Place Search / Place Details lookup for target places to verify current operating hours and venue status.
  3. Verification findings are compared with OSM/official data.
  4. Helper terminates without writing raw Google response objects to the permanent repository database.
- **Post-conditions:** Venue data accuracy is verified in full compliance with Google Places terms of service.
