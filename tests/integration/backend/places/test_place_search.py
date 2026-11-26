"""Integration tests for the place search by name on PostGIS (FR-52, FR-65, WBS-7.1, #56)."""

from functools import partial

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.candidates import resolve_district
from app.llm.edit_parser import PlaceLookup
from app.places import find_places_by_name
from app.schemas.place import PlaceMatch

pytestmark = pytest.mark.integration

_osm_ids = iter(range(900_001, 999_999))


def add_place(
    session: Session,
    name: str,
    *,
    name_en: str | None = None,
    category: str = "museum",
    lon: float = 28.9802,
    lat: float = 41.0086,
    address: str | None = None,
    popularity: float = 0.5,
    active: bool = True,
) -> int:
    place_id = session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, name_en, category_code, location,"
            " address, popularity_score, is_active)"
            " VALUES ('node', :osm_id, :name, :name_en, :category,"
            " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,"
            " :address, :popularity, :active) RETURNING id"
        ),
        {
            "osm_id": next(_osm_ids),
            "name": name,
            "name_en": name_en,
            "category": category,
            "lon": lon,
            "lat": lat,
            "address": address,
            "popularity": popularity,
            "active": active,
        },
    )
    assert place_id is not None
    return place_id


def test_a_match_has_the_agreed_fields(db_session: Session) -> None:
    """The `@SC-03` search: "suleymaniye" finds the mosque, with its district (FR-52)."""
    place_id = add_place(
        db_session,
        "Süleymaniye Camii",
        name_en="Süleymaniye Mosque",
        category="place_of_worship",
        lon=28.9640,
        lat=41.0162,
        address="Prof. Sıddık Sami Onar Caddesi 1, Süleymaniye, Fatih, İstanbul",
    )

    assert find_places_by_name(db_session, "suleymaniye", limit=5) == [
        PlaceMatch(
            id=place_id,
            name="Süleymaniye Camii",
            name_en="Süleymaniye Mosque",
            district="Fatih",
            category_code="place_of_worship",
        )
    ]


def test_a_deactivated_place_is_not_found(db_session: Session) -> None:
    """FR-65: a place an administrator or a data load deactivated is not a search result."""
    add_place(db_session, "Museum B", active=False)
    annex = add_place(db_session, "Museum B Annex")

    assert [m.id for m in find_places_by_name(db_session, "museum b", limit=5)] == [annex]


def test_the_district_comes_from_the_address_before_the_coordinates(db_session: Session) -> None:
    """A real place whose address (Çekmeköy) and coordinates (Sancaktepe) disagree."""
    add_place(
        db_session,
        "Zamba Oyuncak Müzesi",
        lon=29.2684019,
        lat=41.0459991,
        address="Saray Caddesi 319A, Nişantepe Mahallesi, Çekmeköy",
    )

    [match] = find_places_by_name(db_session, "zamba", limit=5)

    assert match.district == "Çekmeköy"
    assert resolve_district(None, 41.0459991, 29.2684019) != "Çekmeköy"


def test_the_district_comes_from_the_coordinates_without_an_address(db_session: Session) -> None:
    """The same rule as for candidates (WBS-4.2), so a clarification names the same district."""
    add_place(db_session, "Kız Kulesi", lon=29.0041, lat=41.0211)

    [match] = find_places_by_name(db_session, "kiz kulesi", limit=5)

    assert match.district == resolve_district(None, 41.0211, 29.0041)


def test_exact_matches_by_popularity_then_partial_ones_and_the_limit(db_session: Session) -> None:
    less_popular = add_place(db_session, "Korugan", popularity=0.1)
    more_popular = add_place(db_session, "Korugan", popularity=0.8)
    partial_match = add_place(db_session, "Korugan Tabyası", popularity=0.9)
    add_place(db_session, "Galata Kulesi", popularity=1.0)

    found = find_places_by_name(db_session, "korugan", limit=5)
    assert [m.id for m in found] == [more_popular, less_popular, partial_match]

    assert [m.id for m in find_places_by_name(db_session, "korugan", limit=2)] == [
        more_popular,
        less_popular,
    ]


def test_it_serves_as_the_edit_parsers_place_lookup(db_session: Session) -> None:
    """WBS-6.2 binds the session as agreed on #56: `partial(find_places_by_name, session)`."""
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    lookup: PlaceLookup = partial(find_places_by_name, db_session)

    [match] = lookup("galata tower", limit=3)

    assert (match.id, match.name, match.name_en) == (tower, "Galata Kulesi", "Galata Tower")
    assert match.district
