"""WBS-2.1 (#7): the ORM models describe DatabaseSchema.md v1.0 (no database needed)."""

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import ExcludeConstraint

import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.db.base import Base
from app.models import Route

TABLES = {
    "categories",
    "places",
    "place_extra_categories",
    "place_opening_hours",
    "place_fees",
    "place_reviews",
    "place_favorites",
    "users",
    "routes",
    "route_interests",
    "route_stops",
    "visited_places",
    "explanation_translations",
    "travel_times",
    "llm_calls",
}


def test_metadata_has_all_tables() -> None:
    assert set(Base.metadata.tables) == TABLES


def test_every_check_constraint_is_named() -> None:
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if isinstance(constraint, CheckConstraint):
                assert constraint.name, f"unnamed CHECK on {table.name}"


def test_route_stop_keys_are_checked_at_commit() -> None:
    table = Base.metadata.tables["route_stops"]
    keys = {c.name: c for c in table.constraints if isinstance(c, UniqueConstraint)}
    for name in ("uq_route_stops_order", "uq_route_stops_place"):
        assert keys[name].deferrable
        assert keys[name].initially == "DEFERRED"


def test_place_key_stays_immediate_for_the_loader_upsert() -> None:
    table = Base.metadata.tables["places"]
    keys = {c.name: c for c in table.constraints if isinstance(c, UniqueConstraint)}
    assert not keys["uq_places_osm"].deferrable


def test_opening_hours_have_the_overlap_rule() -> None:
    table = Base.metadata.tables["place_opening_hours"]
    names = {c.name for c in table.constraints if isinstance(c, ExcludeConstraint)}
    assert names == {"ex_place_opening_hours_overlap"}


def test_routes_use_optimistic_locking() -> None:
    assert Route.__mapper__.version_id_col is Route.__table__.c.version
