# Rotala Database Schema (WBS-2.1)

| | |
|---|---|
| **Status** | v1.14 (24 Dec 2026): adds `explanation_translations` (§3.4, §3.5), `users.translations` (§3.2) and the purpose `translate` of `llm_calls` (migration `0014`; FR-24, FR-29, CR-26). v1.13 (24 Dec 2026): adds `visited_places` (§3.4, §3.5, migration `0013`; FR-81, CR-21, #299). v1.12 (24 Dec 2026): adds `users.token_version`, `users.preferences` (§3.2, migrations `0010`, `0011`) and `place_favorites` (§3.4, §3.5, migration `0012`; FR-76 to FR-78, CR-19, #274). v1.11 (23 Dec 2026): adds `place_reviews` (§3.4, §3.5, migration `0009`; FR-67, FR-68, #173). v1.10 (22 Dec 2026): CR-16 (#229) adds the nullable `routes.undo_snapshot` for one undo of the last assistant edit (migration `0008`, §3.3). v1.9 (21 Dec 2026): CR-16 (#229) adds `'accommodation'` to `route_stops.kind` (migration `0007`, midday hotel rest and end-of-day return stops with `place_id IS NULL`) and records the new optional keys of `routes.constraints` (accommodation stops, day hours, visit duration overrides, transport/transit modes, meal times; §3.3). v1.8 draft (19 Dec 2026): nullable routes admission pricing with migration `0006` (§3.3, #176). v1.7 (17 Dec 2026): open-air monuments without a gate may be stored with `fee_status = 'default'` and resolve to `0.00` TRY (§3.1, §3.7 b; CR-14, #195). v1.6 (28 Nov 2026): each traveler's generations and text edits per Istanbul day on `users` (§3.2, migration `0005`; FR-29, #92). v1.5 (28 Nov 2026): a place with `fee_status = 'unknown'` and no fee rows of its own gets an unknown fee instead of its category's default (§3.1, §3.7 b; Q-59, #40). v1.4 (19 Nov 2026): adds the mark of a place an administrator deactivated (§3.1, migration `0004`, #23 PR C; Q-34). v1.3 (4 Nov 2026): agreed by the team (§6) and implemented (SQLAlchemy models, migrations `0002` and `0003`, pytest tests). The category default values of v1.2 (§3.1) are confirmed by Deniz (Q-16). |
| **Owner** | Celil Aslan (WBS-2.1 schema and migrations) |
| **Reviewers** | Deniz (place data, §3.1), Mustafa (validation needs, travel times), İbrahim (trip request, edits and interests, LLM log), Hikmet (what the screens show) |
| **Based on** | `docs/Charter.md` (§3 scope, edit types, out of scope), `docs/ProjectPlan.md` (§1.1 data constraints, T-01–T-14, D-01, NFR table, R-07, R-08), Customer Meeting 1 (R3, R4), Week 5 slides (data model, data dictionary) |
| **Prepared with** | v0.1 drafted with Claude (Celil); v0.2 proposed by Deniz after a review with Gemini (diagram shared as a PDF); v0.3 merges both (Celil, with Claude); v0.4 is a second full review (Celil, with Claude); the v1.2 category defaults were proposed by Claude (Celil); v1.4, v1.5 and v1.6 written with Claude Code (Celil). Every decision is open to the team |

> **New in v1.4.** An administrator can deactivate a place through the API (FR-65), and a later
> data load must not reactivate it (Q-34, Celil's proposal in #23; Deniz agreed on #54). `places` gets
> `deactivated_by_admin_at`, set together with `is_active = false` and cleared on reactivation,
> with the check `ck_places_admin_deactivated_inactive`; loader rule 2 keeps such a place
> inactive (§3.1). Migration `0004` adds both.
>
> **New in v1.2.** The eight categories get their default values: visit time, fee and opening
> hours, each with its reason, and the rule for how the loader uses them (§3.1). Migration `0003`
> inserts them. Deniz confirmed the values in the review of #13 (Q-16).
>
> **New in v1.1.** The schema is now code: SQLAlchemy models (`backend/app/models/`), migration
> `0002` and the checks of §3.6 as pytest tests that run in CI. Writing the tests caught one bug in
> the fee query of §3.7 (b): the exchange rate must be cast to `numeric`.
>
> **New in v1.0.** Mustafa's answers are recorded, so every question that affects the schema is
> answered (§6). Straight-line travel times are temporary: the distance service asks ORS again for
> them (§3.4). How draft routes look in the UI (Q-08) is Hikmet's design question and does not
> change the schema.
>
> **New in v0.5.** Answers from Deniz and İbrahim are recorded in §6. Following İbrahim's review,
> `llm_calls` gets the outcome `rate_limited`, and its token counts are explicitly optional (§3.4).
> Deniz asked for the main category order to be confirmed (new Q-13b).
>
> **New in v0.4.** Three questions for the team (§6): Q-13 extra categories, Q-14a/b seasonal hours
> and last entry, Q-15 fee currency. Each is already drawn into the schema as a proposal, so you
> can see what "OK" means. The database now enforces more rules (§2, §3). The routes section
> lists the edit types and the JSON shapes (§3.3), and there are rules for the loader (§3.1) and a
> security and personal data section (§4.2). The example queries (§3.7) and all 108 checks
> (§3.6) were run in PostGIS. Everything else is unchanged from v0.3.

**How to review:** comment on the PR next to the line you want to change, or answer the questions in §6.
After the review, the same PR adds the SQLAlchemy models, the Alembic migration and their tests.

## 1. The schema in one picture

Fourteen tables in four groups. Table names are the real PostgreSQL names.

- **Place data:** `categories`, `places`, `place_extra_categories`, `place_opening_hours`, `place_fees` (filled by Deniz's pipeline, T-01)
- **Users:** `users` (T-02)
- **Routes:** `routes`, `route_interests`, `route_stops` (T-03, T-04, T-06, T-07, T-09), `visited_places` (visits marked as visited, CR-21 / #299) and `explanation_translations` (explanations in the other language, CR-26)
- **Supporting:** `travel_times` (distance cache, WBS-5.1), `llm_calls` (LLM usage log), `place_reviews` (place ratings and reviews, WBS-12.1 / #173) and `place_favorites` (favorite places, CR-19 / #274)

```mermaid
erDiagram
    categories ||--o{ places : "classifies"
    places ||--o{ place_extra_categories : "also counts as"
    categories ||--o{ place_extra_categories : "is extra category in"
    places ||--o{ place_opening_hours : "is open at"
    places ||--o{ place_fees : "charges"
    places ||--o{ place_reviews : "reviewed in"
    users ||--o{ place_reviews : "writes"
    places ||--o{ place_favorites : "marked in"
    users ||--o{ place_favorites : "marks"
    users ||--o{ routes : "owns"
    routes ||--o{ visited_places : "has marked"
    places ||--o{ visited_places : "marked in"
    routes ||--o{ explanation_translations : "is explained in"
    routes ||--o{ route_interests : "asks for"
    categories ||--o{ route_interests : "is chosen as"
    routes ||--o{ route_stops : "consists of"
    places |o--o{ route_stops : "is visited in"
    places ||--o{ travel_times : "origin of"
    places ||--o{ travel_times : "destination of"
    routes |o--o{ llm_calls : "generated by"

    categories {
        text code PK "museum, palace, historic, place_of_worship, viewpoint, park, market, attraction"
        text name_en
        text name_tr
        smallint default_visit_minutes
        numeric default_fee_try "null = unknown, 0 = free"
        text default_opening_hours "OSM syntax, e.g. Tu-Su 10:00-17:00, expanded into place_opening_hours rows at load"
    }
    places {
        bigint id PK
        text osm_type UK "node, way, relation: unique together with osm_id"
        bigint osm_id UK "unique together with osm_type"
        text wikidata_id "nullable, e.g. Q47476, unique among active places"
        text name
        text name_en
        text description "short Wikidata description, grounds the LLM text"
        text category_code FK "main category, sets the defaults"
        geography location "Point, WGS84, GIST index, inside Istanbul"
        integer wikidata_sitelinks "raw input of the top-100 ranking"
        real popularity_score "0 to 1"
        smallint visit_minutes "null = category default"
        text opening_hours_raw "as collected from OSM"
        text hours_status "verified, osm, default, unknown"
        text hours_source_url "source of verified hours"
        date hours_checked_at "date the hours were verified"
        text fee_status "verified, osm, default, synthetic, unknown"
        boolean is_active
        timestamptz deactivated_by_admin_at "set while an administrator keeps it inactive"
        timestamptz created_at
        timestamptz updated_at
    }
    place_extra_categories {
        bigint place_id PK, FK
        text category_code PK, FK "e.g. museum for Topkapi, whose main category is palace"
    }
    place_opening_hours {
        bigint id PK
        bigint place_id FK "rows valid on a date decide, none = unknown"
        smallint weekday "0 = Monday ... 6 = Sunday"
        smallint opens_minute "minutes after midnight, 24/7 = 0 to 1440"
        smallint closes_minute "may exceed 1440 for closing after midnight"
        smallint last_entry_minute "null = no separate last entry"
        date valid_from "season start, null = no limit"
        date valid_to "season end, inclusive, null = no limit"
    }
    place_fees {
        bigint id PK
        bigint place_id FK
        text visitor_type "standard, foreign, citizen: unique with place_id"
        numeric amount "as published, 0 = free"
        text currency "TRY or EUR"
        boolean is_synthetic
        text source_url "page the fee was taken from"
        date checked_at "date the fee was checked"
    }
    users {
        uuid id PK
        text email UK "stored in lower case"
        text password_hash "Argon2id, never the password"
        text role "traveler, admin (CHECK)"
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    routes {
        uuid id PK
        uuid user_id FK
        text status "draft, saved (CHECK)"
        text title
        date start_date
        smallint day_count
        numeric budget_try
        text budget_level "economy, mid_range, high (CHECK)"
        text pace
        text visitor_type "foreign, citizen: selects which fee applies"
        geography accommodation_location
        jsonb constraints "saved edits: walking limit, category weights, removed and required places"
        jsonb warnings "last validation result, as codes"
        jsonb admission_pricing "nullable versioned pricing snapshot"
        jsonb undo_snapshot "nullable plan of before the last assistant edit"
        integer version "optimistic locking"
        timestamptz created_at
        timestamptz updated_at
    }
    route_interests {
        uuid route_id PK, FK
        text category_code PK, FK
    }
    route_stops {
        bigint id PK
        uuid route_id FK
        smallint day_number "unique together with route_id and position"
        smallint position
        text kind "visit, meal, accommodation"
        bigint place_id FK "required for visit, null for meal/accommodation, once per route"
        smallint arrival_minute
        smallint departure_minute
        numeric cost_try "null = unknown"
        text explanation "short LLM text"
    }
    travel_times {
        bigint origin_place_id PK, FK "places only, accommodation legs are not cached"
        bigint destination_place_id PK, FK
        text mode PK "walking, driving"
        integer duration_seconds
        integer distance_meters
        text source "ors, straight_line"
        timestamptz fetched_at "cache age"
    }
    llm_calls {
        bigint id PK
        uuid route_id FK "null if no route exists yet"
        text purpose "generate, repair, edit_parse, translate"
        text provider
        text model
        integer prompt_tokens "null if the provider returns no usage"
        integer completion_tokens "null if the provider returns no usage"
        integer latency_ms
        text outcome "ok, invalid_output, timeout, rate_limited, error"
        timestamptz created_at
    }
    place_reviews {
        bigint id PK
        bigint place_id FK "unique together with user_id"
        uuid user_id FK "ON DELETE CASCADE"
        smallint rating "1 to 5 (CHECK)"
        text comment "nullable, <= 1000 chars"
        timestamptz created_at
        timestamptz updated_at
    }
    visited_places {
        uuid route_id PK, FK "ON DELETE CASCADE"
        bigint place_id PK, FK "ON DELETE CASCADE"
        timestamptz created_at
    }
    explanation_translations {
        uuid route_id PK, FK "ON DELETE CASCADE"
        text language PK "en, tr (CHECK)"
        text source_hash PK "SHA-256 of the original text"
        text text "<= 1000 chars"
        timestamptz created_at
    }
    place_favorites {
        uuid user_id PK, FK "ON DELETE CASCADE"
        bigint place_id PK, FK "ON DELETE CASCADE"
        timestamptz created_at
    }
```

The diagram shows the main columns; the tables in §3 list every column with its rules.
Mermaid draws crow's-foot notation. The Requirements Analysis asks for an ER diagram in Bachman
notation (Week 5 slides 9–11); we redraw this picture in that notation there.

## 2. Conventions

| Rule | Why |
|---|---|
| Table names plural, `snake_case`. `places`, `users` and `routes` have `created_at` and `updated_at`; `llm_calls` has `created_at`; `travel_times` has `fetched_at`. Rows that belong to a parent (hours, fees, extra categories, stops, interests) are replaced together with it and carry no timestamps; `categories` is fixed seed data | Readable SQL; we know when the data that changes was created and last changed |
| `updated_at` is set by a database trigger, only when a value really changes | Correct for every writer (API and loader); re-running the loader with the same data does not touch it |
| Money is `numeric(10,2)`, never a float. Route amounts are in Turkish lira (`_try`); a fee is stored in the currency it is published in (Q-15) | Floats round (0.1 + 0.2 ≠ 0.3); the budget check must be exact |
| Times of day are minutes after midnight (`smallint`), in Istanbul local time (UTC+3 all year, no daylight saving). Timestamps are `timestamptz`. "Today" (for example "start date not in the past") is computed in `Europe/Istanbul`, not UTC | Easy comparisons in the validation layer; between 00:00 and 03:00 the UTC date is still yesterday |
| Weekdays: 0 = Monday … 6 = Sunday, as Python's `date.weekday()`. In SQL use `EXTRACT(ISODOW FROM d) - 1`, never `EXTRACT(DOW FROM d)` (0 = Sunday) | A wrong weekday makes Topkapı look open on a Tuesday |
| Fixed value lists (status, role, kind) are `text` with a `CHECK` constraint | Adding a value is a small migration; the database still rejects typos |
| Rules that are true by definition are `CHECK` constraints: no negative times, costs or token counts; coordinates inside Istanbul; columns that belong together are filled together. Tuning values (how long a visit may last) stay in code | The loader, the API and the LLM path are all held to the same rules |
| Text from outside (users, OpenStreetMap/Wikidata, the LLM) has a maximum length in the API schemas and in the database: names, titles and labels 200 characters, descriptions and explanations 1000, e-mail 254. Empty text is stored as null | No unbounded text; protects the UI and the size of the LLM prompt |
| Links (`website`, `hours_source_url`, `source_url`) must start with `http://` or `https://` | OpenStreetMap is open to anyone; a `javascript:` link must never reach the UI |
| `users.id` and `routes.id` are UUIDs; place IDs are numbers | Route URLs such as `/api/v1/routes/{id}` cannot be guessed. Ownership is still checked on every request; UUIDs are only a second line of defense |
| Locations are PostGIS `geography(Point, 4326)` with a GiST index | Distances in meters and fast "places within 3 km" queries for candidate selection (WBS-4.2) |
| Every constraint has a name: `pk_`, `fk_`, `ck_` (check), `uq_` (unique), `ex_` (exclusion), `ix_` (index). The naming convention in `backend/app/db/base.py` requires named checks; composite keys are named as in §3 | Error messages and tests point to the exact rule |

## 3. Tables

### 3.1 Place data (Deniz's pipeline fills these; the app reads them)

**`categories`**: the fixed list of place types. Migration `0003` inserts the eight rows (values
below); changing a value later is a new data migration, never a schema change.

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `code` | text | PK, lower-case letters and `_` | Stable code used by the API and the LLM, e.g. `museum` |
| `name_en`, `name_tr` | text | not null | Labels for the UI |
| `default_visit_minutes` | smallint | not null, > 0 | Used when a place has no visit time of its own (daily-load check) |
| `default_fee_try` | numeric(10,2) | null or ≥ 0 | Fee when a place has none and its `fee_status` is not `unknown` (Q-59); `0` = free (e.g. parks), null = unknown (except gateless open-air monuments with `fee_status = 'default'`, which fall back to `0.00` per CR-14) |
| `default_opening_hours` | text | null | Default hours in OSM syntax, e.g. `Tu-Su 10:00-17:00` for museums; the loader expands them into `place_opening_hours` rows (R-07 mitigation); null = unknown |
| `sort_order` | smallint | not null | Order in the interest picker |

Codes (v0.2, follow the OSM tags in Deniz's data): `museum`, `palace`, `historic`,
`place_of_worship`, `viewpoint`, `park`, `market`, `attraction`. The list is final once İbrahim
confirms that these are also the interests users choose from (Q-01).

**Default values (v1.2).** Proposed by Claude for Celil, from the published hours of well-known
places (checked 2 Nov 2026); Deniz confirmed them (Q-16). A default may make a plan more careful, never
more optimistic: the hours are a window that nearly every place of the category is open in, and
the fee is `0` only where entry is free by nature. A category whose places share no such window
or price gets null (unknown). Visit times are typical lengths, rounded up so that a day is not
overfilled; big places such as Topkapı or the Grand Bazaar get their own `visit_minutes`.

| Code | Labels (EN / TR) | Visit | Fee (TRY) | Hours | Why |
|---|---|---|---|---|---|
| `museum` | Museums / Müzeler | 90 min | unknown | `Tu-Su 10:00-17:00` | Most museums close on Monday (Istanbul Modern, Pera, Sakıp Sabancı), and private museums open at 10:00. Prices run from free to tens of euros, so there is no single fee |
| `palace` | Palaces / Saraylar | 120 min | unknown | `Tu-Su 09:00-17:00` | The National Palaces close on Monday, and Dolmabahçe sells its last ticket at 17:00. Topkapı (closed Tuesday) and Yıldız (closed Wednesday) need their own hours |
| `historic` | Historic sites / Tarihi yerler | 30 min | unknown | `Mo-Su 09:00-17:00` | Monuments, walls and gates are always open; the paid cisterns and towers open daily in the daytime. Free monuments and paid cisterns share no fee |
| `place_of_worship` | Places of worship / İbadet yerleri | 30 min | 0 | `Mo-Su 09:00-17:00` | Fixed hours with a warning, as the charter says; prayer-time closures are out of scope (§7). Entry is free; Hagia Sophia's fee for foreign visitors is its own `place_fees` row |
| `viewpoint` | Viewpoints / Seyir noktaları | 30 min | 0 | `Mo-Su 09:00-22:00` | Many are inside parks and groves, so they get the park hours; public and free |
| `park` | Parks and gardens / Parklar ve bahçeler | 60 min | 0 | `Mo-Su 09:00-22:00` | Gates close at night (Gülhane at 22:00), so not `24/7` as in the R-07 example; some groves open at 09:00. Free for pedestrians |
| `market` | Markets and bazaars / Çarşılar ve pazarlar | 60 min | 0 | unknown | Weekly street markets open one day a week, the Grand Bazaar closes on Sunday and malls open daily: no common window. Walking in is free |
| `attraction` | Other attractions / Diğer gezilecek yerler | 60 min | unknown | unknown | Zoos, aquariums, theme parks, galleries and towers have no common hours or price |

`sort_order` is 10 to 80 in the order of this table; the gaps leave room for a new category, and
the order of the interest picker can change with a data migration.

**How the loader uses the defaults.** A place's own data always wins. A place without hours of its
own gets rows from `default_opening_hours` (all year, no dates) and `hours_status = 'default'`;
when the default is null it gets no rows and `hours_status = 'unknown'`. A place without fees gets
`fee_status = 'default'` (the fee lookup below falls back to `COALESCE(default_fee_try, 0.00)`, covering both free-by-default categories and gateless open-air monuments under CR-14), or `unknown` when
that is null or the place is known to charge a fee that the data lacks (#53). A null `visit_minutes` means the category default. The UI shows "check opening hours"
for `default` and `unknown` hours alike (R-07), so a default never hides the warning.

**`places`**: one row per place in Istanbul.

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `id` | bigint | PK, generated | Internal ID used everywhere else |
| `osm_type`, `osm_id` | text, bigint | not null, `osm_id` > 0, unique together (`uq_places_osm`) | OpenStreetMap identity; the loader updates by this key, so re-running it creates no duplicates (D-01) |
| `wikidata_id` | text | null, `Q` + digits, **unique among active places** (partial unique index) | Link to Wikidata. OSM often has the same Q-ID on a node and a way; the loader keeps one active and deactivates the duplicate |
| `name`, `name_en` | text | `name` not null; 1–200 characters | Local and English names |
| `description` | text | null, ≤ 1000 characters | Short Wikidata description; also gives the LLM real text to explain a stop |
| `category_code` | text | FK → `categories`, not null | **Main** place type; sets the default visit time, fee and hours |
| `location` | geography(Point, 4326) | not null, GiST index, **inside Istanbul** (longitude 27.9–30.0, latitude 40.7–41.7) | Coordinates. The box is generous; its job is to reject swapped latitude and longitude |
| `address` | text | null, ≤ 200 characters | Shown in the UI |
| `website` | text | null, `http(s)://` only | Shown in the UI as a link |
| `wikidata_sitelinks` | integer | null, ≥ 0 | Number of Wikipedia language pages; raw input of the ranking, kept so the score can be recomputed and explained |
| `popularity_score` | real | not null, 0–1 | Ranking for candidate selection and the "top 100" list, computed from `wikidata_sitelinks` |
| `visit_minutes` | smallint | null, > 0 | Typical visit length; null = category default |
| `opening_hours_raw` | text | null | Hours exactly as collected (OSM `opening_hours` syntax), kept for traceability |
| `hours_status` | text | `verified`, `osm`, `default`, `unknown` | How reliable the hours are; the UI shows "check opening hours" unless `verified` or `osm` |
| `hours_source_url`, `hours_checked_at` | text, date | **required when `hours_status = 'verified'`**; link `http(s)://` only | Source and date for the manually verified top 100 (D-01 acceptance criterion) |
| `fee_status` | text | `verified`, `osm`, `default`, `synthetic`, `unknown` | How reliable the fees are; `synthetic` when any fee row of the place is synthetic (Q-12); `default` resolves to `COALESCE(categories.default_fee_try, 0.00)` (CR-14) |
| `is_active` | boolean | not null, default true | Hides closed or duplicate places without deleting them (saved routes still point to them) |
| `deactivated_by_admin_at` | timestamptz | null; **only on an inactive place** (`ck_places_admin_deactivated_inactive`) | When an administrator deactivated the place (FR-65). Set together with `is_active = false`, cleared when an administrator reactivates it; while it is set, a data load keeps the place inactive (loader rule 2, Q-34). Who deactivated it is not stored (data minimization) |
| `created_at`, `updated_at` | timestamptz | not null | When the loader first added and last changed the row |

**`place_extra_categories`** (Q-13): types a place has besides its main one. Topkapı's main
category is `palace` and its extra category is `museum`, so a traveler who picks only "museum"
still gets Topkapı. Primary key `(place_id, category_code)`; deleting a place deletes its rows.
Extra categories are used only to match interests; defaults always come from the main category,
and the loader does not repeat the main category here.

**`place_opening_hours`**: the hours in a form the validation layer can use directly.

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `place_id` | bigint | FK → `places`, delete cascades | |
| `weekday` | smallint | 0–6 (0 = Monday, as Python's `date.weekday()`) | Day the interval **starts** |
| `opens_minute`, `closes_minute` | smallint | 0 ≤ opens < 1440, opens < closes ≤ 2880 | One opening interval; 09:00–17:00 is 540–1020, `24/7` is 0–1440 on every day |
| `last_entry_minute` | smallint | null, opens ≤ last entry < closes | Last admission (Q-14b); null = no separate last entry |
| `valid_from`, `valid_to` | date | null = no limit; from ≤ to; both days included | The season the row belongs to (Q-14a), e.g. winter hours 2026-10-30 to 2027-04-14. Rows without dates apply all year |

Several rows per day are allowed (e.g. a lunch break). **No two intervals of a place may overlap
on the same weekday while both are valid** (`ex_place_opening_hours_overlap`, an exclusion
constraint; it needs the `btree_gist` extension, which Neon supports). This replaces the v0.3
unique key, which did not stop 09:00–17:00 and 10:00–12:00 from both being stored. A row without
dates overlaps every season, so on a weekday with seasonal hours all rows are dated.

An interval that ends after midnight stays in one row with `closes_minute` above 1440: Friday
20:00–02:00 is `weekday = 4, 1200–1560` (Q-09a). The validation layer answers "is the place open
for a visit from A to B on date D?" with one of three results (query in §3.7):

1. **unknown**: `hours_status = 'unknown'`, or no row of the place is valid on D (for example,
   summer hours not entered yet). The validator warns instead of rejecting.
2. **open**: a row valid on D for D's weekday, or the previous day's row that runs past midnight,
   contains the whole visit, and A is not after `last_entry_minute`.
3. **closed**: otherwise, e.g. Topkapı on a Tuesday (no rows for weekday 1).

**`place_fees`**: entry fees, one row per visitor type.

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `place_id` | bigint | FK → `places`, delete cascades | |
| `visitor_type` | text | `standard`, `foreign`, `citizen`; unique per place | `standard` is the general ticket; foreign/citizen fees come from Customer Meeting 1 request R3 (museums) |
| `amount` | numeric(10,2) | ≥ 0 | The price as published; `0` = free |
| `currency` | text | `TRY` or `EUR`, default `TRY` | Ministry museums publish foreign-visitor prices in euros, National Palaces in lira (Q-15) |
| `is_synthetic` | boolean | default false | R3 allows synthetic museum fees; the UI must label them |
| `source_url`, `checked_at` | text, date | null; link `http(s)://` only | Where and when the fee was taken |

Fee lookup for a route: the row for the route's `visitor_type`, else the `standard` row, else the
category's `default_fee_try` unless the place's `fee_status` is `unknown` (Q-59, which clarifies
BR-01); null means unknown (warning), not free. A euro amount is converted
with one rate from the settings (`EUR_TRY_RATE`, updated by hand before the demo). The result is
stored in `route_stops.cost_try`, so a saved route keeps the price it was planned with.

**Rules for the loader.** Deniz's pipeline writes straight to the database, so the API's checks
do not protect this data; these rules do:

1. Alembic owns the tables. The loader never creates, drops or truncates tables;
   `pandas.to_sql(if_exists="replace")` would drop the table together with every rule on it.
2. Places are upserted with `INSERT ... ON CONFLICT (osm_type, osm_id) DO UPDATE`. A place that
   disappears from the source gets `is_active = false`; it is never deleted, because routes point to it.
   An administrator's deactivation wins over the data (v1.4, Q-34): the upsert sets
   `is_active = EXCLUDED.is_active AND places.deactivated_by_admin_at IS NULL`, so a marked place
   stays inactive, and the loader never writes the mark. A place that was inactive only because
   it was missing becomes active again when it returns. The load report counts the places kept
   inactive (`places_kept_inactive_by_admin`). Because a marked place stays inactive, the loader
   never deactivates another place with the same Wikidata ID to make room for it under
   `uq_places_wikidata_active`. A reactivation is not marked: when the data lists the place as
   inactive (for example a duplicate), it is inactive again after the next load.
3. A place's hours, fees and extra categories are replaced together: delete that place's rows and
   insert the new ones in one transaction.
4. Coordinates are written longitude first, `POINT(28.98 41.01)`; the Istanbul check rejects
   swapped values. Links without a scheme get `https://`; empty text becomes null.
5. Only OpenStreetMap, Wikidata and official sources are stored. Google Places data is used for
   checking only, because its terms do not allow storing it permanently (Project Plan §1.1). OSM data needs the
   "© OpenStreetMap contributors" credit in the UI (ODbL).

### 3.2 Users

**`users`**: only what login, the daily limit and the traveler's own preferences need (KVKK: store as little personal data as possible).

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `id` | uuid | PK | |
| `email` | text | not null, unique, lower case, contains `@`, ≤ 254 characters | Login name |
| `password_hash` | text | not null | Argon2id hash; the password itself is never stored or logged |
| `role` | text | `traveler` (default) or `admin` | Role-based authorization (charter, course minimum requirement); never taken from a request (§4.2) |
| `is_active` | boolean | default true | Disable an account without deleting it |
| `last_login_at` | timestamptz | null | |
| `usage_day` | date | null | The Istanbul date of `generations`, `text_edits` and `translations`; null before the first count (FR-29) |
| `generations`, `text_edits`, `translations` | integer | not null, default 0, ≥ 0; above 0 only with a `usage_day` | The route generations, text edits and translations of a route's explanations (CR-26) counted on `usage_day` (FR-29) |
| `token_version` | integer | not null, default 0, ≥ 0 | Raised by a password change; an access token that names an older version is rejected (FR-76) |
| `preferences` | jsonb | null; an object | The usual pace, budget level, transport mode and interests, checked by `app.schemas.account.Preferences`; null before they are first saved (FR-77) |
| `created_at`, `updated_at` | timestamptz | not null | |

Deleting a user deletes their routes (cascade), so "delete my account" removes all their data.

Route generation (WBS-4.4, not built yet) will count a request at its first LLM call, in one
`UPDATE` that resets the counts when `usage_day` is not today in Istanbul, checks the limit and
adds one, so two parallel requests cannot both take the last one. The counts are on `users`, not
taken from `routes`: a traveler can delete routes (FR-62), and a text edit creates no new route
(agreed on #64).

### 3.3 Routes

Every generated route is stored straight away as a **draft** owned by the user. Edits (manual or
natural language) change that stored route, and "save" gives it a title and sets
`status = 'saved'`. This keeps the API stateless: the frontend only needs the route ID. Drafts
that have not changed for 7 days are deleted (Q-08). There is no scheduler on the free tier, so the
API runs this delete whenever a user generates a new route; a partial index on drafts keeps it cheap.

**`routes`**: one trip; the request parameters, the edits so far and the latest validation result.

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `id` | uuid | PK | |
| `user_id` | uuid | FK → `users`, delete cascades, index with `updated_at` | Owner; every query filters by it |
| `status` | text | `draft` or `saved` | |
| `title` | text | **required when saved**; 1–200 characters | "3 days in Istanbul", editable |
| `start_date` | date | not null | First day of the trip; needed to check closed days and seasons (Q-07a) |
| `day_count` | smallint | 1–7 (Q-07b) | |
| `budget_try` | numeric(10,2) | > 0 | Total budget |
| `budget_level` | text | `economy`, `mid_range`, `high` (Q-07c) | Sets meal cost estimates |
| `pace` | text | `relaxed`, `normal`, `intensive` (Q-07c) | Sets the daily load limit |
| `visitor_type` | text | `foreign` or `citizen`, not null, default `foreign` (Q-11) | Selects which fee applies (R3) |
| `accommodation_name`, `accommodation_location` | text, geography(Point) | null; a name needs a location; name 1–200 characters; location inside Istanbul | Where the traveler stays (optional; a point picked on the map may have no name) |
| `constraints` | jsonb | not null, default `{}`, must be a JSON object | Edits that must survive regeneration (table below) |
| `total_cost_try`, `total_travel_minutes` | numeric, integer | null, ≥ 0 | Totals from the last validation |
| `admission_pricing` | jsonb | nullable, JSON object with shape `AdmissionPricingV1` when populated | Original admission quotes and evidence, effective charges, card comparison and purchase, and explicit transport and day totals (#167, #176) |
| `undo_snapshot` | jsonb | nullable, JSON object with shape `UndoSnapshot` when populated | The plan of before the last assistant edit and the version that edit made (CR-16, below) |
| `warnings` | jsonb | not null, default `[]`, must be a JSON list | Last validation result, e.g. `[{"code": "HOURS_UNVERIFIED", "day": 1, "position": 3}]`; a warning without a stop may name a place with `place_id`, e.g. a required place left out of the timeline (FR-41, Q-37) |
| `version` | integer | not null, ≥ 1, default 1 | Optimistic locking: every change to the route or its stops increases it. An edit sent with an old version gets **409 Conflict**, so two open tabs cannot overwrite each other |
| `created_at`, `updated_at` | timestamptz | not null | A stop edit also updates the route row (version), so `updated_at` is the time of the last edit |

Where each edit type from the charter (§3, natural-language editing) is stored. Manual edits
(T-07) use the same places, so a stop removed by hand does not come back after regeneration:

| Edit | Stored in |
|---|---|
| Budget ("lower the budget to 3000 TL") | `routes.budget_try` |
| Category ("no more museums") | `constraints.category_weights`, e.g. `{"museum": 0}` |
| Walking amount ("less walking") | `constraints.max_walking_minutes` |
| Days | `routes.day_count`; the service deletes or moves stops of removed days |
| Add a place | `constraints.required_place_ids` (missing in v0.3) |
| Remove a place | `constraints.removed_place_ids` |
| Accommodation stops (CR-16) | `constraints.accommodation_stops` (midday rest and end-of-day return per day) |
| Day hours & meal times (CR-16) | `constraints.day_start_minute`, `day_end_minute`, `day_hours_overrides`, `lunch_minute`, `dinner_minute`, `meal_minutes`, `meal_times_overrides` |
| Visit duration overrides (CR-16) | `constraints.visit_duration_overrides` (`place_id` → minutes) |
| Transport & transit modes (CR-16) | `constraints.transport_mode` (`driving` / `transit`) and `constraints.transit_modes` |

The JSON shapes are defined once, as Pydantic models in the backend (`RouteConstraints`,
`RouteWarning`; unknown keys rejected). The database only checks that `constraints` is an object
and `warnings` is a list. Warnings store a code and where it applies, never a ready-made sentence;
the UI turns codes into Turkish or English text. The validator (WBS-5.2) owns the list of codes,
e.g. `HOURS_UNKNOWN`, `FEE_SYNTHETIC`, `PRAYER_TIMES` (the charter keeps mosques on fixed hours
with a warning).

**`route_interests`**: which categories the traveler chose (primary key = both columns). Deleting a route deletes its interests; a category in use cannot be deleted.

**`route_stops`**: the ordered stops of every day.

| Column | Type | Rules | Meaning |
|---|---|---|---|
| `route_id` | uuid | FK → `routes`, delete cascades | |
| `day_number`, `position` | smallint | day 1–7, position ≥ 1; unique together per route, checked at commit (`uq_route_stops_order`) | Day and order within the day. The check runs at commit, so two stops can swap positions in one edit |
| `kind` | text | `visit`, `meal` or `accommodation` (CR-16, migration `0007`) | Meals are breaks with a budget-level cost; accommodation stops mark a midday rest or end-of-day return to the traveler's stay |
| `place_id` | bigint | FK → `places`, **required for visits, empty for meals and accommodation stops**; **once per route**, checked at commit (`uq_route_stops_place`); a place used in a route cannot be deleted | Guarantees every visited place exists in our database (NFR data correctness) and that the LLM cannot repeat a place |
| `label` | text | null, 1–200 characters | e.g. "Lunch" for meals |
| `arrival_minute`, `departure_minute` | smallint | 0–2880, arrival ≤ departure, filled together | Planned times |
| `travel_minutes_from_previous`, `travel_mode` | smallint, text | null; minutes ≥ 0; `walking` or `driving`; filled together | Leg from the previous stop. For the first stop of a day: from the accommodation if there is one, otherwise both are empty |
| `cost_try` | numeric(10,2) | null, ≥ 0 | Original planned visit fee or meal estimate in lira. Priced routes carry the effective admission separately in `routes.admission_pricing`. |
| `explanation` | text | null, ≤ 1000 characters | The LLM's short reason for this stop |

A stop's `day_number` must not exceed the route's `day_count`. A `CHECK` cannot look at another
table, so the API service enforces this rule and a test covers it.

Migration `0006` adds the nullable pricing column. New itinerary totals, stops and pricing are
stored in one transaction. Save and rename retain the snapshot, and reopen reads its explicit
transport and totals. For legacy rows with SQL `NULL`, the stored stops and total still provide
transport and day totals. See [Admission pricing](AdmissionPricing.md) for the API and rollout.

Migration `0008` adds the nullable `undo_snapshot` (CR-16, #229). An assistant edit stores the plan
it replaces there: dates, days, budget, levels, pace, visitor type, interests, `constraints`, stops
with their planned costs and explanations, totals, warnings and `admission_pricing`. The
accommodation's name and position are not copied, because an edit never changes them (NFR-15). An
undo restores the plan as the next version and empties the column; so does any other plan change. It
is refused (409) unless `routes.version` is still the version the edit made, which also covers a new
title. A downgrade drops only the kept plans.

The LLM output (days → stops) maps to these rows one to one, so İbrahim's route schema (WBS-4.1)
and this table must use the same field names.

### 3.4 Supporting tables

**`travel_times`** (Mustafa, WBS-5.1): cached OpenRouteService results between two places, so the
same pair is never requested twice (free tier: 500 matrix requests per day). Primary key:
`(origin_place_id, destination_place_id, mode)`; origin and destination differ, and
`duration_seconds` and `distance_meters` are ≥ 0. `source = 'straight_line'` marks the fallback
estimate used when ORS is not available. Such rows are temporary: the distance service asks ORS
again for those pairs and replaces them, and a route that uses one gets a warning code, so the
estimate never looks exact (Q-09b). `fetched_at` tells how old a cached value is. Trips
from the accommodation are not cached, because the accommodation is not a place.

**`llm_calls`** (İbrahim): one row per LLM request with `purpose`, `provider`, `model`,
`prompt_tokens`, `completion_tokens`, `latency_ms` (all ≥ 0) and `outcome` (`ok`,
`invalid_output`, `timeout`, `rate_limited`, `error`). The token counts are null when the
provider returns no usage, for example after a timeout or an error. `rate_limited` counts the
free-tier limit hits separately from other errors (R-08). Generation runs within
the request, and the route row is written only once a valid route exists; so `route_id` is empty
for the calls of a failed generation, and becomes empty when the route is deleted (the log row
stays; it holds no personal data). It gives real numbers for the AI-usage/cost report and the
30-second performance target. Prompts and answers are **not** stored (privacy, size).

**`place_reviews`** (Deniz, WBS-12.1 / #173; FR-67, FR-68): one row per `(place_id, user_id)` with
`rating` (`SMALLINT`, `CHECK (rating BETWEEN 1 AND 5)`), optional `comment` (`TEXT`,
`CHECK (comment IS NULL OR char_length(comment) <= 1000)`), `created_at` and `updated_at`
(maintained by `trg_place_reviews_updated_at`). `ON DELETE CASCADE` on both `places.id` and
`users.id` ensures account deletion removes reviews cleanly (FR-17). Public reads expose only a
neutral author label (`"Traveler"`), never emails or user IDs.

**`place_favorites`** (Hikmet, CR-19 / #274; FR-78): one row per `(user_id, place_id)`, the primary key,
with `created_at` for the order of the list. `ON DELETE CASCADE` on both `users.id` and `places.id`
removes the favorites with the account (FR-17).

**`visited_places`** (Hikmet, CR-21 / #299; FR-81): one row per `(route_id, place_id)`, the primary key,
with `created_at`, for a visit the traveler marked as visited. It is not a column of `route_stops`,
because an edit writes the stops again. A mark changes neither `routes.version` nor `updated_at`.
`ON DELETE CASCADE` on both `routes.id` and `places.id` removes the marks with the route and the
account (FR-17). The mark of a visit that was taken out of the route stays and is not shown.

**`explanation_translations`** (İbrahim, CR-26; FR-24): the explanations of a route in the other
language, one row per `(route_id, language, source_hash)`, the primary key. `language` (`en` or `tr`)
is the language of `text`, and `source_hash` is the SHA-256 of the original in
`route_stops.explanation`, 64 hexadecimal characters; the original can be too long for an index. The
key is the text and not the place, so a new explanation never gets the translation of an old one,
and an explanation that an undo brings back still has its own. A translation changes neither
`routes.version` nor `updated_at`. `ON DELETE CASCADE` on `routes.id` removes the rows with the
route and the account (FR-17). The language of an original is not stored: `app.core.text_language`
reads it from the words, so routes planned before CR-26 work too.

### 3.5 Indexes

Besides the primary keys and unique constraints:

- GiST on `places.location` (distance queries) and the partial unique index on
  `places.wikidata_id WHERE is_active`;
- the GiST index of the opening-hours overlap rule, which also serves lookups by place;
- `routes (user_id, updated_at DESC)` for "my routes" and `routes (updated_at) WHERE status = 'draft'`
  for the draft cleanup;
- `route_stops (place_id)`, `travel_times (destination_place_id)`, `llm_calls (route_id)`,
  `place_reviews (place_id)`, `place_reviews (user_id)` `place_favorites (place_id)` and `visited_places (place_id)`, so deleting a place, user or route
  does not scan these tables.

Every other foreign key is the first column of a primary key or unique constraint, except the
references to `categories`, which are never deleted.

### 3.6 Checked in a real database

The schema was created from this document as SQL in PostgreSQL 16 + PostGIS 3, and **110 checks**
were run on 1 Nov. All of them pass:

- **38 rules kept from v0.3.** Duplicate places, verified hours without a source, a visit without
  a place, deleting a place a route still uses, overlapping stop positions, cascades, and so on.
- **49 new rules.** Swapped coordinates, `javascript:` links, overlapping and seasonal hours, last
  entry, euro fees, the same place twice in a route, JSON shapes, the `updated_at` trigger,
  optimistic locking and the `rate_limited` LLM outcome, among others.
- **23 results of the example queries in §3.7 on sample data.** Open, closed or unknown; fees with
  fallback and euro conversion (since v1.5 also an `unknown` fee status); candidate places; draft cleanup.

A rejection counts only if the error names the intended constraint, so a typo cannot pass as
"rejected". Two checks are negative controls that must fail. The checks now run as pytest
integration tests in CI on PostgreSQL 17 + PostGIS 3.6 (`tests/integration/backend/test_schema_rules.py`
and `test_schema_queries.py`). A further test checks that the database built by the migrations
matches the SQLAlchemy models (`test_schema_matches_models.py`), and `test_category_defaults.py`
checks the eight category rows of migration `0003`.

### 3.7 Example queries (tested)

These show that the schema answers the questions the other modules ask. The validator may implement
the same rules in Python; the results must match.

**(a) Is a place open for a visit from `:arrive` to `:leave` (minutes after midnight) on `:day`?**
Returns `open`, `closed` or `unknown` (rules in §3.1).

```sql
WITH intervals AS (
  SELECT h.opens_minute AS o, h.closes_minute AS c, h.last_entry_minute AS le
  FROM place_opening_hours h
  WHERE h.place_id = :place_id
    AND h.weekday = EXTRACT(ISODOW FROM :day)::int - 1          -- 0 = Monday
    AND daterange(h.valid_from, h.valid_to, '[]') @> :day
  UNION ALL                                                      -- yesterday's rows past midnight
  SELECT h.opens_minute - 1440, h.closes_minute - 1440, h.last_entry_minute - 1440
  FROM place_opening_hours h
  WHERE h.place_id = :place_id
    AND h.weekday = EXTRACT(ISODOW FROM :day - 1)::int - 1
    AND h.closes_minute > 1440
    AND daterange(h.valid_from, h.valid_to, '[]') @> (:day - 1)
)
SELECT CASE
  WHEN p.hours_status = 'unknown'
    OR NOT EXISTS (SELECT 1 FROM place_opening_hours h
                   WHERE h.place_id = p.id AND daterange(h.valid_from, h.valid_to, '[]') @> :day)
    THEN 'unknown'
  WHEN EXISTS (SELECT 1 FROM intervals i
               WHERE i.o <= :arrive AND :leave <= i.c AND (i.le IS NULL OR :arrive <= i.le))
    THEN 'open'
  ELSE 'closed'
END
FROM places p WHERE p.id = :place_id;
```

Checked cases include: Topkapı on a winter Saturday (open), on a Tuesday (closed), arriving
after the last entry (closed), a summer Saturday in 2027 (open, summer rows), December 2027 with
no rows entered (unknown), and a place open Friday 20:00–02:00 on Saturday at 01:00 (open).

**(b) Fee in lira for the route's visitor type** (null = unknown). The rate is cast to `numeric`:
sent as a Python float it would make `round` fail, and money is never a float anyway.

```sql
SELECT COALESCE(
  (SELECT round(f.amount * CASE f.currency WHEN 'EUR' THEN CAST(:eur_try_rate AS numeric)
                                ELSE 1 END, 2)
   FROM place_fees f
   WHERE f.place_id = p.id AND f.visitor_type IN (:visitor_type, 'standard')
   ORDER BY f.visitor_type = 'standard'                          -- exact visitor type first
   LIMIT 1),
  CASE
    WHEN p.fee_status = 'default' THEN COALESCE(c.default_fee_try, CAST(0.00 AS numeric(10, 2)))
    WHEN p.fee_status <> 'unknown' THEN c.default_fee_try
  END) AS fee_try  -- Q-59, CR-14
FROM places p JOIN categories c ON c.code = p.category_code
WHERE p.id = :place_id;
```

**(c) Candidate places for a route** (an example only; WBS-4.2 owns the real query and its scoring):

```sql
SELECT p.id, p.name
FROM routes r JOIN places p ON p.is_active
WHERE r.id = :route_id
  AND (p.category_code IN (SELECT category_code FROM route_interests WHERE route_id = r.id)
       OR EXISTS (SELECT 1 FROM place_extra_categories e
                  JOIN route_interests i ON i.route_id = r.id AND i.category_code = e.category_code
                  WHERE e.place_id = p.id))
  AND (r.accommodation_location IS NULL OR ST_DWithin(p.location, r.accommodation_location, 5000))
  AND NOT COALESCE(r.constraints -> 'removed_place_ids' @> to_jsonb(p.id), false)
ORDER BY p.popularity_score DESC
LIMIT 60;
```

Without the `COALESCE`, a route whose `constraints` has no `removed_place_ids` key gets no
candidates at all, because the comparison returns null. One of the negative controls in §3.6
shows this. Places in `required_place_ids` are added to the result.

## 4. Decisions to defend

### 4.1 Design decisions

1. **Opening hours as rows in minutes, plus the raw OSM text.** The validator asks "is it open on
   Tuesday at 14:30?" with a simple query instead of parsing OSM syntax every time; the raw text
   stays for traceability.
2. **Every hour and fee carries a status and a source.** This is the D-01 acceptance criterion
   ("verified, each with source URL and date") and lets the UI warn about unverified data (R-07).
3. **Categories in their own table with defaults.** Adding a category is a data change, not a
   schema change, and defaults fill the gaps in OSM data (R-07). The codes follow the OSM tags, so
   the loader maps data to categories without guesswork.
4. **The ranking keeps its input.** `wikidata_sitelinks` is stored next to `popularity_score`, so
   the top-100 list can be recomputed and explained.
5. **Drafts are stored, edits are remembered.** Editing and saving work on one stored route, and
   `constraints` keeps what the user asked for ("less walking", "no more museums"), so a
   regenerated route does not lose earlier edits.
6. **Delete rules.** Deleting a user deletes their routes (KVKK). A place used in a route cannot
   be deleted, only deactivated.
7. **Fees per visitor type from the start.** Museum fees by visitor type (R3) need no schema change
   later; the museum card (R5) only adds its own table (§7).
8. **Only what the MVP needs.** Reviews (R4) and multiple cities are added later as new tables or
   columns (§7).
9. **The database rejects impossible data, whoever writes it.** The loader writes directly, and
   LLM output passes through code we write; database rules hold for both.
10. **Seasons as date ranges, and "no data" is not "closed".** Seasons are stored as dates,
    because the switch dates change from year to year. A date that no hours row covers gives
    "unknown", so missing summer hours never hide a place.
11. **Optimistic locking for routes.** Two tabs editing the same route: the second save gets 409
    Conflict instead of silently overwriting the first. SQLAlchemy supports this directly
    (`version_id_col`).
12. **Only the `route_stops` keys are checked at commit.** They must allow swaps in one edit. The
    place keys stay immediate, because PostgreSQL cannot use a deferred key for
    `INSERT ... ON CONFLICT`, which the loader needs.

### 4.2 Security and personal data

| Risk | What the schema and the API do |
|---|---|
| Place data is open: anyone can edit OpenStreetMap | Links must be `http(s)://` (no `javascript:` links in the UI), text has length limits, and the UI shows place text as plain text, never as HTML. The LLM may only return place IDs from the candidate list (Pydantic model and foreign key), so text inside a description cannot add places or change prices |
| Seeing another user's route | Every route query filters by `user_id`; UUIDs are only a second line of defense |
| Becoming admin | `role` is never read from a request; registering always creates a `traveler`. The first admin is created by a command that reads the e-mail and password from environment variables (nothing in the repository) |
| Personal data (KVKK) | Stored: e-mail, password hash, last login, the day's generation, text-edit and translation counts, trips (dates, accommodation, visits marked as visited), reviews, trip preferences and favorite places. Drafts are deleted after 7 days (Q-08); "delete my account" deletes all of it; `llm_calls` holds no personal data. Logs never contain e-mails, passwords, tokens or the accommodation, and the accommodation is never sent to the LLM (NFR Security) |
| Free-tier limits of the LLM APIs (R-08) | A daily limit per traveler on generations, text edits and translations (FR-29), counted in `users.usage_day`, `generations`, `text_edits` and `translations` (§3.2) |

## 5. What this means for each stream

| Who | Uses | Needs to agree on |
|---|---|---|
| Deniz | Loads `places`, `place_extra_categories`, `place_opening_hours` (with seasons and last entry), `place_fees` (with currency); follows the loader rules and the use of the category defaults in §3.1 | Answered |
| Mustafa | Hours rule of §3.1 (open, closed, unknown), fees in lira via the configured rate, visit minutes; reads and writes `travel_times`; writes `routes.warnings` as codes | Answered |
| İbrahim | Route schema (WBS-4.1) uses the `route_stops` fields; edit parser writes `routes.constraints` (keys in §3.3, including `required_place_ids`); writes `llm_calls`; the accommodation never goes into a prompt | Answered |
| Hikmet | Route view shows stops, costs, explanations and warnings (codes → text); sends the route `version` back with every edit and reloads on 409; shows place text as plain text | How drafts appear in the UI (Q-08, no schema change) |
| Celil | Models, migration, tests; auth uses `users`; the API rules of §3.3 and §4.2 | Done (v1.0) |

## 6. Questions

These questions came up while drafting the schema with Claude. Instead of guessing, they were
listed with a proposal, and the team answers on the PR ("OK" is enough if you agree).

### Answered

| ID | Question | Decision | Answered by |
|---|---|---|---|
| Q-01 | Are the eight category codes also the interests users choose in the trip form? | Yes; the UI shows `name_en`/`name_tr` | İbrahim, 1 Nov |
| Q-02 | Update key; keep the Wikidata ID? | `(osm_type, osm_id)`; Wikidata ID kept, unique among active places | Deniz, 31 Oct |
| Q-03 | Who turns OSM hours into rows? | The loader, at import time (also for category defaults) | Deniz, 31 Oct |
| Q-04 | Fees and "free" | One row per visitor type, `standard` for the general ticket; free = 0 | Deniz, 31 Oct |
| Q-05 | Popularity | Wikidata sitelinks (stored) scaled to 0–1 | Deniz, 31 Oct |
| Q-06 | Visit time | Category default, overridable per place | Deniz, 31 Oct |
| Q-07a | Does the trip form ask for a start date? | Yes | İbrahim, 1 Nov |
| Q-07b | Maximum number of days? | 1–7 | İbrahim, 1 Nov |
| Q-07c | Values for budget level and pace? | `economy`/`mid_range`/`high`; `relaxed`/`normal`/`intensive` | İbrahim, 1 Nov |
| Q-08 | How long are unsaved draft routes kept? | 7 days without a change, then deleted. How drafts appear in the UI is Hikmet's design question (UI Spec Lite) and does not change the schema | İbrahim, 1 Nov |
| Q-09a | Hours past midnight in one row (Fri 20:00–02:00 = 1200–1560): fine for the validator? | Yes. The validator checks day D's rows plus the previous day's rows with `closes_minute > 1440`, shifted by −1440, as in the §3.7 query | Mustafa, Deniz, 1 Nov |
| Q-09b | Cache both walking and driving times? Store straight-line fallbacks? | Both modes. Straight-line rows are temporary: the distance service asks ORS again for those pairs, and a route that uses one gets a warning code | Mustafa, 1 Nov |
| Q-10 | Keep the `llm_calls` log? | Yes, numbers only, no prompt text. Token counts are optional, and `rate_limited` is a separate outcome (İbrahim's review) | İbrahim, 1 Nov |
| Q-11 | Is the visitor type asked in the trip form? Default? | Asked; default `foreign`. Fees per visitor type (part of T-14) move into the baseline | İbrahim, 1 Nov |
| Q-12 | Keep both `places.fee_status = 'synthetic'` and `place_fees.is_synthetic`? | Keep both; the loader sets them together | Deniz, 1 Nov |
| Q-13 | Can a place have extra categories besides its main one? | Yes: the main category stays on `places` and sets the defaults; extra categories in `place_extra_categories`, used only to match interests | Deniz, İbrahim, 1 Nov |
| Q-13b | When a place has several types, which one becomes the main category? | Most specific first: `palace`, `place_of_worship`, `museum`, `market`, `park`, `viewpoint`, `historic`, `attraction` (proposed by Claude, asked for in Deniz's review) | İbrahim, 1 Nov |
| Q-14a | Store opening hours per season? | Yes: `valid_from`/`valid_to` on hours rows; only rows valid on the stop's date are used, and no row for that date means unknown (warning), not closed | Mustafa, Deniz, 1 Nov |
| Q-14b | Store the last entry time? | Yes, optional `last_entry_minute`, filled when the official page states it; when set, the arrival must be at or before it | Mustafa, Deniz, 1 Nov |
| Q-15 | Store each fee in the currency it is published in? | Yes: `amount` + `currency`; converted once with `EUR_TRY_RATE` into `route_stops.cost_try`, so costs and the budget check stay in lira; a missing fee stays null (unknown + warning), never 0 | Mustafa, Deniz, 1 Nov |
| Q-16 | Default visit time, fee and opening hours of each category? | As in §3.1: never more optimistic than a real place of the category, null (unknown) where places share no window or price. Confirmed value by value in the review of #13, including the park and viewpoint hours instead of `24/7` and the Tuesday–Sunday windows of museums and palaces | Deniz, 3 Nov |

### Open

None. Hikmet's view on how draft routes appear in the UI (Q-08) goes into the UI Spec Lite.

## 7. Not modelled on purpose, and later

**Not modelled in the MVP** (the UI already asks users to check official hours):

- **Holiday hours and one-off closures.** On the first day of a religious holiday, Ministry
  museums open at 13:00 and most National Palaces stay closed. No holiday falls on the demo days
  (26–28 Dec). Temporary closures are handled by setting `is_active = false`. Later: a
  `place_closures` table (place, date, hours).
- **Mosque prayer times.** Out of scope in the charter: fixed hours with a warning (the category
  default, §3.1).
- **Public transport and ferries.** Stretch goal T-13; travel modes are walking and driving.
- **Child, student and museum-card prices.** The museum card is R5 (below).
- **Price changes during the year.** `checked_at` shows how old a fee is; the top 100 are
  re-checked before the demo.

**Later, if the scope grows:**

- **Museum card (R5, T-14):** a `museum_cards` table (name, price, valid days) and a link table to
  the museums it covers.
- **More cities:** a `city_code` column on `places` and `routes`; the Istanbul coordinate checks
  become per-city checks.
- **Edit history:** a `route_edits` table if we want undo or an audit of natural-language edits.
- **Place search for manual adds:** the API folds Turkish letters, so "suleymaniye" finds
  "Süleymaniye". With fewer than 2,000 places no search index is needed.

## 8. Next steps

1. Hikmet decides how draft routes appear in the UI (Q-08) for the UI Spec Lite.
2. Done in v1.1: tests first (the checks of §3.6 as pytest tests), then the SQLAlchemy models
   (GeoAlchemy2 for the geography columns, one new dependency) and migration `0002` (`btree_gist`,
   tables, the `updated_at` trigger). Done in v1.2: the category rows in migration `0003`, with
   the default values of §3.1 (confirmed by Deniz, Q-16).
3. The final diagram and a data dictionary in the course format (Week 5, slide 15) go into the
   Requirements Analysis (due Sun 29 Nov).

## Change history

| Version | Date | Change |
|---|---|---|
| 0.1 | 31 Oct 2026 | First draft (Celil, with Claude) |
| 0.2 | 31 Oct 2026 | Deniz's proposal after a review with Gemini (shared as a PDF diagram): category codes from OSM tags; `wikidata_sitelinks`, `description`, `name_en` on places; Wikidata ID unique among active places; `synthetic` fee status; hours past midnight in one row; `checked_at` dates; `routes.visitor_type` and `routes.constraints`; budget levels economy/mid_range/high; `fetched_at` and `created_at` timestamps; `timeout` outcome |
| 0.3 | 31 Oct 2026 | Deniz's v0.2 merged into this document (Celil, with Claude). Kept `sort_order`, `address`, `website` and the `created_at` convention from v0.1; added the fee lookup order and questions Q-11, Q-12. The diagram shows every column and note of Deniz's v0.2 diagram. After a full review: timestamp rule made explicit, `users.updated_at`, unique opening intervals, accommodation rule relaxed, `visitor_type` default, delete rules for interests and LLM log, index list; schema checked in PostGIS (§3.6); open questions explained with a "why it matters" column |
| 0.4 | 1 Nov 2026 | Second full review (Celil, with Claude) against the charter's edit types, the plan's data rules, real Istanbul data and every route flow. New questions Q-13 (extra categories), Q-14a/b (seasonal hours, last entry) and Q-15 (fee currency), drawn into the schema as proposals. The opening-hours overlap rule replaces the unique key. New CHECKs: coordinates inside Istanbul, `http(s)` links only, text limits, non-negative numbers, paired columns, JSON shapes. Also new: one stop per place per route, `routes.version` (optimistic locking), `updated_at` set by a trigger, the draft cleanup index, indexes on `llm_calls` and `travel_times`. Documented: edit types and JSON shapes, loader rules, local time and weekday rules, security and personal data, tested example queries; 108 checks in PostGIS |
| 0.5 | 1 Nov 2026 | Answers recorded (Celil, with Claude): Deniz (Q-12, Q-13; OK on Q-09a, Q-14a, Q-14b, Q-15, with last entry filled only when the official page states it) and İbrahim (Q-01, Q-07a–c, Q-08, Q-10, Q-11, Q-13). From İbrahim's review: `rate_limited` LLM outcome, token counts explicitly optional. New Q-13b (main category order, from Deniz's review). Answered and open questions in one table each; 110 checks |
| 1.0 | 1 Nov 2026 | Mustafa's answers recorded (Q-09a, Q-09b, Q-14a, Q-14b, Q-15), so every question that affects the schema is answered; Q-08 and Q-13b moved to Answered. Straight-line travel times documented as temporary, with a warning code (Q-09b). Agreed version (Celil, with Claude) |
| 1.1 | 1 Nov 2026 | Schema implemented (Celil, with Claude): SQLAlchemy models, migration `0002`, the checks of §3.6 as pytest tests (rules, example queries, models match migrations). Fee query of §3.7 (b): exchange rate cast to `numeric`, found by the tests |
| 1.2 | 2 Nov 2026 | Category default values (§3.1) proposed by Claude for Celil, for Deniz to confirm: visit times, fees and hours with the reason for each, and how the loader uses them. Migration `0003` inserts the eight rows; tests for the rows and for two more category rules (visit time, fee) |
| 1.3 | 4 Nov 2026 | Deniz's confirmation of the category defaults (review of #13, 3 Nov) recorded as Q-16 (Celil, with Claude). No value changed |
| 1.4 | 19 Nov 2026 | The mark of a place an administrator deactivated (FR-65, Q-34; #23 PR C, written with Claude Code by Celil): `places.deactivated_by_admin_at` and `ck_places_admin_deactivated_inactive` (migration `0004`); loader rule 2 keeps a marked place inactive and counts it. 25 Nov, from the review of #60: a marked place makes no room under `uq_places_wikidata_active`, and a reactivation is not marked, so it lasts until the next load when the data lists the place as inactive (§3.1 rule 2) |
| 1.5 | 28 Nov 2026 | The fee lookup honours `places.fee_status = 'unknown'` (Q-59, answered by İbrahim as PO on #53; #40): without its own fee rows, such a place gets an unknown fee (null, warning) instead of its category's default, so the documented lookup and the route costs no longer count a paid park or viewpoint without a known fee as free (candidate selection's estimate in `CANDIDATE_QUERY_SQL` did so too until #107, 2 Dec). §3.1's lookup rule, loader note and data dictionary, §3.7 (b) and its test (one more case) changed; `route_engine/costs.py` already did this since #79 (Celil, with Claude Code) |
| 1.6 | 28 Nov 2026 | Each traveler's route generations and text edits per Istanbul day (FR-29, agreed with İbrahim on #64; #92): `users.usage_day`, `generations` and `text_edits` with their CHECKs (migration `0005`), to be counted by route generation in one `UPDATE` (WBS-4.4). §4.2 no longer counts generations from `routes.created_at`. The migration adds one nullable date, two integers that default to 0 and three CHECKs that existing rows meet (Celil, with Claude Code). Follows v1.5 (#89) |
| 1.7 | 17 Dec 2026 | Open-air monuments without a gate or ticket office (`historic` / `attraction`) may be stored with `fee_status = 'default'` and no `place_fees` rows, resolving to `0.00` TRY (`COALESCE(c.default_fee_try, 0.00)`) with `FEE_ASSUMED_FREE` while gated places with `fee_status = 'unknown'` stay `NULL` (CR-14, #195; Deniz, with Gemini). No schema migration needed |
| 1.8 draft | 19 Dec 2026 | Add the nullable `AdmissionPricingV1` snapshot in migration `0006` and distinguish the planned visit fee from the effective charge. Card catalog and policy approval are tracked in #176. |
| 1.10 | 22 Dec 2026 | One undo of the last assistant edit (CR-16, #229): the nullable `routes.undo_snapshot` with `ck_routes_undo_snapshot_object` (migration `0008`, §3.3; İbrahim, with Claude Code). One column instead of a history table, because only one step can be undone |
| 1.11 | 23 Dec 2026 | Added `place_reviews` (FR-67, FR-68, #173: integer `rating` 1..5, optional `comment` <= 1,000 chars, `UNIQUE(place_id, user_id)`, `trg_place_reviews_updated_at`, `ON DELETE CASCADE`) in migration `0009` (`20261223_0009_place_reviews.py`) (Deniz, with Gemini) |
| 1.12 | 24 Dec 2026 | The account page (CR-19, #274): `users.token_version` (migration `0010`, FR-76), `users.preferences` (migration `0011`, FR-77) and `place_favorites` (migration `0012`, FR-78) (Hikmet, with Claude Code) |
| 1.13 | 24 Dec 2026 | Visits marked as visited (CR-21, #299): `visited_places` (migration `0013`, FR-81) (Hikmet, with Claude Code) |
| 1.14 | 24 Dec 2026 | Explanations in the language of the page (CR-26): `explanation_translations`, `users.translations` and the purpose `translate` in `ck_llm_calls_purpose` (migration `0014`, FR-24, FR-28, FR-29) (İbrahim, with Claude Code) |
