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
        # copied from a web page or a document (#57 review, Celil)
        "+90\u00a0532\u00a0123\u00a045\u00a067",  # no-break space
        "0532\t123\t45\t67",
        "0532\u2011123\u201145\u201167",  # non-breaking hyphen
        "0532\u202f123\u202f45\u202f67",  # narrow no-break space
        "0532\u2013123\u201345\u201367",  # en dash
        # slashes and underscores (#57 review, Mustafa; #83)
        "0532/123 45 67",
        "0532_123_45_67",
        "0532/123/45/67",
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
        "Add place 123456789 on day 2",  # 9 digits: below the phone threshold
        "Budget 123 456 789",
        # digits across a date or a time are not one number (#57 review, Celil)
        "2026-11-19 2600 TL",
        "2026-11-19 14:30",
        "19.11.2026 2600 TL",
        "19/11/2026 14:30 and 2600 TL",
        "14:30 2600 TL",
    ],
)
def test_amounts_dates_and_short_numbers_are_kept(text: str) -> None:
    assert mask_personal_data(text) == text


def test_several_items_are_masked_and_the_rest_is_kept() -> None:
    text = "Mail a@b.co or b@c.org, phone 0532 123 45 67; remove Galata Tower"

    assert mask_personal_data(text) == (
        f"Mail {EMAIL_MASK} or {EMAIL_MASK}, phone {PHONE_MASK}; remove Galata Tower"
    )


def test_a_phone_number_after_a_date_is_still_masked() -> None:
    assert mask_personal_data("2026-11-19 0532 123 45 67") == f"2026-11-19 {PHONE_MASK}"


@pytest.mark.parametrize("phone", ["2012-11-12-34", "0212-555-12-34", "12.11.2012.34.56"])
def test_a_phone_number_that_starts_like_a_date_is_masked(phone: str) -> None:
    assert mask_personal_data(f"call {phone}") == f"call {PHONE_MASK}"


def test_numbers_on_different_lines_are_not_joined() -> None:
    text = "Budget 2600\n3000 4000"

    assert mask_personal_data(text) == text


def test_a_date_next_to_a_phone_number_with_slashes_is_kept() -> None:
    # #83: "/" separates phone digits, but a valid date stays a date.
    assert mask_personal_data("19/11/2026 0532/123 45 67") == f"19/11/2026 {PHONE_MASK}"
    assert mask_personal_data("0532/123 45 67 on 19/11/2026") == f"{PHONE_MASK} on 19/11/2026"


def test_an_invalid_date_does_not_hide_a_phone_number() -> None:
    # #83: "45/11/2026" is no date, so its digits may join the number; nothing of it is kept.
    masked = mask_personal_data("45/11/2026 0532 123 45 67")

    assert PHONE_MASK in masked
    assert "0532" not in masked
    assert "123 45 67" not in masked


def test_an_email_address_with_underscores_is_masked_as_an_email() -> None:
    # #83: e-mail addresses are masked before "_" counts as a phone separator.
    masked = mask_personal_data("Write to caner_0532_123_45_67@example.com")

    assert masked == f"Write to {EMAIL_MASK}"


@pytest.mark.parametrize(
    "text", ["19/11/2026-21/11/2026", "2600/3000/4000 TL", "19.11.2026-21.11.2026"]
)
def test_joined_dates_and_amount_lists_are_masked_as_a_phone_number(text: str) -> None:
    # Celil's review of #85: the safe direction; dates are no edit value, and "2600, 3000" or
    # "19/11/2026 - 21/11/2026" with spaces around the separator are kept.
    assert PHONE_MASK in mask_personal_data(text)
    assert not any(c.isdigit() for c in mask_personal_data(text))


@pytest.mark.parametrize("text", ["2600, 3000 or 4000 TL", "19/11/2026 - 21/11/2026"])
def test_separated_dates_and_amounts_are_kept(text: str) -> None:
    assert mask_personal_data(text) == text
