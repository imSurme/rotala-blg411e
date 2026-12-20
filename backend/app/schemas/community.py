"""Request and response schemas for place reviews (FR-67, FR-68, #173) and favorite places."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

REVIEW_COMMENT_MAX_LENGTH = 1000
NEUTRAL_AUTHOR_LABEL = "Traveler"


class ReviewUpsertRequest(BaseModel):
    """Create or update the signed-in traveler's review for a place (FR-67)."""

    model_config = ConfigDict(extra="forbid")

    rating: StrictInt = Field(
        ge=1,
        le=5,
        description="Integer star rating from 1 to 5.",
    )
    comment: str | None = Field(
        default=None,
        max_length=REVIEW_COMMENT_MAX_LENGTH,
        description="Optional review text, at most 1,000 characters.",
    )

    @field_validator("comment")
    @classmethod
    def _normalize_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("The comment cannot contain a NUL character")
        trimmed = value.strip()
        return trimmed if trimmed else None


class PublicReviewItem(BaseModel):
    """One public review; exposes a neutral author label and never an email or user ID."""

    id: int
    author_label: str = NEUTRAL_AUTHOR_LABEL
    rating: int
    comment: str | None = None
    created_at: datetime
    updated_at: datetime


class PlaceReviewSummary(BaseModel):
    """Aggregate count and overall average rating across all reviews of one place."""

    place_id: int
    review_count: int
    average_rating: float | None = None


class PlaceReviewsResponse(PlaceReviewSummary):
    """Public review list for a place, ordered newest creation first."""

    place_name: str
    place_name_en: str | None = None
    reviews: list[PublicReviewItem]


class MyReviewResponse(BaseModel):
    """The signed-in traveler's own review for one place, if any."""

    place_id: int
    review: PublicReviewItem | None = None


class PlaceReviewMutationResponse(PlaceReviewSummary):
    """Returned after creating or updating the signed-in traveler's review."""

    review: PublicReviewItem


class FavoritePlaceItem(BaseModel):
    """One active place saved in the signed-in traveler's favorites."""

    place_id: int
    name: str
    name_en: str | None = None
    category_code: str
    description: str | None = None
    lat: float
    lon: float
    created_at: datetime


class FavoriteListResponse(BaseModel):
    """The signed-in traveler's favorite places, newest first."""

    favorites: list[FavoritePlaceItem]


class FavoriteStatusResponse(BaseModel):
    """Current favorite state of one place for the signed-in traveler."""

    place_id: int
    is_favorite: bool
