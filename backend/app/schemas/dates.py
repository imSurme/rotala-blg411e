"""Dates sent by clients: only `YYYY-MM-DD` (WBS-3.1, issue #41; WBS-2.2, issue #23).

Used by the trip request's start date (FR-19) and the administrator's LLM usage range (FR-66).
"""

import re
from datetime import date
from typing import Annotated, Any

from pydantic import BeforeValidator
from pydantic_core import PydanticCustomError

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # not \d, which matches any digit


def iso_date(value: Any) -> Any:
    """Only `YYYY-MM-DD` (or a `date` from Python code) is a date. Implements FR-19 and NFR-12.

    Pydantic alone would also read a number as a Unix time and a midnight datetime as its date,
    ignoring its time zone: "2026-12-18T00:00:00+14:00" is still 17 Dec in Istanbul.
    """
    if type(value) is date:
        return value
    if not isinstance(value, str):
        raise PydanticCustomError("date_type", "Input should be a valid date")
    if _ISO_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass  # e.g. 2026-02-30
    raise PydanticCustomError(
        "date_parsing", "Input should be a valid date in the format YYYY-MM-DD"
    )


IsoDate = Annotated[date, BeforeValidator(iso_date)]
