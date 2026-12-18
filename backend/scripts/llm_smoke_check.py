"""One real route-generation call per model, to check the model IDs and measure latencies.

WBS-4.3, PR #21 review: confirms that every model in `ROUTE_MODELS` exists for our keys, accepts
`response_format={"type": "json_object"}` and answers in time for BR-12's 15 s per route call
(CR-15, #216).
This is not a test (tests never call a real LLM) and it is not run in CI; a team member runs it
by hand with the keys from `.env`:

    uv run python backend/scripts/llm_smoke_check.py
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.5-flash-lite
    uv run python backend/scripts/llm_smoke_check.py --reasoning-effort low

Required places (Q-83, #144): `--required N` sends N fixed candidates as `required_ids`, as a
text edit's regeneration does, and reports how many of them each valid answer included:

    uv run python backend/scripts/llm_smoke_check.py --required 4 --runs 3 --pause 10

The 15 Dec trip (#189): `--hard` sends the local test trip that went wrong on 15 Dec (from
Monday 21 Dec, 3 days, foreign visitor, economy, 6,000 TL, intensive, museum + palace +
historic) with its 60 real candidates, their fees and descriptions (`llm_smoke_hard_trip.json`,
rebuilt from the 18 Dec data for #196), and adds the figures of #189 to each answer: fees against
the entry budget, visit minutes per day against the day's visit minutes, areas per day and areas
repeated across days:

    uv run python backend/scripts/llm_smoke_check.py --hard --runs 5 --pause 10 \\
        --models gemini/gemini-3.8-flash gemini/gemini-3.5-flash-lite groq/openai/gpt-oss-120b

Production-like (#194, Celil's review): `--timeout 15` is BR-12's limit per route call (CR-15,
#216; edit parsing calls keep 10 s); LiteLLM's `timeout` is not a hard total limit, so a late
answer can still arrive and is counted in "calls over 15 s". Each answer prints its
`finish_reason` (`stop` = ended normally, `length` = cut by the token limit). The budget is
checked by code from our fees (FR-35): "kept" only when every chosen fee is known and their sum
is within the entry budget, "not checkable" when the known fees fit but some are unknown, "over"
when the known fees alone exceed it.

Trials for #194 (measurement only, never in production):

    # structured output: the LLMRoute JSON schema instead of JSON mode
    uv run python backend/scripts/llm_smoke_check.py --hard --json-schema --runs 10 \
        --timeout 15 --models gemini/gemini-3.8-flash

`--reasoning-effort` overrides the client's `ROUTE_REASONING_EFFORT` ("low"); LiteLLM maps it to
the thinking level on Gemini 3 and to the reasoning effort on Groq's gpt-oss.

To tell a slow model from a slow request:

    # a one-line JSON request instead of the route prompt (still one request of the quota)
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.8-flash --tiny
    # the same without `response_format={"type": "json_object"}`
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.8-flash --tiny \\
        --no-json-mode
    # write the route prompt to a file (made-up trip, no user data) and stop; no request is made
    uv run python backend/scripts/llm_smoke_check.py --dump-prompt route_prompt.txt

Each model costs one request of its free-tier quota (the Flash models allow 20 per day).
The output contains only numbers, outcomes and error class names: never an API key, the prompt
or the answer text, so it can be pasted into the PR. Nothing is written to the database.

Edit parsing (WBS-6.1, #57): `--edit` sends the sentences of `REAL_MODEL_CASES`
(`tests/unit/backend/edit_cases.py`, so it needs the repository checkout, not the Docker image)
through `parse_edit` to each model of `EDIT_MODELS`, case by case, and prints per sentence whether
the result matches the expected one, with result codes, latency and tokens:

    uv run python backend/scripts/llm_smoke_check.py --edit --list-cases
    uv run python backend/scripts/llm_smoke_check.py --edit --pause 5
    uv run python backend/scripts/llm_smoke_check.py --edit --cases korugan budget --save-fixtures

Each sentence costs one to three requests per model (BR-12 retries). The models take turns, so
with `--pause 5` Groq gets a request about every 10 s, within its 8K tokens per minute.
`--save-fixtures` writes the real answers to `tests/unit/backend/fixtures/edit_answers/` (one
file per model, merged by case), which `test_llm_edit_recorded.py` replays without a real call;
read them before committing. Calls that failed (timeout, rate limit) are not saved.

The traveler's language (CR-05, #202): `--language tr` asks for Turkish explanations (route) or
Turkish questions (`--edit`, where a question then matches only if it reads as Turkish). Each
route answer also counts the explanations that read as Turkish and those that name a fee, a
price or a time (FR-24 forbids it), with word lists; the text itself is never printed. Turkish
answers are not saved as recordings:

    uv run python backend/scripts/llm_smoke_check.py --hard --runs 5 --pause 10 --language tr \\
        --models gemini/gemini-3.8-flash gemini/gemini-3.5-flash-lite groq/openai/gpt-oss-120b
    uv run python backend/scripts/llm_smoke_check.py --edit --pause 5 --language tr
"""

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from statistics import median
from typing import Any

# Use LiteLLM's bundled model cost map instead of downloading it (same as the Docker image).
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import litellm
from litellm.utils import type_to_response_format_param
from pydantic import ValidationError

from app.core.config import Settings
from app.core.text import fold
from app.generation.route_inputs import day_visit_minutes, entry_budget_try
from app.llm.areas import area_of
from app.llm.client import (
    EDIT_MODELS,
    EDIT_REASONING_EFFORT,
    ROUTE_CALL_SECONDS,
    ROUTE_MODELS,
    ROUTE_REASONING_EFFORT,
    LLMCallRecord,
    LLMClient,
    _api_keys,
)
from app.llm.edit_parser import EditRequest, parse_edit
from app.llm.edit_prompts import build_edit_messages
from app.llm.prompts import (
    PromptCandidate,
    TripPreferences,
    build_route_messages,
    parse_route_answer,
    strip_code_fence,
)
from app.llm.route_generation import check_route_answer
from app.route_engine.costs import day_plan_costs
from app.route_engine.load import daily_load_limit
from app.schemas.candidate import WEEKDAY_NAMES
from app.schemas.llm_route import LLMRoute
from app.schemas.trip import LANGUAGES, BudgetLevel, Pace

REPO_ROOT = Path(__file__).resolve().parents[2]
HARD_TRIP_FILE = Path(__file__).resolve().with_name("llm_smoke_hard_trip.json")
# BR-12, CR-15 (#216): one route call may take at most 15 s.
CALL_LIMIT_MS = round(ROUTE_CALL_SECONDS * 1000)
# The day plan amounts and loads of BR-11 (the settings' defaults, not the .env).
_DEFAULTS = Settings(_env_file=None)


def _budgets(budget: str, level: BudgetLevel, pace: Pace, day_count: int) -> dict[str, int]:
    """The entry budget and the visit minutes of a day, as the endpoint computes them (#189)."""
    plan = day_plan_costs(_DEFAULTS, level)
    return {
        "entry_budget_try": entry_budget_try(Decimal(budget), plan, day_count),
        "day_visit_minutes": day_visit_minutes(daily_load_limit(_DEFAULTS, pace)),
    }


TINY_MESSAGES = [
    {"role": "system", "content": "Answer with JSON only."},
    {"role": "user", "content": 'Return {"ok": true}.'},
]

# A 3-day request with 40 candidates, close to what WBS-4.2 will send. Real place names, made-up
# IDs; no descriptions, as most candidates will have none or a short one.
TRIP = TripPreferences(
    start_date=date(2026, 12, 26),  # Saturday, Sunday, Monday
    day_count=3,
    interests=["museum", "palace", "historic"],
    pace="normal",
    budget_level="mid_range",
    **_budgets("15000.00", "mid_range", "normal", 3),  # 7,500 TL for entries, 335 min a day
)
_PLACES: list[tuple[str, str | None, str, list[str], str, int]] = [
    ("Ayasofya", "Hagia Sophia", "place_of_worship", ["historic"], "Fatih", 60),
    ("Topkapı Sarayı", "Topkapı Palace", "palace", ["museum"], "Fatih", 150),
    ("Sultanahmet Camii", "Blue Mosque", "place_of_worship", ["historic"], "Fatih", 45),
    ("Yerebatan Sarnıcı", "Basilica Cistern", "historic", ["attraction"], "Fatih", 45),
    ("İstanbul Arkeoloji Müzeleri", "Istanbul Archaeology Museums", "museum", [], "Fatih", 120),
    ("Türk ve İslam Eserleri Müzesi", "Turkish and Islamic Arts Museum", "museum", [], "Fatih", 75),
    ("Kapalıçarşı", "Grand Bazaar", "market", ["historic"], "Fatih", 90),
    ("Mısır Çarşısı", "Spice Bazaar", "market", [], "Fatih", 45),
    ("Süleymaniye Camii", "Süleymaniye Mosque", "place_of_worship", ["historic"], "Fatih", 45),
    ("Gülhane Parkı", "Gülhane Park", "park", [], "Fatih", 45),
    ("Kariye Camii", "Chora Church", "place_of_worship", ["museum"], "Fatih", 60),
    ("Fethiye Camii", "Pammakaristos Church", "place_of_worship", ["historic"], "Fatih", 40),
    ("Rüstem Paşa Camii", "Rüstem Pasha Mosque", "place_of_worship", [], "Fatih", 30),
    ("Büyük Saray Mozaikleri Müzesi", "Great Palace Mosaic Museum", "museum", [], "Fatih", 45),
    ("Dolmabahçe Sarayı", "Dolmabahçe Palace", "palace", ["museum"], "Beşiktaş", 120),
    ("Yıldız Parkı", "Yıldız Park", "park", [], "Beşiktaş", 60),
    ("Çırağan Sarayı", "Çırağan Palace", "palace", [], "Beşiktaş", 30),
    ("Deniz Müzesi", "Naval Museum", "museum", [], "Beşiktaş", 75),
    ("Ortaköy Camii", "Ortaköy Mosque", "place_of_worship", ["viewpoint"], "Beşiktaş", 30),
    ("Galata Kulesi", "Galata Tower", "viewpoint", ["historic"], "Beyoğlu", 60),
    ("Pera Müzesi", "Pera Museum", "museum", [], "Beyoğlu", 90),
    ("İstanbul Modern", "Istanbul Modern", "museum", [], "Beyoğlu", 90),
    ("Masumiyet Müzesi", "Museum of Innocence", "museum", [], "Beyoğlu", 60),
    ("Rahmi M. Koç Müzesi", "Rahmi M. Koç Museum", "museum", [], "Beyoğlu", 120),
    ("İstiklal Caddesi", "İstiklal Avenue", "attraction", [], "Beyoğlu", 60),
    ("Galata Mevlevihanesi", "Galata Mevlevi Lodge", "museum", ["historic"], "Beyoğlu", 45),
    ("Aynalıkavak Kasrı", "Aynalıkavak Pavilion", "palace", ["museum"], "Beyoğlu", 45),
    ("Beylerbeyi Sarayı", "Beylerbeyi Palace", "palace", ["museum"], "Üsküdar", 75),
    ("Kız Kulesi", "Maiden's Tower", "historic", ["viewpoint"], "Üsküdar", 60),
    ("Çamlıca Tepesi", "Çamlıca Hill", "viewpoint", ["park"], "Üsküdar", 45),
    ("Mihrimah Sultan Camii", "Mihrimah Sultan Mosque", "place_of_worship", [], "Üsküdar", 30),
    ("Küçüksu Kasrı", "Küçüksu Pavilion", "palace", ["museum"], "Beykoz", 45),
    ("Rumeli Hisarı", "Rumeli Fortress", "historic", ["museum"], "Sarıyer", 75),
    ("Sakıp Sabancı Müzesi", "Sakıp Sabancı Museum", "museum", [], "Sarıyer", 90),
    ("Emirgan Korusu", "Emirgan Park", "park", [], "Sarıyer", 60),
    ("Moda Sahili", "Moda Coast", "park", ["viewpoint"], "Kadıköy", 45),
    ("Haydarpaşa Garı", "Haydarpaşa Station", "historic", [], "Kadıköy", 20),
    ("Miniatürk", None, "attraction", ["museum"], "Beyoğlu", 90),
    ("Panorama 1453 Tarih Müzesi", "Panorama 1453 History Museum", "museum", [], "Zeytinburnu", 60),
    ("Eyüp Sultan Camii", "Eyüp Sultan Mosque", "place_of_worship", ["historic"], "Eyüpsultan", 45),
]
# Issue #26: closed weekdays as candidate selection sends them for places with real hours. Made up
# for this check (roughly the usual closing days, not verified); most fall on the trip's days.
_CLOSED_WEEKDAYS: dict[str, list[str]] = {
    "Topkapı Sarayı": ["Tuesday"],
    "Kapalıçarşı": ["Sunday"],
    "Dolmabahçe Sarayı": ["Monday"],
    "Beylerbeyi Sarayı": ["Monday"],
    "Pera Müzesi": ["Monday"],
    "İstanbul Modern": ["Monday"],
    "Masumiyet Müzesi": ["Monday"],
    "Rahmi M. Koç Müzesi": ["Monday"],
    "Sakıp Sabancı Müzesi": ["Monday"],
    "Deniz Müzesi": ["Sunday", "Monday"],
}
# #189: location (for the area only, never sent) and the fee for a foreign visitor in whole lira
# (None = unknown), from our database on 15 Dec; places it lacks have a location from a map and
# an unknown fee.
_LOCATIONS_AND_FEES: dict[str, tuple[float, float, int | None]] = {
    "Ayasofya": (41.0085, 28.9800, None),
    "Topkapı Sarayı": (41.0128, 28.9840, 2750),
    "Sultanahmet Camii": (41.0054, 28.9766, 0),
    "Yerebatan Sarnıcı": (41.0085, 28.9784, None),
    "İstanbul Arkeoloji Müzeleri": (41.0117, 28.9812, 570),
    "Türk ve İslam Eserleri Müzesi": (41.0063, 28.9749, 646),
    "Kapalıçarşı": (41.0110, 28.9683, 0),
    "Mısır Çarşısı": (41.0165, 28.9711, 0),
    "Süleymaniye Camii": (41.0162, 28.9638, 0),
    "Gülhane Parkı": (41.0131, 28.9823, 0),
    "Kariye Camii": (41.0312, 28.9390, None),
    "Fethiye Camii": (41.0291, 28.9464, 0),
    "Rüstem Paşa Camii": (41.0177, 28.9687, 0),
    "Büyük Saray Mozaikleri Müzesi": (41.0058, 28.9770, None),
    "Dolmabahçe Sarayı": (41.0390, 28.9996, 2000),
    "Yıldız Parkı": (41.0483, 29.0169, 0),
    "Çırağan Sarayı": (41.0435, 29.0153, None),
    "Deniz Müzesi": (41.0411, 29.0057, 250),
    "Ortaköy Camii": (41.0473, 29.0272, None),
    "Galata Kulesi": (41.0256, 28.9742, 1140),
    "Pera Müzesi": (41.0318, 28.9752, 450),
    "İstanbul Modern": (41.0259, 28.9828, None),
    "Masumiyet Müzesi": (41.0309, 28.9798, 250),
    "Rahmi M. Koç Müzesi": (41.0421, 28.9485, 250),
    "İstiklal Caddesi": (41.0340, 28.9790, None),
    "Galata Mevlevihanesi": (41.0287, 28.9737, None),
    "Aynalıkavak Kasrı": (41.0405, 28.9555, None),
    "Beylerbeyi Sarayı": (41.0427, 29.0400, 800),
    "Kız Kulesi": (41.0211, 29.0041, 1026),
    "Çamlıca Tepesi": (41.0275, 29.0690, None),
    "Mihrimah Sultan Camii": (41.0268, 29.0160, 0),
    "Küçüksu Kasrı": (41.0784, 29.0649, 300),
    "Rumeli Hisarı": (41.0849, 29.0561, 228),
    "Sakıp Sabancı Müzesi": (41.1060, 29.0556, None),
    "Emirgan Korusu": (41.1090, 29.0528, 0),
    "Moda Sahili": (40.9820, 29.0240, None),
    "Haydarpaşa Garı": (40.9966, 29.0190, None),
    "Miniatürk": (41.0599, 28.9488, 900),
    "Panorama 1453 Tarih Müzesi": (41.0182, 28.9204, 250),
    "Eyüp Sultan Camii": (41.0480, 28.9337, 0),
}
if not set(_CLOSED_WEEKDAYS) <= {place[0] for place in _PLACES}:
    raise SystemExit("_CLOSED_WEEKDAYS names a place that is not in _PLACES")
if set(_LOCATIONS_AND_FEES) != {place[0] for place in _PLACES}:
    raise SystemExit("_LOCATIONS_AND_FEES must have exactly the places of _PLACES")
CANDIDATES = [
    PromptCandidate(
        place_id=100 + n,
        name=name,
        name_en=name_en,
        main_category=main,
        extra_categories=extra,
        district=district,
        area=area_of(*_LOCATIONS_AND_FEES[name][:2]),
        visit_minutes=minutes,
        fee_try=_LOCATIONS_AND_FEES[name][2],
        closed_weekdays=_CLOSED_WEEKDAYS.get(name, []),
    )
    for n, (name, name_en, main, extra, district, minutes) in enumerate(_PLACES, start=1)
]

# #189: the 15 Dec local trip (`--hard`): Monday 21 Dec, 3 days, foreign visitor, economy,
# 6,000 TL (2,850 TL for entries), intensive (380 visit minutes a day), museum + palace +
# historic, no accommodation, with the 60 candidates candidate selection chose for it (rebuilt
# from the 18 Dec data for #196: #183's district cap, #198's fees, descriptions).
HARD_TRIP = TripPreferences(
    start_date=date(2026, 12, 21),  # Monday, Tuesday, Wednesday
    day_count=3,
    interests=["museum", "palace", "historic"],
    pace="intensive",
    budget_level="economy",
    **_budgets("6000.00", "economy", "intensive", 3),
)


def _hard_candidates() -> list[PromptCandidate]:
    rows = json.loads(HARD_TRIP_FILE.read_text(encoding="utf-8"))["candidates"]
    return [
        PromptCandidate(
            **{k: v for k, v in row.items() if k not in ("lat", "lon")},
            area=area_of(row["lat"], row["lon"]),
        )
        for row in rows
    ]


HARD_CANDIDATES = _hard_candidates()


@dataclass(frozen=True)
class RouteRequest:
    """A fixed route request of this script: the trip and its candidates."""

    name: str
    trip: TripPreferences
    candidates: list[PromptCandidate]


# Q-83 (#144): `--required N` sends the first N of these as required_ids, as a text edit's
# regeneration does. Places outside the trip's interests and in other districts come first, the
# ones a model would leave out most likely; all are open on the trip's days.
_REQUIRED_ORDER = [
    "Emirgan Korusu",
    "Moda Sahili",
    "Mısır Çarşısı",
    "Çamlıca Tepesi",
    "İstiklal Caddesi",
    "Gülhane Parkı",
    "Yıldız Parkı",
    "Ortaköy Camii",
    "Rüstem Paşa Camii",
    "Mihrimah Sultan Camii",
    "Rumeli Hisarı",
    "Panorama 1453 Tarih Müzesi",
]
_ID_BY_NAME = {c.name: c.place_id for c in CANDIDATES}
if not set(_REQUIRED_ORDER) <= set(_ID_BY_NAME) or any(
    _CLOSED_WEEKDAYS.get(name) for name in _REQUIRED_ORDER
):
    raise SystemExit("_REQUIRED_ORDER names a place that is not a candidate or has closed days")


def route_request(hard: bool, required: int) -> RouteRequest:
    """The request to send: the 15 Dec trip (`--hard`) or `TRIP` with `required` places."""
    if hard:
        return RouteRequest("15 Dec trip", HARD_TRIP, HARD_CANDIDATES)
    return RouteRequest("made-up trip", required_trip(required), CANDIDATES)


def required_trip(count: int) -> TripPreferences:
    """`TRIP` with the first `count` places of `_REQUIRED_ORDER` as required_ids (Q-83)."""
    ids = frozenset(_ID_BY_NAME[name] for name in _REQUIRED_ORDER[:count])
    return TripPreferences(**{**TRIP.model_dump(), "required_ids": ids})


class Probe:
    """Wraps `litellm.completion` and `parse_route_answer` to keep facts, never text."""

    def __init__(
        self,
        json_mode: bool = True,
        check: Callable[[str], LLMRoute] | None = None,
        json_schema: bool = False,
    ) -> None:
        self.json_mode = json_mode
        self.json_schema = json_schema  # #194: structured output with LLMRoute's schema
        # The endpoint's check (FR-25: exact day count, candidates only), or the format only.
        self.check = check or parse_route_answer
        self.error_class: str | None = None
        self.status_code: int | None = None
        self.validation: list[str] = []
        self.end_closed = False  # #189: a valid answer whose broken JSON end the code closed
        self.finish_reason: str | None = None  # #194: "stop", or "length" for a cut answer
        self.records: list[LLMCallRecord] = []

    def completion(self, **kwargs: Any) -> Any:
        if not self.json_mode:
            kwargs.pop("response_format", None)
        elif self.json_schema:
            kwargs["response_format"] = type_to_response_format_param(LLMRoute)
        try:
            response = litellm.completion(**kwargs)
        except Exception as error:
            self.error_class = type(error).__name__
            code = getattr(error, "status_code", None)
            self.status_code = code if isinstance(code, int) else None
            raise
        choices = getattr(response, "choices", None) or [None]
        self.finish_reason = getattr(choices[0], "finish_reason", None)
        return response

    def parse(self, text: str) -> LLMRoute:
        try:
            route = self.check(text)
            try:
                json.loads(strip_code_fence(text))
            except ValueError:
                self.end_closed = True  # valid only after close_json_end
            return route
        except ValidationError as error:
            # Locations and error types only: the messages can quote the answer.
            self.validation = [
                f"{'.'.join(map(str, e['loc'])) or '<root>'}:{e['type']}" for e in error.errors()
            ]
            raise
        except ValueError as error:
            self.validation = [str(error)]  # FR-25: day count or place ids, never answer text
            raise

    def parse_tiny(self, text: str) -> dict[str, Any]:
        try:
            value = json.loads(text.strip().removeprefix("```json").strip("`").strip())
        except json.JSONDecodeError:
            self.validation = ["<root>:json_invalid"]
            raise
        if not isinstance(value, dict):
            self.validation = ["<root>:not_an_object"]
            raise ValueError("not a JSON object")
        return value

    def record(self, batch: Any) -> None:
        self.records.extend(batch)


def _matches_interests(candidate: PromptCandidate, trip: TripPreferences) -> bool:
    return bool({candidate.main_category, *candidate.extra_categories} & set(trip.interests))


def _weekday(trip: TripPreferences, day_number: int) -> str:
    return WEEKDAY_NAMES[(trip.start_date + timedelta(days=day_number - 1)).weekday()]


def _closed_on_a_trip_day(candidate: PromptCandidate, trip: TripPreferences) -> bool:
    trip_weekdays = {_weekday(trip, n) for n in range(1, trip.day_count + 1)}
    return bool(set(candidate.closed_weekdays) & trip_weekdays)


@dataclass(frozen=True)
class RouteFigures:
    """The figures of one valid answer, for the summary table (#189)."""

    interest_match: int  # % of the chosen places
    fees_known: int  # sum of the known fees of the chosen places, TL
    fees_unknown: int  # chosen places with an unknown fee
    budget: str  # FR-35, by code: "kept", "not checkable" (unknown fees) or "over"
    days_over_visit_minutes: int  # days whose visit minutes exceed the day's visit minutes
    visit_minutes: list[int]  # per day
    areas_repeated: int  # areas planned on more than one day
    closed_day_visits: int
    explanations: int
    turkish_explanations: int  # CR-05: explanations that read as Turkish (a word list)
    fee_or_time_words: int  # explanations that name a fee, a price or a time (FR-24 forbids it)
    text: str


# Words that tell a Turkish explanation from an English one (folded, see `fold`), and words of
# fees, prices and times, which explanations must not mention (FR-24). Word lists, not
# detectors: only counts are printed, never the text (CR-05, #202).
_TURKISH_WORDS = frozenset({
    "ve", "bir", "icin", "ile", "bu", "cok", "olan", "gibi", "en", "da", "de", "sunar",
    "sunuyor", "eder", "etmek", "harika", "tarihi", "eşsiz", "essiz", "muhtesem", "sizin",
    "senin", "ilgi", "ilginize", "ilgine", "uygun",
})  # fmt: skip
_ENGLISH_WORDS = frozenset({
    "the", "and", "with", "of", "for", "this", "its", "a", "an", "is", "your", "you", "offers",
})  # fmt: skip
_FEE_OR_TIME_WORDS = frozenset({
    "tl", "lira", "try", "fee", "fees", "price", "prices", "ticket", "free", "hour", "hours",
    "minute", "minutes", "open", "opens", "closed", "ucret", "ucretsiz", "fiyat", "bilet",
    "saat", "dakika", "acik", "kapali",
})  # fmt: skip


def _words(text: str) -> set[str]:
    return set(fold(text).replace("'", " ").split())


def looks_turkish(explanation: str) -> bool:
    words = _words(explanation)
    return len(words & _TURKISH_WORDS) > len(words & _ENGLISH_WORDS)


def names_a_fee_or_time(explanation: str) -> bool:
    return bool(_words(explanation) & _FEE_OR_TIME_WORDS)


def budget_check(fees_known: int, fees_unknown: int, entry_budget_try: int) -> str:
    """The entry budget checked by code (FR-35, #194): "kept" only when every fee is known."""
    if fees_known > entry_budget_try:
        return "over"
    return "not checkable" if fees_unknown else "kept"


def check_route(
    route: LLMRoute,
    request: RouteRequest,
    required: frozenset[int] = frozenset(),
) -> RouteFigures:
    """Format and quality figures computed from our candidate data, never from the answer text.

    districts/day and areas/day: distinct districts and areas per day (lower = better grouped).
    areas_repeated: areas planned on more than one day (#189: lower = more of the city).
    interest_match: share of the chosen places whose main or extra category is one of the trip's
    interests. visit_min/day: visit minutes per day against the day's visit minutes of the prompt
    (#189; travel not included). fees: the known fees of the chosen places against the entry
    budget, and how many fees are unknown (#189, Q-94); budget: "kept" (every fee known, sum within
    the entry budget), "not checkable" (the known fees fit, some are unknown) or "over" (#194,
    FR-35). closed_day_visits: visits planned on one of the place's closed_weekdays (issue #26;
    should be 0, the route engine removes them anyway). required_in: required places in the
    route, with `--required` only (Q-83; should be all of them). turkish_explanations and
    fee_or_time_words (CR-05): explanations that read as Turkish, and explanations that name a
    fee, a price or a time, counted from the explanations with word lists (only counts are
    printed).
    """
    trip = request.trip
    by_id = {c.place_id: c for c in request.candidates}
    ids = [stop.place_id for day in route.days for stop in day.stops]
    unknown = sum(1 for i in ids if i not in by_id)
    repeated = sum(n - 1 for n in Counter(ids).values() if n > 1)
    per_day = "/".join(str(len(day.stops)) for day in route.days)
    longest = max(len(stop.explanation) for day in route.days for stop in day.stops)
    chosen = [[by_id[s.place_id] for s in day.stops if s.place_id in by_id] for day in route.days]
    districts = "/".join(str(len({c.district for c in day})) for day in chosen)
    day_areas = [{c.area for c in day} for day in chosen]
    areas_repeated = sum(n > 1 for n in Counter(a for areas in day_areas for a in areas).values())
    places = [c for day in chosen for c in day]
    match = (
        round(100 * sum(_matches_interests(c, trip) for c in places) / len(places)) if places else 0
    )
    minutes = [sum(c.visit_minutes for c in day) for day in chosen]
    fees_known = sum(c.fee_try for c in places if c.fee_try is not None)
    fees_unknown = sum(c.fee_try is None for c in places)
    budget = budget_check(fees_known, fees_unknown, trip.entry_budget_try)
    closed = sum(
        _weekday(trip, day.day_number) in by_id[stop.place_id].closed_weekdays
        for day in route.days
        for stop in day.stops
        if stop.place_id in by_id
    )
    explanations = [stop.explanation for day in route.days for stop in day.stops]
    turkish = sum(looks_turkish(e) for e in explanations)
    fee_or_time = sum(names_a_fee_or_time(e) for e in explanations)
    text = (
        f"days={len(route.days)} visits/day={per_day} unknown_ids={unknown} "
        f"repeated={repeated} longest_explanation={longest} districts/day={districts} "
        f"areas/day={'/'.join(str(len(a)) for a in day_areas)} areas_repeated={areas_repeated} "
        f"interest_match={match}% "
        f"visit_min/day={'/'.join(map(str, minutes))} of {trip.day_visit_minutes} "
        f"fees={fees_known}/{trip.entry_budget_try} TL unknown_fees={fees_unknown} "
        f"budget={budget.replace(' ', '_')} closed_day_visits={closed} "
        f"turkish_explanations={turkish}/{len(explanations)} fee_or_time_words={fee_or_time}"
    )
    if required:
        text += f" required_in={len(required & set(ids))}/{len(required)}"
    return RouteFigures(
        interest_match=match,
        fees_known=fees_known,
        fees_unknown=fees_unknown,
        budget=budget,
        days_over_visit_minutes=sum(m > trip.day_visit_minutes for m in minutes),
        visit_minutes=minutes,
        areas_repeated=areas_repeated,
        closed_day_visits=closed,
        explanations=len(explanations),
        turkish_explanations=turkish,
        fee_or_time_words=fee_or_time,
        text=text,
    )


def print_route_summary(
    request: RouteRequest,
    figures: dict[str, list[RouteFigures]],
    latencies: dict[str, list[int]],
    calls: int,
    ends_closed: dict[str, int],
    completion_tokens: dict[str, list[int]],
) -> None:
    """One row per model for the PR (#189): the valid answers' figures and the latencies."""
    trip = request.trip
    print(
        f"\n{request.name}: entry budget {trip.entry_budget_try} TL, "
        f"{trip.day_visit_minutes} visit minutes a day"
    )
    print(
        "| Model | Valid | Budget kept (confirmed) | Not checkable (unknown fees) | Over "
        "| Known fees, median (TL) "
        "| Unknown fees, median | Interest match, median | Days over the visit minutes "
        "| Visit minutes per day, median | Areas repeated, median | Closed-day visits "
        "| Latency median / max (ms) | Calls over 15 s | Completion tokens, median "
        "| JSON end closed | Explanations in Turkish | Naming a fee or time |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for model, rows in figures.items():
        times = latencies[model]
        valid = len(rows)

        def med(values: list[int]) -> str:
            return str(round(median(values))) if values else "-"

        per_day = (
            "/".join(med([r.visit_minutes[d] for r in rows]) for d in range(trip.day_count))
            if rows
            else "-"
        )
        print(
            f"| {model} | {valid}/{calls} "
            f"| {sum(r.budget == 'kept' for r in rows)}/{valid} "
            f"| {sum(r.budget == 'not checkable' for r in rows)} "
            f"| {sum(r.budget == 'over' for r in rows)} "
            f"| {med([r.fees_known for r in rows])} "
            f"| {med([r.fees_unknown for r in rows])} "
            f"| {med([r.interest_match for r in rows])}% "
            f"| {sum(r.days_over_visit_minutes for r in rows)} of {valid * trip.day_count} "
            f"| {per_day} "
            f"| {med([r.areas_repeated for r in rows])} "
            f"| {sum(r.closed_day_visits for r in rows)} "
            f"| {med(times)} / {max(times) if times else '-'} "
            f"| {sum(t > CALL_LIMIT_MS for t in times)} "
            f"| {med(completion_tokens[model])} "
            f"| {ends_closed[model]} "
            f"| {sum(r.turkish_explanations for r in rows)}/{sum(r.explanations for r in rows)} "
            f"| {sum(r.fee_or_time_words for r in rows)} |"
        )


# --- Edit parsing (--edit) ----------------------------------------------------------------------


class EditProbe:
    """Wraps `litellm.completion` to keep each raw answer for the fixtures (`None` = failed)."""

    def __init__(self) -> None:
        self.answers: list[str | None] = []
        self.errors: list[str] = []

    def completion(self, **kwargs: Any) -> Any:
        try:
            response = litellm.completion(**kwargs)
            self.answers.append(response.choices[0].message.content or "")
        except Exception as error:
            self.answers.append(None)
            code = getattr(error, "status_code", None)
            self.errors.append(type(error).__name__ + (f" (HTTP {code})" if code else ""))
            raise
        return response


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _load_edit_cases() -> Any:
    sys.path.insert(0, str(REPO_ROOT))
    from tests.unit.backend import edit_cases  # only in a repository checkout

    return edit_cases


def _expected(cases_module: Any, case: Any, language: str = "en") -> str:
    code = cases_module.result_code(case.expected)
    if not code.startswith("clarification"):
        return code
    options = {True: ", options", False: ", no options", None: ""}[case.options]
    name = "Turkish" if language == "tr" else "English"
    return f"clarification (any, {name}{options})"


def _short(model: str) -> str:
    return model.rsplit("/", 1)[-1]


def _median(values: list[int | None]) -> str:
    known = [v for v in values if v is not None]
    return str(round(median(known))) if known else "-"


def run_edit(args: argparse.Namespace) -> int:
    """Send the edit-parser sentences to the real models (WBS-6.1, FR-45, FR-46, FR-49)."""
    cases_module = _load_edit_cases()
    cases = [
        case
        for case in cases_module.REAL_MODEL_CASES
        if not args.cases or any(part in case.id for part in args.cases)
    ]
    if args.list_cases:
        for case in cases:
            print(f"{case.id}  expects {_expected(cases_module, case, args.language)}")
        return 0
    if not cases:
        print("no case matches --cases", file=sys.stderr)
        return 2

    models = args.models or list(EDIT_MODELS)
    keys = _api_keys(Settings())
    missing = {model.split("/", 1)[0] for model in models} - set(keys)
    if missing:
        print(f"set {', '.join(sorted(missing)).upper()}_API_KEY in .env first", file=sys.stderr)
        return 2
    effort = args.reasoning_effort or EDIT_REASONING_EFFORT
    language = args.language
    system = build_edit_messages(EditRequest(text="-"), cases_module.ROUTE, language=language)[0][
        "content"
    ]
    # the hash the replay test compares (#57 review); the Turkish prompt is pinned in
    # test_llm_language.py and has no recordings
    prompt = cases_module.prompt_hash() if language == "en" else _short_hash(system)
    print(
        f"edit parsing: {len(cases)} sentences x {len(models)} models, system prompt "
        f"{len(system)} characters (sha256 {prompt}), reasoning_effort={effort}, "
        f"language={language}"
    )
    print()

    today = date.today().isoformat()
    results: dict[tuple[str, str], tuple[bool, str, int, int]] = {}
    calls: dict[str, list[LLMCallRecord]] = {model: [] for model in models}
    recordings: dict[str, list[Any]] = {model: [] for model in models}
    first = True
    for case in cases:
        for model in models:
            if not first:
                time.sleep(args.pause)
            first = False
            probe = EditProbe()
            records: list[LLMCallRecord] = []
            client = LLMClient(
                (model,),
                records.extend,
                api_keys=keys,
                completion=probe.completion,
                timeout=args.timeout,
                reasoning_effort=effort,
            )
            result = parse_edit(
                EditRequest(text=case.text, clarification=case.clarification),
                case.route,
                client=client,
                find_places=cases_module.FakeSearch(),
                language=language,
            )
            ok = cases_module.case_matches(case, result, language)
            code = cases_module.result_code(result)
            latency = sum(r.latency_ms for r in records)
            calls[model].extend(records)
            results[(case.id, model)] = (ok, code, len(records), latency)
            outcomes = ",".join(r.outcome for r in records)
            fields = [] if ok else cases_module.case_differences(case, result, language)
            detail = f" differs in {','.join(fields)}" if fields else ""
            errors = f" {'; '.join(probe.errors)}" if probe.errors else ""
            print(
                f"{'OK  ' if ok else 'MISS'} {_short(model)} {case.id}: {code} [{outcomes}] "
                f"{latency} ms, completion tokens "
                f"{'/'.join(str(r.completion_tokens) for r in records)}{detail}{errors}"
            )
            if None not in probe.answers:
                recordings[model].append(
                    cases_module.Recording(
                        case.id, case.text, probe.answers, ok, recorded=today, prompt=prompt
                    )
                )

    print()
    print(
        "| Model | Matched | Valid at first answer | Invalid answers | Failed calls "
        "| Latency per call, median / max (ms) | Tokens per call, median prompt / completion |"
    )
    print("|---|---|---|---|---|---|---|")
    for model in models:
        mine = [results[(case.id, model)] for case in cases]
        records = calls[model]
        latencies = [r.latency_ms for r in records] or [0]
        print(
            f"| {model} | {sum(r[0] for r in mine)}/{len(cases)} "
            f"| {sum(r[2] == 1 for r in mine)}/{len(cases)} "
            f"| {sum(r.outcome == 'invalid_output' for r in records)} "
            f"| {sum(r.outcome not in ('ok', 'invalid_output') for r in records)} "
            f"| {round(median(latencies))} / {max(latencies)} "
            f"| {_median([r.prompt_tokens for r in records])} / "
            f"{_median([r.completion_tokens for r in records])} |"
        )

    print()
    print("| Sentence (case) | Expected | " + " | ".join(map(_short, models)) + " |")
    print("|---|---|" + "---|" * len(models))
    for case in cases:
        cells = []
        for model in models:
            ok, code, attempts, latency = results[(case.id, model)]
            retries = f", {attempts} calls" if attempts != 1 else ""
            cells.append(f"{'ok' if ok else 'MISS ' + code} ({latency} ms{retries})")
        expected = _expected(cases_module, case, language)
        print(f"| {case.id} | {expected} | " + " | ".join(cells) + " |")

    if args.save_fixtures:
        for model in models:
            path = cases_module.fixture_path(model)
            cases_module.save_recordings(path, model, recordings[model])
            skipped = len(cases) - len(recordings[model])
            note = f", {skipped} with a failed call not saved" if skipped else ""
            saved = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
            print(f"saved {len(recordings[model])} recordings to {saved}{note}")

    return 0 if all(ok for ok, *_ in results.values()) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--models", nargs="+", help="default: ROUTE_MODELS, or EDIT_MODELS with --edit"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="seconds per call; higher than BR-12's 15 s so the real latency is measured",
    )
    parser.add_argument("--pause", type=float, default=5.0, help="seconds between calls")
    parser.add_argument(
        "--runs", type=int, default=1, help="calls per model (each one costs a request)"
    )
    parser.add_argument(
        "--reasoning-effort",
        choices=["minimal", "low", "medium", "high"],
        help="passed to LiteLLM as reasoning_effort (default: the client's, "
        f"{ROUTE_REASONING_EFFORT} for routes and {EDIT_REASONING_EFFORT} for edits)",
    )
    parser.add_argument(
        "--tiny", action="store_true", help="send a one-line JSON request instead of the route"
    )
    parser.add_argument(
        "--no-json-mode", action="store_true", help="do not send response_format=json_object"
    )
    parser.add_argument(
        "--json-schema",
        action="store_true",
        help="route only: structured output with LLMRoute's JSON schema instead of JSON mode",
    )
    parser.add_argument(
        "--dump-prompt",
        type=Path,
        metavar="FILE",
        help="write the route prompt to FILE and stop (for pasting into AI Studio)",
    )
    parser.add_argument(
        "--required",
        type=int,
        default=0,
        metavar="N",
        help=f"route only: send N (0 to {len(_REQUIRED_ORDER)}) candidates as required_ids (Q-83)",
    )
    parser.add_argument(
        "--hard",
        action="store_true",
        help="route only: send the 15 Dec trip with its 60 real candidates and fees (#189)",
    )
    parser.add_argument(
        "--edit", action="store_true", help="send the edit-parser sentences instead of a route"
    )
    parser.add_argument(
        "--cases", nargs="+", metavar="PART", help="with --edit: only cases whose ID contains PART"
    )
    parser.add_argument(
        "--list-cases", action="store_true", help="with --edit: list the cases and stop (no call)"
    )
    parser.add_argument(
        "--language",
        choices=LANGUAGES,
        default="en",
        help="the traveler's language (CR-05): of the explanations, or with --edit of the "
        "questions; questions are then checked for Turkish",
    )
    parser.add_argument(
        "--save-fixtures",
        action="store_true",
        help="with --edit: save the real answers for test_llm_edit_recorded.py",
    )
    args = parser.parse_args()
    if not 0 <= args.required <= len(_REQUIRED_ORDER) or (
        args.required and (args.edit or args.tiny)
    ):
        parser.error(f"--required takes 0 to {len(_REQUIRED_ORDER)}, for the route prompt only")
    if args.hard and (args.required or args.edit or args.tiny):
        parser.error("--hard is a route request of its own: not with --required, --edit, --tiny")
    if args.json_schema and (args.edit or args.tiny):
        parser.error("--json-schema is for the route prompt only")
    if args.json_schema and args.no_json_mode:
        parser.error("--json-schema replaces JSON mode: not with --no-json-mode")
    if args.save_fixtures and args.language != "en":
        parser.error("--save-fixtures records the English edit prompt only")
    if args.edit:
        return run_edit(args)
    request = route_request(args.hard, args.required)
    if args.language != "en":
        request = replace(request, trip=request.trip.model_copy(update={"language": args.language}))
    trip = request.trip
    args.models = args.models or list(ROUTE_MODELS)
    args.reasoning_effort = args.reasoning_effort or ROUTE_REASONING_EFFORT

    if args.dump_prompt:
        system, user = build_route_messages(trip, request.candidates)
        args.dump_prompt.write_text(
            f"=== System instructions ===\n{system['content']}\n\n"
            f"=== Prompt (user message) ===\n{user['content']}\n",
            encoding="utf-8",
        )
        print(f"wrote {args.dump_prompt}; no request was made")
        return 0

    keys = _api_keys(Settings())
    for provider in ("gemini", "groq"):
        print(f"{provider} key: {'set' if provider in keys else 'MISSING'}")
    missing = {model.split("/", 1)[0] for model in args.models} - set(keys)
    if missing:
        print(f"set {', '.join(sorted(missing)).upper()}_API_KEY in .env first", file=sys.stderr)
        return 2
    if args.tiny:
        messages = TINY_MESSAGES
        what = "tiny JSON request"
    else:
        messages = build_route_messages(trip, request.candidates)
        what = f"{request.name}, {trip.day_count} days, {len(request.candidates)} candidates"
        if trip.required_ids:
            what += f", {len(trip.required_ids)} required"
    print(
        f"request: {what}, {sum(len(m['content']) for m in messages)} prompt characters, "
        f"reasoning_effort={args.reasoning_effort}, "
        f"json_mode={'off' if args.no_json_mode else 'schema' if args.json_schema else 'on'}, "
        f"timeout={args.timeout:g} s"
    )
    if not args.tiny:
        cs = request.candidates
        matching = sum(_matches_interests(c, trip) for c in cs)
        print(
            f"baseline: {matching}/{len(cs)} candidates match the interests "
            f"({round(100 * matching / len(cs))}%), "
            f"{trip.day_visit_minutes} visit minutes a day for {trip.pace} pace, "
            f"entry budget {trip.entry_budget_try} TL, "
            f"{sum(c.fee_try is None for c in cs)} candidates with an unknown fee, "
            f"{len({c.area for c in cs})} areas, "
            f"{sum(_closed_on_a_trip_day(c, trip) for c in cs)} candidates closed on a trip day"
        )
    print()

    rows = []
    required_in: dict[str, list[int]] = {model: [] for model in args.models}
    figures: dict[str, list[RouteFigures]] = {model: [] for model in args.models}
    latencies: dict[str, list[int]] = {model: [] for model in args.models}
    ends_closed: dict[str, int] = dict.fromkeys(args.models, 0)
    completion_tokens: dict[str, list[int]] = {model: [] for model in args.models}
    calls = [model for model in args.models for _ in range(args.runs)]
    for index, model in enumerate(calls):
        if index:
            time.sleep(args.pause)
        probe = Probe(
            json_mode=not args.no_json_mode,
            json_schema=args.json_schema,
            check=None
            if args.tiny
            else partial(
                check_route_answer,
                candidate_ids=frozenset(c.place_id for c in request.candidates),
                day_count=trip.day_count,
            ),
        )
        client = LLMClient(
            (model,),
            probe.record,
            api_keys=keys,
            completion=probe.completion,
            timeout=args.timeout,
            reasoning_effort=args.reasoning_effort,
        )
        parse = probe.parse_tiny if args.tiny else probe.parse
        result = client.attempt("generate", messages, parse)
        [call] = probe.records or [None]
        details = ""
        if call is not None:
            latencies[model].append(call.latency_ms)
            if call.completion_tokens is not None:
                completion_tokens[model].append(call.completion_tokens)
        if result.status == "ok" and isinstance(result.value, LLMRoute):
            checked = check_route(result.value, request, trip.required_ids)
            figures[model].append(checked)
            details = checked.text
            if probe.end_closed:
                ends_closed[model] += 1
                details += " json_end_closed=yes"
            included = len(
                trip.required_ids & {s.place_id for d in result.value.days for s in d.stops}
            )
            required_in[model].append(included)
        elif result.status == "ok":
            details = "valid JSON object"
        elif result.status == "invalid_output":
            details = "validation: " + ", ".join(probe.validation[:5])
        elif probe.error_class:
            status = f" (HTTP {probe.status_code})" if probe.status_code else ""
            details = f"{probe.error_class}{status}"
        if probe.finish_reason:
            details += f" finish_reason={probe.finish_reason}"
        rows.append(
            (
                model,
                call.outcome if call else "no call",
                call.latency_ms if call else None,
                call.prompt_tokens if call else None,
                call.completion_tokens if call else None,
                details,
            )
        )
        print(f"{model}: {rows[-1][1]}, {rows[-1][2]} ms  {details}")

    print("\n| Model | Outcome | Latency (ms) | Prompt tokens | Completion tokens | Check |")
    print("|---|---|---|---|---|---|")
    for row in rows:
        print("| " + " | ".join("-" if v is None else str(v) for v in row) + " |")
    if not args.tiny:
        print_route_summary(request, figures, latencies, args.runs, ends_closed, completion_tokens)
    if trip.required_ids:
        # Q-83: share of the required places the valid answers included (should be 100%).
        print(
            f"\n| Model | Valid answers "
            f"| Required places included ({len(trip.required_ids)} each) |"
        )
        print("|---|---|---|")
        for model, counts in required_in.items():
            asked = len(counts) * len(trip.required_ids)
            share = f"{sum(counts)}/{asked} ({round(100 * sum(counts) / asked)}%)" if asked else "-"
            every = sum(n == len(trip.required_ids) for n in counts)
            print(f"| {model} | {len(counts)} | {share}, all of them in {every}/{len(counts)} |")
    return 0 if all(row[1] == "ok" for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
