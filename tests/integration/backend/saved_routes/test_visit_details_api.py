"""The details of a visit and the day totals of a route, with a real login and database (#115).

`GET /api/v1/routes/{route_id}/places/{place_id}` answers FR-55 (UI-04): the place's address and
website, its opening hours on the visit date with their status and source and the visit's status
on that date (FR-34), and both the planned cost and the current fee for the route's visitor type
with its source or "synthetic" (BR-01). Another user's route gets the same 404 as an unknown one
(FR-15). `GET /api/v1/routes/{id}` adds the transport estimate and the day totals (FR-35, FR-54).
"""

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
ROUTE_NOT_FOUND = {"detail": "Route not found"}
PLACE_NOT_FOUND = {"detail": "Place not found in this route"}
THREE_DAYS_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)

TOPKAPI_PAGE = "https://muze.gen.tr/muze-detay/topkapi"
CHECKED = date(2026, 11, 20)
WINTER = (date(2026, 10, 25), date(2027, 4, 14))
SUMMER = (date(2027, 4, 15), date(2027, 10, 24))
EVERY_DAY_BUT_TUESDAY = (0, 2, 3, 4, 5, 6)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def details_url(route_id: uuid.UUID, place_id: int | str) -> str:
    return f"{ROUTES}/{route_id}/places/{place_id}"


def set_place(db: Session, place_id: int, **columns: Any) -> None:
    assignments = ", ".join(f"{name} = :{name}" for name in columns)
    db.execute(
        text(f"UPDATE places SET {assignments} WHERE id = :id"),  # noqa: S608 - fixed names
        {"id": place_id, **columns},
    )


def add_hours(
    db: Session,
    place_id: int,
    weekdays: Sequence[int],
    opens: int,
    closes: int,
    *,
    last_entry: int | None = None,
    valid: tuple[date, date] | None = None,
) -> None:
    valid_from, valid_to = valid or (None, None)
    for weekday in weekdays:
        db.execute(
            text(
                "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute,"
                " last_entry_minute, valid_from, valid_to)"
                " VALUES (:place, :weekday, :opens, :closes, :last_entry, :valid_from, :valid_to)"
            ),
            {
                "place": place_id,
                "weekday": weekday,
                "opens": opens,
                "closes": closes,
                "last_entry": last_entry,
                "valid_from": valid_from,
                "valid_to": valid_to,
            },
        )


def add_fee(
    db: Session,
    place_id: int,
    visitor_type: str,
    amount: str,
    *,
    currency: str = "TRY",
    synthetic: bool = False,
    source_url: str | None = None,
    checked_at: date | None = None,
) -> None:
    db.execute(
        text(
            "INSERT INTO place_fees (place_id, visitor_type, amount, currency, is_synthetic,"
            " source_url, checked_at)"
            " VALUES (:place, :type, :amount, :currency, :synthetic, :source_url, :checked_at)"
        ),
        {
            "place": place_id,
            "type": visitor_type,
            "amount": Decimal(amount),
            "currency": currency,
            "synthetic": synthetic,
            "source_url": source_url,
            "checked_at": checked_at,
        },
    )


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return bearer(issue_token(elena.id))


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    """One place for each hours status and each kind of fee."""
    topkapi = add_place(db_session, "Topkapı Sarayı", name_en="Topkapı Palace", category="palace")
    set_place(
        db_session,
        topkapi,
        address="Cankurtaran, 34122 Fatih/İstanbul",
        website=TOPKAPI_PAGE,
        hours_status="verified",
        hours_source_url=TOPKAPI_PAGE,
        hours_checked_at=CHECKED,
        fee_status="verified",
    )
    add_hours(db_session, topkapi, EVERY_DAY_BUT_TUESDAY, 540, 1005, last_entry=960, valid=WINTER)
    add_hours(db_session, topkapi, EVERY_DAY_BUT_TUESDAY, 540, 1125, last_entry=1080, valid=SUMMER)
    add_fee(db_session, topkapi, "foreign", "2750.00", source_url=TOPKAPI_PAGE, checked_at=CHECKED)
    add_fee(db_session, topkapi, "standard", "600.00", source_url=TOPKAPI_PAGE, checked_at=CHECKED)

    hagia_sophia = add_place(db_session, "Ayasofya", category="place_of_worship")
    set_place(db_session, hagia_sophia, hours_status="osm", fee_status="osm")
    add_hours(db_session, hagia_sophia, range(7), 540, 1140)
    add_fee(db_session, hagia_sophia, "standard", "0.00")

    archaeology = add_place(db_session, "İstanbul Arkeoloji Müzeleri", category="museum")
    set_place(db_session, archaeology, hours_status="default", fee_status="synthetic")
    add_hours(db_session, archaeology, range(1, 7), 540, 1020)  # the museums' Tu-Su default
    add_fee(db_session, archaeology, "standard", "150.00", synthetic=True)

    mescit = add_place(db_session, "Küçük Mescit", category="attraction")  # hours and fee unknown
    gulhane = add_place(db_session, "Gülhane Parkı", category="park")
    set_place(db_session, gulhane, fee_status="default")  # free by the park default (Q-53)
    return {
        "topkapi": topkapi,
        "hagia_sophia": hagia_sophia,
        "archaeology": archaeology,
        "mescit": mescit,
        "gulhane": gulhane,
    }


@pytest.fixture
def old_city(db_session: Session, elena: Any, places: dict[str, int]) -> Any:
    """Elena's saved route: Saturday 26 and Sunday 27 December, stops at 09:00, 10:00, 11:00."""
    return store_route(
        db_session,
        elena,
        [
            [visit(places["topkapi"], "1500.00"), LUNCH, visit(places["hagia_sophia"], "0.00")],
            [
                visit(places["archaeology"], "150.00"),
                visit(places["mescit"], None),
                visit(places["gulhane"], "0.00"),
            ],
        ],
        title="Old city",
        updated_at=THREE_DAYS_AGO,
    )


# --- The details (FR-55, FR-34, BR-01) ---------------------------------------------------------


def test_a_visit_shows_the_place_its_hours_on_that_date_and_both_costs(
    api_client: TestClient, old_city: Any, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    response = api_client.get(details_url(old_city.id, places["topkapi"]), headers=as_elena)

    assert response.status_code == 200
    assert response.json() == {
        "place_id": places["topkapi"],
        "day_number": 1,
        "position": 1,
        "date": "2026-12-26",
        "arrival_minute": 540,
        "departure_minute": 585,
        "planned_cost_try": "1500.00",
        "address": "Cankurtaran, 34122 Fatih/İstanbul",
        "website": TOPKAPI_PAGE,
        "hours": {
            "status": "verified",
            "source_url": TOPKAPI_PAGE,
            "checked_at": "2026-11-20",
            # Saturday in winter; the summer row of the same weekday is not valid that day.
            "intervals": [{"opens_minute": 540, "closes_minute": 1005, "last_entry_minute": 960}],
            "visit_status": "open",
        },
        "current_fee": {  # planned at 1,500, the fee is 2,750 now: both are shown (FR-55)
            "amount_try": "2750.00",
            "synthetic": False,
            "assumed_free": False,
            "source_url": TOPKAPI_PAGE,
            "checked_at": "2026-11-20",
        },
    }


@pytest.mark.parametrize(
    ("place", "planned"),
    [
        ("topkapi", (1, 1, "2026-12-26", "1500.00")),
        ("hagia_sophia", (1, 3, "2026-12-26", "0.00")),  # free, planned as 0
        ("archaeology", (2, 1, "2026-12-27", "150.00")),  # day 2 is the day after the start
        ("mescit", (2, 2, "2026-12-27", None)),  # an unknown fee is planned as unknown, never 0
    ],
)
def test_each_visit_has_its_own_day_date_and_planned_cost(
    api_client: TestClient,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
    planned: tuple[int, int, str, str | None],
) -> None:
    body = api_client.get(details_url(old_city.id, places[place]), headers=as_elena).json()

    assert (body["day_number"], body["position"], body["date"], body["planned_cost_try"]) == planned


@pytest.mark.parametrize(
    ("place", "status", "intervals", "visit_status"),
    [
        ("topkapi", "verified", [(540, 1005, 960)], "open"),
        ("hagia_sophia", "osm", [(540, 1140, None)], "open"),
        ("archaeology", "default", [(540, 1020, None)], "open"),  # a Sunday, inside Tu-Su
        ("mescit", "unknown", [], "unknown"),  # unknown is never closed (FR-34)
    ],
)
def test_each_hours_status_is_shown_with_the_hours_of_the_visit_date(
    api_client: TestClient,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
    status: str,
    intervals: list[tuple[int, int, int | None]],
    visit_status: str,
) -> None:
    hours = api_client.get(details_url(old_city.id, places[place]), headers=as_elena).json()[
        "hours"
    ]

    assert hours["status"] == status
    assert [tuple(row.values()) for row in hours["intervals"]] == intervals
    assert hours["visit_status"] == visit_status
    if status != "verified":
        assert (hours["source_url"], hours["checked_at"]) == (None, None)


def test_a_visit_on_a_closing_day_is_closed(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    monday_and_tuesday = store_route(
        db_session,
        elena,
        [[visit(places["hagia_sophia"], "0.00")], [visit(places["topkapi"], "2750.00")]],
        start_date=date(2026, 12, 28),
    )

    details = api_client.get(
        details_url(monday_and_tuesday.id, places["topkapi"]), headers=as_elena
    ).json()

    assert details["date"] == "2026-12-29"  # day 2, a Tuesday
    assert (details["hours"]["intervals"], details["hours"]["visit_status"]) == ([], "closed")


def test_two_intervals_of_one_day_come_in_opening_order(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    mosque = add_place(db_session, "Süleymaniye Camii", category="place_of_worship")
    set_place(db_session, mosque, hours_status="osm")
    add_hours(db_session, mosque, [5], 840, 1020)  # the afternoon, stored first
    add_hours(db_session, mosque, [5], 540, 720)
    saturday = store_route(db_session, elena, [[visit(mosque, "0.00")]])

    hours = api_client.get(details_url(saturday.id, mosque), headers=as_elena).json()["hours"]

    assert [(row["opens_minute"], row["closes_minute"]) for row in hours["intervals"]] == [
        (540, 720),
        (840, 1020),
    ]
    assert hours["visit_status"] == "open"


def test_unknown_hours_show_no_intervals_even_when_rows_are_stored(
    api_client: TestClient,
    db_session: Session,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    add_hours(db_session, places["mescit"], range(7), 540, 1020)  # left over, not trusted

    hours = api_client.get(details_url(old_city.id, places["mescit"]), headers=as_elena).json()[
        "hours"
    ]

    assert (hours["status"], hours["intervals"], hours["visit_status"]) == (
        "unknown",
        [],
        "unknown",
    )


@pytest.mark.parametrize(
    ("place", "fee"),
    [
        ("archaeology", ("150.00", True, False)),  # labelled "synthetic" (R3)
        ("hagia_sophia", ("0.00", False, False)),  # free by its own fee row
        ("gulhane", ("0.00", False, True)),  # free by the park default, assumed (Q-53)
        ("mescit", (None, False, False)),  # unknown, never 0 (BR-01)
    ],
)
def test_the_current_fee_says_where_it_comes_from(
    api_client: TestClient,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
    fee: tuple[str | None, bool, bool],
) -> None:
    current = api_client.get(details_url(old_city.id, places[place]), headers=as_elena).json()[
        "current_fee"
    ]

    assert (current["amount_try"], current["synthetic"], current["assumed_free"]) == fee
    assert (current["source_url"], current["checked_at"]) == (None, None)


def test_the_current_fee_is_the_one_for_the_routes_visitor_type(
    api_client: TestClient,
    db_session: Session,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    db_session.execute(
        text("UPDATE routes SET visitor_type = 'citizen' WHERE id = :id"), {"id": old_city.id}
    )

    current = api_client.get(details_url(old_city.id, places["topkapi"]), headers=as_elena).json()[
        "current_fee"
    ]

    assert current["amount_try"] == "600.00"  # no citizen row: the standard fee (BR-01)


def test_a_euro_fee_is_shown_in_lira_at_the_configured_rate(
    api_app: Any,
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
) -> None:
    api_app.state.settings = api_app.state.settings.model_copy(
        update={"eur_try_rate": Decimal("38.15")}
    )
    cistern = add_place(db_session, "Yerebatan Sarnıcı", category="museum")
    add_fee(db_session, cistern, "foreign", "10.30", currency="EUR")
    route = store_route(db_session, elena, [[visit(cistern, "392.95")]])

    current = api_client.get(details_url(route.id, cistern), headers=as_elena).json()["current_fee"]

    assert current["amount_try"] == "392.95"  # 10.30 * 38.15 = 392.945, half up to 0.01 (BR-01)


def test_an_inactive_place_still_has_its_details(
    api_client: TestClient,
    db_session: Session,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    set_place(db_session, places["topkapi"], is_active=False)

    response = api_client.get(details_url(old_city.id, places["topkapi"]), headers=as_elena)

    assert response.status_code == 200
    assert response.json()["address"] == "Cankurtaran, 34122 Fatih/İstanbul"


def test_reading_the_details_changes_nothing(
    api_client: TestClient,
    db_session: Session,
    old_city: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    api_client.get(details_url(old_city.id, places["topkapi"]), headers=as_elena)

    row = db_session.execute(
        text("SELECT version, updated_at FROM routes WHERE id = :id"), {"id": old_city.id}
    ).one()
    assert (row.version, row.updated_at) == (1, THREE_DAYS_AGO)


# --- Access (FR-14, FR-15) ---------------------------------------------------------------------


def test_the_details_need_a_login(
    api_client: TestClient, old_city: Any, places: dict[str, int]
) -> None:
    response = api_client.get(details_url(old_city.id, places["topkapi"]))

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("asking", ["another traveler", "an administrator", "the owner"])
def test_a_route_of_another_user_gets_the_same_404_as_an_unknown_one(
    api_client: TestClient,
    elena: Any,
    old_city: Any,
    places: dict[str, int],
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    asking: str,
) -> None:
    user, route_id = {
        "another traveler": (make_user("caner@example.com"), old_city.id),
        "an administrator": (make_user("zeynep@example.com", role="admin"), old_city.id),
        "the owner": (elena, uuid.uuid4()),  # an id that does not exist
    }[asking]

    response = api_client.get(
        details_url(route_id, places["topkapi"]), headers=bearer(issue_token(user.id))
    )

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)


def test_a_place_that_is_not_visited_in_the_route_gets_404(
    api_client: TestClient, db_session: Session, old_city: Any, as_elena: dict[str, str]
) -> None:
    elsewhere = add_place(db_session, "Galata Kulesi", category="viewpoint")

    for place_id in (elsewhere, elsewhere + 1000):  # in the database, and not even there
        response = api_client.get(details_url(old_city.id, place_id), headers=as_elena)

        assert (response.status_code, response.json()) == (404, PLACE_NOT_FOUND)


@pytest.mark.parametrize("place_id", ["topkapi", "0", "-1", str(2**63)])
def test_a_malformed_place_id_gets_422_on_the_path(
    api_client: TestClient, old_city: Any, as_elena: dict[str, str], place_id: str
) -> None:
    response = api_client.get(details_url(old_city.id, place_id), headers=as_elena)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "place_id"]


# --- The day totals (FR-35, FR-54, NFR-28) -----------------------------------------------------


def test_the_route_has_its_transport_and_day_totals_that_add_up_to_its_total(
    api_client: TestClient, old_city: Any, as_elena: dict[str, str]
) -> None:
    body = api_client.get(f"{ROUTES}/{old_city.id}", headers=as_elena).json()

    # Fees and meals 1,950 on day 1 and 150 on day 2 (one fee unknown), plus 500 a day.
    assert body["route"]["total_cost_try"] == "3100.00"
    assert body["transport_try"] == "1000.00"
    assert body["day_totals"] == [
        {"day_number": 1, "transport_try": "500.00", "cost_try": "2450.00"},
        {"day_number": 2, "transport_try": "500.00", "cost_try": "650.00"},
    ]
    assert sum(Decimal(day["cost_try"]) for day in body["day_totals"]) == Decimal("3100.00")
