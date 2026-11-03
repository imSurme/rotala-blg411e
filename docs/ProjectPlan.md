# Software Engineering — Project Plan

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering, Istanbul Technical University, Fall 2026 |
| **Report name** | Project Plan |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan — 150220115, İbrahim Mert Sürme — 150220052, Celil Aslan — 150210703, Mustafa Çağşak — 150220060, Hikmet Gültekin — 150220321 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-10-25 |
| **Document version** | 1.1 |

---

## 1. Introduction

### 1.1 Scope

**Project overview:**  
People planning a short city trip usually build their plan from blogs, maps and review sites. General-purpose chatbots produce a plan quickly, but it often contains closed venues, unrealistic distances, budget overruns or places that do not exist. Rotala is a web application for individual travelers that creates a personalized, day-by-day route for Istanbul from the number of days, budget, interests, pace and an optional accommodation location. The system selects candidate places from our own database and an LLM orders a subset of those candidates into days; it never invents places, hours or prices. A deterministic validation layer checks budget, opening hours, travel time and daily load, and repairs the route. Users can edit routes manually or in natural language and save them to their account.

**In scope:**
- Trip request: Istanbul, days, budget and budget level, interests, pace, optional accommodation location.
- Place database: Istanbul places from OpenStreetMap (Overpass API) and Wikidata, stored with location, category, opening hours and fees; official sources (and Google Places API for live lookup verification, not permanent storage) fill gaps for popular places.
- Route generation: candidate selection from the database; the LLM orders candidates into days with short explanations and meal breaks.
- Validation and optimization: budget (including fixed budget-level meal estimates), opening hours, travel time and daily load checks; reordering (nearest neighbor + 2-opt) and repair.
- Natural-language editing for a fixed set of request types, with a clarification question for unclear requests.
- Manual editing (add, remove, reorder) with re-validation.
- Day-by-day route view and map view with OpenStreetMap / Leaflet attribution.
- User accounts: register, log in, save and view routes; routes require a logged-in account.

**Optional scope** (from Customer Meeting 1, in priority order; small/medium items started only if the baseline is ahead of schedule):

- Reviews of places and routes (logged-in users write, everyone reads).
- Museum features: separate entry fees for foreign visitors and Turkish citizens (synthetic where needed) and a museum card suggestion.
- Public transport information and real-time traffic data.

**Out of scope:**
- Booking and payments (hotels, flights, tickets, museum cards, restaurants).
- Restaurant price and hour validation (meals use fixed budget-level estimates).
- Mosque prayer-time closures (fixed hours with a warning).
- Guaranteeing the mathematically optimal route.
- Native mobile apps (the web app is mobile-friendly).
- Cities other than Istanbul in this version.
- Social sharing of routes.

**Assumptions and constraints:**
- **Time:** development runs from 19 Oct to the Code Freeze on 25 Dec 2026 (10 weeks); the demo is on 26 Dec and the presentation on 28 Dec. Course document deadlines are fixed.
- **Team:** five students who also take other courses, each available 8 hours per week (0.20 FTE). Republic Day (29 Oct), the mid-semester break (16–20 Nov) and November midterms reduce effective availability by about 0.5 man-weeks across the team.
- **Budget:** free tiers only (Gemini API, Groq, OpenRouteService, Render, Neon, Google Maps Platform monthly per-SKU free usage tier).
- **Technology:** stack fixed in the charter (FastAPI, PostgreSQL/PostGIS, React, LiteLLM).
- **AI teammates:** Claude, ChatGPT and Gemini are used for code, tests, reviews and research; all output is reviewed by a team member and merged only through PRs.
- **Data:** Google Places data may not be stored permanently (terms of service); only OpenStreetMap, Wikidata and manually verified data from official sources are stored in the database, with required `© OpenStreetMap contributors` (ODbL) attribution displayed in the UI and map.

### 1.2 Deliverables

| Deliverable ID | Deliverable name | Description / contents | Acceptance criterion |
|---|---|---|---|
| D-01 | Place database and data pipeline | Scripts that collect, clean and load Istanbul places into PostgreSQL/PostGIS; hours and fees for popular places | At least 300 places loaded; the top 100 places (ranked by Wikidata sitelink count and OSM tag completeness) have verified hours and fees; scripts re-run without errors |
| D-02 | Backend API and user accounts | FastAPI service for authentication, trip requests, route generation, editing and saved routes | All endpoints documented in OpenAPI and covered by integration tests; users can access only their own routes |
| D-03 | LLM module | Candidate-based route generation and natural-language edit parsing with Gemini (Groq as fallback) | Outputs are schema-valid; routes contain only database places; supported edit requests are parsed correctly in tests |
| D-04 | Route validation and optimization engine | Distance service, constraint checks, reordering and repair | Generated routes respect budget, opening hours, travel time and daily load in all test scenarios |
| D-05 | Web frontend | React app with trip form, route view, map, editing screens and account pages | A user can complete the full flow (log in → request → view → edit → save) on desktop and mobile |
| D-06 | Test suite, CI/CD and deployment | Tests in `tests/`, GitHub Actions pipeline, Docker Compose, cloud deployment (Render, Neon) | CI passes on `main`; backend coverage ≥ 80%; the app runs on the cloud |
| D-07 | Documentation | Course documents, README, user guide and AI-usage report | All documents released on time; README describes setup and team responsibilities |
| D-08 | Release v1.0.0, demo and presentation | Code Freeze release on `main`, demo scenarios and final presentation | `v1.0.0` published by 25 Dec; demo (26 Dec) and presentation (28 Dec) run from this release |
| D-09 | Optional extensions | Reviews, museum features, public transport and traffic | Each implemented extension passes its acceptance tests |

### 1.3 Functional Requirements / Tasks

| Task ID | Functional requirement / task | Description | Related deliverable ID(s) |
|---|---|---|---|
| T-01 | Place data collection and storage | The system has a curated Istanbul place dataset with location, category, hours and fees | D-01 |
| T-02 | User accounts and access control | Users register and log in; only logged-in users create and see their own routes | D-02, D-05 |
| T-03 | Trip request | The user enters trip parameters; invalid input is rejected with clear messages | D-02, D-05 |
| T-04 | LLM route generation | The system selects candidate places and the LLM orders them into days with explanations | D-01, D-02, D-03 |
| T-05 | Route validation and optimization | The system checks constraints, reorders stops and repairs violations | D-04 |
| T-06 | Natural-language route editing | The user changes the route with a sentence; the route is re-optimized | D-02, D-03, D-04, D-05 |
| T-07 | Manual route editing | The user adds, removes and reorders stops; every change is re-validated | D-02, D-04, D-05 |
| T-08 | Route and map presentation | The route is shown day by day and on a map with numbered stops | D-05 |
| T-09 | Saved routes | Logged-in users save, list and open their routes | D-02, D-05 |
| T-10 | Testing, CI/CD and release | Tests, CI pipeline, deployment, the v1.0.0 release, demo and presentation | D-06, D-08 |
| T-11 | Documentation and project management | Course documents, customer meetings, sprint management and AI-usage reporting | D-07 |
| T-12 | Reviews *(optional)* | Logged-in users review places and routes; everyone reads reviews | D-09 |
| T-13 | Public transport and traffic *(optional)* | Travel times use transit or live traffic data where available | D-09 |
| T-14 | Museum features *(optional)* | Fees per visitor type and museum card suggestion | D-09 |

### 1.4 Non-functional Issues

| Quality attribute | Requirement / concern | How it will be assessed |
|---|---|---|
| Security | Passwords are hashed; JWT authentication and route-ownership checks ensure users access only their own routes; API keys are never committed; no personal data is sent to the LLM | Access-control and authentication tests (WBS-2.2, WBS-10.3); secret scanning in CI (WBS-10.1) |
| Performance | A 3-day route is typically generated in under 30 seconds; other API calls respond in under 2 seconds, excluding cold starts of the free hosting tier | Performance tests with a fixed set of sample requests on the deployed app, run after a warm-up request (WBS-10.3) |
| Usability | Mobile-friendly interface; clear error and warning messages; a first-time user can create a route without help | End-to-end tests on desktop and mobile viewports (WBS-10.2); short usability test with 5 users (WBS-10.3) |
| Reliability | If the main LLM fails or hits its limit, the system switches to the fallback; the app shows an error instead of crashing | Tests with simulated LLM failures and timeouts (WBS-4.3, WBS-10.3) |
| Data correctness | Every place in a route exists in the database; hours and fees come only from the database | Tests that reject unknown place IDs (WBS-4.4); validation tests (WBS-5.2) |
| Cost | The system is developed, tested, hosted and demonstrated at zero monetary cost: only the free tiers listed in §1.1 are used, and LLM, OpenRouteService, Overpass and Google Places usage stays within their free quotas | Token counts and outcome of every LLM request are logged (`llm_calls`, WBS-4.3) and compared with the free-tier quotas; provider usage pages are checked at each sprint review (WBS-11.2); behaviour at a free-tier limit is tested with simulated rate-limit errors (WBS-10.3) |

---

## 2. Project Plan — Work Breakdown Structure (WBS)

| WBS activity ID | Parent task ID | Activity / subtask | Description / completion condition | Size (T/S/M/L/XL) |
|---|---|---|---|---|
| WBS-1.1 | T-01 | Collect place data | Overpass and Wikidata scripts collect Istanbul places in the selected categories *(in progress, week 1)* | M |
| WBS-1.2 | T-01 | Clean and load place data | Data is cleaned, categorized and loaded into PostGIS | M |
| WBS-1.3 | T-01 | Complete hours and fees | Hours and fees of the top 100 places (by Wikidata sitelinks and OSM tag completeness) are verified and stored with their source | M |
| WBS-1.4 | T-01 | Google Places verification | Live lookup helper checks opening hours and venue status via Google Places API without permanent storage | S |
| WBS-2.1 | T-02 | Database schema | Tables and migrations for places, users and routes *(completed in week 1)* | S |
| WBS-2.2 | T-02 | Authentication and access control | Register, login, JWT and route-ownership checks work and are tested | M |
| WBS-2.3 | T-02 | Login and register UI | Register and login pages, token handling and route protection in the React app | S |
| WBS-3.1 | T-03 | Trip request API | Endpoint accepts and validates trip parameters | S |
| WBS-3.2 | T-03 | Trip request form and app skeleton | React app set up; form sends valid requests *(completed in week 1)* | S |
| WBS-4.1 | T-04 | Route data format | Pydantic schema agreed between LLM and route engine owners *(completed in week 1)* | T |
| WBS-4.2 | T-04 | Candidate selection | Query returns 30–60 suitable places for a request | S |
| WBS-4.3 | T-04 | Prompt and LLM client | Prompt design; LiteLLM client with Gemini and Groq fallback | M |
| WBS-4.4 | T-04 | Generation endpoint | End-to-end generation; unknown place IDs rejected | S |
| WBS-5.1 | T-05 | Distance service | Walking and driving times from OpenRouteService with caching *(completed in week 1)* | S |
| WBS-5.2 | T-05 | Constraint checks | Budget (including fixed per-tier meal estimates), opening hours, travel time and daily load checks | M |
| WBS-5.3 | T-05 | Reordering and repair | Nearest neighbor + 2-opt ordering; violations repaired or sent back to the LLM | L |
| WBS-6.1 | T-06 | Edit request parser | Supported request types turned into constraint changes; clarification for unclear requests | M |
| WBS-6.2 | T-06 | Apply edit and re-optimize | Endpoint applies the change and re-runs validation and optimization | S |
| WBS-6.3 | T-06 | Natural-language edit UI | Text input and result display | S |
| WBS-7.1 | T-07 | Manual edit API | Add, remove and reorder operations with re-validation | S |
| WBS-7.2 | T-07 | Manual edit UI | Buttons for add, remove and move up/down | S |
| WBS-8.1 | T-08 | Route view | Day-by-day list with times, fees, explanations and warnings | S |
| WBS-8.2 | T-08 | Map view | Leaflet map with numbered stops, accommodation and `© OpenStreetMap contributors` ODbL attribution | S |
| WBS-9.1 | T-09 | Saved routes API | Save, list and open routes of the current user | S |
| WBS-9.2 | T-09 | My routes page | List and open saved routes | T |
| WBS-10.1 | T-10 | Repository and CI setup | Branch protection, GitHub Actions (lint, tests, coverage, secret scanning), Docker Compose | S |
| WBS-10.2 | T-10 | Integration and end-to-end tests | API integration tests and Playwright tests for the main flow | M |
| WBS-10.3 | T-10 | Performance, reliability, security and usability tests | Tests for all non-functional requirements in §1.4, including simulated LLM failures and the 5-user usability check | S |
| WBS-10.4 | T-10 | Cloud deployment | App deployed on Render with Neon database | S |
| WBS-10.5 | T-10 | Release, demo and presentation | `v1.0.0` released on `main` (25 Dec); demo (26 Dec) and final presentation (28 Dec) | S |
| WBS-11.1 | T-11 | Course documents | Project Plan, Requirements Spec, Requirements Analysis, Design Spec and Test Spec | XL |
| WBS-11.2 | T-11 | Project management and customer meetings | Sprints, board, meeting notes and `customer-requests` issues | M |
| WBS-11.3 | T-11 | README, user guide and AI-usage report | Documents complete and up to date at Code Freeze | S |
| WBS-12.1 | T-12 | Reviews *(optional)* | Review API and UI | M |
| WBS-13.1 | T-13 | Public transport and traffic *(optional)* | Integration of a transit or traffic data source | L |
| WBS-14.1 | T-14 | Museum features *(optional)* | Fees per visitor type and museum card comparison | M |

**WBS decomposition notes:**  
Each activity is small enough for one member (or a pair on shared activities) and ends with a merged PR. Unit tests are part of each development activity (test-first) and are not listed separately; WBS-10.2 and 10.3 cover tests across modules and non-functional assessments. As of the submission date (25 Oct, end of week 1), the week 1 activities (WBS-2.1, WBS-3.2, WBS-4.1 and WBS-5.1) are completed and WBS-1.1 is halfway done; in particular, the route data format (WBS-4.1) has been agreed and committed so that the LLM module and the route engine can proceed in parallel. The frontend is built against agreed API contracts and mock data, so it can progress before the backend is complete. Optional activities (WBS-12.1–14.1) are not part of the baseline.

> **Course guideline note:** User stories for these subtasks will be written in the separate requirements document; this project plan defines and sizes the subtasks.

---

## 3. Estimates

| WBS activity ID | Size | Estimated effort (man-weeks) | Basis / assumptions |
|---|---|---|---|
| WBS-1.1 | M | 0.30 | New APIs to learn; several categories |
| WBS-1.2 | M | 0.30 | Deduplication and category mapping |
| WBS-1.3 | M | 0.30 | Mostly manual work; AI-assisted lookup, human verification |
| WBS-1.4 | S | 0.15 | API wrapper within monthly free quota; no permanent storage |
| WBS-2.1 | S | 0.15 | Standard schema with SQLAlchemy and Alembic |
| WBS-2.2 | M | 0.30 | Security-critical; needs careful tests |
| WBS-2.3 | S | 0.15 | Two forms, token storage and protected routes |
| WBS-3.1 | S | 0.15 | Simple validated endpoint |
| WBS-3.2 | S | 0.15 | Project setup and one form |
| WBS-4.1 | T | 0.05 | Short agreement and one schema file |
| WBS-4.2 | S | 0.15 | One spatial query with scoring |
| WBS-4.3 | M | 0.30 | Prompt iterations and fallback handling |
| WBS-4.4 | S | 0.15 | Integration of existing parts |
| WBS-5.1 | S | 0.15 | API wrapper and cache |
| WBS-5.2 | M | 0.30 | Several independent rules (incl. meal estimates), each with tests |
| WBS-5.3 | L | 0.50 | Most complex algorithmic work in the project |
| WBS-6.1 | M | 0.30 | Prompt design and handling of unclear input |
| WBS-6.2 | S | 0.15 | Reuses the validation engine |
| WBS-6.3 | S | 0.15 | One component |
| WBS-7.1 | S | 0.15 | Reuses the validation engine |
| WBS-7.2 | S | 0.15 | Simple controls |
| WBS-8.1 | S | 0.15 | One main view |
| WBS-8.2 | S | 0.15 | Leaflet with markers, lines and ODbL attribution |
| WBS-9.1 | S | 0.15 | Standard CRUD |
| WBS-9.2 | T | 0.05 | One list page |
| WBS-10.1 | S | 0.15 | Standard templates and secret scanning |
| WBS-10.2 | M | 0.30 | Shared across backend, LLM and frontend owners |
| WBS-10.3 | S | 0.15 | Small fixed test set and 5-user usability check |
| WBS-10.4 | S | 0.15 | Free-tier setup and environment variables |
| WBS-10.5 | S | 0.15 | Release checklist, demo rehearsal and presentation |
| WBS-11.1 | XL | 1.00 | Five course documents written by all members |
| WBS-11.2 | M | 0.30 | Spread over the whole term |
| WBS-11.3 | S | 0.15 | Updated throughout, finalized at Code Freeze |
| **Total (baseline)** | — | **7.30** | — |
| WBS-12.1 *(optional)* | M | 0.30 | Not in baseline |
| WBS-13.1 *(optional)* | L | 0.50 | Not in baseline; depends on data availability |
| WBS-14.1 *(optional)* | M | 0.30 | Not in baseline |

**Effort distribution by category (baseline):**

| Category | WBS activities | Effort (man-weeks) | Hours | Share |
|---|---|---|---|---|
| Data collection and preparation | WBS-1.1–1.4 | 1.05 | 42 | 14.4% |
| Development (code and unit tests) | WBS-2.1–9.2 | 3.90 | 156 | 53.4% |
| Integration, system and non-functional testing | WBS-10.2, WBS-10.3 | 0.45 | 18 | 6.2% |
| DevOps, deployment and release | WBS-10.1, WBS-10.4, WBS-10.5 | 0.45 | 18 | 6.2% |
| Documentation | WBS-11.1, WBS-11.3 | 1.15 | 46 | 15.7% |
| Project management and customer meetings | WBS-11.2 | 0.30 | 12 | 4.1% |
| **Total** | — | **7.30** | **292** | **100%** |

Unit tests are written test-first inside each development activity, so they are counted under development rather than testing; the testing category covers only cross-module and non-functional tests.

**Estimation method:**  
The team sized each activity by comparison with the others and converted sizes with a fixed scale: T = 0.05, S = 0.15, M = 0.30, L = 0.50 and XL = 1.00 man-weeks (1 man-week = 40 hours). Estimates are human effort and already assume heavy AI-assisted work: AI teammates generate boilerplate code, test drafts and document drafts, while human hours focus on architecture, prompting, reviewing and fixing AI output.

**Capacity check:** 5 members × 10 weeks × 0.20 FTE (8 hours/week) = 10.0 man-weeks, reduced to about 9.5 man-weeks for Republic Day, the mid-semester break and the November midterm period. The baseline needs 7.30 man-weeks, which leaves about 2.20 man-weeks of effort reserve for estimation errors, rework after reviews and customer requests. Because effort reserve alone cannot absorb calendar slips on the critical path, members whose streams finish in weeks 7–8 (İbrahim Mert, Deniz) are available in weeks 8–9 to assist on testing and bug fixing. Only smaller optional activities (WBS-12.1 or WBS-14.1) are candidates to be pulled in after the Design Spec if the baseline is ahead of schedule; WBS-13.1 is kept last because of its size and external data risk.

**Effort versus duration:** In general, if an activity requires **2 man-weeks** and **2 fully allocated team members** can work in parallel, its estimated duration is **1 week** (assuming no other constraints). In our team, each member allocates **0.15 FTE** (6 hours/week) to development and **0.05 FTE** (2 hours/week) to documents and project management, so a single member completes an **S (0.15 man-week)** activity in **1 week** and an **M (0.30 man-week)** activity in **2 weeks**. AI teammates are already reflected in the estimates (see above).

---

## 4. Resources

### 4.1 Team Structure and Member Roles

| Member | Student ID | Role(s) | Main responsibilities | Backup member (for R-02) |
|---|---|---|---|---|
| Deniz İnan Doğan | 150220115 | Project Manager / Scrum Master; data engineer | Sprints, board, meetings, progress tracking; data pipeline, place data, candidate selection | İbrahim Mert Sürme |
| İbrahim Mert Sürme | 150220052 | Product Owner, requirements and customer liaison, AI-usage lead; LLM engineer | Backlog and priorities, customer requests, AI-usage report; LLM integration, prompts, edit parsing | Deniz İnan Doğan |
| Celil Aslan | 150210703 | Configuration and release manager; backend developer | Branches, releases, CI/CD, Code Freeze; API, database, authentication, deployment | Mustafa Çağşak |
| Mustafa Çağşak | 150220060 | Quality and test lead; route engine developer | Test strategy and reports; distance service, validation and optimization | Celil Aslan |
| Hikmet Gültekin | 150220321 | Documentation coordinator; frontend developer | Consistency of documents; user interface, map and editing screens, end-to-end tests | Celil Aslan |
| Claude (incl. Claude Code) | — | AI teammate | Code, tests and document drafts | — |
| ChatGPT | — | AI teammate | Code; review of other agents' output; user story drafts | — |
| Gemini | — | AI teammate | Code; research on APIs and data sources; data scripts | — |

### 4.2 Member-to-Activity Assignment

| WBS activity ID | Assigned member | Responsibility | Allocation to activity (FTE) |
|---|---|---|---|
| WBS-1.1 | Deniz İnan Doğan | Collection scripts | 0.15 |
| WBS-1.2 | Deniz İnan Doğan | Cleaning and loading | 0.15 |
| WBS-1.3 | Deniz İnan Doğan | Hours and fees | 0.15 |
| WBS-1.4 | Deniz İnan Doğan | Google Places verification | 0.15 |
| WBS-2.1 | Celil Aslan | Schema and migrations | 0.15 |
| WBS-2.2 | Celil Aslan | Authentication and access control | 0.15 |
| WBS-2.3 | Hikmet Gültekin | Login and register UI | 0.15 |
| WBS-3.1 | Celil Aslan | Trip request API | 0.15 |
| WBS-3.2 | Hikmet Gültekin | App skeleton and form | 0.15 |
| WBS-4.1 | İbrahim Mert Sürme, Mustafa Çağşak | Route schema | 0.025 each |
| WBS-4.2 | Deniz İnan Doğan | Candidate query | 0.15 |
| WBS-4.3 | İbrahim Mert Sürme | Prompt and LLM client | 0.15 |
| WBS-4.4 | İbrahim Mert Sürme | Generation endpoint | 0.15 |
| WBS-5.1 | Mustafa Çağşak | Distance service | 0.15 |
| WBS-5.2 | Mustafa Çağşak | Constraint checks | 0.15 |
| WBS-5.3 | Mustafa Çağşak | Reordering and repair | 0.17 |
| WBS-6.1 | İbrahim Mert Sürme | Edit parser | 0.15 |
| WBS-6.2 | İbrahim Mert Sürme | Edit endpoint | 0.15 |
| WBS-6.3 | Hikmet Gültekin | Edit UI | 0.15 |
| WBS-7.1 | Celil Aslan | Manual edit API | 0.15 |
| WBS-7.2 | Hikmet Gültekin | Manual edit UI | 0.15 |
| WBS-8.1 | Hikmet Gültekin | Route view | 0.15 |
| WBS-8.2 | Hikmet Gültekin | Map view | 0.15 |
| WBS-9.1 | Celil Aslan | Saved routes API | 0.15 |
| WBS-9.2 | Hikmet Gültekin | My routes page | 0.05 |
| WBS-10.1 | Celil Aslan | CI and Docker | 0.15 |
| WBS-10.2 | Mustafa Çağşak | Integration tests (week 8) | 0.10 |
| WBS-10.2 | İbrahim Mert Sürme | Integration tests (week 9) | 0.10 |
| WBS-10.2 | Hikmet Gültekin | End-to-end tests (weeks 8–9) | 0.05 |
| WBS-10.3 | Mustafa Çağşak, Deniz İnan Doğan | Performance, reliability, security and usability tests (week 9) | 0.075 each |
| WBS-10.4 | Celil Aslan | Deployment | 0.15 |
| WBS-10.5 | Celil Aslan | Release; all members rehearse the demo and presentation | 0.15 |
| WBS-11.1 | All members | Each member writes the sections of their own area (0.15 man-weeks each) | 0.015 each |
| WBS-11.1 | Hikmet Gültekin | Coordination, consistency and traceability checks (0.25 man-weeks in total) | 0.025 |
| WBS-11.2 | Deniz İnan Doğan, İbrahim Mert Sürme | Sprint management; customer requests | 0.015 each |
| WBS-11.3 | İbrahim Mert Sürme | README, user guide, AI-usage report | 0.015 |
| WBS-12.1 *(optional)* | Celil Aslan, Hikmet Gültekin | Review API and UI (if pulled in from reserve) | — |
| WBS-13.1 *(optional)* | Mustafa Çağşak | Transit/traffic integration (if pulled in from reserve) | — |
| WBS-14.1 *(optional)* | Deniz İnan Doğan, İbrahim Mert Sürme | Museum fees and card comparison (if pulled in from reserve) | — |

**Availability or allocation constraints:**  
Each member works 8 hours per week (0.20 FTE) on the project: 0.15 FTE (6 hours/week) on the development activity of the week and the remaining 0.05 FTE (2 hours/week) on documents, reviews and meetings. Availability drops in the November midterm period and the mid-semester break (16–20 Nov); Republic Day (29 Oct) is a holiday. During WBS-5.3, Mustafa Çağşak works 0.17 FTE on reordering/repair and keeps 0.03 FTE for documents and meetings; during week 5 (WBS-9.2, 0.05 FTE), Hikmet Gültekin uses the freed 0.10 FTE for document coordination before the Requirements Analysis deadline. In weeks 8–9, İbrahim Mert Sürme and Deniz İnan Doğan join Mustafa Çağşak and Hikmet Gültekin on WBS-10.2 and WBS-10.3 so that critical-path testing is shared across four members. Every member reviews teammates' PRs as the designated backup in §4.1. Estimated baseline loads per member are between 1.35 and 1.60 man-weeks (54–63 hours total over the 10-week term), so the work is evenly distributed.

---

## 5. Schedule

### 5.1 PERT Chart — Activity Sequence

Durations are in weeks (effort ÷ allocation, rounded up).

```mermaid
flowchart LR
    START((Start)) --> W11["WBS-1.1<br/>Collect place data<br/>2w (in progress)"]
    W11 --> W12["WBS-1.2<br/>Clean and load<br/>2w"]
    W21 --> W12
    W12 --> W42["WBS-4.2<br/>Candidate selection<br/>1w"]
    W12 --> W13["WBS-1.3<br/>Hours and fees<br/>2w"]
    W13 --> W14["WBS-1.4<br/>Google Places verification<br/>1w"]
    START --> W41["WBS-4.1<br/>Route data format<br/>1w (done)"]
    W41 --> W43["WBS-4.3<br/>Prompt and LLM client<br/>2w"]
    W43 --> W61["WBS-6.1<br/>Edit parser<br/>2w"]
    START --> W51["WBS-5.1<br/>Distance service<br/>1w (done)"]
    W51 --> W52["WBS-5.2<br/>Constraint checks<br/>2w"]
    W41 --> W52
    W52 --> W53["WBS-5.3<br/>Reordering and repair<br/>3w"]
    START --> W21["WBS-2.1<br/>Database schema<br/>1w (done)"]
    W21 --> W101["WBS-10.1<br/>CI setup<br/>1w"]
    W101 --> W22["WBS-2.2<br/>Authentication<br/>2w"]
    W22 --> W31["WBS-3.1<br/>Trip request API<br/>1w"]
    W31 --> W91["WBS-9.1<br/>Saved routes API<br/>1w"]
    W42 --> W44["WBS-4.4<br/>Generation endpoint<br/>1w"]
    W61 --> W44
    W31 --> W44
    W52 --> W44
    W44 --> W62["WBS-6.2<br/>Apply edit<br/>1w"]
    W53 --> W62
    W61 --> W62
    W91 --> W71["WBS-7.1<br/>Manual edit API<br/>1w"]
    W52 --> W71
    START --> W32["WBS-3.2<br/>App skeleton and form<br/>1w (done)"]
    W32 --> W81["WBS-8.1<br/>Route view<br/>1w"]
    W81 --> W82["WBS-8.2<br/>Map view<br/>1w"]
    W82 --> W23["WBS-2.3<br/>Login and register UI<br/>1w"]
    W23 --> W92["WBS-9.2<br/>My routes page<br/>1w"]
    W92 --> W63["WBS-6.3<br/>Edit UI<br/>1w"]
    W63 --> W72["WBS-7.2<br/>Manual edit UI<br/>1w"]
    W62 --> W102["WBS-10.2<br/>Integration and E2E tests<br/>2w"]
    W71 --> W102
    W72 --> W102
    W13 --> W102
    W14 --> W103
    W71 --> W104["WBS-10.4<br/>Cloud deployment<br/>1w"]
    W104 --> W103["WBS-10.3<br/>Perf, rel, sec & usability tests<br/>1w"]
    W102 --> W105["WBS-10.5<br/>Release, demo & pres.<br/>1w"]
    W103 --> W105
    START --> W111["WBS-11.1<br/>Course documents<br/>continuous"]
    START --> W112["WBS-11.2<br/>Project management<br/>continuous"]
    START --> W113["WBS-11.3<br/>README and AI-usage report<br/>continuous"]
    W111 --> W105
    W112 --> W105
    W113 --> W105
    W105 --> FINISH((Finish))

    classDef critical fill:#ffe1e1,stroke:#d33,stroke-width:3px;
    class W51,W52,W53,W62,W102,W105 critical;
```

**PERT notes (activity durations and dependencies):**  
The project runs in four parallel streams: data (Deniz), LLM (İbrahim Mert), route engine (Mustafa) and backend/frontend (Celil, Hikmet). In week 1 (completed on 25 Oct), the database schema (WBS-2.1), route data format (WBS-4.1), distance service (WBS-5.1) and frontend skeleton (WBS-3.2) were completed, allowing the streams to proceed in parallel from week 2 using agreed schemas and fixture data while full place loading (WBS-1.2, which depends on WBS-2.1) completes in weeks 3–4. While waiting for candidate selection (WBS-4.2) and the trip request API (WBS-3.1) to finish in week 5, İbrahim builds the edit parser (WBS-6.1) in weeks 4–5 and completes the generation endpoint (WBS-4.4, which also uses the constraint checks from WBS-5.2) in week 6. The streams join at the edit endpoint (WBS-6.2) in week 7 and in integration testing (WBS-10.2) in weeks 8–9. Links within a single member's stream (such as `WBS-1.3 → WBS-1.4` for Deniz, `WBS-6.1 → WBS-4.4` for İbrahim, `WBS-2.1 → WBS-10.1 → WBS-2.2` for Celil, and the frontend sequence `WBS-3.2 → 8.1 → 8.2 → 2.3 → 9.2 → 6.3 → 7.2` for Hikmet) are resource-sequencing links reflecting one active task per developer per week, whereas cross-stream arrows are logical data/interface dependencies. Course documents (WBS-11.1), project management (WBS-11.2) and the README/AI-usage report (WBS-11.3) run through the whole term next to development.

### 5.2 Critical Path and Total Project Duration

**Critical path (in activity order):**  
`WBS-5.1 → WBS-5.2 → WBS-5.3 → WBS-6.2 → WBS-10.2 → WBS-10.5`

| Critical-path activity ID | Duration (weeks) | Reason it is critical |
|---|---|---|
| WBS-5.1 | 1 | Constraint checks need travel times *(completed in week 1)* |
| WBS-5.2 | 2 | Reordering and repair build on the checks |
| WBS-5.3 | 3 | Longest single activity; the edit endpoint needs it |
| WBS-6.2 | 1 | Joins the LLM and route engine streams; last feature before integration |
| WBS-10.2 | 2 | All features must be integrated and tested before the release |
| WBS-10.5 | 1 | Covers the fixed Code Freeze (25 Dec), demo (26 Dec) and presentation (28 Dec) |

**Total project schedule:** **10 weeks**, from **2026-10-19** to **2026-12-28** (Code Freeze on 2026-12-25, demo on 2026-12-26 and final presentation on 2026-12-28).

**Critical-path explanation:**  
The critical path (`WBS-5.1 → WBS-5.2 → WBS-5.3 → WBS-6.2 → WBS-10.2 → WBS-10.5`) is the longest pure technical dependency chain in the network: 1 + 2 + 3 + 1 + 2 + 1 = 10 weeks, so it has zero technical float. By contrast, the data, backend and LLM streams each contain at least 1 week of technical float before `WBS-6.2` (for example, `WBS-4.4` depends technically on `WBS-4.3` rather than `WBS-6.1`, `WBS-2.2` does not depend technically on `WBS-10.1`, and `WBS-4.2` can run against initial seeded data from `WBS-1.1`), even though single-developer resource levelling schedules `WBS-4.4` in week 6. To protect the critical path against November midterms and algorithmic complexity, (1) week 1 tasks are already completed, (2) WBS-5.3 can fall back to nearest-neighbor ordering without 2-opt (R-04), and (3) Deniz and İbrahim join integration and non-functional testing in weeks 8–9 after their development streams finish in weeks 7–8.

### 5.3 Gantt Chart — Project Timeline

**Legend:** **Dark/muted bars (`done`)** = Completed week 1 activities · **Red bars (`crit`)** = Critical path activities · **Blue bars** = Standard stream activities · **Light blue bars (`active`)** = Continuous management & documentation activities · **Diamonds** = Course milestones.

```mermaid
%%{init: {
  'theme': 'base',
  'themeVariables': {
    'primaryColor': '#3b82f6',
    'primaryTextColor': '#1e293b',
    'primaryBorderColor': '#1d4ed8',
    'lineColor': '#64748b',
    'secondaryColor': '#dbeafe',
    'tertiaryColor': '#f8fafc',
    'critBkgColor': '#ef4444',
    'critBorderColor': '#b91c1c',
    'taskBkgColor': '#3b82f6',
    'taskBorderColor': '#1d4ed8',
    'taskTextColor': '#ffffff',
    'taskTextDarkColor': '#0f172a',
    'activeTaskBkgColor': '#93c5fd',
    'activeTaskBorderColor': '#2563eb',
    'doneTaskBkgColor': '#94a3b8',
    'doneTaskBorderColor': '#475569',
    'sectionBkgColor': '#f1f5f9',
    'altSectionBkgColor': '#ffffff',
    'gridColor': '#cbd5e1',
    'fontSize': '13px'
  }
}}%%
gantt
    title Rotala — 10-Week Project Timeline (19 Oct – 28 Dec 2026)
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    tickInterval 1week
    weekday monday
    todayMarker off

    section Data (Deniz)
    WBS-1.1 Collect place data (2w)           :w11, 2026-10-19, 2026-11-02
    WBS-1.2 Clean and load (2w)               :w12, 2026-11-02, 2026-11-16
    WBS-4.2 Candidate selection (1w)          :w42, 2026-11-16, 2026-11-23
    WBS-1.3 Complete hours and fees (2w)      :w13, 2026-11-23, 2026-12-07
    WBS-1.4 Google Places verification (1w)   :w14, 2026-12-07, 2026-12-14

    section LLM (İbrahim Mert)
    WBS-4.1 Route data format (1w)            :done, w41, 2026-10-19, 2026-10-26
    WBS-4.3 Prompt and LLM client (2w)        :w43, 2026-10-26, 2026-11-09
    WBS-6.1 Edit request parser (2w)          :w61, 2026-11-09, 2026-11-23
    WBS-4.4 Generation endpoint (1w)          :w44, 2026-11-23, 2026-11-30
    WBS-6.2 Apply edit & re-optimize (1w)     :crit, w62, 2026-11-30, 2026-12-07

    section Route Engine (Mustafa)
    WBS-5.1 Distance service (1w)             :done, crit, w51, 2026-10-19, 2026-10-26
    WBS-5.2 Constraint checks (2w)            :crit, w52, 2026-10-26, 2026-11-09
    WBS-5.3 Reordering and repair (3w)        :crit, w53, 2026-11-09, 2026-11-30

    section Backend (Celil)
    WBS-2.1 Database schema (1w)              :done, w21, 2026-10-19, 2026-10-26
    WBS-10.1 Repo and CI setup (1w)           :w101, 2026-10-26, 2026-11-02
    WBS-2.2 Auth & access control (2w)        :w22, 2026-11-02, 2026-11-16
    WBS-3.1 Trip request API (1w)             :w31, 2026-11-16, 2026-11-23
    WBS-9.1 Saved routes API (1w)             :w91, 2026-11-23, 2026-11-30
    WBS-7.1 Manual edit API (1w)              :w71, 2026-11-30, 2026-12-07
    WBS-10.4 Cloud deployment (1w)            :w104, 2026-12-07, 2026-12-14

    section Frontend (Hikmet)
    WBS-3.2 App skeleton and form (1w)        :done, w32, 2026-10-19, 2026-10-26
    WBS-8.1 Route view (1w)                   :w81, 2026-10-26, 2026-11-02
    WBS-8.2 Map view (1w)                     :w82, 2026-11-02, 2026-11-09
    WBS-2.3 Login and register UI (1w)        :w23, 2026-11-09, 2026-11-16
    WBS-9.2 My routes page (1w)               :w92, 2026-11-16, 2026-11-23
    WBS-6.3 Natural-language edit UI (1w)     :w63, 2026-11-23, 2026-11-30
    WBS-7.2 Manual edit UI (1w)               :w72, 2026-11-30, 2026-12-07

    section QA & Release
    WBS-10.2 Integration & E2E tests (2w)     :crit, w102, 2026-12-07, 2026-12-21
    WBS-10.3 Perf, rel, sec & usability (1w)  :w103, 2026-12-14, 2026-12-21
    WBS-10.5 Release, demo & pres. (1w)       :crit, w105, 2026-12-21, 2026-12-28

    section Docs & PM
    WBS-11.1 Course documents (9w)            :active, w111, 2026-10-19, 2026-12-21
    WBS-11.2 Project management (10w)         :active, w112, 2026-10-19, 2026-12-28
    WBS-11.3 README & AI-usage report (10w)   :active, w113, 2026-10-19, 2026-12-25

    section Milestones
    Project Plan (25 Oct)                     :milestone, m0, 2026-10-25, 0d
    Requirements Spec (02 Nov)                :milestone, m1, 2026-11-02, 0d
    Requirements Analysis (23 Nov)            :milestone, m2, 2026-11-23, 0d
    Design Spec (07 Dec)                      :milestone, m3, 2026-12-07, 0d
    Test Spec (21 Dec)                        :milestone, m4, 2026-12-21, 0d
    Code Freeze & Demo (25-26 Dec)            :milestone, m5, 2026-12-25, 0d
    Presentation (28 Dec)                     :milestone, m7, 2026-12-28, 0d
```

**Schedule consistency check:**  
Durations in the PERT chart and Gantt chart follow effort ÷ allocation from §3 and §4.2, rounded up to whole weeks (WBS-5.3 is planned at 0.17 FTE, see §4.2). Apart from the completed one-week route-schema agreement (WBS-4.1) in week 1, each member works on one development activity at a time. All dependencies in §5.1 are respected in the Gantt chart, the critical path covers the Code Freeze (25 Dec), demo (26 Dec) and final presentation (28 Dec), and all course document deadlines appear as milestones.

---

## 6. Risks

### 6.1 Risk Impact / Probability Chart

| Risk ID | Risk description | Probability (1–5) | Impact (1–5) | Risk score (P × I) | Affected WBS activity ID(s) |
|---|---|---|---|---|---|
| R-01 | Free hosting tiers (Render, Neon) sleep on inactivity or hit connection/resource limits during testing and demo | 4 | 3 | 12 | WBS-10.4, WBS-10.5 |
| R-06 | Midterms, holidays and other courses reduce availability in November | 4 | 3 | 12 | WBS-1.3, WBS-5.3, WBS-6.1, WBS-11.1 |
| R-07 | OpenStreetMap data has missing hours and fees | 4 | 3 | 12 | WBS-1.2, WBS-1.3, WBS-1.4, WBS-5.2 |
| R-08 | External API free-tier rate limits (Gemini, Groq, OpenRouteService, Overpass, Google Places) are reached or models change | 4 | 3 | 12 | WBS-1.1, WBS-1.4, WBS-4.3, WBS-4.4, WBS-5.1, WBS-6.1, WBS-10.2 |
| R-04 | Reordering and repair are harder than estimated | 3 | 4 | 12 | WBS-5.3, WBS-6.2 |
| R-05 | Modules do not fit together at integration (format or API mismatch) | 3 | 4 | 12 | WBS-4.4, WBS-6.2, WBS-10.2 |
| R-03 | The LLM returns invalid output or invents places | 3 | 3 | 9 | WBS-4.3, WBS-4.4, WBS-6.1 |
| R-02 | A member becomes unavailable (illness, workload) and their stream stops | 2 | 4 | 8 | WBS-4.3, WBS-5.3, WBS-6.2 |

| Impact ↓ / Probability → | 1 (Very low) | 2 (Low) | 3 (Medium) | 4 (High) | 5 (Very high) |
|---|---|---|---|---|---|
| **1 — Very low** | — | — | — | — | — |
| **2 — Low** | — | — | — | — | — |
| **3 — Medium** | — | — | R-03 | R-01, R-06, R-07, R-08 | — |
| **4 — High** | — | R-02 | R-04, R-05 | — | — |
| **5 — Very high** | — | — | — | — | — |

### 6.2 Risk Mitigation / Aversion Plan

| Risk ID | Related WBS activity ID(s) | Mitigation / avoidance strategy | Responsible member | Contingency if risk occurs |
|---|---|---|---|---|
| R-01 | WBS-10.4, WBS-10.5 | Provision staging early and deploy full stack in week 8; run a warm-up health-check script 10 minutes before the demo | Celil Aslan | Run the demo from Docker Compose on a local machine |
| R-02 | WBS-4.3, WBS-5.3, WBS-6.2 | Each member has a named backup in §4.1 who reviews their PRs; code and decisions are documented | Deniz İnan Doğan | The named backup in §4.1 takes over; optional work is dropped and weeks 8–9 freed capacity is reallocated |
| R-03 | WBS-4.3, WBS-4.4, WBS-6.1 | Candidate-only prompts; schema validation with Pydantic; unknown place IDs rejected; tests with mocked responses | İbrahim Mert Sürme | Retry with error feedback (at most twice), then fall back to the validation engine's own ordering |
| R-04 | WBS-5.3, WBS-6.2 | Start with a simple heuristic and improve it step by step; the goal is a feasible route, not an optimal one | Mustafa Çağşak | Keep nearest neighbor without 2-opt; drop stops that cannot be repaired and show a warning |
| R-05 | WBS-4.4, WBS-6.2, WBS-10.2 | Route schema agreed in week 1 (WBS-4.1 completed); contract tests in CI; integrate continuously in week 6–7, not only at the end | Celil Aslan | Freeze the interface and fix mismatches in a joint integration session |
| R-06 | WBS-1.3, WBS-5.3, WBS-6.1, WBS-11.1 | Plan lighter weeks around midterms; finish documents early; reallocate freed week 8–9 capacity from Deniz and İbrahim | Deniz İnan Doğan | Use nearest-neighbor fallback on WBS-5.3 and drop optional scope |
| R-07 | WBS-1.2, WBS-1.3, WBS-1.4, WBS-5.2 | Verify the top 100 places by hand; use Google Places live lookup verification and category defaults (e.g. parks always open and free) | Deniz İnan Doğan | Show a "check opening hours" warning for places with default values |
| R-08 | WBS-1.1, WBS-1.4, WBS-4.3, WBS-4.4, WBS-5.1, WBS-6.1, WBS-10.2 | LiteLLM fallback chain (Gemini → Groq); cache OpenRouteService distance matrices and Overpass responses; restrict Google Places lookups to top-100 verification within the monthly free quota; mocked APIs in CI tests | İbrahim Mert Sürme | Switch LLM provider via config; fall back to Haversine walking/driving estimates if OpenRouteService is rate-limited; skip live Google Places check if monthly quota is reached |
