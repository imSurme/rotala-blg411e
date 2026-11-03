# Rotala Data Pipeline (`T-01` / `D-01`)

Scripts and data artifacts that collect, clean, enrich, and load Istanbul places into PostgreSQL/PostGIS.

## Directory Layout

| Path | Tracked in Git | Purpose |
|---|---|---|
| `data/scripts/` | Yes | Collection (`WBS-1.1`), cleaning/loading (`WBS-1.2`), and verification scripts (`WBS-1.3`) |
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
uv run python -m data.scripts.collect_places --output-dir data/raw --date 2026-11-01 --batch-size 50
```

### Running Unit Tests

```bash
uv run pytest tests/unit/data/test_collect_places.py --cov=data/scripts
```

### Data Licensing & Constraints

- **OpenStreetMap**: Requires displaying `© OpenStreetMap contributors` (ODbL) in the UI and map view.
- **Wikidata**: Structured entity data (Q-IDs, sitelink counts, descriptions) is licensed under CC0.
- **Google Places API**: Used only for live lookup verification, never stored permanently in the repository or database (Project Plan §1.1).
