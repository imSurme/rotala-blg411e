"""Place deactivation by an administrator (WBS-2.2, issue #23 PR C; FR-65, Q-34, Q-48).

An administrator's deactivation sets `is_active = false` and marks the place with the moment
(`deactivated_by_admin_at`); a data load then keeps the place inactive until an administrator
reactivates it, which clears the mark (Q-34). Repeating a request changes nothing. The mark
records when, never who (data minimization).
"""

from collections.abc import Sequence

from sqlalchemy import Row, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.models.place import Place

UNIQUE_ACTIVE_WIKIDATA = "uq_places_wikidata_active"


class PlaceNotFoundError(Exception):
    """No place has this ID."""


class WikidataConflictError(Exception):
    """Another active place already has the place's Wikidata ID."""


def set_place_active(db: Session, place_id: int, is_active: bool) -> Place:
    """Deactivate (and mark) or reactivate (and unmark) a place. Implements FR-65 (Q-34).

    A place that is already in the requested state keeps it, and a deactivated place keeps the
    moment of its first deactivation. A place a data load deactivated (FR-06) gets the mark when
    an administrator deactivates it, and can be reactivated like any other; a reactivation is not
    marked, so a place the data lists as inactive (e.g. a duplicate) is inactive again after the
    next load (DatabaseSchema §3.1 rule 2). Raises
    `PlaceNotFoundError`, and `WikidataConflictError` when the reactivation would give two active
    places the same Wikidata ID (the database's unique index decides, so a concurrent change is
    caught too; NFR-04).
    """
    place = db.get(Place, place_id)
    if place is None:
        raise PlaceNotFoundError
    if is_active:
        if place.is_active:
            return place
        place.is_active = True
        place.deactivated_by_admin_at = None
    else:
        if place.deactivated_by_admin_at is not None:
            return place
        place.is_active = False
        place.deactivated_by_admin_at = clock.utcnow()
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if constraint == UNIQUE_ACTIVE_WIKIDATA:
            raise WikidataConflictError from None
        raise
    return place


def admin_deactivated_places(db: Session) -> Sequence[Row]:
    """The places an administrator deactivated, most recent first. Implements FR-65 (Q-48).

    Places a data load deactivated (duplicates, places missing from the source) are not listed:
    the list is for finding one's own deactivations again.
    """
    query = (
        select(Place.id, Place.name, Place.category_code, Place.deactivated_by_admin_at)
        .where(Place.deactivated_by_admin_at.is_not(None))
        .order_by(Place.deactivated_by_admin_at.desc(), Place.id.desc())
    )
    return db.execute(query).all()
