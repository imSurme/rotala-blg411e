"""Decoding Google's encoded polylines for the transit paths on the map (FR-69, R17 #177)."""

import pytest

from app.transit.polyline import decode_polyline

# Google's documented example (Encoded Polyline Algorithm Format).
GOOGLE_EXAMPLE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_decodes_googles_documented_example() -> None:
    assert decode_polyline(GOOGLE_EXAMPLE) == [
        (38.5, -120.2),
        (40.7, -120.95),
        (43.252, -126.453),
    ]


def test_an_empty_polyline_has_no_points() -> None:
    assert decode_polyline("") == []


def test_points_have_at_most_five_decimals() -> None:
    # Precision 1e-5 in the format; floats like 41.00862000000001 must not reach the answer.
    for lat, lon in decode_polyline("{nhyFswzoD??"):
        assert round(lat, 5) == lat
        assert round(lon, 5) == lon
        assert len(repr(lat).split(".")[1]) <= 5
        assert len(repr(lon).split(".")[1]) <= 5


def test_a_repeated_point_is_kept_once() -> None:
    # "??" is a zero step: the same point again, which only makes the answer longer.
    assert decode_polyline("{nhyFswzoD??") == [(41.00862, 28.97802)]


def test_a_broken_polyline_gives_the_points_read_so_far() -> None:
    # A cut answer must never raise in the endpoint; the leg just gets a shorter path.
    points = decode_polyline("_p~iF~ps|U_ulL")
    assert points == [(38.5, -120.2)]


# --- The string comes from outside (#219 review, Celil 9) --------------------------------------


@pytest.mark.parametrize("text", ["{nhyF swzoD", "{nhyF\x00swzoD", "{nhyF\u00e9swzoD"])
def test_a_character_outside_the_format_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="character"):
        decode_polyline(text)


def test_a_point_outside_the_earth_is_refused() -> None:
    # "_ibE" is +1 degree; 91 of them in latitude leave the earth.
    with pytest.raises(ValueError, match="earth"):
        decode_polyline("_ibE?" * 91)


def test_a_very_long_string_is_refused_before_it_is_read() -> None:
    with pytest.raises(ValueError, match="too long"):
        decode_polyline("?" * 50_001)


def test_repeated_points_are_kept_when_asked_so_indexes_still_fit() -> None:
    # OpenRouteService names a leg's ends by their index in the shape (CR-20).
    assert decode_polyline("_p~iF~ps|U??_ulLnnqC", keep_repeated=True) == [
        (38.5, -120.2),
        (38.5, -120.2),
        (40.7, -120.95),
    ]
    assert len(decode_polyline("_p~iF~ps|U??_ulLnnqC")) == 2
