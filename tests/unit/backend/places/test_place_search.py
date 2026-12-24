"""Unit tests for the place search by name (FR-52, WBS-7.1, agreed on #56).

`rank_places` decides which active places match and in which order, without a database; the
query itself is tested in tests/integration/backend/places/test_place_search.py.
"""

import pytest

from app.places.search import PlaceRow, find_places_by_name, rank_places, rank_places_of_area


def row(place_id: int, name: str, name_en: str | None = None, popularity: float = 0.5) -> PlaceRow:
    return PlaceRow(
        id=place_id,
        name=name,
        name_en=name_en,
        category_code="museum",
        address=None,
        lat=41.0086,
        lon=28.9802,
        popularity_score=popularity,
    )


def names(rows: list[PlaceRow]) -> list[str]:
    return [r.name for r in rows]


def test_a_name_typed_without_turkish_letters_is_found() -> None:
    """FR-52 and the `@SC-03` search: "suleymaniye" finds "Süleymaniye Camii"."""
    rows = [row(1, "Süleymaniye Camii"), row(2, "Galata Kulesi")]

    assert names(rank_places(rows, "suleymaniye", limit=5)) == ["Süleymaniye Camii"]


def test_exact_matches_come_before_more_popular_partial_ones() -> None:
    rows = [row(1, "Küçük Ayasofya Camii", popularity=0.9), row(2, "Ayasofya", popularity=0.1)]

    assert names(rank_places(rows, "ayasofya", limit=5)) == ["Ayasofya", "Küçük Ayasofya Camii"]


def test_the_english_name_is_searched_too() -> None:
    rows = [
        row(1, "Küçük Ayasofya Camii", "Little Hagia Sophia Mosque", popularity=0.9),
        row(2, "Ayasofya", "Hagia Sophia", popularity=0.1),
        row(3, "Topkapı Sarayı", "Topkapı Palace"),
    ]

    assert names(rank_places(rows, "Hagia Sophia", limit=5)) == [
        "Ayasofya",
        "Küçük Ayasofya Camii",
    ]


def test_case_turkish_letters_and_extra_spaces_still_give_an_exact_match() -> None:
    rows = [
        row(1, "Süleymaniye Camii Haziresi", popularity=0.9),
        row(2, "Süleymaniye Camii", popularity=0.1),
    ]

    assert names(rank_places(rows, "  SÜLEYMANİYE   camii ", limit=5)) == [
        "Süleymaniye Camii",
        "Süleymaniye Camii Haziresi",
    ]


def test_each_group_is_ordered_by_popularity_then_id() -> None:
    """Both groups use both keys: ties within the exact and within the partial matches."""
    rows = [
        row(3, "Korugan", popularity=0.2),
        row(1, "Korugan", popularity=0.2),
        row(2, "Korugan", popularity=0.7),
        row(7, "Korugan Tabyası", popularity=0.3),
        row(6, "Eski Korugan", popularity=0.3),
        row(4, "Korugan Yolu", popularity=0.9),
    ]

    assert [r.id for r in rank_places(rows, "korugan", limit=10)] == [2, 1, 3, 4, 6, 7]


def test_a_place_whose_two_names_match_is_listed_once_as_exact() -> None:
    rows = [row(1, "Galata Kulesi", "Galata Tower"), row(2, "Galata", "Galata Quarter")]

    assert [r.id for r in rank_places(rows, "galata", limit=5)] == [2, 1]


@pytest.mark.parametrize(
    "typed",
    ["Kapalıçarşı", "KAPALIÇARŞI", "kapalicarsi", "Kapalı Çarşı", "kapali  carsi", "Grandbazaar"],
)
def test_a_name_written_with_or_without_its_space_is_the_same_name(typed: str) -> None:
    """People write the Grand Bazaar as one word, the place data as two (Q-99)."""
    rows = [
        row(1, "Kapalıçarşı Çakır Ağa Camii", popularity=0.9),
        row(2, "Kapalı Çarşı", "Grand Bazaar", popularity=0.1),
    ]

    found = names(rank_places(rows, typed, limit=5))
    assert found[0] == "Kapalı Çarşı"
    # The other place with the word stays in the list.
    assert found[1:] == ([] if typed == "Grandbazaar" else ["Kapalıçarşı Çakır Ağa Camii"])


def test_the_name_as_typed_comes_before_one_that_differs_in_its_spaces() -> None:
    rows = [row(1, "Silivri Kapı", popularity=0.9), row(2, "Silivrikapı", popularity=0.1)]

    assert [r.id for r in rank_places(rows, "silivrikapi", limit=5)] == [2, 1]
    assert [r.id for r in rank_places(rows, "silivri kapi", limit=5)] == [1, 2]


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("sultan ahmet", ["Sultanahmet Camii", "Sultan Ahmet Türbesi"]),
        ("eyupsultan", ["Eyüp Sultan Camii"]),
        ("sultancamii", ["Eyüp Sultan Camii"]),  # from the second word
        ("ahmet turbesi", ["Sultan Ahmet Türbesi"]),
        ("hmetcamii", []),  # not from the middle of a word
    ],
)
def test_a_part_of_a_name_is_found_with_other_spaces_from_the_start_of_a_word(
    typed: str, found: list[str]
) -> None:
    rows = [
        row(1, "Sultanahmet Camii", popularity=0.9),
        row(2, "Eyüp Sultan Camii", popularity=0.5),
        row(3, "Sultan Ahmet Türbesi", popularity=0.1),
    ]

    assert names(rank_places(rows, typed, limit=5)) == found


def test_the_limit_applies_after_ordering() -> None:
    rows = [row(i, f"Park {i}", popularity=i / 10) for i in range(1, 8)]

    assert [r.id for r in rank_places(rows, "park", limit=3)] == [7, 6, 5]


def test_no_match_gives_an_empty_list() -> None:
    assert rank_places([row(1, "Galata Kulesi")], "dolmabahce", limit=5) == []


@pytest.mark.parametrize("text", ["", "   ", "\t\n", "---"])
def test_blank_text_finds_nothing(text: str) -> None:
    assert rank_places([row(1, "Park")], text, limit=5) == []


@pytest.mark.parametrize("limit", [0, -1])
def test_the_limit_must_be_positive(limit: int) -> None:
    with pytest.raises(ValueError, match="limit"):
        rank_places([row(1, "Park")], "park", limit=limit)
    with pytest.raises(ValueError, match="limit"):
        find_places_by_name(_UnusedSession(), "park", limit=limit)  # type: ignore[arg-type]


def test_blank_text_does_not_query_the_database() -> None:
    assert find_places_by_name(_UnusedSession(), "   ", limit=5) == []  # type: ignore[arg-type]


class _UnusedSession:
    def execute(self, *args: object, **kwargs: object) -> None:
        raise AssertionError("the search must not query the database here")


# --- By district or neighbourhood (CR-24) ------------------------------------------------------


def area_row(
    place_id: int, name: str, lat: float, lon: float, popularity: float, address: str | None = None
) -> PlaceRow:
    return PlaceRow(
        id=place_id,
        name=name,
        name_en=None,
        category_code="museum",
        address=address,
        lat=lat,
        lon=lon,
        popularity_score=popularity,
    )


CITY = [
    area_row(1, "Ayasofya", 41.0086, 28.9802, 0.95),
    area_row(2, "Galata Kulesi", 41.0256, 28.9744, 0.9),
    area_row(3, "Pera Müzesi", 41.0318, 28.9752, 0.6),
    area_row(4, "SALT Galata", 41.0243, 28.9734, 0.2, "Bankalar Caddesi 11, Karaköy, Beyoğlu"),
    area_row(5, "Müze Gazhane", 40.9950, 29.0390, 0.4),
    area_row(6, "Kadıköy Balıkçılar Çarşısı", 40.9903, 29.0253, 0.1),
]


@pytest.mark.parametrize("typed", ["Beyoğlu", "beyoglu", " BEYOĞLU "])
def test_a_district_gives_its_places_most_popular_first(typed: str) -> None:
    assert names(rank_places_of_area(CITY, typed)) == [
        "Galata Kulesi",
        "Pera Müzesi",
        "SALT Galata",
    ]


@pytest.mark.parametrize("typed", ["Karaköy", "karakoy", "Kara köy"])
def test_a_neighbourhood_gives_the_places_with_it_in_the_address_first(typed: str) -> None:
    """Few addresses name the neighbourhood, so the other places of its district follow."""
    assert names(rank_places_of_area(CITY, typed)) == [
        "SALT Galata",
        "Galata Kulesi",
        "Pera Müzesi",
    ]


def test_an_address_in_another_district_is_not_the_neighbourhood() -> None:
    """Büyükdere is in Sarıyer; Büyükdere Caddesi runs through Şişli."""
    rows = [
        area_row(1, "Cevahir", 41.0630, 28.9930, 0.9, "Büyükdere Caddesi 22, Şişli"),
        area_row(2, "Sadberk Hanım Müzesi", 41.1640, 29.0480, 0.5, "Büyükdere, Sarıyer"),
    ]

    assert names(rank_places_of_area(rows, "Büyükdere")) == ["Sadberk Hanım Müzesi"]


@pytest.mark.parametrize("typed", ["Eyüp", "Eyüpsultan"])
def test_eyup_is_the_district_eyupsultan(typed: str) -> None:
    rows = [
        area_row(1, "Defterdar Camii", 41.0450, 28.9370, 0.2, "Defterdar, Eyüpsultan"),
        area_row(2, "Pierre Loti Tepesi", 41.0540, 28.9340, 0.9),
    ]

    assert names(rank_places_of_area(rows, typed)) == ["Pierre Loti Tepesi", "Defterdar Camii"]


@pytest.mark.parametrize(
    "typed", ["", "...", "Galata Kulesi", "Beyoğlu müzeleri", "Bey", "Ankara", "suleymaniye"]
)
def test_other_text_is_no_area(typed: str) -> None:
    """Only the whole name of an area counts. Süleymaniye and Dolmabahçe are neighbourhoods too,
    but who types them means the mosque and the palace (the `@SC-03` search)."""
    assert rank_places_of_area(CITY, typed) == []
