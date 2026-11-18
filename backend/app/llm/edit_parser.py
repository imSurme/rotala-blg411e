"""Natural-language edit parser (WBS-6.1, issue #56).

Turns a traveler's edit request into the supported changes of FR-45, a clarification question or
a reply that lists the supported changes (FR-46). The LLM only writes down what was asked
(`LLMEditAnswer`); this module masks the request (NFR-15), asks again with the error at most
twice (BR-12), finds places by name, computes relative amounts and applies the edit cases of BR-13.
Applying the result to the route is WBS-6.2.

Decisions of the Product Owner (İbrahim, 18 Nov, `docs/QUESTIONS.md`): Q-59 "less" of a category,
Q-60 requests without a value, Q-61 which BR-13 cases stop the whole request, Q-62 the original
request in a clarification answer, Q-63 the time limit.
"""

from collections.abc import Sequence
from decimal import Decimal
from functools import partial
from typing import Annotated, Literal, Protocol, get_args

from pydantic import BaseModel, ConfigDict, Field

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
from app.schemas.candidate import MAX_WALKING_MINUTES, CategoryCode, CategoryWeight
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
PLACES_IN_QUESTION = 5
_MAX_FEEDBACK_CHARS = 1000
_DEFAULT_WEIGHT = 1
_WEIGHTS = {"none": 0, "default": 1, "more": 2}
_BUDGET_QUESTION = "What should the new total budget be?"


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
    """Active places whose name or English name matches `text`, ignoring case and Turkish
    letters, exact matches first (FR-52). WBS-6.2 binds the database session, e.g.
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
    ]
    question: str


class EditRejected(_Model):
    """The route stays unchanged. `unsupported` and `not_understood` list the supported changes
    (FR-46, UC-05 A2, A6), `unknown_place` offers the place search (UC-05 A3), and
    `days_out_of_range` says that trips last 1 to 7 days (UC-05 A4).
    """

    status: Literal["rejected"] = "rejected"
    reason: Literal["unsupported", "not_understood", "unknown_place", "days_out_of_range"]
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
) -> EditParseResult:
    """Turn an edit request into the changes of one route edit, or a reply without changes.

    Implements FR-45, FR-46, FR-49, BR-12 (at most three attempts, the error sent back each
    time), BR-13, NFR-14 and NFR-15 (e-mail addresses and phone numbers masked before every
    call, retries and the fallback provider included). Every call is recorded by the client's
    recorder (FR-28). `deadline` is a value of the client's clock (see `LLMClient.attempt`).
    """
    messages = build_edit_messages(_masked(request), route)
    parse = partial(parse_edit_answer, route_place_ids={p.place_id for p in route.places})
    for _ in range(MAX_ATTEMPTS):
        result = client.attempt("edit_parse", messages, parse, deadline=deadline)
        if result.status == "no_provider":
            return EditUnavailable()
        if result.status == "ok" and result.value is not None:
            return _interpret(result.value, route, find_places)
        messages = [
            *messages,
            {"role": "assistant", "content": result.raw_text or ""},
            {"role": "user", "content": _feedback(result.error or "")},
        ]
    return EditRejected(reason="not_understood")


def _masked(request: EditRequest) -> EditRequest:
    clarification = request.clarification
    return EditRequest(
        text=mask_personal_data(request.text),
        clarification=None
        if clarification is None
        else Clarification(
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
    answer: LLMEditAnswer, route: EditRouteContext, find_places: PlaceLookup
) -> EditParseResult:
    if answer.kind == "unsupported":
        return EditRejected(reason="unsupported")
    if answer.kind == "clarify" and answer.question is not None:
        return EditClarification(reason="llm", question=answer.question)
    try:
        return _Resolver(route, find_places).resolve(answer.changes)
    except _NoChangeError as stop:
        return stop.result


class _NoChangeError(Exception):
    """Ends the resolution with a reply that changes nothing (BR-13: all or nothing)."""

    def __init__(self, result: EditClarification | EditRejected) -> None:
        super().__init__(result.status)
        self.result = result


def _clarify(reason: str, question: str) -> _NoChangeError:
    return _NoChangeError(EditClarification(reason=reason, question=question))  # type: ignore[arg-type]


_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇâÂîÎûÛ", "iIsSgGuUoOcCaAiIuU")


def _fold(text: str) -> str:
    """Compare names ignoring case and Turkish letters ("suleymaniye" = "Süleymaniye")."""
    return " ".join(text.translate(_FOLD).casefold().split())


def _label(category: str) -> str:
    return category.replace("_", " ")


def _place_list(places: Sequence[PlaceMatch]) -> str:
    shown = ", ".join(f"{p.name} ({p.district})" for p in places[:PLACES_IN_QUESTION])
    return shown + (", …" if len(places) > PLACES_IN_QUESTION else "")


class _Resolver:
    """Resolves the LLM's changes against the route and the place search (BR-13)."""

    def __init__(self, route: EditRouteContext, find_places: PlaceLookup) -> None:
        self.route = route
        self.find_places = find_places
        self.route_ids = {p.place_id for p in route.places}
        self.budgets: list[Decimal] = []
        self.day_counts: list[int] = []
        self.walking: list[int] = []
        self.weights: dict[CategoryCode, list[int]] = {}
        self.additions: list[tuple[int, int | None, str]] = []
        self.removals: list[tuple[int, str]] = []
        self.notices: list[EditNotice] = []

    def resolve(self, changes: Sequence[EditChange]) -> EditAccepted:
        for change in changes:
            match change:
                case SetBudget():
                    self._budget(change)
                case SetDayCount():
                    self._day_count(change)
                case SetMaxWalking():
                    self._walking(change)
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
        if amount <= 0:
            raise _clarify("budget_not_positive", _BUDGET_QUESTION)
        self.budgets.append(amount)

    def _day_count(self, change: SetDayCount) -> None:
        count = (
            change.days if change.days is not None else self.route.day_count + (change.change or 0)
        )
        if not 1 <= count <= MAX_DAYS:
            raise _NoChangeError(EditRejected(reason="days_out_of_range"))  # UC-05 A4
        self.day_counts.append(count)

    def _walking(self, change: SetMaxWalking) -> None:
        if change.minutes > MAX_WALKING_MINUTES:  # BR-11, BR-13: ignored, and the reply says so
            self.notices.append(EditNotice(code="walking_limit_ignored", minutes=change.minutes))
        else:
            self.walking.append(change.minutes)

    def _weight(self, change: SetCategoryWeight) -> None:
        if change.level == "less":  # Q-59: from "more" back to the default, otherwise ask
            current = self.route.constraints.category_weights.get(change.category, _DEFAULT_WEIGHT)
            if current <= _DEFAULT_WEIGHT:
                label = _label(change.category)
                raise _clarify("category_level", f"Should I leave out {label} places completely?")
            value = _DEFAULT_WEIGHT
        else:
            value = _WEIGHTS[change.level]
        self.weights.setdefault(change.category, []).append(value)

    def _add(self, change: AddPlace) -> None:
        if change.place_id is not None:
            self.additions.append((change.place_id, change.day, change.place_name))
            return
        matches = self._search(change.place_name, change.district)
        if not matches:
            raise _NoChangeError(EditRejected(reason="unknown_place", place_name=change.place_name))
        if len(matches) > 1:
            raise self._ambiguous(matches)
        self.additions.append((matches[0].id, change.day, change.place_name))

    def _remove(self, change: RemovePlace) -> None:
        if change.place_id is not None:
            self.removals.append((change.place_id, change.place_name))
            return
        in_route = [
            m for m in self._search(change.place_name, change.district) if m.id in self.route_ids
        ]
        if not in_route:  # BR-13: changes nothing and says so (also for unknown places)
            self.notices.append(EditNotice(code="place_not_in_route", place_name=change.place_name))
        elif len(in_route) > 1:
            raise self._ambiguous(in_route)
        else:
            self.removals.append((in_route[0].id, change.place_name))

    def _search(self, name: str, district: str | None) -> list[PlaceMatch]:
        matches = list(self.find_places(name, limit=PLACE_SEARCH_LIMIT))
        if district:
            matches = [m for m in matches if _fold(district) in _fold(m.district)]
        wanted = _fold(name)
        exact = [m for m in matches if wanted in (_fold(m.name), _fold(m.name_en or ""))]
        return exact or matches

    @staticmethod
    def _ambiguous(matches: Sequence[PlaceMatch]) -> _NoChangeError:
        return _clarify(
            "ambiguous_place",
            f"Which place do you mean: {_place_list(matches)}? Please name the district.",
        )

    # The changes together ---------------------------------------------------------------------

    @staticmethod
    def _single[T](values: Sequence[T], what: str) -> T | None:
        distinct = list(dict.fromkeys(values))
        if len(distinct) > 1:
            raise _clarify(
                "contradiction",
                f"Your request gives different values for {what}. Which one do you want?",
            )
        return distinct[0] if distinct else None

    def _build(self) -> EditAccepted:
        budget = self._single(self.budgets, "the budget")
        day_count = self._single(self.day_counts, "the number of days")
        walking = self._single(self.walking, "the walking limit")
        weights = {
            category: self._single(values, f"{_label(category)} places")
            for category, values in self.weights.items()
        }
        additions = self._place_additions()
        removals = list(dict.fromkeys(place_id for place_id, _ in self.removals))
        names = {place_id: name for place_id, _, name in self.additions}
        for place_id in removals:
            if place_id in additions:
                raise _clarify(
                    "contradiction",
                    f"Your request both adds and removes {names[place_id]}. Which one do you want?",
                )

        last_day = day_count or self.route.day_count
        for place_id, day in additions.items():
            if day is not None and day > last_day:
                raise _clarify(
                    "day_out_of_range",
                    f"The trip has {last_day} days. Which day should {names[place_id]} be "
                    "added to?",
                )

        saved = self.route.constraints.category_weights
        merged = {**saved, **weights}
        if all(merged.get(i, _DEFAULT_WEIGHT) == 0 for i in self.route.interests):
            interests = ", ".join(_label(i) for i in self.route.interests)
            raise _clarify(
                "all_interests_excluded",
                f"This leaves out all your interests ({interests}). Which kinds of places "
                "should the route include?",
            )

        notices = list(self.notices)
        new_places: list[PlaceAddition] = []
        for place_id, day in additions.items():
            if place_id in self.route_ids:  # BR-13: changes nothing and says so
                notices.append(EditNotice(code="place_already_in_route", place_id=place_id))
            else:
                new_places.append(PlaceAddition(place_id=place_id, day=day))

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

    def _place_additions(self) -> dict[int, int | None]:
        """Place ID → day; a place added to two different days is a contradiction."""
        days: dict[int, list[int]] = {}
        for place_id, day, _ in self.additions:
            days.setdefault(place_id, [])
            if day is not None:
                days[place_id].append(day)
        names = {place_id: name for place_id, _, name in self.additions}
        return {
            place_id: self._single(values, f"the day of {names[place_id]}")
            for place_id, values in days.items()
        }
