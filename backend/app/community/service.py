"""Database operations for place reviews (FR-67, FR-68, #173) and favorite places.

Review text is never logged. Public responses expose a neutral author label and never an email
or internal user identifier.
"""

import uuid

from fastapi import HTTPException, status
from geoalchemy2 import Geometry
from sqlalchemy import cast, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Place, PlaceFavorite, PlaceReview, User
from app.schemas.community import (
    NEUTRAL_AUTHOR_LABEL,
    FavoriteListResponse,
    FavoritePlaceItem,
    FavoriteStatusResponse,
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
    """Return the signed-in traveler's existing review for an active place, or None."""
    place = _active_place_or_404(db, place_id)
    row = db.scalar(
        select(PlaceReview).where(
            PlaceReview.place_id == place.id,
            PlaceReview.user_id == user.id,
        )
    )
    return MyReviewResponse(
        place_id=place.id,
        review=_review_item(row) if row is not None else None,
    )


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
    """Delete only the signed-in traveler's own review, including on a deactivated place (Q-96)."""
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


def list_favorites(db: Session, user_id: uuid.UUID) -> FavoriteListResponse:
    """List the signed-in traveler's active favorite places, newest first."""
    geom = cast(Place.location, Geometry)
    rows = db.execute(
        select(
            Place.id,
            Place.name,
            Place.name_en,
            Place.category_code,
            Place.description,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lon"),
            PlaceFavorite.created_at,
        )
        .join(Place, Place.id == PlaceFavorite.place_id)
        .where(PlaceFavorite.user_id == user_id, Place.is_active.is_(True))
        .order_by(PlaceFavorite.created_at.desc(), Place.id.desc())
    ).all()
    return FavoriteListResponse(
        favorites=[
            FavoritePlaceItem(
                place_id=row.id,
                name=row.name,
                name_en=row.name_en,
                category_code=row.category_code,
                description=row.description,
                lat=float(row.lat),
                lon=float(row.lon),
                created_at=row.created_at,
            )
            for row in rows
        ]
    )


def add_favorite(db: Session, user: User, place_id: int) -> FavoriteStatusResponse:
    """Add an active place to the signed-in traveler's favorites (idempotent)."""
    place = _active_place_or_404(db, place_id)
    stmt = (
        pg_insert(PlaceFavorite)
        .values(user_id=user.id, place_id=place.id)
        .on_conflict_do_nothing(index_elements=["user_id", "place_id"])
    )
    db.execute(stmt)
    db.commit()
    return FavoriteStatusResponse(place_id=place.id, is_favorite=True)


def remove_favorite(db: Session, user: User, place_id: int) -> FavoriteStatusResponse:
    """Remove a place from the signed-in traveler's favorites (idempotent)."""
    db.execute(
        delete(PlaceFavorite).where(
            PlaceFavorite.user_id == user.id, PlaceFavorite.place_id == place_id
        )
    )
    db.commit()
    return FavoriteStatusResponse(place_id=place_id, is_favorite=False)
