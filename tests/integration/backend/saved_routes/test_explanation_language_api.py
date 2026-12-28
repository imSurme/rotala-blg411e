"""POST /api/v1/routes/{route_id}/explanations: the explanations in the chosen language (CR-26).

Implements the tests of FR-24, FR-28, FR-29, NFR-04, NFR-15 and NFR-31: one LLM call translates
every explanation that is missing in the language, the answer is stored, and a route in its own
language or translated before asks no LLM. The route, its version and the undo stay as they are.
The LLM is a script.
"""

import json
import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    prompt_data,
    rate_limited,
    share_sessions,
    timed_out,
    use_llm,
)
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.core.clock import today_in_istanbul
from app.explanations.service import translate_route
from app.llm.call_log import DbCallRecorder
from app.models import ExplanationTranslation, LlmCall, Place, Route, RouteStop, User
from app.saved_routes.service import replace_route_plan, stored_days
from app.schemas.route import Route as Plan

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
PALACE = "The palace of the Ottoman sultans, for your interest in palaces."
TOWER = "A medieval tower with a view over the Golden Horn."
MUSEUM_TR = "Osmanlı resim sanatının en zengin koleksiyonlarından birini sunar."
TRANSLATED = {
    PALACE: "Osmanlı padişahlarının sarayı, saraylara olan ilgin için.",
    TOWER: "Haliç manzaralı bir ortaçağ kulesi.",
    MUSEUM_TR: "One of the richest collections of Ottoman painting.",
}
A_WEEK_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=5)


def translate(messages: list[dict[str, str]]) -> str:
    """The LLM's answer: every text of the request in the other language."""
    return json.dumps(
        {
            "translations": [
                {"id": item["id"], "text": TRANSLATED[item["text"]]}
                for item in prompt_data(messages)["explanations"]
            ]
        }
    )


@pytest.fixture
def app(api_app: FastAPI, db_session: Session) -> FastAPI:
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def llm(app: FastAPI) -> ScriptedLLM:
    script = ScriptedLLM(translate)
    use_llm(app, script)
    return script


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> User:
    return make_user("elena@example.com")


@pytest.fixture
def headers(elena: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(elena.id)}"}


@pytest.fixture
def places(db_session: Session) -> list[int]:
    return [
        add_place(db_session, "Topkapı Sarayı", name_en="Topkapı Palace"),
        add_place(db_session, "Galata Kulesi", name_en="Galata Tower"),
        add_place(db_session, "Pera Müzesi", name_en="Pera Museum"),
    ]


def planned(db: Session, user: User, places: list[int], *texts: str | None) -> Route:
    """A saved one-day route, last changed five days ago, with these explanations."""
    stops = [visit(place, explanation=words) for place, words in zip(places, texts, strict=False)]
    return store_route(db, user, [[*stops, LUNCH]], title="Trip", updated_at=A_WEEK_AGO)


def ask(client: TestClient, route: Route, headers: dict[str, str], language: str = "tr") -> Any:
    return client.post(
        f"{ROUTES}/{route.id}/explanations", json={"language": language}, headers=headers
    )


def shown(response: Any) -> dict[str, str]:
    assert response.status_code == 200, response.text
    return {item["original"]: item["text"] for item in response.json()["translations"]}


def translations_today(db: Session, user: User) -> int:
    return db.execute(
        text("SELECT translations FROM users WHERE id = :id"), {"id": user.id}
    ).scalar_one()


def rows(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(ExplanationTranslation)) or 0


# --- Translating what is missing ------------------------------------------------------------------


def test_one_call_translates_every_missing_explanation_and_the_next_time_none_is_made(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = planned(db_session, elena, places, PALACE, TOWER)

    first = ask(api_client, route, headers)
    assert first.json()["status"] == "complete"
    assert first.json()["language"] == "tr"
    assert shown(first) == {PALACE: TRANSLATED[PALACE], TOWER: TRANSLATED[TOWER]}
    assert len(llm.calls) == 1

    assert ask(api_client, route, headers).json() == first.json()
    assert len(llm.calls) == 1  # stored in the database
    assert translations_today(db_session, elena) == 1


def test_a_route_with_both_languages_translates_only_the_other_one(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = planned(db_session, elena, places, PALACE, None, MUSEUM_TR)

    assert shown(ask(api_client, route, headers, "tr")) == {PALACE: TRANSLATED[PALACE]}
    assert shown(ask(api_client, route, headers, "en")) == {MUSEUM_TR: TRANSLATED[MUSEUM_TR]}

    sent = [prompt_data(messages)["explanations"] for _, messages in llm.calls]
    assert sent == [
        [{"id": 1, "place": "Topkapı Sarayı", "text": PALACE}],  # the name in the language asked
        [{"id": 1, "place": "Pera Museum", "text": MUSEUM_TR}],
    ]


def test_a_route_in_the_language_asked_makes_no_call_and_is_not_counted(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    english = planned(db_session, elena, places, PALACE, TOWER)
    without = planned(db_session, elena, places, None, None)

    for response in (ask(api_client, english, headers, "en"), ask(api_client, without, headers)):
        assert response.json()["status"] == "complete"
        assert shown(response) == {}

    assert llm.calls == []
    assert translations_today(db_session, elena) == 0


def test_a_text_without_a_visible_language_makes_no_call_but_goes_along_with_one(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    app: FastAPI,
) -> None:
    unclear = "Galata"
    llm = ScriptedLLM(
        lambda messages: json.dumps(
            {
                "translations": [
                    {"id": item["id"], "text": TRANSLATED.get(item["text"], item["text"])}
                    for item in prompt_data(messages)["explanations"]
                ]
            }
        )
    )
    use_llm(app, llm)

    assert shown(ask(api_client, planned(db_session, elena, places, unclear), headers)) == {}
    assert llm.calls == []

    both = planned(db_session, elena, places, PALACE, unclear)
    assert shown(ask(api_client, both, headers))[unclear] == unclear
    assert len(llm.calls) == 1


def test_the_request_and_the_route_say_which_languages_the_explanations_have(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
) -> None:
    def languages(*texts: str | None) -> list[str]:
        route = planned(db_session, elena, places, *texts)
        return api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()[
            "explanation_languages"
        ]

    assert languages(PALACE, TOWER) == ["en"]
    assert languages(PALACE, None, MUSEUM_TR) == ["en", "tr"]
    assert languages(None, "Galata") == []


# --- The route stays as it is ---------------------------------------------------------------------


def test_the_route_keeps_its_version_its_last_change_and_its_own_explanations(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = planned(db_session, elena, places, PALACE, TOWER)
    before = api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()

    assert shown(ask(api_client, route, headers))

    assert api_client.get(f"{ROUTES}/{route.id}", headers=headers).json() == before


def test_an_explanation_that_an_undo_brings_back_still_has_its_translation(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = planned(db_session, elena, places, PALACE, TOWER)
    ask(api_client, route, headers)

    def rewrite(old: str, new: str) -> None:
        """What an edit and its undo do with the stops: they are written again."""
        plan = Plan(
            days=[
                day.model_copy(
                    update={
                        "stops": [
                            stop.model_copy(update={"explanation": new})
                            if stop.explanation == old
                            else stop
                            for stop in day.stops
                        ]
                    }
                )
                for day in stored_days(db_session, route)
            ],
            total_cost_try=route.total_cost_try,
            total_travel_minutes=route.total_travel_minutes,
            warnings=[],
        )
        replace_route_plan(db_session, route, plan)
        db_session.commit()

    rewrite(PALACE, MUSEUM_TR)
    assert shown(ask(api_client, route, headers)) == {TOWER: TRANSLATED[TOWER]}
    rewrite(MUSEUM_TR, PALACE)
    assert shown(ask(api_client, route, headers)) == {
        PALACE: TRANSLATED[PALACE],
        TOWER: TRANSLATED[TOWER],
    }
    assert len(llm.calls) == 1


def test_the_translations_are_deleted_with_the_route(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = planned(db_session, elena, places, PALACE)
    ask(api_client, route, headers)
    assert rows(db_session) == 1

    db_session.execute(delete(Route).where(Route.id == route.id))

    assert rows(db_session) == 0


# --- What the LLM gets and what is recorded -------------------------------------------------------


def test_the_llm_gets_only_the_explanations_and_the_place_names(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = store_route(
        db_session,
        elena,
        [[visit(places[0], explanation=PALACE)]],
        title="Elena's secret title",
        accommodation=("Elena's hotel", 41.01, 28.97),
    )

    ask(api_client, route, headers)

    sent = json.dumps(llm.calls[0][1], ensure_ascii=False)
    for private in ("Elena", "hotel", "41.01", "28.97", "2026", str(route.id)):
        assert private not in sent


def test_the_call_is_recorded_for_the_route(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
) -> None:
    llm = ScriptedLLM(rate_limited("gemini/x"), translate)  # the fallback answers (FR-26)
    use_llm(app, llm)
    route = planned(db_session, elena, places, PALACE)

    assert shown(ask(api_client, route, headers)) == {PALACE: TRANSLATED[PALACE]}

    calls = db_session.scalars(select(LlmCall).order_by(LlmCall.id)).all()
    assert [(c.purpose, c.outcome, c.route_id) for c in calls] == [
        ("translate", "rate_limited", route.id),
        ("translate", "ok", route.id),
    ]


# --- Failures: the original text stays ------------------------------------------------------------


@pytest.mark.parametrize("failure", [timed_out("groq/x"), "not json"])
def test_a_failing_llm_leaves_the_original_and_the_next_time_it_is_asked_again(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    failure: Any,
) -> None:
    use_llm(app, ScriptedLLM(failure))
    route = planned(db_session, elena, places, PALACE)

    response = ask(api_client, route, headers)
    assert (response.json()["status"], shown(response)) == ("unavailable", {})
    assert rows(db_session) == 0

    use_llm(app, ScriptedLLM(translate))
    assert shown(ask(api_client, route, headers)) == {PALACE: TRANSLATED[PALACE]}


def test_a_part_of_the_answer_is_kept_and_the_rest_is_asked_the_next_time(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
) -> None:
    half = json.dumps({"translations": [{"id": 1, "text": TRANSLATED[PALACE]}]})
    llm = ScriptedLLM(half, translate)
    use_llm(app, llm)
    route = planned(db_session, elena, places, PALACE, TOWER)

    first = ask(api_client, route, headers)
    assert (first.json()["status"], shown(first)) == ("unavailable", {PALACE: TRANSLATED[PALACE]})

    second = ask(api_client, route, headers)
    assert second.json()["status"] == "complete"
    assert [item["text"] for item in prompt_data(llm.calls[1][1])["explanations"]] == [TOWER]


def test_a_call_log_that_cannot_be_written_leaves_the_original(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_: Any) -> None:
        raise OperationalError("INSERT", {}, Exception("connection lost"))

    monkeypatch.setattr(DbCallRecorder, "__call__", broken)
    route = planned(db_session, elena, places, PALACE)

    response = ask(api_client, route, headers)

    assert (response.json()["status"], shown(response)) == ("unavailable", {})


# --- The daily limit (FR-29) ----------------------------------------------------------------------


def test_the_limit_is_30_a_day_and_stored_translations_stay_available(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    translated = planned(db_session, elena, places, PALACE)
    ask(api_client, translated, headers)
    today = today_in_istanbul()
    db_session.execute(
        text(
            "UPDATE users SET usage_day = :d, translations = 30, generations = 5, text_edits = 50"
            " WHERE id = :id"
        ),
        {"d": today, "id": elena.id},
    )
    db_session.expire_all()

    refused = ask(api_client, planned(db_session, elena, places, TOWER), headers)
    assert (refused.json()["status"], shown(refused)) == ("daily_limit", {})
    assert shown(ask(api_client, translated, headers)) == {PALACE: TRANSLATED[PALACE]}
    assert len(llm.calls) == 1

    db_session.execute(
        text("UPDATE users SET usage_day = :d WHERE id = :id"),
        {"d": today - timedelta(days=1), "id": elena.id},
    )
    db_session.expire_all()
    assert shown(ask(api_client, planned(db_session, elena, places, TOWER), headers))
    assert db_session.execute(
        text("SELECT usage_day, translations, generations, text_edits FROM users WHERE id = :id"),
        {"id": elena.id},
    ).one() == (today, 1, 0, 0)


@pytest.mark.parametrize(
    ("used", "status"), [(28, "complete"), (29, "complete"), (30, "daily_limit")]
)
def test_the_30th_translation_of_a_day_is_the_last(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
    used: int,
    status: str,
) -> None:
    """FR-29: three points around the limit."""
    route = planned(db_session, elena, places, PALACE)
    db_session.execute(
        text("UPDATE users SET usage_day = :d, translations = :used WHERE id = :id"),
        {"d": today_in_istanbul(), "used": used, "id": elena.id},
    )
    db_session.expire_all()

    assert ask(api_client, route, headers).json()["status"] == status

    assert len(llm.calls) == (1 if used < 30 else 0)
    assert translations_today(db_session, elena) == min(used + 1, 30)


def test_translations_do_not_use_up_the_other_limits(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    ask(api_client, planned(db_session, elena, places, PALACE), headers)

    usage = api_client.get("/api/v1/account/usage", headers=headers).json()

    assert usage["routes"]["left"] == usage["routes"]["limit"]
    assert usage["messages"]["left"] == usage["messages"]["limit"]


# --- Who may ask, and with what -------------------------------------------------------------------


def test_another_travelers_route_is_not_found(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
) -> None:
    route = planned(db_session, make_user("mehmet@example.com"), places, PALACE)

    assert ask(api_client, route, headers).status_code == 404
    assert ask(api_client, Route(id=uuid.uuid4()), headers).status_code == 404
    assert api_client.post(f"{ROUTES}/{route.id}/explanations", json={}).status_code == 401
    assert llm.calls == []


@pytest.mark.parametrize("body", [{}, {"language": "de"}, {"language": "tr", "text": "x"}])
def test_the_language_is_english_or_turkish_and_nothing_else_is_accepted(
    api_client: TestClient,
    db_session: Session,
    elena: User,
    headers: dict[str, str],
    places: list[int],
    llm: ScriptedLLM,
    body: dict[str, str],
) -> None:
    route = planned(db_session, elena, places, PALACE)

    response = api_client.post(f"{ROUTES}/{route.id}/explanations", json=body, headers=headers)

    assert response.status_code == 422
    assert llm.calls == []


# --- Two requests at the same moment --------------------------------------------------------------


@pytest.fixture
def committed_places(engine: Engine) -> Iterator[list[int]]:
    with Session(engine) as session:
        ids = [add_place(session, "Topkapı Sarayı"), add_place(session, "Galata Kulesi")]
        session.commit()
    yield ids
    with engine.begin() as connection:
        connection.execute(delete(RouteStop).where(RouteStop.place_id.in_(ids)))
        connection.execute(delete(Place).where(Place.id.in_(ids)))


def test_two_requests_at_the_same_moment_make_one_call(
    engine: Engine,
    session: Session,
    make_traveler: Callable[[], User],
    committed_places: list[int],
    api_app: FastAPI,
) -> None:
    """Two tabs, or the language switched back and forth: the second request waits for the first
    one's translations and uses them."""
    user = make_traveler()
    route = planned(session, user, committed_places, PALACE, TOWER)
    session.commit()
    user_id, route_id = user.id, route.id
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    both_here = threading.Barrier(2, timeout=10)
    llm = ScriptedLLM(translate)

    def request(_: int) -> dict[str, str]:
        with sessions() as db:
            traveler = db.get_one(User, user_id)
            both_here.wait()
            answer = translate_route(
                db,
                traveler,
                route_id,
                "tr",
                settings=api_app.state.settings,
                sessions=sessions,
                completion=llm,
            )
            return {item.original: item.text for item in answer.translations}

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(request, range(2))

    assert first == second == {PALACE: TRANSLATED[PALACE], TOWER: TRANSLATED[TOWER]}
    assert len(llm.calls) == 1
