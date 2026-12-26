"""Unit tests for place review schemas (FR-67, FR-68, #173)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.community import (
    NEUTRAL_AUTHOR_LABEL,
    REVIEW_COMMENT_MAX_LENGTH,
    PublicReviewItem,
    ReviewUpsertRequest,
)


@pytest.mark.parametrize("rating", [1, 2, 3, 4, 5])
def test_review_accepts_integer_ratings_1_to_5(rating: int) -> None:
    req = ReviewUpsertRequest(rating=rating)
    assert req.rating == rating
    assert req.comment is None


@pytest.mark.parametrize("rating", [0, 6, -1, 4.5, 3.0, "4", True, False])
def test_review_rejects_invalid_and_fractional_ratings(rating: object) -> None:
    with pytest.raises(ValidationError):
        ReviewUpsertRequest.model_validate({"rating": rating})


def test_review_needs_a_rating() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReviewUpsertRequest.model_validate({"comment": "Nice"})
    assert [(e["type"], e["loc"]) for e in exc_info.value.errors()] == [("missing", ("rating",))]


@pytest.mark.parametrize(("comment", "stored"), [("", None), ("x", "x"), ("xy", "xy")])
def test_review_stores_a_comment_from_1_character(comment: str, stored: str | None) -> None:
    assert ReviewUpsertRequest(rating=5, comment=comment).comment == stored


def test_review_accepts_a_comment_of_999_chars() -> None:
    comment = "x" * (REVIEW_COMMENT_MAX_LENGTH - 1)
    assert ReviewUpsertRequest(rating=5, comment=comment).comment == comment


def test_review_accepts_1000_chars_with_turkish_letters_and_rejects_1001() -> None:
    turkish = "çğıöşüÇĞİÖŞÜ"
    exact = (turkish * 84)[:REVIEW_COMMENT_MAX_LENGTH]
    assert len(exact) == REVIEW_COMMENT_MAX_LENGTH

    req = ReviewUpsertRequest(rating=5, comment=exact)
    assert req.comment == exact

    with pytest.raises(ValidationError):
        ReviewUpsertRequest(rating=5, comment=exact + "a")


def test_review_rejects_a_comment_that_is_not_text() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReviewUpsertRequest.model_validate({"rating": 4, "comment": 5})
    assert [(e["type"], e["loc"]) for e in exc_info.value.errors()] == [
        ("string_type", ("comment",))
    ]


def test_review_normalizes_blank_comment_to_none() -> None:
    req = ReviewUpsertRequest(rating=4, comment="   \t\n  ")
    assert req.comment is None


def test_review_rejects_nul_character_in_comment() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReviewUpsertRequest(rating=4, comment="Good\x00place")
    assert exc_info.value.errors()[0]["msg"] == "The comment cannot contain a NUL character"


def test_review_rejects_extra_owner_fields() -> None:
    with pytest.raises(ValidationError):
        ReviewUpsertRequest.model_validate({"rating": 4, "user_id": "someone-else"})


def test_public_review_item_has_neutral_label_and_no_pii_fields() -> None:
    now = datetime(2026, 12, 19, 12, tzinfo=UTC)
    item = PublicReviewItem(id=1, rating=5, comment="Great view", created_at=now, updated_at=now)
    dumped = item.model_dump()
    assert dumped["author_label"] == NEUTRAL_AUTHOR_LABEL
    assert "email" not in dumped
    assert "user_id" not in dumped
