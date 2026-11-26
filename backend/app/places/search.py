"""Place search by name (FR-52, WBS-7.1; interface agreed with İbrahim on #56).

One search serves the place search of a manual edit (WBS-7.1) and the edit parser (WBS-6.1,
bound as `partial(find_places_by_name, session)` in WBS-6.2), so both agree on which places a
name means:

- only active places are found (FR-65);
- `name` and `name_en` are compared with `app.core.text.fold`, which ignores case, Turkish
  letters and extra spaces ("suleymaniye" finds "Süleymaniye Camii");
- exact matches (a folded name equals the folded text) come first, then partial ones (a folded
  name contains it), each by `popularity_score` descending and then `id`, so the order is fixed;
- blank text finds nothing.

With fewer than 2,000 places there is no name index (DatabaseSchema §7): each search reads the
active places once and folds their names in Python. The district comes from `resolve_district`,
as for candidates (WBS-4.2), so a clarification names districts the way the LLM sees them.
Searching by category stays in the endpoint of WBS-7.1.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.candidates import resolve_district
from app.core.text import fold
from app.schemas.place import PlaceMatch

DEFAULT_LIMIT = 5

ACTIVE_PLACES_SQL = sql_text(
    """
    SELECT id, name, name_en, category_code, address,
           ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon,
           popularity_score
    FROM places
    WHERE is_active
    """
)


@dataclass(frozen=True, slots=True)
class PlaceRow:
    """The columns of an active place that the search needs."""

    id: int
    name: str
    name_en: str | None
    category_code: str
    address: str | None
    lat: float
    lon: float
    popularity_score: float


def rank_places(rows: Iterable[PlaceRow], text: str, *, limit: int) -> list[PlaceRow]:
    """The places whose name or English name matches `text`, best first. Implements FR-52.

    Exact matches come before partial ones; within each, more popular places first and then the
    lower id. At most `limit` places are returned.
    """
    _check_limit(limit)
    wanted = fold(text)
    if not wanted:
        return []
    exact: list[PlaceRow] = []
    partial: list[PlaceRow] = []
    for row in rows:
        names = [fold(name) for name in (row.name, row.name_en) if name]
        if wanted in names:
            exact.append(row)
        elif any(wanted in name for name in names):
            partial.append(row)
    return (sorted(exact, key=_order) + sorted(partial, key=_order))[:limit]


def find_places_by_name(
    session: Session, text: str, *, limit: int = DEFAULT_LIMIT
) -> list[PlaceMatch]:
    """Active places whose name or English name matches `text`, exact matches first.

    Implements FR-52 (search by name, ignoring case and Turkish letters) and FR-65 (a deactivated
    place is not found). Blank text returns an empty list without a query.
    """
    _check_limit(limit)
    if not fold(text):
        return []
    rows = [PlaceRow(**row._mapping) for row in session.execute(ACTIVE_PLACES_SQL)]
    return [
        PlaceMatch(
            id=row.id,
            name=row.name,
            name_en=row.name_en,
            district=resolve_district(row.address, row.lat, row.lon),
            category_code=row.category_code,
        )
        for row in rank_places(rows, text, limit=limit)
    ]


def _check_limit(limit: int) -> None:
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")


def _order(row: PlaceRow) -> tuple[float, int]:
    return (-row.popularity_score, row.id)
