"""WBS-6.1 (#56), NFR-15: e-mail addresses and phone numbers are masked before an LLM call."""

import pytest

from app.llm.masking import EMAIL_MASK, PHONE_MASK, mask_personal_data


@pytest.mark.parametrize(
    "email",
    [
        "caner@example.com",
        "Caner.Yilmaz+trip@mail.example.com.tr",
        "deniz_42@itu.edu.tr",
        "çağla@örnek.com",
    ],
)
def test_email_addresses_are_masked(email: str) -> None:
    text = f"Lower the budget to 2600 TL and send it to {email}, thanks"

    masked = mask_personal_data(text)

    assert email not in masked
    assert masked == f"Lower the budget to 2600 TL and send it to {EMAIL_MASK}, thanks"


@pytest.mark.parametrize(
    "phone",
    [
        "+90 532 123 45 67",
        "0532 123 45 67",
        "05321234567",
        "(0532) 123-45-67",
        "+90 (532) 123.45.67",
        "532 123 45 67",
        "+44 20 7946 0958",
    ],
)
def test_phone_numbers_are_masked(phone: str) -> None:
    masked = mask_personal_data(f"Call me at {phone} and add Galata Tower")

    assert masked == f"Call me at {PHONE_MASK} and add Galata Tower"


@pytest.mark.parametrize(
    "text",
    [
        "Lower the budget to 2600 TL",
        "Bütçeyi 12500 TL'ye çıkar",
        "Make it 200 TL cheaper and 3 days",
        "Add place 123456 on day 2",
        "From 2026-11-18 to 2026-11-20",
        "Budget 2600, 3000 or 3500",
        "At most 10 minutes walking",
    ],
)
def test_amounts_dates_and_short_numbers_are_kept(text: str) -> None:
    assert mask_personal_data(text) == text


def test_several_items_are_masked_and_the_rest_is_kept() -> None:
    text = "Mail a@b.co or b@c.org, phone 0532 123 45 67; remove Galata Tower"

    assert mask_personal_data(text) == (
        f"Mail {EMAIL_MASK} or {EMAIL_MASK}, phone {PHONE_MASK}; remove Galata Tower"
    )
