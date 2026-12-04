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
# Separators people type or paste in phone numbers: spaces of any kind except a line break (tab,
# no-break and narrow spaces from web pages), hyphens and dashes, dots, brackets, slashes and
# underscores (#83). E-mail addresses are masked first, so an "_" in one does not matter here.
_SEPARATORS = r" \t\u00a0\u2000-\u200a\u202f\u205f\u3000()./_\-\u2010-\u2015\u2212"
# A run of digits with those separators; it counts as a phone number only with at least 10 digits
# (a Turkish mobile number without the leading 0), so amounts such as "2600 TL" and place IDs are
# kept. Amounts and dates joined without spaces ("2600/3000/4000 TL", "19/11/2026-21/11/2026")
# become one "[phone]": the safe direction, and dates are no edit value (Celil's review of #85).
_PHONE_CANDIDATE = re.compile(rf"\+?\(?[0-9][0-9{_SEPARATORS}]{{6,}}[0-9]")
_MIN_PHONE_DIGITS = 10
# Dates and times are kept as they are and never joined with the digits next to them
# ("2026-11-19 2600 TL", "2026-11-19 14:30"). Only valid ones count, and not inside a longer run
# such as "2012-11-12-34", so that a hyphenated phone number is not taken for a date.
_YEAR, _MONTH, _DAY = r"(?:19|20)[0-9]{2}", r"(?:0?[1-9]|1[0-2])", r"(?:0?[1-9]|[12][0-9]|3[01])"
_DATE_OR_TIME = re.compile(
    rf"(?<![0-9])(?<![0-9][-./:])"
    rf"(?:{_YEAR}-{_MONTH}-{_DAY}|{_DAY}[./]{_MONTH}[./]{_YEAR}|(?:[01]?[0-9]|2[0-3]):[0-5][0-9])"
    rf"(?![0-9])(?![-./:][0-9])"
)


def _mask_phone(match: re.Match[str]) -> str:
    text = match.group(0)
    digits = sum(c.isdigit() for c in text)
    return PHONE_MASK if digits >= _MIN_PHONE_DIGITS else text


def _mask_phones(text: str) -> str:
    parts: list[str] = []
    start = 0
    for date in _DATE_OR_TIME.finditer(text):
        parts.append(_PHONE_CANDIDATE.sub(_mask_phone, text[start : date.start()]))
        parts.append(date.group(0))
        start = date.end()
    parts.append(_PHONE_CANDIDATE.sub(_mask_phone, text[start:]))
    return "".join(parts)


def mask_personal_data(text: str) -> str:
    """Replace e-mail addresses and phone numbers with placeholders. Implements NFR-15."""
    return _mask_phones(_EMAIL.sub(EMAIL_MASK, text))
