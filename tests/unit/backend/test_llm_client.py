"""WBS-4.3 (issue #20): LiteLLM client with the Gemini → Groq fallback and the call log.

The real LLM is never called: every test passes a fake `completion` function.
"""

import dataclasses
import json
import logging
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import litellm
import pytest
from pydantic import SecretStr, ValidationError

from app.core import config
from app.core.config import Settings
from app.llm import client as llm_client
from app.llm.client import (
    EDIT_CALL_SECONDS,
    EDIT_MODELS,
    EDIT_REASONING_EFFORT,
    ROUTE_CALL_SECONDS,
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
KEYS = ("g-key", "q-key")  # the API keys of `make_client`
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
            api_keys=dict(zip(("gemini", "groq"), KEYS, strict=True)),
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


def test_a_route_call_may_take_15_seconds() -> None:
    assert ROUTE_CALL_SECONDS == 15.0  # BR-12, CR-15 (#216)


def test_an_edit_parsing_call_may_take_10_seconds() -> None:
    # CR-15 (#216): the parser's calls share EDIT_PARSE_SECONDS (15 s, Q-63), so a 10 s call
    # leaves time for the fallback model.
    assert EDIT_CALL_SECONDS == 10.0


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
    assert call["timeout"] == EDIT_CALL_SECONDS  # the shorter limit unless the caller passes one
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


# Issue #28 (NFR-15, FR-28): failed provider calls are logged by model, outcome and class only

# Provider errors can repeat the request; this one carries user and place text.
USER_TEXT = "Ayşe Yılmaz, ayse@example.com, wants Topkapı"
LOG_MESSAGES = [{"role": "user", "content": USER_TEXT}]


def client_warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "app.llm.client"]


@pytest.mark.parametrize(
    ("failure", "outcome", "error_class"),
    [
        pytest.param(rate_limit, "rate_limited", "RateLimitError", id="rate-limit"),
        pytest.param(timeout, "timeout", "Timeout", id="timeout"),
        pytest.param(server_error, "error", "APIConnectionError", id="error"),
    ],
)
def test_failed_call_logs_model_outcome_and_exception_class(
    make_client, caplog, failure, outcome, error_class
) -> None:
    client, _ = make_client({MAIN: failure, SECOND: response(VALID)})

    with caplog.at_level(logging.DEBUG):
        attempt(client)

    [record] = client_warnings(caplog)
    assert record.levelno == logging.WARNING
    # The whole message: `error=` contains "error", so a part check would pass a wrong outcome.
    assert record.getMessage() == (
        f"LLM call failed: model={MAIN}, outcome={outcome}, error={error_class}"
    )


def test_failed_call_never_logs_the_exception_message_prompt_or_answer(make_client, caplog) -> None:
    def leaky(model: str) -> Exception:
        return litellm.RateLimitError(
            message=f"quota for request {USER_TEXT}", llm_provider="gemini", model=model
        )

    client, _ = make_client({MAIN: leaky, SECOND: response(VALID)})

    with caplog.at_level(logging.DEBUG):
        result = client.attempt("generate", LOG_MESSAGES, parse_route_answer)

    assert result.status == "ok"
    assert len(client_warnings(caplog)) == 1
    for fragment in (USER_TEXT, "ayse@example.com", "quota for request", "Great view.", *KEYS):
        assert fragment not in caplog.text
    assert client_warnings(caplog)[0].exc_info is None  # a traceback would repeat the message


def test_response_without_an_answer_is_logged_as_an_error(make_client, caplog) -> None:
    client, _ = make_client({MAIN: response(None, choices=[]), SECOND: response(VALID)})

    with caplog.at_level(logging.DEBUG):
        attempt(client)

    [record] = client_warnings(caplog)
    assert record.getMessage() == f"LLM call failed: model={MAIN}, outcome=error, error=IndexError"


def test_every_failed_call_of_an_attempt_is_logged(make_client, caplog) -> None:
    client, _ = make_client(
        {MAIN: rate_limit, SECOND: timeout, THIRD: server_error, FALLBACK: rate_limit}
    )

    with caplog.at_level(logging.DEBUG):
        assert attempt(client).status == "no_provider"

    messages = [r.getMessage() for r in client_warnings(caplog)]
    assert len(messages) == len(CHAIN)
    for model, message in zip(CHAIN, messages, strict=True):
        assert f"model={model}," in message


def test_successful_call_logs_nothing(make_client, caplog) -> None:
    client, _ = make_client({MAIN: response(VALID)})

    with caplog.at_level(logging.DEBUG):
        client.attempt("generate", LOG_MESSAGES, parse_route_answer)

    assert client_warnings(caplog) == []


def test_invalid_output_is_not_logged(make_client, caplog) -> None:
    # Not a provider failure: the answer goes back to the caller for the repair prompt (FR-25),
    # and its text may contain place or user text.
    client, _ = make_client({MAIN: response(f"Sorry, {USER_TEXT}")})

    with caplog.at_level(logging.DEBUG):
        assert client.attempt("generate", LOG_MESSAGES, parse_route_answer).status == (
            "invalid_output"
        )

    assert client_warnings(caplog) == []
    assert USER_TEXT not in caplog.text


# Celil's review of #69 (item 2): LiteLLM's own loggers write the request and the answer at DEBUG.

LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")
LITELLM_KEY = "gemini-key-4b1d9e"
LITELLM_ANSWER = json.dumps(
    {"days": [{"day_number": 1, "stops": [{"place_id": 5, "explanation": "Answer marker 7c2e."}]}]}
)


@pytest.fixture
def litellm_debug_logging() -> Any:
    """LiteLLM's loggers at DEBUG, as with LITELLM_LOG=DEBUG; their levels are restored after."""
    loggers = [logging.getLogger(name) for name in LITELLM_LOGGERS]
    levels = [lg.level for lg in loggers]
    for lg in loggers:
        lg.setLevel(logging.DEBUG)
    yield
    for lg, level in zip(loggers, levels, strict=True):
        lg.setLevel(level)


def test_litellm_logger_names_are_litellms_own() -> None:
    # A LiteLLM upgrade that renames its loggers must fail here, not leak prompts silently.
    from litellm import _logging

    names = {
        _logging.verbose_logger.name,
        _logging.verbose_router_logger.name,
        _logging.verbose_proxy_logger.name,
    }
    assert names == set(LITELLM_LOGGERS) == set(llm_client.LITELLM_LOGGERS)


@pytest.mark.parametrize(
    ("mock_response", "status"),
    [
        pytest.param(LITELLM_ANSWER, "ok", id="success"),
        pytest.param(
            litellm.RateLimitError(
                message=f"quota for request {USER_TEXT}", llm_provider="gemini", model="m"
            ),
            "no_provider",
            id="failure",
        ),
    ],
)
@pytest.mark.usefixtures("litellm_debug_logging")
def test_litellm_logs_no_prompt_answer_or_key(
    recorder, caplog, capfd, mock_response, status
) -> None:
    # NFR-15 (#28): the real litellm.completion with a mock answer (no network call) and every
    # logger at DEBUG; nothing in the logs, stdout or stderr repeats the prompt, answer or key.
    client = LLMClient(
        ("gemini/gemini-3.5-flash-lite",),
        recorder,
        api_keys={"gemini": LITELLM_KEY},
        completion=partial(litellm.completion, mock_response=mock_response),
        reasoning_effort="low",
    )

    with caplog.at_level(logging.DEBUG):
        result = client.attempt("generate", LOG_MESSAGES, parse_route_answer)

    assert result.status == status
    out, err = capfd.readouterr()
    for output in (caplog.text, out, err):
        for fragment in (USER_TEXT, "ayse@example.com", "Answer marker 7c2e", LITELLM_KEY):
            assert fragment not in output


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


def test_route_client_uses_the_route_chain_keys_and_reasoning(monkeypatch, recorder) -> None:
    # `_env_file=None` still reads the environment (Celil's review of #69, item 4).
    monkeypatch.delenv("LLM_ROUTE_MODELS", raising=False)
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
    assert [c["timeout"] for c in fake.calls] == [ROUTE_CALL_SECONDS] * 3  # CR-15 (#216)


def test_the_deadline_cuts_a_route_call_to_the_time_left(recorder, clock) -> None:
    fake = FakeCompletion({ROUTE_MODELS[0]: response(VALID)})
    client = LLMClient(
        ROUTE_MODELS, recorder, completion=fake, clock=clock, timeout=ROUTE_CALL_SECONDS
    )

    attempt(client, deadline=clock.now + 12)

    assert fake.calls[0]["timeout"] == 12


# Issue #27: LLM_ROUTE_MODELS


def route_settings(**env: str) -> Settings:
    return Settings(
        _env_file=None,
        gemini_api_key=SecretStr("g-secret"),
        groq_api_key=SecretStr("q-secret"),
        **env,
    )


def route_chain(settings: Settings, recorder: Recorder) -> list[str]:
    fake = FakeCompletion(dict.fromkeys(ROUTE_MODELS + CHAIN, rate_limit))
    attempt(route_client(settings, recorder, completion=fake))
    return fake.models


@pytest.mark.parametrize("value", [None, "", "   "], ids=["not-set", "empty", "spaces"])
def test_without_the_setting_the_route_chain_is_the_measured_one(
    monkeypatch, recorder, value
) -> None:
    # An empty value, as in a copied .env.example, counts as not set.
    monkeypatch.delenv("LLM_ROUTE_MODELS", raising=False)
    if value is not None:
        monkeypatch.setenv("LLM_ROUTE_MODELS", value)

    settings = route_settings()

    assert settings.llm_route_models is None
    assert route_chain(settings, recorder) == list(ROUTE_MODELS)


def test_a_copied_env_example_uses_the_measured_chain(monkeypatch, recorder) -> None:
    # .env.example has `LLM_ROUTE_MODELS=`; a copy of it must still start (#27).
    monkeypatch.delenv("LLM_ROUTE_MODELS", raising=False)
    env_example = Path(__file__).resolve().parents[3] / ".env.example"

    settings = Settings(_env_file=env_example)

    assert "LLM_ROUTE_MODELS=" in env_example.read_text(encoding="utf-8").splitlines()
    assert settings.llm_route_models is None
    assert route_chain(settings, recorder) == list(ROUTE_MODELS)


def test_a_custom_route_chain_is_used_in_its_order(monkeypatch, recorder) -> None:
    monkeypatch.setenv("LLM_ROUTE_MODELS", " groq/fallback , gemini/main,,gemini/second ")

    settings = route_settings()

    assert settings.llm_route_models == ("groq/fallback", "gemini/main", "gemini/second")
    assert route_chain(settings, recorder) == ["groq/fallback", "gemini/main", "gemini/second"]


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(",", id="comma"),
        pytest.param(" , ", id="comma-and-spaces"),
        pytest.param("gemnii/gemini-3.5-flash-lite", id="typo"),
        pytest.param("openai/gpt-5", id="other-provider"),
        pytest.param("gemini-3.5-flash-lite", id="no-provider"),
        pytest.param("gemini/", id="no-model"),
        pytest.param("gemini/main, groq", id="one-bad-entry"),
    ],
)
def test_an_invalid_route_chain_stops_the_app_at_startup(monkeypatch, value) -> None:
    monkeypatch.setenv("LLM_ROUTE_MODELS", value)

    with pytest.raises(ValidationError, match="LLM_ROUTE_MODELS"):
        Settings(_env_file=None)


def test_an_empty_route_chain_from_code_is_rejected() -> None:
    with pytest.raises(ValidationError, match="LLM_ROUTE_MODELS"):
        Settings(_env_file=None, llm_route_models=())


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("gemini/a,gemini/a,gemini/a,gemini/a", id="four-copies"),
        pytest.param("gemini/main, groq/fallback, gemini/main", id="repeated-model"),
        pytest.param("gemini/a,groq/b,gemini/c,groq/d", id="four-models"),
    ],
)
def test_a_route_chain_beyond_br12_stops_the_app_at_startup(monkeypatch, value) -> None:
    # Celil's review of #69, item 1 (PO decision 25 Nov): BR-12 allows the main model, the
    # fallback and one last resort, so at most three different models.
    monkeypatch.setenv("LLM_ROUTE_MODELS", value)

    with pytest.raises(ValidationError, match="LLM_ROUTE_MODELS"):
        Settings(_env_file=None)


def test_a_too_long_route_chain_from_code_is_rejected() -> None:
    with pytest.raises(ValidationError, match="LLM_ROUTE_MODELS"):
        Settings(_env_file=None, llm_route_models=("gemini/a", "groq/b", "gemini/c", "groq/d"))


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("gemini/ typo", id="space-after-provider"),
        pytest.param("gemini/flash lite", id="space-inside"),
        pytest.param("groq//", id="empty-segments"),
        pytest.param("groq/openai//gpt-oss-120b", id="empty-middle-segment"),
        pytest.param("groq/openai/", id="empty-last-segment"),
        pytest.param("gemini/a\nb", id="newline"),
        pytest.param("gemini/a\tb", id="tab"),
        pytest.param("gemini/a\x1b[31m", id="escape"),
        pytest.param("gemini/a" + chr(0xA0) + "b", id="no-break-space"),
    ],
)
def test_a_malformed_model_name_stops_the_app_at_startup(value) -> None:
    # Celil's review of #69, item 5: a newline would split the warning line of #28.
    with pytest.raises(ValidationError, match="LLM_ROUTE_MODELS"):
        Settings(_env_file=None, llm_route_models=value)


def test_nested_model_names_are_accepted(monkeypatch) -> None:
    # groq/openai/gpt-oss-120b has two slashes; the measured chain must stay a valid setting.
    monkeypatch.setenv("LLM_ROUTE_MODELS", ",".join(ROUTE_MODELS))

    assert Settings(_env_file=None).llm_route_models == ROUTE_MODELS


def test_accepted_providers_are_the_ones_with_an_api_key() -> None:
    # A provider accepted by LLM_ROUTE_MODELS must get its key in `_api_keys`, and vice versa.
    keys = llm_client._api_keys(route_settings())

    assert set(keys) == set(config._LLM_PROVIDERS)


def test_edit_chain_does_not_follow_the_route_setting(monkeypatch, recorder) -> None:
    # #27 covers route generation only; edits keep EDIT_MODELS unless LLM_EDIT_MODELS is set.
    monkeypatch.setenv("LLM_ROUTE_MODELS", "gemini/gemini-3.8-flash")
    monkeypatch.delenv("LLM_EDIT_MODELS", raising=False)
    fake = FakeCompletion(dict.fromkeys(EDIT_MODELS, rate_limit))

    edit_client(route_settings(), recorder, completion=fake).attempt(
        "edit_parse", MESSAGES, parse_route_answer
    )

    assert fake.models == list(EDIT_MODELS)


def test_edit_chain_uses_llm_edit_models_when_set(monkeypatch, recorder) -> None:
    monkeypatch.setenv("LLM_EDIT_MODELS", "gemini/gemini-3.8-flash,gemini/gemini-3.5-flash-lite")
    fake = FakeCompletion(
        {
            "gemini/gemini-3.8-flash": rate_limit,
            "gemini/gemini-3.5-flash-lite": response(VALID),
        }
    )

    result = edit_client(route_settings(), recorder, completion=fake).attempt(
        "edit_parse", MESSAGES, parse_route_answer
    )

    assert result.status == "ok"
    assert fake.models == ["gemini/gemini-3.8-flash", "gemini/gemini-3.5-flash-lite"]


def test_edit_models_match_the_free_tier_chain() -> None:
    # WBS-6.1 (#56), CR-16, BR-12: free-tier default matches ROUTE_MODELS (Flash Lite, Groq,
    # 3.8 Flash); staging and the demo put 3.8 Flash first via LLM_EDIT_MODELS.
    assert EDIT_MODELS == (
        "gemini/gemini-3.5-flash-lite",
        "groq/openai/gpt-oss-120b",
        "gemini/gemini-3.8-flash",
    )


def test_edit_client_uses_the_edit_chain_keys_and_reasoning(recorder, records) -> None:
    settings = Settings(
        _env_file=None, gemini_api_key=SecretStr("g-secret"), groq_api_key=SecretStr("q-secret")
    )
    lite, groq, flash = EDIT_MODELS
    fake = FakeCompletion({lite: rate_limit, groq: rate_limit, flash: rate_limit})

    client = edit_client(settings, recorder, completion=fake)
    result = client.attempt("edit_parse", MESSAGES, parse_route_answer)

    assert result.status == "no_provider"
    assert fake.models == list(EDIT_MODELS)
    assert [c["api_key"] for c in fake.calls] == ["g-secret", "q-secret", "g-secret"]
    assert {c["reasoning_effort"] for c in fake.calls} == {EDIT_REASONING_EFFORT}
    assert [c["timeout"] for c in fake.calls] == [EDIT_CALL_SECONDS] * 3  # CR-15 (#216)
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


# --- Q-88: the attempts of one text edit ---------------------------------------------------------


def test_the_client_counts_the_attempts_it_started(make_client) -> None:
    """A text edit's parser and regeneration share three attempts (Q-88, WBS-6.2)."""
    client, _ = make_client({MAIN: response("not json")})

    assert client.attempts_started == 0
    attempt(client)
    attempt(client)
    assert client.attempts_started == 2
