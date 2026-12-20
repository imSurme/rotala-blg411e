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
     visit; the first five cheaper ones for a paid visit when over budget, the first five shorter
     ones on a long day (candidates are best first);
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
- **Meal step (FR-39, CR-12, #185):** after the violations, also when there are none, a visit of a
  day with a meal break outside its window is moved to another day, where it adds the least
  travel, and the days are reordered (FR-38). A move is taken only when it gives fewer such meals,
  no violation that the route does not have already and no fewer scheduled required places; the
  best by FR-40 first, repeated while it helps. It never removes or replaces a visit, so the
  traveler never loses a place for a meal, and the steps for the travel alone (FR-40's last goal)
  never trade a meal for it.
- **BR-04:** a day keeps at least one visit and gets at most 13; a place appears once.
- **LLM corrections (BR-12):** when violations remain, `correct` may be asked, at most twice, for
  new visits per day; it gets the seconds left. An answer that comes back after the deadline, or
  has an unknown or repeated place, or the wrong number of days or visits, is ignored. A usable
  answer is reordered and repaired like the route, and kept only if it is better by FR-40.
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
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from app.route_engine.costs import lookup_fee
from app.route_engine.load import day_load_minutes
from app.route_engine.reorder import day_travel_minutes, reorder_day
from app.route_engine.timeline import DayCache
from app.route_engine.validate import VIOLATIONS, PlaceData, TripRules, Validation, validate_route
from app.route_engine.warning_codes import (
    BUDGET_EXCEEDED,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
)
from app.schemas.route import RouteWarning

MAX_LLM_CORRECTIONS = 2  # BR-12
MAX_VISITS_PER_DAY = 13  # BR-04
# Candidates tried per visit for a budget or day violation, best first (FR-22's order), so that a
# full 7-day route stays within BR-12's time; a closed visit may get any candidate.
REPLACEMENTS_PER_VISIT = 5

Days = list[list[int]]
# (visits per day, warnings, seconds left) -> new visits per day, or None without an answer.
Correct = Callable[[Days, list[RouteWarning], float], Sequence[Sequence[int]] | None]
Kind = Literal["move", "replace", "remove"]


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
    correct: Correct | None = None,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
) -> Repair:
    """Reorder and repair a route; keep the best one found. Implements FR-38 to FR-40 (BR-12).

    `required` are the traveler's required places; `candidates` are the places that may replace a
    visit, best first (FR-22). `data` must cover the visits and the candidates. `deadline` is
    the caller's (a `clock()` value): the LLM calls and the whole repair end then (BR-12, Q-77).
    The given route is always checked; after the deadline no other check starts. The best route
    by FR-40 is returned among those taken and those checked by a move or a replacement, also step
    by step; a route with a visit removed counts only when it ends a violation (reviews of #95).
    """
    search = _Search(data, rules, required, candidates, deadline, clock)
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
            if found.key < best.key:
                best = found
    return Repair(best.visits, best.validation, calls)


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
    ) -> None:
        self.data = data
        self.rules = rules
        self.required = required
        self.candidates = list(dict.fromkeys(candidates))
        self.fee = {
            c: lookup_fee(data.fees[c], rules.visitor_type, rules.eur_try_rate).amount_try
            for c in self.candidates
        }
        self.deadline = deadline
        self.clock = clock
        self.cache: DayCache = {}
        # the shortest route per `(no_route, -scheduled, violations, meals)` bucket among those
        # checked by a move or a replacement, also when the step was not taken, so that a shorter
        # route with a worse meal cannot hide a valid one (reviews of #95, #226); see `_keep`
        self.spares: dict[tuple[bool, int, int, int], _State] = {}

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
        if reordered.key <= plain.key and not _added_day_meal(plain, reordered):
            return reordered
        # one day's order may be worse (a meal outside its window, CR-12): try the days one by one
        # so that it does not stop the others or trade a late meal between days (review of #226)
        best = plain
        for index, visits in enumerate(order):
            if visits == best.visits[index]:
                continue
            if not self.time_left():
                break
            tried = self.state([visits if i == index else d for i, d in enumerate(best.visits)])
            if tried.key <= best.key:
                best = tried
        return best if best.key <= reordered.key else reordered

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
            state = self._reordered(found)  # `found` is checked already
            if state.key < best.key:
                best = state
        eligible = [
            s
            for s in self.spares.values()
            if s.key[:3] < best.key[:3] or (s.key[:3] == best.key[:3] and s.key[3] <= best.key[3])
        ]
        if eligible:
            spare = self._reordered(min(eligible, key=_travel_first))  # FR-38, like every route
            if _better_without_a_meal(spare, best):
                best = spare
        return self._meals(best)

    def _meals(self, state: _State) -> _State:
        """Move visits to bring meal breaks into their windows (FR-39, FR-40; CR-12, #185).

        Only moves to other days: a visit is never removed or replaced for a meal. A move counts
        when it has fewer meals outside their windows, no violation that the route does not have
        already (`_violations`) and no fewer scheduled required places; the best by FR-40 is
        taken and the days reordered (FR-38), while it helps and time is left (BR-12).
        """
        while state.key[3] > 0 and self.time_left():
            route = state.validation.route
            if route is None:  # pragma: no cover - a route that is not built has no meals
                break
            days = sorted(
                {w.day for w in route.warnings if w.code == MEAL_OUTSIDE_WINDOW and w.day}
            )
            moves = (
                moved
                for day in days
                for place in state.visits[day - 1]
                for moved in self._move_to_other_days(state, place)
            )
            better = [
                n
                for n in self._states(moves)
                if n.validation.route is not None
                and n.key[1] <= state.key[1]
                and n.key[3] < state.key[3]
                and _violations(n) <= _violations(state)
            ]
            if not better:
                break
            plain = min(better, key=lambda n: n.key)
            moved = self._reordered(plain)
            if not (_violations(moved) <= _violations(state)):
                moved = plain
            if moved.key >= state.key:  # pragma: no cover - reordering never makes it worse
                break
            state = moved
        return state

    def _keep(self, checked: Sequence[_State]) -> None:
        """Remember the shortest checked route per `(no_route, -scheduled, violations, meals)`
        bucket (FR-40). Only for routes made by moves and replacements: a visit is never removed
        only to save travel. They are compared as checked, and only the chosen spare is reordered:
        reordering each of them would take too long (BR-12). Keeping one per bucket stops a
        shorter route with a worse meal from hiding a valid shorter route (re-review of #226)."""
        for n in checked:
            bucket = n.key[:4]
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
            days
            for warning in state.validation.warnings
            if warning.code in VIOLATIONS
            for days in self._neighbors(state, warning, kind)
        )
        checked = list(self._states(visits))
        if kind != "remove":  # a move or replacement may be kept for its travel alone (FR-40)
            self._keep(checked)
        better = [
            n
            for n in checked
            if n.key[:3] < state.key[:3] or (shorter and _better_without_a_meal(n, state))
        ]
        return min(better, key=lambda n: n.key) if better else None

    def _shrink(self, state: _State, kinds: Sequence[Kind]) -> _State | None:
        """Make one budget, load or day-window violation smaller until it is gone."""
        for warning in state.validation.warnings:
            if _size(warning, state, self.rules) is None:
                continue
            current = state
            while True:
                size = _size(warning, current, self.rules)
                if size is None:  # the violation is gone, also when the time is up now
                    return current if current.key[:3] < state.key[:3] else None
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
            checked = list(self._states(self._neighbors(state, warning, kind)))
            if "remove" not in kinds:
                self._keep(checked)
            # no other violation may come in: while the violation is there, no more violations
            # than now; once it is gone, fewer
            smaller = [
                (after, n.key, i, n)
                for i, n in enumerate(checked)
                if n.validation.route is not None
                and ((after := _size(warning, n, self.rules)) is None or after < size)
                and (n.key[:3] < state.key[:3] if after is None else n.key[:3] <= state.key[:3])
            ]
            if smaller:
                # gone first, then the smallest violation, then FR-40, then the first found
                return min(smaller, key=lambda s: (s[0] is not None, s[0] or 0, s[1], s[2]))[3]
        return None

    def _states(self, visits: Iterator[Days]) -> Iterator[_State]:
        seen: set[tuple[tuple[int, ...], ...]] = set()
        for days in visits:
            if not self.time_left():
                return
            frozen = tuple(tuple(day) for day in days)
            if frozen not in seen:
                seen.add(frozen)
                yield self.state(days)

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
                    yield from self._replace(state, place, cheaper[:REPLACEMENTS_PER_VISIT])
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


def _better_without_a_meal(n: _State, state: _State) -> bool:
    """Better by FR-40 without trading a meal for the travel: more required places or fewer
    violations, or the same with no more meals outside their windows and a shorter travel. A step
    for the travel alone may replace a visit, and a visit is never replaced for a meal (CR-12)."""
    return n.key[:3] < state.key[:3] or (
        n.key[:3] == state.key[:3] and n.key[3] <= state.key[3] and n.key[4] < state.key[4]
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


def _travel_first(state: _State) -> tuple[bool, int, int, int, int]:
    """FR-40's key with the travel before the meals, to choose the spare (see `_keep`)."""
    unbuilt, required, violations, meals, travel = state.key
    return unbuilt, required, violations, travel, meals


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
