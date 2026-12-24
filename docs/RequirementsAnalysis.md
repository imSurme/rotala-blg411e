# Software Engineering — Requirements Analysis

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Requirements Analysis |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan (150220115), İbrahim Mert Sürme (150220052), Celil Aslan (150210703), Mustafa Çağşak (150220060), Hikmet Gültekin (150220321) |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-11-29 |
| **Document version** | 1.17 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-11-20 | Celil Aslan | All | Added | Document skeleton |
| 0.2 | 2026-11-21 | Deniz İnan Doğan | §2–§3, §5.3 | Added | Place data, candidate selection, museum card |
| 0.3 | 2026-11-25 | Celil Aslan | §5.3 | Added | DFD Levels 0 and 1 |
| 0.4 | 2026-11-25 | Celil Aslan | §5.1–§5.2 | Added | ER model, data exchanges |
| 0.5 | 2026-11-25 | Celil Aslan | §2–§3, §5.3 | Added | Accounts, trips, edits, routes, admin; CR-01 |
| 0.6 | 2026-11-26 | Hikmet Gültekin | §1–§4 | Added | Introduction, users, use cases, UI model |
| 0.7 | 2026-11-26 | Mustafa Çağşak | §2–§3, §5.3 | Added | NFRs, validation, repair; Q-53, Q-59 |
| 0.8 | 2026-11-26 | İbrahim&nbsp;Mert&nbsp;Sürme | §2–§3, §5.3 | Added | LLM planning, text edits; Q-60–Q-64 |
| 0.9 | 2026-11-26 | Group enAI | §2–§3 | Removed | Optional T-12–T-14 (PO decision) |
| 1.0 | 2026-11-28 | Group enAI | All | Updated | Assembled, cut under 7,500 words; Q-66 |
| 1.0 | 2026-11-29 | Group enAI | All | Updated | Reviews: Spec v1.1 (Q-52), figures; first release |
| 1.1 | 2026-12-12 | Celil Aslan | §1–§3 | Updated | Spec v1.4: CR-02, CR-04 (hours and fees) |
| 1.1 | 2026-12-12 | Celil Aslan | §2–§4 | Updated | CR-03: travelers can delete drafts |
| 1.1 | 2026-12-12 | Celil Aslan | §5.1 | Updated | Schema v1.6: daily usage columns |
| 1.1 | 2026-12-12 | Celil Aslan | §2–§5 | Updated | Use case steps and page layout |
| 1.1 | 2026-12-13 | Celil Aslan | §3.4 | Updated | UC-10: unpublished non-museum fees |
| 1.2 | 2026-12-13 | Celil Aslan | All | Updated | Full revision history (TA review); punctuation |
| 1.3 | 2026-12-15 | İbrahim&nbsp;Mert&nbsp;Sürme | §2 | Updated | CR-13: small paid LLM tier (NFR-26, C-03) |
| 1.4 | 2026-12-18 | İbrahim&nbsp;Mert&nbsp;Sürme | §2 | Updated | CR-05: English or Turkish (NFR-31, FR-24, FR-49); CR-14 in FR-04 |
| 1.5 | 2026-12-18 | İbrahim&nbsp;Mert&nbsp;Sürme | §2 | Updated | CR-15: 15 s per route LLM call (BR-12) |
| 1.6 | 2026-12-18 | İbrahim&nbsp;Mert&nbsp;Sürme | §2–§3, §5.2 | Updated | CR-11: transit suggestions (FR-69, EI-09) |
| 1.7 | 2026-12-20 | İbrahim&nbsp;Mert&nbsp;Sürme | §2, §5.1–§5.2 | Updated | CR-16 (#229): smart assistant (FR-45, FR-29, BR-12, NFR-15), hybrid transit (FR-69), Open-Meteo (EI-10), `accommodation` stops |
| 1.8 | 2026-12-23 | Celil Aslan | §2–§5 | Updated | CR-18 (#271): OpenFreeMap map, OSM tiles as fallback (EI-07, UT-09, FR-57) |
| 1.9 | 2026-12-23 | İbrahim&nbsp;Mert&nbsp;Sürme | §2–§3 | Updated | CR-07 (#231): museum cards (FR-70); CR-08 (#166): extra minutes per car ride (BR-11) |
| 1.10 | 2026-12-24 | Hikmet Gültekin | §2–§4 | Updated | CR-19 (#274): account page (FR-71–FR-75, US-28, UC-02 A4, UI-08) |
| 1.11 | 2026-12-24 | Hikmet Gültekin | §2–§4 | Updated | CR-19 (#274): password change, preferences, favorites, chosen places (FR-76–FR-79, US-29) |
| 1.12 | 2026-12-24 | Celil Aslan | §2–§5 | Updated | CR-20 (#293): walks and drives follow the streets on the map (FR-80, EI-03, UT-06, UC-04) |
| 1.13 | 2026-12-24 | Celil Aslan | §2, §5 | Updated | CR-22 (#229): MET Norway as the second weather source (EI-10) |
| 1.14 | 2026-12-24 | Hikmet Gültekin | §2–§4 | Updated | CR-21 (#299): visits marked as visited (FR-81, US-30, UC-04 A5) |
| 1.15 | 2026-12-24 | Celil Aslan | §2 | Updated | CR-24: places found by district or neighborhood (FR-52, FR-79) |
| 1.16 | 2026-12-24 | Celil Aslan | §2 | Updated | CR-25: visits of two days exchanged for a late meal (FR-39) |
| 1.17 | 2026-12-24 | İbrahim&nbsp;Mert&nbsp;Sürme | §2–§3, §5.1 | Updated | CR-26: explanations translated into the page's language (FR-24, FR-29, UC-04 A6) |

---

## 1. Introduction

Rotala plans day-by-day Istanbul trips: an LLM only chooses, orders and explains candidates from **Rotala's own database**, and deterministic validation checks and repairs routes against hours, fees, travel times and daily load. Travelers edit routes by text or manually, view maps and save trips.

This document condenses RequirementsSpec v1.4 (§2 requirements and business rules; §3 users, scenarios, stories and use cases) and adds eight UI screens (§4) and the ER data model, data exchanges and Level 0–2 DFDs (§5). **Shall**, **should** and **may** mark *Must*, *Should* and *Could*; `@SC-xx` names Gherkin scenarios in `tests/acceptance/features/`.

<div style="break-before: page"></div>

## 2. System Requirements

### 2.1 Functional Requirements

| Requirement ID | Task(s) | Deliverable(s) | Functional requirement (natural language) | Priority | Verification |
|---|---|---|---|---|---|
| FR-01 | T-01 | D-01 | Rotala **shall** store each place's names, main and extra categories, coordinates, visit duration, hours (seasons, last entry), fees, status and source. | Must | `@SC-06` |
| FR-02 | T-01 | D-01 | Rotala **shall** hold at least 300 active Istanbul places across eight categories (museum, palace, historic, worship, viewpoint, park, market, attraction). | Must | `@SC-06` |
| FR-03 | T-01 | D-01 | Top-100 places (by sitelinks and OSM completeness) **shall** have officially checked hours and fees with URL and date where published, else `osm`, `default`, `synthetic` (museum fees, FR-05) or `unknown`. | Must | `@SC-06` |
| FR-04 | T-01 | D-01 | Without place-specific hours or fees, Rotala **shall** apply its category `default`, or mark `unknown` (never closed or free, except ticketless free places, CR-14). | Must | Integration test |
| FR-05 | T-01 | D-01 | Active `museum` places (main or extra category) **shall** have foreign and citizen fees, sourced or `synthetic` without a URL. | Must | `@SC-06` |
| FR-06 | T-01 | D-01 | Re-runs **shall not** duplicate places; runs **shall** deactivate missing places unless their category failed, used cache or had rejected records (reported), keeping and counting admin-deactivated places (FR-65). | Must | `@SC-06`, `@SC-07` |
| FR-07 | T-01 | D-01 | Rotala **should** check selected places against Google Places for differing hours or closures without storing Google data (NFR-30). | Should | `@SC-06` |
| FR-08 | T-02 | D-02, D-05 | Rotala **shall** register a guest by e-mail and password and log them in. | Must | `@SC-01` |
| FR-09 | T-02 | D-02 | Registration **shall** assign only `traveler` and reject requests with role or extra fields. | Must | `@SC-01` |
| FR-10 | T-02 | D-02, D-05 | Registration **shall** reject invalid or taken (case-insensitive) e-mails or passwords breaking NFR-08 or NFR-09, naming the field. | Must | `@SC-01` |
| FR-11 | T-02 | D-02, D-05 | Valid login (e-mail, password) **shall** issue a 60-minute access token. | Must | `@SC-04` |
| FR-12 | T-02 | D-02 | Failed login **shall** return one generic message for unknown e-mail or wrong password. | Must | `@SC-04` |
| FR-13 | T-02 | D-05 | Logout **shall** clear the browser token; copied tokens stay valid until expiry (FR-11) or a password change (FR-76). | Must | `@SC-04` |
| FR-14 | T-02 | D-02 | Route operations without a valid token **shall** return HTTP 401. | Must | `@SC-04` |
| FR-15 | T-02 | D-02 | Travelers **shall** access only own routes; other users' routes **shall** return the same HTTP 404 as missing ones. | Must | `@SC-04` |
| FR-16 | T-02 | D-02 | Admin operations (FR-65, FR-66) **shall** require role `admin`; other logged-in users **shall** get HTTP 403. | Must | `@SC-07` |
| FR-17 | T-02 | D-02, D-05 | Rotala **should** let travelers delete their account (password-confirmed); this **shall** remove its routes and reject its tokens. | Should | `@SC-04` |
| FR-18 | T-03 | D-02, D-05 | Istanbul trip requests **shall** accept: start date, 1–7 days, TL budget, level (economy, mid-range, high), pace (relaxed, normal, intensive), visitor (Turkish citizen, or foreign by default), interests and optional accommodation (map point, optional name); the form **shall** state budget scope (BR-05). | Must | `@SC-01` |
| FR-19 | T-03 | D-02, D-05 | Rotala **shall** reject invalid trip requests, naming each field: past date (Istanbul time), days outside 1–7, non-positive budget, no interest, unknown option, or accommodation outside Istanbul. | Must | `@SC-05` |
| FR-20 | T-03 | D-05 | Rejected trip forms **should** retain all entered values so only invalid fields need fixing. | Should | `@SC-05` |
| FR-21 | T-03, T-04 | D-05 | During generation, Rotala **should** show progress and block duplicate submissions. | Should | Delayed-mock E2E |
| FR-22 | T-04 | D-01, D-03 | Candidates **shall** be 30–60 active interest-matched places (by popularity and proximity; all if fewer qualify), excluding Adalar on mainland stays unless required (FR-23); fewer qualifying places than days gives no route and suggests more interests or fewer days. | Must | `@SC-01` |
| FR-23 | T-04, T-06, T-07 | D-03 | Candidates **shall** include all active required places (even outside interests or beyond 60), exclude removed ones and omit inactive ones (FR-41). | Must | `@SC-01`, `@SC-02` |
| FR-24 | T-04 | D-03 | LLM **shall** only choose and order candidates into trip days (1–13 visits a day, BR-04), explaining each in at most 200 characters, in the traveler's language; explanations missing in the page's language are translated once and stored (CR-26). | Must | `@SC-01` |
| FR-25 | T-04 | D-03 | LLM answers **shall** match route format using distinct candidates only (1–13 visits a day); else re-asked at most twice (BR-12). | Must | `@SC-01`, `@SC-08` |
| FR-26 | T-04 | D-03 | On provider error, timeout or rate limit, fallback **shall** run; without usable output, Rotala orders candidates unexplained and says so. | Must | `@SC-08` |
| FR-27 | T-04, T-09 | D-02 | Generated routes **shall** be stored immediately as drafts and shown. | Must | `@SC-01` |
| FR-28 | T-04, T-11 | D-03 | LLM calls **shall** log purpose, provider, model, tokens, duration and outcome, never prompt or answer. | Must | Unit test |
| FR-29 | T-04 | D-02 | Travelers **should** get at most 5 generations and 50 text edits/assistant messages (and 30 translations, CR-26) per Istanbul day (configurable, BR-11, CR-16) and be told when the limit resets. | Should | `@SC-05` |
| FR-30 | T-05 | D-04 | Days **shall** start at day window (BR-11) from accommodation if given; visits follow legs, may wait and last their visit time. | Must | Unit test |
| FR-31 | T-05 | D-04 | Walk/drive times **shall** come from routing service, cached per pair, direction and mode; estimates re-fetched, accommodation legs uncached. | Must | Integration test |
| FR-32 | T-05 | D-04 | On routing failure or unroutable pair, Rotala **shall** use marked straight-line estimates (BR-11). | Must | `@SC-01` |
| FR-33 | T-05 | D-04 | Legs **shall** walk when at most 20 min (or traveler's lower limit, FR-45), else drive; legs cost 0 (BR-05). | Must | Unit test |
| FR-34 | T-05 | D-04 | Visits **shall** be open, closed or unknown (BR-02): open fits one date-valid interval, arriving by last entry; unknown never means closed. | Must | `@SC-01` |
| FR-35 | T-05 | D-04 | Total cost **shall** sum visitor fees (BR-01), meals and transport (BR-11) vs. budget; unknown fees give a lower bound and, if known costs fit, an incomplete-check warning (BR-05). | Must | `@SC-01`, `@SC-05` |
| FR-36 | T-05 | D-04 | Days **shall** check pace load (visit and travel minutes, BR-11) and day window; meals and waiting excluded. | Must | `@SC-01` |
| FR-37 | T-05 | D-04 | Days **shall** place lunch and dinner in windows at level estimate (BR-11); revalidation replaces them and warns on late meals. | Must | `@SC-01` |
| FR-38 | T-05 | D-04 | For generated or text-edited routes, Rotala **shall** reorder daily visits to cut travel without increasing it or closing visits. | Must | `@SC-01` |
| FR-39 | T-05 | D-04 | Failed FR-34–FR-36 checks on generated or text-edited routes **shall** try repair: reordering visits, exchanging visits of two days for a late meal, replacing or removing non-required ones, or at most two LLM fixes (BR-12). | Must | `@SC-01`, `@SC-05` |
| FR-40 | T-05 | D-04 | Unrepairable violations **shall** keep best route (most required, then fewest violations, then shortest travel), warned at stop, day or route. | Must | `@SC-05` |
| FR-41 | T-05 | D-04 | Unschedulable required places (closed all days or inactive) **shall** stay required, off timeline, warned by name with reason. | Must | `@SC-01` |
| FR-42 | T-05 | D-04 | Warnings **shall** flag uncertain hours or fees (Q-53), prayer times, estimates, closures, overruns, late meals, unavailable places and missing explanations. | Must | `@SC-01` |
| FR-43 | T-05, T-06, T-07 | D-02, D-04 | After edits, timeline, totals and warnings **shall** recompute before display; staying visits keep planned cost (BR-01). | Must | `@SC-03` |
| FR-44 | T-06 | D-05 | Rotala **shall** let travelers type edit requests for open routes (draft or saved). | Must | `@SC-02` |
| FR-45 | T-06 | D-03 | Edit requests **shall** parse into 18 structured actions (budget, category weight, walk limit, 1–7 days, add/remove/move/replace places, swap days, pace, budget level, accommodation stops, day hours, visit duration, visitor type, start date, transport/transit modes, meal times), grounded Q&A or conflict confirmation (BR-13, CR-16). | Must | `@SC-02` |
| FR-46 | T-06 | D-03 | Unclear, unsupported or unknown-place requests **shall** keep route unchanged and return a question or supported changes. | Must | `@SC-02` |
| FR-47 | T-06 | D-02, D-03, D-04 | Parsed changes **shall** apply and persist across regenerations; affected days replan or adjust, then validate and repair (FR-38–FR-43). | Must | `@SC-02` |
| FR-48 | T-06 | D-05 | After text edits, Rotala **should** summarize changes (e.g. "Budget set to 3,000 TL; Galata Tower removed"). | Should | `@SC-02` |
| FR-49 | T-06 | D-03 | Text edit requests **should** work in Turkish and English; questions follow the traveler's language. | Should | `@SC-02` |
| FR-50 | T-07 | D-02, D-05 | Rotala **shall** let travelers remove any visit except a day's last remaining visit. | Must | `@SC-03` |
| FR-51 | T-07 | D-02, D-05 | Rotala **shall** let travelers move visits up or down one position within a day (meals re-placed, FR-37). | Must | `@SC-03` |
| FR-52 | T-07 | D-02, D-05 | Rotala **shall** let travelers add active places not in the route via name (case- and Turkish-insensitive), district or neighborhood, or category search. | Must | `@SC-03` |
| FR-53 | T-07 | D-02, D-04 | Manual edits **shall** keep chosen visits and order, warning only; regenerations **shall** keep additions and exclude removals. | Must | `@SC-03` |
| FR-54 | T-08 | D-05 | Days **shall** list stops (name, category, times, leg time and mode, cost, explanation, warnings) and day and route totals (cost, transport, travel, remaining budget). | Must | E2E; component |
| FR-55 | T-08 | D-05 | Selecting a visit **shall** show address, website, date hours and status, planned cost and current visitor-type fee with source or `synthetic`. | Must | Component; E2E |
| FR-56 | T-08 | D-05 | Daily visits **shall** appear numbered and connected on a map with accommodation marker; meals have no marker. | Must | `@SC-01` |
| FR-57 | T-08 | D-05 | Maps and OSM-data pages **shall** show "© OpenStreetMap contributors" linked to copyright page; the default map also "© OpenMapTiles". | Must | `@SC-01` |
| FR-80 | T-08, T-05 | D-05 | Walks and drives **may** follow the streets on the map (EI-03), without delaying the route or changing it; without a way the straight line stays, called approximate. | Could | Integration; component |
| FR-81 | T-08 | D-02, D-05 | Travelers **may** mark a visit as visited by hand; the mark is kept with the route and never changes the plan. | Could | `@SC-04`; component |
| FR-58 | T-08 | D-05 | Rotala **shall** show every warning as plain-language text beside its stop, day or route, never codes. | Must | `@SC-01` |
| FR-59 | T-09 | D-02, D-05 | Rotala **shall** let travelers save drafts with 1–200-character titles; saved routes **shall** persist until deleted, auto-saving edits. | Must | `@SC-04` |
| FR-60 | T-09 | D-02, D-05 | Saved routes **shall** list newest-changed first (title, start date, days, last-change date), drafts separately with expiry; routes open as stored, inactive places flagged. | Must | `@SC-04`, `@SC-07` |
| FR-61 | T-09 | D-02, D-05 | Rotala **should** let travelers rename saved routes. | Should | Integration; E2E |
| FR-62 | T-09 | D-02, D-05 | Rotala **should** let travelers delete saved routes or drafts after confirmation. | Should | `@SC-04` |
| FR-63 | T-06, T-07, T-09 | D-02 | Stale-version edits **shall** return HTTP 409 without modifying data. | Must | `@SC-04` |
| FR-64 | T-09 | D-02 | Generations **shall** delete drafts unchanged for 7 days (except active edits, BR-07); saved routes **shall never** auto-delete. | Must | `@SC-04` |
| FR-71 | T-02 | D-05 | The account page **may** show the next saved trip with the days left and the route, draft and trip-day counts. | Could | Frontend tests |
| FR-72 | T-02 | D-05 | The account page **may** map each place of the saved routes once, with a list; drafts **shall not** count. | Could | `@SC-04` |
| FR-73 | T-02 | D-05 | The account page **may** show today's remaining generations and messages (FR-29). | Could | `@SC-04` |
| FR-74 | T-02 | D-05 | Travelers **may** list, change and delete their own reviews on the account page. | Could | `@SC-04` |
| FR-75 | T-02 | D-05 | Travelers **may** see what is stored and download their data as JSON, **never** with the password hash or others' data. | Could | `@SC-04` |
| FR-76 | T-02 | D-02, D-05 | Users **may** change their password with the current one; earlier tokens **shall** be rejected, this browser stays logged in. | Could | `@SC-04` |
| FR-77 | T-02, T-03 | D-02, D-05 | Rotala **may** store usual pace, level, transport and interests; new forms start with them, **never** replacing a choice made there. | Could | `@SC-04` |
| FR-78 | T-02, T-08 | D-02, D-05 | Travelers **may** mark active places as favorites and put them into a new trip. | Could | `@SC-04` |
| FR-79 | T-03, T-04 | D-02, D-05 | The trip form **may** take up to 10 places found by name or area, or from favorites; they become required places (FR-23, FR-41). | Could | `@SC-01` |
| FR-65 | T-02, T-01 | D-02 | Rotala **should** let admins deactivate or reactivate places and list admin-deactivated ones (API-only); deactivated places **shall** stay out of candidates and search and stay inactive after data loads. | Should | `@SC-07` |
| FR-66 | T-02, T-11 | D-02 | Admins **may** view daily LLM counts and token totals by provider and outcome. | Could | Integration test |

**Business rules.**

- **BR-01 Fee lookup.** Uses visitor-type fee, else standard, else category default unless status `unknown` (Q-59); otherwise unknown, never free. EUR converts at one rate, rounded to 0.01 TL; edits keep planned costs.
- **BR-02 Opening hours.** Only date-valid intervals count (none: unknown; none that weekday: closed); visits fit one interval, arriving by last entry; past-midnight belongs to start day.
- **BR-03 Defaults.** Category defaults are never more optimistic than real places; default or unknown hours and fees warn (FR-42, Q-53).
- **BR-04 Route shape.** 1–7 days; 1–13 visits and 2 meals a day; each place once; meals have no location (next leg starts from prior visit).
- **BR-05 Budget scope.** Covers one traveler's fees, meals and transport, not accommodation or shopping; unknown fees make total a lower bound (FR-35).
- **BR-06 Persistent edits.** Budget, category weights, walk limit, days, and required (added) and removed places are stored with the route for regenerations; latest edit wins.
- **BR-07 Drafts.** Unsaved routes are drafts; drafts unchanged for 7 days are deleted at any traveler's next generation.
- **BR-08 Roles.** Registration creates `traveler` only; only the CLI setup command adds admins (e-mail and password from environment variables) or removes them.
- **BR-09 Text.** Max lengths: 200 characters (names, titles, labels, LLM explanations), 1,000 (descriptions, stored explanations), 254 (e-mail); required names, titles and explanations are non-empty; empty optional text becomes null.
- **BR-10 Versions.** Each route change increments `version`; change requests carry base `version` (FR-63).
- **BR-11 Day settings.** Configurable: day window, daily load per pace, meal and transport estimates per budget level, walking limit, extra minutes per car ride (CR-08) and the daily quotas (FR-29); values in `RequirementsSpec.md` BR-11.
- **BR-12 LLM budget.** At most 3 attempts per generation or edit, each trying main, fallback and last-resort models (free-tier default for both route and edit: Gemini 3.5 Flash Lite, Groq `openai/gpt-oss-120b`, Gemini 3.8 Flash; staging/demo sets `LLM_ROUTE_MODELS` and `LLM_EDIT_MODELS` with 3.8 Flash first, CR-13, CR-16). 15 s per route call, 10 s per parsing call (CR-15); at most 2 repair calls (FR-39); after 25 s Rotala orders itself, and edit parsing stops at 15 s (Q-63); all calls logged (FR-28).
- **BR-13 Edit cases.** Changes apply atomically (NFR-05). Contradictions, ambiguity, missing values (Q-60), a day the trip lacks and all interests set to none get a question; unknown places and day counts outside 1–7 change nothing (Q-61). Walking limits above 20 min, adding a place already in the route or removing one not in it are skipped and reported. "Less" moves a preferred category to the default, otherwise asks (Q-64); fewer days drop trailing days, rescheduling their required places where possible; answers return with their question and original request (Q-62).

<div style="break-before: page"></div>

### 2.2 Non-functional Requirements

| Requirement ID | Quality | Non-functional requirement | Scope | Verification |
|---|---|---|---|---|
| NFR-01 | Performance | 3-day generation **shall** take at most 30 s (18/20 samples). | FR-22–FR-43 | Load test |
| NFR-02 | Performance | Text edit **should** take at most 30 s (18/20 samples). | FR-44–FR-49 | Load test |
| NFR-03 | Performance | Other API requests **shall** take at most 2 s (p95), manual edits on their own too. | API | Load test |
| NFR-04 | Reliability | External failures **shall** degrade with notice, never crash. | FR-26, FR-32 | Fault injection |
| NFR-05 | Reliability | Route updates **shall** be atomic. | FR-27, FR-47, FR-50–FR-53, FR-59, FR-61–FR-63 | Integration test |
| NFR-06 | Availability | One release **shall** run cloud and local with health checks. | System | Rehearsal |
| NFR-07 | Security | Passwords **shall** be stored as Argon2id hashes only, never logged or returned. | FR-08, FR-11, FR-17 | Unit test |
| NFR-08 | Security | Passwords **shall** be 8–128 characters, no composition rules. | FR-08, FR-10, FR-76 | API test |
| NFR-09 | Security | Top 3,000 common passwords **shall** be rejected (case-insensitive). | FR-08, FR-10 | API test |
| NFR-10 | Security | JWT **shall** use env secret, HTTPS and frontend-only CORS. | FR-11, FR-14 | Tests |
| NFR-11 | Security | 10 combined wrong passwords at login, deletion or password change per account–IP pair in 15 min **should** block these actions on that pair for 15 min. | FR-11, FR-17, FR-76 | API test |
| NFR-12 | Security | Inputs **shall** be validated (BR-09), unknown fields rejected, external text escaped. | System | API, E2E |
| NFR-13 | Security | Secrets **shall never** be committed; CI scans each PR. | Repo | gitleaks |
| NFR-14 | Security | Traveler and place text **shall** pass to LLMs as data only. | FR-24–FR-26, FR-45–FR-47 | Injection tests |
| NFR-15 | Privacy | E-mail, identity and accommodation **shall never** reach LLMs or logs (passwords and tokens never logged); edit texts mask e-mails and phones; chat history stays browser-only and weather uses fixed Istanbul coordinates (CR-16). | System | Tests, logs |
| NFR-16 | Privacy | Registration **should** show KVKK Art. 10 notice. | FR-08 | E2E |
| NFR-17 | Usability | 5 non-team users **shall** finish main flow unaided. | UT-02 | User test |
| NFR-18 | Usability | Messages **shall** be plain language, no codes or traces. | UI | Checklist |
| NFR-19 | Usability | Screens **shall** avoid horizontal scroll (360–1920 px). | UI | Playwright |
| NFR-20 | Accessibility | UI **should** meet WCAG 2.2 AA 1.4.3, 2.5.8, 2.1.1. | UI | axe |
| NFR-21 | Compatibility | UI **shall** work in current desktop and mobile browsers. | UI | Playwright |
| NFR-22 | Maintainability | Backend coverage **shall** stay at least 80%; merges need green CI. | Backend | CI gate |
| NFR-23 | Maintainability | Every endpoint **shall** appear in OpenAPI. | API | Contract |
| NFR-24 | Maintainability | Code **shall** cite requirement IDs; requirement changes via CR only. | Code, tests | Review |
| NFR-25 | Portability | System **shall** run via Docker Compose and Render with Neon. | System | Deploy |
| NFR-26 | Cost | Services **shall** stay on free tiers, except a small, capped paid LLM tier for staging and the demo (CR-13); LLM usage tracked. | System | Sprint review |
| NFR-27 | Data | Places, hours and fees **shall** come from database, never LLM. | FR-24–FR-43 | Tests |
| NFR-28 | Accuracy | Amounts **shall** be exact decimal TL; times Istanbul time. | FR-30, FR-34, FR-35, FR-54 | Unit tests |
| NFR-29 | Legal | Map **shall** credit OSM and follow tile policy. | FR-56, FR-57 | E2E |
| NFR-30 | Legal | Google Places data **shall not** be stored, mapped or shown to travelers. | FR-07 | Test |
| NFR-31 | Localization | UI **shall** use English or Turkish (traveler's choice), TL and 24-hour times. | UI | E2E |
| NFR-32 | Operability | Backend **should** log requests without personal data. | Backend | Log check |

**Notes.** NFR-01–NFR-03 measured post-warm-up (EI-08). *Interfaces:* **EI-01–EI-07**: §3.1 UT-05–UT-09; **EI-08**: Render and Neon; **EI-09**: Google Routes (CR-11, CR-16); **EI-10**: Open-Meteo, then MET Norway: keyless Istanbul forecast (CR-16, CR-22). *Constraints:* **C-01** Charter stack; **C-02** LLM only selects, orders, explains and parses; **C-03** free tiers, except the staging and demo LLM; **C-04** Istanbul web app; **C-05** PR reviews, `v1.0.0` 25 Dec; **C-06** ODbL, CC0, no stored Google content. *Assumptions:* **A-01** online browser; **A-02** single traveler per route; **A-03** free tiers hold; **A-04** top-100 rechecked pre-demo; **A-05** closures deactivated; **A-06** manual EUR rate; **A-07** KVKK-minded prototype.

---

## 3. Use Cases

### 3.1 User Types

| ID | Actor | Role / description | Typical actions | FRs |
|---|---|---|---|---|
| UT-01 | Guest | Unauthenticated visitor | Register, log in | FR-08–FR-12 |
| UT-02 | Traveler | Logged-in user (P-01, P-02) | Plan, view, edit and save routes; use account page; delete account | FR-13–FR-15, FR-17–FR-64, FR-71–FR-81 |
| UT-03 | Administrator | Team `admin` (P-03), also traveler | Deactivate places via API; LLM usage (Could) | FR-11–FR-13, FR-16, FR-65, FR-66 |
| UT-04 | Data maintainer | Team member running pipeline (P-03) | Load and verify places; Google Places check | FR-01–FR-07 |
| UT-05 | LLM provider | External: Gemini, Groq fallback (EI-01, EI-02) | Select, order and explain; parse edits; repair | FR-24–FR-26, FR-28, FR-39, FR-45, FR-46, FR-49 |
| UT-06 | Routing service | External: OpenRouteService (ORS, EI-03) | Walk/drive times, ways on the map | FR-31, FR-32, FR-80 |
| UT-07 | Place data sources | External: Overpass, Wikidata (EI-04, EI-05) | Raw place data | FR-01, FR-02, FR-06 |
| UT-08 | Google Places API | External (EI-06) | Live hours and status verification | FR-07 |
| UT-09 | Map tile server | External: OpenFreeMap; OpenStreetMap (OSM) tiles as fallback (EI-07) | Map data, images | FR-56, FR-57 |

**Access or role distinctions:** travelers see and change only their own routes (FR-15); setup-command administrators (BR-08) deactivate or reactivate places via the API (FR-16, FR-65); maintainers update places offline.

### 3.2 User Scenarios

#### Personas

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|
| P-01 | Elena Rostova, 28 | UT-01, UT-02 | Berlin architect; 3 days (26 Dec); foreign, mid-range, relaxed; Sultanahmet hotel | Museums, palaces, historic sites; reliable hours; walks; laptop then phone |
| P-02 | Caner Yılmaz, 22 | UT-01, UT-02 | Ankara student, citizen; weekend (19–20 Dec); economy, intensive | Phone only, Turkish edits; viewpoints, parks, bazaars; frequent edits |
| P-03 | Zeynep Arslan, 23 | UT-03, UT-04 | Team pipeline maintainer and administrator | Re-runnable scripts, reports, quick closures, data licenses |

#### Scenario Narratives

**SC-01: Elena plans three cultural days** (*P-01; FR-08–FR-11, FR-18, FR-22–FR-27, FR-30–FR-42, FR-54–FR-58*)

Elena registers and requests 3 relaxed mid-range days (15,000 TL, foreign visitor, Sultanahmet accommodation) for museums, palaces and historic sites. Rotala returns a 3-day draft with meals, verified hours, warnings for prayer times and defaults, and a numbered OSM map.

**SC-02: Caner trims his weekend in plain words** (*P-02; FR-23, FR-43–FR-49*)

Caner types "Lower budget to 2600 TL, remove Galata Tower" on his 3,400 TL draft; Rotala replans with free stops and summarizes both changes. "Make it cheaper" triggers a question; adding a day keeps the tower out.

**SC-03: Elena rearranges a day by hand** (*P-01; FR-43, FR-50–FR-53, FR-58*)

Elena moves Spice Bazaar above Archaeology Museums: Rotala keeps her order, recalculates arrivals and legs from her hotel, redraws the map and flags the museum's missed last entry. She adds Süleymaniye Camii via "suleymaniye" and removes a stop; later edits keep both changes.

**SC-04: Elena saves her plan and uses it during the trip** (*P-01; FR-11–FR-15, FR-17, FR-59–FR-64, FR-71–FR-78, FR-81*)

Elena saves "Cultural Istanbul"; after her session expires, she logs in on her phone and reopens it. A stale tab's edit is refused. Only she sees it, kept until she deletes it or her account.

**SC-05: Caner plans a tight weekend on his phone** (*P-02; FR-05, FR-18–FR-21, FR-29, FR-35, FR-39, FR-40*)

Caner's past-date and no-interest request flags both fields while keeping his inputs. With 3,000 TL (economy, citizen), Rotala uses citizen fees, schedules Grand Bazaar Saturday, swaps a paid tower for a free viewpoint, warns if budget falls below estimates and enforces the daily limit.

**SC-06: Zeynep refreshes and verifies the place data** (*P-03; FR-01–FR-07, FR-65*)

Zeynep refreshes places; markets time out, so no market deactivates. Complete runs deactivate vanished places, keep admin-deactivated ones inactive and repeat idempotently. She verifies published top-100 hours and fees, adds synthetic museum fees and checks Google without storing it.

**SC-07: Zeynep handles a temporary closure** (*P-03; FR-06, FR-16, FR-60, FR-65, FR-66*)

Admin Zeynep deactivates a museum under restoration via API: new routes and searches skip it, Elena's saved route flags it and later data loads keep it inactive. She views daily LLM usage; a traveler's deactivation attempt is refused.

**SC-08: The LLM is busy while Elena plans** (*P-01; FR-25, FR-26, FR-28*)

Primary LLM rate-limits Elena; Rotala falls back and returns her route seconds later. If both fail, Rotala orders candidates unexplained ("Explanations are not available for this route"), logs failures, and hides technical errors.

#### User Stories Linked to the Project Plan

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|
| US-01 | SC-06 | WBS-1.1 | As a data maintainer, I want eight categorized place sets with coverage reports, so routes use real places. | FR-01–FR-02 |
| US-02 | SC-06 | WBS-1.2 | As a data maintainer, I want idempotent loads keeping admin deactivations, so the database stays consistent. | FR-01, FR-04, FR-06 |
| US-03 | SC-01, SC-06 | WBS-1.3 | As a traveler, I want officially checked top-place hours and fees, so I trust my plan. | FR-03, FR-05 |
| US-04 | SC-06 | WBS-1.4 | As a data maintainer, I want a non-persistent Google Places check, so I spot hours drift. | FR-07 |
| – | – | WBS-2.1 | No user story: internal schema and migrations. | – |
| US-05 | SC-01, SC-04 | WBS-2.2 | As a traveler, I want an account, so only I access my routes. | FR-08–FR-12, FR-14–FR-15, FR-17 |
| US-06 | SC-07 | WBS-2.2 | As an administrator, I want place deactivation and daily LLM usage, so routes skip closures and quotas last. | FR-16, FR-65–FR-66 |
| US-07 | SC-01, SC-04 | WBS-2.3 | As a mobile guest, I want quick login and register pages returning me where I was, so I start fast. | FR-08, FR-10–FR-11, FR-13 |
| US-28 | SC-04 | WBS-2.3 | As a traveler, I want one page with my next trip, places, reviews, limits and data, so I can check, correct or download them. | FR-71–FR-76 |
| US-29 | SC-01, SC-04 | WBS-2.3, WBS-3.2 | As a traveler, I want my usual choices, favorites and must-see places kept, so the next plan fits me. | FR-77–FR-79 |
| US-08 | SC-05 | WBS-3.1 | As a traveler, I want each invalid trip field named, so I can fix it. | FR-18–FR-19 |
| US-09 | SC-01, SC-05 | WBS-3.2 | As a traveler, I want dates, budget, pace, visitor type, interests and hotel in one form, so planning is quick. | FR-18, FR-20–FR-21 |
| US-10 | SC-01, SC-02 | WBS-4.2 | As a traveler, I want active interest-matched places near my hotel, including required stops and excluding removed ones, so days stay compact. | FR-22–FR-23 |
| US-11 | SC-08 | WBS-4.3 | As a traveler, I want a route even when AI fails, so I am never blocked. | FR-24, FR-26, FR-28 |
| US-12 | SC-01, SC-05, SC-08 | WBS-4.4 | As a traveler, I want day-by-day plans of real places with short reasons, so nothing is invented. | FR-24–FR-25, FR-27, FR-29 |
| US-13 | SC-01 | WBS-5.1 | As a traveler, I want realistic walk/drive times (marked when estimated), so my day is achievable. | FR-31–FR-32 |
| US-14 | SC-01, SC-05 | WBS-5.2 | As a traveler, I want warnings for closures, unknown fees, overspending or overfull days, so I see uncertainty. | FR-30, FR-33–FR-37, FR-42 |
| US-15 | SC-01, SC-05 | WBS-5.3 | As a traveler, I want Rotala to reorder or replace stops automatically, so I get a feasible plan. | FR-38–FR-41 |
| US-16 | SC-02 | WBS-6.1 | As a traveler, I want to type changes and be asked when unclear, so I need not refill the form. | FR-45–FR-46, FR-49 |
| US-17 | SC-02 | WBS-6.2 | As a traveler, I want text edits applied and rechecked, keeping earlier changes, so the plan still works. | FR-23, FR-43, FR-47, FR-63 |
| US-18 | SC-02 | WBS-6.3 | As a mobile traveler, I want an inline edit box and change summaries, so editing feels conversational. | FR-44, FR-48 |
| US-19 | SC-03 | WBS-7.1 | As a traveler, I want manual edits kept as made and warned, so I control my day. | FR-43, FR-53, FR-63 |
| US-20 | SC-03 | WBS-7.2 | As a traveler, I want buttons to remove, reorder or add searched places, so I adjust days quickly. | FR-50–FR-52 |
| US-21 | SC-01, SC-03 | WBS-8.1 | As a traveler, I want daily times, costs, reasons and plain-language warnings listed, so I know what is next. | FR-54–FR-55, FR-58 |
| US-22 | SC-01 | WBS-8.2 | As a traveler, I want each day's stops numbered on a map with my hotel, so I picture the walk. | FR-56–FR-57, FR-80 |
| US-30 | SC-04 | WBS-8.1, WBS-8.2 | As a traveler, I want to mark the places I have been to, so I see what is left on every device. | FR-81 |
| US-23 | SC-04, SC-07 | WBS-9.1 | As a traveler, I want routes saved to my account, so I can reopen them on any device. | FR-59–FR-60, FR-63–FR-64 |
| US-24 | SC-04 | WBS-9.2 | As a traveler, I want one list to open, rename or delete trips, so plans stay organized. | FR-60–FR-62 |
| – | – | WBS-4.1,<br>WBS-10.1–WBS-10.5,<br>WBS-11.1–WBS-11.3 | No user story: route format, testing, CI/CD, deployment, release, project management and docs (optional WBS-12.1–WBS-14.1 omitted). | – |

<div style="break-before: page"></div>

### 3.3 Use Case Diagrams

UML notation: «actor» primary actors, «system» external systems, ovals use cases, lines associations, dotted arrows «include».

#### 3.3.1 Whole-System Use Case Diagram

![Whole system](images/uc/uc-whole-system.png)

UC-08 has no primary actor (included by UC-03, UC-05, UC-06); T-10 and T-11 have no use cases.

#### 3.3.2 Accounts (T-02; UC-01, UC-02, UC-11)

![Accounts](images/uc/uc-accounts.png)

Account deletion is in UC-02; UC-11 appears under admin access (FR-16) and in §3.3.6.

#### 3.3.3 Planning (T-03–T-05; UC-03, UC-08)

![Planning](images/uc/uc-planning.png)

UC-03 calls the LLM to order stops and includes UC-08 (ORS times, LLM repairs).

#### 3.3.4 Editing (T-06, T-07; UC-05, UC-06, UC-08)

![Editing](images/uc/uc-editing.png)

Both editing use cases include UC-08; manual edits only recalculate and warn (FR-53).

#### 3.3.5 Route View and Saved Routes (T-08, T-09; UC-04, UC-07)

![Route view and saved routes](images/uc/uc-route-view-saved.png)

Travelers view stops and maps (UC-04, UT-09) and manage trips (UC-07).

#### 3.3.6 Place Data and Administration (T-01, T-02; UC-09, UC-10, UC-11)

![Place data and administration](images/uc/uc-place-data-admin.png)

The pipeline (UC-09, UC-10) runs outside the app; admins deactivate closed places via API (UC-11).

<div style="break-before: page"></div>

### 3.4 Use Cases

Full flows are in `RequirementsSpec.md` §3.4. In "A1 (2→1)", A1 branches at step 2 and resumes at step 1; "→end" ends the use case.

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01–FR-07 | UC-09, UC-10 | SC-06 |
| T-02 | FR-08–FR-17, FR-65, FR-66, FR-71–FR-78 | UC-01, UC-02, UC-11 | SC-01, SC-04, SC-07 |
| T-03 | FR-18–FR-21 | UC-03 | SC-01, SC-05 |
| T-04 | FR-22–FR-29 | UC-03 | SC-01, SC-02, SC-05, SC-08 |
| T-05 | FR-30–FR-43 | UC-08 | SC-01, SC-03, SC-05 |
| T-06 | FR-44–FR-49 | UC-05 | SC-02 |
| T-07 | FR-50–FR-53 | UC-06 | SC-03 |
| T-08 | FR-54–FR-58, FR-80, FR-81 | UC-04 | SC-01, SC-03, SC-04 |
| T-09 | FR-59–FR-64 | UC-07 | SC-04, SC-07 |
| T-10, T-11 | Process tasks (NFR-01–NFR-26; FR-28, FR-66 support T-11) | – | – |
| T-12 | Optional (Could), outside baseline | – | – |
| T-13 | FR-69: transit suggestions, information only (CR-11) | – | SC-11 |
| T-14 | FR-70: museum card or single tickets, calculated without the LLM (CR-07) | – | SC-09 |

#### 3.4.2 UC-01: Register an account

- **Goal:** Create traveler account. **Actors:** UT-01. **Tasks:** T-02. **FRs:** FR-08–FR-10
- **Pre-condition:** Logged out.
- **Main:**
    1. Guest submits e-mail and password.
    2. System validates input (FR-10).
    3. System saves `traveler` account with password hash only, logs guest in and opens "New trip".
- **Alternative flows:**
    - **A1 (2→1 or UC-02):** Taken e-mail (login link) or invalid input (keeps e-mail) (FR-09, FR-10).
- **Exception flows:**
    - **E1 (3→end):** Service unavailable prompts retry.
- **Post-condition:** Logged-in traveler; errors create none.

<div style="break-before: page"></div>

#### 3.4.3 UC-02: Log in and log out

- **Goal:** Manage user sessions. **Actors:** UT-01, UT-02, UT-03. **Tasks:** T-02. **FRs:** FR-11–FR-14, FR-17, FR-71–FR-78
- **Pre-condition:** Active account.
- **Main:**
    1. Guest submits credentials.
    2. System verifies them, logs login time, issues 60-min token and opens target page or "My routes".
    3. User logs out.
    4. System clears browser token and opens login.
- **Alternative flows:**
    - **A1 (2→1 or end):** Wrong credentials return generic error (→1); repeated failures lock the account–IP pair (→end; NFR-11).
    - **A2 (after 2→1):** Expired token re-login returns to page.
    - **A3 (3→4):** Password-confirmed account deletion (FR-17, BR-08).
    - **A4 (3→3):** Account page: next trip, places, limits, own reviews, data download, password, preferences, favorites (FR-71–FR-78).
- **Exception flows:**
    - **E1 (2→end):** Service unavailable prompts retry.
- **Post-condition:** Own routes reachable; errors issue no token.

#### 3.4.4 UC-03: Plan a trip route

- **Goal:** Generate feasible explained route. **Actors:** UT-02; UT-05; UT-06 (via UC-08). **Tasks:** T-03, T-04; T-05 (via UC-08). **FRs:** FR-18–FR-29, FR-64, FR-77, FR-79; FR-30–FR-43 (via UC-08)
- **Pre-condition:** Logged in; active places exist.
- **Main:**
    1. Traveler submits "New trip".
    2. System validates input, shows progress, blocks duplicate submissions and picks candidates.
    3. System requests LLM ordering and explanations (no personal data) and checks format.
    4. System validates and repairs (UC-08), saves draft, purges drafts unchanged for 7 days and opens UC-04.
- **Alternative flows:**
    - **A1 (2→1 or 3):** Invalid input (values kept) or fewer matches than days (→1); otherwise under 30, all are used (→3) (FR-19, FR-20, FR-22).
    - **A2 (3→4):** LLM failure retries, falls back or orders unexplained (FR-25, FR-26).
    - **A3 (2→end):** Daily limit states reset time.
- **Exception flows:**
    - **E1 (2–4→end):** Plain error, no draft (NFR-05).
    - **E2 (1 or 2→1):** Expired token runs UC-02 A2, then resubmits.
- **Post-condition:** Candidate-only draft saved; LLM calls logged (FR-28).

<div style="break-before: page"></div>

#### 3.4.5 UC-04: View route and map

- **Goal:** Inspect daily stops, costs and map. **Actors:** UT-02; UT-09; UT-06 and UT-05 (optional, not drawn in §3.3). **Tasks:** T-08. **FRs:** FR-24, FR-54–FR-58, FR-60, FR-80, FR-81
- **Pre-condition:** Traveler opens own route.
- **Main:**
    1. System shows day 1 totals, budget and stops with text warnings.
    2. System maps numbered visits, accommodation and map credits.
    3. Traveler picks a day or stop.
    4. System shows that day or stop details.
- **Alternative flows:**
    - **A1 (1→2):** Inactive stop flagged.
    - **A2 (2→3):** Missing tiles keep list usable.
    - **A3 (1→2):** Phone stacks views (NFR-19).
    - **A5 (2→2):** Traveler marks a visit as visited, or takes it back (FR-81).
    - **A6 (2→2):** Explanations in the other language are translated once; without an answer they stay as written (FR-24).
- **Exception flows:**
    - **E1 (1→end):** Missing or unowned shows "Route not found".
    - **E2 (1→1):** Logged out opens UC-02.
- **Post-condition:** Viewed; no changes except the marks of A5 and translations of A6.

#### 3.4.6 UC-05: Edit route in natural language

- **Goal:** Edit route by sentence. **Actors:** UT-02; UT-05; UT-06 (via UC-08). **Tasks:** T-06. **FRs:** FR-23, FR-43–FR-49, FR-63
- **Pre-condition:** Open route.
- **Main:**
    1. Traveler types English or Turkish change.
    2. System masks e-mails and phone numbers and parses supported edits.
    3. System persists edits, replans and validates (UC-08).
    4. System saves new version and summarizes changes.
- **Alternative flows:**
    - **A1 (2→2 or end):** Unclear asks clarification (→2); unsupported lists edits or unknown place offers search (→end) (FR-46, BR-13).
    - **A2 (3→4):** Low budget warns.
- **Exception flows:**
    - **E1 (4→end):** Stale version prompts reload.
    - **E2 (2→end):** LLM outage suggests manual edit.
- **Post-condition:** New version stored; else unchanged.

<div style="break-before: page"></div>

#### 3.4.7 UC-06: Edit route manually

- **Goal:** Edit visits directly. **Actors:** UT-02; UT-06 (via UC-08). **Tasks:** T-07. **FRs:** FR-43, FR-50–FR-53, FR-63
- **Pre-condition:** Open route.
- **Main:**
    1. Traveler removes or reorders visits or adds a place found by name or category.
    2. System recalculates times, meals, totals and warnings keeping order (UC-08).
    3. System saves new version and shows updated day and map.
- **Alternative flows:**
    - **A1 (1→1 or end):** Moves past a day's ends are disabled; only-visit removal is disabled and refused (hint: text edit); empty search retries (→1) or cancels (→end).
    - **A2 (2→3):** Violations warn without reordering (FR-53).
- **Exception flows:**
    - **E1 (3→end):** Stale version prompts reload.
    - **E2 (2→3):** Routing down marks estimates (FR-32).
- **Post-condition:** Regenerations keep additions and exclude removals.

#### 3.4.8 UC-07: Save and manage routes

- **Goal:** Save, open, rename or delete routes. **Actors:** UT-02. **Tasks:** T-09. **FRs:** FR-15, FR-59–FR-64
- **Pre-condition:** Logged in.
- **Main:**
    1. Traveler saves draft with title.
    2. System validates 1–200 characters and saves.
    3. Traveler opens "My routes".
    4. System lists saved routes and drafts (FR-60); chosen route opens as stored (UC-04).
- **Alternative flows:**
    - **A1 (2→1):** Invalid title.
    - **A2 (4→end):** Empty list links to "New trip".
    - **A3 (4→4):** Rename, or confirmed delete (drafts too).
    - **A4 (1→3 or end):** Saved-route edits auto-save.
- **Exception flows:**
    - **E1 (2, A3→end):** Stale version prompts reload.
    - **E2 (4→end):** Another user's route shows "Route not found".
- **Post-condition:** Saved routes persist until deleted.

<div style="break-before: page"></div>

#### 3.4.9 UC-08: Validate and repair route

- **Goal:** Check and repair routes. **Actors:** Included by UC-03, UC-05, UC-06; UT-06, UT-05. **Tasks:** T-05. **FRs:** FR-30–FR-43
- **Pre-condition:** Ordered route and constraints.
- **Main:**
    1. System gets cached or ORS leg times and walk/drive mode (FR-31, FR-33).
    2. System places meals and builds timeline (FR-30, FR-37).
    3. System checks hours, cost, load and window (FR-34–FR-36).
    4. System reorders and repairs generated or text-edited routes within BR-12 time and records warnings (FR-38–FR-42).
- **Alternative flows:**
    - **A1 (1→2):** Routing down marks straight-line estimates (FR-32).
    - **A2 (4→end):** Manual edit or unrepairable keeps order or best route with warnings (FR-40, FR-41, FR-53).
- **Exception flows:**
    - **E1 (1 or 3→end):** Database error leaves route unchanged (NFR-05).
- **Post-condition:** Times, meals, totals and warnings agree.

#### 3.4.10 UC-09: Collect and load place data

- **Goal:** Refresh place database idempotently. **Actors:** UT-04; UT-07. **Tasks:** T-01. **FRs:** FR-01, FR-02, FR-04, FR-06, FR-65
- **Pre-condition:** Migrations applied; network and credentials ready.
- **Main:**
    1. Maintainer runs collect, clean and load.
    2. System fetches Overpass and Wikidata snapshots with completeness report.
    3. System filters to Istanbul, deduplicates Wikidata IDs and normalizes fields.
    4. System upserts places, applies defaults (FR-04), deactivates missing places in complete categories (FR-06), keeps admin deactivations (FR-65) and prints counts.
- **Alternative flows:**
    - **A1 (2→3, 4→4):** Cached fallback or rejected record skips deactivation for affected categories (FR-06).
    - **A2 (4→end):** Identical reload changes nothing.
- **Exception flows:**
    - **E1 (4→end):** Database error rolls back.
- **Post-condition:** At least 300 active places across eight categories; states kept.

<div style="break-before: page"></div>

#### 3.4.11 UC-10: Verify place hours and fees

- **Goal:** Verify top-100 data and flag drift. **Actors:** UT-04; UT-08. **Tasks:** T-01. **FRs:** FR-03, FR-05, FR-07
- **Pre-condition:** Places loaded (UC-09).
- **Main:**
    1. Maintainer enters officially published hours and fees with URLs and dates.
    2. System stores verified data and dual `foreign` and `citizen` museum fees (FR-03, FR-05).
    3. Maintainer runs Google Places check (FR-07).
    4. System lists differing hours or closures without storing Google data (NFR-30).
- **Alternative flows:**
    - **A1 (1→2):** Unpublished museum fee uses `synthetic` dual fees without URL (FR-05).
    - **A2 (3→end):** Quota hit lists unchecked places.
    - **A3 (1, 4→2 or UC-11):** Closure marked inactive in the manual file or sent to UC-11.
    - **A4 (1→2):** Unpublished hours and non-museum fees stay `osm`, `default` or `unknown`, without URL (FR-03).
- **Exception flows:**
    - **E1 (2→1):** Verified data without URL or date rejected.
- **Post-condition:** Top-100 verified where published; museums have dual fees; no Google data stored.

#### 3.4.12 UC-11: Administer places and LLM usage

- **Goal:** Deactivate closed places and inspect usage. **Actors:** UT-03. **Tasks:** T-02 (T-01, T-11). **FRs:** FR-16, FR-60, FR-65, FR-66
- **Pre-condition:** Logged in as `admin` (BR-08).
- **Main:**
    1. Admin finds a place by name via API docs and deactivates it.
    2. System excludes it from candidates and search; routes with it warn on open.
    3. Admin requests LLM usage.
    4. System returns daily counts and token totals by provider and outcome.
- **Alternative flows:**
    - **A1 (1→3 or end):** Reactivate from admin-deactivated list (Q-48).
    - **A2 (4→end):** Empty days return zeros.
- **Exception flows:**
    - **E1 (1, 3→end):** Logged-in non-admin gets HTTP 403.
- **Post-condition:** State as chosen; data loads keep deactivations; no personal data shown.

<div style="break-before: page"></div>

## 4. User Interface Model

Mobile-first responsive web app (admin operations are API-only, FR-65, FR-66). Eight mobile screens (US-07, US-18) plus desktop UI-03; UI-01, UI-02 and UI-08 are built screenshots, others are mock-ups.

| ID | Screen | Stories | WBS (D-05) | FRs and UCs |
|---|---|---|---|---|
| UI-01 | Log in and register | US-05, US-07 | WBS-2.3 | FR-08–FR-12; UC-01, UC-02 |
| UI-02 | Trip request form | US-08, US-09 | WBS-3.1, WBS-3.2, WBS-8.2 | FR-18–FR-21, FR-29; UC-03 |
| UI-03 | Route view (days and map) | US-11–US-15, US-21, US-22 | WBS-8.1, WBS-8.2 | FR-26, FR-31–FR-37, FR-54, FR-56–FR-58, FR-60, FR-80, FR-81; UC-04 |
| UI-04 | Stop details | US-21 | WBS-8.1 | FR-55, FR-57; UC-04 |
| UI-05 | Natural-language edit | US-16–US-18 | WBS-6.3 | FR-29, FR-44–FR-49, FR-63; UC-05 |
| UI-06 | Manual edit and place search | US-19, US-20 | WBS-7.2 | FR-50–FR-53, FR-57, FR-63; UC-06 |
| UI-07 | Save route and My routes | US-23, US-24 | WBS-9.1, WBS-9.2 | FR-59–FR-63; UC-07 |
| UI-08 | Account | US-05, US-28 | WBS-2.3 | FR-13, FR-17, FR-71–FR-78; UC-02 |

<div style="break-before: page"></div>

### 4.1 UI-01: Log in and register

![UI-01 Log in and register](images/ui/ui-01-login.png)

- **Purpose:** Centered card for guest (UT-01) login or registration.
- **Components:** "Log in" and "Register" tabs, e-mail, password; "Register" shows password rules and privacy notice.
- **Navigation:** Pick tab, enter credentials, submit → UI-02 (register) or target page or UI-07 (login).
- **States:** Single wrong-credential message (FR-12); per-field errors (FR-10); lockout wait (NFR-11).

### 4.2 UI-02: Trip request form

![UI-02 Trip request form; the map picker comes with WBS-8.2](images/ui/ui-02-trip-form.png)

- **Purpose:** Single form for travelers' trip entry; "Plan my trip" summary sits in a phone bottom bar or desktop side card.
- **Components:** Start date, day stepper (1–7), budget (BR-05), level, pace, visitor type, interests; accommodation picker in WBS-8.2.
- **Navigation:** From login or "Plan a trip", fill fields, tap "Plan my trip" → UI-03.
- **States:** Field errors keeping values (FR-19, FR-20); progress and single-submit guard (FR-21); daily limit (FR-29).

### 4.3 UI-03: Route view (days and map)

<img src="images/ui/ui-03-route.png" alt="UI-03 Route view on a phone" width="85%">

<img src="images/ui/ui-03-route-desktop.png" alt="UI-03 Route view on a desktop" width="85%">

- **Purpose:** Day list and map for travelers (stacked on phones, side-by-side on desktop).
- **Components:** Day tabs (switch day); cost, travel time, remaining budget; numbered map with accommodation and map credits; tappable stops and meals with times, legs ("estimated"), costs ("free" or "unknown"), reasons, warnings.
- **Navigation:** Switch day tabs; tap stop → UI-04; "Edit stops" → UI-06; "Edit by text" → UI-05; "Save" → UI-07.
- **States:** Repair summary; no explanations on LLM failure (FR-26); inactive stop (FR-60); map unavailable; "Route not found".

### 4.4 UI-04: Stop details

![UI-04 Stop details](images/ui/ui-04-stop-details.png)

- **Purpose:** Detail sheet over UI-03 for travelers' stop inspection.
- **Components:** Address, clickable venue website, date hours, status and source, planned cost, current fee (source or "synthetic"), OSM credit; "Close".
- **Navigation:** Tap stop in UI-03, inspect details or open website, tap "Close" → UI-03.
- **States:** Default or unknown hours show "Check the opening hours before you go"; differing planned and current fees show both.

### 4.5 UI-05: Natural-language edit

![UI-05 Natural-language edit](images/ui/ui-05-text-edit.png)

- **Purpose:** English and Turkish chat sheet over route for travelers with bottom input.
- **Components:** Requests and replies with change summary (FR-48), clarification buttons, privacy note (NFR-15), daily edits left.
- **Navigation:** "Edit by text" from UI-03, type request (or pick clarification) → updated UI-03.
- **States:** Clarification keeps route unchanged; unsupported lists supported edits (FR-46); daily limit (FR-29); reload prompt (FR-63).

### 4.6 UI-06: Manual edit and place search

![UI-06 Manual edit and place search](images/ui/ui-06-manual-edit.png)

- **Purpose:** Day's visit list plus "Add a place" sheet for travelers.
- **Components:** "Move up", "Move down", "Remove"; name or category search to add; OSM credit.
- **Navigation:** "Edit stops" from UI-03; reorder, remove or add place; tap "Done" → UI-03.
- **States:** Moves past the day's ends disabled, a day's only visit unremovable (FR-50); warnings keep order (FR-53); empty search; reload prompt (FR-63).

### 4.7 UI-07: Save route and My routes

![UI-07 Save route and My routes](images/ui/ui-07-my-routes.png)

- **Purpose:** "Save route" sheet and saved and drafts list for travelers.
- **Components:** Title input; per route: start date, days, updated time, "Open", "Rename" (saved), "Delete"; 7-day draft note.
- **Navigation:** "Save" from UI-03 or "My routes": save, rename, delete, or tap "Open" → UI-03.
- **States:** Delete confirmation; empty state links to trip form; stale-version reload (FR-63).

### 4.8 UI-08: Account

![UI-08 Account](images/ui/ui-08-account.png)

- **Purpose:** Account, trips and own data of the logged-in user (UT-02, UT-03).
- **Components:** Next trip and counts (FR-71), map of places (FR-72), today's limits (FR-73), own reviews (FR-74), stored data and download (FR-75), password change (FR-76), preferences (FR-77), favorites (FR-78), e-mail, "Log out", password-confirmed "Delete account" (FR-17). The figure shows the page before CR-19.
- **Navigation:** "Account" in header: "Plan a trip" returns, or log out or delete → UI-01.
- **States:** Wrong password deletes nothing; admin deletion gets API error (BR-08).

<div style="break-before: page"></div>

## 5. Flow Diagrams

### 5.1 General Data Model

![General data model in Bachman notation](images/er/data-model.png)

The diagram uses **Bachman notation**. Primary keys are `id`, except `categories` (`code`), the two link tables (both foreign keys) and `travel_times` (origin, destination, mode); `docs/design/DatabaseSchema.md` v1.8 is the data dictionary.

| Entity | Purpose | Significant attributes (FK: foreign key) |
|---|---|---|
| `categories` | Eight place types and defaults | `default_visit_minutes`, `default_fee_try`, `default_opening_hours` |
| `places` | Istanbul places | `category_code` (FK), `location` (PostGIS), `popularity_score`, `hours_status`, `fee_status`, `is_active`, `deactivated_by_admin_at` |
| `place_extra_categories` | Extra place categories | `place_id`, `category_code` (FK) |
| `place_opening_hours` | Weekly opening intervals | `place_id` (FK), `weekday`, `opens_minute`, `closes_minute`, `last_entry_minute`, `valid_from`, `valid_to` |
| `place_fees` | Visitor-type fees | `place_id` (FK), `visitor_type`, `amount`, `currency`, `is_synthetic`, `source_url` |
| `users` | Accounts | `email` (unique), `password_hash`, `role`, `usage_day`, `generations`, `text_edits`, `translations` (FR-29) |
| `routes` | Draft and saved routes | `user_id` (FK), `status`, `start_date`, `day_count`, `budget_try`, `constraints`, `warnings`, `version` |
| `route_interests` | Chosen route interests | `route_id`, `category_code` (FK) |
| `route_stops` | Daily visits, meals and accommodation stops (CR-16) | `route_id` (FK), `place_id` (FK), `day_number`, `position`, `kind`, `arrival_minute`, `cost_try` |
| `travel_times` | Cached routing times | `origin_place_id`, `destination_place_id` (FK), `mode`, `duration_seconds`, `source` |
| `llm_calls` | Per-request LLM log | `route_id` (FK), `purpose`, `provider`, `outcome`, token counts |

Each place has one main category (0..N places per category); extra categories and route interests (0..N; trip requests need at least one interest, FR-19) are M:N links. A place has 0..N intervals, fees and cached travel times (as origin or destination); missing hours or fees use main-category defaults or `unknown` (FR-04). Users own 0..N routes (1 owner, cascade-deleted, FR-17). Routes hold 0..N stops (0..1 place per stop, 0..N stops per place; meals none) and 0..N LLM calls (0..1 route; null after failure or deletion; no prompt or answer, FR-28). Database constraints limit `role` to `traveler` or `admin`, and enforce titled saved routes, deactivated places kept in existing routes and `deactivated_by_admin_at` on inactive places only (FR-65).

### 5.2 Important Data Considerations

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|
| Browser↔API | REST/JSON over HTTPS; OpenAPI/Pydantic; JWT bearer | Shared contract; stateless | 422 names invalid fields (FR-10, FR-19); 60-min JWT (FR-11); stale `version`: 409 (FR-63) |
| API↔LLM (EI-01, EI-02) | LiteLLM (Gemini, Groq fallback); Pydantic-validated JSON | Single client with fallback (FR-26) | Distinct candidate IDs only, 1–13 visits a day, at most 2 retries (FR-25); no account data or accommodation (NFR-15) |
| API↔ORS (EI-03) | Matrix API v2; cached in `travel_times` | 500 free req/day | Reused per pair, direction and mode (except accommodation legs); estimates retried (FR-31); failures give marked straight-line estimates (FR-32, NFR-04) |
| API↔ORS ways (EI-03) | Directions API v2; kept in memory up to a day | Same key; 2,000 free req/day | Shown day only; server stops at 30/min and 1,500/day; failures keep the straight line (FR-80) |
| Place data (EI-04, EI-05) | Overpass/Wikidata JSON, `verified_places.json`; idempotent loader | Repeatable loads from versioned files | Coverage report, Istanbul boundary, Wikidata IDs unique among active places, sourced verified data (FR-01, FR-03, FR-06) |
| Google Places (EI-06) | Live maintainer check (FR-07) | Project rule stricter than Google's terms | Never stored or shown to travelers (NFR-30) |
| Google Routes (EI-09) | Transit `computeRoutes`, field mask | Transit suggestions and Stage-2 hybrid transit durations (FR-69, CR-11, CR-16); TA allowed | One-day memory cache, never in the database; "via Google"; daily cap (NFR-26) |
| Open-Meteo, then MET Norway (EI-10) | Keyless REST/JSON forecast (CR-16, CR-22) | Weather-aware assistant edits (FR-45); free tier | Fixed central Istanbul coordinates only (NFR-15); memory cache; degrades gracefully if disabled/unreachable (NFR-04) |
| Map tiles (EI-07) | OpenFreeMap via MapLibre GL in Leaflet; OSM tiles as fallback | Open data | Attribution, no prefetch, configurable URL (FR-57, NFR-29) |
| Data types | PostGIS `geography(Point, 4326)`, JSON `lat`,`lon`; GeoJSON; decimal strings (`"12.50"`); `YYYY-MM-DD` | Exact end-to-end values | 2-decimal TL, Istanbul time (NFR-28) |

Validation runs at entry: requests in API, LLM outputs (FR-25, FR-39, FR-45), place files in loader.

### 5.3 Data Flow Diagrams

The diagrams use **Gane & Sarson** notation. Bullets separate flows that share an arrow, and an extra line next to a store's ID marks a store drawn twice.

#### 5.3.1 Level 0

![DFD Level 0](images/dfd/level-0.png)

Level 0 shows Rotala with §3.1's nine actors: guests exchange credentials for tokens or errors; travelers send trip, edit, route and deletion requests for notices, replies, views and deletion results; admins send admin requests for admin replies; maintainers send collection commands, verified top-100 hours and fees and verification requests for summaries and discrepancy lists. External actors supply itineraries, parsed changes and corrections (LLM), travel times (ORS), tiles (OpenFreeMap, OSM), raw places (Overpass, Wikidata) and live hours and business status (Google Places). Level 1 keeps these boundary flows.

#### 5.3.2 Level 1

![DFD Level 1](images/dfd/level-1.png)

<div style="break-before: page"></div>

Level 1 has seven processes: 1.0 loads and verifies places (UC-09, UC-10), 2.0 plans drafts (UC-03), 3.0 applies text and manual edits (UC-05, UC-06), 4.0 validates and repairs planned and edited routes (UC-08; LLM correction on failing generated or text-edited routes, FR-39; warns only on manual edits, FR-53), 5.0 shows and manages routes in D2 (UC-04, UC-07), 6.0 manages accounts (UC-01, UC-02) and 7.0 administers places and LLM usage (UC-11).

D1–D5 map to §5.1's 11 tables (D1: 5 place tables; D2: `routes`, `route_interests`, `route_stops`; D3: `users`; D4: `travel_times`; D5: `llm_calls`). Grouped flows: *credentials*: register or login; *edit request*: versioned edit or search returning *edit reply* (question, matches, summary, conflict or limit); *route request*: open, list, save, rename or delete; *admin request*: search, list deactivated, toggle or LLM usage; *planning notice*: field error, limit or too few places; *edited itinerary* carries edit kind; *daily usage*: a traveler's generations and text edits per Istanbul day, updated at the first LLM call (FR-29). Prompts omit account data and accommodation; edit prompts mask e-mails and phone numbers (NFR-15); D3 access checks (FR-14–FR-16) are omitted.

#### 5.3.3 Level 2

**Level 2: 1.0 Manage place data**

![DFD Level 2 of 1.0 Manage place data](images/dfd/level-2-place-data.png)

Balances **1.0** with Level 1: **1.1** queries UT-07, passing *raw places & coverage report* to **1.2**, which overlays *verified top-100 hours & fees* and museum fees (FR-03, FR-05) into *cleaned places & completeness flags*. **1.3** reads *category defaults & admin-deactivation flags* from D1, upserts places (FR-04, FR-06, FR-65) and emits *load & coverage summary*. **1.4** checks *stored top-place hours* against UT-08 for *hours discrepancy list* (FR-07, NFR-30).

<div style="break-before: page"></div>

**Level 2: 2.0 Plan route**

![DFD Level 2 of 2.0 Plan route](images/dfd/level-2-plan-route.png)

Balances **2.0** with Level 1: **2.1** validates UT-02's *trip request* (FR-19) and checks the traveler's limit in D3 *daily usage* (FR-29), returning *planning notice* or passing *checked trip request*. **2.2** reads D1 *active places*, filters and ranks (FR-22, FR-23), returning *planning notice* or sending *candidates* and *trip values* to 2.3. **2.3** updates D3 *daily usage*, calls UT-05 (*route prompt* and *proposed itinerary*, FR-24, FR-25, BR-12), logs *LLM call record* to D5 (FR-28) and sends *draft itinerary* and *candidates* to 4.0. **2.4** writes 4.0's *checked route* to D2 (*draft route*, *expired-draft deletion*, FR-27, FR-64).

<div style="break-before: page"></div>

**Level 2: 4.0 Validate and repair route**

![DFD Level 2 of 4.0 Validate and repair route](images/dfd/level-2-validate-route.png)

Balances **4.0** with Level 1 (inputs from 2.0, 3.0, D1 *hours, fees & visit times*, D4, UT-06, UT-05; outputs to 2.0, 3.0, D4, D5, UT-05, UT-06): **4.1** reuses D4 *cached travel times*, queries UT-06 (*travel time request* and *walking and driving times*) for missing pairs, stores *new travel times* and passes *itinerary with leg times* to **4.2**, which computes *timed route* (FR-30, FR-33, FR-37). **4.3** checks hours, fees and load (FR-34–FR-36), returning *checked route* (always for manual edits) or passing *violations* and *candidates* to **4.4**, which calls UT-05 (*correction prompt* and *corrected itinerary*), logs to D5 and loops *repaired itinerary* to 4.1 (FR-38–FR-41).
