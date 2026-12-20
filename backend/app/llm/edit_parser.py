"""Natural-language edit parser (WBS-6.1, issue #56).

Turns a traveler's edit request into the supported changes of FR-45, a clarification question or
a reply that lists the supported changes (FR-46). The LLM only writes down what was asked
(`LLMEditAnswer`); this module masks the request (NFR-15), asks again with the error at most
twice (BR-12), finds places by name, computes relative amounts and applies the edit cases of BR-13.
Applying the result to the route is WBS-6.2.

Decisions of the Product Owner (İbrahim, 18 Nov, `docs/QUESTIONS.md`): Q-60 requests without a
value, Q-61 which BR-13 cases stop the whole request, Q-62 the original request in a clarification
answer, Q-63 the time limit, Q-64 "less" of a category.

The questions the parser writes itself, and their options, are in the language the traveler chose
(CR-05, #202, FR-49; Q-72 changed): `_Wording` holds them in English and Turkish. The English
texts are the ones the recordings were checked with.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from typing import Annotated, Literal, Protocol, get_args

from pydantic import BaseModel, ConfigDict, Field

from app.core.text import fold
from app.llm.client import LLMClient
from app.llm.edit_prompts import (
    Clarification,
    EditRequest,
    EditRouteContext,
    RoutePlace,
    build_edit_messages,
    parse_edit_answer,
)
from app.llm.masking import mask_personal_data
from app.schemas.candidate import MAX_WALKING_MINUTES, CategoryWeight
from app.schemas.llm_edit import (
    AddPlace,
    ChangeType,
    EditChange,
    LLMEditAnswer,
    RemovePlace,
    SetBudget,
    SetCategoryWeight,
    SetDayCount,
    SetMaxWalking,
)
from app.schemas.llm_route import MAX_DAYS, PlaceId
from app.schemas.trip import CategoryCode, Language  # defined once there (Q-56)

__all__ = [
    "EDIT_PARSE_SECONDS",
    "MAX_ATTEMPTS",
    "SUPPORTED_CHANGES",
    "Clarification",
    "EditAccepted",
    "EditClarification",
    "EditNotice",
    "EditParseResult",
    "EditRejected",
    "EditRequest",
    "EditRouteContext",
    "EditUnavailable",
    "PlaceAddition",
    "PlaceLookup",
    "PlaceMatch",
    "RouteEdit",
    "RoutePlace",
    "parse_edit",
]

MAX_ATTEMPTS = 3  # BR-12: the first answer and at most two retries with the error
# Q-63: time for parsing, so that the edit with its regeneration can stay within NFR-02's 30 s.
# The caller turns it into a `deadline` on the client's clock (WBS-6.2).
EDIT_PARSE_SECONDS = 15.0
SUPPORTED_CHANGES: tuple[ChangeType, ...] = get_args(ChangeType)
# Many places share a name (30 are called "Korugan"), so the search asks for enough results to
# find the one in the district the traveler named; a question lists only the first few.
PLACE_SEARCH_LIMIT = 50
# With a district the search asks for every match, so that the district filter sees them all;
# Istanbul has fewer than 2,000 active places (DatabaseSchema §7) (#57 comment, Celil).
PLACE_SEARCH_ALL = 100_000
PLACES_IN_QUESTION = 5
_MAX_FEEDBACK_CHARS = 1000
_DEFAULT_WEIGHT = 1
_WEIGHTS = {"none": 0, "default": 1, "more": 2}
# The largest budget a route can store (routes.budget_try is NUMERIC(10, 2), `RouteEdit`).
MAX_BUDGET_TRY = Decimal("99999999.99")


# --- Place search (FR-52, WBS-7.1, Celil): the smallest interface the parser needs -------------


class PlaceMatch(Protocol):
    """A place found by name. The search of WBS-7.1 may return more fields."""

    @property
    def id(self) -> int: ...
    @property
    def name(self) -> str: ...
    @property
    def name_en(self) -> str | None: ...
    @property
    def district(self) -> str: ...


class PlaceLookup(Protocol):
    """Active places whose name or English name matches `text`, ignoring case, Turkish letters
    and punctuation (Q-71), exact matches first (FR-52). WBS-6.2 binds the database session, e.g.
    `partial(find_places_by_name, session)` as proposed on #56.
    """

    def __call__(self, text: str, *, limit: int) -> Sequence[PlaceMatch]: ...


# --- Result ---------------------------------------------------------------------------------------


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PlaceAddition(_Model):
    place_id: PlaceId
    day: int | None = Field(default=None, ge=1, le=MAX_DAYS)


class RouteEdit(_Model):
    """The changes of one request with absolute values; only the fields that change are set.

    WBS-6.2 stores them in `routes` and `routes.constraints` (`RouteConstraints`), moving places
    between the required and removed lists (BR-06).
    """

    budget_try: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)] | None = None
    day_count: int | None = Field(default=None, ge=1, le=MAX_DAYS)
    category_weights: dict[CategoryCode, CategoryWeight] = Field(default_factory=dict)
    max_walking_minutes: int | None = Field(default=None, ge=0, le=MAX_WALKING_MINUTES)
    add_places: list[PlaceAddition] = Field(default_factory=list)
    remove_place_ids: list[PlaceId] = Field(default_factory=list)


class EditNotice(_Model):
    """A part of the request that changes nothing; the reply says so (BR-13)."""

    code: Literal["walking_limit_ignored", "place_already_in_route", "place_not_in_route"]
    minutes: int | None = None
    place_id: int | None = None
    place_name: str | None = None


class EditAccepted(_Model):
    status: Literal["accepted"] = "accepted"
    edit: RouteEdit
    notices: list[EditNotice] = Field(default_factory=list)


class EditClarification(_Model):
    """The route stays unchanged; the frontend shows the question and sends it back with the
    traveler's answer and the original request (FR-46, UC-05 A1, BR-13).

    `options` are the answers the traveler can pick, one button each (UI-05); a button sends its
    label as the answer, like typed text (Q-62). Questions that ask for a number have none (#83).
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
    """The route stays unchanged. `unsupported` and `not_understood` list the supported changes
    (FR-46, UC-05 A2, A6), `unknown_place` offers the place search (UC-05 A3), `ambiguous_place`
    also offers it when several places have the name and the district cannot tell them apart
    (all 30 "Korugan" places lie in Çatalca), and `days_out_of_range` says that trips last 1 to
    7 days (UC-05 A4).
    """

    status: Literal["rejected"] = "rejected"
    reason: Literal[
        "unsupported", "not_understood", "unknown_place", "ambiguous_place", "days_out_of_range"
    ]
    place_name: str | None = None
    supported_changes: tuple[ChangeType, ...] = SUPPORTED_CHANGES


class EditUnavailable(_Model):
    """No LLM provider answered: text editing is unavailable right now (UC-05 E2, NFR-04)."""

    status: Literal["unavailable"] = "unavailable"


EditParseResult = Annotated[
    EditAccepted | EditClarification | EditRejected | EditUnavailable,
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
) -> EditParseResult:
    """Turn an edit request into the changes of one route edit, or a reply without changes.

    Implements FR-45, FR-46, FR-49 (questions and options in the traveler's `language`, CR-05),
    BR-12 (at most three attempts, the error sent back each
    time), BR-13, NFR-14 and NFR-15 (e-mail addresses and phone numbers masked before every
    call, retries and the fallback provider included). Every call is recorded by the client's
    recorder (FR-28). `deadline` is a value of the client's clock (see `LLMClient.attempt`).
    """
    messages = build_edit_messages(_masked(request), route, language=language)
    parse = partial(parse_edit_answer, route_place_ids={p.place_id for p in route.places})
    for _ in range(MAX_ATTEMPTS):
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
    # Not validated again: a placeholder can be longer than what it replaces ("a@b.co" ->
    # "[email]"), so a request of the maximum length may grow beyond it (#57 review).
    clarification = request.clarification
    return EditRequest.model_construct(
        text=mask_personal_data(request.text),
        clarification=None
        if clarification is None
        else Clarification.model_construct(
            original_request=mask_personal_data(clarification.original_request),
            question=mask_personal_data(clarification.question),
        ),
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
    if answer.kind == "clarify" and answer.question is not None:
        return EditClarification(reason="llm", question=answer.question, options=answer.options)
    try:
        return _Resolver(route, find_places, wording).resolve(answer.changes)
    except _NoChangeError as stop:
        return stop.result


class _NoChangeError(Exception):
    """Ends the resolution with a reply that changes nothing (BR-13: all or nothing)."""

    def __init__(self, result: EditClarification | EditRejected) -> None:
        super().__init__(result.status)
        self.result = result


def _clarify(reason: str, question: str, options: Sequence[str] = ()) -> _NoChangeError:
    clarification = EditClarification(reason=reason, question=question, options=list(options))  # type: ignore[arg-type]
    return _NoChangeError(clarification)


def _amount(amount: Decimal) -> str:
    """An amount as travelers type it: no thousands separator ("2,600" reads as 2.6 in
    Turkish) and cents only when there are any (amounts have at most two decimals).
    """
    return f"{amount:.0f}" if amount == amount.to_integral_value() else f"{amount:.2f}"


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


def _turkish_capitalized(text: str) -> str:
    # Python's "i".upper() is "I"; Turkish writes "İ" (and "I" for "ı").
    return {"i": "İ", "ı": "I"}.get(text[:1], text[:1].upper()) + text[1:]


@dataclass(frozen=True)
class _Wording:
    """The questions the parser writes itself and their option labels, in one language
    (CR-05, #202). A button sends its label as the answer, so each label must name the value
    on its own (#83). Templates take their values by name.
    """

    plural: Mapping[CategoryCode, str]  # "museums": the label of a category
    singular: Mapping[CategoryCode, str]  # "museum", for the Turkish weight options
    capitalized: Callable[[str], str]
    budget_question: str
    budget_too_high: str  # {maximum}
    leave_out: str  # {label}, {Label}
    yes_no: tuple[str, str]
    which_place: str  # {places}
    contradiction: str  # {what}
    budget: str
    day_count: str
    walking_limit: str
    day_of: str  # {place}
    day_out_of_range: str  # {days}, {place}
    all_excluded: str  # {interests}
    adds_and_removes: str  # {place}
    add_option: str  # {place}
    remove_option: str  # {place}
    days_option: Callable[[int], str]
    walking_option: Callable[[int], str]
    day_option: str  # {day}
    weight_options: tuple[str, str, str]  # weights 0, 1 and 2: {label}, {Label}, {one}, {One}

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


def _english_walking(minutes: int) -> str:
    if minutes == 0:
        return "No walking"
    return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"


def _turkish_walking(minutes: int) -> str:
    return "Yürüme olmasın" if minutes == 0 else f"{minutes} dakika"


# One plural label per category, so texts read "No parks", not "No park places" (Celil's review
# of #85).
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
    day_of="the day of {place}",
    day_out_of_range="The trip has {days} days. Which day should {place} be added to?",
    all_excluded=(
        "This leaves out all your interests ({interests}). Which kinds of places should the "
        "route include?"
    ),
    adds_and_removes="Your request both adds and removes {place}. Which one do you want?",
    add_option="Add {place}",
    remove_option="Remove {place}",
    days_option=_english_days,
    walking_option=_english_walking,
    day_option="Day {day}",
    weight_options=("No {label}", "{Label} as usual", "More {label}"),
)
# The categories as the Turkish interface names them (#201, `frontend/src/i18n/tr.ts`).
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
    day_of="{place} eklenecek gün",
    day_out_of_range="Gezi {days} gün. {place} hangi güne eklensin?",
    all_excluded=(
        "Bu istek tüm ilgi alanlarını dışarıda bırakıyor ({interests}). Rotada hangi tür yerler "
        "olsun?"
    ),
    adds_and_removes="İsteğin {place} için hem ekleme hem çıkarma istiyor. Hangisini istiyorsun?",
    add_option="{place} eklensin",
    remove_option="{place} çıkarılsın",
    days_option=lambda count: f"{count} gün",
    walking_option=_turkish_walking,
    day_option="{day}. gün",
    weight_options=("{One} olmasın", "{Label} her zamanki gibi", "Daha çok {one}"),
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
    """The folded names; one that folds to nothing (punctuation only, Q-71) is no name."""
    return {folded for n in (place.name, place.name_en) if n and (folded := fold(n))}


def _place_label(place: _Named) -> str:
    return f"{place.name} ({place.district})"


def _distinct_labels(places: Sequence[_Named]) -> list[str]:
    """One "name (district)" per place that a traveler can tell apart from the others."""
    labels: dict[str, str] = {}
    for place in places:
        labels.setdefault(fold(_place_label(place)), _place_label(place))
    return list(labels.values())


def _district_matches(district: str | None, place_district: str) -> bool:
    """No district matches every place; a district of punctuation only (Q-71 folds it to
    nothing) matches none, as before Q-71."""
    if not district:
        return True
    wanted = fold(district)
    return bool(wanted) and wanted in fold(place_district)


def _in_district[P: _Named](places: Sequence[P], district: str | None) -> list[P]:
    return [p for p in places if _district_matches(district, p.district)]


def _with_suffix(text: str, name: str) -> bool:
    """`text` is `name` with a Turkish suffix ("galata kulesini", which `fold` makes of both
    "Galata Kulesi'ni" and "Galata Kulesini", Q-71), not a longer name ("little hagia sophia" is
    not "hagia sophia", #57 review).
    """
    return text.startswith(name) and " " not in text[len(name) :]


def _beginning_of(text: str, name: str) -> bool:
    """`text` is the first words of `name` ("galata" of "galata kulesi"), not words from its
    middle or end ("hagia sophia" of "little hagia sophia" is another place).
    """
    return name.startswith(text) and name[len(text) :][:1] in ("", " ")


def _named_route_places(name: str, places: Sequence[RoutePlace]) -> list[RoutePlace]:
    """Route places with the name: exact matches, otherwise those whose name begins with the
    text's words ("Galata" names "Galata Kulesi") or that the text names with a suffix ("Galata
    Kulesi'ni"). A name inside a longer one is another place in either direction (#57 review).
    """
    wanted = fold(name)
    exact = [p for p in places if wanted in _names(p)]
    if exact:
        return exact
    return [
        p
        for p in places
        if any(_beginning_of(wanted, n) or _with_suffix(wanted, n) for n in _names(p))
    ]


@dataclass(frozen=True)
class _Addition:
    place_id: int
    day: int | None
    place_name: str  # as the traveler wrote it
    names: frozenset[str]  # folded names of the place found and the traveler's text
    district: str  # of the place found


class _Resolver:
    """Resolves the LLM's changes against the route and the place search (BR-13).

    Changes that stop the whole request are checked first, contradictions included, and only
    then the skip rules (Q-61), so that a skipped value cannot hide a contradiction.
    """

    def __init__(
        self, route: EditRouteContext, find_places: PlaceLookup, wording: _Wording = _ENGLISH
    ) -> None:
        self.route = route
        self.find_places = find_places
        self.wording = wording
        self.budgets: list[Decimal] = []
        self.day_counts: list[int] = []
        self.walking: list[int] = []
        self.weights: dict[CategoryCode, list[int]] = {}
        self.additions: list[_Addition] = []
        self.removals: list[tuple[int, str]] = []
        # name and district of removals that match no route place
        self.not_in_route: list[tuple[str, str | None]] = []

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
        return self._build()

    # Each change on its own -------------------------------------------------------------------

    def _budget(self, change: SetBudget) -> None:
        if change.amount_try is not None:
            amount = change.amount_try
        else:
            amount = self.route.budget_try + (change.change_try or Decimal(0))
        if amount <= 0:  # no options: the answer is a number (#83)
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
            raise _NoChangeError(EditRejected(reason="days_out_of_range"))  # UC-05 A4
        self.day_counts.append(count)

    def _weight(self, change: SetCategoryWeight) -> None:
        if change.level == "less":  # Q-64: from "more" back to the default, otherwise ask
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

    def _add(self, change: AddPlace) -> None:
        typed = fold(change.place_name)
        in_route = [p for p in self.route.places if p.place_id == change.place_id]
        in_route = _in_district(in_route, change.district)  # #57 review: the district decides
        if in_route and _named_route_places(change.place_name, in_route):
            # the route place the model named, with a matching name and district
            place: _Named = in_route[0]
            place_id = in_route[0].place_id
        else:  # no ID, or the ID of another place: the name decides
            matches = self._search(change.place_name, change.district)
            if not matches:
                raise _NoChangeError(
                    EditRejected(reason="unknown_place", place_name=change.place_name)
                )
            if len(matches) > 1:
                raise self._ambiguous(matches, change.place_name, self.wording)
            place, place_id = matches[0], matches[0].id
        self.additions.append(
            _Addition(
                place_id,
                change.day,
                change.place_name,
                frozenset({typed, *_names(place)}),
                place.district,
            )
        )

    def _remove(self, change: RemovePlace) -> None:
        """Only the route's places can be removed, so the name is resolved against them; a
        `place_id` from the model counts only if its place has that name (#57 review).
        """
        places = _in_district(self.route.places, change.district)
        matches = _named_route_places(change.place_name, places)
        if not matches:  # BR-13: changes nothing and says so (also for unknown places)
            self.not_in_route.append((change.place_name, change.district))
        elif len(matches) > 1:
            raise self._ambiguous(matches, change.place_name, self.wording)
        else:
            self.removals.append((matches[0].place_id, change.place_name))

    def _search(self, name: str, district: str | None) -> list[PlaceMatch]:
        # The district is applied before any limit: a place in it may come after the first 50
        # matches across Istanbul (#57 comment, Celil).
        limit = PLACE_SEARCH_ALL if district else PLACE_SEARCH_LIMIT
        matches = _in_district(self.find_places(name, limit=limit), district)
        wanted = fold(name)
        exact = [m for m in matches if wanted in _names(m)]
        return exact or matches

    @staticmethod
    def _ambiguous(matches: Sequence[_Named], place_name: str, wording: _Wording) -> _NoChangeError:
        """Ask for the district; if the places cannot be told apart by it, end the loop and
        offer the place search instead (UC-05 A3, FR-52).
        """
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
        """The one value given for something; different values are a contradiction, and its
        question offers each of them (#83).
        """
        distinct = list(dict.fromkeys(values))
        if len(distinct) > 1:
            raise _clarify(
                "contradiction",
                self.wording.contradiction.format(what=what),
                [option(value) for value in distinct],
            )
        return distinct[0] if distinct else None

    def _build(self) -> EditAccepted:
        # 1. What stops the whole request (Q-61), contradictions first.
        wording = self.wording
        budget = self._single(self.budgets, wording.budget, _budget_option)
        day_count = self._single(self.day_counts, wording.day_count, wording.days_option)
        # above 20 included
        walking = self._single(self.walking, wording.walking_limit, wording.walking_option)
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
                # The same name in another district is another place (#57 review).
                if fold(removed) in addition.names and _district_matches(
                    district, addition.district
                ):
                    raise self._adds_and_removes(addition.place_name, wording)

        last_day = day_count or self.route.day_count
        for place_id, day in additions.items():
            if day is not None and not 1 <= day <= last_day:  # day 0 as well as day 5 (Q-61)
                raise _clarify(
                    "day_out_of_range",
                    wording.day_out_of_range.format(days=last_day, place=names[place_id]),
                    [wording.day_option.format(day=d) for d in range(1, last_day + 1)],
                )

        saved = self.route.constraints.category_weights
        merged = {**saved, **weights}
        # A category the sentence prefers is added to the interests (Q-85, WBS-6.2), so it counts
        # here too (Deniz, review of #159).
        added = [c for c, w in weights.items() if c not in self.route.interests and w > 0]
        if not added and all(merged.get(i, _DEFAULT_WEIGHT) == 0 for i in self.route.interests):
            interests = ", ".join(wording.label(i) for i in self.route.interests)
            raise _clarify(
                "all_interests_excluded",
                wording.all_excluded.format(interests=interests),
                [wording.capitalized(wording.label(i)) for i in self.route.interests],
            )

        # 2. The skip rules: the change does nothing and the reply says so (BR-13).
        notices: list[EditNotice] = []
        if walking is not None and walking > MAX_WALKING_MINUTES:  # BR-11
            notices.append(EditNotice(code="walking_limit_ignored", minutes=walking))
            walking = None
        new_places: list[PlaceAddition] = []
        # Q-92 (PO, 15 Dec): a place counts as in the route only when its day stays; one on a
        # day that a shorter trip drops is added like a new place.
        staying = {p.place_id for p in self.route.places if p.day <= last_day}
        for place_id, day in additions.items():
            if place_id in staying:
                notices.append(EditNotice(code="place_already_in_route", place_id=place_id))
            else:
                new_places.append(PlaceAddition(place_id=place_id, day=day))
        notices.extend(
            EditNotice(code="place_not_in_route", place_name=name) for name, _ in self.not_in_route
        )

        return EditAccepted(
            edit=RouteEdit(
                budget_try=budget,
                day_count=day_count,
                category_weights={c: w for c, w in weights.items() if w is not None},
                max_walking_minutes=walking,
                add_places=new_places,
                remove_place_ids=removals,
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
        """Place ID → day; a place added to two different days is a contradiction."""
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
