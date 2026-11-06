"""LiteLLM client: one attempt over a chain of models, with one call record per request.

WBS-4.3 (issue #20). One *attempt* sends the messages to the main model and, after an error, a
timeout or a rate limit, to the next model in the chain (BR-12). An answer that cannot be parsed
ends the attempt: the caller decides whether to ask again with the error (FR-25, WBS-4.4).
"""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import litellm

from app.core.config import Settings

Purpose = Literal["generate", "repair", "edit_parse"]
Outcome = Literal["ok", "invalid_output", "timeout", "rate_limited", "error"]
Status = Literal["ok", "invalid_output", "no_provider"]

# Main model, second Gemini model, then Groq (CLAUDE.md model table; Gemini free tier).
ROUTE_MODELS: tuple[str, ...] = (
    "gemini/gemini-3.8-flash",
    "gemini/gemini-3.6-flash",
    "groq/openai/gpt-oss-120b",
)
# BR-12: provisional, to be confirmed after measuring real latencies.
CALL_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class LLMCallRecord:
    """One LLM request for the `llm_calls` table: numbers only, never prompt or answer text."""

    purpose: Purpose
    provider: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int
    outcome: Outcome


CallRecorder = Callable[[LLMCallRecord], None]


@dataclass(frozen=True)
class AttemptResult[T]:
    """The result of one attempt.

    `ok`: `value` is the parsed answer. `invalid_output`: `error` and `raw_text` are kept in memory
    for the retry with error feedback (never logged). `no_provider`: every model failed or the
    deadline passed.
    """

    status: Status
    value: T | None = None
    model: str | None = None
    error: str | None = None
    raw_text: str | None = None


def _provider(model: str) -> str:
    return model.split("/", 1)[0]


def _outcome_of(error: Exception) -> Outcome:
    # litellm.Timeout is a subclass of APIConnectionError, so it is checked first.
    if isinstance(error, litellm.Timeout):
        return "timeout"
    if isinstance(error, litellm.RateLimitError):
        return "rate_limited"
    return "error"


def _usage(response: Any) -> tuple[int | None, int | None]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None, None
    return getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None)


class LLMClient:
    """Sends chat messages through LiteLLM to a chain of models.

    Implements FR-26 (fallback after an error, a timeout or a rate limit) and FR-28 (one record per
    request). `completion` and `clock` are replaceable so that tests never call a real LLM.
    """

    def __init__(
        self,
        models: Sequence[str],
        record: CallRecorder,
        *,
        api_keys: Mapping[str, str] | None = None,
        completion: Callable[..., Any] = litellm.completion,
        clock: Callable[[], float] = time.monotonic,
        timeout: float = CALL_TIMEOUT_SECONDS,
    ) -> None:
        if not models:
            raise ValueError("the client needs at least one model")
        self._models = tuple(models)
        self._record = record
        self._api_keys = dict(api_keys or {})
        self._completion = completion
        self._clock = clock
        self._timeout = timeout

    def attempt[T](
        self,
        purpose: Purpose,
        messages: list[dict[str, str]],
        parse: Callable[[str], T],
        *,
        deadline: float | None = None,
    ) -> AttemptResult[T]:
        """Ask the models in order until one answers; parse that answer with `parse`.

        `parse` raises ValueError (pydantic.ValidationError included) for an invalid answer.
        `deadline` is a `clock()` value: no call starts after it, and a call's timeout is cut to
        the time left (BR-12: Rotala's own ordering after 25 s).
        """
        for model in self._models:
            timeout = self._timeout
            if deadline is not None:
                timeout = min(timeout, deadline - self._clock())
                if timeout <= 0:
                    break

            started = self._clock()
            try:
                response = self._completion(**self._request(model, messages, timeout))
            except Exception as error:  # any provider failure moves to the next model
                self._log(purpose, model, started, _outcome_of(error), (None, None))
                continue

            usage = _usage(response)
            text = response.choices[0].message.content or ""
            try:
                value = parse(text)
            except ValueError as error:
                self._log(purpose, model, started, "invalid_output", usage)
                return AttemptResult("invalid_output", model=model, error=str(error), raw_text=text)
            self._log(purpose, model, started, "ok", usage)
            return AttemptResult("ok", value=value, model=model)

        return AttemptResult("no_provider")

    def _request(
        self, model: str, messages: list[dict[str, str]], timeout: float
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "timeout": timeout,
            "num_retries": 0,  # BR-12 counts every call; retries are the caller's decision
            "response_format": {"type": "json_object"},
        }
        api_key = self._api_keys.get(_provider(model))
        if api_key:
            request["api_key"] = api_key
        return request

    def _log(
        self,
        purpose: Purpose,
        model: str,
        started: float,
        outcome: Outcome,
        usage: tuple[int | None, int | None],
    ) -> None:
        latency_ms = max(0, round((self._clock() - started) * 1000))
        self._record(
            LLMCallRecord(purpose, _provider(model), model, usage[0], usage[1], latency_ms, outcome)
        )


def _api_keys(settings: Settings) -> dict[str, str]:
    keys = {"gemini": settings.gemini_api_key, "groq": settings.groq_api_key}
    return {provider: key.get_secret_value() for provider, key in keys.items() if key}


def route_client(
    settings: Settings,
    record: CallRecorder,
    *,
    completion: Callable[..., Any] = litellm.completion,
) -> LLMClient:
    """The client for route generation and repair, with the API keys from the settings."""
    return LLMClient(ROUTE_MODELS, record, api_keys=_api_keys(settings), completion=completion)
