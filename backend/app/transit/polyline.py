"""Google's Encoded Polyline Algorithm Format, decoded for the map (FR-69, R17 #177).

A small local decoder, so no dependency is added. Points are rounded to 5 decimals (the format's
precision, about 1 m), and a point equal to the one before it is dropped.
"""

PRECISION = 5


def _values(encoded: str) -> list[int]:
    """The signed integers of the string; an unfinished last value is left out."""
    values: list[int] = []
    result = shift = 0
    for char in encoded:
        chunk = ord(char) - 63
        result |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:
            values.append(~(result >> 1) if result & 1 else result >> 1)
            result = shift = 0
    return values


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """The [lat, lon] points of an encoded polyline; a cut string gives the points read so far."""
    values = _values(encoded)
    points: list[tuple[float, float]] = []
    lat = lon = 0
    for index in range(0, len(values) - 1, 2):
        lat += values[index]
        lon += values[index + 1]
        point = (round(lat / 10**PRECISION, PRECISION), round(lon / 10**PRECISION, PRECISION))
        if not points or points[-1] != point:
            points.append(point)
    return points
