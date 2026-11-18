"""Database loader for cleaned Istanbul places.

Implements T-01 (WBS-1.2, D-01, FR-01, FR-02, FR-04, FR-06) and DatabaseSchema.md §3.1
loader rules:
1. Alembic owns the tables (never drop or truncate).
2. Upsert places with ON CONFLICT (osm_type, osm_id) DO UPDATE; deactivate places
   that disappear from the source (`is_active = false`, never delete). A place an
   administrator deactivated (`deactivated_by_admin_at` set) stays inactive, and the
   loader never writes that mark (FR-65, Q-34).
3. Replace hours, fees, and extra categories together in one transaction.
4. Write PostGIS coordinates longitude first: POINT(lon lat); normalize URLs and empty text.
5. Respect uq_places_wikidata_active, foreign keys, and check constraints.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Collection
from decimal import Decimal
from pathlib import Path
from typing import Any

from geoalchemy2 import WKTElement
from sqlalchemy import and_, delete, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

# Allow running `uv run python -m data.scripts.load_places` without PYTHONPATH=backend
_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.db.session import get_sessionmaker  # noqa: E402
from app.models.place import (  # noqa: E402
    Category,
    Place,
    PlaceExtraCategory,
    PlaceFee,
    PlaceOpeningHours,
)
from data.scripts.clean_places import (  # noqa: E402
    normalize_address,
    normalize_text,
    normalize_url,
)
from data.scripts.collect_places import ISTANBUL_BBOX  # noqa: E402

logger = logging.getLogger(__name__)


def load_places_to_db(
    places_data: list[dict[str, Any]],
    session: Session,
    *,
    deactivate_missing: bool = True,
    incomplete_categories: Collection[str] = (),
) -> dict[str, int]:
    """Upsert places and replace hours/fees/extra categories inside a transaction.

    Implements T-01 (WBS-1.2, D-01, FR-01, FR-04, FR-06) and DatabaseSchema.md §3.1 Rules 1-5.
    A place an administrator deactivated stays inactive; `places_kept_inactive_by_admin` counts
    those the data lists as active (FR-65, Q-34, issue #23 PR C).
    """
    stats = {
        "places_upserted": 0,
        "places_deactivated": 0,
        "places_kept_inactive_by_admin": 0,
        "extra_categories_inserted": 0,
        "opening_hours_inserted": 0,
        "fees_inserted": 0,
    }

    # Verify categories exist in database
    existing_categories = set(session.scalars(select(Category.code)).all())

    # Process inactive duplicates before active canonical places so partial unique index
    # `uq_places_wikidata_active` (WHERE is_active) never conflicts during QID swaps.
    sorted_places = sorted(places_data, key=lambda item: bool(item.get("is_active", True)))
    seen_osm_keys: set[tuple[str, int]] = set()
    active_in_data: set[tuple[str, int]] = set()
    skipped_categories: set[str] = {str(c) for c in incomplete_categories if c}

    for p in sorted_places:
        cat_code = p.get("category_code")
        if cat_code not in existing_categories:
            logger.warning(
                "Skipping place %s/%s with unknown category %s",
                p.get("osm_type"),
                p.get("osm_id"),
                cat_code,
            )
            skipped_categories.add(str(cat_code))
            continue

        osm_type = str(p["osm_type"])
        osm_id = int(p["osm_id"])
        wikidata_id = normalize_text(p.get("wikidata_id"))
        is_active = bool(p.get("is_active", True))

        name = normalize_text(p.get("name"), max_length=200)
        if not name:
            logger.warning("Skipping place %s/%s with empty name", osm_type, osm_id)
            skipped_categories.add(str(cat_code))
            continue

        lon = float(p["lon"])
        lat = float(p["lat"])
        if not ISTANBUL_BBOX.contains(lat, lon):
            logger.warning(
                "Skipping place %s/%s outside Istanbul box (%s, %s)",
                osm_type,
                osm_id,
                lon,
                lat,
            )
            skipped_categories.add(str(cat_code))
            continue

        seen_osm_keys.add((osm_type, osm_id))
        if is_active:
            active_in_data.add((osm_type, osm_id))

        # Ensure no other active place currently holds the same wikidata_id before upserting
        if is_active and wikidata_id:
            session.execute(
                update(Place)
                .where(
                    Place.wikidata_id == wikidata_id,
                    Place.is_active.is_(True),
                    tuple_(Place.osm_type, Place.osm_id) != (osm_type, osm_id),
                )
                .values(is_active=False)
            )

        location_wkt = WKTElement(f"POINT({lon} {lat})", srid=4326)
        name_en = normalize_text(p.get("name_en"), max_length=200)
        description = normalize_text(p.get("description"), max_length=1000)
        address = normalize_address(p.get("address"), max_length=200)
        website = normalize_url(p.get("website"))
        opening_hours_raw = normalize_text(p.get("opening_hours_raw"))
        hours_source_url = normalize_url(p.get("hours_source_url"))
        popularity_score = min(max(float(p.get("popularity_score", 0.0)), 0.0), 1.0)

        row_values = {
            "wikidata_id": wikidata_id,
            "name": name,
            "name_en": name_en,
            "description": description,
            "category_code": cat_code,
            "location": location_wkt,
            "address": address,
            "website": website,
            "wikidata_sitelinks": p.get("wikidata_sitelinks"),
            "popularity_score": popularity_score,
            "visit_minutes": p.get("visit_minutes"),
            "opening_hours_raw": opening_hours_raw,
            "hours_status": p.get("hours_status", "unknown"),
            "hours_source_url": hours_source_url,
            "hours_checked_at": p.get("hours_checked_at"),
            "fee_status": p.get("fee_status", "unknown"),
            "is_active": is_active,
        }

        insert_place = insert(Place).values(osm_type=osm_type, osm_id=osm_id, **row_values)
        stmt = insert_place.on_conflict_do_update(
            constraint="uq_places_osm",
            set_={
                **row_values,
                # An administrator's deactivation wins over the data (FR-65, Q-34).
                "is_active": and_(
                    insert_place.excluded.is_active, Place.deactivated_by_admin_at.is_(None)
                ),
            },
        ).returning(Place.id)

        place_id = session.scalar(stmt)
        stats["places_upserted"] += 1

        # Replace children tables in transaction (Loader Rule 3)
        session.execute(delete(PlaceExtraCategory).where(PlaceExtraCategory.place_id == place_id))
        session.execute(delete(PlaceOpeningHours).where(PlaceOpeningHours.place_id == place_id))
        session.execute(delete(PlaceFee).where(PlaceFee.place_id == place_id))

        # Insert deduplicated extra categories
        seen_extras: set[str] = set()
        extra_rows: list[dict[str, Any]] = []
        for ec in p.get("extra_categories") or []:
            if ec in existing_categories and ec != cat_code and ec not in seen_extras:
                seen_extras.add(ec)
                extra_rows.append({"place_id": place_id, "category_code": ec})
                stats["extra_categories_inserted"] += 1
        if extra_rows:
            session.execute(insert(PlaceExtraCategory), extra_rows)

        # Insert opening hours intervals
        hours_rows: list[dict[str, Any]] = []
        for interval in p.get("opening_hours_intervals") or []:
            hours_rows.append(
                {
                    "place_id": place_id,
                    "weekday": int(interval["weekday"]),
                    "opens_minute": int(interval["opens_minute"]),
                    "closes_minute": int(interval["closes_minute"]),
                    "last_entry_minute": interval.get("last_entry_minute"),
                    "valid_from": interval.get("valid_from"),
                    "valid_to": interval.get("valid_to"),
                }
            )
            stats["opening_hours_inserted"] += 1
        if hours_rows:
            session.execute(insert(PlaceOpeningHours), hours_rows)

        # Insert fees (DatabaseSchema.md §2: money is numeric(10,2), never float)
        seen_visitors: set[str] = set()
        fee_rows: list[dict[str, Any]] = []
        for fee in p.get("fees") or []:
            v_type = fee.get("visitor_type", "standard")
            if v_type in seen_visitors:
                continue
            seen_visitors.add(v_type)
            fee_rows.append(
                {
                    "place_id": place_id,
                    "visitor_type": v_type,
                    "amount": Decimal(str(fee["amount"])),
                    "currency": fee.get("currency", "TRY"),
                    "is_synthetic": bool(fee.get("is_synthetic", False)),
                    "source_url": normalize_url(fee.get("source_url")),
                    "checked_at": fee.get("checked_at"),
                }
            )
            stats["fees_inserted"] += 1
        if fee_rows:
            session.execute(insert(PlaceFee), fee_rows)

    # Places the data lists as active that stay inactive because an administrator deactivated
    # them (FR-65, Q-34). Already inactive, so the deactivation below never touches them.
    marked = session.execute(
        select(Place.osm_type, Place.osm_id).where(Place.deactivated_by_admin_at.is_not(None))
    ).all()
    stats["places_kept_inactive_by_admin"] = sum(
        1 for row in marked if (row.osm_type, row.osm_id) in active_in_data
    )

    # Loader Rule 2: a place that disappears from the source gets is_active = false
    # Per FR-06: categories with skipped/rejected records are excluded from deactivation
    if deactivate_missing and seen_osm_keys:
        deact_query = select(Place.id, Place.osm_type, Place.osm_id, Place.category_code).where(
            Place.is_active.is_(True)
        )
        if skipped_categories:
            logger.warning(
                "Skipping deactivation for categories %s (FR-06 protection)",
                skipped_categories,
            )
            deact_query = deact_query.where(Place.category_code.not_in(skipped_categories))
        active_in_db = session.execute(deact_query).all()
        missing_ids = [
            row.id for row in active_in_db if (row.osm_type, row.osm_id) not in seen_osm_keys
        ]
        if missing_ids:
            session.execute(update(Place).where(Place.id.in_(missing_ids)).values(is_active=False))
            stats["places_deactivated"] = len(missing_ids)

    session.commit()
    logger.info("Successfully loaded places to database: %s", stats)
    return stats


def run_load_pipeline(
    input_path: Path = Path("data/processed/cleaned_places.json"),
) -> dict[str, int]:
    """Load cleaned places from JSON into PostgreSQL/PostGIS database."""
    if not input_path.exists():
        raise FileNotFoundError(f"Cleaned places file not found: {input_path}")

    with open(input_path, encoding="utf-8") as f:
        data = json.load(f)

    with get_sessionmaker()() as session:
        return load_places_to_db(data, session)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    run_load_pipeline()
