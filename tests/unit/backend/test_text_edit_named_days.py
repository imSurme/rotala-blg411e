"""Additions with a named day when the route is regenerated (WBS-6.2, #144; Q-91).

`on_named_days` moves each addition with a named day to that day, without a database. Visits
marked as visited go back to their day with it too (FR-81, CR-23).
"""

from app.text_edits.apply import on_named_days


def test_two_additions_on_each_others_named_days_swap() -> None:
    """Deniz on #164 (#205): place 1 is named for day 2 and place 2 for day 1, each alone on the
    other's day. Moving place 1 empties day 1, so day 2's place that is not on its named day goes
    there: both end on their named days, no `place_moved_to_another_day`."""
    assert on_named_days([[1], [2]], {1: 2, 2: 1}, {1, 2}) == [[2], [1]]


def test_a_day_left_empty_takes_the_first_spare_place_that_is_not_planned() -> None:
    """CR-23: only places of day 1 are left to fill day 2, so an unused candidate does it."""
    assert on_named_days([[1], [2]], {1: 1, 2: 1}, {1, 2}, [2, 7, 8]) == [[1, 2], [7]]


def test_without_a_spare_place_the_visit_stays_where_it_is() -> None:
    assert on_named_days([[1], [2]], {1: 1, 2: 1}, {1, 2}, [1, 2]) == [[1], [2]]
