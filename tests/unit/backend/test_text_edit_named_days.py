"""Additions with a named day when the route is regenerated (WBS-6.2, #144; Q-91).

`on_named_days` moves each addition with a named day to that day, without a database.
"""

from app.text_edits.regenerate import on_named_days


def test_two_additions_on_each_others_named_days_swap() -> None:
    """Deniz on #164 (#205): place 1 is named for day 2 and place 2 for day 1, each alone on the
    other's day. Moving place 1 empties day 1, so day 2's place that is not on its named day goes
    there: both end on their named days, no `place_moved_to_another_day`."""
    assert on_named_days([[1], [2]], {1: 2, 2: 1}, {1, 2}) == [[2], [1]]
