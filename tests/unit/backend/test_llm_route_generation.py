"""WBS-4.4 (issue #108): the LLM part of route generation (FR-24, FR-25, FR-26, BR-12).

`generate_llm_route` asks the model chain for a route, accepts an answer only when it uses the
candidates, each once, on exactly the trip's days with 1 to 13 visits, and otherwise asks again
with the error, at most three attempts in all. Without a usable answer the caller builds the route
by its own ordering (FR-26). The real LLM is never called: every test scripts the answers.
"""

import json
from collections.abc import Sequence
from datetime import date
from types import SimpleNamespace
from typing import Any

import litellm
import pytest

from app.llm.client import LLMCallRecord, LLMClient
from app.llm.prompts import PromptCandidate, TripPreferences, build_route_messages
from app.llm.route_generation import (
    GENERATION_SECONDS,
    MAX_ANSWER_CHARS,
    MAX_ATTEMPTS,
    check_route_answer,
    generate_llm_route,
)

MAIN, FALLBACK = "gemini/main", "groq/fallback"
CANDIDATE_IDS = (11, 12, 13, 14, 15, 16)
TRIP = TripPreferences(
    start_date=date(2026, 12, 26),
    day_count=3,
    interests=["museum", "palace"],
    pace="relaxed",
    budget_level="mid_range",
)
CANDIDATES = [
    PromptCandidate(
        place_id=place_id,
        name=f"Place {place_id}",
        main_category="museum",
        district="Fatih",
        visit_minutes=60,
    )
    for place_id in CANDIDATE_IDS
]


def answer(*days: Sequence[int], explanation: str = "Matches the museum interest.") -> str:
    return json.dumps(
        {
            "days": [
                {
                    "day_number": number,
                    "stops": [{"place_id": p, "explanation": explanation} for p in places],
                }
                for number, places in enumerate(days, start=1)
            ]
        }
    )


VALID = answer([11, 12], [13, 14], [15])


def llm_response(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=2000, completion_tokens=300),
    )


def rate_limited(model: str) -> Exception:
    return litellm.RateLimitError(message="quota", llm_provider="gemini", model=model)


def timed_out(model: str) -> Exception:
    return litellm.Timeout(message="slow", model=model, llm_provider="groq")


class ScriptedCompletion:
    """Returns the scripted results in order, whatever the model; an exception is raised."""

    def __init__(self, *results: object) -> None:
        self.results = list(results)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return llm_response(str(result))


class Recorder:
    def __init__(self) -> None:
        self.records: list[LLMCallRecord] = []

    def __call__(self, batch: Sequence[LLMCallRecord]) -> None:
        self.records.extend(batch)


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def run(
    *results: object,
    models: Sequence[str] = (MAIN, FALLBACK),
    recorder: Recorder | None = None,
    deadline: float | None = None,
    clock: FakeClock | None = None,
) -> tuple[Any, ScriptedCompletion]:
    completion = ScriptedCompletion(*results)
    client = LLMClient(
        models, recorder or Recorder(), completion=completion, clock=clock or FakeClock()
    )
    result = generate_llm_route(TRIP, CANDIDATES, client=client, deadline=deadline)
    return result, completion


def last_feedback(completion: ScriptedCompletion) -> str:
    return completion.calls[-1]["messages"][-1]["content"]


# --- FR-24, FR-25: a valid answer --------------------------------------------------------------


def test_a_valid_answer_is_used_at_once() -> None:
    result, completion = run(VALID)

    assert result.route is not None
    assert [[s.place_id for s in d.stops] for d in result.route.days] == [[11, 12], [13, 14], [15]]
    assert result.attempts == 1
    assert result.model == MAIN
    assert result.fallback_reason is None
    assert len(completion.calls) == 1


def test_the_first_request_is_the_route_prompt() -> None:
    _, completion = run(VALID)

    assert completion.calls[0]["messages"] == build_route_messages(TRIP, CANDIDATES)


def test_explanations_are_kept_per_visit() -> None:
    result, _ = run(answer([11], [12], [13], explanation="Ottoman palace for a palace lover."))

    assert result.route is not None
    assert {s.explanation for d in result.route.days for s in d.stops} == {
        "Ottoman palace for a palace lover."
    }


def test_every_call_is_recorded_as_generate() -> None:
    recorder = Recorder()

    run("not json", VALID, recorder=recorder)

    assert [(r.purpose, r.outcome) for r in recorder.records] == [
        ("generate", "invalid_output"),
        ("generate", "ok"),
    ]


# --- FR-25: invalid answers are asked again with the error ------------------------------------


@pytest.mark.parametrize(
    ("invalid", "error_part"),
    [
        pytest.param(answer([11, 99], [13], [15]), "99", id="place-not-a-candidate"),
        pytest.param(answer([11, 12], [12], [15]), "more than once", id="place-twice"),
        pytest.param(answer([11, 12], [13, 14]), "3 days", id="too-few-days"),
        pytest.param(answer([11], [12], [13], [14]), "3 days", id="too-many-days"),
        pytest.param("not json at all", "JSON", id="invalid-json"),
        pytest.param(
            json.dumps({"days": [1, 2, 3]}), "days.0", id="days-not-objects"
        ),  # Groq once returned non-object `days` items
        pytest.param(
            json.dumps({"days": [{"day_number": 1, "stops": []}]}), "stops", id="day-without-visit"
        ),
    ],
)
def test_an_invalid_answer_is_asked_again_with_its_error(invalid: str, error_part: str) -> None:
    result, completion = run(invalid, VALID)

    assert result.route is not None
    assert result.attempts == 2
    retry = completion.calls[1]["messages"]
    assert retry[: len(retry) - 2] == build_route_messages(TRIP, CANDIDATES)
    assert retry[-2] == {"role": "assistant", "content": invalid}
    assert retry[-1]["role"] == "user"
    assert error_part in retry[-1]["content"]


def test_a_day_with_14_visits_is_rejected_and_asked_again() -> None:
    # @SC-01 "An LLM day with more than 13 visits is not accepted" (BR-04, Q-37)
    many = tuple(range(101, 115))
    candidates = CANDIDATES + [
        PromptCandidate(
            place_id=p,
            name=f"Place {p}",
            main_category="museum",
            district="Fatih",
            visit_minutes=30,
        )
        for p in many
    ]
    completion = ScriptedCompletion(answer(many, [11], [12]), VALID)
    client = LLMClient((MAIN,), Recorder(), completion=completion)

    result = generate_llm_route(TRIP, candidates, client=client)

    assert len(completion.calls) == 2
    assert "13" in last_feedback(completion)
    assert result.route is not None
    assert all(len(d.stops) <= 13 for d in result.route.days)


def test_the_error_sent_back_is_shortened() -> None:
    _, completion = run(answer([11, 12], [13], [15], explanation="x" * 5000), VALID)

    assert len(last_feedback(completion)) < 1200


def test_a_retry_sends_only_the_last_invalid_answer_and_its_error() -> None:
    # Groq's free tier allows 8K tokens per minute and a generation takes about 2.9K: earlier
    # answers and errors are not piled up in the third attempt (review of #108).
    first, second = answer([99], [12], [13]), answer([11], [98], [13])

    _, completion = run(first, second, VALID)

    third = completion.calls[2]["messages"]
    assert third[:-2] == build_route_messages(TRIP, CANDIDATES)
    assert third[-2] == {"role": "assistant", "content": second}
    assert "98" in third[-1]["content"]
    assert first not in [m["content"] for m in third]
    assert "99" not in third[-1]["content"]


def test_the_invalid_answer_sent_back_is_shortened() -> None:
    long_answer = answer([11, 12], [13], [15], explanation="x" * 5000)

    _, completion = run(long_answer, VALID)

    sent_back = completion.calls[1]["messages"][-2]["content"]
    assert len(sent_back) <= MAX_ANSWER_CHARS
    assert sent_back.startswith(long_answer[:100])


def test_a_short_invalid_answer_is_sent_back_unchanged() -> None:
    _, completion = run("not json", VALID)

    assert completion.calls[1]["messages"][-2]["content"] == "not json"


def test_three_invalid_answers_leave_the_route_to_rotalas_own_ordering() -> None:
    # @SC-08 "Invalid LLM answers are retried and then replaced by Rotala's own ordering"
    not_a_candidate = answer([11], [12], [999])

    result, completion = run(not_a_candidate, not_a_candidate, not_a_candidate)

    assert MAX_ATTEMPTS == 3
    assert len(completion.calls) == 3
    assert result.route is None
    assert result.attempts == 3
    assert result.fallback_reason == "invalid_output"


# --- FR-26, BR-12: providers and time -----------------------------------------------------------


def test_a_rate_limited_main_provider_falls_back_to_the_next_model() -> None:
    # @SC-08 "The fallback provider is used when the main provider is rate-limited"
    result, completion = run(rate_limited(MAIN), VALID)

    assert result.route is not None
    assert result.model == FALLBACK
    assert result.attempts == 1
    assert [c["model"] for c in completion.calls] == [MAIN, FALLBACK]


def test_when_both_providers_fail_no_attempt_is_repeated() -> None:
    # @SC-08 "A route is still produced when both providers fail": the chain was tried once;
    # trying it again would only spend quota and time (like the edit parser, UC-05 E2).
    recorder = Recorder()

    result, completion = run(timed_out(MAIN), timed_out(FALLBACK), recorder=recorder)

    assert result.route is None
    assert result.fallback_reason == "no_provider"
    assert result.attempts == 1
    assert len(completion.calls) == 2
    assert [r.outcome for r in recorder.records] == ["timeout", "timeout"]


def test_a_provider_failure_after_an_invalid_answer_ends_the_loop() -> None:
    result, completion = run("not json", timed_out(MAIN), timed_out(FALLBACK))

    assert result.route is None
    assert result.fallback_reason == "no_provider"
    assert result.attempts == 2
    assert len(completion.calls) == 3


def test_no_call_starts_after_the_deadline() -> None:
    clock = FakeClock()

    result, completion = run(VALID, deadline=clock.now, clock=clock)

    assert completion.calls == []
    assert result.route is None
    assert result.fallback_reason == "no_provider"


def test_the_deadline_cuts_the_call_timeout() -> None:
    # the client cuts the 10 s call timeout to the time left before the deadline (BR-12)
    clock = FakeClock()

    _, completion = run(VALID, deadline=clock.now + 4.0, clock=clock)

    assert completion.calls[0]["timeout"] == pytest.approx(4.0)


def test_the_generation_limit_is_br_12s_25_seconds() -> None:
    assert GENERATION_SECONDS == 25.0


# --- check_route_answer (FR-25) -------------------------------------------------------------------


def test_check_accepts_a_code_fenced_answer() -> None:
    route = check_route_answer(
        f"```json\n{VALID}\n```", candidate_ids=frozenset(CANDIDATE_IDS), day_count=3
    )

    assert len(route.days) == 3


def test_check_names_every_place_that_is_not_a_candidate() -> None:
    with pytest.raises(ValueError, match=r"97.*98|98.*97") as error:
        check_route_answer(
            answer([97], [98], [11]), candidate_ids=frozenset(CANDIDATE_IDS), day_count=3
        )

    assert "candidate" in str(error.value)


def test_check_needs_candidates() -> None:
    with pytest.raises(ValueError, match="candidate"):
        generate_llm_route(TRIP, [], client=LLMClient((MAIN,), Recorder()))
