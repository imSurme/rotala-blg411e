"""Google's Encoded Polyline Algorithm Format, decoded for the map (FR-69, R17 #177).

A small local decoder, so no dependency is added. Points are rounded to 5 decimals (the format's
precision, about 1 m), and a point equal to the one before it is dropped. The string comes from
outside, so it is checked: at most `MAX_CHARS` characters, only the format's characters, and every
point on the earth; otherwise ValueError.
"""

PRECISION = 5
MAX_CHARS = 50_000


def _values(encoded: str) -> list[int]:
    """The signed integers of the string; an unfinished last value is left out."""
    if len(encoded) > MAX_CHARS:
        raise ValueError("polyline too long")
    values: list[int] = []
    result = shift = 0
    for char in encoded:
        chunk = ord(char) - 63
        if not 0 <= chunk < 64:
            raise ValueError("not a polyline character")
        result |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:
            values.append(~(result >> 1) if result & 1 else result >> 1)
            result = shift = 0
    return values


def decode_polyline(encoded: str, *, keep_repeated: bool = False) -> list[tuple[float, float]]:
    """The [lat, lon] points of an encoded polyline; a cut string gives the points read so far.

    `keep_repeated` keeps a point equal to the one before it, for a source that names points by
    their index (OpenRouteService's `way_points`, CR-20).

    Raises ValueError for a string that is too long, has another character, or leaves the earth.
    """
    values = _values(encoded)
    points: list[tuple[float, float]] = []
    lat = lon = 0
    for index in range(0, len(values) - 1, 2):
        lat += values[index]
        lon += values[index + 1]
        point = (round(lat / 10**PRECISION, PRECISION), round(lon / 10**PRECISION, PRECISION))
        if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
            raise ValueError("a point outside the earth")
        if keep_repeated or not points or points[-1] != point:
            points.append(point)
    return points
