"""The result of the place search by name (FR-52, WBS-7.1).

`PlaceMatch` is what `app.places.find_places_by_name` returns and what the place search endpoint
of WBS-7.1 will answer. The edit parser (WBS-6.1) needs only its id, names and district: its
`PlaceMatch` protocol in `app.llm.edit_parser` is the smaller interface agreed on #56.
"""

from pydantic import BaseModel, ConfigDict

from app.schemas.trip import CategoryCode


class PlaceMatch(BaseModel):
    """An active place whose name matched a search. Implements the result of FR-52.

    `district` is never empty: it is resolved from the address or the coordinates, as for
    candidates (WBS-4.2).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: int
    name: str
    name_en: str | None
    district: str
    category_code: CategoryCode
