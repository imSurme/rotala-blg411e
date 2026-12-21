"""Unit tests for the smart multi-turn route assistant, richer actions, weather and privacy.

Covers CR-16 (FR-44 to FR-49, NFR-14, NFR-15, NFR-27):
- New change schemas: move_place, swap_days, replace_place, set_pace, set_budget_level,
  set_accommodation_stop
- Conversational `reply` mode with DB-verified suggested places (zero hallucination)
- Multi-turn chat history with PII masking
- Privacy: accommodation location and name never sent to the LLM (only `has_accommodation`)
- Weather context included safely in prompt data without user coordinates
"""

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from tests.unit.backend.edit_cases import (
    ARCHAEOLOGY,
    DOLMABAHCE,
    GALATA,
    HAGIA_SOPHIA,
    SULEYMANIYE,
    TOPKAPI,
    FakeSearch,
    route_place,
)
from tests.unit.backend.test_llm_edit_parser import Recorder, ScriptedCompletion

from app.llm.client import LLMClient
from app.llm.edit_parser import (
    AccommodationEdit,
    DaySwap,
    EditAccepted,
    EditClarification,
    EditNotice,
    EditReply,
    EditRequest,
    EditRouteContext,
    PlaceMove,
    PlaceReplacement,
    RouteEdit,
    VisitDurationEdit,
    parse_edit,
)
from app.llm.edit_prompts import (
    CandidateHint,
    ChatTurn,
    WeatherDaySummary,
    build_edit_messages,
    parse_edit_answer,
)
from app.schemas.llm_edit import LLMEditAnswer

MAIN, FALLBACK = "gemini/main", "groq/fallback"


def rich_route(**overrides: Any) -> EditRouteContext:
    data: dict[str, Any] = {
        "budget_try": Decimal("6000"),
        "day_count": 2,
        "interests": ["museum", "palace", "viewpoint", "historic"],
        "pace": "normal",
        "budget_level": "mid_range",
        "has_accommodation": True,
        "total_cost_try": Decimal("4500.00"),
        "total_travel_minutes": 45,
        "warnings": ["day 1 stop 2: PLACE_CLOSED"],
        "trip_month": 12,
        "day_weekdays": ["Saturday", "Sunday"],
        "places": [
            route_place(GALATA, 1),
            route_place(TOPKAPI, 1),
            route_place(HAGIA_SOPHIA, 2),
        ],
        "candidates": [
            CandidateHint(
                place_id=ARCHAEOLOGY.id,
                name=ARCHAEOLOGY.name,
                name_en=ARCHAEOLOGY.name_en,
                category="museum",
                district=ARCHAEOLOGY.district,
                area="Historic Peninsula",
                visit_minutes=120,
                fee_try=570,
                indoor=True,
            ),
            CandidateHint(
                place_id=DOLMABAHCE.id,
                name=DOLMABAHCE.name,
                name_en=DOLMABAHCE.name_en,
                category="palace",
                district=DOLMABAHCE.district,
                area="Beşiktaş-Ortaköy",
                visit_minutes=120,
                fee_try=2000,
                indoor=True,
            ),
        ],
        "weather_status": "ok",
        "weather": [
            WeatherDaySummary(
                day=1,
                date=date(2026, 12, 26),
                weekday="Saturday",
                temp_min_c=6,
                temp_max_c=11,
                rain_probability_pct=80,
                precipitation_mm=5.2,
                condition="rain",
            )
        ],
    }
    data.update(overrides)
    return EditRouteContext(**data)


def run_smart(
    text: str,
    answer: object,
    *,
    route: EditRouteContext | None = None,
    history: list[ChatTurn] | None = None,
    language: str = "tr",
) -> tuple[Any, ScriptedCompletion]:
    completion = ScriptedCompletion(answer)
    client = LLMClient((MAIN, FALLBACK), Recorder(), completion=completion)
    result = parse_edit(
        EditRequest(text=text, history=history or []),
        route or rich_route(),
        client=client,
        find_places=FakeSearch(),
        language=language,  # type: ignore[arg-type]
    )
    return result, completion


def test_llm_edit_schema_accepts_all_new_change_types_and_reply() -> None:
    parsed = LLMEditAnswer.model_validate(
        {
            "kind": "changes",
            "reply": "Topkapı'yı 2. güne aldım ve gün sonuna otele dönüş ekledim.",
            "changes": [
                {"type": "move_place", "place_name": "Topkapı Sarayı", "target_day": 2},
                {"type": "swap_days", "day_a": 1, "day_b": 2},
                {
                    "type": "replace_place",
                    "remove_place_name": "Ayasofya",
                    "add_place_name": "İstanbul Arkeoloji Müzeleri",
                },
                {"type": "set_pace", "pace": "relaxed"},
                {"type": "set_budget_level", "budget_level": "economy"},
                {
                    "type": "set_accommodation_stop",
                    "enabled": True,
                    "when": "midday",
                    "day": 1,
                    "minutes": 60,
                },
            ],
        }
    )
    assert len(parsed.changes) == 6
    assert parsed.reply is not None

    reply_only = LLMEditAnswer.model_validate(
        {
            "kind": "reply",
            "reply": (
                "Cumartesi yağmurlu görünüyor, kapalı müze olarak İstanbul Arkeoloji "
                "Müzeleri'ni önerebilirim."
            ),
            "suggested_place_ids": [ARCHAEOLOGY.id],
            "options": ["Arkeoloji Müzeleri ekle", "Tempoyu rahatlat"],
        }
    )
    assert reply_only.kind == "reply"
    assert reply_only.suggested_place_ids == [ARCHAEOLOGY.id]


def test_llm_edit_schema_rejects_reply_without_text_or_suggestions_on_changes() -> None:
    with pytest.raises(ValidationError):
        LLMEditAnswer.model_validate({"kind": "reply"})
    with pytest.raises(ValidationError):
        LLMEditAnswer.model_validate(
            {
                "kind": "changes",
                "changes": [{"type": "set_pace", "pace": "relaxed"}],
                "suggested_place_ids": [104],
            }
        )


def test_prompt_carries_rich_context_weather_history_and_masks_pii() -> None:
    route = rich_route()
    history = [
        ChatTurn(role="user", text="Bana caner@example.com veya 0555 123 45 67 üzerinden yaz"),
        ChatTurn(role="assistant", text="Rota hakkında yardımcı olabilirim."),
    ]
    messages = build_edit_messages(
        EditRequest(text="Yarın hava nasıl?", history=history), route, language="tr"
    )
    payload = json.loads(messages[1]["content"])

    assert payload["route"]["has_accommodation"] is True
    assert payload["route"]["pace"] == "normal"
    assert payload["route"]["budget_level"] == "mid_range"
    assert payload["route"]["warnings"] == ["day 1 stop 2: PLACE_CLOSED"]
    assert payload["weather"][0]["condition"] == "rain"
    assert len(payload["candidates"]) == 2
    assert "latitude" not in json.dumps(messages)
    assert "longitude" not in json.dumps(messages)
    # History masking happens in `parse_edit`
    _, completion = run_smart(
        "Yarın hava nasıl? caner@example.com",
        {"kind": "reply", "reply": "Cumartesi yağmurlu görünüyor."},
        route=route,
        history=history,
    )
    sent = completion.sent_text
    assert "caner@example.com" not in sent
    assert "0555 123 45 67" not in sent
    assert "[email]" in sent
    assert "[phone]" in sent


def test_reply_drops_ungrounded_suggested_place_ids() -> None:
    # Even if parse_edit_answer receives candidate_place_ids, a made-up ID is rejected for retry
    with pytest.raises(ValueError, match="9999"):
        parse_edit_answer(
            json.dumps({"kind": "reply", "reply": "Önerim var.", "suggested_place_ids": [9999]}),
            route_place_ids={101, 102},
            candidate_place_ids={104, 106},
        )

    result, _ = run_smart(
        "Yağmurda ne yapalım?",
        {
            "kind": "reply",
            "reply": "Kapalı mekan olarak İstanbul Arkeoloji Müzeleri harika olur.",
            "suggested_place_ids": [ARCHAEOLOGY.id],
            "options": ["Arkeoloji Müzeleri ekle"],
        },
    )
    assert result == EditReply(
        reply="Kapalı mekan olarak İstanbul Arkeoloji Müzeleri harika olur.",
        suggested_place_ids=[ARCHAEOLOGY.id],
        options=["Arkeoloji Müzeleri ekle"],
    )


def test_move_place_and_swap_days_and_pace_and_budget_level_resolve() -> None:
    result, _ = run_smart(
        "Topkapı'yı 2. günün başına taşı ve tempoyu rahatlat",
        {
            "kind": "changes",
            "reply": "Topkapı Sarayı'nı 2. günün ilk durağı yaptım ve tempoyu rahatlattım.",
            "changes": [
                {
                    "type": "move_place",
                    "place_name": "Topkapı Sarayı",
                    "place_id": TOPKAPI.id,
                    "target_day": 2,
                    "position": "start",
                },
                {"type": "set_pace", "pace": "relaxed"},
            ],
        },
    )
    assert isinstance(result, EditAccepted)
    assert result.edit.move_places == [
        PlaceMove(place_id=TOPKAPI.id, target_day=2, position="start")
    ]
    assert result.edit.pace == "relaxed"
    assert result.reply == "Topkapı Sarayı'nı 2. günün ilk durağı yaptım ve tempoyu rahatlattım."

    swapped, _ = run_smart(
        "1. ve 2. günü değiştir",
        {"kind": "changes", "changes": [{"type": "swap_days", "day_a": 1, "day_b": 2}]},
    )
    assert swapped == EditAccepted(edit=RouteEdit(swap_days=[DaySwap(day_a=1, day_b=2)]))


def test_move_place_to_invalid_day_asks_clarification() -> None:
    result, _ = run_smart(
        "Topkapı'yı 5. güne taşı",
        {
            "kind": "changes",
            "changes": [{"type": "move_place", "place_name": "Topkapı Sarayı", "target_day": 5}],
        },
    )
    assert isinstance(result, EditClarification)
    assert result.reason == "day_out_of_range"
    assert result.options == ["1. gün", "2. gün"]


def test_replace_place_resolves_explicit_and_candidate_replacements() -> None:
    explicit, _ = run_smart(
        "Ayasofya yerine Süleymaniye Camii koy",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "replace_place",
                    "remove_place_name": "Ayasofya",
                    "add_place_name": "Süleymaniye Camii",
                }
            ],
        },
    )
    assert explicit == EditAccepted(
        edit=RouteEdit(
            replace_places=[
                PlaceReplacement(remove_place_id=HAGIA_SOPHIA.id, add_place_id=SULEYMANIYE.id)
            ]
        )
    )

    by_category, _ = run_smart(
        "Galata yerine kapalı bir müze koy",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "replace_place",
                    "remove_place_name": "Galata Kulesi",
                    "category": "museum",
                    "indoor": True,
                }
            ],
        },
    )
    assert by_category == EditAccepted(
        edit=RouteEdit(
            replace_places=[
                PlaceReplacement(
                    remove_place_id=GALATA.id,
                    add_place_id=ARCHAEOLOGY.id,
                    category="museum",
                    indoor=True,
                )
            ]
        )
    )


def test_accommodation_stop_resolves_when_present_and_notices_when_missing() -> None:
    with_stay, _ = run_smart(
        "2. gün öğlen otele uğrayayım ve akşam otele döneyim",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "set_accommodation_stop",
                    "enabled": True,
                    "when": "midday",
                    "day": 2,
                    "minutes": 60,
                },
                {"type": "set_accommodation_stop", "enabled": True, "when": "end", "day": 2},
            ],
        },
        route=rich_route(has_accommodation=True),
    )
    assert with_stay == EditAccepted(
        edit=RouteEdit(
            accommodation_edits=[
                AccommodationEdit(enabled=True, when="midday", day=2, minutes=60),
                AccommodationEdit(enabled=True, when="end", day=2, minutes=0),
            ]
        )
    )

    without_stay, _ = run_smart(
        "Otelime dönmek istiyorum",
        {"kind": "changes", "changes": [{"type": "set_accommodation_stop", "enabled": True}]},
        route=rich_route(has_accommodation=False),
    )
    assert without_stay == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="no_accommodation")],
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Merhaba", False),
        ("Galata Kulesi'ni çıkar", False),
        ("Topkapı Sarayı'nı 2. güne taşı", False),
        ("Bütçeyi 5000 TL yap", False),
        ("Tempoyu rahatlat", False),
        ("Akşam otele dönmek istiyorum", False),
        ("Hava nasıl görünüyor?", True),
        ("Yağmur yağar mı?", True),
        ("Kar yağar mı acaba?", True),
        ("Ne giyeyim, şemsiye alayım mı?", True),
        ("Kapalı mekan önerir misin?", True),
        ("What is the weather forecast?", True),
        ("Any indoor museums if it rains?", True),
    ],
)
def test_wants_weather_only_triggers_for_weather_or_indoor_queries(
    text: str, expected: bool
) -> None:
    from app.text_edits.service import _wants_weather

    assert _wants_weather(text) is expected


def test_wants_weather_follows_up_only_from_the_immediately_preceding_turn() -> None:
    from app.text_edits.service import _wants_weather

    recent_weather = [
        ChatTurn(role="user", text="Yarın hava nasıl?"),
        ChatTurn(role="assistant", text="Cumartesi yağmurlu görünüyor."),
    ]
    assert _wants_weather("Peki 2. gün?", recent_weather) is True

    older_weather = [
        *recent_weather,
        ChatTurn(role="user", text="Tempoyu rahatlat"),
        ChatTurn(role="assistant", text="Tempoyu rahatlattım."),
    ]
    assert _wants_weather("Bütçeyi 5000 TL yap", older_weather) is False


@pytest.mark.parametrize(
    ("text", "expected_district"),
    [
        ("Rotamı Maltepe'ye en yakın mekanlarla oluştur", "Maltepe"),
        ("Maltepede ne gezilir?", "Maltepe"),
        ("Moda'da gezilecek yerler öner", "Kadıköy"),
        ("Kadıköydeki mekanlar neler?", "Kadıköy"),
        ("Büyükada'ya gidelim mi?", "Adalar"),
        ("Şile'de park var mı?", "Şile"),
        ("Rotayı silelim lütfen", None),
        ("Merhaba, bütçeyi 5000 TL yap", None),
    ],
)
def test_find_area_anchor_detects_districts_without_verb_false_positives(
    text: str, expected_district: str | None
) -> None:
    from app.candidates.selection import find_area_anchor

    found = find_area_anchor(text)
    if expected_district is None:
        assert found is None
    else:
        assert found is not None
        assert found[0] == expected_district


def test_area_and_weather_detection_also_read_clarification_original_request() -> None:
    from app.llm.edit_prompts import Clarification
    from app.text_edits.service import _mentioned_area, _wants_weather

    clar = Clarification(
        original_request="Rotamı Maltepe'ye en yakın mekanlarla değiştir",
        question="Hangi günü değiştirmek istersin?",
    )
    found = _mentioned_area("Hepsini", [], clar)
    assert found is not None
    assert found[0] == "Maltepe"

    weather_clar = Clarification(
        original_request="Yağmurlu günleri kapalı mekan yap",
        question="Hangi günü değiştirmek istersin?",
    )
    assert _wants_weather("2. günü", [], weather_clar) is True


def test_day_hours_resolves_and_handles_out_of_range_and_contradictions() -> None:
    valid, _ = run_smart(
        "Sabah 11'de başlayıp akşam 19:30'da bitirelim",
        {
            "kind": "changes",
            "changes": [{"type": "set_day_hours", "start_time": "11:00", "end_time": "19:30"}],
        },
    )
    assert valid == EditAccepted(
        edit=RouteEdit(day_start_minute=11 * 60, day_end_minute=19 * 60 + 30)
    )

    midnight, _ = run_smart(
        "End at midnight",
        {"kind": "changes", "changes": [{"type": "set_day_hours", "end_time": "24:00"}]},
    )
    assert midnight == EditAccepted(edit=RouteEdit(day_end_minute=24 * 60))

    too_early, _ = run_smart(
        "Start at 04:00",
        {"kind": "changes", "changes": [{"type": "set_day_hours", "start_time": "04:00"}]},
    )
    assert too_early == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="day_hours_out_of_range")],
    )

    too_short_span, _ = run_smart(
        "Start at 13:30 and finish at 15:00",
        {
            "kind": "changes",
            "changes": [{"type": "set_day_hours", "start_time": "13:30", "end_time": "15:00"}],
        },
    )
    assert too_short_span == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="day_hours_out_of_range")],
    )

    contradictory, _ = run_smart(
        "Start at 10:00 or 11:00",
        {
            "kind": "changes",
            "changes": [
                {"type": "set_day_hours", "start_time": "10:00"},
                {"type": "set_day_hours", "start_time": "11:00"},
            ],
        },
        language="tr",
    )
    assert contradictory == EditClarification(
        reason="contradiction",
        question="İsteğinde gün başlangıç saati için farklı değerler var. Hangisini istiyorsun?",
        options=["10:00", "11:00"],
    )


def test_visit_duration_resolves_and_enforces_range_and_route_membership() -> None:
    valid, _ = run_smart(
        "Topkapı Sarayı'nda 3 saat kalalım",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "set_visit_duration",
                    "place_name": "Topkapı Sarayı",
                    "place_id": TOPKAPI.id,
                    "minutes": 180,
                }
            ],
        },
    )
    assert valid == EditAccepted(
        edit=RouteEdit(visit_durations=[VisitDurationEdit(place_id=TOPKAPI.id, minutes=180)])
    )

    too_long, _ = run_smart(
        "Spend 10 hours at Topkapı",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "set_visit_duration",
                    "place_name": "Topkapı Palace",
                    "place_id": TOPKAPI.id,
                    "minutes": 600,
                }
            ],
        },
    )
    assert too_long == EditAccepted(
        edit=RouteEdit(),
        notices=[
            EditNotice(
                code="visit_duration_out_of_range",
                place_id=TOPKAPI.id,
                place_name=TOPKAPI.name,
                minutes=600,
            )
        ],
    )

    not_in_route, _ = run_smart(
        "Spend 2 hours at Süleymaniye Mosque",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "set_visit_duration",
                    "place_name": "Süleymaniye Mosque",
                    "minutes": 120,
                }
            ],
        },
    )
    assert not_in_route == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="place_not_in_route", place_name="Süleymaniye Mosque")],
    )

    with pytest.raises(ValueError, match="not one of the route's places"):
        parse_edit_answer(
            json.dumps(
                {
                    "kind": "changes",
                    "changes": [
                        {
                            "type": "set_visit_duration",
                            "place_name": "Fake Place",
                            "place_id": 9999,
                            "minutes": 120,
                        }
                    ],
                }
            ),
            route_place_ids={GALATA.id, TOPKAPI.id},
        )


def test_route_constraints_validates_day_hours_and_visit_duration_overrides() -> None:
    from app.schemas.candidate import RouteConstraints

    parsed = RouteConstraints.model_validate(
        {
            "day_start_minute": 660,
            "day_end_minute": 1170,
            "visit_minutes_overrides": {"102": 180},
        }
    )
    assert parsed.day_start_minute == 660
    assert parsed.day_end_minute == 1170
    assert parsed.visit_minutes_overrides == {102: 180}

    with pytest.raises(ValidationError):
        RouteConstraints.model_validate({"day_start_minute": 810, "day_end_minute": 930})

    with pytest.raises(ValidationError):
        RouteConstraints.model_validate({"visit_minutes_overrides": {102: 10}})


def test_visitor_type_and_start_date_resolve_shift_and_reject_past_dates() -> None:
    route = rich_route(start_date=date(2099, 5, 10), visitor_type="foreign")

    shifted, _ = run_smart(
        "Geziyi 1 hafta ileri al ve yerli ziyaretçi yap",
        {
            "kind": "changes",
            "changes": [
                {"type": "set_start_date", "shift_days": 7},
                {"type": "set_visitor_type", "visitor_type": "citizen"},
            ],
        },
        route=route,
    )
    assert shifted == EditAccepted(
        edit=RouteEdit(start_date=date(2099, 5, 17), visitor_type="citizen")
    )

    in_past, _ = run_smart(
        "Geziyi 2020-01-01 yap",
        {
            "kind": "changes",
            "changes": [{"type": "set_start_date", "start_date": "2020-01-01"}],
        },
        route=route,
    )
    assert in_past == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="start_date_in_past")],
    )

    contradiction, _ = run_smart(
        "Yerli mi yabancı mı",
        {
            "kind": "changes",
            "changes": [
                {"type": "set_visitor_type", "visitor_type": "citizen"},
                {"type": "set_visitor_type", "visitor_type": "foreign"},
            ],
        },
        route=route,
        language="tr",
    )
    assert contradiction == EditClarification(
        reason="contradiction",
        question="İsteğinde ziyaretçi tipi için farklı değerler var. Hangisini istiyorsun?",
        options=["T.C. vatandaşı", "Yabancı ziyaretçi"],
    )


def test_transit_modes_resolve_and_wire_google_routes_preferences_and_cache() -> None:
    from datetime import UTC, datetime

    from app.route_engine.distance import Coordinate
    from app.transit.client import GoogleRoutesClient
    from app.transit.service import _key

    metro_only, _ = run_smart(
        "Ben metro kullanmak istiyorum, otobüs değil",
        {
            "kind": "changes",
            "changes": [{"type": "set_transit_modes", "modes": ["SUBWAY", "SUBWAY"]}],
        },
    )
    assert metro_only == EditAccepted(
        edit=RouteEdit(transport_mode="transit", transit_modes=["SUBWAY"])
    )

    reset_all, _ = run_smart(
        "Tüm toplu taşıma araçları olsun",
        {"kind": "changes", "changes": [{"type": "set_transit_modes", "modes": []}]},
    )
    assert reset_all == EditAccepted(edit=RouteEdit(transit_modes=[]))

    no_metro, _ = run_smart(
        "Metro olmasın",
        {
            "kind": "changes",
            "changes": [
                {
                    "type": "set_transit_modes",
                    "modes": ["BUS", "FERRY", "LIGHT_RAIL", "RAIL", "TRAIN"],
                }
            ],
        },
    )
    assert no_metro == EditAccepted(
        edit=RouteEdit(transport_mode="transit", transit_modes=["BUS", "FERRY", "LIGHT_RAIL"])
    )

    sent_bodies: list[dict[str, Any]] = []

    def fake_post(_url: str, _headers: dict[str, str], body: bytes, _timeout: float) -> bytes:
        sent_bodies.append(json.loads(body.decode()))
        return b"{}"

    client = GoogleRoutesClient("test-key", post=fake_post)
    origin, dest = Coordinate(lat=41.01, lon=28.97), Coordinate(lat=41.03, lon=28.98)
    when = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)

    client.transit(origin, dest, when)
    client.transit(origin, dest, when, allowed_modes=["SUBWAY", "LIGHT_RAIL"])
    client.transit(origin, dest, when, allowed_modes=["RAIL", "FERRY"])

    assert "transitPreferences" not in sent_bodies[0]
    assert sent_bodies[0]["computeAlternativeRoutes"] is False
    # SUBWAY expands to include TRAIN for Google Routes so Istanbul's Marmaray is returned
    assert sent_bodies[1]["transitPreferences"] == {
        "allowedTravelModes": ["SUBWAY", "TRAIN", "LIGHT_RAIL"]
    }
    assert sent_bodies[1]["computeAlternativeRoutes"] is True
    # FERRY is not a Google enum; omit transitPreferences and enforce server-side
    assert "transitPreferences" not in sent_bodies[2]
    assert sent_bodies[2]["computeAlternativeRoutes"] is True
    assert _key(origin, dest, when) != _key(origin, dest, when, ("SUBWAY",))

    from app.transit.client import parse_answer

    bus_and_marmaray = json.dumps(
        {
            "routes": [
                {
                    "duration": "900s",
                    "legs": [
                        {
                            "steps": [
                                {
                                    "travelMode": "TRANSIT",
                                    "staticDuration": "600s",
                                    "transitDetails": {
                                        "transitLine": {
                                            "nameShort": "29D",
                                            "vehicle": {"type": "BUS"},
                                        },
                                        "stopDetails": {
                                            "departureStop": {"name": "İTÜ"},
                                            "arrivalStop": {"name": "Beşiktaş"},
                                        },
                                        "stopCount": 5,
                                    },
                                }
                            ]
                        }
                    ],
                },
                {
                    "duration": "1200s",
                    "legs": [
                        {
                            "steps": [
                                {
                                    "travelMode": "TRANSIT",
                                    "staticDuration": "900s",
                                    "transitDetails": {
                                        "transitLine": {
                                            "nameShort": "B1",
                                            "vehicle": {"type": "COMMUTER_TRAIN"},
                                        },
                                        "stopDetails": {
                                            "departureStop": {"name": "Sirkeci"},
                                            "arrivalStop": {"name": "Maltepe"},
                                        },
                                        "stopCount": 8,
                                    },
                                }
                            ]
                        }
                    ],
                },
            ]
        }
    ).encode()

    # Marmaray (COMMUTER_TRAIN) counts as metro under SUBWAY, while BUS 29D is skipped
    picked = parse_answer(bus_and_marmaray, allowed_modes=["SUBWAY"])
    assert picked is not None
    assert [line.name for line in picked.lines] == ["B1"]
    assert parse_answer(bus_and_marmaray, allowed_modes=["FERRY"]) is None

    # Pure-walk routes stay intact (not turned into no_transit) so walking_shorter still applies
    walk_only = json.dumps(
        {
            "routes": [
                {
                    "duration": "300s",
                    "legs": [{"steps": [{"travelMode": "WALK", "staticDuration": "300s"}]}],
                }
            ]
        }
    ).encode()
    walk_parsed = parse_answer(walk_only, allowed_modes=["SUBWAY"])
    assert walk_parsed is not None
    assert walk_parsed.lines == []


def test_meal_times_resolve_and_enforce_valid_ranges() -> None:
    valid, _ = run_smart(
        "Öğle yemeğini 14:00'te yiyelim, yemek molaları 45 dk olsun",
        {
            "kind": "changes",
            "changes": [{"type": "set_meal_times", "lunch_time": "14:00", "meal_minutes": 45}],
        },
    )
    assert valid == EditAccepted(edit=RouteEdit(lunch_minute=14 * 60, meal_minutes=45))

    too_close, _ = run_smart(
        "Öğle 15:30 akşam 16:30 olsun",
        {
            "kind": "changes",
            "changes": [{"type": "set_meal_times", "lunch_time": "15:30", "dinner_time": "16:30"}],
        },
    )
    assert too_close == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="meal_times_out_of_range")],
    )

    too_short_meal, _ = run_smart(
        "Yemek molaları 5 dk olsun",
        {"kind": "changes", "changes": [{"type": "set_meal_times", "meal_minutes": 5}]},
    )
    assert too_short_meal == EditAccepted(
        edit=RouteEdit(),
        notices=[EditNotice(code="meal_times_out_of_range")],
    )


def test_fetch_transit_durations_extracts_suggested_legs(monkeypatch: pytest.MonkeyPatch) -> None:
    """CR-16: `fetch_transit_durations` must match `status == 'suggested'` so Stage-2 refinement
    replaces Stage-1 transit estimates with real Google Transit durations."""
    from datetime import date
    from types import SimpleNamespace

    from pydantic import SecretStr

    from app.schemas.route import RouteDay, RouteStop
    from app.schemas.transit import RouteTransit, TransitLeg, TransitLine, TransitSuggestion
    from app.transit import service as transit_service

    class _FakeDb:
        def execute(self, _stmt: Any) -> Any:
            return SimpleNamespace(all=lambda: [(101, 41.01, 28.97), (102, 41.03, 28.98)])

    fake_suggestion = TransitSuggestion(
        minutes=46,
        walking_minutes=8,
        distance_meters=5200,
        lines=[
            TransitLine(
                name="M2",
                vehicle="SUBWAY",
                color="#00843d",
                from_stop="Şişhane",
                to_stop="Gayrettepe",
                stop_count=4,
                minutes=38,
                path=[],
            )
        ],
        walks=[],
    )
    monkeypatch.setattr(
        transit_service,
        "suggest_transit",
        lambda *a, **kw: RouteTransit(
            version=1,
            available=True,
            legs=[
                TransitLeg(
                    day_number=1,
                    from_place_id=None,
                    to_place_id=101,
                    to_position=1,
                    status="suggested",
                    suggestion=fake_suggestion.model_copy(update={"minutes": 24}),
                    estimated=False,
                ),
                TransitLeg(
                    day_number=1,
                    from_place_id=101,
                    to_place_id=102,
                    to_position=2,
                    status="suggested",
                    suggestion=fake_suggestion,
                    estimated=False,
                ),
            ],
        ),
    )
    days = [
        RouteDay(
            day_number=1,
            stops=[
                RouteStop(
                    position=1,
                    kind="visit",
                    place_id=101,
                    arrival_minute=560,
                    departure_minute=620,
                    travel_minutes_from_previous=20,
                    travel_mode="driving",
                ),
                RouteStop(
                    position=2,
                    kind="visit",
                    place_id=102,
                    arrival_minute=660,
                    departure_minute=720,
                    travel_minutes_from_previous=40,
                    travel_mode="driving",
                ),
            ],
        )
    ]
    settings = SimpleNamespace(google_routes_api_key=SecretStr("test-key"))
    pairs, from_start, to_start = transit_service.fetch_transit_durations(
        _FakeDb(),  # type: ignore[arg-type]
        days,
        start_date=date(2026, 12, 26),
        accommodation=None,
        allowed_modes=(),
        settings=settings,  # type: ignore[arg-type]
    )
    assert pairs == {(101, 102): 46}
    assert from_start == {101: 24}
    assert to_start == {}


def test_lookup_area_parses_istanbul_coords_and_rejects_outside_istanbul() -> None:
    """CR-16: 1-hop agentic `lookup_area` accepts Istanbul coordinates and rejects coordinates
    outside Istanbul."""
    from app.llm.edit_parser import EditLookupArea, EditRejected

    ok, _ = run_smart(
        "İTÜ Ayazağa çevresinde neler var?",
        {
            "kind": "lookup_area",
            "area_name": "İTÜ Ayazağa",
            "lat": 41.1055,
            "lon": 29.025,
        },
    )
    assert ok == EditLookupArea(area_name="İTÜ Ayazağa", lat=41.1055, lon=29.025)

    outside, _ = run_smart(
        "Kızılay çevresinde neler var?",
        {
            "kind": "lookup_area",
            "area_name": "Kızılay",
            "lat": 40.71,
            "lon": 27.95,  # west of Istanbul polygon
        },
    )
    assert isinstance(outside, EditRejected)
    assert outside.reason == "unknown_place"


def test_stage2_never_waits_past_the_generation_deadline() -> None:
    """BR-12: Stage 2 (CR-16) gets at most 5 s and none of the time after the deadline."""
    from app.generation.service import stage2_seconds

    assert stage2_seconds(100.0, 90.0) == 5.0
    assert stage2_seconds(100.0, 98.0) == 2.0
    assert stage2_seconds(100.0, 100.5) == 0.0
