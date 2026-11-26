# Software Engineering — Requirements Analysis

<!--
Deliverable 4 (#64). Limit: 7,500 words in the submitted PDF; target 7,200; planned 7,000.
Word count: pdftotext RequirementsAnalysis.pdf - | wc -w (HTML comments like this one do not appear in the PDF).
Each section's comment gives its owner, reviewer and word budget, as agreed in #64.
Sources: docs/RequirementsSpec.md v1.0 (§1–3, condensed), docs/ProjectPlan.md (T-, D-, WBS- IDs),
docs/design/DatabaseSchema.md (§5.1), docs/QUESTIONS.md, tests/acceptance/features/ (@FR, @US, @SC tags).
Rule: keep every ID with its meaning and priority. A requirement changes only through a change request
(like CR-01, #61), in this file and in RequirementsSpec.md, with a Change Log row.
Internal dates: Level 1 names and screen list fixed Tue 24 Nov; sections committed Thu 26 Nov;
assembled Fri 27 Nov; reviews Sat 28 Nov; release Sun 29 Nov by 20:00.
-->

## Cover Page

<!-- Owner: Hikmet. Budget: 300 words for Cover Page, Change Log and §1 together. -->

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Requirements Analysis |
| **Project title** | Rotala – LLM-Powered Travel Route Planner |
| **Group name / number** | enAI |
| **Group members** | Deniz İnan Doğan — 150220115, İbrahim Mert Sürme — 150220052, Celil Aslan — 150210703, Mustafa Çağşak — 150220060, Hikmet Gültekin — 150220321 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-11-29 |
| **Document version** | 1.0 |

---

## Change Log

<!-- Owner: Hikmet. One row per change since requirements-spec-v1.0: §4 and §5 added, §1–3 condensed,
answers applied (Q-29, Q-33, Q-34/Q-48 through CR-01 if approved, Q-37, later answered questions). -->

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-11-29 | Group enAI | §1–§3 | Updated | Requirements Specification v1.0 condensed to the word limit; rationale, sources and full verification stay in `RequirementsSpec.md` |
| 1.0 | 2026-11-29 | Group enAI | §2.1, §3.2, §3.4 | Updated | CR-01 (#61): FR-06, FR-65, SC-07, UC-09, UC-11; answered Q-29 (English UI only) and Q-33 (museum card) |
| 1.0 | 2026-11-29 | Group enAI | §2.1, §2.2 | Updated | Answered questions since v1.0: Q-52 (NFR-11 covers account deletion), Q-53 (BR-03, FR-42), Q-59 (BR-01, FR-35), Q-60 to Q-64 (BR-12: 15 s for parsing an edit; BR-13: edit cases) |
| 1.0 | 2026-11-29 | Group enAI | §4, §5 | Added | User Interface Model (UI-01–UI-08) and Flow Diagrams (ER model, data exchanges, DFD Levels 0–2) |

---

## 1. Introduction

<!-- Owner: Hikmet · Reviewer: Celil. -->

Rotala is a web application that plans personalised, day-by-day trips in Istanbul. A traveler enters the dates, budget, budget level, pace, visitor type, interests and, optionally, the accommodation. Rotala selects candidate places from **its own database**; an LLM only chooses, orders and explains them; and a deterministic validation layer checks and repairs the route against opening hours, fees, travel times and the daily load. The traveler then edits the route in a sentence or by hand, sees it on a map and saves it. Reviews, transit times and a museum card suggestion (T-12 to T-14) are optional.

This document condenses the Requirements Specification v1.0 (`docs/RequirementsSpec.md`, which keeps rationale, sources and full verification) and adds the User Interface Model (§4) and Flow Diagrams (§5). IDs keep their meaning and priority; **shall**, **should** and **may** mark *Must*, *Should* and *Could*. Verification names a test type or the Gherkin scenarios tagged `@SC-xx` in `tests/acceptance/features/`.

---

## 2. System Requirements

### 2.1 Functional Requirements

<!-- Budget: 1,500 words, with the business rules BR-01 to BR-13.
FR-01 to FR-70: each row is written by the owner of the first WBS activity in its task column (Plan §4.2):
Deniz FR-01–FR-07, FR-22, FR-23 · Celil FR-08–FR-12, FR-14–FR-19, FR-50–FR-53, FR-59, FR-60, FR-63–FR-66 ·
Hikmet FR-13, FR-20, FR-21, FR-44, FR-48, FR-54–FR-58, FR-61, FR-62 · İbrahim FR-24–FR-29, FR-43, FR-45–FR-47, FR-49 ·
Mustafa FR-30–FR-42 · optional: FR-67, FR-68 Celil and Hikmet (WBS-12.1), FR-69 Mustafa (WBS-13.1), FR-70 Deniz and İbrahim (WBS-14.1).
Columns as in the template. Verification: test type or @SC tag. Rationale and sources stay in RequirementsSpec.md. -->

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-01 | T-01 (WBS-1.2) | D-01 | The system **shall** store each place's local and optional English name, main/extra categories, coordinates, visit duration, opening hours (seasons, last entry), visitor fees, status, source. | Must | `@SC-06` |
| FR-02 | T-01 (WBS-1.1, WBS-1.2) | D-01 | The database **shall** hold at least 300 active Istanbul places covering all eight categories (museum, palace, historic, worship, viewpoint, park, market, other attraction). | Must | `@SC-06` |
| FR-03 | T-01 (WBS-1.3) | D-01 | For top-100 places (by Wikidata sitelinks and OSM completeness), the system **shall** store official hours and fees with URL/date; unpublished fees **shall** be `synthetic` (FR-05) or `unknown`. | Must | `@SC-06` |
| FR-04 | T-01 (WBS-1.2) | D-01 | Without place-specific hours or fees, the system **shall** apply its category default (`default`), or mark `unknown` without assuming closed or free. | Must | Integration test |
| FR-05 | T-01 (WBS-1.3), T-14 | D-01 | Every active place with main or extra category `museum` **shall** have foreign and citizen fees, sourced or `synthetic` without a URL. | Must | `@SC-06` |
| FR-06 | T-01 (WBS-1.2) | D-01 | Re-runs **shall not** duplicate places; complete runs **shall** deactivate missing places, skip deactivation for failed/cached/rejected categories (reporting them), and keep/count admin-deactivated places (FR-65). | Must | `@SC-06`, `@SC-07` |
| FR-07 | T-01 (WBS-1.4) | D-01 | The system **should** check selected places against Google Places for differing hours or closures without storing Google data (NFR-30). | Should | `@SC-06` |
| FR-08 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** register a guest by e-mail address and password and then log them in. | Must | `@SC-01` |
| FR-09 | T-02 (WBS-2.2) | D-02 | Registration **shall** always assign `traveler`; a request with a role or another extra field **shall** be rejected, creating no account. | Must | `@SC-01` |
| FR-10 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** reject registration with an invalid or taken e-mail address (ignoring case) or a password breaking NFR-08 or NFR-09, naming each invalid field. | Must | `@SC-01` |
| FR-11 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** authenticate a registered user by e-mail address and password and issue a 60-minute access token. | Must | `@SC-04` |
| FR-12 | T-02 (WBS-2.2) | D-02 | A failed login **shall** get the same answer for an unknown e-mail address and a wrong password. | Must | `@SC-04` |
| FR-13 | T-02 (WBS-2.3) | D-05 | The system **shall** let a logged-in user log out, after which the browser no longer holds the access token; a copied token stays valid until it expires (FR-11). | Must | `@SC-04` |
| FR-14 | T-02 (WBS-2.2) | D-02 | Creating, viewing, editing, saving or deleting a route without a valid access token **shall** be rejected (HTTP 401). | Must | `@SC-04` |
| FR-15 | T-02 (WBS-2.2) | D-02 | The system **shall** let travelers view and change only their own routes; another user's route **shall** get HTTP 404, as if it did not exist. | Must | `@SC-04` |
| FR-16 | T-02 (WBS-2.2) | D-02 | Administrator operations that are built (FR-65, FR-66) **shall** require the role `admin`; other logged-in users **shall** get HTTP 403. | Must | `@SC-07` |
| FR-17 | T-02 (WBS-2.2) | D-02, D-05 | The system **should** let a traveler delete their account after confirming the password; deletion **shall** remove its routes and reject its tokens from then on. | Should | `@SC-04` |
| FR-18 | T-03 (WBS-3.1, WBS-3.2) | D-02, D-05 | The system **shall** accept trip requests: Istanbul, start date, 1–7 days, TL budget, level (economy, mid-range, high), pace (relaxed, normal, intensive), visitor type (foreign default, citizen), interests and optional accommodation. | Must | `@SC-01` |
| FR-19 | T-03 (WBS-3.1) | D-02, D-05 | Trip requests **shall** be rejected, naming each invalid field: past date (Istanbul time), days outside 1–7, non-positive budget, no interest, unknown option, accommodation outside Istanbul. | Must | `@SC-05` |
| FR-20 | T-03 (WBS-3.2) | D-05 | After a rejected trip request, the system **should** keep every entered value, so the traveler corrects only the invalid fields. | Should | `@SC-05` |
| FR-21 | T-03, T-04 (WBS-3.2) | D-05 | While a route is generated, the system **should** show that it is working and prevent the same request from being sent twice. | Should | E2E with a delayed mock |
| FR-22 | T-04 (WBS-4.2) | D-01, D-03 | The system **shall** select 30–60 active interest-matched places (all <30) by popularity/proximity, omitting Adalar on mainland trips unless required (FR-23) or island-based; under days aborts. | Must | `@SC-01` |
| FR-23 | T-04, T-06, T-07 (WBS-4.2) | D-03 | Candidates **shall** include all active required places (even outside interests or beyond 60), exclude removed places, and omit inactive required ones (FR-41). | Must | `@SC-01`, `@SC-02` |
| FR-24 | T-04 (WBS-4.3, WBS-4.4) | D-03 | The LLM **shall** only choose and order candidates into the trip's days (1–13 visits a day, BR-04), explaining each visit in ≤ 200 characters. | Must | `@SC-01` |
| FR-25 | T-04 (WBS-4.4) | D-03 | An LLM answer **shall** use the route format, only candidates, each once, and 1–13 visits a day; otherwise it is re-asked at most twice (BR-12). | Must | `@SC-01`, `@SC-08` |
| FR-26 | T-04 (WBS-4.3) | D-03 | After a provider error, timeout or rate limit, the fallback **shall** be used; without a usable answer, Rotala orders candidates itself, unexplained, and says so. | Must | `@SC-08` |
| FR-27 | T-04, T-09 (WBS-4.4) | D-02 | Every generated route **shall** be stored at once as the traveler's draft and shown. | Must | `@SC-01` |
| FR-28 | T-04, T-11 (WBS-4.3) | D-03 | Every LLM request **shall** be recorded with purpose, provider, model, reported token counts, duration and outcome, never its prompt or answer. | Must | Unit test |
| FR-29 | T-04 (WBS-4.4) | D-02 | Each traveler **should** get at most 5 generations and 20 text edits per Istanbul day (configurable, BR-11) and be told when they can continue. | Should | `@SC-05` |
| FR-30 | T-05 (WBS-5.2) | D-04 | Each day **shall** start at the day window (BR-11), from any accommodation; visits follow departure plus leg, may wait, and last their visit time. | Must | Unit test |
| FR-31 | T-05 (WBS-5.1) | D-04 | Walking and driving times **shall** come from the routing service, reused per pair, direction and mode; estimates are re-requested, accommodation legs never cached. | Must | Integration test |
| FR-32 | T-05 (WBS-5.1) | D-04 | When the routing service fails or cannot route a pair, the system **shall** use a straight-line estimate (BR-11) and mark the leg as estimated. | Must | `@SC-01` |
| FR-33 | T-05 (WBS-5.2) | D-04 | Each leg **shall** walk when walking takes at most 20 minutes, or the traveler's lower limit (FR-45), otherwise drive; legs cost nothing (BR-05). | Must | Unit test |
| FR-34 | T-05 (WBS-5.2) | D-04 | Each visit **shall** be open, closed or unknown (BR-02): open if it fits one valid interval, arriving by last entry; unknown never means closed. | Must | `@SC-01` |
| FR-35 | T-05 (WBS-5.2) | D-04 | Total cost **shall** be visitor-type fees (BR-01) plus meal and transport estimates (BR-11) against the budget; unknown fees make a lower bound (BR-05). | Must | `@SC-01`, `@SC-05` |
| FR-36 | T-05 (WBS-5.2) | D-04 | Each day **shall** be checked against its pace's daily load (visit and travel minutes, BR-11) and the day window; meals and waiting do not count. | Must | `@SC-01` |
| FR-37 | T-05 (WBS-5.2, WBS-5.3) | D-04 | Each day **shall** get lunch and dinner breaks in their windows at the level's estimate (BR-11); revalidating replaces them, never adds; late ones are warned. | Must | `@SC-01` |
| FR-38 | T-05 (WBS-5.3) | D-04 | For generated or text-edited routes, the system **shall** reorder each day's visits to reduce travel time, never increasing it or closing a visit. | Must | `@SC-01` |
| FR-39 | T-05 (WBS-5.3) | D-04 | Failed FR-34–FR-36 checks on generated or text-edited routes **shall** be repaired by reordering, replacing or removing non-required visits, or at most two LLM corrections (BR-12). | Must | `@SC-01`, `@SC-05` |
| FR-40 | T-05 (WBS-5.3) | D-04 | Unrepairable violations **shall** leave the best route (most required places, then fewest violations, then shortest travel), warned at the affected stop, day or route. | Must | `@SC-05` |
| FR-41 | T-05 (WBS-5.3) | D-04 | An unschedulable required place (closed on every trip day, inactive) **shall** stay required, off the timeline, with a warning naming it and why. | Must | `@SC-01` |
| FR-42 | T-05 (WBS-5.2) | D-04 | Warnings **shall** be recorded per stop, day or route for default or unknown hours; unknown, synthetic or default fees (Q-53); prayer times; estimates; closures; budget; overload; meals; inactive or unscheduled places; missing explanations. | Must | `@SC-01` |
| FR-43 | T-05, T-06, T-07 (WBS-6.2, WBS-7.1) | D-02, D-04 | After every edit, timeline, totals and warnings **shall** be recomputed before the route is shown; staying visits keep their planned cost (BR-01). | Must | `@SC-03` |
| FR-44 | T-06 (WBS-6.3) | D-05 | The system **shall** let a traveler type an edit request for an open route, draft or saved. | Must | `@SC-02` |
| FR-45 | T-06 (WBS-6.1) | D-03 | Edit requests **shall** become supported changes: budget; category weight (more, less, none); walking limit per leg; 1–7 days; adding or removing a place (BR-13). | Must | `@SC-02` |
| FR-46 | T-06 (WBS-6.1) | D-03 | Unclear or unsupported requests, or ones naming a place outside the database, **shall** leave the route unchanged and get a question or the supported changes. | Must | `@SC-02` |
| FR-47 | T-06 (WBS-6.2) | D-02, D-03, D-04 | Parsed changes **shall** be applied and kept for regenerations; the affected days are regenerated or adjusted, then validated and repaired (FR-38–FR-43). | Must | `@SC-02` |
| FR-48 | T-06 (WBS-6.3) | D-05 | After a text edit, the system **should** summarise what changed, e.g. "Budget set to 3,000 TL; Galata Tower removed". | Should | `@SC-02` |
| FR-49 | T-06 (WBS-6.1) | D-03 | Edit requests **should** be accepted in Turkish as well as in English. | Should | `@SC-02` |
| FR-50 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler remove a visit but **shall** reject removing a day's last visit. | Must | `@SC-03` |
| FR-51 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler move a visit one position up or down among its day's visits; meal breaks are placed again (FR-37). | Must | `@SC-03` |
| FR-52 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | Travelers **shall** search active places by name (ignoring case, Turkish letters) or category and add one not in their route to a chosen day. | Must | `@SC-03` |
| FR-53 | T-07 (WBS-7.1) | D-02, D-04 | Manual edits **shall** keep the traveler's visits and order and only warn about problems; regenerations **shall** keep added places required and removed ones removed. | Must | `@SC-03` |
| FR-54 | T-08 (WBS-8.1) | D-05 | The system **shall** show the route day by day with, for each stop, its name (or "Lunch"/"Dinner"), category, arrival and departure, leg time and mode, cost ("free" or "unknown" where so), explanation and warnings, and for each day and the route the total cost, transport estimate, travel time and remaining budget. | Must | E2E on a fixture route; component tests |
| FR-55 | T-08 (WBS-8.1) | D-05 | For a selected visit, the system **shall** show the address, website, opening hours on the visit date with their status, the planned cost, and the current fee for the visitor type with its source or the label "synthetic". | Must | Component tests; E2E |
| FR-56 | T-08 (WBS-8.2) | D-05 | The system **shall** show each day's visits on a map, numbered and joined in visit order, with a distinct accommodation marker; meal breaks have no marker. | Must | `@SC-01` |
| FR-57 | T-08 (WBS-8.2) | D-05 | The system **shall** show "© OpenStreetMap contributors", linked to the OpenStreetMap copyright page, on the map and on every page with OpenStreetMap place data. | Must | `@SC-01` |
| FR-58 | T-08 (WBS-8.1) | D-05 | The system **shall** show every warning as plain-language text next to its stop, day or route, never as a code. | Must | `@SC-01` |
| FR-59 | T-09 (WBS-9.1) | D-02, D-05 | The system **shall** let travelers save drafts under a 1–200-character title; saved routes **shall** stay until deleted, with later edits stored automatically. | Must | `@SC-04` |
| FR-60 | T-09 (WBS-9.1, WBS-9.2) | D-02, D-05 | Saved routes **shall** be listed latest change first (title, start date, days, last-change date), drafts separately with expiry; routes open as stored, flagging inactive places. | Must | `@SC-04`, `@SC-07` |
| FR-61 | T-09 (WBS-9.2) | D-02, D-05 | The system **should** let a traveler rename a saved route. | Should | Integration test; E2E |
| FR-62 | T-09 (WBS-9.2) | D-02, D-05 | The system **should** let a traveler delete a saved route after confirming the deletion. | Should | `@SC-04` |
| FR-63 | T-06, T-07, T-09 (WBS-9.1) | D-02 | A change based on an older route version **shall** be rejected (HTTP 409), leaving the route unchanged and asking the traveler to reload. | Must | `@SC-04` |
| FR-64 | T-09 (WBS-9.1) | D-02 | Each generation by any traveler **shall** delete drafts unchanged for 7 days (BR-07), except one being changed then; saved routes **shall never** be deleted automatically. | Must | `@SC-04` |
| FR-65 | T-02 (WBS-2.2), T-01 | D-02 | Administrators **should** deactivate/reactivate places and list admin-deactivated ones via the API only; these **shall** stay out of candidates and search, also across loads. | Should | `@SC-07` |
| FR-66 | T-02 (WBS-2.2), T-11 | D-02 | Administrators **may** see the daily number of LLM requests and their token totals by provider and outcome. | Could | Integration test |
| FR-70 | T-14 (WBS-14.1) | D-09 | With two or more card-covered museums, validation **may** compare visitor-type single tickets against the card, apply the cheaper total, and pass numbers for LLM wording. | Could | `@SC-09` |

**Business rules.**

<!-- BR-01 to BR-13 in ID order. BR-01 to BR-05: Mustafa. BR-06 to BR-10: Celil. BR-11 to BR-13: İbrahim (#64). -->

- **BR-01 Fee lookup.** A visit costs the place's fee for the visitor type, else its standard fee, else its category default unless the place's fee status is `unknown` (Q-59); otherwise the fee is unknown, never free. Euro fees use one configured rate, rounded to 0.01 TL; edits keep the planned cost of visits that stay.
- **BR-02 Opening hours.** Only hours valid on the visit date count: none valid that date means unknown; valid hours but none that weekday mean closed. A visit fits one interval and arrives by the last entry; an interval past midnight belongs to its start day. Istanbul time.
- **BR-03 Defaults.** A category default is never more optimistic than a real place of the category; default or unknown hours and fees always get a warning (FR-42; Q-53: `FEE_ASSUMED_FREE`).
- **BR-04 Route shape.** 1–7 days; each day has at least one visit and at most 15 stops with two meal breaks, so 13 visits; a place appears once; a meal has no place, so the next leg starts at the previous visit.
- **BR-05 Budget scope.** The budget covers one traveler's entry fees, meal estimates and daily transport estimate, not accommodation or shopping. With an unknown fee the total is "at least …": "budget check incomplete" if the known costs fit, otherwise only "budget exceeded" (FR-35).
- **BR-06 Persistent edits.** Budget, category weights, walking limit, number of days, required and removed places are stored with the route for every regeneration; adding a removed place makes it required again, removing a required one makes it removed, and the latest edit wins.
- **BR-07 Drafts.** A generated route is a draft until saved; a draft unchanged for 7 days is deleted at the next generation by any traveler.
- **BR-08 Roles.** Registration creates only travelers. Only the setup command creates administrators, from an e-mail address and password in environment variables, and removes them; the app never does.
- **BR-09 Text.** At most 200 characters for names, titles and labels, 1,000 for descriptions and stored explanations, 200 for LLM explanations and 254 for e-mail addresses; required names, titles and explanations are never empty, and empty optional text is stored as null.
- **BR-10 Versions.** Every route change increases its version, and each change request carries the version it was based on (FR-63).
- **BR-11 Day plan settings** (all configurable). Day window 09:00–22:00; daily load relaxed 300, normal 420, intensive 480 minutes. Lunch starts 12:00–14:00 and dinner 18:00–20:00, 60 minutes each, estimated at 350/500 TL (economy), 800/1,200 TL (mid-range) or 1,800/3,000 TL (high); transport 200, 500 or 1,000 TL a day. A leg is walked up to 20 minutes (or the traveler's lower limit), otherwise driven; straight-line estimates use 5 and 25 km/h on 1.3 × the distance. 5 generations and 20 text edits a day (FR-29).
- **BR-12 LLM call budget.** A generation or text edit makes at most three attempts, each to the main model, then the fallback, then, for generations only, a second main model (Gemini 3.5 Flash Lite, Groq `openai/gpt-oss-120b`, Gemini 3.8 Flash). Each call times out after 10 s; repair makes at most two calls (FR-39). Rotala uses its own ordering after 25 s; parsing an edit stops after 15 s (Q-63). Every call is recorded (FR-28).
- **BR-13 Edit cases.** One request's changes apply together or not at all (NFR-05). Contradictions, ambiguous places, missing values (Q-60), a day the trip lacks and no weight on every interest get a question; unknown places and days outside 1–7 change nothing (Q-61). Walking limits above 20 minutes, adding a place already in the route or removing one not in it are skipped and reported. "Less" moves a preferred category to the default, otherwise asks (Q-64). Fewer days drop the last days. An answer returns with its question and the original request (Q-62).

### 2.2 Non-functional Requirements

<!-- Owner: Mustafa · Reviewer: Celil · Budget: 600 words, with EI-01 to EI-09, C-01 to C-06 and A-01 to A-07.
NFR-01 to NFR-32. Q-29 answered: English UI only, so NFR-31 loses "(Turkish TBD, Q-29)". -->

| Requirement ID | Quality attribute | Non-functional requirement (natural language) | Applies to | Verification / measurement |
|---|---|---|---|---|
| NFR-01 | Performance | A 3-day generation **shall** take ≤ 30 s in 18 of 20 samples. | FR-22–FR-43 | Load test |
| NFR-02 | Performance | A text edit **should** take ≤ 30 s in 18 of 20 samples. | FR-44–FR-49 | Load test |
| NFR-03 | Performance | Other requests **shall** take ≤ 2 s for 95%, manual edits too. | API | Load test |
| NFR-04 | Reliability | External failures **shall** degrade with a notice, never crash. | FR-26, FR-32 | Fault injection |
| NFR-05 | Reliability | Route changes **shall** apply fully or not at all. | FR-27, FR-47, FR-50–FR-63 | Integration test |
| NFR-06 | Availability | One release **shall** run in the cloud and locally, with health checks. | System | Demo rehearsal |
| NFR-07 | Security | Passwords **shall** be Argon2id hashes only, never logged or returned. | FR-08, FR-17 | Unit test |
| NFR-08 | Security | Passwords **shall** have 8–128 characters, no composition rules. | FR-08, FR-10 | API test |
| NFR-09 | Security | The 3,000 commonest passwords **shall** be rejected, any case. | FR-08, FR-10 | API test |
| NFR-10 | Security | Tokens **shall** use an environment secret; HTTPS; CORS for the frontend only. | FR-11, FR-14 | Tests |
| NFR-11 | Security | 10 failures per account and IP in 15 min **should** block 15 min. | FR-11, FR-17 | API test |
| NFR-12 | Security | Input **shall** be validated (BR-09), unknown fields rejected, outside text shown plain. | System | API, E2E tests |
| NFR-13 | Security | Secrets **shall never** be committed; CI scans each PR. | Repository | gitleaks |
| NFR-14 | Security | Traveler and place text **shall** reach the LLM only as data. | FR-24–FR-26, FR-45 | Injection tests |
| NFR-15 | Privacy | E-mail, identity and accommodation **shall never** reach LLMs or logs. | System | Unit tests, log scan |
| NFR-16 | Privacy | Registration **should** show a KVKK Art. 10 notice. | FR-08 | E2E |
| NFR-17 | Usability | Five non-team users **shall** finish the main flow unaided. | UT-02 | Usability test |
| NFR-18 | Usability | Messages **shall** be plain language, without codes or traces. | UI | Checklist |
| NFR-19 | Usability | Screens **shall** not scroll sideways from 360 to 1920 px. | UI | Playwright |
| NFR-20 | Accessibility | The UI **should** meet WCAG 2.2 AA 1.4.3, 2.5.8, 2.1.1. | UI | axe |
| NFR-21 | Compatibility | The UI **shall** work in current major desktop and mobile browsers. | UI | Playwright |
| NFR-22 | Maintainability | Backend coverage **shall** stay ≥ 80%; merges need green CI. | Backend | CI gate |
| NFR-23 | Maintainability | Every endpoint **shall** be in the OpenAPI description. | API | Contract test |
| NFR-24 | Maintainability | Code **shall** cite requirement IDs; requirements change only by CR. | Code, tests | Review |
| NFR-25 | Portability | The system **shall** run via Docker Compose and on Render with Neon. | System | Deploy check |
| NFR-26 | Cost | Everything **shall** stay on free tiers, LLM usage tracked. | System | Sprint review |
| NFR-27 | Data correctness | Places, hours and fees **shall** come from the database, never the LLM. | FR-24–FR-43 | Tests |
| NFR-28 | Accuracy | Amounts **shall** be exact decimal lira; times Istanbul time. | FR-30, FR-35 | Unit tests |
| NFR-29 | Legal | The map **shall** credit OpenStreetMap and follow its tile policy. | FR-56, FR-57 | E2E |
| NFR-30 | Legal | Google Places content **shall not** be stored or shown. | FR-07 | Test |
| NFR-31 | Localization | The UI **shall** be English (Q-29), with lira and 24-hour times. | UI | E2E |
| NFR-32 | Operability | The backend **should** log requests without personal data. | Backend | Log inspection |

**Notes.** NFR-01 to NFR-03 are measured on the deployed system after a warm-up request (EI-08). *External interfaces:* **EI-01** Gemini via LiteLLM; **EI-02** Groq fallback; **EI-03** OpenRouteService Matrix; **EI-04** Overpass; **EI-05** Wikidata; **EI-06** Google Places (check only); **EI-07** OpenStreetMap tiles; **EI-08** Render and Neon; **EI-09** transit or traffic source (optional, not chosen). *Constraints:* **C-01** Charter stack; **C-02** the LLM only selects, orders, explains, parses; **C-03** free tiers; **C-04** Istanbul web app; **C-05** PR reviews, `v1.0.0` on 25 Dec; **C-06** ODbL, CC0, no Google content. *Assumptions:* **A-01** a current browser online; **A-02** one traveler per route; **A-03** free tiers last; **A-04** top-100 rechecked before the demo; **A-05** closures by deactivation; **A-06** one manual euro rate; **A-07** a KVKK-minded prototype.

---

## 3. Use Cases

### 3.1 User Types

<!-- Owner: Hikmet (shared) · Budget: 900 words for 3.1 and 3.2 together. UT-01 to UT-10. -->

| User type ID | User type / actor | Description and responsibilities | Goals / typical actions | Related requirement ID(s) |
|---|---|---|---|---|
| UT-01 | Guest | Primary: anyone not logged in | Register, log in; read reviews (optional) | FR-08, FR-10–FR-12, FR-67 |
| UT-02 | Traveler | Primary: a logged-in individual traveler (P-01, P-02) | Plan, view, edit, save, rename and delete own routes; delete the account | FR-13–FR-15, FR-17–FR-64, FR-67, FR-69, FR-70 |
| UT-03 | Administrator | Primary: a team member with the role `admin` (P-03); can also plan as a traveler | Deactivate and reactivate places through the API; see LLM usage | FR-16, FR-65, FR-66 |
| UT-04 | Data maintainer | Primary: a team member who runs the pipeline outside the app (P-03) | Collect, load and verify places; run the Google Places check | FR-01–FR-07 |
| UT-05 | LLM provider | Secondary: Gemini, Groq as fallback, through LiteLLM (EI-01, EI-02) | Order candidates, explain stops, parse edits, help repair | FR-24–FR-26, FR-28, FR-39, FR-45, FR-46, FR-49, FR-70 |
| UT-06 | Routing service | Secondary: OpenRouteService Matrix API (EI-03) | Walking and driving times | FR-31, FR-32 |
| UT-07 | Place data sources | Secondary: Overpass API and Wikidata (EI-04, EI-05) | Place data for the pipeline | FR-01, FR-02, FR-06 |
| UT-08 | Google Places API | Secondary (EI-06) | Current hours and status for the check | FR-07 |
| UT-09 | Map tile server | Secondary: OpenStreetMap tiles (EI-07) | Map images | FR-56, FR-57 |
| UT-10 | Transit or traffic source | Secondary, optional, not chosen (EI-09) | Transit or traffic times | FR-69 |

**Access:** the API checks the role on every request: travelers reach only their own routes (FR-15), only administrators change places (FR-16), and administrators are created only by the setup command (BR-08). Draft cleanup needs no scheduler actor (BR-07).

### 3.2 User Scenarios

#### Personas

<!-- P-01 to P-03. -->

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|
| P-01 | Elena Rostova, 28 | UT-01, UT-02 | Architect from Berlin on her first visit: 3 days from 26 Dec, foreign visitor, mid-range, relaxed pace, hotel in Sultanahmet | Museums, palaces and historic sites with reliable hours; walks; plans on a laptop, uses her phone on the trip; distrusts plans with closed places |
| P-02 | Caner Yılmaz, 22 | UT-01, UT-02 | Student from Ankara and Turkish citizen on a weekend trip (19–20 Dec) with friends, economy level, intensive pace | Phone only, may write in Turkish; viewpoints, parks and bazaars on a tight budget; changes plans without filling in forms again |
| P-03 | Zeynep Arslan, 23 | UT-03, UT-04 | Team member who runs the data pipeline and holds the administrator role | Re-runnable scripts, clear reports, a quick way to take a closed place out of new plans; respects data licences |

#### Scenario Narratives

<!-- SC-01 to SC-11, two or three sentences each, by the owner of the scenario's main WBS activity. -->

**SC-02 — Caner trims his weekend in plain words**  
**Persona:** P-02 — Caner Yılmaz  
**Related requirements:** FR-23, FR-43 to FR-49

Caner types "Lower the budget to 2600 TL and remove Galata Tower" into his 3,400 TL draft. Rotala replans with free stops and shows "Budget set to 2,600 TL; Galata Tower removed". "Make it cheaper" gets a question; a third day keeps the tower out.

**SC-03 — Elena rearranges a day by hand**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-43, FR-50 to FR-53, FR-58

Elena moves the Spice Bazaar above the Archaeology Museums: Rotala keeps her order, recalculates from her hotel, redraws the map and warns about the museum's last entry. She adds Süleymaniye Camii via "suleymaniye" and removes a stop; later text edits keep both changes.

**SC-04 — Elena saves her plan and uses it during the trip**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-11 to FR-15, FR-17, FR-59 to FR-64

Elena saves "Cultural Istanbul", opens its stored stops and costs on her phone, logging in after her session expires. An outdated laptop tab's change is refused, asking her to reload. Only she can open the route, which stays until she deletes it or her account.

**SC-06 — Zeynep refreshes and verifies the place data**  
**Persona:** P-03 — Zeynep Arslan  
**Related requirements:** FR-01 to FR-07, FR-65

Zeynep runs the collector; timed-out `market` skips deactivation while a complete reload is idempotent, deactivates a vanished viewpoint, and keeps an admin-deactivated museum inactive. She verifies top-100 hours/fees, sets `synthetic` dual museum fees, and checks Google Places discrepancies without storing Google data.

**SC-07 — Zeynep handles a temporary closure**  
**Persona:** P-03 — Zeynep Arslan  
**Related requirements:** FR-06, FR-16, FR-60, FR-65, FR-66

Zeynep, an administrator, deactivates a museum closed for restoration through the API: new routes and the place search skip it, Elena's saved route flags it, and the next data load keeps it inactive. She checks yesterday's LLM usage; Rotala refuses the traveler Caner's deactivation attempt.

**SC-08 — The LLM is busy while Elena plans**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-25, FR-26, FR-28

The main LLM provider rate-limits Elena's request; Rotala asks the fallback and shows her route seconds later. Had both failed, Rotala would order the candidates itself, show "Explanations are not available for this route" and record the failed calls. She never sees a technical error.

**SC-09 — A museum card for Elena (optional, T-14)**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-70

Elena's route visits five card-covered museums; validation applies the cheaper museum card over foreign single tickets in her budget check and has the LLM word the savings. On two low-cost museums, Rotala keeps single tickets.

#### User Stories Linked to the Project Plan

<!-- US-01 to US-27, one line each, by the owner of the story's WBS activity. -->

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|
| US-01 | SC-06 | WBS-1.1 | As a data maintainer, I want to collect Istanbul places across eight categories with a coverage report. | FR-01, FR-02 |
| US-02 | SC-06 | WBS-1.2 | As a data maintainer, I want idempotent cleaning and loading that preserves admin deactivations for database consistency. | FR-01, FR-04, FR-06 |
| US-03 | SC-01, SC-06 | WBS-1.3 | As a traveler, I want top-place hours and fees verified against official sources so I can trust my plan. | FR-03, FR-05 |
| US-04 | SC-06 | WBS-1.4 | As a data maintainer, I want a non-persistent Google Places check for differing hours so I can re-verify them. | FR-07 |
| – | – | WBS-2.1 | No user story: internal schema and migrations. | FR-01 to FR-06, FR-27, FR-63, NFR-27, NFR-28 |
| US-05 | SC-01, SC-04 | WBS-2.2 | As a traveler, I want to register and log in so that only I can see and change my routes. | FR-08 to FR-12, FR-14, FR-15, FR-17 |
| US-06 | SC-07 | WBS-2.2 | As an administrator, I want closed-place deactivation and daily LLM usage, so routes skip closures and free quotas last. | FR-16, FR-65, FR-66 |
| US-07 | SC-01, SC-04 | WBS-2.3 | As a guest on my phone, I want short registration and login pages that bring me back to where I was, so that I can start planning quickly. | FR-08, FR-10, FR-11, FR-13 |
| US-08 | SC-05 | WBS-3.1 | As a traveler, I want a clear error per invalid trip field, so I can correct my request before generation. | FR-18, FR-19 |
| US-09 | SC-01, SC-05 | WBS-3.2 | As a traveler, I want one form for my dates, budget, pace, visitor type, interests and hotel, so that I can describe my trip in one place. | FR-18, FR-20, FR-21 |
| US-10 | SC-01, SC-02 | WBS-4.2 | As a traveler, I want active interest-matched places near my hotel, honouring required and removed stops, for compact days. | FR-22, FR-23 |
| US-11 | SC-08 | WBS-4.3 | As a traveler, I want a plan even when the AI is busy or fails, so I am never blocked. | FR-24, FR-26, FR-28 |
| US-12 | SC-01, SC-05, SC-08 | WBS-4.4 | As a traveler, I want day-by-day plans of real places, each with a short reason, so nothing is invented. | FR-24, FR-25, FR-27, FR-29 |
| US-13 | SC-01 | WBS-5.1 | As a traveler, I want realistic walking and driving times, marked when estimated, so my day is achievable. | FR-31, FR-32 |
| US-14 | SC-01, SC-05 | WBS-5.2 | As a traveler, I want warnings for closed stops, unknown fees, overspending or overfull days, so I see uncertainty. | FR-30, FR-33–FR-37, FR-42 |
| US-15 | SC-01, SC-05 | WBS-5.3 | As a traveler, I want Rotala to reorder or replace stops itself, so I get a feasible plan. | FR-38–FR-41 |
| US-16 | SC-02 | WBS-6.1 | As a traveler, I want to type changes like "lower the budget to 3000 TL" and be asked when unclear. | FR-45, FR-46, FR-49 |
| US-17 | SC-02 | WBS-6.2 | As a traveler, I want my sentence applied and the route rechecked, keeping earlier changes, so it still works. | FR-23, FR-43, FR-47, FR-63 |
| US-18 | SC-02 | WBS-6.3 | As a traveler on my phone, I want a text box next to my route and a short summary of what changed, so that editing feels like a conversation. | FR-44, FR-48 |
| US-19 | SC-03 | WBS-7.1 | As a traveler, I want my manual changes kept as made, with warnings only, so I control my day. | FR-43, FR-53, FR-63 |
| US-20 | SC-03 | WBS-7.2 | As a traveler, I want buttons to remove a stop, move it up or down and add a place I searched for, so that I can adjust a day quickly. | FR-50, FR-51, FR-52 |
| US-21 | SC-01, SC-03 | WBS-8.1 | As a traveler, I want each day as a list with times, costs, reasons and plain-language warnings, so that I know what to do and when. | FR-54, FR-55, FR-58 |
| US-22 | SC-01 | WBS-8.2 | As a traveler, I want each day's stops numbered on a map with my hotel, so that I can picture the walk. | FR-56, FR-57 |
| US-23 | SC-04, SC-07 | WBS-9.1 | As a traveler, I want my plans saved to my account, so that I can open them on any device. | FR-59, FR-60, FR-63, FR-64 |
| US-24 | SC-04 | WBS-9.2 | As a traveler, I want a list of my saved trips where I can open, rename or delete them, so that my plans stay organised. | FR-60, FR-61, FR-62 |
| US-27 | SC-09 | WBS-14.1 *(optional)* | As a foreign visitor, I want to see when a museum card beats single tickets so I spend less. | FR-05, FR-70 |

### 3.3 Use Case Diagrams

<!-- Owner: Hikmet · Budget: 200 words. One whole-system diagram and one per major functionality
(as in RequirementsSpec.md §3.3.2–3.3.7). Diagrams must appear as pictures in the PDF. -->

UML use case notation, drawn with Mermaid (`docs/images/uc/*.mmd`): «actor» boxes are primary actors, «system» boxes external systems, rounded shapes use cases (dashed: optional), lines associations, and dotted arrows «include» or «extend».

#### 3.3.1 Whole-System Use Case Diagram

![Whole-system use case diagram](images/uc/uc-whole-system.png)

UC-08 has no actor: UC-03, UC-05 and UC-06 include it, and the optional UC-13 and UC-14 extend it. T-10 and T-11 are process tasks without use cases.

#### 3.3.2 Functionality-Specific Use Case Diagrams

![Accounts and access control](images/uc/uc-accounts.png)

**Accounts and access control** (T-02): account deletion is an alternative flow of UC-02.

![Trip planning and validation](images/uc/uc-planning.png)

**Trip planning and validation** (T-03 to T-05).

![Route editing](images/uc/uc-editing.png)

**Route editing** (T-06, T-07): after a manual edit, UC-08 only recalculates and warns (FR-53).

![Route view and saved routes](images/uc/uc-route-view-saved.png)

**Route view and saved routes** (T-08, T-09).

![Place data and administration](images/uc/uc-place-data-admin.png)

**Place data and administration** (T-01, T-02): the pipeline runs outside the app.

![Optional extensions](images/uc/uc-optional.png)

**Optional extensions** (T-12 to T-14).

### 3.4 Use Cases

<!-- Budget: 1,100 words with the coverage matrix. Main success flow in a few steps,
one line per alternative and error flow. Owners: the owner of each use case's main WBS activity. -->

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01 to FR-07 | UC-09, UC-10 | SC-06 |
| T-02 | FR-08 to FR-17, FR-65, FR-66 | UC-01, UC-02, UC-11 | SC-01, SC-04, SC-07 |
| T-03 | FR-18 to FR-21 | UC-03 | SC-01, SC-05 |
| T-04 | FR-22 to FR-29 | UC-03 | SC-01, SC-02, SC-05, SC-08 |
| T-06 | FR-44 to FR-49 | UC-05 | SC-02 |
| T-07 | FR-50 to FR-53 | UC-06 | SC-03 |
| T-09 | FR-59 to FR-64 | UC-07 | SC-04 |
| T-12–T-14 | optional (Could), not in the baseline; see RequirementsSpec.md | – | – |

#### 3.4.2 UC-01 — Register an account

<!-- Celil -->

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | Register an account |
| **Goal / Purpose** | A guest gets an account to plan and keep routes |
| **Actor(s)** | UT-01 — Guest (primary) |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-08, FR-09, FR-10 |

**Pre-condition(s):** The guest is not logged in.

**Main success flow:**
1. **Actor:** Enters an e-mail address and a password on "Register", which shows the password rules and the privacy notice.
2. **System:** Checks the address, that it is unused (ignoring case), and the password rules (FR-10).
3. **System:** Creates an active `traveler` account, storing only the password hash, logs the guest in and shows "New trip" (FR-08, FR-09).

**Alternative flows:**
- **A1 — Address registered (step 2):** Says so, with a login link (UC-02); back to step 1.
- **A2 — Invalid input (step 2):** Names each invalid field and broken rule, keeping the address; back to step 1.
- **A3 — Role or extra field (step 2):** Rejected (FR-09); back to step 1.

**Exception / error flows:**
- **E1 — Service unavailable (step 3):** Asks to try again later.

**Post-condition(s):** A logged-in traveler; A1–A3 and E1 create no account.

#### 3.4.3 UC-02 — Log in and log out

<!-- Celil -->

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Log in and log out |
| **Goal / Purpose** | A user starts and ends a session that protects their routes |
| **Actor(s)** | UT-01 — Guest (log in); UT-02 — Traveler (log out, delete account); UT-03 — Administrator (log out) |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-11, FR-12, FR-13, FR-14, FR-17 |

**Pre-condition(s):** The user has an active account.

**Main success flow:**
1. **Actor:** Logs in with e-mail address and password, directly or from a page that needs a login.
2. **System:** Verifies them, records the login time, issues a 60-minute token and opens that page or "My routes".
3. **Actor:** Logs out.
4. **System:** Removes the token from the browser and shows the login page.

**Alternative flows:**
- **A1 — Wrong credentials (step 2):** One message for either mistake; back to step 1.
- **A2 — Too many failures (step 2; Should):** 10 per account and IP in 15 minutes block that pair for 15 minutes (HTTP 429), stating the wait (NFR-11).
- **A3 — Token expired (after step 2):** A new login returns to the same page; routes unchanged.
- **A4 — Delete account (step 3; Should):** After password confirmation, deletes the account and its routes and rejects its tokens (BR-08).

**Exception / error flows:**
- **E1 — Service unavailable (step 2):** Says login is not possible now.

**Post-condition(s):** Login gives access to the user's own routes; logout clears the browser's token; A1, A2 and E1 issue none.

#### 3.4.4 UC-03 — Plan a trip route

<!-- Shared. Drafted by Hikmet from RequirementsSpec.md; each owner checks their steps: 1–2 and A1 Celil (WBS-3.1)
and Hikmet (WBS-3.2), 3, A2 and A3 Deniz (WBS-4.2), 4, A4–A7 İbrahim (WBS-4.3, WBS-4.4), 5 Mustafa (UC-08),
6 Celil (WBS-9.1). -->

| Field | Description |
|---|---|
| **Use case ID** | UC-03 |
| **Use case name** | Plan a trip route (critical) |
| **Goal / Purpose** | A traveler gets a feasible, explained day-by-day route |
| **Actor(s)** | UT-02 — Traveler (primary); UT-05 — LLM provider, UT-06 — Routing service (through UC-08) |
| **Related Project Plan task(s)** | T-03 (WBS-3.1, WBS-3.2), T-04 (WBS-4.2 to WBS-4.4); T-05 through UC-08 |
| **Related functional requirement(s)** | FR-18 to FR-29, FR-64; FR-30 to FR-43 through UC-08 |

**Pre-condition(s):** The traveler is logged in, and the database contains active places.

**Main success flow:**
1. **Actor:** Fills in "New trip" and submits (FR-18).
2. **System:** Checks the request (FR-19), shows progress and blocks a second submit (FR-21).
3. **System:** Selects candidate places (FR-22, FR-23).
4. **System:** Has the LLM order and explain candidates, without personal data, and checks the answer (FR-24, FR-25).
5. **System:** Validates and repairs the route (includes UC-08).
6. **System:** Stores the draft, deletes drafts unchanged for 7 days and shows the route (FR-27, FR-64; UC-04).

**Alternative flows:**
- **A1 — Invalid request (step 2):** Names each invalid field, keeping the values (FR-20); back to step 1.
- **A2 — Under 30 matches (step 3):** Uses all of them (FR-22).
- **A3 — Fewer matches than days (step 3):** No route; suggests more interests or fewer days; back to step 1.
- **A4 — Invalid LLM answer (step 4):** Retries at most twice (FR-25), then as A6.
- **A5 — Provider fails (step 4):** Uses the fallback provider (FR-26).
- **A6 — No usable answer (step 4):** Orders candidates itself, without explanations, and says so (FR-26).
- **A7 — Daily limit (step 2; Should):** Says when planning is possible again (FR-29); ends.

**Exception / error flows:**
- **E1 — Unexpected error (steps 3–6):** Readable message, values kept, no draft (NFR-05).
- **E2 — Login expired (step 2):** As UC-02 A3, then sent again.

**Post-condition(s):** The traveler owns a draft built only from candidates, and every LLM call is recorded (FR-28); A1, A3, A7 and E1 create no route.

#### 3.4.5 UC-04 — View route and map

<!-- Hikmet -->

| Field | Description |
|---|---|
| **Use case ID** | UC-04 |
| **Use case name** | View route and map |
| **Goal / Purpose** | A traveler sees what to do each day, when, where and at what cost |
| **Actor(s)** | UT-02 — Traveler (primary); UT-09 — Map tile server (secondary) |
| **Related Project Plan task(s)** | T-08 (WBS-8.1, WBS-8.2) |
| **Related functional requirement(s)** | FR-54, FR-55, FR-56, FR-57, FR-58, FR-60 |

**Pre-condition(s):** The logged-in traveler opens a route they own (from UC-03, UC-05, UC-06 or UC-07).

**Main success flow:**
1. **System:** Shows day 1: totals, remaining budget, and stops with times, legs, costs, explanations and warnings as text (FR-54, FR-58).
2. **System:** Maps the day's visits in order, with the accommodation and the OpenStreetMap credit (FR-56, FR-57).
3. **Actor:** Selects another day or a stop.
4. **System:** Shows that day, or the visit's details (FR-55).

**Alternative flows:**
- **A1 — Inactive place (step 1):** The stop says it is not available (FR-60).
- **A2 — No map tiles (step 2):** The list stays usable.
- **A3 — Phone (step 1):** List and map are stacked (NFR-19).

**Exception / error flows:**
- **E1 — Not found or not owned (step 1):** "Route not found" (FR-15).
- **E2 — Not logged in (step 1):** Login (UC-02), then the route.

**Post-condition(s):** The traveler has seen the route; no data has changed.

#### 3.4.6 UC-05 — Edit route in natural language

<!-- İbrahim (WBS-6.1, WBS-6.2); Hikmet checks the UI steps (WBS-6.3). -->

| Field | Description |
|---|---|
| **Use case ID** | UC-05 |
| **Use case name** | Edit route in natural language |
| **Goal / Purpose** | A traveler changes the route by typing a sentence |
| **Actor(s)** | UT-02 — Traveler (primary); UT-05 — LLM provider; UT-06 — Routing service (through UC-08) |
| **Related Project Plan task(s)** | T-06 (WBS-6.1 to WBS-6.3) |
| **Related functional requirement(s)** | FR-23, FR-43 to FR-49, FR-63 |

**Pre-condition(s):** Route open at its current version.

**Main success flow:**
1. **Actor:** Types a change, e.g. "Remove Galata Tower".
2. **System:** Masks contact data; parses supported changes.
3. **System:** Applies and keeps them; replans and validates (UC-08).
4. **System:** Stores a new version; shows a change summary.

**Alternative flows:**
- **A1 — Unclear (step 2):** Asks; the answer returns with it.
- **A2 — Unsupported (step 2):** Lists the supported changes.
- **A3 — Unknown place (step 2):** Offers the place search.
- **A4 — Days outside 1–7 (step 2):** Says 1–7 days.
- **A5 — Budget below estimates (step 3):** Applies it and warns.
- **A6 — Turkish (step 2):** Handled like English.

**Exception / error flows:**
- **E1 — Stale version (step 4):** Nothing stored; asks to reload.
- **E2 — No LLM provider (step 2):** Points to manual editing.

**Post-condition(s):** Changes stored as a new version; otherwise none.

#### 3.4.7 UC-06 — Edit route manually

<!-- Celil (WBS-7.1) and Hikmet (WBS-7.2). Drafted by Celil; Hikmet checks the UI steps. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Edit route manually |
| **Goal / Purpose** | A traveler changes visits as they want and sees the consequences |
| **Actor(s)** | UT-02 — Traveler (primary); UT-06 — Routing service (through UC-08) |
| **Related Project Plan task(s)** | T-07 (WBS-7.1, WBS-7.2) |
| **Related functional requirement(s)** | FR-43, FR-50, FR-51, FR-52, FR-53, FR-63 |

**Pre-condition(s):** The route is open at its current version.

**Main success flow:**
1. **Actor:** Removes a visit, moves one up or down, or adds a place found by name or category to a day.
2. **System:** Recalculates times, meals, totals and warnings in the traveler's order (UC-08).
3. **System:** Stores a new version; shows the day and map.

**Alternative flows:**
- **A1 — Closed visit or overloaded day (step 2):** Warns on that stop or day; the change stays.
- **A2 — No search result (step 1):** Says so; search again or cancel.
- **A3 — First or last visit (step 1):** The first visit's "Move up" and the last visit's "Move down" are disabled.
- **A4 — Last visit of a day (step 1):** Removal is disabled and refused by the API; a hint suggests a text edit to change the number of days.

**Exception / error flows:**
- **E1 — Route changed elsewhere (step 3):** Nothing stored; asks to reload.
- **E2 — Routing service down (step 2):** New legs use marked straight-line estimates (FR-32).

**Post-condition(s):** A new version in the traveler's order; later regenerations keep added places and omit removed ones.

#### 3.4.8 UC-07 — Save and manage routes

<!-- Celil (WBS-9.1) and Hikmet (WBS-9.2). Drafted by Celil; Hikmet checks the UI steps. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Save and manage routes |
| **Goal / Purpose** | A traveler keeps routes and later finds, renames or deletes them |
| **Actor(s)** | UT-02 — Traveler (primary) |
| **Related Project Plan task(s)** | T-09 (WBS-9.1, WBS-9.2) |
| **Related functional requirement(s)** | FR-15, FR-59, FR-60, FR-61, FR-62, FR-63, FR-64 |

**Pre-condition(s):** The traveler is logged in.

**Main success flow:**
1. **Actor:** Saves the open draft with a title.
2. **System:** Checks 1–200 characters and saves it.
3. **Actor:** Opens "My routes".
4. **System:** Lists saved routes (most recently changed first) and drafts separately; a chosen route opens as stored, flagging inactive places (UC-04).

**Alternative flows:**
- **A1 — Invalid title (step 2):** Asks for 1–200 characters; back to step 1.
- **A2 — No saved routes (step 4):** Empty list linking to "New trip".
- **A3 — Rename (step 4; Should):** Checks the title as in step 2, saves it and shows the list again.
- **A4 — Delete (step 4; Should):** On confirmation, deletes the route and its stops and shows the list again; cancelling changes nothing.
- **A5 — Saved route open (step 1):** Edits are stored automatically.

**Exception / error flows:**
- **E1 — Route changed elsewhere (step 2, A3, A4):** Nothing stored; asks to reload.
- **E2 — Another user's route (step 4):** "Route not found".

**Post-condition(s):** A1, a cancelled A4 and E1 change nothing; saved routes stay until deleted.

#### 3.4.9 UC-08 — Validate and repair route

<!-- Mustafa (WBS-5.1 to WBS-5.3). -->

| Field | Description |
|---|---|
| **Use case ID** | UC-08 |
| **Use case name** | Validate and repair route |
| **Goal / Purpose** | Every route shown is checked and, where possible, repaired |
| **Actor(s)** | None (included by UC-03, UC-05, UC-06); UT-06 — Routing service, UT-05 — LLM provider (secondary) |
| **Related Project Plan task(s)** | T-05 (WBS-5.1 to WBS-5.3) |
| **Related functional requirement(s)** | FR-30 to FR-42 |

**Pre-condition(s):** An ordered route with its trip values and stored edits.

**Main success flow:**
1. **System:** Gets each leg's time, stored or from the routing service, and its mode (FR-31, FR-33).
2. **System:** Places the meal breaks and times every day (FR-30, FR-37).
3. **System:** Checks hours, costs, load and day window (FR-34 to FR-36).
4. **System:** For a generated or text-edited route, reorders and repairs within BR-12's time, then records the warnings (FR-38 to FR-42).

**Alternative flows:**
- **A1 — Routing service down (step 1):** Straight-line estimates, marked (FR-32).
- **A2 — Manual edit (step 4):** No repair; problems stay as warnings (FR-53).
- **A3 — Not repairable (step 4):** The best route is kept with warnings (FR-40, FR-41).

**Exception / error flows:**
- **E1 — Database unavailable (steps 1–3):** The including use case fails; the stored route is unchanged (NFR-05).

**Post-condition(s):** Times, meals, totals and warnings agree; fixtures with a feasible route end without violations.

#### 3.4.10 UC-09 — Collect and load place data

<!-- Deniz. FR-06 and the post-condition change if CR-01 (#61) is approved. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-09 |
| **Use case name** | Collect and load place data |
| **Goal / Purpose** | Refresh the Istanbul place database idempotently from open sources |
| **Actor(s)** | UT-04 — Data maintainer (primary); UT-07 — Overpass, Wikidata (secondary) |
| **Related Project Plan task(s)** | T-01 (WBS-1.1, WBS-1.2) |
| **Related functional requirement(s)** | FR-01, FR-02, FR-04, FR-06, FR-65 |

**Pre-condition(s):** Migrations applied; maintainer has DB credentials and network access.

**Main success flow:**
1. **Actor:** Runs collection, cleaning and loading for eight categories.
2. **System:** Fetches Overpass/Wikidata snapshots and writes a completeness report.
3. **System:** Filters to Istanbul, deduplicates Wikidata IDs and normalizes fields.
4. **System:** Upserts places, applies defaults (FR-04), deactivates missing places in complete categories (FR-06), keeps admin deactivations (FR-65) and prints counts.

**Alternative flows:**
- **A1 — Cached fallback (step 2):** Marks categories incomplete and skips deactivation (FR-06).
- **A2 — Rejected record or missing report (step 4):** Skips deactivation for affected categories or all when report is absent (FR-06).
- **A3 — Identical reload (step 4):** No duplicates; counts unchanged (FR-06).

**Exception / error flows:**
- **E1 — Database unavailable (step 4):** Rolls back with an error; rows unchanged.

**Post-condition(s):** ≥ 300 active places across eight categories (FR-02), incomplete/admin states preserved (FR-06, FR-65), counts reported.

#### 3.4.11 UC-10 — Verify place hours and fees

<!-- Deniz -->

| Field | Description |
|---|---|
| **Use case ID** | UC-10 |
| **Use case name** | Verify place hours and fees |
| **Goal / Purpose** | Verify top-100 hours/fees from official sources and flag live drift |
| **Actor(s)** | UT-04 — Data maintainer (primary); UT-08 — Google Places API (secondary) |
| **Related Project Plan task(s)** | T-01 (WBS-1.3, WBS-1.4) |
| **Related functional requirement(s)** | FR-03, FR-05, FR-07 |

**Pre-condition(s):** Places loaded (UC-09); top-100 places and active museums identified.

**Main success flow:**
1. **Actor:** Enters official hours (seasons, last entry) and fees with URLs/dates into the manual file and reloads (UC-09).
2. **System:** Stores verified data with sources and dual `foreign`/`citizen` museum fees (FR-03, FR-05).
3. **Actor:** Runs the Google Places check on selected places (FR-07).
4. **System:** Lists differing hours or closures without storing Google data (NFR-30).

**Alternative flows:**
- **A1 — Unpublished museum fee (step 1):** Sets positive `synthetic` dual fees without URL (FR-05).
- **A2 — Google quota reached (step 3):** Stops cleanly and lists unchecked places.
- **A3 — Permanent closure (step 1 or 4):** Marks inactive in overrides or notifies admin (UC-11).

**Exception / error flows:**
- **E1 — Missing URL or date (step 2):** Rejects the entry and reports its key.

**Post-condition(s):** Top-100 places have verified hours and checked/`synthetic`/`unknown` fees; all active museums have dual fees; no Google data stored.

#### 3.4.12 UC-11 — Administer places and LLM usage

<!-- Celil. A1 and the post-condition follow CR-01 (#61), approved by the PO on 21 Nov. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-11 |
| **Use case name** | Administer places and LLM usage |
| **Goal / Purpose** | An administrator takes a closed place out of planning and checks the free-tier usage |
| **Actor(s)** | UT-03 — Administrator (primary) |
| **Related Project Plan task(s)** | T-02 (WBS-2.2); supports T-01 and T-11 |
| **Related functional requirement(s)** | FR-16, FR-60, FR-65, FR-66 |

**Pre-condition(s):** The administrator is logged in with the role `admin` (BR-08).

**Main success flow:**
1. **Actor:** Finds a place by name on the API documentation page (no admin screens) and deactivates it.
2. **System:** Drops it from candidates and search; routes with it warn when opened (FR-65, FR-60).
3. **Actor:** Opens the LLM usage summary (Could, FR-66).
4. **System:** Shows daily request counts by provider and outcome, with token totals.

**Alternative flows:**
- **A1 — Reactivate (step 1):** Picks the place from the administrator-deactivated list (Q-48) and reactivates it; it is offered again.
- **A2 — No LLM requests (step 4):** Shows zeros.

**Exception / error flows:**
- **E1 — Logged-in non-administrator (step 1 or 3):** HTTP 403 (FR-16).

**Post-condition(s):** The place's state is as chosen, and later data loads keep a deactivation (FR-65); no personal data is shown.

#### 3.4.14 UC-13 — Use transit or traffic times (optional)

<!-- Mustafa (WBS-13.1) -->

#### 3.4.15 UC-14 — Get a museum card suggestion (optional)

<!-- Deniz and İbrahim (WBS-14.1). Q-33 answered by the TA on #18. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-14 |
| **Use case name** | Get a museum card suggestion |
| **Goal / Purpose** | Apply the cheaper of single tickets or a museum card in the budget check and explain savings |
| **Actor(s)** | No primary actor (extends UC-08 step 3); UT-05 — LLM provider (secondary, wording only) |
| **Related Project Plan task(s)** | T-14 (WBS-14.1) |
| **Related functional requirement(s)** | FR-05, FR-70 |

**Pre-condition(s):** Route includes ≥ 2 museums covered by a stored museum card.

**Main success flow:**
1. **System:** Sums covered museums' single-ticket fees for the route's visitor type.
2. **System:** Compares the sum with the card price in validation and uses the cheaper total in the budget check.
3. **System:** Passes the computed figures to the LLM only to word a short savings note.

**Alternative flows:**
- **A1 — Single tickets cheaper (step 2):** Keeps single tickets and notes the card costs more.
- **A2 — LLM unavailable (step 3):** Shows a fixed sentence with the computed numbers.

**Exception / error flows:**
- **E1 — Card data missing (step 1):** Skips comparison and uses single tickets.

**Post-condition(s):** Budget check uses the cheaper option with a validation-computed savings note.

---

## 4. User Interface Model

<!-- Owner: Hikmet · Reviewer: Celil · Budget: 900 words. Screen list fixed on #64 (24 Nov).
Mock-ups: docs/images/ui/ (HTML sources in docs/images/ui/src/, rendered at 375 px, UI-03 also at 1366 px). -->

Eight screens cover every user-facing Plan activity, drawn at phone width (US-07, US-18); UI-03 also at desktop width. UI-02 is a screenshot of the built form; the others are mock-ups in the same design. Loading, error, limit and conflict states appear inside the screens. Optional reviews would appear in UI-04, transit times and the museum card in UI-03. Administrators have no screens (FR-65, FR-66 are API-only).

| Screen ID | Screen name | User story ID(s) | Project Plan component(s) | Related requirement or use case ID(s) |
|---|---|---|---|---|
| UI-01 | Log in / Register | US-05, US-07 | WBS-2.3, D-05 | FR-08–FR-12; UC-01, UC-02 |
| UI-02 | Trip request form | US-08, US-09 | WBS-3.1, WBS-3.2, WBS-8.2 (map picker), D-05 | FR-18–FR-21, FR-29; UC-03 |
| UI-03 | Route view: days and map | US-11–US-15, US-21, US-22 | WBS-8.1, WBS-8.2, D-05 | FR-31, FR-33–FR-37, FR-54, FR-56–FR-58; UC-04 |
| UI-04 | Stop details | US-21 | WBS-8.1, D-05 | FR-55, FR-57; UC-04 |
| UI-05 | Natural-language edit | US-16–US-18 | WBS-6.3, D-05 | FR-44–FR-49, FR-63; UC-05 |
| UI-06 | Manual edit and place search | US-19, US-20 | WBS-7.2, D-05 | FR-50–FR-53, FR-63; UC-06 |
| UI-07 | Save route and My routes | US-23, US-24 | WBS-9.1, WBS-9.2, D-05 | FR-59–FR-62; UC-07 |
| UI-08 | Account | US-05 | WBS-2.3, D-05 | FR-13, FR-17; UC-02 |

### 4.1 UI-01 — Log in / Register

![UI-01 Log in / Register](images/ui/ui-01-login.png)

- **Users and purpose:** guests (UT-01) log in or register.
- **Components:** "Log in" and "Register" tabs; e-mail and password fields; on "Register", the password rules (NFR-08, NFR-09) and the privacy notice.
- **Navigation:** returns to the page that needed the login, otherwise to UI-07 (login) or UI-02 (registration).
- **States:** one message for a wrong address or password (FR-12); each invalid field named (FR-10); after 10 failures, when to try again (NFR-11).

### 4.2 UI-02 — Trip request form

![UI-02 Trip request form](images/ui/ui-02-trip-form.png)

- **Users and purpose:** travelers describe a trip in one form.
- **Components:** date, day stepper (1–7), budget with what it covers (BR-05), budget level, pace, visitor type, interests, accommodation map picker, and a trip summary with "Plan my trip".
- **Navigation:** "New trip" from the header or UI-07; the generated route opens in UI-03.
- **States:** each invalid field shows its message and the values stay (FR-19, FR-20); progress and a disabled button while generating (FR-21); the daily limit says when planning is possible again (FR-29).

### 4.3 UI-03 — Route view: days and map

![UI-03 Route view on a phone](images/ui/ui-03-route.png)

![UI-03 Route view on a desktop](images/ui/ui-03-route-desktop.png)

- **Users and purpose:** travelers follow their route.
- **Components:** title and status; day tabs; day cost, travel time and remaining budget; map with numbered visits, the accommodation and the OpenStreetMap credit; stops with times, legs ("estimated" where so), costs, reasons and warnings.
- **Navigation:** a stop opens UI-04, "Edit stops" UI-06, "Edit by text" UI-05, "Save" UI-07.
- **States:** what the automatic repair changed; a route ordered without explanations after an LLM failure (FR-26); a place no longer available (FR-60); map unavailable; "Route not found".

### 4.4 UI-04 — Stop details

![UI-04 Stop details](images/ui/ui-04-stop-details.png)

- **Users and purpose:** travelers check the facts behind a visit.
- **Components:** address, website, hours on the visit date with status and source, planned cost, current fee with its source or "synthetic", and the OpenStreetMap credit.
- **Navigation:** a sheet opened from a stop in UI-03; closing returns there.
- **States:** default or unknown hours show "Check the opening hours before you go"; a planned cost that differs from today's fee shows both.

### 4.5 UI-05 — Natural-language edit

![UI-05 Natural-language edit](images/ui/ui-05-text-edit.png)

- **Users and purpose:** travelers change the route in an English or Turkish sentence.
- **Components:** the conversation, with a summary of each change (FR-48); a text box with a note not to type personal data (NFR-15); edits left today.
- **Navigation:** "Edit by text" in UI-03; the updated route shows in UI-03.
- **States:** a clarification question with choices, route unchanged (FR-46); the supported changes for an unsupported request; the daily limit (FR-29); a reload request after a change elsewhere (FR-63).

### 4.6 UI-06 — Manual edit and place search

![UI-06 Manual edit and place search](images/ui/ui-06-manual-edit.png)

- **Users and purpose:** travelers adjust a day by hand.
- **Components:** visits with "Move up", "Move down" and "Remove"; an "Add a place" search by name or category.
- **Navigation:** "Edit stops" in UI-03; "Done" returns there.
- **States:** the first visit cannot move up, the last cannot move down, and a day's last visit cannot be removed (FR-50); warnings appear but the traveler's order stays (FR-53); no search result; a reload request (FR-63).

### 4.7 UI-07 — Save route and My routes

![UI-07 Save route and My routes](images/ui/ui-07-my-routes.png)

- **Users and purpose:** travelers keep and organise their routes.
- **Components:** a "Save route" sheet with a title; saved routes, most recently changed first, and drafts with the 7-day note; "Open", "Rename", "Delete".
- **Navigation:** "Save" in UI-03; "My routes" from the header and after a login; "Open" leads to UI-03.
- **States:** deleting asks for confirmation; an empty list links to "New trip"; a route with an inactive place is marked.

### 4.8 UI-08 — Account

![UI-08 Account](images/ui/ui-08-account.png)

- **Users and purpose:** travelers and administrators manage their session and account.
- **Components:** the logged-in address and role; "Log out"; "Delete account" with password confirmation, for travelers only (BR-08).
- **Navigation:** the avatar in the header; logging out or deleting the account leads to UI-01.
- **States:** a wrong password deletes nothing; the page says that all routes are deleted and that this cannot be undone.

---

## 5. Flow Diagrams

### 5.1 General Data Model

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 500 words. ER diagram of the 11 tables in
docs/design/DatabaseSchema.md (v1.4 once #60 is merged): entities, keys, cardinality, optionality and
business rules. Name the notation in the text. The full data dictionary stays in DatabaseSchema.md.
Source: images/er/data-model.drawio (draw.io); PNG exported at 300% zoom. It shows v1.4:
places.deactivated_by_admin_at comes with #60 (migration 0004), which must be on main before the release. -->

![General data model in Bachman notation](images/er/data-model.png)

The diagram uses **Bachman notation**. Primary keys are `id`, except `categories` (`code`), the two link tables (both foreign keys) and `travel_times` (origin, destination and mode); `DatabaseSchema.md` (v1.4) is the data dictionary.

| Entity | Purpose | Significant attributes (FK = foreign key) |
|---|---|---|
| `categories` | The eight place types and their defaults | `default_visit_minutes`, `default_fee_try`, `default_opening_hours` |
| `places` | Istanbul places for planning | `category_code` (FK), `location` (PostGIS point), `popularity_score`, `hours_status`, `fee_status`, `is_active`, `deactivated_by_admin_at` |
| `place_extra_categories` | Further categories of a place | `place_id`, `category_code` (both FK) |
| `place_opening_hours` | Weekly opening intervals | `place_id` (FK), `weekday`, `opens_minute`, `closes_minute`, `last_entry_minute`, `valid_from`, `valid_to` |
| `place_fees` | Fee per visitor type | `place_id` (FK), `visitor_type`, `amount`, `currency`, `is_synthetic`, `source_url` |
| `users` | Accounts and their daily usage | `email` (unique), `password_hash`, `role`, the day's generation and text-edit counts (FR-29) |
| `routes` | Draft and saved routes with their trip request | `user_id` (FK), `status`, `start_date`, `day_count`, `budget_try`, `constraints`, `warnings`, `version` |
| `route_interests` | Interests chosen for a route | `route_id`, `category_code` (both FK) |
| `route_stops` | Visits and meal breaks per day | `route_id` (FK), `place_id` (FK), `day_number`, `position`, `arrival_minute`, `cost_try` |
| `travel_times` | Cached routing-service results | `origin_place_id`, `destination_place_id` (both FK), `mode`, `duration_seconds`, `source` |
| `llm_calls` | One row per LLM request | `route_id` (FK), `purpose`, `provider`, `outcome`, token counts |

Every place has exactly one main category, and a category classifies zero or more places; extra categories and route interests are many-to-many links with composite keys (a place has zero or more extra categories, a route zero or more interests, though FR-19 requires one). Opening intervals and fees belong to exactly one place, cached travel times to two (origin and destination); a place has zero or more of each, and missing hours and fees take its main category's defaults or stay unknown (FR-04). A user owns zero or more routes, each with exactly one owner and deleted with the account (FR-17). A route has zero or more stops, each in exactly one route; a stop visits at most one place (none for a meal break), and a place is in zero or more stops. An LLM call belongs to at most one route, none when generation failed or the route was deleted, and stores no prompt or answer (FR-28). The database also enforces these rules: `role` is `traveler` or `admin`, a saved route needs a title, a deactivated place stays referenced by existing routes, and `deactivated_by_admin_at` is set only on an inactive place (FR-65). Each route change increments `version`, and a stale edit gets 409 from the API (FR-63).

### 5.2 Important Data Considerations

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 300 words. One row per exchange, EI-01 to EI-07 (see #64). -->

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|
| Browser ↔ API | REST/JSON over HTTPS; OpenAPI from the Pydantic models; JWT bearer token | One contract for frontend and tests; stateless sessions | 422 names the invalid field (FR-10, FR-19); 60-minute tokens (FR-11); stale `version` gets 409 (FR-63) |
| API ↔ LLM (EI-01, EI-02) | LiteLLM: Gemini, Groq as fallback; JSON parsed into Pydantic models | One client with fallback (FR-26) | Candidate IDs only, 1–13 visits a day, at most two retries (FR-25); no account data or accommodation (NFR-15) |
| API ↔ OpenRouteService (EI-03) | Matrix API v2; cached in `travel_times` | 500 free requests a day | Returned times reused per pair, direction and mode, straight-line estimates asked again (FR-31); failures give marked straight-line estimates (FR-32, NFR-04) |
| Place data (EI-04, EI-05) | Overpass and Wikidata JSON, `verified_places.json`; idempotent loader | Repeatable loads from versioned files | Coverage report, Istanbul boundary, unique Wikidata IDs, sourced verified data (FR-01, FR-03, FR-06) |
| Google Places (EI-06) | On-demand lookups for the maintainer's check (FR-07) | Project policy, stricter than Google's terms | Nothing stored or shown to travelers (NFR-30) |
| Map tiles (EI-07) | OpenStreetMap tiles via Leaflet | Open data | Attribution, no prefetching, configurable address (FR-57, NFR-29) |
| Data types | `geography(Point, 4326)` in the database, `lat`/`lon` in JSON; GeoJSON boundary; amounts as decimal strings (`"12.50"`); `YYYY-MM-DD` dates | Exact values end to end | Two-decimal lira, Istanbul time (NFR-28) |

The frontend, route engine and LLM layer share data contracts; an LLM answer that breaks them or names a place outside the candidates is rejected (FR-25).

### 5.3 Data Flow Diagrams

<!-- Budget: 700 words for 5.3.1 to 5.3.3. One DFD notation (Gane & Sarson or Yourdon & Coad), named
in the text. Explain every external entity, process, data store and named flow. Each Level 2 diagram
balances with its parent. Level 1 process and store names are fixed by Tue 24 Nov. -->

The diagrams use **Gane & Sarson** notation. Bullets separate flows that share an arrow, and an extra line next to a store's ID marks a store drawn twice.

#### 5.3.1 Level 0

<!-- Owner: Celil · Reviewer: Mustafa. Source: images/dfd/level-0.drawio (draw.io); PNG exported at 300% zoom. -->

![DFD Level 0](images/dfd/level-0.png)

Level 0 shows Rotala as one process with the nine actors of §3.1 (the optional UT-10 is not drawn). Guests trade credentials for a token or an error; travelers send trip, edit, route and account-deletion requests and get notices, edit replies and route views; the administrator exchanges admin requests and replies; the data maintainer sends collection commands, verified top-100 hours and fees and verification requests, and gets load summaries and discrepancy lists. The LLM provider answers route, edit and correction prompts with itineraries, parsed changes and corrected itineraries; the routing service, tile server, place data sources and Google Places supply travel times, tiles, raw place data, and live hours and business status. Level 1 has the same boundary flows and defines the grouped ones.

#### 5.3.2 Level 1

<!-- Owner: Celil · Reviewer: Mustafa. Source: images/dfd/level-1.drawio (draw.io); PNG exported at 300% zoom.
Process, store and flow names proposed on 24 Nov (#64): each Level 2 diagram uses the names of the flows that cross
its parent process and starts from images/dfd/level-2-template.drawio. -->

![DFD Level 1](images/dfd/level-1.png)

Level 1 has seven processes: 1.0 loads and verifies places (UC-09, UC-10), 2.0 plans a draft route (UC-03), 3.0 applies text and manual edits (UC-05, UC-06), 4.0 validates and repairs the routes of both (UC-08), 5.0 shows, saves and lists the routes in D2 (UC-04, UC-07), 6.0 handles accounts (UC-01, UC-02), and 7.0 administers places and LLM usage (UC-11). After a manual edit 4.0 only reports warnings (FR-53); otherwise it repairs a route that fails its checks, with at most two LLM corrections (FR-39).

D1 to D5 hold the eleven tables of §5.1 (D1 the five place tables; D2 `routes`, `route_interests` and `route_stops`; D3 `users`; D4 `travel_times`; D5 `llm_calls`). Grouped flows: *credentials* are registration or login details; an *edit request* is a versioned text edit, manual change or place search, answered by an *edit reply*: a clarification question, place matches, a change summary or a conflict or limit notice; a *route request* opens, lists, saves, renames or deletes routes; an *admin request* searches places, lists deactivated ones, changes a status or asks for LLM usage. A *planning notice* is a field error, the daily limit or too few places; an *edited itinerary* carries its edit kind; *daily usage* is the traveler's generations and text edits that Istanbul day, read to refuse a request over the limit and counted when the LLM is first asked (FR-29). Route prompts carry only candidates and trip values, edit prompts the traveler's text with e-mail addresses and phone numbers masked, and none the e-mail address, account identity or accommodation (NFR-15). Checks against D3 that keep each traveler to their own routes (FR-14 to FR-17) are not drawn.

#### 5.3.3 Level 2

<!-- Route planning: Deniz (candidate selection), İbrahim (LLM), Mustafa (validation, travel times, repair).
Place data loading: Deniz. Route editing, if the budget allows: İbrahim and Mustafa.
Reviewers: Deniz ↔ İbrahim, Mustafa → Celil. -->
<!-- Note: Parent process numbers and store IDs (`P1`, `P2`, `D1 Places`, `D2 Routes`) align with §5.3.2 Level 1 once fixed on Tue 24 Nov. -->

##### Level 2 — 1.0 Manage place data

<!-- Owner: Deniz · Reviewer: İbrahim. Source: images/dfd/level-2-place-data.drawio (PNG at 300% zoom, border 10). -->

![DFD Level 2 of 1.0 Manage place data](images/dfd/level-2-place-data.png)

Level 2 decomposes **1.0 Manage place data** (UC-09, UC-10) in balance with Level 1 across UT-04, UT-07, UT-08 and D1. **1.1** queries UT-07 and passes *raw places & coverage report* to **1.2**, which cleans, overlays verified top-100 data and museum fees (FR-03, FR-05) and emits *cleaned places & completeness flags*. **1.3** reads *category defaults & admin-deactivation flags* from D1, upserts places while preserving incomplete/admin states (FR-04, FR-06, FR-65) and returns *load & coverage summary*. **1.4** compares *stored top-place hours* against UT-08 and outputs *hours discrepancy list* without storing Google data (FR-07, NFR-30).

##### Level 2 — 2.0 Plan route

<!-- Shared diagram, source images/dfd/level-2-plan-route.drawio (PNG at 300% zoom, border 10). Celil drew 2.1 and 2.4;
Deniz added 2.2 and D1 (Active places from D1, Planning notice to UT-02, Candidates and Trip values to 2.3).
İbrahim adds 2.3 (Route prompt to UT-05, Proposed itinerary from it, LLM call record to D5, Draft itinerary and Candidates
to 4.0) using the names agreed on #64, re-exports the PNG and adds one sentence on the balance with Level 1. -->

![DFD Level 2 of 2.0 Plan route](images/dfd/level-2-plan-route.png)

**2.1 Check trip request** checks the *trip request* (FR-19) and the traveler's *daily usage* from D3 (FR-29); errors and the daily limit return as a *planning notice*, and a valid request goes on as the *checked trip request*. **2.2 Select candidate places** reads *active places* from D1, filters and ranks candidates per FR-22 and FR-23, and returns a *planning notice* if too few qualify or sends *candidates* and *trip values* to 2.3. **2.3 Generate draft itinerary** adds the request to the *daily usage* in D3, sends the *route prompt* (no personal data) to UT-05, checks the *proposed itinerary* (FR-24, FR-25, BR-12), writes each *LLM call record* to D5 (FR-28) and passes the *draft itinerary* and *candidates* to 4.0. **2.4 Store draft route** writes the *checked route* from 4.0 to D2 as a *draft route* and sends the *expired-draft deletion* (FR-27, FR-64).

##### Level 2 — 4.0 Validate and repair route

<!-- Owner: Mustafa · Reviewer: Celil. Source: images/dfd/level-2-validate-route.drawio (PNG at 300% zoom, border 10).
Exported and tidied by Celil (orthogonal lines, no label overlaps; same boxes, names and flows). -->

![DFD Level 2 of 4.0 Validate and repair route](images/dfd/level-2-validate-route.png)

**4.1 Get travel times** reads *cached travel times* from D4, sends a *travel time request* to UT-06 for missing pairs and stores *new travel times* (FR-31, FR-32). **4.2 Build timeline** adds modes, meals and times; **4.3 Check route** applies hours, fees and load (FR-30, FR-33–FR-37). A manual edit returns the *checked route* with warnings only; otherwise **4.4 Repair route** uses the *candidates* and a *correction prompt* to UT-05, logs to D5 and loops through 4.1 (FR-38–FR-41).
