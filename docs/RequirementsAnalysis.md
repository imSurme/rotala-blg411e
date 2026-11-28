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
| 1.0 | 2026-11-29 | Group enAI | §1–§3 | Updated | Requirements Specification v1.0 condensed (rationale, sources and full verification stay there); CR-01 (#61); answered Q-29, Q-48, Q-52, Q-53, Q-59 to Q-64; optional T-12 to T-14 left out |
| 1.0 | 2026-11-29 | Group enAI | §4, §5 | Added | User Interface Model and Flow Diagrams |

---

## 1. Introduction

<!-- Owner: Hikmet · Reviewer: Celil. -->

Rotala plans personalised, day-by-day Istanbul trips. Rotala selects candidate places from **its own database**; an LLM only chooses, orders and explains them; a deterministic validation layer checks and repairs the route against opening hours, fees, travel times and daily load. Travelers edit the route in a sentence or by hand, see it on a map and save it.

This document condenses the Requirements Specification v1.0 and adds §4 and §5. IDs keep their meaning and priority; **shall**, **should** and **may** mark *Must*, *Should* and *Could*. `@SC-xx` names the Gherkin scenarios in `tests/acceptance/features/`.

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
| FR-01 | T-01 | D-01 | Rotala **shall** store each place's names, main/extra categories, coordinates, visit duration, hours (seasons, last entry), fees, status, source. | Must | `@SC-06` |
| FR-02 | T-01 | D-01 | Rotala **shall** hold ≥300 active Istanbul places across eight categories (museum, palace, historic, worship, viewpoint, park, market, attraction). | Must | `@SC-06` |
| FR-03 | T-01 | D-01 | Top-100 places (sitelinks, OSM completeness) **shall** have officially checked hours/fees (URL, date); unpublished fees: `synthetic` (FR-05) or `unknown`. | Must | `@SC-06` |
| FR-04 | T-01 | D-01 | Without place-specific hours or fees, Rotala **shall** apply its category `default`, or mark `unknown` (never closed/free). | Must | Integration test |
| FR-05 | T-01 | D-01 | Active `museum` places (main/extra category) **shall** have foreign and citizen fees, sourced or `synthetic` (no URL). | Must | `@SC-06` |
| FR-06 | T-01 | D-01 | Re-runs **shall not** duplicate places; complete runs **shall** deactivate missing places, skip incomplete/rejected categories (reported), keeping/counting admin-deactivated places (FR-65). | Must | `@SC-06`, `@SC-07` |
| FR-07 | T-01 | D-01 | Rotala **should** check selected places against Google Places for differing hours or closures without storing Google data (NFR-30). | Should | `@SC-06` |
| FR-08 | T-02 | D-02, D-05 | Rotala **shall** register a guest by e-mail and password and log them in. | Must | `@SC-01` |
| FR-09 | T-02 | D-02 | Registration **shall** assign only `traveler` and reject role or extra fields. | Must | `@SC-01` |
| FR-10 | T-02 | D-02, D-05 | Registration **shall** reject invalid/taken (case-insensitive) e-mails or passwords breaking NFR-08/09, naming the field. | Must | `@SC-01` |
| FR-11 | T-02 | D-02, D-05 | Valid login (e-mail, password) **shall** issue a 60-minute access token. | Must | `@SC-04` |
| FR-12 | T-02 | D-02 | Failed login **shall** return one generic message for unknown e-mail or wrong password. | Must | `@SC-04` |
| FR-13 | T-02 | D-05 | Logout **shall** clear the browser token; copied tokens stay valid until expiry (FR-11). | Must | `@SC-04` |
| FR-14 | T-02 | D-02 | Route operations without a valid token **shall** return HTTP 401. | Must | `@SC-04` |
| FR-15 | T-02 | D-02 | Travelers **shall** access only own routes; other users' routes **shall** return HTTP 404. | Must | `@SC-04` |
| FR-16 | T-02 | D-02 | Admin operations (FR-65, 66) **shall** require role `admin`; non-admins **shall** get HTTP 403. | Must | `@SC-07` |
| FR-17 | T-02 | D-02, D-05 | Password-confirmed account deletion **should** be supported and **shall** remove routes and reject tokens. | Should | `@SC-04` |
| FR-18 | T-03 | D-02, D-05 | Trip requests **shall** accept: start date, 1–7 days, TL budget, tier (economy/mid-range/high), pace (relaxed/normal/intensive), visitor (foreign default/citizen), interests, optional accommodation. | Must | `@SC-01` |
| FR-19 | T-03 | D-02, D-05 | Requests **shall** reject per invalid field: past date (Istanbul), days ≠ 1–7, budget ≤0, no interest, unknown option, accommodation outside Istanbul. | Must | `@SC-05` |
| FR-20 | T-03 | D-05 | Rejected trip forms **should** retain all entered values so only invalid fields need fixing. | Should | `@SC-05` |
| FR-21 | T-03, T-04 | D-05 | During generation, UI **should** show progress and block duplicate submissions. | Should | Delayed-mock E2E |
| FR-22 | T-04 | D-01, D-03 | Candidates **shall** be 30–60 active interest-matched places (popularity/proximity), excluding Adalar on mainland stays (unless FR-23); fewer than days: none. | Must | `@SC-01` |
| FR-23 | T-04, T-06, T-07 | D-03 | Candidates **shall** include all active required places (even outside interests/>60), exclude removed ones, and omit inactive ones (FR-41). | Must | `@SC-01`, `@SC-02` |
| FR-24 | T-04 | D-03 | The LLM **shall** only choose/order candidates into trip days (1–13 visits/day, BR-04), explaining each in ≤200 chars. | Must | `@SC-01` |
| FR-25 | T-04 | D-03 | LLM answers **shall** match route format, using only distinct candidates (1–13 visits/day); else re-asked ≤2 times (BR-12). | Must | `@SC-01`, `@SC-08` |
| FR-26 | T-04 | D-03 | On provider error/timeout/rate-limit, fallback **shall** run; with no usable answer, Rotala orders candidates unexplained and says so. | Must | `@SC-08` |
| FR-27 | T-04, T-09 | D-02 | Every generated route **shall** be stored immediately as the traveler's draft and shown. | Must | `@SC-01` |
| FR-28 | T-04, T-11 | D-03 | Every LLM call **shall** log purpose, provider, model, tokens, duration, outcome — never prompt or answer. | Must | Unit test |
| FR-29 | T-04 | D-02 | Travelers **should** get ≤5 generations and ≤20 text edits per Istanbul day (configurable, BR-11) and reset time. | Should | `@SC-05` |
| FR-30 | T-05 | D-04 | Each day **shall** start at the day window (BR-11) from any accommodation; visits follow legs, may wait, last their visit time. | Must | Unit test |
| FR-31 | T-05 | D-04 | Walk/drive times **shall** come from routing service, cached per pair/direction/mode; estimates re-fetched, accommodation legs uncached. | Must | Integration test |
| FR-32 | T-05 | D-04 | On routing failure or unroutable pair, Rotala **shall** use straight-line estimates (BR-11) marked estimated. | Must | `@SC-01` |
| FR-33 | T-05 | D-04 | Legs **shall** walk when ≤20 min (or traveler's lower limit, FR-45), else drive; legs cost 0 (BR-05). | Must | Unit test |
| FR-34 | T-05 | D-04 | Visits **shall** be open, closed, or unknown (BR-02): open fits one date-valid interval by last entry; unknown ≠ closed. | Must | `@SC-01` |
| FR-35 | T-05 | D-04 | Total cost **shall** sum visitor fees (BR-01), meals, transport (BR-11) vs. budget; unknown fees form lower bound (BR-05). | Must | `@SC-01`, `@SC-05` |
| FR-36 | T-05 | D-04 | Days **shall** check pace load (visit+travel minutes, BR-11) and day window; meals/waiting excluded. | Must | `@SC-01` |
| FR-37 | T-05 | D-04 | Days **shall** place lunch/dinner in windows at level estimate (BR-11); revalidation replaces them; late meals warned. | Must | `@SC-01` |
| FR-38 | T-05 | D-04 | For generated/text-edited routes, Rotala **shall** reorder daily visits to cut travel, never increasing it or closing visits. | Must | `@SC-01` |
| FR-39 | T-05 | D-04 | Failed FR-34–36 checks on generated/text-edited routes **shall** repair via reorder/replace/remove (non-required) or ≤2 LLM fixes (BR-12). | Must | `@SC-01`, `@SC-05` |
| FR-40 | T-05 | D-04 | Unrepairable violations **shall** keep best route (most required, then fewest violations, then shortest travel), warned at stop/day/route. | Must | `@SC-05` |
| FR-41 | T-05 | D-04 | Unschedulable required places (closed all days, inactive) **shall** stay required, off timeline, warned by name with reason. | Must | `@SC-01` |
| FR-42 | T-05 | D-04 | Warnings **shall** flag uncertain hours/fees (Q-53), prayer times, estimates, closures, overruns, late meals, unavailable places, missing explanations. | Must | `@SC-01` |
| FR-43 | T-05, T-06, T-07 | D-02, D-04 | After any edit, timeline, totals, warnings **shall** recompute before display; staying visits keep planned cost (BR-01). | Must | `@SC-03` |
| FR-44 | T-06 | D-05 | Rotala **shall** let travelers type an edit request for any open route (draft or saved). | Must | `@SC-02` |
| FR-45 | T-06 | D-03 | Edit requests **shall** parse into: budget, category weight (more/less/none), leg walk limit, 1–7 days, add/remove place (BR-13). | Must | `@SC-02` |
| FR-46 | T-06 | D-03 | Unclear, unsupported, or unknown-place requests **shall** keep route unchanged and return a question or supported changes. | Must | `@SC-02` |
| FR-47 | T-06 | D-02, D-03, D-04 | Parsed changes **shall** apply and persist across regenerations; affected days replan/adjust, then validate/repair (FR-38–43). | Must | `@SC-02` |
| FR-48 | T-06 | D-05 | After text edits, Rotala **should** summarize changes (e.g. "Budget set to 3,000 TL; Galata Tower removed"). | Should | `@SC-02` |
| FR-49 | T-06 | D-03 | Text edit requests **should** work in Turkish and English. | Should | `@SC-02` |
| FR-50 | T-07 | D-02, D-05 | Travelers **shall** remove any visit except a day's last visit. | Must | `@SC-03` |
| FR-51 | T-07 | D-02, D-05 | Travelers **shall** move a visit up/down one position within its day (meals re-placed, FR-37). | Must | `@SC-03` |
| FR-52 | T-07 | D-02, D-05 | Travelers **shall** add an active unvisited place to a day via name (case/Turkish-insensitive) or category search. | Must | `@SC-03` |
| FR-53 | T-07 | D-02, D-04 | Manual edits **shall** keep chosen visits/order, only warning problems; regenerations **shall** keep additions and exclude removals. | Must | `@SC-03` |
| FR-54 | T-08 | D-05 | Days **shall** list stops (name, category, times, leg time/mode, cost, explanation, warnings) plus day/route totals (cost, transport, travel, remaining budget). | Must | E2E; component tests |
| FR-55 | T-08 | D-05 | Selecting a visit **shall** show address, website, date hours/status, planned cost, and current visitor-type fee with source/`synthetic`. | Must | Component; E2E |
| FR-56 | T-08 | D-05 | Daily visits **shall** appear numbered/connected on a map with distinct accommodation marker; meals have no marker. | Must | `@SC-01` |
| FR-57 | T-08 | D-05 | Maps and OSM-data pages **shall** show "© OpenStreetMap contributors" linked to its copyright page. | Must | `@SC-01` |
| FR-58 | T-08 | D-05 | Rotala **shall** display every warning as plain-language text beside its stop, day, or route — never codes. | Must | `@SC-01` |
| FR-59 | T-09 | D-02, D-05 | Travelers **shall** save drafts with 1–200-char titles; saved routes **shall** persist until deleted, auto-saving edits. | Must | `@SC-04` |
| FR-60 | T-09 | D-02, D-05 | Saved routes **shall** list newest-changed first (title, date, days, updated), drafts separately with expiry; routes open as stored, inactive stops flagged. | Must | `@SC-04`, `@SC-07` |
| FR-61 | T-09 | D-02, D-05 | Rotala **should** let travelers rename a saved route. | Should | Integration; E2E |
| FR-62 | T-09 | D-02, D-05 | Rotala **should** let travelers delete a saved route after confirmation. | Should | `@SC-04` |
| FR-63 | T-06, T-07, T-09 | D-02 | Changes based on a stale route version **shall** return HTTP 409 without modifying data. | Must | `@SC-04` |
| FR-64 | T-09 | D-02 | Generations **shall** delete drafts unchanged ≥7 days (except active edits, BR-07); saved routes **shall never** auto-delete. | Must | `@SC-04` |
| FR-65 | T-02, T-01 | D-02 | Admins **should** deactivate/reactivate places and list admin-deactivated ones (API-only); these **shall** stay out of candidates/search across loads. | Should | `@SC-07` |
| FR-66 | T-02, T-11 | D-02 | Admins **may** view daily LLM request counts and token totals by provider and outcome. | Could | Integration test |

**Business rules.**

<!-- BR-01 to BR-13 in ID order. BR-01 to BR-05: Mustafa. BR-06 to BR-10: Celil. BR-11 to BR-13: İbrahim (#64). -->

- **BR-01 Fee lookup.** Uses visitor-type fee, else standard, else category default unless status `unknown` (Q-59); otherwise unknown, never free. EUR converts via one rate (0.01 TL); edits keep planned costs.
- **BR-02 Opening hours.** Only date-valid intervals count (none: unknown; none that weekday: closed); visits fit one interval by last entry; past-midnight belongs to start day.
- **BR-03 Defaults.** Category defaults are never more optimistic than real places; default/unknown hours and fees warn (FR-42, Q-53).
- **BR-04 Route shape.** 1–7 days; 1–13 visits + 2 meals/day; each place once; meals have no location (next leg starts from prior visit).
- **BR-05 Budget scope.** Covers one traveler's fees, meals, transport — not accommodation/shopping; unknown fees make total a lower bound (FR-35).
- **BR-06 Persistent edits.** Budget, category weights, walk limit, days, required/removed places persist across regenerations; latest edit wins.
- **BR-07 Drafts.** Unsaved routes are drafts; drafts unchanged ≥7 days delete on any next generation.
- **BR-08 Roles.** Registration creates `traveler` only; `admin` accounts are managed solely via CLI setup command (env credentials).
- **BR-09 Text.** Max lengths: 200 chars (names, titles, labels, LLM explanations), 1,000 (descriptions, stored explanations), 254 (e-mail); required fields non-empty, empty optional → null.
- **BR-10 Versions.** Each route change increments `version`; change requests carry base `version` (FR-63).
- **BR-11 Day settings** (configurable). Window 09:00–22:00; load 300/420/480 min (relaxed/normal/intensive). Lunch 12:00–14:00, dinner 18:00–20:00 (60 min); meals 350/500, 800/1,200, 1,800/3,000 TL and transport 200/500/1,000 TL/day (economy/mid/high). Walk ≤20 min (or lower limit), else drive; straight-line 5/25 km/h on 1.3× distance. Quota: 5 generations, 20 text edits/day (FR-29).
- **BR-12 LLM budget.** ≤3 attempts per generation/edit: main (Gemini 3.5 Flash Lite) → fallback (Groq `openai/gpt-oss-120b`) → generation-only backup (Gemini 3.8 Flash). 10 s/call timeout; ≤2 repair calls (FR-39); after 25 s Rotala orders itself, and edit parsing stops at 15 s (Q-63); all calls logged (FR-28).
- **BR-13 Edit cases.** Changes apply atomically (NFR-05). Contradictions, ambiguity, missing values (Q-60), invalid day, zero-interest ask clarification; unknown places / days outside 1–7 change nothing (Q-61). Walk >20 min or no-op add/remove are skipped and reported. "Less" resets preferred category else asks (Q-64); fewer days drop trailing days; answers return with question + original request (Q-62).

### 2.2 Non-functional Requirements

<!-- Owner: Mustafa · Reviewer: Celil · Budget: 600 words, with EI-01 to EI-09, C-01 to C-06 and A-01 to A-07.
NFR-01 to NFR-32. Q-29 answered: English UI only, so NFR-31 loses "(Turkish TBD, Q-29)". -->

| Requirement ID | Quality | Non-functional requirement | Scope | Verification |
|---|---|---|---|---|
| NFR-01 | Performance | 3-day generation **shall** finish ≤30 s (18/20 samples). | FR-22–FR-43 | Load test |
| NFR-02 | Performance | Text edit **should** finish ≤30 s (18/20 samples). | FR-44–FR-49 | Load test |
| NFR-03 | Performance | Other API requests & manual edits **shall** finish ≤2 s (p95). | API | Load test |
| NFR-04 | Reliability | External failures **shall** degrade with notice, never crash. | FR-26, FR-32 | Fault injection |
| NFR-05 | Reliability | Route updates **shall** be atomic (all-or-nothing). | FR-27, FR-47, FR-50–FR-63 | Integration test |
| NFR-06 | Availability | One release **shall** run on cloud and locally with health checks. | System | Rehearsal |
| NFR-07 | Security | Passwords **shall** be stored as Argon2id hashes only; never logged/returned. | FR-08, FR-17 | Unit test |
| NFR-08 | Security | Passwords **shall** be 8–128 chars, no composition rules. | FR-08, FR-10 | API test |
| NFR-09 | Security | Top 3,000 common passwords **shall** be rejected (case-insensitive). | FR-08, FR-10 | API test |
| NFR-10 | Security | JWT **shall** use env secret; HTTPS; frontend-only CORS. | FR-11, FR-14 | Tests |
| NFR-11 | Security | 10 failures/account+IP in 15 min **should** block 15 min. | FR-11, FR-17 | API test |
| NFR-12 | Security | Inputs **shall** be validated (BR-09), unknown fields rejected, external text escaped. | System | API, E2E |
| NFR-13 | Security | Secrets **shall never** be committed; CI scans every PR. | Repo | gitleaks |
| NFR-14 | Security | Traveler/place text **shall** pass to LLMs as data only. | FR-24–FR-26, FR-45 | Injection tests |
| NFR-15 | Privacy | E-mail, identity, accommodation **shall never** reach LLMs/logs. | System | Tests, logs |
| NFR-16 | Privacy | Registration **should** display a KVKK Art. 10 notice. | FR-08 | E2E |
| NFR-17 | Usability | 5 non-team users **shall** finish main flow unaided. | UT-02 | User test |
| NFR-18 | Usability | Messages **shall** be plain language, no codes/traces. | UI | Checklist |
| NFR-19 | Usability | Screens **shall** avoid horizontal scroll (360–1920 px). | UI | Playwright |
| NFR-20 | Accessibility | UI **should** meet WCAG 2.2 AA 1.4.3, 2.5.8, 2.1.1. | UI | axe |
| NFR-21 | Compatibility | UI **shall** work in current desktop/mobile browsers. | UI | Playwright |
| NFR-22 | Maintainability | Backend coverage **shall** stay ≥80%; merges need green CI. | Backend | CI gate |
| NFR-23 | Maintainability | Every endpoint **shall** appear in OpenAPI. | API | Contract |
| NFR-24 | Maintainability | Code **shall** cite req IDs; requirements change via CR only. | Code, tests | Review |
| NFR-25 | Portability | System **shall** run via Docker Compose and Render+Neon. | System | Deploy |
| NFR-26 | Cost | All services **shall** stay on free tiers; LLM usage tracked. | System | Sprint review |
| NFR-27 | Data | Places, hours, fees **shall** come from DB, never LLM. | FR-24–FR-43 | Tests |
| NFR-28 | Accuracy | Amounts **shall** be exact decimal TL; times Istanbul time. | FR-30, FR-35 | Unit tests |
| NFR-29 | Legal | Map **shall** credit OSM and follow tile policy. | FR-56, FR-57 | E2E |
| NFR-30 | Legal | Google Places data **shall not** be stored or shown. | FR-07 | Test |
| NFR-31 | Localization | UI **shall** be English, TL currency, 24-hour times. | UI | E2E |
| NFR-32 | Operability | Backend **should** log requests without personal data. | Backend | Log check |

**Notes.** NFR-01–03 measured post-warm-up (EI-08). *Interfaces:* **EI-01–07** = §3.1 UT-05–09; **EI-08** = Render/Neon. *Constraints:* **C-01** Charter stack; **C-02** LLM only selects/orders/explains/parses; **C-03** free tiers; **C-04** Istanbul web app; **C-05** PR reviews, `v1.0.0` 25 Dec; **C-06** ODbL, CC0, no Google content. *Assumptions:* **A-01** online browser; **A-02** single traveler/route; **A-03** free tiers hold; **A-04** top-100 rechecked pre-demo; **A-05** closures deactivated; **A-06** manual EUR rate; **A-07** KVKK-minded prototype.

---

## 3. Use Cases

### 3.1 User Types

<!-- Owner: Hikmet (shared) · Budget: 900 words for 3.1 and 3.2 together. UT-01 to UT-09; UT-10 (optional T-13) is out. -->

| ID | Actor | Role / description | Typical actions | FRs |
|---|---|---|---|---|
| UT-01 | Guest | Unauthenticated visitor | Register, log in | FR-08–12 |
| UT-02 | Traveler | Logged-in user (P-01, P-02) | Plan, view, edit, save routes; delete account | FR-13–15, 17–64 |
| UT-03 | Administrator | Team `admin` (P-03), also traveler | Deactivate places via API; LLM usage (Could) | FR-16, 65–66 |
| UT-04 | Data maintainer | Team member running pipeline (P-03) | Load/verify places; Google Places check | FR-01–07 |
| UT-05 | LLM provider | External: Gemini, Groq fallback (EI-01, EI-02) | Select/order/explain; parse edits; repair | FR-24–26, 28, 39, 45–46, 49 |
| UT-06 | Routing service | External: OpenRouteService (EI-03) | Walk/drive times | FR-31–32 |
| UT-07 | Place data sources | External: Overpass, Wikidata (EI-04, EI-05) | Raw place data | FR-01–02, 06 |
| UT-08 | Google Places API | External (EI-06) | Live hours/status verification | FR-07 |
| UT-09 | Map tile server | External: OSM tiles (EI-07) | Map images | FR-56–57 |

**Access:** protected endpoints enforce roles: travelers reach only own routes (FR-15); only admins modify places (FR-16); admins come only from CLI setup (BR-08).

### 3.2 User Scenarios

#### Personas

<!-- P-01 to P-03. -->

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|
| P-01 | Elena Rostova, 28 | UT-01, UT-02 | Berlin architect; 3 days from 26 Dec; foreign, mid-range, relaxed; Sultanahmet hotel | Museums, palaces, historic sites with reliable hours; walks; laptop, then phone |
| P-02 | Caner Yılmaz, 22 | UT-01, UT-02 | Ankara student, Turkish citizen; weekend (19–20 Dec); economy, intensive | Phone only, may write Turkish; viewpoints, parks, bazaars; changes plans often |
| P-03 | Zeynep Arslan, 23 | UT-03, UT-04 | Team member running the pipeline, also administrator | Re-runnable scripts, clear reports, quick removal of closed places; data licences |

#### Scenario Narratives

<!-- SC-01 to SC-08, two or three sentences each, by the owner of the scenario's main WBS activity. -->

**SC-01 — Elena plans three cultural days** (*P-01 · FR-08–11, FR-18, FR-22–27, FR-30–42, FR-54–58*)

Elena registers and requests 3 relaxed mid-range days (15,000 TL, foreign visitor, Sultanahmet accommodation) for museums, palaces, and historic sites. Rotala returns a 3-day draft with meals, verified hours, warnings for prayer times/defaults, and a numbered OSM map.

**SC-02 — Caner trims his weekend in plain words** (*P-02 · FR-23, FR-43–49*)

Caner types "Lower budget to 2600 TL, remove Galata Tower" on his 3,400 TL draft; Rotala replans with free stops and summarizes both changes. "Make it cheaper" triggers a question; adding a day keeps the tower out.

**SC-03 — Elena rearranges a day by hand** (*P-01 · FR-43, FR-50–53, FR-58*)

Elena moves Spice Bazaar above Archaeology Museums: Rotala keeps her order, recalculates legs, redraws the map, and warns on last entry. She adds Süleymaniye via "suleymaniye" and removes a stop; later edits keep both.

**SC-04 — Elena saves her plan and uses it during the trip** (*P-01 · FR-11–15, FR-17, FR-59–64*)

Elena saves "Cultural Istanbul" and reopens it on mobile after session expiry. A stale tab's edit returns 409. Only she can view it, stored until she deletes it or her account.

**SC-05 — Caner plans a tight weekend on his phone** (*P-02 · FR-05, FR-18–21, FR-29, FR-35, FR-39, FR-40*)

Caner's invalid past-date/no-interest request flags both fields while keeping his inputs. With 3,000 TL (economy, citizen), Rotala uses citizen fees, schedules Grand Bazaar Saturday, swaps a paid tower for a free viewpoint, warns if budget falls below estimates, and enforces the daily limit.

**SC-06 — Zeynep refreshes and verifies the place data** (*P-03 · FR-01–07, FR-65*)

Zeynep refreshes places; markets time out, so none deactivates. Complete runs deactivate vanished places, keep admin-deactivated ones inactive, and repeat idempotently. She verifies top-100 hours/fees, adds synthetic museum fees, and checks Google without storing it.

**SC-07 — Zeynep handles a temporary closure** (*P-03 · FR-06, FR-16, FR-60, FR-65, FR-66*)

Admin Zeynep deactivates a closed museum via API: new routes/searches skip it, saved routes flag it, and reloads keep it inactive. She views daily LLM usage; traveler deactivation gets 403.

**SC-08 — The LLM is busy while Elena plans** (*P-01 · FR-25, FR-26, FR-28*)

Primary LLM rate-limits Elena; Rotala falls back and returns her route seconds later. If both fail, Rotala orders candidates unexplained ("Explanations are not available for this route"), logs failures, and hides technical errors.

#### User Stories Linked to the Project Plan

<!-- US-01 to US-27, one line each, by the owner of the story's WBS activity. -->

| User story ID | Scenario ID | Project Plan WBS activity ID | User story |
|---|---|---|---|
| US-01 | SC-06 | WBS-1.1 | As a data maintainer, I want eight categorized place sets with coverage reports for real routes. |
| US-02 | SC-06 | WBS-1.2 | As a data maintainer, I want idempotent loads preserving admin deactivations for database consistency. |
| US-03 | SC-01, SC-06 | WBS-1.3 | As a traveler, I want officially verified top-place hours and fees to trust my plan. |
| US-04 | SC-06 | WBS-1.4 | As a data maintainer, I want a non-persistent Google Places check to spot hours drift. |
| – | – | WBS-2.1 | No user story: internal schema and migrations. |
| US-05 | SC-01, SC-04 | WBS-2.2 | As a traveler, I want an account so only I access my routes. |
| US-06 | SC-07 | WBS-2.2 | As an admin, I want place deactivation and LLM usage views to protect routes/quotas. |
| US-07 | SC-01, SC-04 | WBS-2.3 | As a mobile guest, I want quick login/register pages returning me where I was. |
| US-08 | SC-05 | WBS-3.1 | As a traveler, I want each invalid trip field named so I can fix it. |
| US-09 | SC-01, SC-05 | WBS-3.2 | As a traveler, I want dates, budget, pace, visitor type, interests, hotel in one form. |
| US-10 | SC-01, SC-02 | WBS-4.2 | As a traveler, I want active interest-matched places near my hotel, honouring required/removed stops. |
| US-11 | SC-08 | WBS-4.3 | As a traveler, I want a route even when AI fails so I am unblocked. |
| US-12 | SC-01, SC-05, SC-08 | WBS-4.4 | As a traveler, I want day-by-day plans of real places with short reasons. |
| US-13 | SC-01 | WBS-5.1 | As a traveler, I want realistic walk/drive times (marked when estimated) for achievable days. |
| US-14 | SC-01, SC-05 | WBS-5.2 | As a traveler, I want warnings for closures, unknown fees, overspending, or overfull days. |
| US-15 | SC-01, SC-05 | WBS-5.3 | As a traveler, I want Rotala to reorder/replace stops automatically for a feasible plan. |
| US-16 | SC-02 | WBS-6.1 | As a traveler, I want to type changes and get asked when unclear. |
| US-17 | SC-02 | WBS-6.2 | As a traveler, I want text edits applied and rechecked while keeping earlier changes. |
| US-18 | SC-02 | WBS-6.3 | As a mobile traveler, I want an inline edit box and change summaries. |
| US-19 | SC-03 | WBS-7.1 | As a traveler, I want manual edits preserved as made, only flagging problems. |
| US-20 | SC-03 | WBS-7.2 | As a traveler, I want quick buttons to remove, reorder, or add searched places. |
| US-21 | SC-01, SC-03 | WBS-8.1 | As a traveler, I want daily times, costs, reasons, and plain-language warnings listed clearly. |
| US-22 | SC-01 | WBS-8.2 | As a traveler, I want each day's stops numbered on a map with my hotel. |
| US-23 | SC-04, SC-07 | WBS-9.1 | As a traveler, I want routes saved to my account for any device. |
| US-24 | SC-04 | WBS-9.2 | As a traveler, I want one list to open, rename, or delete saved trips. |

### 3.3 Use Case Diagrams

<!-- Owner: Hikmet · Budget: 200 words. One whole-system diagram and one per major functionality
(as in RequirementsSpec.md §3.3.2–3.3.6; the optional diagram is out). Diagrams must appear as pictures in the PDF. -->

UML use case notation (Mermaid sources in `docs/images/uc/`): «actor» boxes are primary actors, «system» boxes external systems, rounded shapes use cases, lines associations, dotted arrows «include».

#### 3.3.1 Whole-System Use Case Diagram

![Whole system](images/uc/uc-whole-system.png)

UC-08 has no actor: UC-03, UC-05 and UC-06 include it. T-10 and T-11 are process tasks without use cases.

#### 3.3.2 Functionality-Specific Use Case Diagrams

![Accounts](images/uc/uc-accounts.png)

**Accounts** (T-02): account deletion is part of UC-02.

![Planning](images/uc/uc-planning.png)

**Planning** (T-03 to T-05): UC-08 uses the routing service and may ask the LLM to repair.

![Editing](images/uc/uc-editing.png)

**Editing** (T-06, T-07): after a manual edit, UC-08 only recalculates and warns (FR-53).

![Route view and saved routes](images/uc/uc-route-view-saved.png)

**Route view and saved routes** (T-08, T-09).

![Place data and administration](images/uc/uc-place-data-admin.png)

**Place data and administration** (T-01, T-02): the pipeline runs outside the app.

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
| T-05 | FR-30 to FR-43 | UC-08 | SC-01, SC-03, SC-05 |
| T-06 | FR-44 to FR-49 | UC-05 | SC-02 |
| T-07 | FR-50 to FR-53 | UC-06 | SC-03 |
| T-08 | FR-54 to FR-58 | UC-04 | SC-01, SC-03 |
| T-09 | FR-59 to FR-64 | UC-07 | SC-04, SC-07 |
| T-10, T-11 | Process tasks (NFR-01–26; FR-28, FR-66 support T-11) | – | – |
| T-12–T-14 | optional (Could), not in the baseline; see RequirementsSpec.md | – | – |

#### 3.4.2 UC-01 — Register an account

<!-- Celil -->

- **Goal:** A guest gets an account to plan and keep routes · **Actors:** UT-01 — Guest (primary)
- **Tasks:** T-02 (WBS-2.2, WBS-2.3) · **FRs:** FR-08, FR-09, FR-10

**Pre:** Not logged in.

**Main:**
1. Guest submits e-mail and password on "Register" (shows password rules, privacy notice).
2. System checks e-mail format, case-insensitive uniqueness, and password rules.
3. System creates active `traveler` (hash only), logs guest in, opens "New trip".

**Alt:**
- **A1 — Taken e-mail (2):** Says so with login link (UC-02); back to 1.
- **A2 — Invalid input (2):** Names invalid fields/rules, keeping e-mail; back to 1.
- **A3 — Role/extra field (2):** Rejected (FR-09); back to 1.

**Err:**
- **E1 — Service unavailable (3):** Asks to retry later.

**Post:** Logged-in traveler; A1–A3/E1 create no account.

#### 3.4.3 UC-02 — Log in and log out

<!-- Celil -->

- **Goal:** A user starts and ends a session that protects their routes · **Actors:** UT-01 — Guest (log in); UT-02 — Traveler (log out, delete account); UT-03 — Administrator (log out)
- **Tasks:** T-02 (WBS-2.2, WBS-2.3) · **FRs:** FR-11, FR-12, FR-13, FR-14, FR-17

**Pre:** An active account.

**Main:**
1. Guest submits e-mail/password directly or from a protected page.
2. System verifies credentials, logs login time, issues 60-min token, opens target page or "My routes".
3. User logs out.
4. System clears browser token; opens login.

**Alt:**
- **A1 — Wrong credentials (2):** Single message for either error; back to 1.
- **A2 — Too many failures (2; Should):** 10/account+IP in 15 min blocks 15 min (429, states wait, NFR-11).
- **A3 — Token expired (after 2):** Re-login returns to page; routes unchanged.
- **A4 — Delete account (3; Should):** Password-confirmed deletion removes account/routes, rejects tokens (BR-08).

**Err:**
- **E1 — Service unavailable (2):** Reports login unavailable.

**Post:** Only own routes reachable while logged in; A1/A2/E1 issue no token.

#### 3.4.4 UC-03 — Plan a trip route

<!-- Shared; checked by its owners on #68 (Deniz: 2, A2, A3). Four steps after Celil's review of 26 Nov. -->

- **Goal:** A traveler gets a feasible, explained day-by-day route · **Actors:** UT-02 — Traveler (primary); UT-05 — LLM provider, UT-06 — Routing service (through UC-08)
- **Tasks:** T-03 (WBS-3.1, WBS-3.2), T-04 (WBS-4.2 to WBS-4.4); T-05 through UC-08 · **FRs:** FR-18 to FR-29, FR-64; FR-30 to FR-43 through UC-08

**Pre:** Logged-in traveler; DB has active places.

**Main:**
1. Traveler submits "New trip".
2. System validates request, shows progress, blocks double submit, selects candidates.
3. System asks LLM to choose/order/explain candidates (no PII) and checks format.
4. System validates/repairs (includes UC-08), saves draft, purges ≥7-day drafts, opens UC-04.

**Alt:**
- **A1 — Invalid request (2):** Names invalid fields, keeps values; back to 1.
- **A2 — <30 matches (2):** Uses all.
- **A3 — Fewer matches than days (2):** No route; suggests more interests/fewer days; back to 1.
- **A4 — Invalid LLM output (3):** Retries ≤2 times, else A6.
- **A5 — Provider failure (3):** Uses fallback.
- **A6 — No usable answer (3):** Orders candidates unexplained and says so.
- **A7 — Daily limit (2; Should):** States reset time; ends.

**Err:**
- **E1 — Unexpected error (2–4):** Plain message, values kept, no draft (NFR-05).
- **E2 — Login expired (2):** UC-02 A3, then retries.

**Post:** Draft owned by traveler from candidates only; LLM calls logged (FR-28); A1/A3/A7/E1 create no route.

#### 3.4.5 UC-04 — View route and map

<!-- Hikmet -->

- **Goal:** A traveler sees what to do each day, when, where and at what cost · **Actors:** UT-02 — Traveler (primary); UT-09 — Map tile server (secondary)
- **Tasks:** T-08 (WBS-8.1, WBS-8.2) · **FRs:** FR-54, FR-55, FR-56, FR-57, FR-58, FR-60

**Pre:** Logged-in traveler opens own route (from UC-03/05/06/07).

**Main:**
1. System shows day 1: totals, remaining budget, stops (times, legs, costs, explanations, text warnings).
2. System maps visits in order with hotel marker and OSM credit.
3. Traveler picks another day or a stop.
4. System shows that day or stop details.

**Alt:**
- **A1 — Inactive place (1):** Flagged unavailable.
- **A2 — No map tiles (2):** List stays usable.
- **A3 — Phone (1):** List and map stack (NFR-19).

**Err:**
- **E1 — Missing/unowned (1):** "Route not found" (FR-15).
- **E2 — Logged out (1):** Login (UC-02), then route.

**Post:** Route viewed; no data changed.

#### 3.4.6 UC-05 — Edit route in natural language

<!-- İbrahim (WBS-6.1, WBS-6.2); Hikmet checks the UI steps (WBS-6.3). -->

- **Goal:** A traveler changes the route by typing a sentence · **Actors:** UT-02 — Traveler (primary); UT-05 — LLM provider; UT-06 — Routing service (through UC-08)
- **Tasks:** T-06 (WBS-6.1 to WBS-6.3) · **FRs:** FR-23, FR-43 to FR-49, FR-63

**Pre:** Route open at current version.

**Main:**
1. Traveler types a change (e.g. "Remove Galata Tower").
2. System masks contact data and parses supported changes.
3. System applies/persists changes, replans, validates (UC-08).
4. System stores new version and shows change summary.

**Alt:**
- **A1 — Unclear (2):** Asks; answer returns with question.
- **A2 — Unsupported (2):** Lists supported changes.
- **A3 — Unknown place (2):** Offers place search.
- **A4 — Days outside 1–7 (2):** States 1–7 days.
- **A5 — Budget below estimates (3):** Applies and warns.
- **A6 — Turkish (2):** Handled like English.

**Err:**
- **E1 — Stale version (4):** No save; prompts reload.
- **E2 — No LLM (2):** Points to manual edit.

**Post:** New version stored; else unchanged.

#### 3.4.7 UC-06 — Edit route manually

<!-- Celil (WBS-7.1) and Hikmet (WBS-7.2). Drafted by Celil; Hikmet checks the UI steps. -->

- **Goal:** A traveler changes visits as they want and sees the consequences · **Actors:** UT-02 — Traveler (primary); UT-06 — Routing service (through UC-08)
- **Tasks:** T-07 (WBS-7.1, WBS-7.2) · **FRs:** FR-43, FR-50, FR-51, FR-52, FR-53, FR-63

**Pre:** Route open at current version.

**Main:**
1. Traveler removes a visit, moves one up/down, or adds a searched place to a day.
2. System recalculates times, meals, totals, warnings in traveler's order (UC-08).
3. System stores new version; updates day and map.

**Alt:**
- **A1 — Closed/overloaded (2):** Warns stop/day; change stays.
- **A2 — No search match (1):** Says so; retry/cancel.
- **A3 — First/last visit (1):** Move up/down disabled.
- **A4 — Day's last visit (1):** Removal disabled/refused; hints changing days via text edit.

**Err:**
- **E1 — Stale version (3):** No save; prompts reload.
- **E2 — Routing down (2):** New legs use marked straight-line estimates (FR-32).

**Post:** Regenerations keep additions and exclude removals.

#### 3.4.8 UC-07 — Save and manage routes

<!-- Celil (WBS-9.1) and Hikmet (WBS-9.2). Drafted by Celil; Hikmet checks the UI steps. -->

- **Goal:** A traveler keeps routes and later finds, renames or deletes them · **Actors:** UT-02 — Traveler (primary)
- **Tasks:** T-09 (WBS-9.1, WBS-9.2) · **FRs:** FR-15, FR-59, FR-60, FR-61, FR-62, FR-63, FR-64

**Pre:** Logged in.

**Main:**
1. Traveler saves open draft with a title.
2. System validates 1–200 chars and saves.
3. Traveler opens "My routes".
4. System lists saved routes (newest first) and drafts separately; chosen route opens as stored with inactive stops flagged (UC-04).

**Alt:**
- **A1 — Invalid title (2):** Requests 1–200 chars; back to 1.
- **A2 — Empty list (4):** Links to "New trip".
- **A3 — Rename (4; Should):** Validated like step 2 and saved; returns to list.
- **A4 — Delete (4; Should):** Confirmed deletion removes route/stops; returns to list.
- **A5 — Saved route open (1):** Edits auto-save.

**Err:**
- **E1 — Stale version (2, A3, A4):** No save; prompts reload.
- **E2 — Unowned route (4):** "Route not found".

**Post:** Saved routes persist until deleted; A1, cancelled A4, E1 change nothing.

#### 3.4.9 UC-08 — Validate and repair route

<!-- Mustafa (WBS-5.1 to WBS-5.3). -->

- **Goal:** Every route shown is checked and, where possible, repaired · **Actors:** None (included by UC-03, UC-05, UC-06); UT-06 — Routing service, UT-05 — LLM provider (secondary)
- **Tasks:** T-05 (WBS-5.1 to WBS-5.3) · **FRs:** FR-30 to FR-43

**Pre:** Ordered route with trip values and stored edits.

**Main:**
1. Fetches/reuses leg times and selects walk/drive mode (FR-31, FR-33).
2. Places meal breaks and computes daily timeline (FR-30, FR-37).
3. Checks hours, costs, load, day window (FR-34–FR-36).
4. For generated/text-edited routes, reorders/repairs within BR-12 time and records warnings (FR-38–FR-42).

**Alt:**
- **A1 — Routing down (1):** Marked straight-line estimates (FR-32).
- **A2 — Manual edit (4):** No repair; warns only (FR-53).
- **A3 — Unrepairable (4):** Keeps best route with warnings (FR-40, FR-41).

**Err:**
- **E1 — DB unavailable (1–3):** Including UC fails; stored route unchanged (NFR-05).

**Post:** Times, meals, totals, warnings agree.

#### 3.4.10 UC-09 — Collect and load place data

<!-- Deniz -->

- **Goal:** Refresh the Istanbul place database idempotently from open sources · **Actors:** UT-04 — Data maintainer (primary); UT-07 — Place data sources (secondary)
- **Tasks:** T-01 (WBS-1.1, WBS-1.2) · **FRs:** FR-01, FR-02, FR-04, FR-06, FR-65

**Pre:** Migrations applied; DB credentials and network available.

**Main:**
1. Maintainer runs collection, cleaning, loading for eight categories.
2. System fetches Overpass/Wikidata snapshots and writes completeness report.
3. System filters to Istanbul, deduplicates Wikidata IDs, normalizes fields.
4. System upserts places, applies defaults (FR-04), deactivates missing places in complete categories (FR-06), keeps admin deactivations (FR-65), prints counts.

**Alt:**
- **A1 — Cached fallback (2):** Marks categories incomplete; skips deactivation (FR-06).
- **A2 — Rejected record (4):** Skips deactivation for affected categories (FR-06).
- **A3 — Identical reload (4):** No duplicates; counts unchanged (FR-06).

**Err:**
- **E1 — DB unavailable (4):** Rolls back with error; rows unchanged.

**Post:** ≥300 active places across eight categories (FR-02), incomplete/admin states kept (FR-06, 65), counts reported.

#### 3.4.11 UC-10 — Verify place hours and fees

<!-- Deniz -->

- **Goal:** Verify top-100 hours/fees from official sources and flag live drift · **Actors:** UT-04 — Data maintainer (primary); UT-08 — Google Places API (secondary)
- **Tasks:** T-01 (WBS-1.3, WBS-1.4) · **FRs:** FR-03, FR-05, FR-07

**Pre:** Places loaded (UC-09); top-100 and active museums identified.

**Main:**
1. Maintainer records official hours/fees with URLs/dates in manual file.
2. System stores verified data and dual `foreign`/`citizen` museum fees (FR-03, 05).
3. Maintainer runs Google Places check on selected places (FR-07).
4. System lists differing hours/closures without storing Google data (NFR-30).

**Alt:**
- **A1 — Unpublished museum fee (1):** Sets `synthetic` dual fees without URL (FR-05).
- **A2 — Google quota hit (3):** Stops cleanly, listing unchecked places.
- **A3 — Permanent closure (1 or 4):** Marks inactive in overrides or notifies admin (UC-11).

**Err:**
- **E1 — Missing URL/date (2):** Rejects entry and reports key.

**Post:** Top-100 verified; active museums have dual fees; no Google data stored.

#### 3.4.12 UC-11 — Administer places and LLM usage

<!-- Celil. A1 and the post-condition follow CR-01 (#61), approved by the PO on 21 Nov. -->

- **Goal:** An administrator takes a closed place out of planning and checks the free-tier usage · **Actors:** UT-03 — Administrator (primary)
- **Tasks:** T-02 (WBS-2.2); supports T-01 and T-11 · **FRs:** FR-16, FR-60, FR-65, FR-66

**Pre:** Logged in as `admin` (BR-08).

**Main:**
1. Admin finds a place via API docs (no admin UI) and deactivates it.
2. System hides it from candidates/search; existing routes warn on open.
3. Admin requests LLM usage summary (Could).
4. System returns daily request counts and token totals by provider/outcome.

**Alt:**
- **A1 — Reactivate (1):** Reactivates from admin-deactivated list (Q-48); offered again.
- **A2 — No LLM calls (4):** Returns zeros.

**Err:**
- **E1 — Non-admin (1 or 3):** HTTP 403.

**Post:** Place state updated; reloads keep deactivation; no PII shown.

---

## 4. User Interface Model

<!-- Owner: Hikmet · Reviewer: Celil · Budget: 900 words. Screen list fixed on #64 (24 Nov); fields of the TA's UI Spec Lite guide. -->

Eight mobile screens (US-07, 18), plus desktop UI-03. UI-01, UI-02, UI-08 are built screenshots; others are mock-ups. States appear inline; admin operations are API-only (FR-65, 66).

| ID | Screen | Stories | Plan | FRs / UCs |
|---|---|---|---|---|
| UI-01 | Log in / Register | US-05, US-07 | WBS-2.3, D-05 | FR-08–FR-12; UC-01, UC-02 |
| UI-02 | Trip request form | US-08, US-09 | WBS-3.1, WBS-3.2, WBS-8.2, D-05 | FR-18–FR-21, FR-29; UC-03 |
| UI-03 | Route view: days and map | US-11–US-15, US-21, US-22 | WBS-8.1, WBS-8.2, D-05 | FR-31, FR-33–FR-37, FR-54, FR-56–FR-58; UC-04 |
| UI-04 | Stop details | US-21 | WBS-8.1, D-05 | FR-55, FR-57; UC-04 |
| UI-05 | Natural-language edit | US-16–US-18 | WBS-6.3, D-05 | FR-44–FR-49, FR-63; UC-05 |
| UI-06 | Manual edit and place search | US-19, US-20 | WBS-7.2, D-05 | FR-50–FR-53, FR-57, FR-63; UC-06 |
| UI-07 | Save route and My routes | US-23, US-24 | WBS-9.1, WBS-9.2, D-05 | FR-59–FR-63; UC-07 |
| UI-08 | Account | US-05 | WBS-2.3, D-05 | FR-13, FR-17; UC-02 |

### 4.1 UI-01 — Log in / Register

![UI-01 Log in / Register](images/ui/ui-01-login.png)

- **Purpose and layout:** one centred card for guest (UT-01) login/registration.
- **Components and actions:** "Log in"/"Register" tabs, e-mail, password; "Register" adds password rules and privacy notice.
- **Navigation:** returns to protected page, else trip form.
- **States:** single wrong-credential message (FR-12); per-field errors (FR-10); 15-min wait after 10 failures (NFR-11).

### 4.2 UI-02 — Trip request form

![UI-02 Trip request form; the map picker comes with WBS-8.2](images/ui/ui-02-trip-form.png)

- **Purpose and layout:** single trip form; "Plan my trip" summary is a bottom bar on phones, side card on desktop.
- **Components and actions:** start date, day stepper (1–7), budget + scope note (BR-05), level, pace, visitor type, interests; accommodation map picker in WBS-8.2.
- **Navigation:** after login or "Plan a trip"; opens UI-03.
- **States:** field errors keeping values (FR-19, 20); progress/single-submit guard (FR-21); daily limit (FR-29).

### 4.3 UI-03 — Route view: days and map

![UI-03 Route view on a phone](images/ui/ui-03-route.png)

![UI-03 Route view on a desktop](images/ui/ui-03-route-desktop.png)

- **Purpose and layout:** day list and map (stacked on phones, side-by-side on desktop).
- **Components and actions:** day tabs; cost, travel time, remaining budget; numbered map with accommodation and OSM credit; stops + "Lunch"/"Dinner" with times, legs ("estimated"), costs ("free"/"unknown"), reasons, warnings.
- **Navigation:** stop → UI-04; "Edit stops" → UI-06; "Edit by text" → UI-05; "Save" → UI-07.
- **States:** repair summary; no explanations on LLM failure (FR-26); inactive stop notice (FR-60); map unavailable; "Route not found".

### 4.4 UI-04 — Stop details

![UI-04 Stop details](images/ui/ui-04-stop-details.png)

- **Purpose and layout:** detail sheet over UI-03.
- **Components and actions:** address, website, visit-date hours/status/source, planned cost, current fee (source or "synthetic"), OSM credit; "Close".
- **States:** default/unknown hours show "Check the opening hours before you go"; differing planned vs. current fee shows both.

### 4.5 UI-05 — Natural-language edit

![UI-05 Natural-language edit](images/ui/ui-05-text-edit.png)

- **Purpose and layout:** English/Turkish chat sheet over route with bottom input.
- **Components and actions:** requests/replies with change summary (FR-48), clarification buttons, no-PII note (NFR-15), daily edits left.
- **Navigation:** "Edit by text" from UI-03; updates UI-03.
- **States:** clarification leaves route unchanged; unsupported lists supported edits (FR-46); daily limit (FR-29); reload prompt (FR-63).

### 4.6 UI-06 — Manual edit and place search

![UI-06 Manual edit and place search](images/ui/ui-06-manual-edit.png)

- **Purpose and layout:** day's visit list plus "Add a place" sheet.
- **Components and actions:** "Move up", "Move down", "Remove"; name/category search to add; OSM credit.
- **Navigation:** "Edit stops" from UI-03; "Done" returns.
- **States:** first/last move disabled, last visit unremovable (FR-50); warnings keep order (FR-53); empty search; reload prompt (FR-63).

### 4.7 UI-07 — Save route and My routes

![UI-07 Save route and My routes](images/ui/ui-07-my-routes.png)

- **Purpose and layout:** "Save route" sheet and saved/drafts list.
- **Components and actions:** title input; per route: start date, days, updated time, "Open"/"Rename"/"Delete"; 7-day draft note.
- **Navigation:** "Save" from UI-03; "Open" → UI-03.
- **States:** delete confirmation; empty state links to trip form; stale-version reload prompt (FR-63).

### 4.8 UI-08 — Account

![UI-08 Account](images/ui/ui-08-account.png)

- **Purpose and layout:** single session/account card.
- **Components and actions:** e-mail, "Log out", password-confirmed "Delete account" (FR-17).
- **Navigation:** "Account" in header; "Plan a trip" returns; logout/delete → UI-01.
- **States:** wrong password deletes nothing; admin deletion gets API error (BR-08).

---

## 5. Flow Diagrams

### 5.1 General Data Model

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 500 words. ER diagram of the 11 tables in
docs/design/DatabaseSchema.md (v1.4 once #60 is merged): entities, keys, cardinality, optionality and
business rules. Name the notation in the text. The full data dictionary stays in DatabaseSchema.md.
Source: images/er/data-model.drawio (draw.io); PNG exported at 300% zoom. It shows v1.4:
places.deactivated_by_admin_at comes with #60 (migration 0004), which must be on main before the release. -->

![General data model in Bachman notation](images/er/data-model.png)

The diagram uses **Bachman notation**. Primary keys are `id`, except `categories` (`code`), the two link tables (both foreign keys) and `travel_times` (origin, destination, mode); `DatabaseSchema.md` v1.4 is the data dictionary.

| Entity | Purpose | Significant attributes (FK = foreign key) |
|---|---|---|
| `categories` | The eight place types and their defaults | `default_visit_minutes`, `default_fee_try`, `default_opening_hours` |
| `places` | Istanbul places for planning | `category_code` (FK), `location` (PostGIS point), `popularity_score`, `hours_status`, `fee_status`, `is_active`, `deactivated_by_admin_at` |
| `place_extra_categories` | Further categories of a place | `place_id`, `category_code` (both FK) |
| `place_opening_hours` | Weekly opening intervals | `place_id` (FK), `weekday`, `opens_minute`, `closes_minute`, `last_entry_minute`, `valid_from`, `valid_to` |
| `place_fees` | Fee per visitor type | `place_id` (FK), `visitor_type`, `amount`, `currency`, `is_synthetic`, `source_url` |
| `users` | Accounts | `email` (unique), `password_hash`, `role`; daily usage counts planned (WBS-4.4, FR-29) |
| `routes` | Draft and saved routes with their trip request | `user_id` (FK), `status`, `start_date`, `day_count`, `budget_try`, `constraints`, `warnings`, `version` |
| `route_interests` | Interests chosen for a route | `route_id`, `category_code` (both FK) |
| `route_stops` | Visits and meal breaks per day | `route_id` (FK), `place_id` (FK), `day_number`, `position`, `arrival_minute`, `cost_try` |
| `travel_times` | Cached routing-service results | `origin_place_id`, `destination_place_id` (both FK), `mode`, `duration_seconds`, `source` |
| `llm_calls` | One row per LLM request | `route_id` (FK), `purpose`, `provider`, `outcome`, token counts |

Each place has one main category (0..N places/category); extra categories and route interests (≥1 required, FR-19) are M:N composite-key links. Intervals and fees belong to one place, cached travel times to origin+destination (0..N per place); missing hours/fees use main-category defaults or `unknown` (FR-04). Users own 0..N routes (1 owner, cascade-deleted with account, FR-17). Routes hold 0..N stops (0..1 place per stop; meals have none) and 0..N LLM calls (0..1 route; null after failure/deletion; no prompt/answer, FR-28). DB rules enforce `role` ∈ {`traveler`, `admin`}, titled saved routes, deactivated places retained in existing routes, and `deactivated_by_admin_at` on inactive places only (FR-65).

### 5.2 Important Data Considerations

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 300 words. One row per exchange, EI-01 to EI-07 (see #64). -->

| Interface | Format / mechanism | Reason | Validation / constraints |
|---|---|---|---|
| Browser ↔ API | REST/JSON over HTTPS; OpenAPI/Pydantic; JWT bearer | Shared contract; stateless | 422 names invalid fields (FR-10, 19); 60-min JWT (FR-11); stale `version` → 409 (FR-63) |
| API ↔ LLM (EI-01, EI-02) | LiteLLM (Gemini + Groq fallback); Pydantic JSON | Single client + fallback (FR-26) | Distinct candidates only, 1–13 visits/day, ≤2 retries (FR-25); no PII/accommodation (NFR-15) |
| API ↔ ORS (EI-03) | Matrix API v2; cached in `travel_times` | 500 free req/day | Reused per pair/direction/mode (except accommodation legs); estimates retried (FR-31); fallback estimates marked (FR-32, NFR-04) |
| Place data (EI-04, EI-05) | Overpass/Wikidata JSON, `verified_places.json`; idempotent loader | Repeatable versioned loads | Coverage report, Istanbul boundary, active Wikidata uniqueness, sourced verified data (FR-01, 03, 06) |
| Google Places (EI-06) | Live maintainer check (FR-07) | Stricter than Google ToS | Never stored or shown (NFR-30) |
| Map tiles (EI-07) | OSM tiles via Leaflet | Open data | Attribution, no prefetch, configurable URL (FR-57, NFR-29) |
| Data types | PostGIS `geography(Point, 4326)` / JSON `lat`,`lon`; GeoJSON; decimal strings (`"12.50"`); `YYYY-MM-DD` | Exact end-to-end values | 2-decimal TL, Istanbul time (NFR-28) |

Validation runs at entry: requests in API, LLM outputs in plan generation (FR-25), place files in loader.

### 5.3 Data Flow Diagrams

<!-- Budget: 700 words for 5.3.1 to 5.3.3. One DFD notation (Gane & Sarson or Yourdon & Coad), named
in the text. Explain every external entity, process, data store and named flow. Each Level 2 diagram
balances with its parent. Level 1 process and store names are fixed by Tue 24 Nov. -->

The diagrams use **Gane & Sarson** notation. Bullets separate flows that share an arrow, and an extra line next to a store's ID marks a store drawn twice.

#### 5.3.1 Level 0

<!-- Owner: Celil · Reviewer: Mustafa. Source: images/dfd/level-0.drawio (draw.io); PNG exported at 300% zoom. -->

![DFD Level 0](images/dfd/level-0.png)

Level 0 shows Rotala as one process with §3.1's nine actors: guests exchange credentials for tokens/errors; travelers send trip, edit, route, and account-deletion requests for notices, edit replies, and route views; admins exchange admin requests/replies; data maintainers send collection/verification commands and top-100 data for load summaries and discrepancy lists. External actors supply itineraries/edits/repairs (LLM), travel times (ORS), map tiles (OSM), raw places (Overpass/Wikidata), and live hours/status (Google Places). Level 1 preserves these boundary flows and defines grouped ones.

#### 5.3.2 Level 1

<!-- Owner: Celil · Reviewer: Mustafa. Source: images/dfd/level-1.drawio (draw.io); PNG exported at 300% zoom.
Process, store and flow names proposed on 24 Nov (#64): each Level 2 diagram uses the names of the flows that cross
its parent process and starts from images/dfd/level-2-template.drawio. -->

![DFD Level 1](images/dfd/level-1.png)

Level 1 has seven processes: 1.0 loads/verifies places (UC-09, 10), 2.0 plans drafts (UC-03), 3.0 applies text/manual edits (UC-05, 06), 4.0 validates/repairs both (UC-08; sends LLM correction prompts on failing generated/text-edited routes, FR-39; warns only on manual edits, FR-53), 5.0 shows/saves/lists routes in D2 (UC-04, 07), 6.0 manages accounts (UC-01, 02), and 7.0 administers places/LLM usage (UC-11).

D1–D5 map to §5.1's 11 tables (D1: 5 place tables; D2: `routes`, `route_interests`, `route_stops`; D3: `users`; D4: `travel_times`; D5: `llm_calls`). Grouped flows: *credentials* = register/login; *edit request* = versioned text/manual edit or place search, returning *edit reply* (question, matches, summary, 409/limit); *route request* = open/list/save/rename/delete; *admin request* = search/list/toggle status/LLM usage; *planning notice* = field error, limit, or too few places; *edited itinerary* carries edit kind; *daily usage* tracks daily generations/text edits at first LLM call (FR-29). Prompts omit PII/accommodation and mask e-mail/phone (NFR-15); D3 ownership checks (FR-14–17) are omitted.

#### 5.3.3 Level 2

<!-- Route planning: Deniz (candidate selection), İbrahim (LLM), Mustafa (validation, travel times, repair).
Place data loading: Deniz. Route editing, if the budget allows: İbrahim and Mustafa.
Reviewers: Deniz ↔ İbrahim, Mustafa → Celil. -->

##### Level 2 — 1.0 Manage place data

<!-- Owner: Deniz · Reviewer: İbrahim. Source: images/dfd/level-2-place-data.drawio (PNG at 300% zoom, border 10). -->

![DFD Level 2 of 1.0 Manage place data](images/dfd/level-2-place-data.png)

Decomposes **1.0** (UC-09, UC-10) in balance with Level 1: **1.1** queries UT-07, sending *raw places & coverage report* to **1.2**, which overlays verified/museum fees (FR-03, FR-05) into *cleaned places & completeness flags*. **1.3** reads *category defaults & admin-deactivation flags* from D1, upserts places (FR-04, FR-06, FR-65), emitting *load & coverage summary*. **1.4** checks *stored top-place hours* against UT-08 for *hours discrepancy list* (FR-07, NFR-30).

##### Level 2 — 2.0 Plan route

<!-- Shared diagram, source images/dfd/level-2-plan-route.drawio (PNG at 300% zoom, border 10). Celil drew 2.1 and 2.4;
Deniz added 2.2 and D1 (Active places from D1, Planning notice to UT-02, Candidates and Trip values to 2.3).
İbrahim adds 2.3 (Route prompt to UT-05, Proposed itinerary from it, LLM call record to D5, Draft itinerary and Candidates
to 4.0) using the names agreed on #64, re-exports the PNG and adds one sentence on the balance with Level 1. -->

![DFD Level 2 of 2.0 Plan route](images/dfd/level-2-plan-route.png)

**2.1 Check trip request** validates *trip request* (FR-19) and D3 *daily usage* (FR-29), returning *planning notice* on errors/limit or passing *checked trip request*. **2.2 Select candidate places** reads D1 *active places*, filters/ranks (FR-22, 23), returning *planning notice* or sending *candidates* and *trip values* to 2.3. **2.3 Generate draft itinerary** increments D3 *daily usage*, sends *route prompt* to UT-05, checks *proposed itinerary* (FR-24, 25, BR-12), logs *LLM call record* to D5 (FR-28), and passes *draft itinerary* + *candidates* to 4.0. **2.4 Store draft route** saves 4.0's *checked route* to D2 as *draft route* and runs *expired-draft deletion* (FR-27, 64).

##### Level 2 — 4.0 Validate and repair route

<!-- Owner: Mustafa · Reviewer: Celil. Source: images/dfd/level-2-validate-route.drawio (PNG at 300% zoom, border 10).
Exported and tidied by Celil (orthogonal lines, no label overlaps; same boxes, names and flows). -->

![DFD Level 2 of 4.0 Validate and repair route](images/dfd/level-2-validate-route.png)

**4.1 Get travel times** reuses *cached travel times* (D4), sends UT-06 a *travel time request* for missing pairs and stores *new travel times*. **4.2 Build timeline** adds modes, meals, times; **4.3 Check route** checks hours, fees, load (FR-33–FR-37). After a manual edit 4.3 returns the *checked route*; otherwise **4.4 Repair route** sends UT-05 a *correction prompt*, logs to D5 and loops to 4.1 (FR-38–FR-41).
