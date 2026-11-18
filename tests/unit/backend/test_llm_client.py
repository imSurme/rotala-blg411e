"""WBS-4.3 (issue #20): LiteLLM client with the Gemini → Groq fallback and the call log.

The real LLM is never called: every test passes a fake `completion` function.
"""

import dataclasses
import json
from collections.abc import Callable, Sequence
from functools import partial
from types import SimpleNamespace
from typing import Any

import litellm
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.llm.client import (
    CALL_TIMEOUT_SECONDS,
    EDIT_MODELS,
    EDIT_REASONING_EFFORT,
    ROUTE_MODELS,
    ROUTE_REASONING_EFFORT,
    LLMCallRecord,
    LLMClient,
    edit_client,
    route_client,
)
from app.llm.prompts import parse_route_answer

# A made-up chain for the client's behaviour, so these tests do not depend on the model order.
CHAIN = ("gemini/main", "gemini/second", "gemini/third", "groq/fallback")
MAIN, SECOND, THIRD, FALLBACK = CHAIN
MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": "{}"}]
VALID = json.dumps(
    {"days": [{"day_number": 1, "stops": [{"place_id": 5, "explanation": "Great view."}]}]}
)


def response(
    content: str | None, usage: tuple[int, int] | None = (120, 40), *, choices: Any = ...
) -> SimpleNamespace:
    if choices is ...:
        choices = [SimpleNamespace(message=SimpleNamespace(content=content))]
    return SimpleNamespace(
        choices=choices,
        usage=None
        if usage is None
        else SimpleNamespace(prompt_tokens=usage[0], completion_tokens=usage[1]),
    )


def rate_limit(model: str) -> Exception:
    return litellm.RateLimitError(message="quota", llm_provider="gemini", model=model)


def timeout(model: str) -> Exception:
    return litellm.Timeout(message="slow", model=model, llm_provider="gemini")


def server_error(model: str) -> Exception:
    return litellm.APIConnectionError(message="down", llm_provider="groq", model=model)


class FakeCompletion:
    """Answers per model: a response, or an exception factory. Records every call."""

    def __init__(self, answers: dict[str, object], clock: "FakeClock | None" = None) -> None:
        self.answers = answers
        self.calls: list[dict[str, Any]] = []
        self.clock = clock

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.clock:
            self.clock.now += 1.5  # every call takes 1.5 s
        result = self.answers[kwargs["model"]]
        if callable(result):
            raise result(kwargs["model"])
        return result

    @property
    def models(self) -> list[str]:
        return [call["model"] for call in self.calls]


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Recorder:
    """Stands in for the call log: one call per attempt, with that attempt's records."""

    def __init__(self) -> None:
        self.batches: list[list[LLMCallRecord]] = []
        self.records: list[LLMCallRecord] = []  # every record of the test, in order

    def __call__(self, batch: Sequence[LLMCallRecord]) -> None:
        self.batches.append(list(batch))
        self.records.extend(batch)


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
def records(recorder: Recorder) -> list[LLMCallRecord]:
    return recorder.records


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def make_client(
    recorder: Recorder, clock: FakeClock
) -> Callable[[dict[str, object]], tuple[LLMClient, FakeCompletion]]:
    def make(answers: dict[str, object]) -> tuple[LLMClient, FakeCompletion]:
        fake = FakeCompletion(answers, clock)
        client = LLMClient(
            CHAIN,
            recorder,
            api_keys={"gemini": "g-key", "groq": "q-key"},
            completion=fake,
            clock=clock,
        )
        return client, fake

    return make


def attempt(client: LLMClient, **kwargs: Any) -> Any:
    return client.attempt("generate", MESSAGES, parse_route_answer, **kwargs)


def outcomes(records: list[LLMCallRecord]) -> list[tuple[str, str]]:
    return [(r.model, r.outcome) for r in records]


# Model chain


def test_route_models_follow_the_measured_chain() -> None:
    # PR #21 measurements on the free tier (7 Nov): Flash Lite 1.7-3.9 s, Groq 2.3 s with low
    # reasoning; 3.8 Flash timed out twice after 60 s and stays as the last resort.
    assert ROUTE_MODELS == (
        "gemini/gemini-3.5-flash-lite",
        "groq/openai/gpt-oss-120b",
        "gemini/gemini-3.8-flash",
    )


def test_route_reasoning_effort_is_low() -> None:
    assert ROUTE_REASONING_EFFORT == "low"


def test_call_timeout_is_ten_seconds() -> None:
    assert CALL_TIMEOUT_SECONDS == 10.0  # BR-12, provisional


# Success on the main model


def test_valid_answer_from_the_main_model(make_client, records) -> None:
    client, fake = make_client({MAIN: response(VALID)})

    result = attempt(client)

    assert result.status == "ok"
    assert result.model == MAIN
    assert result.value.days[0].stops[0].place_id == 5
    assert fake.models == [MAIN]
    assert outcomes(records) == [(MAIN, "ok")]


def test_call_is_recorded_with_numbers_only(make_client, records) -> None:
    client, _ = make_client({MAIN: response(VALID, usage=(120, 40))})

    attempt(client)

    assert records == [
        LLMCallRecord(
            purpose="generate",
            provider="gemini",
            model=MAIN,
            prompt_tokens=120,
            completion_tokens=40,
            latency_ms=1500,
            outcome="ok",
        )
    ]


def test_record_has_no_text_fields() -> None:
    # FR-28: never the prompt or the answer.
    assert {f.name for f in dataclasses.fields(LLMCallRecord)} == {
        "purpose",
        "provider",
        "model",
        "prompt_tokens",
        "completion_tokens",
        "latency_ms",
        "outcome",
    }


def test_missing_usage_gives_null_token_counts(make_client, records) -> None:
    client, _ = make_client({MAIN: response(VALID, usage=None)})

    attempt(client)

    assert (records[0].prompt_tokens, records[0].completion_tokens) == (None, None)


def test_request_options(make_client) -> None:
    client, fake = make_client({MAIN: response(VALID)})

    attempt(client)

    [call] = fake.calls
    assert call["messages"] == MESSAGES
    assert call["timeout"] == CALL_TIMEOUT_SECONDS
    assert call["num_retries"] == 0  # BR-12 counts every call; LiteLLM must not retry
    assert call["response_format"] == {"type": "json_object"}
    assert call["api_key"] == "g-key"
    assert "reasoning_effort" not in call  # the provider's default unless the client sets one


def test_reasoning_effort_is_sent_to_every_model(recorder) -> None:
    fake = FakeCompletion({MAIN: rate_limit, SECOND: response(VALID)})
    client = LLMClient(CHAIN, recorder, completion=fake, reasoning_effort="low")

    attempt(client)

    assert [c["reasoning_effort"] for c in fake.calls] == ["low", "low"]


def test_purpose_is_recorded(make_client, records) -> None:
    client, _ = make_client({MAIN: response(VALID)})

    client.attempt("repair", MESSAGES, parse_route_answer)

    assert records[0].purpose == "repair"


# FR-26: fallback after an error, a timeout or a rate limit


@pytest.mark.parametrize(
    ("failure", "outcome"),
    [
        pytest.param(rate_limit, "rate_limited", id="rate-limit"),
        pytest.param(timeout, "timeout", id="timeout"),
        pytest.param(server_error, "error", id="server-error"),
        pytest.param(lambda model: RuntimeError("bug"), "error", id="unexpected-exception"),
    ],
)
def test_failure_of_the_main_model_goes_to_the_next(make_client, records, failure, outcome) -> None:
    client, fake = make_client({MAIN: failure, SECOND: response(VALID)})

    result = attempt(client)

    assert result.status == "ok"
    assert result.model == SECOND
    assert fake.models == [MAIN, SECOND]
    assert outcomes(records) == [(MAIN, outcome), (SECOND, "ok")]


def test_failed_call_has_latency_and_no_tokens(make_client, records) -> None:
    client, _ = make_client({MAIN: rate_limit, SECOND: response(VALID)})

    attempt(client)

    failed = records[0]
    assert (failed.prompt_tokens, failed.completion_tokens, failed.latency_ms) == (None, None, 1500)


def test_third_model_is_used_when_the_first_two_fail(make_client, records) -> None:
    client, fake = make_client({MAIN: rate_limit, SECOND: rate_limit, THIRD: response(VALID)})

    result = attempt(client)

    assert result.model == THIRD
    assert fake.calls[-1]["api_key"] == "g-key"
    assert outcomes(records) == [(MAIN, "rate_limited"), (SECOND, "rate_limited"), (THIRD, "ok")]


def test_last_model_is_used_when_every_other_model_fails(make_client, records) -> None:
    client, fake = make_client(
        {MAIN: rate_limit, SECOND: timeout, THIRD: server_error, FALLBACK: response(VALID)}
    )

    result = attempt(client)

    assert result.model == FALLBACK
    assert fake.calls[-1]["api_key"] == "q-key"
    assert records[-1].provider == "groq"
    assert outcomes(records) == [
        (MAIN, "rate_limited"),
        (SECOND, "timeout"),
        (THIRD, "error"),
        (FALLBACK, "ok"),
    ]


def test_no_provider_when_every_model_fails(make_client, records) -> None:
    client, fake = make_client(
        {MAIN: rate_limit, SECOND: server_error, THIRD: rate_limit, FALLBACK: timeout}
    )

    result = attempt(client)

    assert result.status == "no_provider"
    assert result.value is None
    assert result.model is None
    assert fake.models == list(CHAIN)
    assert [r.outcome for r in records] == ["rate_limited", "error", "rate_limited", "timeout"]


# A response without an answer is a provider failure, not invalid output (PR #21 review)


@pytest.mark.parametrize(
    "choices",
    [
        pytest.param([], id="no-choices"),
        pytest.param(None, id="choices-null"),
        pytest.param([SimpleNamespace(message=None)], id="no-message"),
    ],
)
def test_response_without_an_answer_goes_to_the_next_model(make_client, records, choices) -> None:
    client, fake = make_client(
        {MAIN: response(None, usage=(120, 0), choices=choices), SECOND: response(VALID)}
    )

    result = attempt(client)

    assert result.status == "ok"
    assert result.model == SECOND
    assert fake.models == [MAIN, SECOND]
    assert outcomes(records) == [(MAIN, "error"), (SECOND, "ok")]
    # The provider reported usage, so the tokens are recorded although the answer is missing.
    assert (records[0].prompt_tokens, records[0].completion_tokens) == (120, 0)


# FR-28: the records of one attempt go to the call log together, once per attempt


def test_one_recorder_call_per_attempt(make_client, recorder) -> None:
    client, _ = make_client({MAIN: rate_limit, SECOND: timeout, THIRD: response(VALID)})

    attempt(client)
    attempt(client)

    assert [[r.model for r in batch] for batch in recorder.batches] == [
        [MAIN, SECOND, THIRD],
        [MAIN, SECOND, THIRD],
    ]


def test_records_are_kept_when_parsing_raises_an_unexpected_error(make_client, recorder) -> None:
    client, _ = make_client({MAIN: rate_limit, SECOND: response(VALID)})

    def broken_parse(text: str) -> None:
        raise RuntimeError("bug in the parser")

    with pytest.raises(RuntimeError, match="bug in the parser"):
        client.attempt("generate", MESSAGES, broken_parse)

    # The calls made before the bug are still handed to the call log.
    assert [[r.outcome for r in batch] for batch in recorder.batches] == [["rate_limited"]]


# Invalid output: no fallback (BR-12); the caller asks again with the error (FR-25, WBS-4.4)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("Sorry, I cannot help.", id="prose"),
        pytest.param("", id="empty"),
        pytest.param(None, id="no-content"),
    ],
)
def test_invalid_output_ends_the_attempt_without_fallback(make_client, records, content) -> None:
    client, fake = make_client({MAIN: response(content), SECOND: response(VALID)})

    result = attempt(client)

    assert result.status == "invalid_output"
    assert result.value is None
    assert result.model == MAIN
    assert result.error  # the validation error, for the retry with error feedback
    assert result.raw_text == (content or "")
    assert fake.models == [MAIN]
    assert outcomes(records) == [(MAIN, "invalid_output")]


def test_invalid_output_keeps_the_token_counts(make_client, records) -> None:
    client, _ = make_client({MAIN: response("nope", usage=(300, 7))})

    attempt(client)

    assert (records[0].prompt_tokens, records[0].completion_tokens) == (300, 7)


# BR-12: the caller's deadline (25 s for one generation)


def test_timeout_is_shortened_to_the_time_left(make_client, clock) -> None:
    client, fake = make_client({MAIN: response(VALID)})

    attempt(client, deadline=clock.now + 4)

    assert fake.calls[0]["timeout"] == 4


def test_no_call_after_the_deadline(make_client, records, clock) -> None:
    client, fake = make_client({MAIN: rate_limit, SECOND: response(VALID)})

    # The main call takes 1.5 s, so nothing is left for the second model.
    result = attempt(client, deadline=clock.now + 1.5)

    assert result.status == "no_provider"
    assert fake.models == [MAIN]
    assert outcomes(records) == [(MAIN, "rate_limited")]


def test_deadline_already_passed_makes_no_call(make_client, recorder, clock) -> None:
    client, fake = make_client({MAIN: response(VALID)})

    result = attempt(client, deadline=clock.now - 1)

    assert result.status == "no_provider"
    assert fake.calls == []
    assert recorder.batches == []  # no request, so no call log transaction


# Configuration


def test_client_needs_at_least_one_model(recorder) -> None:
    with pytest.raises(ValueError, match="at least one model"):
        LLMClient((), recorder)


def test_missing_api_key_is_not_sent(recorder) -> None:
    fake = FakeCompletion({MAIN: response(VALID)})
    client = LLMClient(CHAIN, recorder, api_keys={}, completion=fake)

    attempt(client)

    assert "api_key" not in fake.calls[0]


def test_route_client_uses_the_route_chain_keys_and_reasoning(recorder) -> None:
    settings = Settings(
        _env_file=None, gemini_api_key=SecretStr("g-secret"), groq_api_key=SecretStr("q-secret")
    )
    lite, groq, flash = ROUTE_MODELS
    fake = FakeCompletion({lite: rate_limit, groq: rate_limit, flash: response(VALID)})

    client = route_client(settings, recorder, completion=fake)
    attempt(client)

    assert fake.models == list(ROUTE_MODELS)
    assert [c["api_key"] for c in fake.calls] == ["g-secret", "q-secret", "g-secret"]
    assert {c["reasoning_effort"] for c in fake.calls} == {ROUTE_REASONING_EFFORT}


def test_edit_models_are_flash_lite_then_groq() -> None:
    # WBS-6.1 (#56), BR-12: text edits use the first two models of the route chain only.
    assert EDIT_MODELS == ("gemini/gemini-3.5-flash-lite", "groq/openai/gpt-oss-120b")


def test_edit_client_uses_the_edit_chain_keys_and_reasoning(recorder, records) -> None:
    settings = Settings(
        _env_file=None, gemini_api_key=SecretStr("g-secret"), groq_api_key=SecretStr("q-secret")
    )
    lite, groq = EDIT_MODELS
    fake = FakeCompletion({lite: rate_limit, groq: rate_limit})

    client = edit_client(settings, recorder, completion=fake)
    result = client.attempt("edit_parse", MESSAGES, parse_route_answer)

    assert result.status == "no_provider"
    assert fake.models == list(EDIT_MODELS)
    assert [c["api_key"] for c in fake.calls] == ["g-secret", "q-secret"]
    assert {c["reasoning_effort"] for c in fake.calls} == {EDIT_REASONING_EFFORT}
    assert {r.purpose for r in records} == {"edit_parse"}


def test_api_keys_are_secret_in_the_settings() -> None:
    settings = Settings(_env_file=None, gemini_api_key="g-secret")

    assert "g-secret" not in repr(settings)


def test_works_with_litellm_mock_responses(recorder, records) -> None:
    # The real litellm.completion with LiteLLM's built-in mock: no network call is made.
    completion = partial(litellm.completion, mock_response=VALID)
    client = LLMClient(ROUTE_MODELS, recorder, api_keys={"gemini": "x"}, completion=completion)

    result = attempt(client)

    assert result.status == "ok"
    assert records[0].outcome == "ok"
    assert records[0].prompt_tokens is not None
