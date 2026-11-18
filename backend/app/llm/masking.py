"""Masking of personal data in text typed by travelers (WBS-6.1, issue #56).

Rotala cannot recognize every kind of personal data in free text; it masks what it can recognize
(e-mail addresses and phone numbers) and the edit box asks travelers not to type personal data
(NFR-15).
"""

import re

EMAIL_MASK = "[email]"
PHONE_MASK = "[phone]"

# \w covers letters such as "ç" in internationalized addresses.
_EMAIL = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
# A run of digits with the separators people type in phone numbers; it counts as a phone number
# only with at least 10 digits (a Turkish mobile number without the leading 0), so amounts such
# as "2600 TL", dates and place IDs are kept.
_PHONE_CANDIDATE = re.compile(r"\+?\(?[0-9][0-9 ().-]{6,}[0-9]")
_MIN_PHONE_DIGITS = 10


def _mask_phone(match: re.Match[str]) -> str:
    text = match.group(0)
    digits = sum(c.isdigit() for c in text)
    return PHONE_MASK if digits >= _MIN_PHONE_DIGITS else text


def mask_personal_data(text: str) -> str:
    """Replace e-mail addresses and phone numbers with placeholders. Implements NFR-15."""
    return _PHONE_CANDIDATE.sub(_mask_phone, _EMAIL.sub(EMAIL_MASK, text))
