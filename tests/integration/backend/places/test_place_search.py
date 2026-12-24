"""Integration tests for the place search by name on PostGIS (FR-52, FR-65, WBS-7.1, #56)."""

from functools import partial

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.unit.backend.edit_cases import accepted, add, changes, with_places
from tests.unit.backend.test_llm_edit_parser import FALLBACK, MAIN, Recorder, ScriptedCompletion

from app.candidates import resolve_district
from app.llm.client import LLMClient
from app.llm.edit_parser import EditRequest, PlaceAddition, PlaceLookup, parse_edit
from app.places import find_places_by_category, find_places_by_name, search_places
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


@pytest.mark.parametrize(
    ("stored", "typed"),
    [
        ("St. Antoine Kilisesi", "St Antoine"),
        ("Galata Kulesi", "Galata-Kulesi"),
        ("Rüstem Paşa Camii", "rustem pasa, camii"),
    ],
)
def test_a_name_search_ignores_punctuation(db_session: Session, stored: str, typed: str) -> None:
    """Q-71 (b), PO 5 Dec: punctuation in the stored name or the typed text does not matter."""
    place_id = add_place(db_session, stored)

    assert [m.id for m in find_places_by_name(db_session, typed, limit=3)] == [place_id]


def test_a_place_written_as_one_word_is_found_and_added(db_session: Session) -> None:
    """Q-99: the place data has "Kapalı Çarşı", and most people write "Kapalıçarşı". The search
    lists it first, and a text edit adds it without a question."""
    add_place(db_session, "Kapalıçarşı Çakır Ağa Camii", popularity=0.9)
    bazaar = add_place(db_session, "Kapalı Çarşı", name_en="Grand Bazaar", popularity=0.1)
    client = LLMClient(
        (MAIN, FALLBACK), Recorder(), completion=ScriptedCompletion(changes(add("Kapalıçarşı")))
    )

    result = parse_edit(
        EditRequest(text="Kapalıçarşı'yı ekle"),
        with_places(),  # no route places, so no fake ID can be the new place's ID
        client=client,
        find_places=partial(find_places_by_name, db_session),
    )

    assert find_places_by_name(db_session, "kapalicarsi", limit=5)[0].id == bazaar
    assert result == accepted(add_places=[PlaceAddition(place_id=bazaar)])


def test_the_parsers_lookup_ignores_punctuation_too(db_session: Session) -> None:
    """Q-71 (b): the search and the text-edit parser use the same rule (one `fold`)."""
    church = add_place(db_session, "St. Antoine Kilisesi", name_en="St. Anthony of Padua Church")
    lookup: PlaceLookup = partial(find_places_by_name, db_session)

    assert [m.id for m in lookup("st anthony of padua church", limit=3)] == [church]


def test_the_parser_adds_a_place_typed_without_its_punctuation(db_session: Session) -> None:
    """Q-71 (b) end to end: `parse_edit` with the real search, as the edit endpoint binds it."""
    church = add_place(db_session, "St. Antoine Kilisesi")
    completion = ScriptedCompletion(changes(add("St Antoine Kilisesi")))
    client = LLMClient((MAIN, FALLBACK), Recorder(), completion=completion)

    result = parse_edit(
        EditRequest(text="Add St Antoine Kilisesi"),
        with_places(),  # no route places, so no fake ID can be the new place's ID
        client=client,
        find_places=partial(find_places_by_name, db_session),
    )

    assert result == accepted(add_places=[PlaceAddition(place_id=church)])


def test_punctuation_alone_finds_nothing(db_session: Session) -> None:
    add_place(db_session, "St. Antoine Kilisesi")

    assert find_places_by_name(db_session, " .-, ", limit=3) == []


def test_excluded_places_are_left_out_before_the_limit(db_session: Session) -> None:
    """WBS-7.1 (#73): the places of a route never take a result's place."""
    first = add_place(db_session, "Kariye Müzesi", popularity=0.9)
    second = add_place(db_session, "Kariye Camii", popularity=0.5)

    found = find_places_by_name(db_session, "kariye", limit=1, exclude_ids={first})

    assert [place.id for place in found] == [second]
    assert [p.id for p in find_places_by_name(db_session, "kariye", limit=1)] == [first]


def test_a_category_search_finds_active_places_of_the_main_category(db_session: Session) -> None:
    """WBS-7.1 (#73): most popular first, then by id; also with nothing to exclude."""
    low = add_place(db_session, "Müze Bir", category="museum", popularity=0.2)
    high = add_place(db_session, "Müze İki", category="museum", popularity=0.8)
    tie = add_place(db_session, "Müze Üç", category="museum", popularity=0.2)
    add_place(db_session, "Müze Dört", category="museum", popularity=0.9, active=False)
    add_place(db_session, "Saray", category="palace", popularity=1.0)

    everything = find_places_by_category(db_session, "museum", limit=10)
    without_high = find_places_by_category(db_session, "museum", limit=1, exclude_ids=[high])

    assert [place.id for place in everything] == [high, low, tie]
    assert [place.id for place in without_high] == [low]


def test_the_edit_parsers_lookup_stays_a_search_by_name(db_session: Session) -> None:
    """CR-24 is for the search of the interface: "add Beyoğlu" in a sentence names no place."""
    add_place(db_session, "Pera Müzesi", lon=28.9752, lat=41.0318)

    assert find_places_by_name(db_session, "Beyoğlu", limit=5) == []
    assert [m.name for m in search_places(db_session, "Beyoğlu", limit=5)] == ["Pera Müzesi"]
