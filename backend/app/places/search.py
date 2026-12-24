"""Place search by name (FR-52, WBS-7.1; interface agreed with İbrahim on #56) and by area.

One name search serves the place search of a manual edit (WBS-7.1) and the edit parser (WBS-6.1,
bound as `partial(find_places_by_name, session)` in WBS-6.2), so both agree on which places a
name means:

- only active places are found (FR-65);
- `name` and `name_en` are compared with `app.core.text.fold`, which ignores case, Turkish
  letters, punctuation and extra spaces ("suleymaniye" finds "Süleymaniye Camii", "St Antoine"
  finds "St. Antoine", Q-71);
- exact matches (a folded name equals the folded text) come first, then names that differ only in
  their spaces ("Kapalıçarşı" finds "Kapalı Çarşı", Q-99), then partial ones (a folded name
  contains the text, or has it with other spaces from the start of a word: "sultan ahmet" finds
  "Sultanahmet Camii"), each by `popularity_score` descending and then `id`, so the order is fixed;
- blank text, or text of punctuation only, finds nothing.

With fewer than 2,000 places there is no name index (DatabaseSchema §7): each search reads the
active places once and folds their names in Python. The district comes from `resolve_district`,
as for candidates (WBS-4.2), so a clarification names districts the way the LLM sees them.

The place search of a manual edit (WBS-7.1, #73) also leaves out the places already in the route
(`exclude_ids`) before the limit, so they never take a result's place, and can search by main
category (`find_places_by_category`). The parser's calls are unchanged.

The search of the interface (`search_places`, CR-24) also understands the name of a district or a
neighbourhood: after the places with that name come the other places of the district, those whose
address names the neighbourhood first, then by popularity. Only a third of the places have an
address, so a neighbourhood cannot be told apart from its district for the rest; the interface
shows the district of each place. The parser does not use it: in a sentence, "add Beyoğlu" names
no place.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.candidates import district_of_area, resolve_district
from app.core.text import fold, joined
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

CATEGORY_PLACES_SQL = sql_text(
    """
    SELECT id, name, name_en, category_code, address,
           ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon,
           popularity_score
    FROM places
    WHERE is_active AND category_code = :category AND NOT (id = ANY(:exclude_ids))
    ORDER BY popularity_score DESC, id
    LIMIT :limit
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

    Exact matches come first, then names with other spaces, then partial ones; within each, more
    popular places first and then the lower id. At most `limit` places are returned.
    """
    _check_limit(limit)
    wanted = fold(text)
    if not wanted:
        return []
    one_word = joined(wanted)
    groups: tuple[list[PlaceRow], ...] = ([], [], [])
    for row in rows:
        names = [fold(name) for name in (row.name, row.name_en) if name]
        if wanted in names:
            groups[0].append(row)
        elif one_word in map(joined, names):
            groups[1].append(row)
        elif any(wanted in name or _from_a_word(one_word, name) for name in names):
            groups[2].append(row)
    return [row for group in groups for row in sorted(group, key=_order)][:limit]


def rank_places_of_area(rows: Iterable[PlaceRow], text: str) -> list[PlaceRow]:
    """The places of the district that `text` names, or whose neighbourhood it names, best first.
    Implements FR-52 (CR-24).

    Places whose address names the neighbourhood come first; within both groups, more popular
    places first and then the lower id. Nothing when `text` names no area of Istanbul.
    """
    district = district_of_area(text)
    if district is None:
        return []
    one_word = joined(fold(text))
    here = [row for row in rows if resolve_district(row.address, row.lat, row.lon) == district]
    # "Eyüp" is Eyüpsultan; an address that names the district says nothing more.
    if joined(fold(district)).startswith(one_word):
        return sorted(here, key=_order)
    return sorted(
        here,
        key=lambda row: (not _from_a_word(one_word, fold(row.address or "")), *_order(row)),
    )


def _from_a_word(typed: str, name: str) -> bool:
    """Whether `name`, read from the start of one of its words without the spaces, begins with
    `typed`, which has none."""
    words = name.split(" ")
    return any("".join(words[start:]).startswith(typed) for start in range(len(words)))


def find_places_by_name(
    session: Session,
    text: str,
    *,
    limit: int = DEFAULT_LIMIT,
    exclude_ids: Collection[int] = (),
) -> list[PlaceMatch]:
    """Active places whose name or English name matches `text`, exact matches first.

    Implements FR-52 (search by name, ignoring case, Turkish letters, punctuation (Q-71) and
    spaces (Q-99)) and FR-65 (a deactivated place is not found). Blank text, or punctuation only,
    returns an empty list without a query.
    Places in `exclude_ids` (those already in a route, #73) are left out before the limit.
    """
    _check_limit(limit)
    if not fold(text):
        return []
    rows = _active_places(session, exclude_ids)
    return [_match(row) for row in rank_places(rows, text, limit=limit)]


def search_places(
    session: Session, text: str, *, limit: int = DEFAULT_LIMIT, exclude_ids: Collection[int] = ()
) -> list[PlaceMatch]:
    """The search of the interface: places by name, as `find_places_by_name`, and after them, when
    `text` is the name of a district or a neighbourhood, the other places there.

    Implements FR-52 (CR-24), FR-79 and FR-65. Each place comes once, and at most `limit` places
    are returned.
    """
    _check_limit(limit)
    if not fold(text):
        return []
    rows = _active_places(session, exclude_ids)
    found = rank_places(rows, text, limit=limit)
    if len(found) < limit:
        named = {row.id for row in found}
        found += [row for row in rank_places_of_area(rows, text) if row.id not in named]
    return [_match(row) for row in found[:limit]]


def _active_places(session: Session, exclude_ids: Collection[int]) -> list[PlaceRow]:
    excluded = set(exclude_ids)
    return [
        PlaceRow(**row._mapping)
        for row in session.execute(ACTIVE_PLACES_SQL)
        if row.id not in excluded
    ]


def find_places_by_category(
    session: Session, category: str, *, limit: int, exclude_ids: Collection[int] = ()
) -> list[PlaceMatch]:
    """Active places whose main category is `category`, most popular first, then by id.

    Implements the category search of FR-52 (WBS-7.1, #73) and FR-65. Extra categories are not
    matched. Places in `exclude_ids` are left out before the limit.
    """
    _check_limit(limit)
    rows = session.execute(
        CATEGORY_PLACES_SQL,
        {"category": category, "exclude_ids": list(exclude_ids), "limit": limit},
    )
    return [_match(PlaceRow(**row._mapping)) for row in rows]


def _match(row: PlaceRow) -> PlaceMatch:
    return PlaceMatch(
        id=row.id,
        name=row.name,
        name_en=row.name_en,
        district=resolve_district(row.address, row.lat, row.lon),
        category_code=row.category_code,
    )


def _check_limit(limit: int) -> None:
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")


def _order(row: PlaceRow) -> tuple[float, int]:
    return (-row.popularity_score, row.id)
