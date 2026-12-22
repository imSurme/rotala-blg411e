"""Database operations for place reviews (WBS-12.1, FR-67, FR-68, #173).

Review text is never logged. Public responses expose a neutral author label and never an email
or internal user identifier.
"""

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Place, PlaceReview, User
from app.schemas.community import (
    NEUTRAL_AUTHOR_LABEL,
    MyReviewResponse,
    PlaceReviewMutationResponse,
    PlaceReviewsResponse,
    PlaceReviewSummary,
    PublicReviewItem,
)

PLACE_NOT_FOUND = "Place not found"
REVIEW_NOT_FOUND = "Review not found"


def _active_place_or_404(db: Session, place_id: int) -> Place:
    place = db.scalar(select(Place).where(Place.id == place_id, Place.is_active.is_(True)))
    if place is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=PLACE_NOT_FOUND)
    return place


def _review_item(row: PlaceReview) -> PublicReviewItem:
    return PublicReviewItem(
        id=row.id,
        author_label=NEUTRAL_AUTHOR_LABEL,
        rating=row.rating,
        comment=row.comment,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _review_aggregates(db: Session, place_id: int) -> tuple[int, float | None]:
    count, avg = db.execute(
        select(func.count(PlaceReview.id), func.avg(PlaceReview.rating)).where(
            PlaceReview.place_id == place_id
        )
    ).one()
    review_count = int(count or 0)
    average_rating = round(float(avg), 1) if review_count > 0 and avg is not None else None
    return review_count, average_rating


def list_place_reviews(
    db: Session, place_id: int, *, limit: int = 20, offset: int = 0
) -> PlaceReviewsResponse:
    """Public review list for one active place; aggregates cover every review, not just the page."""
    place = _active_place_or_404(db, place_id)
    review_count, average_rating = _review_aggregates(db, place.id)
    rows = db.scalars(
        select(PlaceReview)
        .where(PlaceReview.place_id == place.id)
        .order_by(PlaceReview.created_at.desc(), PlaceReview.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return PlaceReviewsResponse(
        place_id=place.id,
        place_name=place.name,
        place_name_en=place.name_en,
        review_count=review_count,
        average_rating=average_rating,
        reviews=[_review_item(row) for row in rows],
    )


def get_my_review(db: Session, user: User, place_id: int) -> MyReviewResponse:
    """Return the signed-in traveler's own review, including for a deactivated place (Q-98 f)."""
    row = db.scalar(
        select(PlaceReview).where(
            PlaceReview.place_id == place_id,
            PlaceReview.user_id == user.id,
        )
    )
    if row is None:
        _active_place_or_404(db, place_id)
        return MyReviewResponse(place_id=place_id, review=None)
    return MyReviewResponse(place_id=place_id, review=_review_item(row))


def upsert_my_review(
    db: Session, user: User, place_id: int, *, rating: int, comment: str | None
) -> PlaceReviewMutationResponse:
    """Create or update the signed-in traveler's review atomically (no duplicates on races)."""
    place = _active_place_or_404(db, place_id)
    stmt = (
        pg_insert(PlaceReview)
        .values(place_id=place.id, user_id=user.id, rating=rating, comment=comment)
        .on_conflict_do_update(
            constraint="uq_place_reviews_place_user",
            set_={"rating": rating, "comment": comment, "updated_at": func.now()},
        )
        .returning(PlaceReview)
    )
    row = db.scalars(stmt).one()
    db.flush()
    review_count, average_rating = _review_aggregates(db, place.id)
    response = PlaceReviewMutationResponse(
        place_id=place.id,
        review_count=review_count,
        average_rating=average_rating,
        review=_review_item(row),
    )
    db.commit()
    return response


def delete_my_review(db: Session, user: User, place_id: int) -> PlaceReviewSummary:
    """Delete only the signed-in traveler's own review, including on a deactivated place (Q-98)."""
    deleted_id = db.scalar(
        delete(PlaceReview)
        .where(PlaceReview.place_id == place_id, PlaceReview.user_id == user.id)
        .returning(PlaceReview.id)
    )
    if deleted_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=REVIEW_NOT_FOUND)
    db.flush()
    review_count, average_rating = _review_aggregates(db, place_id)
    response = PlaceReviewSummary(
        place_id=place_id,
        review_count=review_count,
        average_rating=average_rating,
    )
    db.commit()
    return response
