"""Repairing a generated or text-edited route (WBS-5.3c, issue #52).

Implements FR-39 and FR-40 (BR-04, BR-12, R-04) for UC-08 step 4. Manual edits are never
repaired (FR-53); the caller does not call this module for them.

- **Order of goals (FR-40):** a route is better when it schedules more required places, then has
  fewer violations (`Validation.violations`), then fewer meal breaks outside their windows
  (`MEAL_OUTSIDE_WINDOW`, CR-12), then a shorter total travel time. Required places
  count only when they are in the built timeline, and a list of visits that gives no route at all
  (`DAY_DOES_NOT_FIT`) is worse than any route that can be built (review of #95). The best route
  found is kept, with its warnings.
- **Repair steps (FR-39),** tried in this order, only where they can help the violation:
  1. move a visit: a closed visit to any position of any day; a visit of an overloaded or too
     long day to another day, where it adds the least travel;
  2. replace a visit that is not required with an unused candidate: any candidate for a closed
     visit; the first five cheaper ones for a paid visit when over budget, those near the day's
     other visits first (`_near_first`, #52); the first five shorter ones on a long day
     (candidates are best first);
  3. remove a visit that is not required (a paid one when over budget).
  A step is taken when it gives fewer violations; of the steps of the first kind that does, the
  best by FR-40 is taken, and the days are reordered again (FR-38). A budget, load or day-window
  violation that no single step removes is made smaller step by step, and those steps are taken
  only if the violation is gone at the end, so a budget that no fee can meet does not cost the
  traveler visits; replacements alone may still count for their travel (see Time). Replacing, also
  step by step, comes before removing: move, replace, replace step by step, remove, then replace
  or remove step by step. Only when none of these ends a violation, a move or replacement that
  keeps the violations and shortens the travel is taken (FR-40's last goal); a visit is never
  removed only to save travel. Every step ends a violation or shortens the travel, so the search
  ends.
- **Admission pricing (#176, #167):** a card or a shared ticket can make other steps help the
  budget, see `_admission_neighbors`. Steps for the budget or a meal never add an unknown fee.
  Another step, or the reordering, may make a card-only visit too
  late for its card when that ends a violation (FR-40 before FR-35, #221); a budget excess that
  only the lost price hides still counts as one, see `_Search._rank`.
- **Meal step (FR-39, CR-12, #185):** after the violations, also when there are none, a visit of a
  day with a meal break outside its window is moved to another day, where it adds the least
  travel, and the days are reordered (FR-38). A move is taken only when it gives fewer such meals,
  no violation that the route does not have already and no fewer scheduled required places; the
  best by FR-40 first, repeated while it helps. When no move helps, for example because the other
  days are full, a visit of that day and one of another day change places under the same
  conditions; the exchange that adds the least travel is tried first and the first one that
  helps is taken. A place of `fixed` (a visit marked as visited, FR-81) stays on its day in both.
  The meal step never removes or replaces a visit, so the traveler never loses a place for a meal,
  and the steps for the travel alone (FR-40's last goal) never trade a meal for it.
- **BR-04:** a day keeps at least one visit and gets at most 13; a place appears once.
- **LLM corrections (BR-12):** when violations remain, `correct` may be asked, at most twice, for
  new visits per day; it gets the seconds left. An answer that comes back after the deadline, or
  has an unknown or repeated place, or the wrong number of days or visits, is ignored. A usable
  answer is reordered and repaired like the route, and kept only if it is better by FR-40. With
  fewer visits it must schedule more required places or have fewer violations: like the engine's
  own steps, it never drops a place only for a meal or for less travel (review of #230).
  Building the prompt and calling the LLM is the caller's job (WBS-4.4).
- **Time (BR-12, R-04, Q-77):** `deadline` is the caller's (a `clock()` value) and has no
  default. After it no further route is checked and no day is reordered, and the LLM is not
  asked. The best route by FR-40 is returned among those taken and those checked by a move or a
  replacement, also step by step, so a shorter route checked just before the cutoff is not lost
  (reviews of #95); it is reordered while time is left (FR-38). A route with a visit removed
  counts only when it ends a violation. A route of 3 to 7 days of 6 visits is repaired in 1 to
  2 s on a laptop (28 Nov). A day is built once per repair (`DayCache`) for all the routes it
  validates; the reordering builds each day as day 1, so days 2 and later are built once more.

Required places that cannot be scheduled at all (FR-41) are named after an edit by
`route_engine.required` (Q-37), not here: the repair never removes a required place.
"""

import time
from collections.abc import Callable, Iterator, Sequence, Set
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from datetime import time as clock_time
from decimal import Decimal
from itertools import islice
from typing import Literal

from app.core.clock import ISTANBUL
from app.route_engine.admissions import ZERO, entry_in_time
from app.route_engine.costs import lookup_fee
from app.route_engine.load import day_load_minutes
from app.route_engine.reorder import day_travel_minutes, reorder_day
from app.route_engine.timeline import DayCache, choose_leg, walking_limit
from app.route_engine.validate import VIOLATIONS, PlaceData, TripRules, Validation, validate_route
from app.route_engine.warning_codes import (
    BUDGET_EXCEEDED,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
)
from app.schemas.admission_pricing import AdmissionPricingV1
from app.schemas.route import Route, RouteWarning

MAX_LLM_CORRECTIONS = 2  # BR-12
MAX_VISITS_PER_DAY = 13  # BR-04
# Candidates tried per visit for a budget or day violation, best first (FR-22's order), so that a
# full 7-day route stays within BR-12's time; a closed visit may get any candidate.
REPLACEMENTS_PER_VISIT = 5

Days = list[list[int]]
# (visits per day, warnings, seconds left) -> new visits per day, or None without an answer.
Correct = Callable[[Days, list[RouteWarning], float], Sequence[Sequence[int]] | None]
Kind = Literal["move", "replace", "remove"]
# FR-40: no route, -required scheduled, violations, newly unknown prices, late meals, travel.
Rank = tuple[bool, int, int, int, int, int]
SpareBucket = tuple[
    tuple[bool, int, int, int], frozenset[tuple[int, str]], frozenset[int], Decimal | None, bool
]


@dataclass(frozen=True)
class Repair:
    visits_by_day: Days
    validation: Validation
    llm_calls: int


@dataclass(frozen=True)
class _State:
    visits: Days
    validation: Validation
    # FR-40: no route, -required scheduled, violations, meals outside their windows, travel
    key: tuple[bool, int, int, int, int]


def repair_route(
    visits_by_day: Sequence[Sequence[int]],
    data: PlaceData,
    rules: TripRules,
    *,
    required: set[int],
    candidates: Sequence[int],
    fixed: Set[int] = frozenset(),
    correct: Correct | None = None,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
) -> Repair:
    """Reorder and repair a route; keep the best one found. Implements FR-38 to FR-40 (BR-12).

    `required` are the traveler's required places; `candidates` are the places that may replace a
    visit, best first (FR-22). The meal step leaves the places of `fixed` on their days: the
    caller puts them back there (FR-81), and a place exchanged for one would stay too (review of
    #310). `data` must cover the visits and the candidates. `deadline` is
    the caller's (a `clock()` value): the LLM calls and the whole repair end then (BR-12, Q-77).
    The given route is always checked; after the deadline no other check starts. The best route
    by FR-40 is returned among those taken and those checked by a move or a replacement, also step
    by step; a route with a visit removed counts only when it ends a violation (reviews of #95).
    """
    search = _Search(data, rules, required, candidates, deadline, clock, fixed)
    best = search.repair(search.evaluate(visits_by_day))
    calls = 0
    allowed = {p for day in visits_by_day for p in day} | set(candidates)
    while correct is not None and calls < MAX_LLM_CORRECTIONS and best.validation.violations > 0:
        seconds_left = search.deadline - clock()
        if seconds_left <= 0:
            break
        answer = correct(
            [day[:] for day in best.visits], list(best.validation.warnings), seconds_left
        )
        calls += 1
        if not search.time_left():  # the answer came too late (BR-12)
            break
        if _usable(answer, len(visits_by_day), allowed):
            found = search.repair(search.evaluate(answer))  # type: ignore[arg-type]
            rank, now = search._rank(best, found), search._rank(best, best)
            if _visit_count(found) < _visit_count(best):
                rank, now = rank[:3], now[:3]  # no visit goes for a meal or the travel alone
            if rank < now:
                best = found
    return Repair(best.visits, best.validation, calls)


def _visit_count(state: _State) -> int:
    return sum(len(day) for day in state.visits)


def _usable(answer: Sequence[Sequence[int]] | None, days: int, allowed: set[int]) -> bool:
    """An LLM correction has the trip's days, 1-13 visits a day, each place once, and only
    places of the route or the candidates. Implements BR-04, FR-25."""
    if answer is None or len(answer) != days:
        return False
    places = [p for day in answer for p in day]
    return (
        all(1 <= len(day) <= MAX_VISITS_PER_DAY for day in answer)
        and len(places) == len(set(places))
        and set(places) <= allowed
    )


class _Search:
    def __init__(
        self,
        data: PlaceData,
        rules: TripRules,
        required: set[int],
        candidates: Sequence[int],
        deadline: float,
        clock: Callable[[], float],
        fixed: Set[int] = frozenset(),
    ) -> None:
        self.data = data
        self.fixed = fixed
        self.rules = rules
        self.required = required
        self.candidates = list(dict.fromkeys(candidates))
        self.fee = {
            c: lookup_fee(data.fees[c], rules.visitor_type, rules.eur_try_rate).amount_try
            for c in self.candidates
        }
        catalog = rules.admission_catalog
        if catalog is not None:
            # Quote each place once, not once per checked route: the repair has seconds (BR-12).
            quoted = {
                p: fees
                if fees.retained_quote is not None
                else replace(
                    fees,
                    retained_quote=lookup_fee(fees, rules.visitor_type, rules.eur_try_rate).quote(
                        rules.eur_try_rate
                    ),
                )
                for p, fees in data.fees.items()
            }
            self.data = replace(data, fees=quoted)
        self.card = catalog.cards.get(rules.visitor_type) if catalog else None
        coverage = self.card.coverage if self.card else {}
        self.card_places = {
            p: rule
            for p, fees in data.fees.items()
            if fees.identity and (rule := coverage.get(fees.identity)) and rule.confirmed
        }
        place_of = {fees.identity: p for p, fees in data.fees.items() if fees.identity}
        self.partners: dict[int, set[int]] = {}  # the two places of a shared ticket (#167)
        for rule in catalog.shared_tickets if catalog else ():
            if rule.parent in place_of and rule.dependent in place_of:
                parent, dependent = place_of[rule.parent], place_of[rule.dependent]
                self.partners.setdefault(parent, set()).add(dependent)
                self.partners.setdefault(dependent, set()).add(parent)
        self.deadline = deadline
        self.clock = clock
        self.cache: DayCache = {}
        # the shortest route per `(no_route, -scheduled, violations, meals)` bucket among those
        # checked by a move or a replacement, also when the step was not taken, so that a shorter
        # route with a worse meal cannot hide a valid one (reviews of #95, #226); see `_keep`
        self.spares: dict[SpareBucket, _State] = {}

    def time_left(self) -> bool:
        return self.clock() < self.deadline

    # --- evaluating a route -------------------------------------------------------------------

    def state(self, visits: Sequence[Sequence[int]]) -> _State:
        """Validate the visits and rank them by FR-40's order of goals. Implements FR-40.

        A route that cannot be built comes after every route that can; the required places are
        counted in the built timeline (review of #95).
        """
        days = [list(day) for day in visits]
        validation = validate_route(days, self.data, self.rules, cache=self.cache)
        route = validation.route
        if route is not None:
            travel = route.total_travel_minutes
            planned = [s.place_id for day in route.days for s in day.stops if s.kind == "visit"]
        else:
            travel = sum(day_travel_minutes(day, self.data.travel, self.rules) for day in days)
            planned = [p for day in days for p in day]
        scheduled = sum(p in self.required for p in planned)
        meals = sum(w.code == MEAL_OUTSIDE_WINDOW for w in validation.warnings)
        key = (route is None, -scheduled, validation.violations, meals, travel)
        return _State(days, validation, key)

    def _rank(self, before: _State, after: _State) -> Rank:
        """FR-40's order of goals for a route made from `before`, with FR-35's rule for lost prices.

        A budget excess hidden by a lost price still counts as a violation. With equal
        violations, prefer fewer newly unknown prices before late meals or travel (#221).
        The order depends on `before`: compare only ranks with the same `before`.
        """
        no_route, missing, violations, meals, travel = after.key
        if before is after:
            return no_route, missing, violations, 0, meals, travel
        hidden = _hides_excess(before, after, self.rules.budget_try)
        unknown = _unknown_costs(after)
        return (
            no_route,
            missing,
            violations + hidden,
            len(unknown - _unknown_costs(before)) if unknown else 0,
            meals,
            travel,
        )

    def evaluate(self, visits: Sequence[Sequence[int]]) -> _State:
        """The state of the visits after reordering each day (FR-38), unless that is worse."""
        return self._reordered(self.state(visits))

    def _reordered(self, plain: _State) -> _State:
        """Reorder a checked route's days (FR-38) while time is left, day by day. No day's
        reordering and no check starts after the deadline, and a reordering that ends after it is
        not used (R-04, second review of #95). When the reordered route is worse by FR-40, each
        day's new order is tried alone and kept if it is not worse (review of #226).
        """
        order = [list(day) for day in plain.visits]
        for index, visits in enumerate(plain.visits):
            if not self.time_left():
                return plain
            order[index] = reorder_day(
                visits,
                self.rules.start_date + timedelta(days=index),
                self.data,
                self.rules,
                deadline=self.deadline,
                clock=self.clock,
                cache=self.cache,
            )
        if not self.time_left():
            return plain
        reordered = self.state(order)
        joint_rank = self._rank(plain, reordered)
        plain_rank = self._rank(plain, plain)
        if joint_rank <= plain_rank and not joint_rank[3] and not _added_day_meal(plain, reordered):
            return reordered
        # Try the days one by one so a worse meal or price on one day does not stop the others.
        best = plain
        for index, visits in enumerate(order):
            if visits == best.visits[index]:
                continue
            if not self.time_left():
                break
            tried = self.state([visits if i == index else d for i, d in enumerate(best.visits)])
            if self._rank(best, tried) <= self._rank(best, best):
                best = tried
        best_rank = self._rank(plain, best)
        if best_rank > plain_rank:
            best, best_rank = plain, plain_rank
        # A joint order can fix a violation that independent reordering cannot. When the
        # violation counts are equal, keep every price preserved by the independent orders.
        if joint_rank[:3] < best_rank[:3] or (
            joint_rank < best_rank and _unknown_costs(reordered) <= _unknown_costs(best)
        ):
            return reordered
        return best

    # --- the repair loop ----------------------------------------------------------------------

    def repair(self, start: _State) -> _State:
        state = best = start
        self.spares = {}  # an earlier repair has compared its own (LLM corrections)
        while state.validation.violations > 0 and self.time_left():
            found = (
                self._step(state, "move")
                or self._step(state, "replace")
                or self._shrink(state, ("replace",))
                or self._step(state, "remove")
                or self._shrink(state, ("replace", "remove"))
                or self._step(state, "move", shorter=True)
                or self._step(state, "replace", shorter=True)
            )
            if found is None:
                break
            reordered = self._reordered(found)
            state = reordered if self._rank(state, reordered) <= self._rank(state, found) else found
            if self._rank(best, state) < self._rank(best, best):
                best = state
        now = self._rank(best, best)
        eligible = [
            (rank, s)
            for s in self.spares.values()
            if (rank := self._rank(best, s))[:3] < now[:3]
            or (rank[:3] == now[:3] and rank[4] <= now[4])
        ]
        if eligible:
            _, plain = min(eligible, key=lambda pair: _travel_first(pair[0]))
            spare = self._reordered(plain)  # FR-38, like every route taken
            if _better_without_a_meal(self._rank(best, spare), now):
                best = spare
        return self._meals(best)

    def _meals(self, state: _State) -> _State:
        """Move visits to bring meal breaks into their windows (FR-39, FR-40; CR-12, #185).

        Only moves to other days, or, when none helps, exchanges with a visit of another day: a
        visit is never removed or replaced for a meal. A move or an exchange counts when it has
        fewer meals outside their windows, no violation that the route does not have already, no
        fewer scheduled required places and no newly unknown fee. Check violations and fees again
        after reordering (FR-38). Repeat while it helps and time is left (BR-12).
        """
        while state.key[3] > 0 and self.time_left():
            route = state.validation.route
            if route is None:  # pragma: no cover - a route that is not built has no meals
                break
            days = sorted(
                {w.day for w in route.warnings if w.code == MEAL_OUTSIDE_WINDOW and w.day}
            )
            moves = (
                (MEAL_OUTSIDE_WINDOW, moved)
                for day in days
                for place in state.visits[day - 1]
                if place not in self.fixed
                for moved in self._move_to_other_days(state, place)
            )
            violations = _violations(state)
            better = list(self._better_meals(moves, state))
            if not better:
                exchanges = (
                    (MEAL_OUTSIDE_WINDOW, exchanged)
                    for exchanged in self._exchange_with_other_days(state, days)
                )
                better = list(islice(self._better_meals(exchanges, state), 1))
            if not better:
                break
            plain = min(better, key=lambda n: self._rank(state, n))
            moved = self._reordered(plain)
            if not (
                _violations(moved) <= violations and _unknown_costs(moved) <= _unknown_costs(state)
            ):
                moved = plain
            if moved.key >= state.key:  # pragma: no cover - reordering never makes it worse
                break
            state = moved
        return state

    def _better_meals(self, steps: Iterator[tuple[str, Days]], state: _State) -> Iterator[_State]:
        """The routes with fewer meals outside their windows, no violation that `state` does not
        have and no fewer scheduled required places (FR-39)."""
        violations = _violations(state)
        for n in self._states(steps, state):
            if (
                n.validation.route is not None
                and n.key[1] <= state.key[1]
                and n.key[3] < state.key[3]
                and _violations(n) <= violations
            ):
                yield n

    def _keep(self, checked: Sequence[_State]) -> None:
        """Keep the shortest move or replacement per FR-40 bucket for later reordering (BR-12).

        Keep different unknown costs in separate buckets. Whether those costs hide a budget
        excess depends on the route a spare is eventually compared with (FR-35).
        """
        for n in checked:
            route = n.validation.route
            pricing = route.admission_pricing if route else None
            unpriced = _unpriced_card_visits(n)
            # If the card purchase disappears, adding back its old price may exceed the budget.
            without_card = (
                n.validation.total_try if unpriced and pricing and not pricing.purchase else None
            )
            unknown = _unknown_costs(n)
            bucket = (
                n.key[:4],
                frozenset(unknown),
                frozenset(unpriced),
                without_card,
                bool(unknown) and _over_budget(n),
            )
            kept = self.spares.get(bucket)
            if kept is None or n.key[4] < kept.key[4]:
                self.spares[bucket] = n

    def _step(self, state: _State, kind: Kind, *, shorter: bool = False) -> _State | None:
        """The best single step of one kind that gives fewer violations (FR-40 among them).

        With `shorter`, a step that keeps the required places and the violations but shortens the
        travel also counts (FR-40's last goal; review of #95). The best route checked by a move or
        a replacement is kept as the spare, also when this returns None.
        """
        visits = (
            (warning.code, days)
            for warning in state.validation.warnings
            if warning.code in VIOLATIONS
            for days in self._neighbors(state, warning, kind)
        )
        checked = list(self._states(visits, state))
        if kind != "remove":  # a move or replacement may be kept for its travel alone (FR-40)
            self._keep(checked)
        now = self._rank(state, state)
        better = [
            (rank, i, n)
            for i, n in enumerate(checked)
            if (rank := self._rank(state, n))[:3] < now[:3]
            or (shorter and _better_without_a_meal(rank, now))
        ]
        return min(better, key=lambda b: b[:2])[2] if better else None

    def _shrink(self, state: _State, kinds: Sequence[Kind]) -> _State | None:
        """Make one budget, load or day-window violation smaller until it is gone."""
        for warning in state.validation.warnings:
            if _size(warning, state, self.rules) is None:
                continue
            current = state
            while True:
                size = _size(warning, current, self.rules)
                if size is None:  # the violation is gone, also when the time is up now
                    return current if self._rank(state, current)[:3] < state.key[:3] else None
                if not self.time_left():
                    break
                step = self._smaller(current, warning, size, kinds)
                if step is None:
                    break
                current = step
        return None

    def _smaller(
        self, state: _State, warning: RouteWarning, size: Decimal, kinds: Sequence[Kind]
    ) -> _State | None:
        """The step that makes the violation smallest. The best route checked is kept as the spare
        when no visit can have been removed on the way (only replacements)."""
        for kind in kinds:
            neighbors = ((warning.code, days) for days in self._neighbors(state, warning, kind))
            checked = list(self._states(neighbors, state))
            if "remove" not in kinds:
                self._keep(checked)
            # no other violation may come in: while the violation is there, no more violations
            # than now; once it is gone, fewer
            smaller = [
                (after, rank, i, n)
                for i, n in enumerate(checked)
                if n.validation.route is not None
                and (
                    (after := _size(warning, n, self.rules)) is None
                    or after < size
                    or (after == size and _card_plateau(warning, state, n))
                )
                and (rank := self._rank(state, n))
                and (rank[:3] < state.key[:3] if after is None else rank[:3] <= state.key[:3])
            ]
            if smaller:
                # gone first, then the smallest violation, then FR-40, then the first found
                return min(smaller, key=lambda s: (s[0] is not None, s[0] or 0, s[1], s[2]))[3]
        return None

    def _states(self, visits: Iterator[tuple[str, Days]], original: _State) -> Iterator[_State]:
        """Yield each eligible proposed route once. Budget and meal steps keep known fees.

        Other steps may introduce unknown costs when they end a violation (`_rank`).
        """
        seen: set[tuple[tuple[int, ...], ...]] = set()
        unknown = _unknown_costs(original)
        for code, days in visits:
            if not self.time_left():
                return
            frozen = tuple(tuple(day) for day in days)
            if frozen in seen:
                continue
            candidate = self.state(days)
            if (
                code in (BUDGET_EXCEEDED, MEAL_OUTSIDE_WINDOW)
                and not _unknown_costs(candidate) <= unknown
            ):
                continue  # another violation may still propose this route
            seen.add(frozen)
            yield candidate

    # --- the steps that can help a violation (FR-39, BR-04) -----------------------------------

    def _neighbors(self, state: _State, warning: RouteWarning, kind: Kind) -> Iterator[Days]:
        route = state.validation.route
        if warning.code == PLACE_CLOSED and route is not None and warning.day and warning.position:
            place = route.days[warning.day - 1].stops[warning.position - 1].place_id
            if place is None:  # pragma: no cover - a closed stop is always a visit
                return
            if kind == "move":
                yield from self._move_anywhere(state, place)
            elif kind == "replace":
                yield from self._replace(state, place, self._unused(state))
            else:
                yield from self._remove(state, place)
        elif warning.code == BUDGET_EXCEEDED and route is not None:
            if route.admission_pricing is not None:
                yield from self._admission_neighbors(state, kind, route, route.admission_pricing)
                return
            cost = {
                stop.place_id: stop.cost_try
                for day in route.days
                for stop in day.stops
                if stop.place_id is not None and stop.cost_try
            }
            paid = sorted(cost, key=lambda p: -cost[p])  # type: ignore[operator]
            for place in paid:
                if kind == "replace":
                    cheaper = [
                        c
                        for c in self._unused(state)
                        if (fee := self.fee[c]) is not None and fee < cost[place]  # type: ignore[operator]
                    ]
                    near = self._near_first(state, place, cheaper)
                    yield from self._replace(state, place, near[:REPLACEMENTS_PER_VISIT])
                elif kind == "remove":
                    yield from self._remove(state, place)
        elif warning.code in VIOLATIONS and warning.day is not None:  # a day too long or too full
            day = state.visits[warning.day - 1]
            for place in list(day):
                if kind == "move":
                    yield from self._move_to_other_days(state, place)
                elif kind == "replace":
                    minutes = self.data.visit_minutes[place]
                    shorter = [
                        c for c in self._unused(state) if self.data.visit_minutes[c] < minutes
                    ]
                    yield from self._replace(state, place, shorter[:REPLACEMENTS_PER_VISIT])
                else:
                    yield from self._remove(state, place)

    def _admission_neighbors(
        self, state: _State, kind: Kind, route: Route, pricing: AdmissionPricingV1
    ) -> Iterator[Days]:
        """Propose budget repairs for FR-39; validation prices the whole resulting route.

        A visit that no card or shared ticket can change is treated as without admission pricing.
        Only these proposals are added, because each check takes time (BR-12): a move that brings
        a late card visit before its cutoff, a covered visit into the card's days or a shared pair
        together, and a covered or paired place in either direction of a replacement.
        """
        costs = {
            visit.place_id: (visit.effective_admission_try or ZERO)
            + sum((extra.quote.amount_try or ZERO for extra in visit.additional_charges), ZERO)
            for visit in pricing.visits
        }
        present = set(costs)
        covered = present & self.card_places.keys()
        paired = {p for p in present if self.partners.get(p, set()) & present}
        ranked = sorted(costs, key=lambda p: (p not in covered | paired, -costs[p]))
        late = {
            stop.place_id
            for day in route.days
            for stop in day.stops
            if stop.place_id in covered and not self._in_time(stop.place_id, stop.arrival_minute)
        }
        late_days = {p for day in state.visits if late & set(day) for p in day}
        if kind == "move":
            waived = {
                p
                for v in pricing.visits
                if v.admission == "shared_ticket"
                for p in (v.place_id, v.shared_ticket_parent_place_id)
            }
            expires = self._card_can_expire(len(state.visits))
            for place in ranked:
                if place in late_days:
                    yield from self._move_within_day(state, place)
                if place in late | (paired - waived) or (expires and place in covered):
                    yield from self._move_to_other_days(state, place)
            return

        unused = self._unused(state) if kind == "replace" else []
        linked = [
            p
            for p in unused
            if (covered and p in self.card_places) or self.partners.get(p, set()) & present
        ][:REPLACEMENTS_PER_VISIT]
        unpriced = _unpriced_card_visits(state)
        for place in ranked:
            if place in unpriced:
                continue
            can_change = place in covered | paired
            if kind == "remove":
                if costs[place] > ZERO or can_change or place in late_days:
                    yield from self._remove(state, place)
                continue
            if costs[place] == ZERO and not can_change and pricing.purchase is not None:
                continue  # the card is bought and the visit is free: nothing to gain
            cheaper = [
                p
                for p in unused
                if (fee := self.fee[p]) is not None and (fee < costs[place] or can_change)
            ]
            near = self._near_first(state, place, cheaper)[:REPLACEMENTS_PER_VISIT]
            yield from self._replace(state, place, list(dict.fromkeys([*near, *linked])))

    def _near_first(self, state: _State, place: int, candidates: list[int]) -> list[int]:
        """The candidates for the visit's place, those near its day's other visits first (FR-39).

        First the candidates in walking distance of another visit of the day (FR-33's limit), in
        their own order (FR-22), then the others, the nearest first. A preference only: no
        candidate is left out. Without it a budget repair took cheap places from other parts of
        the city (#52, #196).
        """
        others = [p for day in state.visits if place in day for p in day if p != place]
        if not others:
            return candidates
        travel, times = self.data.travel, self.rules.times
        limit = walking_limit(self.rules.max_walking_minutes, times.walking_limit)

        def distance(candidate: int) -> int:
            legs = [
                choose_leg(
                    travel.walking[(other, candidate)],
                    travel.driving[(other, candidate)],
                    limit,
                    times.car_ride_minutes,
                )
                for other in others
            ]
            if any(mode == "walking" for mode, _ in legs):
                return 0
            return min(estimate.minutes for _, estimate in legs)

        return sorted(candidates, key=distance)

    def _in_time(self, place: int, arrival_minute: int) -> bool:
        return self.card is None or entry_in_time(
            self.card, self.card_places[place], arrival_minute
        )

    def _card_can_expire(self, days: int) -> bool:
        """Whether a card that starts on day 1 ends before the trip does."""
        if self.card is None:
            return False
        start = datetime.combine(self.rules.start_date, clock_time(), ISTANBUL)
        return self.card.validity.end(start) < start + timedelta(days=days)

    def _unused(self, state: _State) -> list[int]:
        used = {p for day in state.visits for p in day}
        return [c for c in self.candidates if c not in used]

    def _without(self, state: _State, place: int) -> tuple[int, Days] | None:
        """The day of the place and the visits without it; None if its day would be empty."""
        origin = next(i for i, day in enumerate(state.visits) if place in day)
        days = [list(day) for day in state.visits]
        days[origin].remove(place)
        return (origin, days) if days[origin] else None

    def _move_anywhere(self, state: _State, place: int) -> Iterator[Days]:
        origin = next(i for i, day in enumerate(state.visits) if place in day)
        days = [list(day) for day in state.visits]
        days[origin].remove(place)
        for target, day in enumerate(days):
            if target != origin and (not days[origin] or len(day) >= MAX_VISITS_PER_DAY):
                continue
            for index in range(len(day) + 1):
                moved = [list(d) for d in days]
                moved[target].insert(index, place)
                if moved != state.visits:
                    yield moved

    def _move_within_day(self, state: _State, place: int) -> Iterator[Days]:
        """Try the earliest and latest positions for a budget-changing arrival (FR-39)."""
        found = self._without(state, place)
        if found is None:
            return
        origin, days = found
        for order in ([place, *days[origin]], [*days[origin], place]):
            if order != state.visits[origin]:
                yield [order if i == origin else day for i, day in enumerate(days)]

    def _move_to_other_days(self, state: _State, place: int) -> Iterator[Days]:
        """To each other day, where the visit adds the least travel (ties: the earliest)."""
        found = self._without(state, place)
        if found is None:
            return
        origin, days = found
        for target, day in enumerate(days):
            if target == origin or len(day) >= MAX_VISITS_PER_DAY:
                continue
            options = [[*day[:index], place, *day[index:]] for index in range(len(day) + 1)]
            best = min(options, key=lambda o: day_travel_minutes(o, self.data.travel, self.rules))
            yield [best if i == target else d for i, d in enumerate(days)]

    def _exchange_with_other_days(self, state: _State, late: Sequence[int]) -> Iterator[Days]:
        """Each visit of the days `late` (from 1) with each visit of every other day, the least
        travel first. The visit that comes is tried at every position of the late day, because
        its place decides when lunch can start; the one that goes only where it adds the least
        travel."""

        def travel(day: Sequence[int]) -> int:
            return day_travel_minutes(day, self.data.travel, self.rules)

        def insertions(day: Sequence[int], place: int) -> Days:
            return [[*day[:i], place, *day[i:]] for i in range(len(day) + 1)]

        before = [travel(day) for day in state.visits]
        found: list[tuple[int, int, list[int], int, list[int]]] = []
        for origin in (number - 1 for number in late):
            for target, other in enumerate(state.visits):
                if target == origin:
                    continue
                for goes in (p for p in state.visits[origin] if p not in self.fixed):
                    stays = [p for p in state.visits[origin] if p != goes]
                    for comes in (p for p in other if p not in self.fixed):
                        new_other = min(
                            insertions([p for p in other if p != comes], goes), key=travel
                        )
                        added = travel(new_other) - before[origin] - before[target]
                        found.extend(
                            (added + travel(day), origin, day, target, new_other)
                            for day in insertions(stays, comes)
                        )
        for _, origin, day, target, new_other in sorted(found, key=lambda option: option[0]):
            changed = {origin: day, target: new_other}
            yield [changed.get(i, d) for i, d in enumerate(state.visits)]

    def _replace(self, state: _State, place: int, candidates: list[int]) -> Iterator[Days]:
        if place in self.required:
            return
        for candidate in candidates:
            yield [[candidate if p == place else p for p in day] for day in state.visits]

    def _remove(self, state: _State, place: int) -> Iterator[Days]:
        if place in self.required:
            return
        found = self._without(state, place)
        if found is not None:
            yield found[1]


def _unpriced_card_visits(state: _State) -> set[int]:
    """The card-only visits that the card cannot pay, so their admission is unknown (FR-35)."""
    route = state.validation.route
    pricing = route.admission_pricing if route else None
    if pricing is None or not pricing.mandatory:
        return set()
    return {
        v.place_id for v in pricing.visits if v.requires_card and v.effective_admission_try is None
    }


def _unknown_costs(state: _State) -> set[tuple[int, str]]:
    """The admissions and extra charges with an unknown price; they are not in the total."""
    route = state.validation.route
    pricing = route.admission_pricing if route else None
    if pricing is None:
        return set()
    admissions = {
        (v.place_id, "admission") for v in pricing.visits if v.effective_admission_try is None
    }
    return admissions | {
        (v.place_id, f"extra {extra.code}")
        for v in pricing.visits
        for extra in v.additional_charges
        if extra.quote.amount_try is None
    }


def _hides_excess(before: _State, after: _State, budget: Decimal) -> bool:
    """Whether the budget may be met only because a price became unknown (FR-35).

    When only visits previously paid for by the card lose their price, the lost payment is the
    card, and only if no other visit still buys it. The size of any other unknown price is unknown.
    """
    if not _over_budget(before) or _over_budget(after):
        return False
    lost = _unknown_costs(after) - _unknown_costs(before)
    old, new = before.validation.route, after.validation.route
    if not lost or old is None or new is None:
        return False
    if old.admission_pricing is None or new.admission_pricing is None:  # pragma: no cover
        return False  # one set of rules prices both routes
    bought = old.admission_pricing.purchase
    if bought is None:
        return True
    lost_card_admissions = {
        (p, "admission")
        for p in _unpriced_card_visits(after).intersection(bought.covered_place_ids)
    }
    if not lost <= lost_card_admissions:
        return True
    return (
        new.admission_pricing.purchase is None
        and new.total_cost_try + bought.quote.price_try > budget
    )


def _over_budget(state: _State) -> bool:
    return any(warning.code == BUDGET_EXCEEDED for warning in state.validation.warnings)


def _card_plateau(warning: RouteWarning, before: _State, after: _State) -> bool:
    """FR-39: a step toward dropping a purchase can cost the same while the card remains."""
    if warning.code != BUDGET_EXCEEDED:
        return False
    old, new = before.validation.route, after.validation.route
    if old is None or new is None or old.admission_pricing is None or new.admission_pricing is None:
        return False
    bought, still_bought = old.admission_pricing.purchase, new.admission_pricing.purchase
    return (
        bought is not None
        and still_bought is not None
        and len(still_bought.covered_place_ids) < len(bought.covered_place_ids)
    )


def _better_without_a_meal(candidate: Rank, current: Rank) -> bool:
    """Accept a travel-only gain only if meal placement and pricing also hold (CR-12, CR-07)."""
    return candidate[:3] < current[:3] or (
        candidate[:3] == current[:3]
        and candidate[3] <= current[3]
        and candidate[4] <= current[4]
        and candidate[5] < current[5]
    )


def _violations(state: _State) -> set[tuple[str, int | None]]:
    """The route's violations, so that one is not traded for another (review of #226): a closed
    visit by its place, a budget excess once, the others by their day."""
    route = state.validation.route
    found: set[tuple[str, int | None]] = set()
    for w in state.validation.warnings:
        if w.code not in VIOLATIONS:
            continue
        if w.code == PLACE_CLOSED and route is not None and w.day and w.position:
            found.add((w.code, route.days[w.day - 1].stops[w.position - 1].place_id))
        elif w.code == BUDGET_EXCEEDED:
            found.add((w.code, None))
        else:
            found.add((w.code, w.day))
    return found


def _day_meals(state: _State) -> dict[int, int]:
    counts: dict[int, int] = {}
    for w in state.validation.warnings:
        if w.code == MEAL_OUTSIDE_WINDOW and w.day:
            counts[w.day] = counts.get(w.day, 0) + 1
    return counts


def _added_day_meal(before: _State, after: _State) -> bool:
    """Whether reordering added a meal outside its window on any day (re-review of #226)."""
    old = _day_meals(before)
    return any(count > old.get(day, 0) for day, count in _day_meals(after).items())


def _travel_first(rank: Rank) -> tuple[bool, int, int, int, int, int]:
    """Choose a spare among eligible meal counts, keeping the pricing tie-breaker."""
    unbuilt, required, violations, lost_price, meals, travel = rank
    return unbuilt, required, violations, lost_price, travel, meals


def _size(warning: RouteWarning, state: _State, rules: TripRules) -> Decimal | None:
    """How far a budget, load or day-window violation is over its limit; None when it is not
    there (or is of another kind)."""
    validation = state.validation
    route = validation.route
    if route is None or warning.code not in (BUDGET_EXCEEDED, DAY_OVERLOADED, DAY_WINDOW_EXCEEDED):
        return None
    present = any(w.code == warning.code and w.day == warning.day for w in validation.warnings)
    if not present:
        return None
    if warning.code == BUDGET_EXCEEDED:
        return route.total_cost_try - rules.budget_try
    day = next(d for d in route.days if d.day_number == warning.day)
    if warning.code == DAY_OVERLOADED:
        return Decimal(day_load_minutes(day) - rules.load_limit)
    return Decimal(max(stop.departure_minute for stop in day.stops) - rules.times.day_end)
