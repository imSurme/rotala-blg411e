"""Natural-language edit parser and conversational assistant resolver (WBS-6.1, CR-16).

Turns a traveler's message into structured route changes (FR-45, CR-16), a grounded conversational
reply (with DB-verified suggested place IDs), a clarification question or a reply listing the
supported changes (FR-46). The LLM only writes down what was asked (`LLMEditAnswer`); this module
masks the request and chat history (NFR-15), asks again with the error at most twice (BR-12),
finds places by name, computes relative amounts and applies the edit cases of BR-13.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from typing import Annotated, Literal, Protocol, get_args

from pydantic import BaseModel, ConfigDict, Field

from app.core.clock import today_in_istanbul
from app.core.text import fold, joined
from app.geo.istanbul import is_in_istanbul
from app.llm.client import LLMClient
from app.llm.edit_prompts import (
    CandidateHint,
    ChatTurn,
    Clarification,
    EditRequest,
    EditRouteContext,
    RoutePlace,
    build_edit_messages,
    parse_edit_answer,
)
from app.llm.masking import mask_personal_data
from app.schemas.candidate import (
    DEFAULT_MIDDAY_BREAK_MINUTES,
    MAX_DAY_END_MINUTE,
    MAX_DAY_START_MINUTE,
    MAX_DINNER_MINUTE,
    MAX_LUNCH_MINUTE,
    MAX_MEAL_MINUTES,
    MAX_MIDDAY_BREAK_MINUTES,
    MAX_VISIT_OVERRIDE_MINUTES,
    MAX_WALKING_MINUTES,
    MIN_DAY_END_MINUTE,
    MIN_DAY_START_MINUTE,
    MIN_DAY_WINDOW_SPAN,
    MIN_DINNER_MINUTE,
    MIN_LUNCH_MINUTE,
    MIN_MEAL_GAP_MINUTES,
    MIN_MEAL_MINUTES,
    MIN_MIDDAY_BREAK_MINUTES,
    MIN_VISIT_OVERRIDE_MINUTES,
    CategoryWeight,
    DayHoursOverride,
    MealTimesOverride,
    TransitMode,
)
from app.schemas.llm_edit import (
    AccommodationWhen,
    AddPlace,
    ChangeType,
    EditChange,
    LLMEditAnswer,
    MovePlace,
    PositionHint,
    RemovePlace,
    ReplacePlace,
    SetAccommodationStop,
    SetBudget,
    SetBudgetLevel,
    SetCategoryWeight,
    SetDayCount,
    SetDayHours,
    SetMaxWalking,
    SetMealTimes,
    SetPace,
    SetStartDate,
    SetTransitModes,
    SetVisitDuration,
    SetVisitorType,
    SwapDays,
)
from app.schemas.llm_route import MAX_DAYS, PlaceId
from app.schemas.trip import BudgetLevel, CategoryCode, Language, Pace, TransportMode, VisitorType

__all__ = [
    "EDIT_PARSE_SECONDS",
    "MAX_ATTEMPTS",
    "SUPPORTED_CHANGES",
    "AccommodationEdit",
    "ChatTurn",
    "Clarification",
    "DaySwap",
    "EditAccepted",
    "EditClarification",
    "EditLookupArea",
    "EditNotice",
    "EditParseResult",
    "EditRejected",
    "EditReply",
    "EditRequest",
    "EditRouteContext",
    "EditUnavailable",
    "PlaceAddition",
    "PlaceLookup",
    "PlaceMatch",
    "PlaceMove",
    "PlaceReplacement",
    "RouteEdit",
    "RoutePlace",
    "VisitDurationEdit",
    "parse_edit",
]

MAX_ATTEMPTS = 3  # BR-12: the first answer and at most two retries with the error
EDIT_PARSE_SECONDS = 15.0  # Q-63
SUPPORTED_CHANGES: tuple[ChangeType, ...] = get_args(ChangeType)
PLACE_SEARCH_LIMIT = 50
PLACE_SEARCH_ALL = 100_000
PLACES_IN_QUESTION = 5
_MAX_FEEDBACK_CHARS = 1000
_DEFAULT_WEIGHT = 1
_WEIGHTS = {"none": 0, "default": 1, "more": 2}
MAX_BUDGET_TRY = Decimal("99999999.99")


# --- Place search (FR-52, WBS-7.1): the smallest interface the parser needs -------------------


class PlaceMatch(Protocol):
    @property
    def id(self) -> int: ...
    @property
    def name(self) -> str: ...
    @property
    def name_en(self) -> str | None: ...
    @property
    def district(self) -> str: ...


class PlaceLookup(Protocol):
    def __call__(self, text: str, *, limit: int) -> Sequence[PlaceMatch]: ...


# --- Result ---------------------------------------------------------------------------------------


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PlaceAddition(_Model):
    place_id: PlaceId
    day: int | None = Field(default=None, ge=1, le=MAX_DAYS)


class PlaceMove(_Model):
    place_id: PlaceId
    target_day: int = Field(ge=1, le=MAX_DAYS)
    position: PositionHint | None = None


class DaySwap(_Model):
    day_a: int = Field(ge=1, le=MAX_DAYS)
    day_b: int = Field(ge=1, le=MAX_DAYS)


class PlaceReplacement(_Model):
    remove_place_id: PlaceId
    add_place_id: PlaceId
    category: CategoryCode | None = None
    indoor: bool | None = None


class AccommodationEdit(_Model):
    enabled: bool
    when: AccommodationWhen = "end"
    day: int | None = Field(default=None, ge=1, le=MAX_DAYS)
    minutes: int = Field(default=0, ge=0, le=MAX_MIDDAY_BREAK_MINUTES)


class VisitDurationEdit(_Model):
    place_id: PlaceId
    minutes: int = Field(ge=MIN_VISIT_OVERRIDE_MINUTES, le=MAX_VISIT_OVERRIDE_MINUTES)


class RouteEdit(_Model):
    """The changes of one request with absolute values; only the fields that change are set."""

    budget_try: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)] | None = None
    day_count: int | None = Field(default=None, ge=1, le=MAX_DAYS)
    category_weights: dict[CategoryCode, CategoryWeight] = Field(default_factory=dict)
    max_walking_minutes: int | None = Field(default=None, ge=0, le=MAX_WALKING_MINUTES)
    add_places: list[PlaceAddition] = Field(default_factory=list)
    remove_place_ids: list[PlaceId] = Field(default_factory=list)
    move_places: list[PlaceMove] = Field(default_factory=list)
    swap_days: list[DaySwap] = Field(default_factory=list)
    replace_places: list[PlaceReplacement] = Field(default_factory=list)
    pace: Pace | None = None
    budget_level: BudgetLevel | None = None
    accommodation_edits: list[AccommodationEdit] = Field(default_factory=list)
    day_start_minute: int | None = Field(
        default=None, ge=MIN_DAY_START_MINUTE, le=MAX_DAY_START_MINUTE
    )
    day_end_minute: int | None = Field(default=None, ge=MIN_DAY_END_MINUTE, le=MAX_DAY_END_MINUTE)
    day_hours_overrides: dict[int, DayHoursOverride] = Field(default_factory=dict)
    visit_durations: list[VisitDurationEdit] = Field(default_factory=list)
    visitor_type: VisitorType | None = None
    start_date: date | None = None
    transport_mode: TransportMode | None = None
    transit_modes: list[TransitMode] | None = None
    lunch_minute: int | None = Field(default=None, ge=MIN_LUNCH_MINUTE, le=MAX_LUNCH_MINUTE)
    dinner_minute: int | None = Field(default=None, ge=MIN_DINNER_MINUTE, le=MAX_DINNER_MINUTE)
    meal_minutes: int | None = Field(default=None, ge=MIN_MEAL_MINUTES, le=MAX_MEAL_MINUTES)
    meal_times_overrides: dict[int, MealTimesOverride] = Field(default_factory=dict)


class EditNotice(_Model):
    """A part of the request that changes nothing; the reply says so (BR-13, CR-16)."""

    code: Literal[
        "walking_limit_ignored",
        "place_already_in_route",
        "place_not_in_route",
        "place_already_on_day",
        "same_day_swap_ignored",
        "no_accommodation",
        "no_replacement_found",
        "day_hours_out_of_range",
        "visit_duration_out_of_range",
        "start_date_in_past",
        "meal_times_out_of_range",
    ]
    minutes: int | None = None
    place_id: int | None = None
    place_name: str | None = None
    day: int | None = None


class EditAccepted(_Model):
    status: Literal["accepted"] = "accepted"
    edit: RouteEdit
    notices: list[EditNotice] = Field(default_factory=list)
    reply: str | None = None


class EditReply(_Model):
    """A grounded conversational reply that leaves the route unchanged (CR-16, NFR-27)."""

    status: Literal["reply"] = "reply"
    reply: str
    suggested_place_ids: list[PlaceId] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)


class EditClarification(_Model):
    """The route stays unchanged; the frontend shows the question and sends it back with the
    traveler's answer and the original request (FR-46, UC-05 A1, BR-13).
    """

    status: Literal["clarification"] = "clarification"
    reason: Literal[
        "llm",
        "ambiguous_place",
        "contradiction",
        "all_interests_excluded",
        "category_level",
        "day_out_of_range",
        "budget_not_positive",
        "budget_too_high",
    ]
    question: str
    options: list[str] = Field(default_factory=list)


class EditRejected(_Model):
    status: Literal["rejected"] = "rejected"
    reason: Literal[
        "unsupported", "not_understood", "unknown_place", "ambiguous_place", "days_out_of_range"
    ]
    place_name: str | None = None
    supported_changes: tuple[ChangeType, ...] = SUPPORTED_CHANGES


class EditLookupArea(_Model):
    """1-hop agentic PostGIS search around an arbitrary Istanbul landmark/hub (CR-16)."""

    status: Literal["lookup_area"] = "lookup_area"
    area_name: str
    lat: float
    lon: float


class EditUnavailable(_Model):
    status: Literal["unavailable"] = "unavailable"


EditParseResult = Annotated[
    EditAccepted | EditReply | EditClarification | EditLookupArea | EditRejected | EditUnavailable,
    Field(discriminator="status"),
]


# --- Parsing --------------------------------------------------------------------------------------


def parse_edit(
    request: EditRequest,
    route: EditRouteContext,
    *,
    client: LLMClient,
    find_places: PlaceLookup,
    deadline: float | None = None,
    language: Language = "en",
    max_attempts: int = MAX_ATTEMPTS,
) -> EditParseResult:
    """Turn a chat/edit message into structured route changes or a grounded reply.

    `max_attempts` is what is left of BR-12's three attempts for this text edit (Q-88): a
    second parse after a `lookup_area` hop gets only the rest.

    Implements FR-45, FR-46, FR-49 (CR-05, CR-16), BR-12, BR-13, NFR-14, NFR-15 (e-mail
    addresses and phone numbers masked in text, clarification and chat history before every call)
    and NFR-27 (all place IDs validated against the route and DB candidates).
    """
    messages = build_edit_messages(_masked(request), route, language=language)
    route_ids = {p.place_id for p in route.places}
    candidate_ids = {c.place_id for c in route.candidates}
    parse = partial(
        parse_edit_answer,
        route_place_ids=route_ids,
        candidate_place_ids=candidate_ids,
    )
    for _ in range(max_attempts):
        result = client.attempt("edit_parse", messages, parse, deadline=deadline)
        if result.status == "no_provider":
            return EditUnavailable()
        if result.status == "ok" and result.value is not None:
            return _interpret(result.value, route, find_places, _WORDINGS[language])
        messages = [
            *messages,
            {"role": "assistant", "content": result.raw_text or ""},
            {"role": "user", "content": _feedback(result.error or "")},
        ]
    return EditRejected(reason="not_understood")


def _masked(request: EditRequest) -> EditRequest:
    clarification = request.clarification
    masked_history = [
        ChatTurn.model_construct(role=turn.role, text=mask_personal_data(turn.text))
        for turn in request.history
    ]
    return EditRequest.model_construct(
        text=mask_personal_data(request.text),
        clarification=None
        if clarification is None
        else Clarification.model_construct(
            original_request=mask_personal_data(clarification.original_request),
            question=mask_personal_data(clarification.question),
        ),
        history=masked_history,
    )


def _feedback(error: str) -> str:
    return (
        f"Your answer was not valid: {error[:_MAX_FEEDBACK_CHARS]}\n"
        "Answer again with JSON only, in one of the formats given."
    )


def _interpret(
    answer: LLMEditAnswer, route: EditRouteContext, find_places: PlaceLookup, wording: "_Wording"
) -> EditParseResult:
    if answer.kind == "unsupported":
        return EditRejected(reason="unsupported")
    if answer.kind == "lookup_area":
        if answer.area_name is None or answer.lat is None or answer.lon is None:
            return EditRejected(reason="not_understood")
        if not is_in_istanbul(answer.lat, answer.lon):
            return EditRejected(reason="unknown_place", place_name=answer.area_name)
        return EditLookupArea(area_name=answer.area_name, lat=answer.lat, lon=answer.lon)
    if answer.kind == "clarify" and answer.question is not None:
        return EditClarification(reason="llm", question=answer.question, options=answer.options)
    if answer.kind == "reply" and answer.reply is not None:
        candidate_ids = {c.place_id for c in route.candidates}
        verified = [
            pid for pid in dict.fromkeys(answer.suggested_place_ids) if pid in candidate_ids
        ]
        return EditReply(
            reply=answer.reply,
            suggested_place_ids=verified,
            options=list(answer.options),
        )
    try:
        resolved = _Resolver(route, find_places, wording).resolve(answer.changes)
        return resolved.model_copy(update={"reply": answer.reply})
    except _NoChangeError as stop:
        return stop.result


class _NoChangeError(Exception):
    def __init__(self, result: EditClarification | EditRejected) -> None:
        super().__init__(result.status)
        self.result = result


def _clarify(reason: str, question: str, options: Sequence[str] = ()) -> _NoChangeError:
    clarification = EditClarification(reason=reason, question=question, options=list(options))  # type: ignore[arg-type]
    return _NoChangeError(clarification)


def _amount(amount: Decimal) -> str:
    return f"{amount:.0f}" if amount == amount.to_integral_value() else f"{amount:.2f}"


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


def _turkish_capitalized(text: str) -> str:
    return {"i": "İ", "ı": "I"}.get(text[:1], text[:1].upper()) + text[1:]


@dataclass(frozen=True)
class _Wording:
    plural: Mapping[CategoryCode, str]
    singular: Mapping[CategoryCode, str]
    capitalized: Callable[[str], str]
    budget_question: str
    budget_too_high: str
    leave_out: str
    yes_no: tuple[str, str]
    which_place: str
    contradiction: str
    budget: str
    day_count: str
    walking_limit: str
    pace: str
    budget_level: str
    day_start: str
    day_end: str
    visit_duration_of: str
    visitor_type: str
    start_date: str
    transit_modes: str
    lunch_time: str
    dinner_time: str
    meal_minutes: str
    day_of: str
    day_out_of_range: str
    move_day_out_of_range: str
    swap_day_out_of_range: str
    accommodation_day_out_of_range: str
    schedule_day_out_of_range: str
    all_excluded: str
    adds_and_removes: str
    add_option: str
    remove_option: str
    days_option: Callable[[int], str]
    walking_option: Callable[[int], str]
    duration_option: Callable[[int], str]
    day_option: str
    weight_options: tuple[str, str, str]
    pace_labels: Mapping[Pace, str]
    budget_level_labels: Mapping[BudgetLevel, str]
    visitor_type_labels: Mapping[VisitorType, str]
    transit_mode_labels: Mapping[TransitMode, str]
    all_transit_modes: str

    def label(self, category: CategoryCode) -> str:
        return self.plural[category]

    def weight_option(self, category: CategoryCode) -> Callable[[int], str]:
        label, one = self.plural[category], self.singular[category]
        values = {
            "label": label,
            "Label": self.capitalized(label),
            "one": one,
            "One": self.capitalized(one),
        }
        texts = [template.format(**values) for template in self.weight_options]
        return lambda weight: texts[weight] if 0 <= weight < len(texts) else texts[-1]


def _english_days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def _english_minutes(minutes: int) -> str:
    return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"


def _turkish_minutes(minutes: int) -> str:
    return f"{minutes} dakika"


def _parse_clock_minute(text: str) -> int:
    hour_str, minute_str = text.split(":")
    return int(hour_str) * 60 + int(minute_str)


def _format_clock_minute(minute: int) -> str:
    hours, mins = divmod(minute, 60)
    return f"{hours:02d}:{mins:02d}"


def _normalize_transit_modes(modes: Sequence[TransitMode]) -> tuple[TransitMode, ...]:
    """Deduplicate and clean redundant/contradictory transit mode lists (CR-16).

    - `"RAIL"` is a superset of `"SUBWAY"`, `"LIGHT_RAIL"` and `"TRAIN"`. If the LLM tried to
      exclude metro by listing everything except `"SUBWAY"` (leaving `"RAIL"` and `"TRAIN"` in),
      drop `"RAIL"` and `"TRAIN"` so metro/Marmaray are genuinely excluded.
    - If `"RAIL"` is mixed with `"SUBWAY"`, drop the redundant subtypes.
    - In Istanbul `"SUBWAY"` already includes Marmaray/trains, so drop redundant `"TRAIN"` when
      `"SUBWAY"` is present.
    """
    unique = list(dict.fromkeys(modes))
    if "RAIL" in unique:
        if "SUBWAY" not in unique and ("LIGHT_RAIL" in unique or "TRAIN" in unique):
            unique = [m for m in unique if m not in ("RAIL", "TRAIN")]
        else:
            unique = [m for m in unique if m not in ("SUBWAY", "LIGHT_RAIL", "TRAIN")]
    elif "SUBWAY" in unique and "TRAIN" in unique:
        unique = [m for m in unique if m != "TRAIN"]
    return tuple(unique)


def _english_walking(minutes: int) -> str:
    if minutes == 0:
        return "No walking"
    return _english_minutes(minutes)


def _turkish_walking(minutes: int) -> str:
    return "Yürüme olmasın" if minutes == 0 else _turkish_minutes(minutes)


_ENGLISH_LABELS: dict[CategoryCode, str] = {
    "museum": "museums",
    "palace": "palaces",
    "historic": "historic places",
    "place_of_worship": "places of worship",
    "viewpoint": "viewpoints",
    "park": "parks",
    "market": "markets",
    "attraction": "attractions",
}
_BUDGET_QUESTION = "What should the new total budget be?"
_ENGLISH = _Wording(
    plural=_ENGLISH_LABELS,
    singular=_ENGLISH_LABELS,
    capitalized=_capitalized,
    budget_question=_BUDGET_QUESTION,
    budget_too_high="The budget can be at most {maximum} TL. " + _BUDGET_QUESTION,
    leave_out="Should I leave out {label} completely?",
    yes_no=("Yes", "No"),
    which_place="Which place do you mean: {places}? Please name the district.",
    contradiction="Your request gives different values for {what}. Which one do you want?",
    budget="the budget",
    day_count="the number of days",
    walking_limit="the walking limit",
    pace="the pace",
    budget_level="the budget level",
    day_start="the day start time",
    day_end="the day end time",
    visit_duration_of="the visit duration for {place}",
    visitor_type="the visitor type",
    start_date="the start date",
    transit_modes="the public transport modes",
    lunch_time="the lunch time",
    dinner_time="the dinner time",
    meal_minutes="the meal duration",
    day_of="the day of {place}",
    day_out_of_range="The trip has {days} days. Which day should {place} be added to?",
    move_day_out_of_range="The trip has {days} days. Which day should {place} move to?",
    swap_day_out_of_range="The trip has {days} days. Which two days should be swapped?",
    accommodation_day_out_of_range=(
        "The trip has {days} days. Which day should include the return to your accommodation?"
    ),
    schedule_day_out_of_range="The trip has {days} days. Which day should be updated?",
    all_excluded=(
        "This leaves out all your interests ({interests}). Which kinds of places should the "
        "route include?"
    ),
    adds_and_removes="Your request both adds and removes {place}. Which one do you want?",
    add_option="Add {place}",
    remove_option="Remove {place}",
    days_option=_english_days,
    walking_option=_english_walking,
    duration_option=_english_minutes,
    day_option="Day {day}",
    weight_options=("No {label}", "{Label} as usual", "More {label}"),
    pace_labels={"relaxed": "Relaxed", "normal": "Normal", "intensive": "Intensive"},
    budget_level_labels={"economy": "Economy", "mid_range": "Mid-range", "high": "High"},
    visitor_type_labels={"foreign": "Foreign visitor", "citizen": "Turkish citizen"},
    transit_mode_labels={
        "SUBWAY": "Metro",
        "LIGHT_RAIL": "Tram",
        "TRAIN": "Train",
        "RAIL": "Rail (metro, tram, train)",
        "BUS": "Bus",
        "FERRY": "Ferry",
    },
    all_transit_modes="All transit modes",
)
_TURKISH_LABELS: dict[CategoryCode, str] = {
    "museum": "müzeler",
    "palace": "saraylar",
    "historic": "tarihî yerler",
    "place_of_worship": "ibadethaneler",
    "viewpoint": "manzara noktaları",
    "park": "parklar",
    "market": "çarşılar",
    "attraction": "diğer gezi yerleri",
}
_TURKISH_SINGULAR: dict[CategoryCode, str] = {
    "museum": "müze",
    "palace": "saray",
    "historic": "tarihî yer",
    "place_of_worship": "ibadethane",
    "viewpoint": "manzara noktası",
    "park": "park",
    "market": "çarşı",
    "attraction": "gezi yeri",
}
_TURKISH_BUDGET_QUESTION = "Yeni toplam bütçe ne kadar olsun?"
_TURKISH = _Wording(
    plural=_TURKISH_LABELS,
    singular=_TURKISH_SINGULAR,
    capitalized=_turkish_capitalized,
    budget_question=_TURKISH_BUDGET_QUESTION,
    budget_too_high="Bütçe en fazla {maximum} TL olabilir. " + _TURKISH_BUDGET_QUESTION,
    leave_out="{Label} tamamen çıkarılsın mı?",
    yes_no=("Evet", "Hayır"),
    which_place="Hangi yeri kastediyorsun: {places}? Lütfen ilçeyi yaz.",
    contradiction="İsteğinde {what} için farklı değerler var. Hangisini istiyorsun?",
    budget="bütçe",
    day_count="gün sayısı",
    walking_limit="yürüme sınırı",
    pace="tempo",
    budget_level="bütçe düzeyi",
    day_start="gün başlangıç saati",
    day_end="gün bitiş saati",
    visit_duration_of="{place} için ziyaret süresi",
    visitor_type="ziyaretçi tipi",
    start_date="başlangıç tarihi",
    transit_modes="toplu taşıma araçları",
    lunch_time="öğle yemeği saati",
    dinner_time="akşam yemeği saati",
    meal_minutes="yemek molası süresi",
    day_of="{place} eklenecek gün",
    day_out_of_range="Gezi {days} gün. {place} hangi güne eklensin?",
    move_day_out_of_range="Gezi {days} gün. {place} hangi güne taşınsın?",
    swap_day_out_of_range="Gezi {days} gün. Hangi iki gün yer değiştirsin?",
    accommodation_day_out_of_range="Gezi {days} gün. Otele dönüş hangi güne eklensin?",
    schedule_day_out_of_range="Gezi {days} gün. Hangi gün güncellensin?",
    all_excluded=(
        "Bu istek tüm ilgi alanlarını dışarıda bırakıyor ({interests}). Rotada hangi tür yerler "
        "olsun?"
    ),
    adds_and_removes="İsteğin {place} için hem ekleme hem çıkarma istiyor. Hangisini istiyorsun?",
    add_option="{place} eklensin",
    remove_option="{place} çıkarılsın",
    days_option=lambda count: f"{count} gün",
    walking_option=_turkish_walking,
    duration_option=_turkish_minutes,
    day_option="{day}. gün",
    weight_options=("{One} olmasın", "{Label} her zamanki gibi", "Daha çok {one}"),
    pace_labels={"relaxed": "Rahat", "normal": "Normal", "intensive": "Yoğun"},
    budget_level_labels={"economy": "Ekonomik", "mid_range": "Orta", "high": "Yüksek"},
    visitor_type_labels={"foreign": "Yabancı ziyaretçi", "citizen": "T.C. vatandaşı"},
    transit_mode_labels={
        "SUBWAY": "Metro",
        "LIGHT_RAIL": "Tramvay",
        "TRAIN": "Tren",
        "RAIL": "Raylı sistem",
        "BUS": "Otobüs",
        "FERRY": "Vapur",
    },
    all_transit_modes="Tüm toplu taşıma araçları",
)
_WORDINGS: dict[Language, _Wording] = {"en": _ENGLISH, "tr": _TURKISH}


def _budget_option(amount: Decimal) -> str:
    return f"{_amount(amount)} TL"


class _Named(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def name_en(self) -> str | None: ...
    @property
    def district(self) -> str: ...


def _names(place: _Named) -> set[str]:
    return {folded for n in (place.name, place.name_en) if n and (folded := fold(n))}


def _spellings(place: _Named) -> set[str]:
    """The names, and each of them as one word: the place data has "Kapalı Çarşı", and most people
    write "Kapalıçarşı" (Q-99)."""
    names = _names(place)
    return names | {joined(name) for name in names}


def _called[P: _Named](name: str, places: Sequence[P]) -> list[P]:
    """The places with this name or, without one, those whose name differs only in its spaces."""
    wanted = fold(name)
    return [p for p in places if wanted in _names(p)] or [
        p for p in places if joined(wanted) in _spellings(p)
    ]


def _place_label(place: _Named) -> str:
    return f"{place.name} ({place.district})"


def _distinct_labels(places: Sequence[_Named]) -> list[str]:
    labels: dict[str, str] = {}
    for place in places:
        labels.setdefault(fold(_place_label(place)), _place_label(place))
    return list(labels.values())


def _district_matches(district: str | None, place_district: str) -> bool:
    if not district:
        return True
    wanted = fold(district)
    return bool(wanted) and wanted in fold(place_district)


def _in_district[P: _Named](places: Sequence[P], district: str | None) -> list[P]:
    return [p for p in places if _district_matches(district, p.district)]


def _with_suffix(text: str, name: str) -> bool:
    return text.startswith(name) and " " not in text[len(name) :]


def _beginning_of(text: str, name: str) -> bool:
    return name.startswith(text) and name[len(text) :][:1] in ("", " ")


def _shortened_or_with_suffix(text: str, name: str) -> bool:
    return _beginning_of(text, name) or _with_suffix(text, name)


def _shortened_or_with_suffix_joined(text: str, name: str) -> bool:
    """The same without looking at the spaces: "sultan ahmet" begins "sultanahmet camii", and
    "silivri kapiyi" is "silivrikapi" with a suffix (Q-99). A suffix is shorter than the last word
    typed; a whole word more is another name."""
    typed, whole, words = joined(text), joined(name), name.split(" ")
    if any("".join(words[:count]) == typed for count in range(1, len(words) + 1)):
        return True
    return typed.startswith(whole) and len(typed) - len(whole) < len(text.rsplit(" ", 1)[-1])


def _named_places[P: _Named](name: str, places: Sequence[P]) -> list[P]:
    """The places a name means: by the whole name, else by its beginning or the name with a Turkish
    suffix. Each time, a name as written comes before one with other spaces (Q-99)."""
    wanted = fold(name)

    def matching(matches: Callable[[str, str], bool]) -> list[P]:
        return [p for p in places if any(matches(wanted, n) for n in _names(p))]

    return (
        _called(name, places)
        or matching(_shortened_or_with_suffix)
        or matching(_shortened_or_with_suffix_joined)
    )


@dataclass(frozen=True)
class _Addition:
    place_id: int
    day: int | None
    place_name: str
    names: frozenset[str]  # each as one word, because the spaces may differ (Q-99)
    district: str


@dataclass(frozen=True)
class _Move:
    place_id: int
    current_day: int
    target_day: int
    position: PositionHint | None
    place_name: str


@dataclass(frozen=True)
class _Replacement:
    remove_place_id: int
    add_place_id: int
    category: CategoryCode | None
    indoor: bool | None


class _Resolver:
    """Resolves the LLM's changes against the route, grounded candidates and place search."""

    def __init__(
        self, route: EditRouteContext, find_places: PlaceLookup, wording: _Wording = _ENGLISH
    ) -> None:
        self.route = route
        self.find_places = find_places
        self.wording = wording
        self.budgets: list[Decimal] = []
        self.day_counts: list[int] = []
        self.walking: list[int] = []
        self.paces: list[Pace] = []
        self.budget_levels: list[BudgetLevel] = []
        self.weights: dict[CategoryCode, list[int]] = {}
        self.additions: list[_Addition] = []
        self.removals: list[tuple[int, str]] = []
        self.moves: list[_Move] = []
        self.swaps: list[tuple[int, int]] = []
        self.replacements: list[_Replacement] = []
        self.accommodation_requests: list[SetAccommodationStop] = []
        self.day_starts: list[int] = []
        self.day_ends: list[int] = []
        self.day_hours_by_day: dict[int, tuple[list[int], list[int]]] = {}
        self.visit_durations: dict[int, list[int]] = {}
        self.visit_duration_names: dict[int, str] = {}
        self.visitor_types: list[VisitorType] = []
        self.start_dates: list[date] = []
        self.transport_modes: list[TransportMode] = []
        self.transit_modes: list[tuple[TransitMode, ...]] = []
        self.lunch_minutes: list[int] = []
        self.dinner_minutes: list[int] = []
        self.meal_lengths: list[int] = []
        self.meal_times_by_day: dict[int, tuple[list[int], list[int], list[int]]] = {}
        self.not_in_route: list[tuple[str, str | None]] = []
        self.extra_notices: list[EditNotice] = []
        self._claimed_candidates: set[int] = set()

    def resolve(self, changes: Sequence[EditChange]) -> EditAccepted:
        for change in changes:
            match change:
                case SetBudget():
                    self._budget(change)
                case SetDayCount():
                    self._day_count(change)
                case SetMaxWalking():
                    self.walking.append(change.minutes)
                case SetCategoryWeight():
                    self._weight(change)
                case AddPlace():
                    self._add(change)
                case RemovePlace():
                    self._remove(change)
                case MovePlace():
                    self._move(change)
                case SwapDays():
                    self.swaps.append((change.day_a, change.day_b))
                case ReplacePlace():
                    self._replace(change)
                case SetPace():
                    self.paces.append(change.pace)
                case SetBudgetLevel():
                    self.budget_levels.append(change.budget_level)
                case SetAccommodationStop():
                    self.accommodation_requests.append(change)
                case SetDayHours():
                    self._day_hours(change)
                case SetVisitDuration():
                    self._visit_duration(change)
                case SetVisitorType():
                    self.visitor_types.append(change.visitor_type)
                case SetStartDate():
                    self._start_date(change)
                case SetTransitModes():
                    deduped = _normalize_transit_modes(change.modes)
                    self.transit_modes.append(deduped)
                    if change.transport_mode is not None:
                        self.transport_modes.append(change.transport_mode)
                    elif deduped:
                        # Picking specific public transport modes implies transit planning.
                        self.transport_modes.append("transit")
                case SetMealTimes():
                    self._meal_times(change)
        return self._build()

    # Each change on its own -------------------------------------------------------------------

    def _budget(self, change: SetBudget) -> None:
        if change.amount_try is not None:
            amount = change.amount_try
        else:
            amount = self.route.budget_try + (change.change_try or Decimal(0))
        if amount <= 0:
            raise _clarify("budget_not_positive", self.wording.budget_question)
        if amount > MAX_BUDGET_TRY:
            raise _clarify(
                "budget_too_high",
                self.wording.budget_too_high.format(maximum=_amount(MAX_BUDGET_TRY)),
            )
        self.budgets.append(amount)

    def _day_count(self, change: SetDayCount) -> None:
        count = (
            change.days if change.days is not None else self.route.day_count + (change.change or 0)
        )
        if not 1 <= count <= MAX_DAYS:
            raise _NoChangeError(EditRejected(reason="days_out_of_range"))
        self.day_counts.append(count)

    def _weight(self, change: SetCategoryWeight) -> None:
        if change.level == "less":
            current = self.route.constraints.category_weights.get(change.category, _DEFAULT_WEIGHT)
            if current <= _DEFAULT_WEIGHT:
                label = self.wording.label(change.category)
                raise _clarify(
                    "category_level",
                    self.wording.leave_out.format(
                        label=label, Label=self.wording.capitalized(label)
                    ),
                    self.wording.yes_no,
                )
            value = _DEFAULT_WEIGHT
        else:
            value = _WEIGHTS[change.level]
        self.weights.setdefault(change.category, []).append(value)

    def _resolve_target_place(
        self, name: str, district: str | None, place_id: int | None
    ) -> tuple[_Named, int]:
        """Resolve an added or replacement-target place from route, candidates or DB search."""
        in_route = [p for p in self.route.places if p.place_id == place_id]
        in_route = _in_district(in_route, district)
        if _named_places(name, in_route):
            return in_route[0], in_route[0].place_id
        in_candidates = [c for c in self.route.candidates if c.place_id == place_id]
        in_candidates = _in_district(in_candidates, district)
        if _named_places(name, in_candidates):
            return in_candidates[0], in_candidates[0].place_id
        matches = self._search(name, district)
        if not matches:
            raise _NoChangeError(EditRejected(reason="unknown_place", place_name=name))
        if len(matches) > 1:
            raise self._ambiguous(matches, name, self.wording)
        return matches[0], matches[0].id

    def _add(self, change: AddPlace) -> None:
        place, place_id = self._resolve_target_place(
            change.place_name, change.district, change.place_id
        )
        self.additions.append(
            _Addition(
                place_id,
                change.day,
                change.place_name,
                frozenset(joined(name) for name in {fold(change.place_name), *_names(place)}),
                place.district,
            )
        )

    def _find_route_place(self, name: str, district: str | None) -> RoutePlace | None:
        places = _in_district(self.route.places, district)
        matches = _named_places(name, places)
        if not matches:
            return None
        if len(matches) > 1:
            raise self._ambiguous(matches, name, self.wording)
        return matches[0]

    def _remove(self, change: RemovePlace) -> None:
        found = self._find_route_place(change.place_name, change.district)
        if found is None:
            self.not_in_route.append((change.place_name, change.district))
        else:
            self.removals.append((found.place_id, change.place_name))

    def _move(self, change: MovePlace) -> None:
        found = self._find_route_place(change.place_name, change.district)
        if found is None:
            self.not_in_route.append((change.place_name, change.district))
            return
        self.moves.append(
            _Move(
                place_id=found.place_id,
                current_day=found.day,
                target_day=change.target_day,
                position=change.position,
                place_name=found.name,
            )
        )

    def _pick_candidate(
        self, *, category: CategoryCode | None, indoor: bool | None, exclude_ids: set[int]
    ) -> CandidateHint | None:
        pool = [c for c in self.route.candidates if c.place_id not in exclude_ids]
        if category is not None:
            cat_pool = [c for c in pool if c.category == category]
            if cat_pool:
                pool = cat_pool
            else:
                return None
        if indoor is not None:
            ind_pool = [c for c in pool if c.indoor is indoor]
            if ind_pool:
                pool = ind_pool
            else:
                return None
        return pool[0] if pool else None

    def _replace(self, change: ReplacePlace) -> None:
        found = self._find_route_place(change.remove_place_name, change.remove_district)
        if found is None:
            self.not_in_route.append((change.remove_place_name, change.remove_district))
            return
        route_ids = {p.place_id for p in self.route.places}
        if change.add_place_name is not None:
            _, add_id = self._resolve_target_place(
                change.add_place_name, change.add_district, change.add_place_id
            )
            if add_id in route_ids:
                self.extra_notices.append(
                    EditNotice(code="place_already_in_route", place_id=add_id)
                )
                return
        elif change.add_place_id is not None:
            cand = next(
                (c for c in self.route.candidates if c.place_id == change.add_place_id), None
            )
            if cand is None or cand.place_id in route_ids:
                self.extra_notices.append(
                    EditNotice(code="no_replacement_found", place_id=found.place_id)
                )
                return
            add_id = cand.place_id
        else:
            picked = self._pick_candidate(
                category=change.category,
                indoor=change.indoor,
                exclude_ids=route_ids | self._claimed_candidates,
            )
            if picked is None:
                self.extra_notices.append(
                    EditNotice(
                        code="no_replacement_found",
                        place_id=found.place_id,
                        place_name=found.name,
                    )
                )
                return
            add_id = picked.place_id
        self._claimed_candidates.add(add_id)
        self.replacements.append(
            _Replacement(
                remove_place_id=found.place_id,
                add_place_id=add_id,
                category=change.category,
                indoor=change.indoor,
            )
        )

    def _day_hours(self, change: SetDayHours) -> None:
        if change.day is None:
            if change.start_time is not None:
                self.day_starts.append(_parse_clock_minute(change.start_time))
            if change.end_time is not None:
                self.day_ends.append(_parse_clock_minute(change.end_time))
        else:
            starts, ends = self.day_hours_by_day.setdefault(change.day, ([], []))
            if change.start_time is not None:
                starts.append(_parse_clock_minute(change.start_time))
            if change.end_time is not None:
                ends.append(_parse_clock_minute(change.end_time))

    def _visit_duration(self, change: SetVisitDuration) -> None:
        found = self._find_route_place(change.place_name, change.district)
        if found is None:
            self.not_in_route.append((change.place_name, change.district))
            return
        self.visit_durations.setdefault(found.place_id, []).append(change.minutes)
        self.visit_duration_names[found.place_id] = found.name

    def _start_date(self, change: SetStartDate) -> None:
        if change.start_date is not None:
            self.start_dates.append(change.start_date)
            return
        base = self.route.start_date or today_in_istanbul()
        try:
            shifted = base + timedelta(days=change.shift_days or 0)
        except OverflowError:
            self.extra_notices.append(EditNotice(code="start_date_in_past"))
            return
        self.start_dates.append(shifted)

    def _meal_times(self, change: SetMealTimes) -> None:
        if change.day is None:
            if change.lunch_time is not None:
                self.lunch_minutes.append(_parse_clock_minute(change.lunch_time))
            if change.dinner_time is not None:
                self.dinner_minutes.append(_parse_clock_minute(change.dinner_time))
            if change.meal_minutes is not None:
                self.meal_lengths.append(change.meal_minutes)
        else:
            lunches, dinners, lengths = self.meal_times_by_day.setdefault(change.day, ([], [], []))
            if change.lunch_time is not None:
                lunches.append(_parse_clock_minute(change.lunch_time))
            if change.dinner_time is not None:
                dinners.append(_parse_clock_minute(change.dinner_time))
            if change.meal_minutes is not None:
                lengths.append(change.meal_minutes)

    def _search(self, name: str, district: str | None) -> list[PlaceMatch]:
        limit = PLACE_SEARCH_ALL if district else PLACE_SEARCH_LIMIT
        matches = _in_district(self.find_places(name, limit=limit), district)
        return _called(name, matches) or matches

    @staticmethod
    def _ambiguous(matches: Sequence[_Named], place_name: str, wording: _Wording) -> _NoChangeError:
        labels = _distinct_labels(matches)
        if len(labels) < 2:
            return _NoChangeError(EditRejected(reason="ambiguous_place", place_name=place_name))
        shown = labels[:PLACES_IN_QUESTION]
        more = ", …" if len(labels) > PLACES_IN_QUESTION else ""
        return _clarify(
            "ambiguous_place", wording.which_place.format(places=", ".join(shown) + more), shown
        )

    # The changes together ---------------------------------------------------------------------

    def _single[T](self, values: Sequence[T], what: str, option: Callable[[T], str]) -> T | None:
        distinct = list(dict.fromkeys(values))
        if len(distinct) > 1:
            raise _clarify(
                "contradiction",
                self.wording.contradiction.format(what=what),
                [option(value) for value in distinct],
            )
        return distinct[0] if distinct else None

    def _build(self) -> EditAccepted:
        wording = self.wording
        budget = self._single(self.budgets, wording.budget, _budget_option)
        day_count = self._single(self.day_counts, wording.day_count, wording.days_option)
        walking = self._single(self.walking, wording.walking_limit, wording.walking_option)
        pace = self._single(self.paces, wording.pace, lambda p: wording.pace_labels[p])
        budget_level = self._single(
            self.budget_levels,
            wording.budget_level,
            lambda lvl: wording.budget_level_labels[lvl],
        )
        day_start = self._single(self.day_starts, wording.day_start, _format_clock_minute)
        day_end = self._single(self.day_ends, wording.day_end, _format_clock_minute)
        visitor_type = self._single(
            self.visitor_types,
            wording.visitor_type,
            lambda vt: wording.visitor_type_labels[vt],
        )
        start_date = self._single(self.start_dates, wording.start_date, lambda d: d.isoformat())
        transport_mode = self._single(
            self.transport_modes,
            wording.transit_modes,
            lambda tm: tm,
        )
        transit_modes_tuple = self._single(
            self.transit_modes,
            wording.transit_modes,
            lambda ms: (
                ", ".join(wording.transit_mode_labels[m] for m in ms)
                if ms
                else wording.all_transit_modes
            ),
        )
        lunch_minute = self._single(self.lunch_minutes, wording.lunch_time, _format_clock_minute)
        dinner_minute = self._single(self.dinner_minutes, wording.dinner_time, _format_clock_minute)
        meal_minutes = self._single(
            self.meal_lengths, wording.meal_minutes, wording.duration_option
        )
        weights = {
            category: self._single(values, wording.label(category), wording.weight_option(category))
            for category, values in self.weights.items()
        }
        additions = self._place_additions()
        removals = list(dict.fromkeys(place_id for place_id, _ in self.removals))
        names = {a.place_id: a.place_name for a in self.additions}
        for place_id in removals:
            if place_id in additions:
                raise self._adds_and_removes(names[place_id], wording)
        for removed, district in self.not_in_route:
            for addition in self.additions:
                if joined(fold(removed)) in addition.names and _district_matches(
                    district, addition.district
                ):
                    raise self._adds_and_removes(addition.place_name, wording)

        last_day = day_count or self.route.day_count
        day_options = [wording.day_option.format(day=d) for d in range(1, last_day + 1)]
        for place_id, day in additions.items():
            if day is not None and not 1 <= day <= last_day:
                raise _clarify(
                    "day_out_of_range",
                    wording.day_out_of_range.format(days=last_day, place=names[place_id]),
                    day_options,
                )

        # Validate moves
        notices: list[EditNotice] = list(self.extra_notices)
        resolved_moves: list[PlaceMove] = []
        for move in self.moves:
            if not 1 <= move.target_day <= last_day:
                raise _clarify(
                    "day_out_of_range",
                    wording.move_day_out_of_range.format(days=last_day, place=move.place_name),
                    day_options,
                )
            if move.target_day == move.current_day and move.position is None:
                notices.append(
                    EditNotice(
                        code="place_already_on_day",
                        place_id=move.place_id,
                        place_name=move.place_name,
                        day=move.target_day,
                    )
                )
                continue
            resolved_moves.append(
                PlaceMove(
                    place_id=move.place_id,
                    target_day=move.target_day,
                    position=move.position,
                )
            )

        # Validate day swaps
        resolved_swaps: list[DaySwap] = []
        for day_a, day_b in self.swaps:
            if not (1 <= day_a <= last_day and 1 <= day_b <= last_day):
                raise _clarify(
                    "day_out_of_range",
                    wording.swap_day_out_of_range.format(days=last_day),
                    day_options,
                )
            if day_a == day_b:
                notices.append(EditNotice(code="same_day_swap_ignored", day=day_a))
                continue
            resolved_swaps.append(DaySwap(day_a=day_a, day_b=day_b))

        # Validate accommodation requests
        resolved_acc: list[AccommodationEdit] = []
        for req in self.accommodation_requests:
            if req.day is not None and not 1 <= req.day <= last_day:
                raise _clarify(
                    "day_out_of_range",
                    wording.accommodation_day_out_of_range.format(days=last_day),
                    day_options,
                )
            if req.enabled and not self.route.has_accommodation:
                if not any(n.code == "no_accommodation" for n in notices):
                    notices.append(EditNotice(code="no_accommodation"))
                continue
            if req.when == "end":
                minutes = 0
            else:
                raw_min = req.minutes if req.minutes is not None else DEFAULT_MIDDAY_BREAK_MINUTES
                minutes = max(MIN_MIDDAY_BREAK_MINUTES, min(MAX_MIDDAY_BREAK_MINUTES, raw_min))
            resolved_acc.append(
                AccommodationEdit(enabled=req.enabled, when=req.when, day=req.day, minutes=minutes)
            )

        saved = self.route.constraints.category_weights
        merged = {**saved, **weights}
        added = [c for c, w in weights.items() if c not in self.route.interests and w > 0]
        if not added and all(merged.get(i, _DEFAULT_WEIGHT) == 0 for i in self.route.interests):
            interests = ", ".join(wording.label(i) for i in self.route.interests)
            raise _clarify(
                "all_interests_excluded",
                wording.all_excluded.format(interests=interests),
                [wording.capitalized(wording.label(i)) for i in self.route.interests],
            )

        # Skip rules (BR-13)
        if walking is not None and walking > MAX_WALKING_MINUTES:
            notices.append(EditNotice(code="walking_limit_ignored", minutes=walking))
            walking = None
        new_places: list[PlaceAddition] = []
        staying = {p.place_id for p in self.route.places if p.day <= last_day}
        for place_id, day in additions.items():
            if place_id in staying:
                notices.append(EditNotice(code="place_already_in_route", place_id=place_id))
            else:
                new_places.append(PlaceAddition(place_id=place_id, day=day))
        notices.extend(
            EditNotice(code="place_not_in_route", place_name=name) for name, _ in self.not_in_route
        )

        # Validate day hours and visit duration overrides (BR-13, CR-16)
        day_hours_invalid = False
        if day_start is not None and not (
            MIN_DAY_START_MINUTE <= day_start <= MAX_DAY_START_MINUTE
        ):
            day_hours_invalid = True
            day_start = None
        if day_end is not None and not (MIN_DAY_END_MINUTE <= day_end <= MAX_DAY_END_MINUTE):
            day_hours_invalid = True
            day_end = None
        if day_start is not None or day_end is not None:
            stored_start = self.route.constraints.day_start_minute
            stored_end = self.route.constraints.day_end_minute
            eff_start = (
                day_start
                if day_start is not None
                else (9 * 60 if stored_start is None else stored_start)
            )
            eff_end = (
                day_end if day_end is not None else (22 * 60 if stored_end is None else stored_end)
            )
            if eff_end - eff_start < MIN_DAY_WINDOW_SPAN:
                day_hours_invalid = True
                day_start = None
                day_end = None
        if day_hours_invalid:
            notices.append(EditNotice(code="day_hours_out_of_range"))

        resolved_day_hours: dict[int, DayHoursOverride] = {}
        per_day_hours_invalid = False
        for target_day, (starts, ends) in self.day_hours_by_day.items():
            if not 1 <= target_day <= last_day:
                raise _clarify(
                    "day_out_of_range",
                    wording.schedule_day_out_of_range.format(days=last_day),
                    day_options,
                )
            d_start = self._single(starts, wording.day_start, _format_clock_minute)
            d_end = self._single(ends, wording.day_end, _format_clock_minute)
            if d_start is not None and not (
                MIN_DAY_START_MINUTE <= d_start <= MAX_DAY_START_MINUTE
            ):
                per_day_hours_invalid = True
                d_start = None
            if d_end is not None and not (MIN_DAY_END_MINUTE <= d_end <= MAX_DAY_END_MINUTE):
                per_day_hours_invalid = True
                d_end = None
            if d_start is not None or d_end is not None:
                prev_day = self.route.constraints.day_hours_overrides.get(target_day)
                eff_s = (
                    d_start
                    if d_start is not None
                    else (
                        prev_day.start_minute
                        if prev_day and prev_day.start_minute is not None
                        else (
                            day_start
                            if day_start is not None
                            else (
                                self.route.constraints.day_start_minute
                                if self.route.constraints.day_start_minute is not None
                                else 9 * 60
                            )
                        )
                    )
                )
                eff_e = (
                    d_end
                    if d_end is not None
                    else (
                        prev_day.end_minute
                        if prev_day and prev_day.end_minute is not None
                        else (
                            day_end
                            if day_end is not None
                            else (
                                self.route.constraints.day_end_minute
                                if self.route.constraints.day_end_minute is not None
                                else 22 * 60
                            )
                        )
                    )
                )
                if eff_e - eff_s < MIN_DAY_WINDOW_SPAN:
                    per_day_hours_invalid = True
                else:
                    resolved_day_hours[target_day] = DayHoursOverride(
                        start_minute=d_start, end_minute=d_end
                    )
        if per_day_hours_invalid and not day_hours_invalid:
            notices.append(EditNotice(code="day_hours_out_of_range"))

        resolved_durations: list[VisitDurationEdit] = []
        for place_id, values in self.visit_durations.items():
            minutes = self._single(
                values,
                wording.visit_duration_of.format(place=self.visit_duration_names[place_id]),
                wording.duration_option,
            )
            if minutes is None:
                continue
            if not (MIN_VISIT_OVERRIDE_MINUTES <= minutes <= MAX_VISIT_OVERRIDE_MINUTES):
                notices.append(
                    EditNotice(
                        code="visit_duration_out_of_range",
                        place_id=place_id,
                        place_name=self.visit_duration_names[place_id],
                        minutes=minutes,
                    )
                )
                continue
            resolved_durations.append(VisitDurationEdit(place_id=place_id, minutes=minutes))

        if start_date is not None:
            today = today_in_istanbul()
            if start_date < today or (date.max - start_date).days < last_day - 1:
                notices.append(EditNotice(code="start_date_in_past"))
                start_date = None

        meal_invalid = False
        if lunch_minute is not None and not (MIN_LUNCH_MINUTE <= lunch_minute <= MAX_LUNCH_MINUTE):
            meal_invalid = True
            lunch_minute = None
        if dinner_minute is not None and not (
            MIN_DINNER_MINUTE <= dinner_minute <= MAX_DINNER_MINUTE
        ):
            meal_invalid = True
            dinner_minute = None
        if lunch_minute is not None or dinner_minute is not None:
            stored_lunch = self.route.constraints.lunch_minute
            stored_dinner = self.route.constraints.dinner_minute
            eff_lunch = (
                lunch_minute
                if lunch_minute is not None
                else (12 * 60 if stored_lunch is None else stored_lunch)
            )
            eff_dinner = (
                dinner_minute
                if dinner_minute is not None
                else (18 * 60 if stored_dinner is None else stored_dinner)
            )
            if eff_dinner - eff_lunch < MIN_MEAL_GAP_MINUTES:
                meal_invalid = True
                lunch_minute = None
                dinner_minute = None
        if meal_minutes is not None and not (MIN_MEAL_MINUTES <= meal_minutes <= MAX_MEAL_MINUTES):
            meal_invalid = True
            meal_minutes = None
        if meal_invalid:
            notices.append(EditNotice(code="meal_times_out_of_range"))

        resolved_meal_overrides: dict[int, MealTimesOverride] = {}
        per_day_meal_invalid = False
        for target_day, (lunches, dinners, lengths) in self.meal_times_by_day.items():
            if not 1 <= target_day <= last_day:
                raise _clarify(
                    "day_out_of_range",
                    wording.schedule_day_out_of_range.format(days=last_day),
                    day_options,
                )
            d_lunch = self._single(lunches, wording.lunch_time, _format_clock_minute)
            d_dinner = self._single(dinners, wording.dinner_time, _format_clock_minute)
            d_len = self._single(lengths, wording.meal_minutes, wording.duration_option)
            if d_lunch is not None and not (MIN_LUNCH_MINUTE <= d_lunch <= MAX_LUNCH_MINUTE):
                per_day_meal_invalid = True
                d_lunch = None
            if d_dinner is not None and not (MIN_DINNER_MINUTE <= d_dinner <= MAX_DINNER_MINUTE):
                per_day_meal_invalid = True
                d_dinner = None
            if d_lunch is not None or d_dinner is not None:
                prev_m = self.route.constraints.meal_times_overrides.get(target_day)
                eff_l = (
                    d_lunch
                    if d_lunch is not None
                    else (
                        prev_m.lunch_minute
                        if prev_m and prev_m.lunch_minute is not None
                        else (
                            lunch_minute
                            if lunch_minute is not None
                            else (
                                self.route.constraints.lunch_minute
                                if self.route.constraints.lunch_minute is not None
                                else 12 * 60
                            )
                        )
                    )
                )
                eff_d = (
                    d_dinner
                    if d_dinner is not None
                    else (
                        prev_m.dinner_minute
                        if prev_m and prev_m.dinner_minute is not None
                        else (
                            dinner_minute
                            if dinner_minute is not None
                            else (
                                self.route.constraints.dinner_minute
                                if self.route.constraints.dinner_minute is not None
                                else 18 * 60
                            )
                        )
                    )
                )
                if eff_d - eff_l < MIN_MEAL_GAP_MINUTES:
                    per_day_meal_invalid = True
                    d_lunch = None
                    d_dinner = None
            if d_len is not None and not (MIN_MEAL_MINUTES <= d_len <= MAX_MEAL_MINUTES):
                per_day_meal_invalid = True
                d_len = None
            if d_lunch is not None or d_dinner is not None or d_len is not None:
                resolved_meal_overrides[target_day] = MealTimesOverride(
                    lunch_minute=d_lunch, dinner_minute=d_dinner, meal_minutes=d_len
                )
        if per_day_meal_invalid and not meal_invalid:
            notices.append(EditNotice(code="meal_times_out_of_range"))

        resolved_replacements = [
            PlaceReplacement(
                remove_place_id=r.remove_place_id,
                add_place_id=r.add_place_id,
                category=r.category,
                indoor=r.indoor,
            )
            for r in self.replacements
        ]

        return EditAccepted(
            edit=RouteEdit(
                budget_try=budget,
                day_count=day_count,
                category_weights={c: w for c, w in weights.items() if w is not None},
                max_walking_minutes=walking,
                add_places=new_places,
                remove_place_ids=removals,
                move_places=resolved_moves,
                swap_days=resolved_swaps,
                replace_places=resolved_replacements,
                pace=pace,
                budget_level=budget_level,
                accommodation_edits=resolved_acc,
                day_start_minute=day_start,
                day_end_minute=day_end,
                day_hours_overrides=resolved_day_hours,
                visit_durations=resolved_durations,
                visitor_type=visitor_type,
                start_date=start_date,
                transport_mode=transport_mode,
                transit_modes=None if transit_modes_tuple is None else list(transit_modes_tuple),
                lunch_minute=lunch_minute,
                dinner_minute=dinner_minute,
                meal_minutes=meal_minutes,
                meal_times_overrides=resolved_meal_overrides,
            ),
            notices=notices,
        )

    @staticmethod
    def _adds_and_removes(place_name: str, wording: _Wording) -> _NoChangeError:
        return _clarify(
            "contradiction",
            wording.adds_and_removes.format(place=place_name),
            [
                wording.add_option.format(place=place_name),
                wording.remove_option.format(place=place_name),
            ],
        )

    def _place_additions(self) -> dict[int, int | None]:
        days: dict[int, list[int]] = {}
        for addition in self.additions:
            days.setdefault(addition.place_id, [])
            if addition.day is not None:
                days[addition.place_id].append(addition.day)
        names = {a.place_id: a.place_name for a in self.additions}
        return {
            place_id: self._single(
                values,
                self.wording.day_of.format(place=names[place_id]),
                lambda day: self.wording.day_option.format(day=day),
            )
            for place_id, values in days.items()
        }
