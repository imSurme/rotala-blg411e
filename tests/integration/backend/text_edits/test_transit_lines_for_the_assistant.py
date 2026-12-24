"""The public transport lines the route assistant gets (CR-23, FR-69, EI-09, NFR-15).

They are the answers the route page already asked Google for, read from the memory of the server: a
question never sends a request of its own. The legs from and to the accommodation stay out.
"""

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import ScriptedLLM, offline, use_llm
from tests.integration.backend.saved_routes.route_data import visit
from tests.integration.backend.text_edits import test_smart_assistant_api as smart
from tests.integration.backend.text_edits.test_smart_assistant_api import (
    make_trip,
    prompt_data,
    send,
)

from app.models import Route, User
from app.schemas.transit import TransitLine, TransitSuggestion
from app.transit import service as transit_service

pytestmark = pytest.mark.integration

# The smart assistant API tests' fixtures: the same clock, users and places.
_today = smart._today
app = smart.app
headers = smart.headers
places = smart.places
traveler = smart.traveler

HOTEL = (41.0050, 28.9760)  # the accommodation of `make_trip`


def ride(name: str, **changes: Any) -> TransitLine:
    values: dict[str, Any] = {
        "name": name,
        "vehicle": "TRAM",
        "color": "#0055aa",
        "from_stop": "Gülhane",
        "to_stop": "Karaköy",
        "stop_count": 3,
        "minutes": 8,
        "path": [(41.01, 28.98), (41.02, 28.97)],
    }
    return TransitLine(**(values | changes))


def suggestion(*lines: TransitLine) -> TransitSuggestion:
    return TransitSuggestion(minutes=14, walking_minutes=6, distance_meters=2100, lines=list(lines))


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    return offline(api_settings).model_copy(
        update={"google_routes_api_key": SecretStr("test-key-not-used")}
    )


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """A Google that knows a line from the hotel (`HOTEL-1`) and one between two places (`T1`);
    for each request, whether it left from or went to the hotel."""
    asked: list[bool] = []

    class Google:
        def __init__(self, *_: Any, **__: Any) -> None:
            pass

        def transit(self, origin: Any, destination: Any, *_: Any, **__: Any) -> Any:
            hotel = HOTEL in ((origin.lat, origin.lon), (destination.lat, destination.lon))
            asked.append(hotel)
            if hotel:
                return suggestion(ride("HOTEL-1", from_stop="Hotel stop"))
            return suggestion(ride("T1"), ride("M2", vehicle="SUBWAY", color=None))

    monkeypatch.setattr(transit_service, "GoogleRoutesClient", Google)
    monkeypatch.setattr(transit_service, "_CALLS", transit_service.TransitCalls())
    monkeypatch.setattr(transit_service, "_CACHE", transit_service.TransitCache())
    return asked


@pytest.fixture
def route(db_session: Session, traveler: User, places: dict[str, int]) -> Route:
    """Two days from the hotel. `store_route` gives the second visit of a day its leg."""
    return make_trip(
        db_session,
        traveler,
        [
            [leg(places["topkapi"], "driving"), leg(places["galata"], "driving")],
            [leg(places["grand_bazaar"], "driving"), leg(places["camlica"], "driving")],
        ],
    )


def leg(place_id: int, mode: str, minutes: int = 15) -> dict[str, Any]:
    return visit(place_id, "0.00") | {
        "travel_mode": mode,
        "travel_minutes_from_previous": minutes,
    }


def open_page(client: TestClient, route: Route, headers: dict[str, str]) -> dict[str, Any]:
    """What the route page does after it shows the route: this fills the memory."""
    response = client.get(
        f"/api/v1/routes/{route.id}/transit", params={"version": route.version}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def ask(
    app: FastAPI, client: TestClient, route: Route, headers: dict[str, str], message: str, **kw: Any
) -> dict[str, Any]:
    llm = ScriptedLLM(json.dumps({"kind": "reply", "reply": "Tamam."}))
    use_llm(app, llm)
    assert send(client, route, headers, message, **kw).json()["status"] == "reply"
    return prompt_data(llm)


T1_AND_M2 = [
    {
        "line": "T1",
        "vehicle": "tram",
        "from": "Gülhane",
        "to": "Karaköy",
        "stops": 3,
        "minutes": 8,
    },
    {
        "line": "M2",
        "vehicle": "subway",
        "from": "Gülhane",
        "to": "Karaköy",
        "stops": 3,
        "minutes": 8,
    },
]


def test_the_assistant_gets_the_lines_of_the_open_day_but_never_those_of_the_hotel(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    google: list[bool],
    route: Route,
) -> None:
    shown = open_page(api_client, route, headers)
    assert sorted(google) == [False, False, True, True]  # the page asks for the hotel's legs too
    assert "HOTEL-1" in json.dumps(shown)

    data = ask(app, api_client, route, headers, "Hangi tramvaya bineceğim?", active_day=1)

    assert data["transit"]["days"] == [1]
    [only] = data["transit"]["legs"]
    assert only == {
        "day": 1,
        "from": "Topkapı Sarayı",
        "to": "Galata Kulesi",
        "minutes": 14,
        "walking_minutes": 6,
        "lines": T1_AND_M2,
    }
    assert "via Google" in data["transit"]["rule"]
    sent = json.dumps(data, ensure_ascii=False)
    # NFR-15: where the traveler stays never goes to the AI, nor a stop next to it.
    assert "HOTEL-1" not in sent
    assert "Hotel stop" not in sent
    assert '"path"' not in sent
    assert '"color"' not in sent
    assert len(google) == 4  # the question asked Google nothing


@pytest.mark.parametrize(
    ("message", "days"),
    [
        ("2. gün hangi hatları kullanacağım?", [2]),
        ("Which ferry do I take on day 2?", [2]),
        ("1. ve 2. gün toplu taşıma nasıl?", [1, 2]),
        ("İkinci gün metro var mı?", [2]),
        ("Which bus on day 6?", [1]),  # the trip has no such day
    ],
)
def test_the_days_the_traveler_names_come_before_the_open_day(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    google: list[bool],
    route: Route,
    message: str,
    days: list[int],
) -> None:
    open_page(api_client, route, headers)

    data = ask(app, api_client, route, headers, message, active_day=1)

    assert data["transit"]["days"] == days
    assert [leg["day"] for leg in data["transit"]["legs"]] == days


def test_without_stored_answers_the_assistant_gets_the_rule_and_no_line(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    google: list[bool],
    route: Route,
) -> None:
    """The acceptance criterion of CR-23 (#301): it names no line and points to the route page."""
    data = ask(app, api_client, route, headers, "Which tram do I take?", active_day=1)

    assert data["transit"]["legs"] == []
    assert "shown under the leg on the route page" in data["transit"]["rule"]
    assert google == []


def test_a_question_about_something_else_gets_no_lines(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    google: list[bool],
    route: Route,
) -> None:
    open_page(api_client, route, headers)

    assert "transit" not in ask(
        app, api_client, route, headers, "Topkapı Sarayı kaçta kapanıyor?", active_day=1
    )


def test_a_leg_that_is_better_on_foot_is_named_without_lines(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    places: dict[str, int],
    headers: dict[str, str],
    google: list[bool],
) -> None:
    route = make_trip(
        db_session,
        traveler,
        [[leg(places["topkapi"], "driving"), leg(places["hagia_sophia"], "walking", 5)]],
    )
    open_page(api_client, route, headers)

    data = ask(app, api_client, route, headers, "Ayasofya'ya nasıl giderim?", active_day=1)

    assert data["transit"]["legs"] == [
        {
            "day": 1,
            "from": "Topkapı Sarayı",
            "to": "Ayasofya-i Kebir Cami-i Şerifi",
            "note": "walking is as fast as public transport",
        }
    ]


def test_the_lines_reach_the_prompt_after_an_area_lookup_too(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    google: list[bool],
    route: Route,
) -> None:
    open_page(api_client, route, headers)
    llm = ScriptedLLM(smart.LOOKUP_AIRPORT, json.dumps({"kind": "reply", "reply": "Tamam."}))
    use_llm(app, llm)

    response = send(api_client, route, headers, "Atatürk Havalimanı'na metro var mı?", active_day=1)

    assert response.json()["status"] == "reply"
    assert [leg["day"] for leg in prompt_data(llm)["transit"]["legs"]] == [1]
