"""The public transport lines of a route's legs for the route assistant (CR-23, FR-69, EI-09).

Read from the answers the route page already asked Google for; a question sends no request of its
own. NFR-15: a leg from or to the accommodation is never built, so no line or stop near it can
reach the LLM.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import date

from app.core.config import Settings
from app.core.text import fold
from app.llm.edit_prompts import TransitAnswers, TransitLegHint, TransitRide
from app.route_engine.distance import Coordinate
from app.schemas.route import RouteDay
from app.schemas.transit import TransitLeg
from app.transit.service import stored_suggestions

# A question about public transport or about getting from one place to another, in folded text.
TRANSIT_RE = re.compile(
    r"\b("
    r"toplu\s+tasima\w*|ulasim\w*|metro\w*|marmaray\w*|tramvay\w*|vapur\w*|feribot\w*|"
    r"otobus\w*|funikuler\w*|teleferik\w*|tren\w*|hat|hatti\w*|hatla\w*|durak\w*|duragi\w*|"
    r"istasyon\w*|iskele\w*|aktarma\w*|binec\w*|biney\w*|binme\w*|biniyor\w*|binilir|"
    r"nasil\s+(?:gid\w*|gec\w*|ulas\w*|var\w*)|"
    r"public\s+transport\w*|transit|subway\w*|tram\w*|ferry|ferries|bus|buses|trains?|"
    r"funicular\w*|cable\s+car\w*|lines?|stations?|stops?|piers?|"
    r"how\s+(?:do|can|should|will|would)\s+(?:i|we)\s+(?:get|go|travel|reach)"
    r")\b"
)

_ORDINALS = {
    word: number
    for number, words in enumerate(
        (
            ("ilk", "birinci", "first"),
            ("ikinci", "second"),
            ("ucuncu", "third"),
            ("dorduncu", "fourth"),
            ("besinci", "fifth"),
            ("altinci", "sixth"),
            ("yedinci", "seventh"),
        ),
        start=1,
    )
    for word in words
}
# "day 2", "days 1 and 3", "2nd day"; "2. gün", "1. ve 2. gün" (but not "2 gün", which is "2 days").
# In the text as typed: `fold` drops the dot.
_AND = r"\s*(?:,|&|and|ve|ile)\s*"
_DAY_NUMBERS_RE = re.compile(
    rf"\bdays?\s+(\d(?:{_AND}\d)*)\b"
    r"|\b(\d)(?:st|nd|rd|th)\s+day\b"
    rf"|\b(\d\.?(?:{_AND}\d\.?)*)(?<=\.)\s*g[üu]n",
    re.IGNORECASE,
)
_DAY_WORDS_RE = re.compile(rf"\b({'|'.join(_ORDINALS)}|son|last)\s+(?:gun|day)")

MAX_TRANSIT_DAYS = 3  # the lines of a whole week are about 2,300 tokens

_NOTES = {
    "walking_shorter": "walking is as fast as public transport",
    "no_transit": "no public transport connection",
}


def _named_days(text: str, day_count: int) -> list[int]:
    found = {
        int(digit)
        for match in _DAY_NUMBERS_RE.finditer(text)
        for digit in re.findall(r"\d", next(group for group in match.groups() if group))
    }
    found |= {
        _ORDINALS.get(match.group(1), day_count) for match in _DAY_WORDS_RE.finditer(fold(text))
    }
    return sorted(day for day in found if 1 <= day <= day_count)


def days_asked_about(texts: Sequence[str], active_day: int | None, day_count: int) -> list[int]:
    """The trip days named in the first of `texts` that names one (the first
    `MAX_TRANSIT_DAYS`), else the open day."""
    for text in texts:
        if days := _named_days(text, day_count):
            return days[:MAX_TRANSIT_DAYS]
    if active_day is not None:
        return [active_day]
    return [1] if day_count == 1 else []


def transit_answers(
    days: Sequence[RouteDay],
    asked_days: Sequence[int],
    start_date: date,
    places: Mapping[int, Coordinate],
    names: Mapping[int, str],
    *,
    settings: Settings,
    allowed_modes: Sequence[str],
) -> TransitAnswers:
    """What the route page shows under the legs of the asked days, as far as the server still has
    it: a leg without a stored answer is left out."""
    legs = stored_suggestions(
        [day for day in days if day.day_number in asked_days],
        start_date,
        places,
        settings=settings,
        allowed_modes=allowed_modes,
    )
    return TransitAnswers(
        days=list(asked_days),
        legs=[hint for leg in legs if (hint := _hint(leg, names)) is not None],
    )


def _hint(leg: TransitLeg, names: Mapping[int, str]) -> TransitLegHint | None:
    if leg.from_place_id is None or leg.to_place_id is None:  # the accommodation (NFR-15)
        return None
    ends = {
        "day": leg.day_number,
        "from_place": names[leg.from_place_id],
        "to_place": names[leg.to_place_id],
    }
    if leg.suggestion is None:
        note = _NOTES.get(leg.status)
        return None if note is None else TransitLegHint(**ends, note=note)
    return TransitLegHint(
        **ends,
        minutes=leg.suggestion.minutes,
        walking_minutes=leg.suggestion.walking_minutes,
        rides=[
            TransitRide(
                line=line.name,
                vehicle=None if line.vehicle is None else line.vehicle.lower().replace("_", " "),
                from_stop=line.from_stop,
                to_stop=line.to_stop,
                stops=line.stop_count,
                minutes=line.minutes,
            )
            for line in leg.suggestion.lines
        ],
        estimated=leg.estimated,
    )
