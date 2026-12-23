"""Unit tests for the FR-39 LLM repair correction callback (`app/llm/repair_prompts.py`)."""

import json
from datetime import date

import pytest
from tests.unit.backend.test_llm_edit_parser import Recorder, ScriptedCompletion

from app.llm.client import LLMClient
from app.llm.prompts import PromptCandidate, TripPreferences
from app.llm.repair_prompts import (
    build_repair_messages,
    make_repair_callback,
    parse_repair_answer,
)
from app.schemas.route import RouteWarning


def _trip() -> TripPreferences:
    return TripPreferences(
        start_date=date(2026, 12, 26),
        day_count=2,
        interests=["museum", "palace"],
        pace="normal",
        budget_level="economy",
        entry_budget_try=1000,
        day_visit_minutes=300,
    )


def _candidates() -> list[PromptCandidate]:
    return [
        PromptCandidate(
            place_id=1,
            name="Topkapı Sarayı",
            main_category="palace",
            district="Fatih",
            visit_minutes=150,
            area="Historic Peninsula",
            fee_try=2000,
        ),
        PromptCandidate(
            place_id=2,
            name="Gülhane Parkı",
            main_category="park",
            district="Fatih",
            visit_minutes=45,
            area="Historic Peninsula",
            fee_try=0,
        ),
        PromptCandidate(
            place_id=3,
            name="İstanbul Arkeoloji Müzeleri",
            main_category="museum",
            district="Fatih",
            visit_minutes=120,
            area="Historic Peninsula",
            fee_try=570,
        ),
    ]


def test_build_repair_messages_includes_violations_and_candidates_without_pii() -> None:
    warnings = [RouteWarning(code="BUDGET_EXCEEDED")]
    messages = build_repair_messages([[1], [3]], warnings, _trip(), _candidates())

    assert [m["role"] for m in messages] == ["system", "user"]
    payload = json.loads(messages[1]["content"])
    assert payload["current_days"] == [[1], [3]]
    assert payload["violations"] == [{"code": "BUDGET_EXCEEDED"}]
    assert [c["id"] for c in payload["candidates"]] == [1, 2, 3]


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps({"days": [[2], [3]]}),
        json.dumps(
            {
                "days": [
                    {"day_number": 1, "stops": [{"place_id": 2}]},
                    {"day_number": 2, "stops": [{"place_id": 3}]},
                ]
            }
        ),
    ],
)
def test_parse_repair_answer_accepts_compact_and_route_shapes(raw: str) -> None:
    assert parse_repair_answer(raw, day_count=2, allowed_ids={1, 2, 3}) == [[2], [3]]


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps({"days": [[2]]}),  # wrong day count
        json.dumps({"days": [[2], [99]]}),  # unknown place
        json.dumps({"days": [[2], [2]]}),  # duplicate place
        json.dumps({"days": [[], [3]]}),  # empty day
        "not json",
    ],
)
def test_parse_repair_answer_rejects_invalid_answers(raw: str) -> None:
    with pytest.raises(ValueError, match=r".+"):
        parse_repair_answer(raw, day_count=2, allowed_ids={1, 2, 3})


def test_repair_callback_calls_llm_with_repair_purpose_and_respects_time_left() -> None:
    recorder = Recorder()
    completion = ScriptedCompletion({"days": [[2], [3]]})
    client = LLMClient(("gemini/main",), recorder, completion=completion, clock=lambda: 10.0)
    correct = make_repair_callback(_trip(), _candidates(), client=client)

    # Too little time left -> skips LLM call
    assert correct([[1], [3]], [RouteWarning(code="BUDGET_EXCEEDED")], 0.5) is None
    assert completion.calls == []

    # Enough time left -> calls LLM and records purpose="repair"
    answer = correct([[1], [3]], [RouteWarning(code="BUDGET_EXCEEDED")], 5.0)
    assert answer == [[2], [3]]
    assert len(recorder.records) == 1
    assert recorder.records[0].purpose == "repair"
    assert recorder.records[0].outcome == "ok"


def test_repair_callback_returns_none_on_invalid_output() -> None:
    recorder = Recorder()
    completion = ScriptedCompletion({"days": [[999], [3]]})
    client = LLMClient(("gemini/main",), recorder, completion=completion, clock=lambda: 10.0)
    correct = make_repair_callback(_trip(), _candidates(), client=client)

    assert correct([[1], [3]], [RouteWarning(code="BUDGET_EXCEEDED")], 5.0) is None
    assert recorder.records[0].outcome == "invalid_output"


def test_repair_callback_does_not_ask_an_answered_question_again() -> None:
    """The repair refused the answer and changed nothing, so the same question would only use the
    repair's last seconds and the quota (BR-12); another route is a new question."""
    completion = ScriptedCompletion({"days": [[2], [3]]}, {"days": [[2], [1]]})
    client = LLMClient(("gemini/main",), Recorder(), completion=completion, clock=lambda: 10.0)
    correct = make_repair_callback(_trip(), _candidates(), client=client)
    warnings = [RouteWarning(code="BUDGET_EXCEEDED")]

    assert correct([[1], [3]], warnings, 5.0) == [[2], [3]]
    assert correct([[1], [3]], warnings, 4.0) is None
    assert len(completion.calls) == 1

    assert correct([[3], [1]], warnings, 3.0) == [[2], [1]]
    assert len(completion.calls) == 2


def test_repair_callback_asks_again_after_an_invalid_answer() -> None:
    completion = ScriptedCompletion({"days": [[999], [3]]}, {"days": [[2], [3]]})
    client = LLMClient(("gemini/main",), Recorder(), completion=completion, clock=lambda: 10.0)
    correct = make_repair_callback(_trip(), _candidates(), client=client)
    warnings = [RouteWarning(code="BUDGET_EXCEEDED")]

    assert correct([[1], [3]], warnings, 5.0) is None
    assert correct([[1], [3]], warnings, 4.0) == [[2], [3]]
