"""What every edit stores (WBS-7.1, #73): planned costs, version and the day's warnings.

- FR-43, BR-01: a visit that stays keeps the cost it was planned with, even after its place's fee
  changed: a known fee, 0.00, unknown and a synthetic estimate that keeps its warning at its new
  position. Only an added visit gets the current fee, with Q-59's rule for an unknown one.
- BR-10, FR-59, FR-63, FR-64: each successful edit, of a draft or a saved route, increases
  `version` by exactly one and moves `updated_at`, also a swap that leaves the route row's totals
  and warnings as they were; the answer is what a following GET shows.
- FR-60, FR-65, Q-66: a visit of a place deactivated meanwhile stays, with its visit time, and
  `PLACE_INACTIVE` is added to the answer but never stored.
- FR-53, UC-06 A1: a day too long for the pace or the day window is stored with its warning. A
  day that would end after 48:00 cannot be stored: the edit gets 422 `day_does_not_fit` and the
  route stays as it was (Q-69, PO 5 Dec).
"""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    DINNER,
    OTHER_LEG_MINUTES,
    PLANNED_COSTS,
    ROUTE_PLACES,
    ROUTES,
    THREE_DAYS_AGO,
    add_filler,
    add_visit,
    assert_day_plan,
    assert_field_error,
    assert_totals,
    assert_warning_order,
    day_warnings,
    move_visit,
    ok,
    remove_visit,
    route_warnings,
    snapshot,
    stop_of,
    store_balanced_route,
    store_elena_route,
    visits,
    warnings_by_place,
)
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit

from app.api.routes import visits as visit_endpoints
from app.manual_edits.service import DayDoesNotFitError
from app.models import Route

pytestmark = pytest.mark.integration


def _expected_stored_warnings(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in warning.items() if value is not None}
        for warning in body["route"]["warnings"]
    ]


EDITS: dict[str, Callable[[TestClient, Route, dict[str, int], dict[str, str]], Response]] = {
    "remove": lambda c, r, p, h: remove_visit(c, r.id, p["hammam"], 1, h),
    "move": lambda c, r, p, h: move_visit(c, r.id, p["spice_bazaar"], "up", 1, h),
    "add": lambda c, r, p, h: add_visit(c, r.id, p["pera"], 2, 1, h),
}

# Each edit keeps the hammam, the synthetic estimate; moving it up gives it a new position.
EDITS_KEEPING_THE_HAMMAM: dict[str, tuple[Callable[..., Response], str | None]] = {
    "move": (lambda c, r, p, h: move_visit(c, r.id, p["hammam"], "up", 1, h), None),
    "remove": (lambda c, r, p, h: remove_visit(c, r.id, p["spice_bazaar"], 1, h), "spice_bazaar"),
    "add": (lambda c, r, p, h: add_visit(c, r.id, p["pera"], 2, 1, h), None),
}


@pytest.mark.parametrize("edit", EDITS_KEEPING_THE_HAMMAM)
def test_visits_that_stay_keep_their_planned_cost_after_the_fees_changed(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    edit: str,
) -> None:
    p = places
    for key, amount, synthetic in [
        ("topkapi", "2000.00", True),  # planned 1500.00, not synthetic
        ("hagia_sophia", "100.00", False),  # planned 0.00
        ("hammam", "1200.00", False),  # planned 1000.00, synthetic
        ("archaeology", "650.00", False),  # planned unknown
        ("galata", "30.00", False),  # planned 950.00 (25 EUR)
    ]:
        db_session.execute(
            text(
                "UPDATE place_fees SET amount = :amount, is_synthetic = :synthetic"
                " WHERE place_id = :id"
            ),
            {"amount": Decimal(amount), "synthetic": synthetic, "id": p[key]},
        )
    send, removed = EDITS_KEEPING_THE_HAMMAM[edit]

    body = ok(send(client, route, p, as_elena))

    for key in ROUTE_PLACES:
        if key != removed:
            assert stop_of(body, p[key])[1]["cost_try"] == PLANNED_COSTS[key], key
    if edit == "add":
        assert stop_of(body, p["pera"])[1]["cost_try"] == "600.00"
    if edit == "move":
        assert visits(body)[0] == [p["topkapi"], p["hammam"], p["hagia_sophia"]]
    assert warnings_by_place(body) == {
        p["hagia_sophia"]: {"PRAYER_TIMES"},
        p["hammam"]: {"FEE_SYNTHETIC"},
        p["archaeology"]: {"FEE_UNKNOWN"},
    }
    assert route_warnings(body) == {"BUDGET_INCOMPLETE"}
    assert_totals(body)


def test_an_added_place_with_an_unknown_fee_status_has_an_unknown_fee(
    client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    """Q-59 (a): no fee rows and `fee_status = 'unknown'` is unknown, not the viewpoint's 0."""
    body = ok(add_visit(client, route.id, places["camlica"], 3, 1, as_elena))

    assert stop_of(body, places["camlica"])[1]["cost_try"] is None
    assert warnings_by_place(body)[places["camlica"]] == {"FEE_UNKNOWN"}
    assert "BUDGET_INCOMPLETE" in route_warnings(body)


def test_an_edit_uses_the_routes_visitor_type_budget_level_and_pace(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """A citizen's economy route at a normal pace: the citizen fee, the economy meal and
    transport estimates (Q-17) and the normal daily limit of 420 minutes (Q-18)."""
    db_session.execute(
        text(
            "UPDATE routes SET visitor_type = 'citizen', budget_level = 'economy',"
            " pace = 'normal' WHERE id = :id"
        ),
        {"id": route.id},
    )

    added = ok(add_visit(client, route.id, places["pera"], 2, 1, as_elena))
    longer = ok(add_visit(client, route.id, places["belgrad_forest"], 3, 2, as_elena))

    assert stop_of(added, places["pera"])[1]["cost_try"] == "200.00"  # not the 600.00 foreign fee
    for body in (added, longer):
        days = body["route"]["days"]
        for day in days:
            meals = [Decimal(s["cost_try"]) for s in day["stops"] if s["kind"] == "meal"]
            assert meals == [Decimal("350.00"), Decimal("500.00")]
        visit_costs = sum(
            (
                Decimal(s["cost_try"])
                for d in days
                for s in d["stops"]
                if s["kind"] == "visit" and s["cost_try"]
            ),
            Decimal("0.00"),
        )
        per_day = Decimal("350.00") + Decimal("500.00") + Decimal("200.00")
        assert Decimal(body["route"]["total_cost_try"]) == visit_costs + 3 * per_day
    # Galata Tower and the forest walk take 368 minutes: above relaxed (300), within normal (420).
    assert ("DAY_OVERLOADED", 3) not in day_warnings(longer)


def test_a_visit_planned_as_assumed_free_keeps_its_cost_and_warning(
    client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """Planned at the category default (Q-53), Hagia Sophia stays free with `FEE_ASSUMED_FREE`
    at its new position, though it has a fee of its own now (FR-43, BR-01)."""
    p = places
    route = store_route(
        db_session,
        elena,
        [[visit(p["hagia_sophia"], "0.00"), visit(p["topkapi"], "1500.00"), LUNCH, DINNER]],
        warnings=[{"code": "FEE_ASSUMED_FREE", "day": 1, "position": 1}],
        updated_at=THREE_DAYS_AGO,
    )
    db_session.execute(
        text("UPDATE place_fees SET amount = 100 WHERE place_id = :id"), {"id": p["hagia_sophia"]}
    )

    body = ok(move_visit(client, route.id, p["topkapi"], "up", 1, as_elena))

    assert visits(body) == [[p["topkapi"], p["hagia_sophia"]]]
    assert stop_of(body, p["hagia_sophia"])[1]["cost_try"] == "0.00"
    found = warnings_by_place(body)
    assert "FEE_ASSUMED_FREE" in found[p["hagia_sophia"]]
    assert "FEE_ASSUMED_FREE" not in found.get(p["topkapi"], set())


def test_stored_warnings_of_other_codes_stay_only_without_a_position(
    client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """Codes the edit does not compute (e.g. FR-41's, not named yet on #73) are kept for the
    route or a day; at a stop they are dropped, as the position would point at another stop
    after the change (Celil, 27 Nov)."""
    other_route = {"code": "OTHER_ROUTE_WARNING"}
    other_day = {"code": "OTHER_DAY_WARNING", "day": 1}
    other_stop = {"code": "OTHER_STOP_WARNING", "day": 2, "position": 1}
    route = store_route(
        db_session,
        elena,
        [
            [visit(p, "0.00") for p in (places["topkapi"], places["hagia_sophia"])],
            [visit(places["galata"], None)],
        ],
        warnings=[other_route, other_day, other_stop],
        updated_at=THREE_DAYS_AGO,
    )

    body = ok(move_visit(client, route.id, places["hagia_sophia"], "up", 1, as_elena))

    assert warnings_by_place(body) == {
        places["hagia_sophia"]: {"PRAYER_TIMES"},
        places["galata"]: {"FEE_UNKNOWN"},
    }
    assert_warning_order(body)
    stored = snapshot(db_session, route.id)["route"]["warnings"]
    assert stored == _expected_stored_warnings(body)
    for warnings in (body["route"]["warnings"], stored):
        codes = [warning["code"] for warning in warnings]
        assert codes.count("OTHER_ROUTE_WARNING") == 1
        assert codes.count("OTHER_DAY_WARNING") == 1
        assert "OTHER_STOP_WARNING" not in codes


@pytest.mark.parametrize("edit", EDITS)
@pytest.mark.parametrize("title", [None, "Cultural Istanbul"], ids=["draft", "saved route"])
def test_each_edit_increases_the_version_by_one_and_moves_updated_at(
    client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
    edit: str,
    title: str | None,
) -> None:
    route = store_elena_route(db_session, elena, places, title=title)

    body = ok(EDITS[edit](client, route, places, as_elena))
    opened = ok(client.get(f"{ROUTES}/{route.id}", headers=as_elena))

    stored = snapshot(db_session, route.id)["route"]
    assert (stored["status"], stored["title"], stored["version"]) == (
        "saved" if title else "draft",
        title,
        2,
    )
    assert stored["updated_at"] > THREE_DAYS_AGO
    assert (body["version"], datetime.fromisoformat(body["updated_at"])) == (
        2,
        stored["updated_at"],
    )
    assert body == opened


def test_a_swap_that_leaves_the_totals_and_warnings_equal_still_changes_the_route(
    client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
) -> None:
    """Only the stops change, so the route row must be updated on purpose (BR-10, FR-64)."""
    route = store_balanced_route(db_session, elena, places)
    before = snapshot(db_session, route.id)["route"]

    body = ok(move_visit(client, route.id, places["istanbul_modern"], "up", 1, as_elena))

    assert visits(body) == [[places["istanbul_modern"], places["pera"]]]
    assert_day_plan(body, minutes, keys)
    after = snapshot(db_session, route.id)["route"]
    same = ("total_cost_try", "total_travel_minutes", "warnings", "constraints")
    assert {key: after[key] for key in same} == {key: before[key] for key in same}
    assert (after["total_travel_minutes"], body["route"]["warnings"]) == (OTHER_LEG_MINUTES, [])
    assert (after["version"], body["version"]) == (2, 2)
    assert after["updated_at"] > before["updated_at"]


def test_a_visit_of_a_place_deactivated_meanwhile_stays_and_is_flagged_but_not_stored(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
) -> None:
    db_session.execute(
        text("UPDATE places SET is_active = false WHERE id = :id"), {"id": places["topkapi"]}
    )

    body = ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    assert visits(body)[0] == [places["topkapi"], places["hagia_sophia"], places["hammam"]]
    assert_day_plan(body, minutes, keys)  # with Topkapı's 120 minutes and its hours
    assert "PLACE_INACTIVE" in warnings_by_place(body)[places["topkapi"]]
    stored = snapshot(db_session, route.id)["route"]["warnings"]
    assert "PLACE_INACTIVE" not in {warning["code"] for warning in stored}
    assert body == ok(client.get(f"{ROUTES}/{route.id}", headers=as_elena))


def test_a_day_too_long_for_the_pace_is_stored_with_its_warning(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """Galata Tower and a five-hour forest walk: more than the 300 minutes of a relaxed day."""
    body = ok(add_visit(client, route.id, places["belgrad_forest"], 3, 1, as_elena))

    assert places["belgrad_forest"] in visits(body)[2]
    assert ("DAY_OVERLOADED", 3) in day_warnings(body)
    assert snapshot(db_session, route.id)["route"]["version"] == 2


def test_a_day_that_ends_after_the_day_window_is_stored_with_its_warning(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """A 12-hour visit after Galata Tower ends day 3 after 22:00 but before 48:00."""
    long_visit = add_filler(db_session, 1, visit_minutes=720)

    body = ok(add_visit(client, route.id, long_visit, 3, 1, as_elena))

    day_3 = {warning["code"] for warning in body["route"]["warnings"] if warning["day"] == 3}
    assert {"DAY_WINDOW_EXCEEDED", "DAY_OVERLOADED"} <= day_3
    assert_warning_order(body)
    assert snapshot(db_session, route.id)["route"]["version"] == 2


def test_day_warnings_precede_its_stop_warnings_across_days(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """Each day's `DAY_OVERLOADED` precedes its stops, then day 2's stops, then route warnings."""
    body = ok(add_visit(client, route.id, places["belgrad_forest"], 1, 1, as_elena))

    assert ("DAY_OVERLOADED", 1) in day_warnings(body)
    assert_warning_order(body)
    codes = [(warning["code"], warning["day"]) for warning in body["route"]["warnings"]]
    assert codes[0] == ("DAY_OVERLOADED", 1)
    assert codes[-1] == ("BUDGET_INCOMPLETE", None)
    assert {warning["day"] for warning in body["route"]["warnings"][1:-1]} == {1, 2}
    stored = snapshot(db_session, route.id)["route"]["warnings"]
    assert stored == _expected_stored_warnings(body)


def test_an_edit_that_would_end_a_day_after_48_00_is_refused(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """A 2300-minute visit after Galata Tower ends day 3 after minute 2880 (MAX_MINUTE)."""
    endless = add_filler(db_session, 1, visit_minutes=2300)
    before = snapshot(db_session, route.id)

    response = add_visit(client, route.id, endless, 3, 1, as_elena)

    assert_field_error(response, ["body", "day"], "day_does_not_fit")
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize(
    ("edit", "loc"),
    [
        ("remove", ["path", "place_id"]),
        ("move", ["body", "direction"]),
    ],
)
def test_a_removal_or_move_that_would_end_a_day_after_48_00_is_refused(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    edit: str,
    loc: list[str],
) -> None:
    """Q-69 for the other two edits (#84 review). Removing or swapping a visit of the test data
    never passes 48:00, so the recalculation is made to report it; this pins each endpoint's
    answer: 422 `day_does_not_fit` on its own field, and nothing is stored."""

    def past_48_00(*args: Any, **kwargs: Any) -> None:
        raise DayDoesNotFitError([1])

    monkeypatch.setattr(visit_endpoints, "recalculate", past_48_00)
    before = snapshot(db_session, route.id)

    if edit == "remove":
        response = remove_visit(client, route.id, places["topkapi"], 1, as_elena)
    else:
        response = move_visit(client, route.id, places["topkapi"], "down", 1, as_elena)

    assert_field_error(response, loc, "day_does_not_fit")
    assert snapshot(db_session, route.id) == before


def test_a_text_edits_budget_is_used_without_changing_the_route_row(
    db_session: Session,
    route: Route,
    fake_ors: Any,
    api_settings: Any,
) -> None:
    """WBS-6.2 (#144): a text edit prices the route with its new budget before storing it.

    The route row keeps its budget until `replace_route_plan` stores the plan with the new one,
    so `version` increases by exactly one (BR-10).
    """
    from tests.integration.backend.manual_edits.edit_data import ors_client

    from app.manual_edits.service import planned_visits, recalculate
    from app.saved_routes.service import replace_route_plan

    days = planned_visits(db_session, route)
    client = ors_client(fake_ors)
    with_stored_budget = recalculate(db_session, route, days, settings=api_settings, client=client)
    with_new_budget = recalculate(
        db_session,
        route,
        days,
        settings=api_settings,
        client=client,
        budget_try=Decimal("1000.00"),
    )

    def budget_codes(plan: Any) -> set[str]:
        return {w.code for w in plan.warnings if w.code.startswith("BUDGET_")}

    assert budget_codes(with_stored_budget) == {"BUDGET_INCOMPLETE"}
    assert budget_codes(with_new_budget) == {"BUDGET_EXCEEDED", "BUDGET_BELOW_ESTIMATES"}
    assert with_new_budget.total_cost_try == with_stored_budget.total_cost_try
    assert route.budget_try == Decimal("15000.00")
    assert db_session.scalar(
        text("SELECT budget_try FROM routes WHERE id = :id"), {"id": route.id}
    ) == Decimal("15000.00")

    replace_route_plan(db_session, route, with_new_budget, budget_try=Decimal("1000.00"))

    row = db_session.execute(
        text("SELECT budget_try, version FROM routes WHERE id = :id"), {"id": route.id}
    ).one()
    assert (row.budget_try, row.version) == (Decimal("1000.00"), 2)


def test_a_text_edits_walking_limit_is_used_without_changing_the_route_row(
    db_session: Session,
    route: Route,
    places: dict[str, int],
    fake_ors: Any,
    api_settings: Any,
) -> None:
    """WBS-6.2 (#144): a text edit's walking limit chooses the legs' modes (FR-33, Q-82).

    Hagia Sophia to the hammam is 17 minutes on foot: driven at Elena's 15, walked at 20. The
    stored constraints stay until `replace_route_plan` stores the new ones.
    """
    from tests.integration.backend.manual_edits.edit_data import ors_client

    from app.manual_edits.service import planned_visits, recalculate

    days = planned_visits(db_session, route)
    client = ors_client(fake_ors)

    def hammam_leg(plan: Any) -> tuple[int | None, str | None]:
        stop = next(s for d in plan.days for s in d.stops if s.place_id == places["hammam"])
        return stop.travel_minutes_from_previous, stop.travel_mode

    stored_limit = recalculate(db_session, route, days, settings=api_settings, client=client)
    new_limit = recalculate(
        db_session, route, days, settings=api_settings, client=client, max_walking_minutes=20
    )

    assert hammam_leg(stored_limit) == (9, "driving")
    assert hammam_leg(new_limit) == (17, "walking")
    assert route.constraints["max_walking_minutes"] == 15
