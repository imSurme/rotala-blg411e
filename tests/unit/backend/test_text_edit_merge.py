"""Merging a parsed text edit into the route's trip and constraints (WBS-6.2, #144).

`merge_edit` turns the parser's `RouteEdit` (absolute values) into the route's new budget, days,
interests and `RouteConstraints`, without a database: BR-06 moves places between the required and
removed lists, Q-85 adds a category outside the interests with its weight, and "No X" for a
category that is not an interest changes nothing and says so. It also says whether the edit needs
the route LLM (Q-82: a category weight or more days) and whether anything changes at all.
"""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from app.llm.edit_parser import PlaceAddition, RouteEdit
from app.text_edits.apply import Notice, merge_edit

STORED: dict[str, Any] = {
    "category_weights": {"museum": 2},
    "max_walking_minutes": 15,
    "required_place_ids": [1, 2],
    "removed_place_ids": [9],
}


def route(**changes: Any) -> Any:
    data = {
        "budget_try": Decimal("15000.00"),
        "day_count": 3,
        "constraints": STORED,
    } | changes
    return SimpleNamespace(**data)


INTERESTS = ["museum", "palace"]


def test_an_empty_edit_changes_nothing() -> None:
    merged = merge_edit(route(), INTERESTS, RouteEdit())

    assert not merged.changed
    assert not merged.regenerate
    assert merged.budget_try == Decimal("15000.00")
    assert merged.day_count == 3
    assert merged.interests == INTERESTS
    assert merged.constraints == STORED


def test_budget_days_and_walking_come_from_the_edit() -> None:
    edit = RouteEdit(budget_try=Decimal("2600.00"), day_count=2, max_walking_minutes=10)

    merged = merge_edit(route(), INTERESTS, edit)

    assert merged.changed
    assert (merged.budget_try, merged.day_count) == (Decimal("2600.00"), 2)
    assert merged.constraints["max_walking_minutes"] == 10
    assert merged.constraints["category_weights"] == {"museum": 2}


def test_a_removed_place_is_no_longer_required_and_an_added_one_no_longer_removed() -> None:
    """BR-06: a removal is kept for later edits; an addition is required (FR-23)."""
    edit = RouteEdit(remove_place_ids=[1], add_places=[PlaceAddition(place_id=9, day=2)])

    merged = merge_edit(route(), INTERESTS, edit)

    assert merged.changed
    assert merged.constraints["required_place_ids"] == [2, 9]
    assert merged.constraints["removed_place_ids"] == [1]


def test_fewer_days_a_budget_or_walking_do_not_need_the_route_llm() -> None:
    """Q-82: these are applied to the stored route."""
    edit = RouteEdit(
        budget_try=Decimal("9000.00"),
        day_count=2,
        max_walking_minutes=5,
        remove_place_ids=[1],
        add_places=[PlaceAddition(place_id=7)],
    )

    assert not merge_edit(route(), INTERESTS, edit).regenerate


def test_more_days_need_the_route_llm() -> None:
    assert merge_edit(route(), INTERESTS, RouteEdit(day_count=4)).regenerate


def test_a_changed_weight_of_an_interest_needs_the_route_llm() -> None:
    merged = merge_edit(route(), INTERESTS, RouteEdit(category_weights={"palace": 0}))

    assert merged.regenerate
    assert merged.constraints["category_weights"] == {"museum": 2, "palace": 0}
    assert merged.interests == INTERESTS


def test_the_weight_a_category_already_has_changes_nothing() -> None:
    """ "More museums" when museums are already preferred: no regeneration, no new version."""
    merged = merge_edit(route(), INTERESTS, RouteEdit(category_weights={"museum": 2}))

    assert not merged.changed
    assert not merged.regenerate


def test_more_of_a_category_outside_the_interests_adds_it_with_weight_2() -> None:
    """Q-85: "more parks" adds parks to the interests, preferred."""
    merged = merge_edit(route(), INTERESTS, RouteEdit(category_weights={"park": 2}))

    assert merged.changed
    assert merged.regenerate
    assert merged.interests == ["museum", "palace", "park"]
    assert merged.constraints["category_weights"] == {"museum": 2, "park": 2}
    assert merged.notices == []


def test_no_category_that_is_not_an_interest_changes_nothing_and_says_so() -> None:
    """Q-85: "No parks" when parks are not an interest, like removing a place not in the route."""
    merged = merge_edit(route(), INTERESTS, RouteEdit(category_weights={"park": 0}))

    assert not merged.changed
    assert not merged.regenerate
    assert merged.interests == INTERESTS
    assert merged.constraints == STORED
    assert merged.notices == [Notice(code="category_not_an_interest", category="park")]


def test_the_rest_of_the_sentence_applies_next_to_a_category_that_is_not_an_interest() -> None:
    edit = RouteEdit(budget_try=Decimal("2600.00"), category_weights={"park": 0})

    merged = merge_edit(route(), INTERESTS, edit)

    assert merged.changed
    assert not merged.regenerate
    assert merged.budget_try == Decimal("2600.00")
    assert merged.notices == [Notice(code="category_not_an_interest", category="park")]


def test_the_stored_constraints_are_not_changed() -> None:
    stored = route()
    merge_edit(stored, INTERESTS, RouteEdit(remove_place_ids=[1], category_weights={"park": 2}))

    assert stored.constraints == STORED


def test_a_default_weight_for_a_category_outside_the_interests_adds_it_and_regenerates() -> None:
    """A weight of 1 outside the interests is a change of weight (PO, 14 Dec): the category is
    added with weight 1, and the route LLM picks its places (Q-82)."""
    merged = merge_edit(route(), INTERESTS, RouteEdit(category_weights={"park": 1}))

    assert merged.changed
    assert merged.regenerate
    assert merged.interests == ["museum", "palace", "park"]
    assert merged.constraints["category_weights"] == {"museum": 2, "park": 1}
