# Rotala Data Pipeline (`T-01` / `D-01`)

Scripts and data artifacts that collect, clean, enrich, and load Istanbul places into PostgreSQL/PostGIS.

## Directory Layout

| Path | Tracked in Git | Purpose |
|---|---|---|
| `data/scripts/` | Yes | Collection (`WBS-1.1`), cleaning/loading (`WBS-1.2`), and verification scripts (`WBS-1.3`, `WBS-1.4`) |
| `data/raw/` | No (`.gitignore`) | Dated raw Overpass JSON (`overpass_places_YYYY-MM-DD.json`), Wikidata SPARQL JSON (`wikidata_entities_YYYY-MM-DD.json`), `collected_places.json`, and `coverage_report.json` |
| `data/processed/` | Yes | Cleaned and normalized datasets ready for database loading (`WBS-1.2`) |
| `data/manual/` | Yes | Manually verified hours and fees for the Top-100 places with source URLs (`WBS-1.3`) |

## WBS-1.1: Place Data Collection (`data/scripts/collect_places.py`)

Collects Istanbul places across the 8 schema categories from **OpenStreetMap (Overpass API)** and enriches linked entities via **Wikidata SPARQL**.

### Target Categories (`categories.code`, Q-13b Priority Order)

| Priority | Category Code | Primary OSM Tags |
|---|---|---|
| 1 | `palace` | `historic=palace`, `castle_type=palace`, `building=palace` |
| 2 | `place_of_worship` | `amenity=place_of_worship`, `building` in `mosque`, `church`, `synagogue`, ... |
| 3 | `museum` | `tourism=museum`, `amenity=museum` |
| 4 | `market` | `amenity=marketplace`, `shop=mall`, `historic=bazaar`, `building=bazaar` |
| 5 | `park` | `leisure` in `park`, `garden` (with `wikidata`), `nature_reserve` (with `wikidata`) |
| 6 | `viewpoint` | `tourism=viewpoint` |
| 7 | `historic` | `historic=*` (monument, cistern, castle, fort, ruins, tower, ...) |
| 8 | `attraction` | `tourism` in `attraction` (with `wikidata`), `gallery` (with `wikidata`), `theme_park`, `aquarium`, `zoo`, `artwork` (with `wikidata`) |

When an OSM element matches multiple categories (e.g. Topkapı Palace has both `castle_type=palace` and `historic=castle`; Ayasofya has `amenity=place_of_worship` and `historic=monument`), the highest-priority match becomes `category_code` and the remaining matches are stored in `extra_categories` (`place_extra_categories`).

### Latest Collection Coverage (`2026-11-01`)

| Category | Places | Opening Hours | Fee Info | Wikidata ID |
|---|---:|---:|---:|---:|
| `palace` | 8 | 3 | 4 | 4 |
| `place_of_worship` | 738 | 10 | 0 | 737 |
| `museum` | 190 | 60 | 44 | 72 |
| `market` | 211 | 39 | 0 | 30 |
| `park` | 39 | 3 | 1 | 39 |
| `viewpoint` | 40 | 0 | 1 | 1 |
| `historic` | 310 | 3 | 3 | 89 |
| `attraction` | 64 | 10 | 1 | 26 |
| **Total** | **1600** | **128** | **54** | **998** |

### Running the Collector

From the repository root:

```bash
# Run using cached responses in data/raw/ if available (Mitigation R-08)
uv run python -m data.scripts.collect_places

# Force a fresh fetch from Overpass API and Wikidata SPARQL
uv run python -m data.scripts.collect_places --refresh

# Custom output directory, collection date, and Wikidata batch size
# Note: Since raw files are dated (e.g. overpass_places_YYYY-MM-DD.json), pass --date YYYY-MM-DD to reuse a past snapshot.
# Reusing a legacy Wikidata cache lacking P31/P625 fields refreshes those entries in place; omit --date or pass today's date to keep an older snapshot file unchanged.
uv run python -m data.scripts.collect_places --output-dir data/raw --date 2026-11-01 --batch-size 50

# Audit active Wikidata links (P31=Q5 human, P625 coordinate distance > 1 km, label conflicts, dead Q-IDs; Issue #33)
uv run python -m data.scripts.collect_places --audit-cleaned data/processed/cleaned_places.json
```

## WBS-1.2: Clean and Load Place Data (`data/scripts/clean_places.py` & `load_places.py`)

Processes raw places into the cleaned, deduplicated dataset ([data/processed/cleaned_places.json](cleaned_places.json)) and upserts records into PostgreSQL/PostGIS.

### Transformations Applied:
1. **Market Noise & Province Boundary Filter**: Drops `amenity=marketplace` records without a Wikidata Q-ID (181 neighborhood street/livestock markets) and places outside the Istanbul administrative boundary polygon (`data/scripts/istanbul_boundary.json`, derived from OpenStreetMap administrative relation `#223474` (`name="İstanbul"`, `admin_level="4"`, `ISO3166-2="TR-34"`), downloaded on `2026-11-07` under ODbL `© OpenStreetMap contributors`), keeping 1,290 cleaned records (1,126 active, 164 inactive; including 4 curated Kadıköy landmarks from `#193`) strictly within Istanbul (`FR-01`). If `istanbul_boundary.json` is missing or unreadable, the cleaner raises immediately rather than falling back to the bounding box.
2. **Deduplication & Wikidata Sanitization (`uq_places_wikidata_active`)**: Multi-element Wikidata Q-IDs (e.g. Topkapı Sarayı polygon vs point; Basilica Cistern `way/1184924695` linked to `Q216511` with `category_code="museum"` per `Q-13b` and clean `name_en="Basilica Cistern"` so exit pin `node/11006008339` `"Basilica Cistern (Exit)"` becomes inactive — and is also explicitly listed in `_DEACTIVATED_OVERRIDES` so it stays inactive even if OSM drops its Q-ID or the polygon is missing) are resolved to a single active canonical record (`relation > way > node`), merging missing metadata (`opening_hours_raw`, `fee_raw`, `website`, `address`) and secondary categories into `place_extra_categories` while marking duplicate OSM elements `is_active = false`. Human Q-IDs (`wdt:P31 wd:Q5`), distant coordinate mislinks (`wdt:P625 > 1 km`, e.g. Fatih `Firuz Ağa Camii` `way/132277802` → `Q2565317`), event/agency mislinks, closed restoration venues (including `Fethiye Müzesi` `node/12243524937`, listed *Kapalı* on `muze.gov.tr` `FET01`, while `Fethiye Camii` `way/136456159` stays active), permanently closed venues (`Turkuazoo` / `SEA LIFE Istanbul` `node/2514747643` and `node/4966376521`, closed 2025-01-01), unlinked duplicates (`İbrahim Paşa Sarayı` `relation/8120955` housing `node/5113500256` Türk ve İslam Eserleri Müzesi, `Porta Aurea / Golden Gate` duplicate pylon `way/23272338` leaving `way/23272340` active, `Koca Sinan Paşa Külliyesi` `node/3374678647` duplicating `relation/18146537`), non-public hotel/passage/spa entries (`Çırağan Sarayı` `way/498861861` Kempinski hotel, `Çırağan Sarayı Geçidi` `way/895150392` `access=private`, and `Haseki Hürrem Hamamı` `way/151790453` reservation-only luxury spa with no sightseeing entry, `#195`), internal palace sub-parts visited on the parent ticket, Archaeology Museums sub-units on the same 15 EUR / MüzeKart ticket (`Çinili Köşk` `way/103339339` and `Eski Şark Eserleri Müzesi` `way/103339340`, listed as units of `İstanbul Arkeoloji Müzeleri` `way/335374188` on `https://muze.gov.tr/muze-detay?SectionId=IAR01&DistId=IAR`; some sections/galleries are under temporary partial closure during ongoing restoration and display arrangements, with official sources `muze.gov.tr` `IAR01` and `turkishmuseums.com/museum/detail/2066-istanbul-archaeological-museums/2066/4` disagreeing on the exact closure list; `way/335374188` is set to `visit_minutes = 120` as an estimated highlights visit rather than a guaranteed duration covering all collections, `Q-54`, `#167`), palace gates that are not visits of their own (`Q-54`, `#44`), and restoration-closed `Dolmabahçe Saat Müzesi` (`node/12248507560`, `"Restorasyon çalışmaları nedeniyle ziyarete kapalıdır"` on `millisaraylar.gov.tr/Lokasyon/16`, `#176`) are audited, sanitized, or deactivated (`#33`, `#44`, `#55`, `#154`, `#167`, `#176`).
3. **Text & URL Normalization**: Caps `name`/`name_en` and `address` at `<= 200` characters, `description` at `<= 1000` characters, converts empty strings to `null`, enforces `http(s)://` on URLs, and strips internal `raw_tags` to minimize file size and avoid personal contact data (`DatabaseSchema.md` §2 & §3.1).
4. **Popularity Scoring**: Computes normalized `popularity_score` (`0.0..1.0`) from log-scaled `wikidata_sitelinks` and `osm_tag_completeness`.
5. **Opening Hours Expansion**: Parses OSM syntax (including multi-rule, day-override, `off`, `PH` public-holiday qualifiers, and past-midnight intervals) into non-overlapping weekday/minute rows (`place_opening_hours`, `ex_place_opening_hours_overlap`) with fallback to category defaults (`hours_status` in `verified`, `osm`, `default`, `unknown`). Interior venues inside Kapalıçarşı (`Sandal Bedesten` `way/303803642`, `Rubi Hanı` / `Rabia Hanı` `way/386900455`, `Sepetçi Han` `way/303803638`, and `Kapalıçarşı Çakır Ağa Camii` `way/1364844517`) inherit Kapalıçarşı's OSM `Mo-Sa 09:00-19:00` schedule (`hours_status = "osm"`) so they are not suggested on Sundays.
6. **Pre-Freeze Viewpoint, Name & Closed-Venue Cleanup**: Deactivates 27 noisy/spam/duplicate OSM viewpoint pins (`Nice wiew`, `Plaj`/`Beach`, `McPro Productions`, `Dolphins`, `Petek`, `Best view point`, `Terrace`, duplicate `Camlica Hill`/`Yeniköy Seyir Terası`, generic unlabeled pins) and `Türk Vakıf Hat Sanatları Müzesi` (`way/110234148`, OSM `opening_hours="closed"`); links `node/4540946906` (`Eyüp Tepesi`) to `Pierre Loti Tepesi` / `Pierre Loti Hill` (`Q6581129`); clarifies viewpoint display names for `Istanbul Sapphire Seyir Terası` (`node/2246566959`) and `Sarayburnu Manzarası` (`node/5108828689`, `name_en="Sarayburnu Viewpoint"`); adds `viewpoint` as an extra category on iconic Istanbul viewpoints (`Galata Kulesi`, `Kız Kulesi`, `Büyük Çamlıca`, `Çamlıca Televizyon Kulesi`, `Rumeli Hisarı`, `Yoros`, `Ulus Parkı`, `Mihrabat Korusu`, `Aydos Kalesi`); and strips the raw OSM semicolon duplicate from `way/175523076` (`Milli Saraylar Resim Müzesi` / `National Palaces Painting Museum`).
7. **Kadıköy Landmarks & Çatalca Audit (`#193`)**: Adds 4 OSM-verified Kadıköy landmarks missing from the raw Overpass tourism query (`Moda Sahili` `way/66320564` `Q2700998`, `Kadıköy Çarşısı` `way/236502542`, `Bağdat Caddesi` `way/549560880` `Q2873544`, and `Haydarpaşa Garı` `way/473151877` `Q800973`; `Yoros Kalesi` `way/403116670` is already active). Because none of the four OSM objects carry `opening_hours` or `fee` tags, all four keep `opening_hours_raw = None` and `fee_raw = None` and are added to `_GATELESS_MONUMENT_OVERRIDES` (giving `fee_status = "default"` assumed free, `Moda Sahili` park default hours `09:00-22:00`, and `Kadıköy Çarşısı` / `Bağdat Caddesi` `hours_status = "unknown"`). `Haydarpaşa Garı` is kept `is_active = false` while restoration continues (ministerial target 2027, Gazete Oksijen, 23 Sep 2026) so routes do not send travelers to a closed building. Also deactivates 34 noisy/duplicate Çatalca entries (all 30 WWII Çakmak Line `"Korugan"` concrete pillboxes, duplicate aqueducts `node/10139098103` and `way/1108097141`, and rural village monuments `node/7107675458` and `node/6502392074`) while keeping canonical Çatalca heritage sites (`Ballıgerme Su kemeri`, `Kurşunlugerme Su Kemeri`, `İnceğiz Mağaraları`, `Mübadele Müzesi`) active.
8. **Verified Official Hours/Fees & Museum Visitor Fees (`data/manual/verified_places.json`, WBS-1.3)**: Overlays live-checked official opening hours, optional `last_entry_minute` (set only where explicitly stated on the linked page, `Q-14b`; on DÖSİMM `muze.gov.tr` pages this is taken consistently from "Box Office Closing Time"), `hours_source_url`, `hours_checked_at`, and published entry fees (`EUR` or `TRY` per `Q-15`; Topkapı Sarayı uses the published combined Palace + Harem + Aya İrini ticket as no palace-only ticket is offered; Ayasofya `way/109862851` uses the published 25 EUR foreign upper-gallery fee and 0 TRY citizen worship entry from the 12 Jan 2024 TÜRSAB/VGM notice; Basilica Cistern `way/1184924695` uses the official KTB `yerebatansarnici.gov.tr` 09:00-18:00 hours and verified 2,250 TRY full-price e-ticket for both foreign and citizen visitors (no discounted ticket is published; citizens may enter with MüzeKart or pay 2,250 TRY, so `CR-07` `#231`/`#176` compares MüzeKart normally instead of using a synthetic citizen fee); `Kız Kulesi` (`relation/4429796`) stores DÖSİMM's 27 EUR foreign admission and TR `muze.gov.tr` `KZK02`'s 110 TRY citizen boat transfer (`"Taşıma Ücreti 110 TL"`), with mandatory citizen MüzeKart admission and the boat transfer extra modeled in `admission_catalog.py` (`status="verified"` for citizens; `status="unverified"` for foreigners since EN `KZK02` displays 35 EUR with no separate boat price); `#176` (`2026-12-22`) also live-verified fees for `Yıldız Seramik Fabrikası` / `Yıldız Çini ve Porselen Fabrikası` (`node/3254396169`: 300 TRY foreign / 100 TRY citizen on `millisaraylar.gov.tr/Lokasyon/18`, hours kept `default` as `Kapalı Günler` is blank), `İstanbul Havalimanı Müzesi` (`node/8071687535`: 13 EUR both on DÖSİMM), `Tombs Museum` / `İstanbul Türbeler Müzesi` (`node/8205092817`: 0 TRY free both on DÖSİMM), and `Ayasofya Tarih ve Deneyim Müzesi` (`node/11867279469`: 25 EUR foreign on DÖSİMM EK-1 PDF / 12.50 EUR citizen on `muze.gov.tr` `YSM01`, where MüzeKart is not valid and Turkish citizens over 8 pay 50% of 25 EUR); `İstanbul Arkeoloji Müzeleri` `way/335374188` records the current winter daytime schedule `09:00-18:30` with `17:30` box-office cutoff; `PRODUCTION_CATALOG` marks citizen entry as `mandatory` MüzeKart (`CR-07`, `Q-96`, `#176`) while keeping the `FR-05` synthetic `100 TRY` citizen fallback when `ADMISSION_PRICING_ENABLED=false` (noting that `turkishmuseums.com/.../2066/4` shows a `200 TRY` citizen ticket while `dosim.ktb.gov.tr/TR-218202/muze-ve-oren-yeri-ucretleri.html` lists MüzeKart eligibility); deactivating the two Archaeology sub-units lowered the Top-100 cutoff to `0.5484`, so newly-entered museums `İstanbul Oyuncak Müzesi` `way/573564519`, `Atatürk Museum, Şişli` `way/698165879` (verified free `0 TRY` via İBB), and `İstanbul Havacılık Müzesi` `way/1508373585` (verified hours via MEB EBA, unpublished fees synthetic per `FR-03`/`CR-02`) were live-verified on `2026-12-16`; under `CR-14` (`#195`, `2026-12-17`), 8 previously unknown-fee venues were verified: `Kariye Camii` `relation/7614527` (`20 EUR` foreign / `0 TRY` citizen via Diyanet Haber VGM notice, OSM hours kept), `Anadolu Hisarı` `relation/13234926` (`570 TRY` foreign / `160 TRY` citizen and `Tu-Su 10:00-18:00` with `17:30` last entry via İBB 2026 Ücret Tarifesi), `İstanbul Akvaryum` `way/315607041` (`1,500 TRY` foreign `/buyticket` / `1,000 TRY` citizen `/biletal`, preserving verified hours), `Aydos (Aetos) Kalesi` `way/412141123` (`0 TRY` free castle/exhibition hall and `Tu-Fr 09:00-17:00; Sa-Su 09:00-19:00` via Sultanbeyli Belediyesi), `Zeyrek Çinili Hamam` `way/520568808` (`250 TRY` museum + cistern and `Tu-Su 10:00-18:00` with `17:30` last entry via official `/en/visit/`), `Perili Köşk` / Borusan Contemporary `way/884165212` (`350 TRY` and `Sa-Su 10:00-19:00` with `18:00` last entry via official `/en/visit`), `Yedikule Zindanları` `way/1035943038` (`400 TRY` foreign / `50 TRY` citizen via `seyahatdergisi.com`), and `Atatürk Kültür Merkezi` `way/1033333873` (`0 TRY` daytime foyer/gallery/library visit via `akmistanbul.gov.tr`; concerts/opera ticketed separately)) for Istanbul landmarks and museums whose pages publish them (`FR-03`). Under `CR-14` (`#195`, `FR-03`, `FR-04`), open-air monuments without a gate or ticket office (92 active places: 44 matched via 5 pure OSM `historic` tags `aqueduct`, `city_gate`, `fountain`, `column`, `square` plus 48 audited explicit overrides across `attraction`, `historic=monument`, `archaeological_site`, and `ruins`) are stored with `fee_status = 'default'` and `fees = []` (resolving to `0.00 TRY` with `FEE_ASSUMED_FREE`) without changing `categories.default_fee_try` (`NULL` for `historic` and `attraction`) so gated sites stay `unknown`. Across the 270 previously unknown-fee active places, `CR-14` leaves `8` `verified`, `132` `default` (44 pure OSM `historic` tags + 87 audited open-air/free-public overrides + `Çiçek Pasajı` `node/5602054323`), `23` deactivated (`Haseki Hürrem Hamamı` spa-only + 22 spam/closed/relocated/private/duplicate non-tourist entries), and `107` `still unknown` (reducing Top-100 unknown-fee places from `18` to `0`). Venues without published official visiting hours (e.g. mosques with prayer-time closures per `BR-03`, open-air street monuments, or sites under construction) keep `hours_status` as `osm` or `default` so `FR-42` emits the appropriate warning, and unpublished fees remain `default`, `unknown`, or `synthetic`. Every active place whose main or extra category is `museum` carries both `foreign` and `citizen` visitor fees (`FR-05`, Customer Meeting 1 R3); unpublished per-visit museum fees (including DÖSİMM/KTB venues that publish only MüzeKart access for citizens) use synthetic fallback tiers (`300 TRY` foreign / `120 TRY` citizen for palace/pavilion-type museums whose name contains `saray`, `kasr`, `köşk`, `harem`, or `selamlık`; `250 TRY` foreign / `100 TRY` citizen for other museums) marked `is_synthetic = true`, without a source URL or check date, and with `fee_status = 'synthetic'`.
9. **Idempotent Upsert & Deactivation (`load_places.py`)**: Upserts places via `INSERT ... ON CONFLICT (osm_type, osm_id) DO UPDATE`, parses ISO dates for `hours_checked_at`, `valid_from`/`valid_to`, and `checked_at`, replaces child tables inside one transaction, deactivates (`is_active = false`) places missing from a complete collection run, excludes incomplete/cached/rejected categories read from `data/raw/coverage_report.json` (`FR-06`), and skips deactivation altogether (reporting it in the load summary) when no coverage report is present.

### Running Cleaning and Loading

```bash
# Clean raw places and export to data/processed/cleaned_places.json
uv run python -m data.scripts.clean_places

# Load cleaned places into PostgreSQL/PostGIS (skips deactivation if data/raw/coverage_report.json is absent)
uv run python -m data.scripts.load_places
```

### Running Unit Tests

```bash
uv run pytest tests/unit/data/ --cov=data/scripts
```

## WBS-1.4: Google Places Verification (`data/scripts/check_google_places.py`)

Runs a **non-persistent** live check (`FR-07`, `NFR-30`, `UC-10`) against Google Places API (New) to flag places whose opening hours differ from `data/processed/cleaned_places.json` or that Google reports as closed. Nothing from Google Places is written to the database or repository; flagged places are manually re-verified on their official websites.

```bash
# Check the top 100 active places (requires GOOGLE_PLACES_API_KEY in env)
uv run python -m data.scripts.check_google_places --limit 100

# Check specific OSM keys
uv run python -m data.scripts.check_google_places --osm-key way/335415778 --osm-key way/23236783
```

### Data Licensing & Constraints

- **OpenStreetMap**: Requires displaying `© OpenStreetMap contributors` (ODbL) in the UI and map view.
- **Wikidata**: Structured entity data (Q-IDs, sitelink counts, descriptions) is licensed under CC0.
- **Google Places API**: Used only for live lookup verification, never stored permanently in the repository or database (Project Plan §1.1).
