# Project Charter: Rotala – LLM-Powered Travel Route Planner

## 1. Project Purpose and Objectives
Rotala is a web app that creates personalized, day-by-day trip routes. The user enters a city, number of days, budget and interests. An LLM selects and orders real places from our own database, and a validation layer checks and repairs the route (budget, opening hours, distance, daily load). Users can edit routes manually or in natural language (e.g. "lower the budget to 3000 TL") and save them. The first version covers Istanbul only.


## 2. Stakeholders & Roles
* **Product Owner:** İbrahim Mert Sürme
* **Software Engineering Team:**
    * Deniz İnan Doğan : Project Manager / Scrum Master (board, sprints, meetings, tracking). Technical: data collection and cleaning pipeline, place data, data quality
    * İbrahim Mert Sürme : Product Owner (product backlog and priorities), requirements and customer liaison (customer meeting notes, customer-requests issues within 48 hours) and AI usage lead (AI-usage report, API costs). Technical: LLM integration, prompt design, natural-language parsing
    * Celil Aslan : Configuration and release manager (branches, releases, CI/CD, Code Freeze). Technical: backend API and system architecture, database schema, authentication
    * Mustafa Çağşak : Quality and test lead (test plan, coverage, test report). Technical: route validation and optimization, distance service
    * Hikmet Gültekin : Documentation coordinator (consistency of deliverables). Technical: user interface, map view, route editing screens
    * AI agents : AI teammates with no management role. All three generate code, and no agent reviews its own code. All AI output is reviewed by the responsible member, added through a feature branch and PR (never directly to main), and logged in the AI-usage report.
        * Claude (incl. Claude Code) : code generation, tests (test-first) and document drafts
        * ChatGPT : code generation, review of code and designs produced by the other agents, user stories and acceptance criteria drafts
        * Gemini (development assistant, separate from the Gemini API in the product) : code generation, research on APIs, libraries and data sources, data cleaning scripts and synthetic data
* **GH Repo/Project URL:** https://github.com/imSurme/rotala-blg411e · project board: https://github.com/users/imSurme/projects/1

## 3. Project Scope
### Project domain
Travel and tourism. The key users are individual travelers (tourists and locals) planning a short city trip. Later, travel agencies, hotels or city tourism platforms could offer it to their visitors.

### In-Scope
* **Trip request:** city (Istanbul), days, budget and budget level, interests, pace, optional accommodation location.
* **Place database:** collect Istanbul places from OpenStreetMap (Overpass API) and Wikidata, with the Google Places API used to fill gaps such as opening hours (the Google Routes API is used only for the optional public transport suggestions next to a route, CR-11); store location, category, hours and fees; complete missing details for popular places by hand.
* **Route generation:** the LLM selects and orders candidate places into days, with short explanations and meal breaks.
* **Validation and optimization:** check budget, opening hours, distance and daily load; reorder stops with heuristics (nearest neighbor, 2-opt) and repair violations.
* **Natural-language editing:** a fixed set of request types (budget, category, walking amount, days, add or remove a place) turned into constraint changes; unclear requests get a clarification question.
* **Manual editing:** remove, add and reorder places, with re-validation after each change.
* **Map view:** each day's stops, their order and the accommodation.
* **User accounts:** register and log in; creating, editing, saving and viewing routes require a logged-in account, with role-based access.
* **Stretch goals, in priority order:** reviews of places and routes (logged-in users write, everyone reads); public transport information and real-time traffic data; museum features: separate museum entry fees for foreign visitors and Turkish citizens (synthetic where no real data exists) and a museum card suggestion (compare single tickets with a museum card for the visitor type, use the cheaper option in the budget and explain the choice; the validation layer computes the comparison and the LLM writes the explanation); then route quality score, what-if scenarios, alternative plans, accommodation neighborhood suggestions, restaurant and cafe suggestions, drag-and-drop editing, export, more cities.

### Out-of-Scope
* Hotel, flight, ticket, museum card or restaurant booking and any payments (we suggest a museum card but do not sell it).
* Validating restaurant prices and hours (meals use budget-level estimates).
* Mosque prayer-time closures (fixed hours with a warning).
* Guaranteeing the mathematically optimal route.
* Native mobile apps (the web app is mobile-friendly).
* Cities other than Istanbul in the first version.
* Social sharing of routes.

## 4. Technology Stack

### Backend Stack
* Python, FastAPI (service-based REST APIs)
* PostgreSQL with PostGIS
* SQLAlchemy ORM, Alembic migrations
* JWT authentication with role-based authorization
* OpenRouteService (walking and driving times)
* Google Routes API (optional public transport suggestions, information only; CR-11)
* pytest
* Docker, Docker Compose
* GitHub Actions (CI/CD)
* Cloud hosting: Render (API and frontend), Neon (PostgreSQL)

### Frontend Stack
* React (Vite)
* Leaflet with MapLibre GL over OpenFreeMap, OpenStreetMap tiles as the fallback (CR-18)
* Vitest
* Playwright

### AI Stack
* Google Gemini API (Flash models), main LLM
* Groq API, fallback LLM
* LiteLLM, provider-independent client
* Pydantic, validation of LLM outputs
* pytest, tests with mocked LLM responses
* OpenStreetMap Overpass API, Wikidata and Google Places API, place data
* pandas, data cleaning

## 5. Project Milestones
| Deliverable                       | Deadline          |
|---                                |---                |
| Project Charter                   | 11.10.2026 23:59  |
| Project Plan                      | 19.10.2026 23:59  |
| Requirement Specification Report  | 02.11.2026 23:59  |
| Requirement Analysis Report       | 23.11.2026 23:59  |
| Software Design Report            | 07.12.2026 23:59  |
| Software Test Report              | 21.12.2026 23:59  |
| Codebase                          | 25.12.2026 23:59  |
| Demo                              | 26.12.2026 23:59  |
| Presentation                      | 28.12.2026 23:59  |
