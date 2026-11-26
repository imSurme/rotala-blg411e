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
| 0.1 | 2026-11-20 | Celil Aslan (with Claude) | All | Added | Skeleton and cover page (#64) |
| 0.2 | 2026-11-21 | Deniz İnan Doğan (with Gemini) | §2.1, §3.2, §3.4, §5.3.3 | Added | Condensed place-data, candidate-selection and museum-card items (FR-01–FR-07, FR-22, FR-23, FR-70; SC-06, SC-09; US-01–US-04, US-10, US-27; UC-09, UC-10, UC-14 with CR-01 and Q-33) and Level 2 DFDs (#64) |
| 0.3 | 2026-11-24 | Celil Aslan (with Claude) | §5.3 | Added | DFD notation, Level 0 and Level 1 (#64) |
| 0.4 | 2026-11-25 | Celil Aslan (with Claude) | §5.1, §5.2 | Added | ER diagram, entities and data exchanges (#64) |
| 0.5 | 2026-11-26 | Celil Aslan (with Claude) | §2.1, §3.2, §3.4, §5.3.3 | Added | Celil's items, condensed (CR-01 in FR-65, SC-07, UC-11); Level 2 steps 2.1 and 2.4 (#64) |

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
| FR-01 | T-01 (WBS-1.2) | D-01 | The system **shall** store each place's local and optional English name, main and extra categories, Istanbul coordinates, visit duration, weekly opening hours (optional season dates and last entry), visitor-type fees, and hours/fee status and source. | Must | `@SC-06` |
| FR-02 | T-01 (WBS-1.1, WBS-1.2) | D-01 | The database **shall** hold at least 300 active Istanbul places with at least one in each of the eight categories (museum, palace, historic site, place of worship, viewpoint, park, market, other attraction). | Must | `@SC-06` |
| FR-03 | T-01 (WBS-1.3) | D-01 | For the top 100 places (ranked by Wikidata sitelinks and OSM tag completeness), the system **shall** store official opening hours and fees with source URL and check date; unpublished fees **shall** be marked `synthetic` (museums, FR-05) or `unknown`, never `verified`. | Must | `@SC-06` |
| FR-04 | T-01 (WBS-1.2) | D-01 | When a place lacks opening hours or a fee, the system **shall** apply its category default marked `default`, or mark it `unknown` when no default exists without treating it as closed or free. | Must | Integration test |
| FR-05 | T-01 (WBS-1.3), T-14 | D-01 | Every active place with main or extra category `museum` **shall** have foreign-visitor and Turkish-citizen fees, each with a source or marked `synthetic` without a source URL. | Must | `@SC-06` |
| FR-06 | T-01 (WBS-1.2) | D-01 | Re-running the loader on the same data **shall not** create duplicates; a complete run **shall** deactivate (not delete) missing places, **shall** skip deactivation and report categories whose run failed, used cache or rejected records, and **shall** keep admin-deactivated places inactive (FR-65) while reporting their count. | Must | `@SC-06`, `@SC-07` |
| FR-07 | T-01 (WBS-1.4) | D-01 | The system **should** provide a Google Places check listing differing hours or closed venues without storing Google data (NFR-30). | Should | `@SC-06` |
| FR-08 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** register a guest by e-mail address and password and then log them in. | Must | `@SC-01` |
| FR-09 | T-02 (WBS-2.2) | D-02 | Registration **shall** always assign `traveler`; a request with a role or another extra field **shall** be rejected, creating no account. | Must | `@SC-01` |
| FR-10 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** reject a registration with an invalid or taken e-mail address (ignoring case) or a password breaking NFR-08 or NFR-09, naming each invalid field. | Must | `@SC-01` |
| FR-11 | T-02 (WBS-2.2, WBS-2.3) | D-02, D-05 | The system **shall** authenticate a registered user by e-mail address and password and issue a 60-minute access token. | Must | `@SC-04` |
| FR-12 | T-02 (WBS-2.2) | D-02 | A failed login **shall** get the same answer for an unknown e-mail address and a wrong password. | Must | `@SC-04` |
| FR-14 | T-02 (WBS-2.2) | D-02 | Creating, viewing, editing, saving or deleting a route without a valid access token **shall** be rejected (HTTP 401). | Must | `@SC-04` |
| FR-15 | T-02 (WBS-2.2) | D-02 | The system **shall** let travelers view and change only their own routes; a request for another user's route **shall** get HTTP 404, as if it did not exist. | Must | `@SC-04` |
| FR-16 | T-02 (WBS-2.2) | D-02 | Administrator operations that are built (FR-65, FR-66) **shall** require the role `admin`; other logged-in users **shall** get HTTP 403. | Must | `@SC-07` |
| FR-17 | T-02 (WBS-2.2) | D-02, D-05 | The system **should** let a traveler delete their account after confirming the password; deletion **shall** remove its routes and reject its tokens from then on. | Should | `@SC-04` |
| FR-18 | T-03 (WBS-3.1, WBS-3.2) | D-02, D-05 | The system **shall** let a traveler enter a trip request with city (Istanbul only), start date, 1–7 days, total budget in TL, budget level (economy, mid-range, high), pace (relaxed, normal, intensive), visitor type (foreign visitor by default, or Turkish citizen), at least one of the eight interests and an optional accommodation (map pin, optional name); the form **shall** state what the budget covers (BR-05). | Must | `@SC-01` |
| FR-19 | T-03 (WBS-3.1) | D-02, D-05 | The system **shall** reject a trip request, naming each invalid field, for a past start date (Istanbul time), days outside 1–7, a non-positive budget, no interest, an unknown option or an accommodation outside Istanbul. | Must | `@SC-05` |
| FR-22 | T-04 (WBS-4.2) | D-01, D-03 | For a valid request, the system **shall** select 30–60 active places matching a positive interest by main or extra category (or all if under 30), ranked by popularity and proximity, excluding Adalar on mainland trips unless required (FR-23) or staying on the islands (island legs flagged estimated, FR-32, FR-42); if fewer qualify than trip days, it **shall** generate no route and suggest more interests or fewer days. | Must | `@SC-01`, `@SC-05` |
| FR-23 | T-04, T-06, T-07 (WBS-4.2) | D-03 | The candidate list **shall** include every active required place even outside chosen interests or beyond 60, **shall** exclude removed places, and **shall** omit inactive required places (reported under FR-41). | Must | `@SC-02`, `@SC-03` |
| FR-50 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler remove a visit but **shall** reject removing a day's last visit. | Must | `@SC-03` |
| FR-51 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler move a visit one position up or down among its day's visits; meal breaks are placed again (FR-37). | Must | `@SC-03` |
| FR-52 | T-07 (WBS-7.1, WBS-7.2) | D-02, D-05 | The system **shall** let a traveler search active places by name (ignoring case and Turkish letters) or category and add one not in the route to a chosen day. | Must | `@SC-03` |
| FR-53 | T-07 (WBS-7.1) | D-02, D-04 | After a manual edit, the system **shall** keep the traveler's visits and order, report problems as warnings, and keep added places required and removed ones removed in later regenerations. | Must | `@SC-03` |
| FR-59 | T-09 (WBS-9.1) | D-02, D-05 | The system **shall** let a traveler save a draft with a 1–200-character title; saved routes **shall** stay until the traveler deletes them, with later edits stored automatically. | Must | `@SC-04` |
| FR-60 | T-09 (WBS-9.1, WBS-9.2) | D-02, D-05 | The system **shall** list the traveler's saved routes, most recently changed first (title, start date, number of days, last-change date) and drafts separately, noting that drafts are deleted after 7 days without changes; an opened route **shall** show its stored stops, costs, explanations and warnings and flag places no longer active. | Must | `@SC-04`, `@SC-07` |
| FR-63 | T-06, T-07, T-09 (WBS-9.1) | D-02 | A change based on an older route version **shall** be rejected (HTTP 409), leaving the route unchanged and asking the traveler to reload. | Must | `@SC-04` |
| FR-64 | T-09 (WBS-9.1) | D-02 | Every route generation by any traveler **shall** delete drafts unchanged for 7 days (BR-07), except one being changed at that moment; saved routes **shall never** be deleted automatically. | Must | `@SC-04` |
| FR-65 | T-02 (WBS-2.2), T-01 | D-02 | Administrators **should** deactivate and reactivate places through the API only and list those they deactivated; deactivated places **shall not** be candidates or search results, and data loads **shall** keep an administrator's deactivation until an administrator reverses it. | Should | `@SC-07` |
| FR-66 | T-02 (WBS-2.2), T-11 | D-02 | Administrators **may** see the daily number of LLM requests and their token totals by provider and outcome. | Could | Integration test |
| FR-67 | T-12 (WBS-12.1) | D-09 | A traveler **may** write one review per place (rating 1–5, optional text up to 1,000 characters) and change or delete only their own; anyone **may** read a place's reviews and average rating ("No reviews yet" if none); writing without a login **shall** get HTTP 401. | Could | `@SC-10` |
| FR-68 | T-12 (WBS-12.1) | D-09 | The system **may** use a place's average rating when ranking candidates but **shall never** put review text into an LLM prompt. | Could | Unit test |
| FR-70 | T-14 (WBS-14.1) | D-09 | For routes with two or more card-covered museums, the validation layer **may** compare visitor-type single tickets against the card price, apply the cheaper option in the budget check, and pass the numbers to the LLM only to word the explanation. | Could | `@SC-09` |

**Business rules.**

<!-- BR-01 to BR-13 in ID order. BR-06 to BR-10: Celil. BR-01 to BR-05 and BR-11 to BR-13: owner open (#64). -->

- **BR-06 Persistent edits.** Budget, category weights, walking limit, number of days, required and removed places are stored with the route for every regeneration; adding a removed place makes it required again, removing a required one makes it removed, and the latest edit wins.
- **BR-07 Drafts.** A generated route is a draft until saved; a draft unchanged for 7 days is deleted at the next generation by any traveler.
- **BR-08 Roles.** Registration creates only travelers. Only the setup command creates administrators, from an e-mail address and password in environment variables, and removes them; the app never does.
- **BR-09 Text.** At most 200 characters for names, titles and labels, 1,000 for descriptions and stored explanations, 200 for LLM explanations and 254 for e-mail addresses; required names, titles and explanations are never empty, and empty optional text is stored as null.
- **BR-10 Versions.** Every route change increases its version, and each change request carries the version it was based on (FR-63).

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

Elena moves the Spice Bazaar above the Archaeology Museums; Rotala keeps her order, recalculates arrivals and legs from her hotel, redraws the map and only warns, in plain words, that the museum now starts after its last entry. She adds Süleymaniye Camii, found as "suleymaniye", and removes a stop; each change is stored at once, and later text edits keep the mosque and leave the removed stop out.

**SC-04 — Elena saves her plan and uses it during the trip**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-11 to FR-15, FR-17, FR-59 to FR-64

Elena saves her draft as "Cultural Istanbul", opens its stored stops and costs on her phone and logs in again when her session expires. A change from an outdated laptop tab is refused with a request to reload. Only she can open the saved route, and it survives the draft cleanup of any traveler's generation until she deletes it or her account.

**SC-06 — Zeynep refreshes and verifies the place data**  
**Persona:** P-03 — Zeynep Arslan  
**Related requirements:** FR-01 to FR-07, FR-65

Zeynep runs the collector; when markets time out, the loader skips deactivating `market`, while a complete reload is idempotent, deactivates a vanished viewpoint without deleting it, and keeps an admin-deactivated museum inactive. She verifies official top-100 hours and fees with URLs and dates, assigns flagged `synthetic` dual fees to museums without published tariffs, and runs the Google Places check to re-verify discrepancies on official sites without storing Google data.

**SC-07 — Zeynep handles a temporary closure**  
**Persona:** P-03 — Zeynep Arslan  
**Related requirements:** FR-06, FR-16, FR-60, FR-65, FR-66

When a museum closes for restoration, the administrator Zeynep deactivates it through the API: new routes and the place search skip it, Elena's saved route flags it, and the next data load keeps it inactive. She checks yesterday's LLM usage against the free quota; Rotala refuses the traveler Caner's deactivation attempt.

**SC-09 — A museum card for Elena (optional, T-14)**  
**Persona:** P-01 — Elena Rostova  
**Related requirements:** FR-70

Elena's route visits five card-covered museums, so validation sums her foreign single tickets, applies the cheaper card price in the budget check, and lets the LLM word the savings. On a shorter draft with two low-cost museums, Rotala keeps single tickets and notes the card costs more.

**SC-10 — Reviews of a viewpoint (optional, T-12)**  
**Persona:** P-02 — Caner Yılmaz; P-01 — Elena Rostova  
**Related requirements:** FR-67, FR-68

Caner gives the Pierre Loti viewpoint five stars and a comment; Elena reads the reviews and the average without logging in but must log in to write one. Average ratings may rank candidates; review texts never reach the LLM.

#### User Stories Linked to the Project Plan

<!-- US-01 to US-27, one line each, by the owner of the story's WBS activity. -->

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|
| US-01 | SC-06 | WBS-1.1 | As a data maintainer, I want to collect Istanbul places across all eight categories with a coverage report, so the planner has enough real places. | FR-01, FR-02 |
| US-02 | SC-06 | WBS-1.2 | As a data maintainer, I want idempotent cleaning and loading that preserves admin deactivations, so the database stays consistent. | FR-01, FR-04, FR-06 |
| US-03 | SC-01, SC-06 | WBS-1.3 | As a traveler, I want top-place hours and fees verified against official sources with check dates, so I can trust my schedule and budget. | FR-03, FR-05 |
| US-04 | SC-06 | WBS-1.4 | As a data maintainer, I want a non-persistent Google Places check for differing hours, so I can re-verify them before the demo. | FR-07 |
| – | – | WBS-2.1 | No user story: internal schema and migrations. | FR-01 to FR-06, FR-27, FR-63, NFR-27, NFR-28 |
| US-05 | SC-01, SC-04 | WBS-2.2 | As a traveler, I want to register and log in so that only I can see and change my routes. | FR-08 to FR-12, FR-14, FR-15, FR-17 |
| US-06 | SC-07 | WBS-2.2 | As an administrator, I want to deactivate a closed place and see the daily LLM usage, so that routes avoid it and we stay within the free quotas. | FR-16, FR-65, FR-66 |
| US-08 | SC-05 | WBS-3.1 | As a traveler, I want a clear error for each invalid field of my trip request, so that I can correct it before generation. | FR-18, FR-19 |
| US-10 | SC-01, SC-02 | WBS-4.2 | As a traveler, I want active places matching my interests near my accommodation while honouring required and removed stops, so each day is compact. | FR-22, FR-23 |
| US-19 | SC-03 | WBS-7.1 | As a traveler, I want my manual changes kept as I made them, with warnings only, so that I control my day. | FR-43, FR-53, FR-63 |
| US-23 | SC-04, SC-07 | WBS-9.1 | As a traveler, I want my plans saved to my account, so that I can open them on any device. | FR-59, FR-60, FR-63, FR-64 |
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

**Post-condition(s):** Success leaves a logged-in traveler; after A1–A3 or E1 no account was created.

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
1. **Actor:** Enters e-mail address and password on "Log in", opened directly or from a page that needs a login.
2. **System:** Checks them, records the login time, issues a 60-minute access token and opens the requested page or "My routes" (FR-11).
3. **Actor:** Logs out.
4. **System:** Removes the token from the browser and shows the login page (FR-13).

**Alternative flows:**
- **A1 — Wrong credentials (step 2):** One message for either mistake (FR-12); back to step 1.
- **A2 — Too many failures (step 2; Should):** 10 failures for one account from one IP address within 15 minutes block that pair for 15 minutes (HTTP 429), giving the retry time (NFR-11).
- **A3 — Token expired (after step 2):** Logging in again returns to the same page; routes are unchanged (FR-14).
- **A4 — Delete account (step 3; Should):** After password confirmation, the account and its routes are deleted and its tokens rejected; continues at step 4 (FR-17; administrators: BR-08).

**Exception / error flows:**
- **E1 — Service unavailable (step 2):** Says login is not possible now; no token is issued.

**Post-condition(s):** After step 2 the user holds a token for their own routes; after step 4 the browser holds none; A1, A2 and E1 issue no token.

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
| **Goal / Purpose** | A traveler changes visits as they want and sees the consequences |
| **Actor(s)** | UT-02 — Traveler (primary); UT-06 — Routing service (through UC-08) |
| **Related Project Plan task(s)** | T-07 (WBS-7.1, WBS-7.2) |
| **Related functional requirement(s)** | FR-43, FR-50, FR-51, FR-52, FR-53, FR-63 |

**Pre-condition(s):** The logged-in traveler has their route open at its current version.

**Main success flow:**
1. **Actor:** Removes a visit, moves one up or down, or adds a place found by name or category to a chosen day (FR-50 to FR-52).
2. **System:** Recalculates times, meals, totals and warnings, keeping the traveler's visits and order (UC-08; FR-43, FR-53).
3. **System:** Stores a new version and shows the day and map.

**Alternative flows:**
- **A1 — Closed visit or day too full (step 2):** Warns on that stop or day; the change stays.
- **A2 — No search result (step 1):** Says so; the traveler searches again or cancels.
- **A3 — First or last visit (step 1):** The first visit's "Move up" and the last visit's "Move down" are disabled.
- **A4 — Last visit of a day (step 1):** Its removal is disabled and rejected by the API; a hint suggests a text edit to change the number of days (FR-50).

**Exception / error flows:**
- **E1 — Route changed elsewhere (step 3):** Keeps the stored version and asks to reload (FR-63).
- **E2 — Routing service down (step 2):** New legs use marked straight-line estimates (FR-32).

**Post-condition(s):** On success, a new version keeps the traveler's order with current warnings; added places stay required and removed ones removed in later regenerations.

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
2. **System:** Checks 1–200 characters and saves it (FR-59).
3. **Actor:** Opens "My routes".
4. **System:** Lists saved routes, most recently changed first, and drafts separately (FR-60).
5. **Actor:** Opens a route.
6. **System:** Shows it as stored, flagging inactive places (UC-04).

**Alternative flows:**
- **A1 — Invalid title (step 2):** Asks for 1–200 characters; back to step 1.
- **A2 — No saved routes (step 4):** Empty list with a "New trip" link.
- **A3 — Rename (step 4; Should):** Checks the new title as in step 2 and shows the list again (FR-61).
- **A4 — Delete (step 4; Should):** On confirmation, deletes the route and its stops and shows the list again; cancelling changes nothing (FR-62).
- **A5 — Saved route open (step 1):** No save step; every edit is stored automatically (FR-59).

**Exception / error flows:**
- **E1 — Route changed elsewhere (step 2, A3, A4):** Keeps the stored version and asks to reload (FR-63).
- **E2 — Another user's route (step 5):** "Route not found" (FR-15).

**Post-condition(s):** Chosen actions persist, and A1, a cancelled A4 or E1 change nothing; saved routes stay until deleted, and any traveler's next generation removes drafts unchanged for 7 days (FR-64).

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
| **Goal / Purpose** | An administrator takes a closed place out of planning and checks the free-tier usage |
| **Actor(s)** | UT-03 — Administrator (primary) |
| **Related Project Plan task(s)** | T-02 (WBS-2.2); supports T-01 and T-11 |
| **Related functional requirement(s)** | FR-16, FR-60, FR-65, FR-66 |

**Pre-condition(s):** The administrator is logged in with the role `admin` (BR-08).

**Main success flow:**
1. **Actor:** Looks up a place by name on the API documentation page (no admin screens) and deactivates it.
2. **System:** Drops it from candidates and search; routes containing it show a warning when opened (FR-65, FR-60).
3. **Actor:** Opens the LLM usage summary (Could, FR-66).
4. **System:** Shows daily request counts by provider and outcome, with token totals.

**Alternative flows:**
- **A1 — Reactivate (step 1):** Picks the place from the list of administrator-deactivated places (Q-48) and reactivates it; it is offered again.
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
| **Goal / Purpose** | Travelers review places, and everyone can read the reviews |
| **Actor(s)** | UT-02 — Traveler (write and read); UT-01 — Guest (read) |
| **Related Project Plan task(s)** | T-12 (WBS-12.1) |
| **Related functional requirement(s)** | FR-67, FR-68 |

**Pre-condition(s):** The place is active; writing needs a login.

**Main success flow:**
1. **Actor:** Opens a place's details.
2. **System:** Shows its reviews, newest first, and the average rating.
3. **Actor:** The traveler gives a rating of 1–5 and optional text of up to 1,000 characters.
4. **System:** Stores the review and shows it with the new average.

**Alternative flows:**
- **A1 — Guest writes (step 3):** Asked to log in (HTTP 401); continues at step 3 after UC-02.
- **A2 — Invalid rating or text (step 4):** Names the problem; back to step 3.
- **A3 — Already reviewed (step 3):** The traveler's own review opens for editing; saving replaces it.

**Exception / error flows:**
- **E1 — Service unavailable (step 4):** Nothing is stored; the text stays in the form.

**Post-condition(s):** Reading changes nothing; stored reviews are public and their text never enters an LLM prompt (FR-68); after A1 without a login, A2 or E1 nothing is stored.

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

The diagram uses **Bachman notation**. Primary keys are `id`, except `categories` (`code`), the two link tables (both foreign keys) and `travel_times` (origin, destination and mode); `DatabaseSchema.md` (v1.4) is the data dictionary.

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

Every place has exactly one main category, and a category classifies zero or more places; extra categories and route interests are many-to-many links with composite keys (a place has zero or more extra categories, a route one or more interests). Opening intervals and fees belong to exactly one place, cached travel times to two (origin and destination); a place has zero or more of each, and missing hours and fees take its main category's defaults (FR-04). A user owns zero or more routes, each with exactly one owner and deleted with the account (FR-17). A route has zero or more stops, each in exactly one route; a stop visits at most one place (none for a meal break), and a place is in zero or more stops. An LLM call belongs to at most one route, none when generation failed or the route was deleted, and stores no prompt or answer (FR-28). The database also enforces these rules: `role` is `traveler` or `admin`, a saved route needs a title, a deactivated place stays referenced by existing routes, and `deactivated_by_admin_at` is set only on an inactive place (FR-65). Each route change increments `version`, and a stale edit gets 409 from the API (FR-63).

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

D1 to D5 hold the eleven tables of §5.1 (D1 the five place tables; D2 `routes`, `route_interests` and `route_stops`; D3 `users`; D4 `travel_times`; D5 `llm_calls`). Grouped flows: *credentials* are registration or login details; an *edit request* is a versioned text edit, manual change or place search, answered by an *edit reply*: a clarification question, place matches, a change summary or a conflict or limit notice; a *route request* opens, lists, saves, renames or deletes routes; an *admin request* searches places, lists deactivated ones, changes a status or asks for LLM usage. A *planning notice* is a field error, the daily limit or too few places; an *edited itinerary* carries its edit kind. Route prompts carry only candidates and trip values, edit prompts the traveler's text with e-mail addresses and phone numbers masked, and none the e-mail address, account identity or accommodation (NFR-15). Checks against D3 that keep each traveler to their own routes (FR-14 to FR-17) are not drawn.

#### 5.3.3 Level 2

<!-- Route planning: Deniz (candidate selection), İbrahim (LLM), Mustafa (validation, travel times, repair).
Place data loading: Deniz. Route editing, if the budget allows: İbrahim and Mustafa.
Reviewers: Deniz ↔ İbrahim, Mustafa → Celil. -->
<!-- Note: Parent process numbers and store IDs (`P1`, `P2`, `D1 Places`, `D2 Routes`) align with §5.3.2 Level 1 once fixed on Tue 24 Nov. -->

##### Level 2 — 1.0 Manage place data

<!-- Owner: Deniz · Reviewer: İbrahim. Source: images/dfd/level-2-place-data.drawio (PNG at 300% zoom, border 10). -->

![DFD Level 2 of 1.0 Manage place data](images/dfd/level-2-place-data.png)

Level 2 decomposes **1.0 Manage place data** (UC-09, UC-10) into four subprocesses balanced with Level 1: every external flow with UT-04, UT-07, UT-08 and D1 matches its parent boundary. **1.1 Collect raw places** queries UT-07 and emits *raw places & coverage report* to **1.2 Clean and enrich places**, which filters to Istanbul, deduplicates Wikidata IDs, overlays verified top-100 data and museum fees (FR-03, FR-05) and passes *cleaned places & completeness flags* to **1.3 Load and reconcile places**. **1.3** reads *category defaults & admin-deactivation flags* from D1, writes *upserted places, hours, fees & deactivations* while preserving incomplete categories and admin deactivations (FR-04, FR-06, FR-65), and returns *load & coverage summary* to UT-04. **1.4 Check live hours** compares *stored top-place hours* from D1 against UT-08 and outputs *hours discrepancy list* without writing Google data back to D1 (FR-07, NFR-30).

##### Level 2 — 2.0 Plan route

<!-- Shared diagram, source images/dfd/level-2-plan-route.drawio (PNG at 300% zoom, border 10). Celil drew 2.1 and 2.4;
Deniz added 2.2 and D1 (Active places from D1, Planning notice to UT-02, Candidates and Trip values to 2.3).
İbrahim adds 2.3 (Route prompt to UT-05, Proposed itinerary from it, LLM call record to D5, Draft itinerary and Candidates
to 4.0) using the names agreed on #64, re-exports the PNG and adds one sentence on the balance with Level 1. -->

![DFD Level 2 of 2.0 Plan route](images/dfd/level-2-plan-route.png)

**2.1 Check trip request** checks the *trip request* (FR-19) and the traveler's *generation count* for the day from D2 (FR-29); errors and the daily limit return as a *planning notice*, and a valid request goes on as the *checked trip request*. **2.2 Select candidate places** reads *active places* from D1, selects 30–60 ranked candidates matching the chosen interests and accommodation proximity while honouring required and removed stops and mainland Adalar exclusion (FR-22, FR-23), and either returns a *planning notice* to UT-02 when fewer places qualify than trip days or sends *candidates* and *trip values* to 2.3. **2.4 Store draft route** writes the *checked route* from 4.0 to D2 as a *draft route* and sends the *expired-draft deletion* (FR-27, FR-64).
