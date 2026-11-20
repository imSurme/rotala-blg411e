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

#### User Stories Linked to the Project Plan

<!-- US-01 to US-27, one line each, by the owner of the story's WBS activity. -->

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|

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

#### 3.4.2 UC-01 — Register an account

<!-- Celil -->

#### 3.4.3 UC-02 — Log in and log out

<!-- Celil -->

#### 3.4.4 UC-03 — Plan a trip route

<!-- Shared: Hikmet decides the split -->

#### 3.4.5 UC-04 — View route and map

<!-- Hikmet -->

#### 3.4.6 UC-05 — Edit route in natural language

<!-- İbrahim -->

#### 3.4.7 UC-06 — Edit route manually

<!-- Celil (WBS-7.1) and Hikmet (WBS-7.2) -->

#### 3.4.8 UC-07 — Save and manage routes

<!-- Celil (WBS-9.1) and Hikmet (WBS-9.2) -->

#### 3.4.9 UC-08 — Validate and repair route

<!-- Mustafa -->

#### 3.4.10 UC-09 — Collect and load place data

<!-- Deniz. FR-06 and the post-condition change if CR-01 (#61) is approved. -->

#### 3.4.11 UC-10 — Verify place hours and fees

<!-- Deniz -->

#### 3.4.12 UC-11 — Administer places and LLM usage

<!-- Celil. A1 and the post-condition change if CR-01 (#61) is approved. -->

#### 3.4.13 UC-12 — Write and read place reviews (optional)

<!-- Celil and Hikmet (WBS-12.1) -->

#### 3.4.14 UC-13 — Use transit or traffic times (optional)

<!-- Mustafa (WBS-13.1) -->

#### 3.4.15 UC-14 — Get a museum card suggestion (optional)

<!-- Deniz and İbrahim (WBS-14.1). Q-33 answered by the TA on #18. -->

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
business rules. Name the notation in the text. The full data dictionary stays in DatabaseSchema.md. -->

### 5.2 Important Data Considerations

<!-- Owner: Celil · Reviewer: Mustafa · Budget: 300 words. One row per exchange, EI-01 to EI-07 (see #64). -->

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|

### 5.3 Data Flow Diagrams

<!-- Budget: 700 words for 5.3.1 to 5.3.3. One DFD notation (Gane & Sarson or Yourdon & Coad), named
in the text. Explain every external entity, process, data store and named flow. Each Level 2 diagram
balances with its parent. Level 1 process and store names are fixed by Tue 24 Nov. -->

#### 5.3.1 Level 0

<!-- Owner: Celil · Reviewer: Mustafa -->

#### 5.3.2 Level 1

<!-- Owner: Celil · Reviewer: Mustafa -->

#### 5.3.3 Level 2

<!-- Route planning: Deniz (candidate selection), İbrahim (LLM), Mustafa (validation, travel times, repair).
Place data loading: Deniz. Route editing, if the budget allows: İbrahim and Mustafa.
Reviewers: Deniz ↔ İbrahim, Mustafa → Celil. -->
