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
| **Document version** | 0.1 (draft) |

---

## Change Log

<!-- Owner: Hikmet. One row per change since requirements-spec-v1.0: §4 and §5 added, §1–3 condensed,
answers applied (Q-29, Q-33, Q-34/Q-48 through CR-01 if approved, Q-37, later answered questions). -->

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-11-20 | Celil Aslan (with Claude) | All | Added | Skeleton: the template's headings and the cover page (#64) |
| 0.2 | 2026-11-21 | Deniz İnan Doğan (with Gemini) | §2.1, §3.2, §3.4, §5.3.3 | Added | Condensed place-data, candidate-selection and museum-card items (FR-01–FR-07, FR-22, FR-23, FR-70; SC-06, SC-09; US-01–US-04, US-10, US-27; UC-09, UC-10, UC-14 with CR-01 and Q-33) and Level 2 DFDs (#64) |
| 0.3 | 2026-11-24 | Celil Aslan (with Claude) | §5.3 | Added | Notation of the data flow diagrams, Level 0 and Level 1, and a Level 2 template (draw.io sources and PNGs in `docs/images/dfd/`); Level 1 process, store and flow names proposed (#64) |
| 0.4 | 2026-11-25 | Celil Aslan (with Claude) | §5.1, §5.2 | Added | ER diagram of the eleven tables in the course's Bachman notation (draw.io source in `docs/images/er/`), entity table and relationship rules; data-exchange table for EI-01 to EI-07 and the shared data types (#64) |
| 0.5 | 2026-11-25 | Celil Aslan (with Claude) | §2.1, §3.2, §3.4, §5.3.3 | Added | Condensed account, trip request, manual edit, saved route, administration and review items; FR-65, SC-07 and UC-11 follow CR-01 (#61); steps 2.1 and 2.4 of the shared Level 2 of 2.0 (#64) |

---

## 1. Introduction

<!-- Owner: Hikmet · Reviewer: Celil. -->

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
| FR-01 | T-01 (WBS-1.2) | D-01 | The system **shall** store each place's local and optional English name, main and extra categories, Istanbul coordinates, visit duration, weekly opening hours (with optional season dates and last entry), visitor-type fees, and hours/fee status and source. | Must | Schema and loader integration tests (`@SC-06`) |
| FR-02 | T-01 (WBS-1.1, WBS-1.2) | D-01 | The place database **shall** contain at least 300 active Istanbul places with at least one active place in each of the eight categories (museum, palace, historic site, place of worship, viewpoint, park, market, other attraction). | Must | Database query and collector coverage report (`@SC-06`) |
| FR-03 | T-01 (WBS-1.3) | D-01 | For the top 100 places (ranked by Wikidata sitelinks and OSM tag completeness), the system **shall** store official-source opening hours and entry fees with source URL and check date; unpublished fees **shall** be marked `synthetic` (museums, FR-05) or `unknown`, never `verified`. | Must | Database query and 10-entry source check (`@SC-06`) |
| FR-04 | T-01 (WBS-1.2) | D-01 | When a place lacks its own opening hours or fee, the system **shall** apply its category default marked `default`, or mark it `unknown` when no default exists without treating it as closed or free. | Must | Loader and category-default tests (WBS-1.2) |
| FR-05 | T-01 (WBS-1.3), T-14 | D-01 | Every active place with main or extra category `museum` **shall** have foreign-visitor and Turkish-citizen entry fees, each marked with a source or as `synthetic` without a source URL. | Must | Database query on active museums (`@SC-06`) |
| FR-06 | T-01 (WBS-1.2) | D-01 | Re-running the data pipeline on the same data **shall not** create duplicates; a complete, successful run **shall** deactivate (not delete) missing places, **shall** skip deactivation and report any category whose run failed, used cached files or rejected records, and **shall** keep administrator-deactivated places inactive (FR-65) while reporting their count. | Must | Loader integration tests (`@SC-06`, `@SC-07`) |
| FR-07 | T-01 (WBS-1.4) | D-01 | The system **should** provide a Google Places check for selected places that lists differing opening hours or closed venues without storing Google data (NFR-30). | Should | Mocked unit test and manual top-100 check (`@SC-06`) |
| FR-08 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** let a guest register with an e-mail address and a password and then log them in. | Must | Integration, E2E (`@SC-01`) |
| FR-09 | T-02 (WBS-2.2) | D-02 | Registration **shall** always give the role `traveler`; a request with a role or any other extra field **shall** be rejected, creating no account. | Must | Integration (`@SC-01`) |
| FR-10 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** reject a registration with an invalid or already registered e-mail address (ignoring case) or a password breaking NFR-08 or NFR-09, naming each invalid field. | Must | API, E2E (`@SC-01`) |
| FR-11 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** authenticate a registered user by e-mail address and password and issue a 60-minute access token. | Must | Integration (`@SC-04`) |
| FR-12 | T-02 (WBS-2.2) | D-02 | Failed logins **shall** get identical answers for an unknown e-mail address and a wrong password. | Must | API (`@SC-04`) |
| FR-14 | T-02 (WBS-2.2) | D-02 | Creating, viewing, editing, saving or deleting a route without a valid access token **shall** be rejected (HTTP 401). | Must | Integration (`@SC-04`) |
| FR-15 | T-02 (WBS-2.2) | D-02 | The system **shall** let a traveler view and change only their own routes; another user's route **shall** be answered as not found (HTTP 404). | Must | Integration (`@SC-04`) |
| FR-16 | T-02 (WBS-2.2) | D-02 | Every administrator operation that is built (FR-65, FR-66) **shall** be allowed only to the role `admin`; other logged-in users **shall** get HTTP 403. | Must | Integration (`@SC-07`) |
| FR-17 | T-02 (WBS-2.2) | D-02, D-05 | The system **should** let a traveler delete their account after confirming the password; its routes **shall** be deleted and its tokens rejected from then on. | Should | Integration (`@SC-04`) |
| FR-18 | T-03 (WBS-3.1, WBS-3.2) | D-02, D-05 | The system **shall** let a traveler enter a trip request with city (Istanbul only), start date, 1–7 days, total budget in TL, budget level (economy, mid-range, high), pace (relaxed, normal, intensive), visitor type (foreign visitor or Turkish citizen; default foreign), at least one of the eight interests and an optional accommodation (map pin, optional name); the form **shall** say what the budget covers (BR-05). | Must | API, E2E (`@SC-01`) |
| FR-19 | T-03 (WBS-3.1) | D-02, D-05 | The system **shall** reject a trip request, naming each invalid field, for a past start date (Istanbul time), days outside 1–7, a non-positive budget, no interest, a value outside the options or an accommodation outside Istanbul. | Must | API, E2E (`@SC-05`) |
| FR-22 | T-04 (WBS-4.2) | D-01, D-03 | For a valid trip request, the system **shall** select 30–60 active candidate places matching a positively weighted chosen interest by main or extra category (or all if fewer than 30), ranked by popularity and accommodation proximity, excluding Adalar on mainland trips unless required (FR-23) or staying on the islands (with island legs flagged estimated, FR-32, FR-42); if fewer places qualify than trip days, it **shall** generate no route and suggest more interests or fewer days. | Must | Candidate integration tests (`@SC-01`, `@SC-05`) |
| FR-23 | T-04, T-06, T-07 (WBS-4.2) | D-03 | The candidate list **shall** include every active required place even outside chosen interests or beyond 60, **shall** exclude every removed place, and **shall** omit inactive required places (reported under FR-41). | Must | Candidate integration tests (`@SC-02`, `@SC-03`) |
| FR-50 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler remove a visit and **shall** reject removing the last visit of a day. | Must | API test, E2E (`@SC-03`) |
| FR-51 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler move a visit one position up or down among its day's visits; meal breaks are placed again (FR-37). | Must | Integration, E2E (`@SC-03`) |
| FR-52 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler search active places by name, ignoring case and Turkish letters, or by category, and add a found place not yet in the route to a chosen day. | Must | Integration, E2E (`@SC-03`) |
| FR-53 | T-07 (WBS-7.1) | D-02, D-04 | After a manual edit, the system **shall** keep the traveler's visits and order, only warn about problems, and treat added places as required and removed ones as removed in later regenerations. | Must | Integration (`@SC-03`) |
| FR-59 | T-09 (WBS-9.1) | D-02, D-05 | The system **shall** let a traveler save a draft with a 1–200-character title; saved routes **shall** be kept until the traveler deletes them, and later edits stored automatically. | Must | Integration (`@SC-04`) |
| FR-60 | T-09 (WBS-9.1, WBS-9.2) | D-02, D-05 | The system **shall** list a traveler's saved routes, latest change first, with title, start date, number of days and last-change date, and drafts separately with a note that drafts are deleted after 7 days without changes; an opened route **shall** show its stored stops, costs, explanations and warnings, and flag places no longer active. | Must | Integration, E2E (`@SC-04`, `@SC-07`) |
| FR-63 | T-06, T-07, T-09 (WBS-9.1) | D-02 | A change based on an older route version **shall** be rejected (HTTP 409), leaving the route unchanged and asking the traveler to reload. | Must | Integration (`@SC-04`) |
| FR-64 | T-09 (WBS-9.1) | D-02 | Each route generation by any traveler **shall** delete drafts unchanged for 7 days (BR-07), except one being changed at that moment; saved routes **shall never** be deleted automatically. | Must | Integration (`@SC-04`) |
| FR-65 | T-02 (WBS-2.2), T-01 | D-02 | The system **should** let an administrator, through an API operation without admin screens, deactivate and reactivate a place and list administrator-deactivated places; a deactivated place **shall not** be a candidate or search result, and later data loads **shall** keep it inactive until an administrator reactivates it. | Should | Integration (`@SC-07`) |
| FR-66 | T-02 (WBS-2.2), T-11 | D-02 | The system **may** let an administrator see, per day, the number of LLM requests by provider and outcome and their token totals. | Could | Integration |
| FR-67 | T-12 (WBS-12.1) | D-09 | A traveler **may** write one review per place (rating 1–5, optional text up to 1,000 characters) and change or delete only their own; anyone **may** read a place's reviews and average rating ("No reviews yet" if none); writing without a login **shall** get HTTP 401. | Could | API, E2E (`@SC-10`) |
| FR-68 | T-12 (WBS-12.1) | D-09 | The system **may** use a place's average rating when ranking candidates but **shall never** put review text into an LLM prompt. | Could | Unit test |
| FR-70 | T-14 (WBS-14.1) | D-09 | For a route with two or more museums covered by a museum card, the validation layer **may** compare visitor-type single-ticket totals against the card price, apply the cheaper option in the budget check, and pass the computed numbers to the LLM solely to word the explanation and savings. | Could | Unit and mocked-LLM tests (`@SC-09`) |

**Business rules.**

<!-- BR-01 to BR-13 in ID order. BR-06 to BR-10: Celil. BR-01 to BR-05 and BR-11 to BR-13: owner open (#64). -->

- **BR-06 Persistent edits.** Budget, category weights, walking limit, number of days, required and removed places are stored with the route for every regeneration; adding a removed place makes it required again, removing a required place makes it removed, and the latest edit wins.
- **BR-07 Drafts.** A generated route stays a draft until saved; a draft unchanged for 7 days is deleted at the next generation by any traveler, so it may stay somewhat longer.
- **BR-08 Roles.** Registration always creates a `traveler`; administrators are created by a setup command from an e-mail address and password in environment variables and removed with the same command; no account becomes an administrator through the app.
- **BR-09 Text.** Names, titles and labels have at most 200 characters, descriptions and stored explanations 1,000, LLM explanations 200 and e-mail addresses 254; required names, titles and explanations are never empty, and empty optional text is stored as null.
- **BR-10 Versions.** Every route change increases its version, and every change request carries the version it was based on (FR-63).

### 2.2 Non-functional Requirements

<!-- Owner: Mustafa · Reviewer: Celil · Budget: 600 words, with EI-01 to EI-09, C-01 to C-06 and A-01 to A-07.
NFR-01 to NFR-32. Q-29 answered: English UI only, so NFR-31 loses "(Turkish TBD, Q-29)". -->

| Requirement ID | Quality attribute | Non-functional requirement (natural language) | Applies to | Verification / measurement |
|---|---|---|---|---|

---

## 3. Use Cases

### 3.1 User Types

<!-- Owner: Hikmet (shared) · Budget: 900 words for 3.1 and 3.2 together. UT-01 to UT-10. -->

| User type ID | User type / actor | Description and responsibilities | Goals / typical actions | Related requirement ID(s) |
|---|---|---|---|---|

### 3.2 User Scenarios

#### Personas

<!-- P-01 to P-03. -->

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|

#### Scenario Narratives

<!-- SC-01 to SC-11, two or three sentences each, by the owner of the scenario's main WBS activity. -->

**SC-03 — Elena rearranges a day by hand**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-43, FR-50 to FR-53, FR-58

Elena moves the Spice Bazaar above the Archaeology Museums; Rotala keeps her order, recalculates arrivals and legs from her hotel and redraws the map, and only warns that the museum now starts after its last entry. She adds Süleymaniye Camii, found by typing "suleymaniye", and removes a stop. Each change is checked and stored at once; later text edits keep the mosque and leave the removed stop out.

**SC-04 — Elena saves her plan and uses it during the trip**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-11 to FR-15, FR-17, FR-59 to FR-64

Elena saves her draft as "Cultural Istanbul" and opens it on her phone in Istanbul with the same stops and costs, logging in again when her session expires. A change from an old laptop tab is refused with a request to reload. Drafts unchanged for a week are deleted at the next generation by any traveler, while her saved route stays until she deletes it; nobody else can open it, and deleting her account deletes her routes.

**SC-06 — Zeynep refreshes and verifies the place data**  
**Persona:** P-03 — Zeynep Arslan  
**Related requirements:** FR-01 to FR-07, FR-65

Before the demo, Zeynep runs the place collector; when Overpass times out for markets, the report marks `market` incomplete and the loader skips deactivating markets, whereas a subsequent complete reload is idempotent, deactivates a vanished viewpoint without deleting it, and keeps an administrator-deactivated museum inactive. She verifies official opening hours, last-entry times and visitor fees (with URLs and check dates) for the top 100 places and enters flagged `synthetic` citizen and foreign fees for museums without published tariffs. Finally, she runs the Google Places check, reviews three reported hour discrepancies on official sites without storing Google content, and reloads the updated file.

**SC-07 — Zeynep handles a temporary closure**  
**Persona:** P-03 — Zeynep Arslan  
**Related requirements:** FR-06, FR-16, FR-60, FR-65, FR-66

A museum closes for restoration, so Zeynep, also an administrator, deactivates it through the API: new routes and the place search skip it, Elena's saved route flags it, and the next data load keeps it inactive. She checks yesterday's LLM usage against the free quota. When Caner, a traveler, tries to deactivate a place, Rotala refuses it.

**SC-09 — A museum card for Elena (optional, T-14)**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-70

Elena's 3-day itinerary includes five museums covered by an Istanbul museum card, so Rotala's validation layer sums her foreign-visitor single tickets, finds the card cheaper, uses the card price in her budget check, and has the LLM word the savings explanation. When a shorter draft includes only two low-cost museums, Rotala keeps single tickets and states that the card would cost more.

**SC-10 — Reviews of a viewpoint (optional, T-12)**  
**Persona:** P-02 — Caner Yılmaz; P-01 — Elena Rostova  
**Related requirements:** FR-67, FR-68

Caner gives the Pierre Loti viewpoint five stars and a comment; Elena reads the reviews and the average without logging in but must log in to write one. Average ratings may rank candidates; review texts never reach the LLM.

#### User Stories Linked to the Project Plan

<!-- US-01 to US-27, one line each, by the owner of the story's WBS activity. -->

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|
| US-01 | SC-06 | WBS-1.1 | As a data maintainer, I want to collect Istanbul places across the eight categories from OpenStreetMap and Wikidata with a per-category coverage report, so that the planner has enough real places. | FR-01, FR-02 |
| US-02 | SC-06 | WBS-1.2 | As a data maintainer, I want to clean and load collected places idempotently without losing administrator deactivations, so that the database stays consistent with its sources. | FR-01, FR-04, FR-06 |
| US-03 | SC-01, SC-06 | WBS-1.3 | As a traveler, I want opening hours and fees of the most popular places verified against official sources with check dates, so that I can trust my schedule and budget. | FR-03, FR-05 |
| US-04 | SC-06 | WBS-1.4 | As a data maintainer, I want a non-persistent check listing popular places whose stored hours differ from Google Places, so that I can re-verify them before the demo. | FR-07 |
| – | – | WBS-2.1 | No user story: the database schema and migrations are internal. | FR-01 to FR-06, FR-27, FR-63, NFR-27, NFR-28 |
| US-05 | SC-01, SC-04 | WBS-2.2 | As a traveler, I want to register and log in so that only I can see and change my routes. | FR-08 to FR-12, FR-14, FR-15, FR-17 |
| US-06 | SC-07 | WBS-2.2 | As an administrator, I want to deactivate a temporarily closed place and see the daily LLM usage, so that routes avoid closed places and the team stays within the free quotas. | FR-16, FR-65, FR-66 |
| US-08 | SC-05 | WBS-3.1 | As a traveler, I want my trip request checked with a clear message for each wrong field, so that I can fix it before anything is generated. | FR-18, FR-19 |
| US-10 | SC-01, SC-02 | WBS-4.2 | As a traveler, I want routes built from active places matching my interests and near my accommodation while honouring my required and removed stops, so that each day is relevant and compact. | FR-22, FR-23 |
| US-19 | SC-03 | WBS-7.1 | As a traveler, I want my manual changes kept exactly as I made them and only warned about, so that I stay in control of my day. | FR-43, FR-53, FR-63 |
| US-23 | SC-04, SC-07 | WBS-9.1 | As a traveler, I want my plans saved to my account, so that I can open them on any device during the trip. | FR-59, FR-60, FR-63, FR-64 |
| US-25 | SC-10 | WBS-12.1 *(optional)* | As a traveler, I want to rate places and read other travelers' reviews, so that I can choose better stops. | FR-67, FR-68 |
| US-27 | SC-09 | WBS-14.1 *(optional)* | As a foreign visitor, I want to see when a museum card costs less than single tickets, so that I spend less on museum entries. | FR-05, FR-70 |

### 3.3 Use Case Diagrams

<!-- Owner: Hikmet · Budget: 200 words. One whole-system diagram and one per major functionality
(as in RequirementsSpec.md §3.3.2–3.3.7). Diagrams must appear as pictures in the PDF. -->

#### 3.3.1 Whole-System Use Case Diagram

### 3.4 Use Cases

<!-- Budget: 1,100 words with the coverage matrix. Main success flow in a few steps,
one line per alternative and error flow. Owners: the owner of each use case's main WBS activity. -->

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01 to FR-07 | UC-09, UC-10 | SC-06 |
| T-02 | FR-08 to FR-17, FR-65, FR-66 | UC-01, UC-02, UC-11 | SC-01, SC-04, SC-07 |
| T-03 | FR-18 to FR-21 | UC-03 | SC-01, SC-05 |
| T-07 | FR-50 to FR-53 | UC-06 | SC-03 |
| T-09 | FR-59 to FR-64 | UC-07 | SC-04 |
| T-12 *(optional)* | FR-67, FR-68 | UC-12 | SC-10 |
| T-14 *(optional)* | FR-70; baseline part FR-05 | UC-14; visitor type in UC-03 | SC-09, SC-05 |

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

**Pre-condition(s):** The guest is not logged in and can reach Rotala in a browser.

**Main success flow:**
1. **Actor:** Opens "Register", which shows the password rules and the privacy notice, and enters an e-mail address and a password.
2. **System:** Checks the address, that it has no account yet (ignoring case), and the password rules (FR-10).
3. **System:** Creates an active `traveler` account, storing only a hash of the password, logs the guest in and shows "New trip" (FR-08, FR-09).

**Alternative flows:**
- **A1 — Address registered (step 2):** Says so, with a link to log in; back to step 1, or the guest continues with UC-02.
- **A2 — Invalid address or password (step 2):** Names each invalid field and the rule it breaks, keeping the address; back to step 1.
- **A3 — Role or unknown field sent (step 2):** Rejected (FR-09); back to step 1.

**Exception / error flows:**
- **E1 — Service unavailable (step 3):** Asks to try again later.

**Post-condition(s):** An active `traveler` account with only a password hash exists and the user is logged in; after A1–A3 or E1 no account was created.

#### 3.4.3 UC-02 — Log in and log out

<!-- Celil -->

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Log in and log out |
| **Goal / Purpose** | A registered user starts and ends a session that protects their routes |
| **Actor(s)** | UT-01 — Guest (log in); UT-02 — Traveler (log out, delete account); UT-03 — Administrator (log out) |
| **Related Project Plan task(s)** | T-02 (WBS-2.2, WBS-2.3) |
| **Related functional requirement(s)** | FR-11, FR-12, FR-13, FR-14, FR-17 |

**Pre-condition(s):** An active account exists for the user.

**Main success flow:**
1. **Actor:** Opens "Log in", directly or from a page that needs a login, and enters e-mail address and password.
2. **System:** Checks them, records the login time, issues a 60-minute access token and shows the requested page or "My routes" (FR-11).
3. **Actor:** Chooses "Log out".
4. **System:** Removes the token from the browser and shows the login page (FR-13).

**Alternative flows:**
- **A1 — Wrong credentials (step 2):** One message for either mistake (FR-12); back to step 1.
- **A2 — Too many failures (step 2):** After 10 failures for one account from one IP address within 15 minutes, refuses that account from that address for 15 minutes and says when to retry (NFR-11).
- **A3 — Token expired (after step 2):** Log in again, then back to the same page; stored routes are unchanged (FR-14).
- **A4 — Delete account (step 3; Should):** A traveler confirms with the password; the account and its routes are deleted, its tokens are rejected from then on, and the flow continues at step 4 (FR-17; administrators: BR-08).

**Exception / error flows:**
- **E1 — Service unavailable (step 2):** Says that logging in is not possible now; no token is issued.

**Post-condition(s):** After step 2 the user holds a token for their own routes; after step 4 the browser holds none; after A1, A2 or E1 no token is issued.

#### 3.4.4 UC-03 — Plan a trip route

<!-- Shared: Hikmet decides the split -->

#### 3.4.5 UC-04 — View route and map

<!-- Hikmet -->

#### 3.4.6 UC-05 — Edit route in natural language

<!-- İbrahim -->

#### 3.4.7 UC-06 — Edit route manually

<!-- Celil (WBS-7.1) and Hikmet (WBS-7.2). Drafted by Celil; Hikmet checks the UI steps. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Edit route manually |
| **Goal / Purpose** | A traveler changes visits exactly as they want and sees the consequences |
| **Actor(s)** | UT-02 — Traveler (primary); UT-06 — Routing service (through UC-08) |
| **Related Project Plan task(s)** | T-07 (WBS-7.1, WBS-7.2) |
| **Related functional requirement(s)** | FR-43, FR-50, FR-51, FR-52, FR-53, FR-63 |

**Pre-condition(s):** The logged-in traveler has opened their route at its current version.

**Main success flow:**
1. **Actor:** Removes a visit, moves one up or down, or adds a place found by name or category to a chosen day (FR-50 to FR-52).
2. **System:** Applies it in the traveler's order and recalculates times, meals, totals and warnings without reordering or removing visits (UC-08; FR-43, FR-53).
3. **System:** Stores a new version and shows the day and map.

**Alternative flows:**
- **A1 — Visit closed or day too full (step 2):** Warns on that stop or day and keeps the change.
- **A2 — No search result (step 1):** Says so; the traveler changes the search or cancels.
- **A3 — First or last visit (step 1):** "Move up" on the first visit and "Move down" on the last are disabled.
- **A4 — Last visit of a day (step 1):** Its removal is disabled and rejected by the API; a hint suggests a text edit to change the number of days (FR-50).

**Exception / error flows:**
- **E1 — Route changed elsewhere (step 3):** Keeps the stored version and asks to reload (FR-63).
- **E2 — Routing service down (step 2):** New legs use marked straight-line estimates (FR-32).

**Post-condition(s):** On success, the route has a new version in the traveler's order with current warnings; added places stay required and removed ones removed in later regenerations.

#### 3.4.8 UC-07 — Save and manage routes

<!-- Celil (WBS-9.1) and Hikmet (WBS-9.2). Drafted by Celil; Hikmet checks the UI steps. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Save and manage routes |
| **Goal / Purpose** | A traveler keeps routes in their account and finds, renames or deletes them later |
| **Actor(s)** | UT-02 — Traveler (primary) |
| **Related Project Plan task(s)** | T-09 (WBS-9.1, WBS-9.2) |
| **Related functional requirement(s)** | FR-15, FR-59, FR-60, FR-61, FR-62, FR-63, FR-64 |

**Pre-condition(s):** The traveler is logged in.

**Main success flow:**
1. **Actor:** While viewing a draft, chooses "Save" and enters a title.
2. **System:** Checks 1–200 characters and saves it (FR-59).
3. **Actor:** Opens "My routes".
4. **System:** Lists saved routes, latest change first, and drafts separately (FR-60).
5. **Actor:** Opens a route.
6. **System:** Shows it as stored, flagging inactive places (UC-04).

**Alternative flows:**
- **A1 — Invalid title (step 2):** Asks for 1–200 characters; back to step 1.
- **A2 — No saved routes (step 4):** Empty list with a "New trip" link.
- **A3 — Rename (step 4; Should):** Checks the new title as in step 2 and shows the list again (FR-61).
- **A4 — Delete (step 4; Should):** After confirmation, deletes the route and its stops and shows the list again; cancelling changes nothing (FR-62).
- **A5 — Saved route open (step 1):** No save step; every edit is stored automatically (FR-59).

**Exception / error flows:**
- **E1 — Route changed elsewhere (step 2, A3, A4):** Keeps the stored version and asks to reload (FR-63).
- **E2 — Another user's route (step 5):** "Route not found" (FR-15).

**Post-condition(s):** Routes are saved, renamed or deleted as chosen; saved routes are never deleted automatically, and drafts unchanged for 7 days are removed at the next generation by any traveler (FR-64); after A1, a cancelled A4 or E1 nothing has changed.

#### 3.4.9 UC-08 — Validate and repair route

<!-- Mustafa -->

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

**Pre-condition(s):** Migrations are applied; the maintainer has database credentials and network access.

**Main success flow:**
1. **Actor:** Runs collection, cleaning, and loading for the eight categories.
2. **System:** Fetches Overpass and Wikidata snapshots and writes a per-category completeness report.
3. **System:** Filters to Istanbul, deduplicates Wikidata IDs, and normalizes text, URLs, hours, and fees.
4. **System:** Upserts places, replaces child tables atomically, applies category defaults (FR-04), deactivates places missing from complete categories (FR-06), keeps admin-deactivated places inactive (FR-65), and prints the summary.

**Alternative flows:**
- **A1 — Cached fallback (step 2):** Uses cached raw files, marks categories incomplete, and skips their deactivation (FR-06).
- **A2 — Rejected record or missing report (step 4):** Rejects bad records and skips deactivation for affected categories or when the report is absent (FR-06).
- **A3 — Identical reload (step 4):** Row counts stay unchanged with no duplicates (FR-06).

**Exception / error flows:**
- **E1 — Database unavailable (step 4):** Rolls back with an error message; stored rows are unchanged.

**Post-condition(s):** At least 300 active places exist across all eight categories (FR-02), incomplete-category and admin-deactivated states are preserved (FR-06, FR-65), and counts are reported.

#### 3.4.11 UC-10 — Verify place hours and fees

<!-- Deniz -->

| Field | Description |
|---|---|
| **Use case ID** | UC-10 |
| **Use case name** | Verify place hours and fees |
| **Goal / Purpose** | Verify top-100 hours and fees from official sources and flag live hours drift |
| **Actor(s)** | UT-04 — Data maintainer (primary); UT-08 — Google Places API (secondary) |
| **Related Project Plan task(s)** | T-01 (WBS-1.3, WBS-1.4) |
| **Related functional requirement(s)** | FR-03, FR-05, FR-07 |

**Pre-condition(s):** Places are loaded (UC-09) and top-100 active places and museums are identified.

**Main success flow:**
1. **Actor:** Enters official hours (season dates, last entry) and fees with URLs and check dates into the manual file, then reloads (UC-09).
2. **System:** Stores verified hours and fees with sources and ensures every active museum has `foreign` and `citizen` fees (FR-03, FR-05).
3. **Actor:** Runs the Google Places check on selected places (FR-07).
4. **System:** Lists places with differing hours or closed status without storing Google data (NFR-30), for manual re-check on official sites.

**Alternative flows:**
- **A1 — Unpublished museum fee (step 1):** Assigns positive `synthetic` foreign and citizen fees without a source URL (FR-05).
- **A2 — Google quota reached (step 3):** Stops cleanly and lists unchecked places.
- **A3 — Venue closed permanently (step 1 or 4):** Marks it inactive in overrides or notifies an admin (UC-11).

**Exception / error flows:**
- **E1 — Missing URL or date (step 2):** Rejects the verified entry and reports the place key.

**Post-condition(s):** All top-100 places have verified hours with URLs/dates plus checked, museum-`synthetic`, or `unknown` fees; all active museums have dual visitor fees; no Google data is stored.

#### 3.4.12 UC-11 — Administer places and LLM usage

<!-- Celil. A1 and the post-condition follow CR-01 (#61), approved by the PO on 21 Nov. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-11 |
| **Use case name** | Administer places and LLM usage |
| **Goal / Purpose** | An administrator takes a temporarily closed place out of planning and checks the free-tier usage |
| **Actor(s)** | UT-03 — Administrator (primary) |
| **Related Project Plan task(s)** | T-02 (WBS-2.2); supports T-01 and T-11 |
| **Related functional requirement(s)** | FR-16, FR-60, FR-65, FR-66 |

**Pre-condition(s):** The administrator is logged in with the role `admin` (BR-08).

**Main success flow:**
1. **Actor:** Looks up a place by name on the API documentation page (no admin screens) and deactivates it.
2. **System:** Drops it from candidates and search; routes with it show a warning when opened (FR-65, FR-60).
3. **Actor:** Opens the LLM usage summary (Could, FR-66).
4. **System:** Shows daily requests by provider and outcome, with token totals.

**Alternative flows:**
- **A1 — Reactivate (step 1):** Finds the place in the list of administrator-deactivated places (Q-48) and reactivates it; it is offered again.
- **A2 — No LLM requests (step 4):** Shows zeros.

**Exception / error flows:**
- **E1 — Logged-in non-administrator (step 1 or 3):** HTTP 403 (FR-16).

**Post-condition(s):** The place's state is as chosen, and a later data load keeps a deactivated place inactive (FR-65); no personal data is shown.

#### 3.4.13 UC-12 — Write and read place reviews (optional)

<!-- Celil and Hikmet (WBS-12.1). Drafted by Celil; Hikmet checks the UI steps. -->

| Field | Description |
|---|---|
| **Use case ID** | UC-12 |
| **Use case name** | Write and read place reviews |
| **Goal / Purpose** | Travelers share their opinion of places, and everyone can read it |
| **Actor(s)** | UT-02 — Traveler (write and read); UT-01 — Guest (read) |
| **Related Project Plan task(s)** | T-12 (WBS-12.1) |
| **Related functional requirement(s)** | FR-67, FR-68 |

**Pre-condition(s):** The place is active; writing requires a login.

**Main success flow:**
1. **Actor:** Opens a place's details.
2. **System:** Shows its reviews, newest first, and the average rating.
3. **Actor:** The traveler rates it 1–5, optionally with up to 1,000 characters of text.
4. **System:** Stores the review and shows it with the updated average.

**Alternative flows:**
- **A1 — Guest writes (step 3):** Asked to log in (HTTP 401); continues at step 3 after UC-02.
- **A2 — Invalid rating or text (step 4):** Names the problem; back to step 3.
- **A3 — Already reviewed (step 3):** The traveler's own review opens for editing; saving replaces it.

**Exception / error flows:**
- **E1 — Service unavailable (step 4):** Nothing stored; the text stays in the form.

**Post-condition(s):** Reading changes nothing; stored reviews are public and their text never enters an LLM prompt (FR-68); after A1 without a login, A2 or E1 no review is stored.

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

**Pre-condition(s):** The route contains at least two museums covered by a stored museum card and price.

**Main success flow:**
1. **System:** Sums covered museums' single-ticket fees for the route's visitor type.
2. **System:** Compares the sum with the card price in the validation layer and uses the cheaper total in the budget check.
3. **System:** Passes the computed figures to the LLM solely to word a short savings note on the route.

**Alternative flows:**
- **A1 — Single tickets cheaper (step 2):** Keeps single tickets and notes that the card costs more.
- **A2 — LLM unavailable (step 3):** Shows a fixed sentence with the computed numbers.

**Exception / error flows:**
- **E1 — Card data missing (step 1):** Skips the comparison and uses single tickets.

**Post-condition(s):** Total cost uses the cheaper option and displays a savings note computed strictly by the validation layer.

---

## 4. User Interface Model

<!-- Owner: Hikmet · Reviewer: Celil · Budget: 900 words. 7 to 10 distinct screens.
Mock-ups in docs/images/ui/. Under each screen: who uses it, its components and actions, how users reach and
leave it, and its error and warning states (UI Spec Lite format, TA, 31 Oct).
The rows below are the proposal from #64; Hikmet decides the final list. -->

| Screen ID | Screen name | User story ID(s) | Project Plan component(s) | Related requirement or use case ID(s) |
|---|---|---|---|---|
| UI-01 | Log in / Register | US-05, US-07 | Login and register UI (WBS-2.3), D-05 | FR-08–FR-13; UC-01, UC-02 |
| UI-02 | Trip request form | US-08, US-09 | Trip request API (WBS-3.1), trip request form (WBS-3.2), D-05 | FR-18–FR-21, FR-29; UC-03 |
| UI-03 | Route view: days and map | US-12, US-14, US-21, US-22 | Route view (WBS-8.1), map view (WBS-8.2), D-05 | FR-54, FR-56–FR-58; UC-04 |
| UI-04 | Stop details | US-21 | Route view (WBS-8.1), D-05 | FR-55; UC-04 |
| UI-05 | Natural-language edit | US-16, US-17, US-18 | Natural-language edit UI (WBS-6.3), D-05 | FR-44–FR-49; UC-05 |
| UI-06 | Manual edit and place search | US-19, US-20 | Manual edit UI (WBS-7.2), D-05 | FR-50–FR-53; UC-06 |
| UI-07 | Save route and My routes | US-23, US-24 | Saved routes API (WBS-9.1), My routes page (WBS-9.2), D-05 | FR-59–FR-62; UC-07 |
| UI-08 | Account | US-05 | Login and register UI (WBS-2.3), D-05 | FR-13, FR-17; UC-02 |

### 4.1 UI-01 — Log in / Register

### 4.2 UI-02 — Trip request form

### 4.3 UI-03 — Route view: days and map

### 4.4 UI-04 — Stop details

### 4.5 UI-05 — Natural-language edit

### 4.6 UI-06 — Manual edit and place search

### 4.7 UI-07 — Save route and My routes

### 4.8 UI-08 — Account

---

## 5. Flow Diagrams

### 5.1 General Data Model

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 500 words. ER diagram of the 11 tables in
docs/design/DatabaseSchema.md (v1.4 once #60 is merged): entities, keys, cardinality, optionality and
business rules. Name the notation in the text. The full data dictionary stays in DatabaseSchema.md.
Source: images/er/data-model.drawio (draw.io); PNG exported at 300% zoom. It shows v1.4:
places.deactivated_by_admin_at comes with #60 (migration 0004), which must be on main before the release. -->

![General data model in Bachman notation](images/er/data-model.png)

The data model shows the eleven tables of `DatabaseSchema.md` (v1.4) in the course's **Bachman notation** (Week 5, slides 9–11): rectangles are entities, diamonds relationships and ellipses primary keys (underlined). At each end of a relationship, the mark next to the entity is its cardinality (a bar for one, a crow's foot for many) and the outer mark its optionality (a bar for mandatory, a circle for optional). `DatabaseSchema.md` remains the data dictionary with every column.

| Entity | Purpose | Significant attributes (FK = foreign key) |
|---|---|---|
| `categories` | The eight place types and their defaults | `default_visit_minutes`, `default_fee_try`, `default_opening_hours` |
| `places` | Istanbul places for planning | `category_code` (FK), `location` (PostGIS point), `popularity_score`, `hours_status`, `fee_status`, `is_active`, `deactivated_by_admin_at` |
| `place_extra_categories` | Further categories of a place | `place_id`, `category_code` (both FK) |
| `place_opening_hours` | Weekly opening intervals | `place_id` (FK), `weekday`, `opens_minute`, `closes_minute`, `last_entry_minute`, `valid_from`, `valid_to` |
| `place_fees` | Fee per visitor type | `place_id` (FK), `visitor_type`, `amount`, `currency`, `is_synthetic`, `source_url` |
| `users` | Accounts | `email` (unique), `password_hash`, `role` |
| `routes` | Draft and saved routes with their trip request | `user_id` (FK), `status`, `start_date`, `day_count`, `budget_try`, `constraints`, `warnings`, `version` |
| `route_interests` | Interests chosen for a route | `route_id`, `category_code` (both FK) |
| `route_stops` | Visits and meal breaks per day | `route_id` (FK), `place_id` (FK), `day_number`, `position`, `arrival_minute`, `cost_try` |
| `travel_times` | Cached routing-service results | `origin_place_id`, `destination_place_id` (both FK), `mode`, `duration_seconds`, `source` |
| `llm_calls` | One row per LLM request | `route_id` (FK), `purpose`, `provider`, `outcome`, token counts |

Every place has exactly one main category, and a category classifies zero or more places; extra categories and route interests are many-to-many links with composite keys. A place has zero or more opening intervals, fees and cached travel times, as origin and as destination; a place without its own hours or fee gets its category's default, marked `default`, or is marked `unknown`, never treated as closed or free (FR-04). A user owns zero or more routes, which are deleted with the account (FR-17). A route consists of zero or more stops; a stop visits at most one place, none for a meal break. An LLM call belongs to at most one route, none when generation failed or the route was deleted, and stores no prompt or answer (FR-28). The database also enforces these rules: `role` is `traveler` or `admin`, a saved route needs a title, `version` grows with every change so that an edit on an older version gets 409 (FR-63), a deactivated place stays referenced by existing routes, and `deactivated_by_admin_at` is set only on an inactive place (FR-65).

### 5.2 Important Data Considerations

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 300 words. One row per exchange, EI-01 to EI-07 (see #64). -->

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|
| Browser ↔ API | REST/JSON over HTTPS; OpenAPI from the Pydantic models; JWT bearer token | One contract for frontend and tests; stateless sessions | 422 names the invalid field (FR-10, FR-19); 60-minute tokens (FR-11); stale `version` gets 409 (FR-63) |
| API ↔ LLM (EI-01, EI-02) | LiteLLM: Gemini, Groq as fallback; JSON parsed into Pydantic models | One client with fallback (FR-26) | Candidate IDs only, 1–13 visits a day, two retries (FR-25); no account data or accommodation (NFR-15) |
| API ↔ OpenRouteService (EI-03) | Matrix API v2; cached in `travel_times` | 500 free requests a day | Cached pairs not requested again (FR-31); failures give marked straight-line estimates (FR-32, NFR-04) |
| Place data (EI-04, EI-05) | Overpass and Wikidata JSON, `verified_places.json`; idempotent loader | Repeatable loads from versioned files | Coverage report, Istanbul boundary, unique Wikidata IDs, sourced verified data (FR-01, FR-03, FR-06) |
| Google Places (EI-06) | On-demand lookups for the maintainer's check (FR-07) | Project policy, stricter than Google's terms | Nothing stored or shown to travelers (NFR-30) |
| Map tiles (EI-07) | OpenStreetMap tiles via Leaflet | Open data | Attribution, no prefetching, configurable address (FR-57, NFR-29) |
| Data types | `geography(Point, 4326)` in the database, `lat`/`lon` in JSON; GeoJSON boundary; amounts as decimal strings (`"12.50"`); `YYYY-MM-DD` dates | Exact values end to end | Two-decimal lira, Istanbul time (NFR-28) |

A Pydantic model checks every value where it crosses an interface, so the frontend, route engine and LLM layer share one contract and invalid or invented data stops there.

### 5.3 Data Flow Diagrams

<!-- Budget: 700 words for 5.3.1 to 5.3.3. One DFD notation (Gane & Sarson or Yourdon & Coad), named
in the text. Explain every external entity, process, data store and named flow. Each Level 2 diagram
balances with its parent. Level 1 process and store names are fixed by Tue 24 Nov. -->

The diagrams use the **Gane & Sarson** notation of the course: double squares are external entities (the actors of §3.1), rounded rectangles numbered processes, open-ended rectangles data stores, and arrows data flows. A label with several flows starts each with a bullet; a store drawn twice has an extra line next to its ID.

#### 5.3.1 Level 0

<!-- Owner: Celil · Reviewer: Mustafa. Source: images/dfd/level-0.drawio (draw.io); PNG exported at 300% zoom. -->

![DFD Level 0](images/dfd/level-0.png)

Level 0 shows Rotala as one process with the nine actors of §3.1 as external entities (the optional UT-10 is not drawn). Its flows are those that cross the system boundary on Level 1, where grouped flows are defined.

#### 5.3.2 Level 1

<!-- Owner: Celil · Reviewer: Mustafa. Source: images/dfd/level-1.drawio (draw.io); PNG exported at 300% zoom.
Process, store and flow names proposed on 24 Nov (#64): each Level 2 diagram uses the names of the flows that cross
its parent process and starts from images/dfd/level-2-template.drawio. -->

![DFD Level 1](images/dfd/level-1.png)

Level 1 has seven processes: 1.0 loads and verifies places (UC-09, UC-10), 2.0 plans a draft route (UC-03), 3.0 applies text and manual edits (UC-05, UC-06), 4.0 validates and repairs the routes of both (UC-08), 5.0 shows, saves and lists the routes in D2 (UC-04, UC-07), 6.0 handles accounts (UC-01, UC-02), and 7.0 administers places and LLM usage (UC-11). After a manual edit 4.0 only reports warnings (FR-53); otherwise it repairs the route, with at most two LLM corrections (FR-39).

D1 to D5 hold the eleven tables of §5.1 (D1 the five place tables; D2 `routes`, `route_interests` and `route_stops`). Grouped flows: *credentials* are registration or login details; an *edit request* is a text edit, manual change or place search, sent with the route's version, and an *edit reply* is a clarification question, place matches, a change summary or a conflict or limit notice; a *route request* opens, lists, saves, renames or deletes routes; an *admin request* searches places, lists deactivated ones, changes a status or asks for LLM usage. A *planning notice* is a field error, the daily limit or too few places; an *edited itinerary* carries its edit kind. Prompts carry only database candidates and trip values (NFR-15); LLM call records hold no prompt or answer (FR-28). Traveler requests read only the traveler's own routes and are checked against D3 (FR-14 to FR-17); these reads are not drawn.

#### 5.3.3 Level 2

<!-- Route planning: Deniz (candidate selection), İbrahim (LLM), Mustafa (validation, travel times, repair).
Place data loading: Deniz. Route editing, if the budget allows: İbrahim and Mustafa.
Reviewers: Deniz ↔ İbrahim, Mustafa → Celil. -->
<!-- Note: Parent process numbers and store IDs (`P1`, `P2`, `D1 Places`, `D2 Routes`) align with §5.3.2 Level 1 once fixed on Tue 24 Nov. -->

##### Level 2 — Place Data Pipeline (Decomposes Process 1.0: Manage Place Data)

```mermaid
flowchart LR
    Maint["UT-04 Data Maintainer"]
    OSM["UT-07 Overpass & Wikidata APIs"]
    GPlaces["UT-08 Google Places API"]

    P11("1.1 Collect Raw Places")
    P12("1.2 Clean & Enrich Places")
    P13("1.3 Load & Reconcile Places")
    P14("1.4 Check Live Hours")

    D1[("D1 Places")]

    Maint -->|"Collection command"| P11
    OSM -->|"Raw OSM elements & Wikidata Q-IDs"| P11
    P11 -->|"Raw places & coverage report"| P12
    Maint -->|"Verified top-100 hours & fees"| P12
    P12 -->|"Cleaned places & completeness flags"| P13
    D1 -->|"Category defaults & admin-deactivation flags"| P13
    P13 -->|"Upserted places, hours, fees & deactivations"| D1
    P13 -->|"Load & coverage summary"| Maint

    Maint -->|"Verification request"| P14
    D1 -->|"Stored top-place hours"| P14
    P14 -->|"Place lookup query"| GPlaces
    GPlaces -->|"Live hours & business status"| P14
    P14 -->|"Hours discrepancy list"| Maint
```

Drawn in **Gane & Sarson** notation, this Level 2 diagram decomposes the place-data process (`T-01`, `UC-09`, `UC-10`) into four subprocesses balanced with its Level 1 parent: external inputs (`Collection command`, `Verified top-100 hours & fees`, `Verification request` from `UT-04 Data Maintainer`; `Raw OSM elements & Wikidata Q-IDs` from `UT-07 Overpass & Wikidata APIs`; `Live hours & business status` from `UT-08 Google Places API`) and external outputs (`Load & coverage summary`, `Hours discrepancy list`, `Place lookup query`) match the parent boundary. Subprocess `1.1 Collect Raw Places` fetches snapshots and passes `Raw places & coverage report` to `1.2 Clean & Enrich Places`, which filters to Istanbul, deduplicates Wikidata entities, overlays verified top-100 data and synthetic museum fees (`FR-03`, `FR-05`), and sends `Cleaned places & completeness flags` to `1.3 Load & Reconcile Places`. Subprocess `1.3` reads `Category defaults & admin-deactivation flags` from `D1 Places` and writes `Upserted places, hours, fees & deactivations` while preserving incomplete categories and administrator deactivations (`FR-04`, `FR-06`, `FR-65`); `1.4 Check Live Hours` compares `Stored top-place hours` against `UT-08 Google Places API` without writing Google data back to `D1 Places` (`FR-07`, `NFR-30`).

##### Level 2 — 2.0 Plan route

<!-- Shared diagram, source images/dfd/level-2-plan-route.drawio (PNG at 300% zoom, border 10). Celil drew 2.1 and 2.4
with their flows and left 2.2 and 2.3 as empty boxes, in three columns so that the page stays portrait; D1, UT-05 and
D5 go in a fourth column on the right. Deniz adds 2.2 (Active places from D1, Planning notice to UT-02,
candidates and trip values to 2.3), replacing the Mermaid section below; İbrahim adds 2.3 (Route prompt to UT-05,
Proposed itinerary from it, LLM call record to D5, Draft itinerary and Candidates to 4.0), using the names agreed on #64.
Whoever draws last re-exports the PNG and adds one sentence on the balance with Level 1. -->

![DFD Level 2 of 2.0 Plan route](images/dfd/level-2-plan-route.png)

**2.1 Check trip request** checks the *trip request* (FR-19) and the traveler's *generation count* for the day from D2 (FR-29); errors and the daily limit return as a *planning notice*, and a valid request goes on as the *checked trip request*. **2.4 Store draft route** writes the *checked route* from 4.0 to D2 as a *draft route* and sends the *expired-draft deletion* (FR-27, FR-64).

##### Level 2 — Route Planning: Subprocess 2.1 Select Candidate Places

<!-- İbrahim adds 2.2 (LLM itinerary generation) and Mustafa adds 2.3–2.4 (ORS travel times, validation & repair) to complete the Route Planning Level 2 diagram. -->

```mermaid
flowchart LR
    Traveler["UT-02 Traveler"]
    P21("2.1 Select Candidate Places")
    P22("2.2 Generate Draft Itinerary (LLM)")
    D1[("D1 Places")]
    D2[("D2 Routes")]

    Traveler -->|"Validated trip request"| P21
    D2 -->|"Stored route constraints (required/removed, weights)"| P21
    D1 -->|"Active places, categories, popularity & fees"| P21
    P21 -->|"30-60 ranked candidates + active required places"| P22
    P21 -->|"Insufficient candidates notice (< day_count)"| Traveler
```

Subprocess `2.1 Select Candidate Places` (`WBS-4.2`, `FR-22`, `FR-23`) receives `Validated trip request` from `UT-02 Traveler` and `Stored route constraints (required/removed, weights)` from `D2 Routes`, reads `Active places, categories, popularity & fees` from `D1 Places` (excluding mainland Adalar stops unless required or island-based), and either returns `Insufficient candidates notice (< day_count)` to `UT-02 Traveler` or passes `30-60 ranked candidates + active required places` to `2.2 Generate Draft Itinerary (LLM)`.
