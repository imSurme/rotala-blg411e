"""LiteLLM client: one attempt over a chain of models, with one call record per request.

WBS-4.3 (issue #20). One *attempt* sends the messages to the main model and, after an error, a
timeout or a rate limit, to the next model in the chain (BR-12). An answer that cannot be parsed
ends the attempt: the caller decides whether to ask again with the error (FR-25, WBS-4.4).
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import litellm

from app.core.config import Settings

logger = logging.getLogger(__name__)

Purpose = Literal["generate", "repair", "edit_parse", "translate"]
Outcome = Literal["ok", "invalid_output", "timeout", "rate_limited", "error"]
Status = Literal["ok", "invalid_output", "no_provider"]

# The default of the LLM_ROUTE_MODELS setting (#27). Gemini as the main provider (EI-01), Groq as
# the fallback (EI-02), ordered by the PR #21 measurements on the free tier (7 Nov, 3-day request
# with 40 candidates): Flash Lite answered in 1.7-3.9 s (500 requests per day, shared with edit
# parsing), Groq in 2.3 s with low reasoning (8K tokens per minute, about 2-3 generations per
# minute). 3.8 Flash timed out twice after 60 s (20 requests per day) and is only the last resort;
# 3.6 Flash took 15.8 s once and gave a 503.
ROUTE_MODELS: tuple[str, ...] = (
    "gemini/gemini-3.5-flash-lite",
    "groq/openai/gpt-oss-120b",
    "gemini/gemini-3.8-flash",
)
# Choosing and ordering candidates needs little reasoning; "low" cut Groq's latency and tokens to
# about a third in the same measurements. LiteLLM maps it to Gemini 3's thinking level.
ROUTE_REASONING_EFFORT = "low"
# BR-12, CR-16: free-tier default matches ROUTE_MODELS (Flash Lite first for fast free-tier
# local runs, Groq fallback, 3.8 Flash last resort). Staging and the demo (paid Gemini tier,
# CR-13) set `LLM_EDIT_MODELS` with `gemini/gemini-3.8-flash` first (measured 109/114, 1.79 s
# median, 43 output tokens).
EDIT_MODELS: tuple[str, ...] = (
    "gemini/gemini-3.5-flash-lite",
    "groq/openai/gpt-oss-120b",
    "gemini/gemini-3.8-flash",
)
EDIT_REASONING_EFFORT = "low"
# BR-12, CR-15 (#216): a route call (generation and a text edit's regeneration) may take 15 s.
# Gemini 3.8 Flash, first on staging and the demo (CR-13), took 8.8-12.6 s for 7-day trips on
# #196 (18 Dec); with 15 s the calls still end 22 s after the request (REPAIR_SECONDS kept), so
# Flash Lite has at most 7 s left after a 3.8 Flash timeout (it needs 2-3.3 s for 7 days).
ROUTE_CALL_SECONDS = 15.0
# BR-12, CR-15: an edit parsing call keeps 10 s. The parser's calls share EDIT_PARSE_SECONDS
# (15 s, Q-63), so a longer call would leave no time for Groq after a hanging Flash Lite; both
# answer in 1-3 s. Also the client's default, the shorter of the two limits.
EDIT_CALL_SECONDS = 10.0
# CR-26: translating a route's explanations needs no reasoning about the trip, so the fast model is
# first everywhere, also where LLM_ROUTE_MODELS and LLM_EDIT_MODELS put 3.8 Flash first. The page
# shows the original texts until the answer is there.
TRANSLATION_MODELS: tuple[str, ...] = (
    "gemini/gemini-3.5-flash-lite",
    "groq/openai/gpt-oss-120b",
    "gemini/gemini-3.8-flash",
)
TRANSLATION_CALL_SECONDS = 10.0
TRANSLATION_SECONDS = 20.0  # all calls of one request together
TRANSLATION_REASONING_EFFORT = "low"
# LiteLLM's own loggers write the request (prompt included) and the answer at DEBUG and INFO.
LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")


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


# Receives the records of one attempt together, once per attempt (one transaction, FR-28).
CallRecorder = Callable[[Sequence[LLMCallRecord]], None]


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


def _log_failure(model: str, outcome: Outcome, error: Exception) -> None:
    """Log a failed provider call. Implements NFR-15 for issue #28.

    Only the model, the outcome and the exception's class name: the message of a provider error
    can repeat the prompt (user or place text), so neither it nor a traceback is logged.
    """
    logger.warning(
        "LLM call failed: model=%s, outcome=%s, error=%s", model, outcome, type(error).__name__
    )


def _quiet_litellm_logging() -> None:
    """Keep LiteLLM's own loggers at WARNING. Implements NFR-15 for issue #28.

    Whatever the root logger or LITELLM_LOG says, LiteLLM's debug and info lines would repeat the
    prompt (user and place text) and the answer.
    """
    for name in LITELLM_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def _answer_text(response: Any) -> str:
    # Raises (IndexError, TypeError, AttributeError) for a response without an answer, e.g.
    # `choices=[]`; that is a provider failure, not invalid output.
    return response.choices[0].message.content or ""


def _usage(response: Any) -> tuple[int | None, int | None]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None, None
    return getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None)


class LLMClient:
    """Sends chat messages through LiteLLM to a chain of models.

    Implements FR-26 (fallback after an error, a timeout or a rate limit) and FR-28 (one record per
    request; the records of an attempt go to `record` together, once per attempt). `completion`
    and `clock` are replaceable so that tests never call a real LLM.
    """

    def __init__(
        self,
        models: Sequence[str],
        record: CallRecorder,
        *,
        api_keys: Mapping[str, str] | None = None,
        completion: Callable[..., Any] = litellm.completion,
        clock: Callable[[], float] = time.monotonic,
        timeout: float = EDIT_CALL_SECONDS,
        reasoning_effort: str | None = None,
    ) -> None:
        if not models:
            raise ValueError("the client needs at least one model")
        _quiet_litellm_logging()
        self._models = tuple(models)
        self._record = record
        self._api_keys = dict(api_keys or {})
        self._completion = completion
        self._clock = clock
        self._timeout = timeout
        self._reasoning_effort = reasoning_effort
        # Attempts `attempt` started; a text edit's parser and its regeneration share BR-12's
        # three (Q-88).
        self.attempts_started = 0

    @property
    def clock(self) -> Callable[[], float]:
        """The monotonic clock used to enforce call deadlines."""
        return self._clock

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
        self.attempts_started += 1
        records: list[LLMCallRecord] = []
        try:
            return self._attempt(purpose, messages, parse, deadline, records)
        finally:
            if records:
                self._record(records)

    def _attempt[T](
        self,
        purpose: Purpose,
        messages: list[dict[str, str]],
        parse: Callable[[str], T],
        deadline: float | None,
        records: list[LLMCallRecord],
    ) -> AttemptResult[T]:
        for model in self._models:
            timeout = self._timeout
            if deadline is not None:
                timeout = min(timeout, deadline - self._clock())
                if timeout <= 0:
                    break

            started = self._clock()
            response = None
            try:
                response = self._completion(**self._request(model, messages, timeout))
                text = _answer_text(response)
            except Exception as error:  # any provider failure moves to the next model
                outcome = _outcome_of(error)
                records.append(self._call(purpose, model, started, outcome, _usage(response)))
                _log_failure(model, outcome, error)
                continue

            usage = _usage(response)
            try:
                value = parse(text)
            except ValueError as error:
                records.append(self._call(purpose, model, started, "invalid_output", usage))
                return AttemptResult("invalid_output", model=model, error=str(error), raw_text=text)
            records.append(self._call(purpose, model, started, "ok", usage))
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
        if self._reasoning_effort:
            request["reasoning_effort"] = self._reasoning_effort
        api_key = self._api_keys.get(_provider(model))
        if api_key:
            request["api_key"] = api_key
        return request

    def _call(
        self,
        purpose: Purpose,
        model: str,
        started: float,
        outcome: Outcome,
        usage: tuple[int | None, int | None],
    ) -> LLMCallRecord:
        latency_ms = max(0, round((self._clock() - started) * 1000))
        return LLMCallRecord(
            purpose, _provider(model), model, usage[0], usage[1], latency_ms, outcome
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
    """The client for route generation and repair, with the API keys from the settings.

    The chain is `LLM_ROUTE_MODELS` when it is set, else `ROUTE_MODELS` (FR-26, #27). Each call
    may take `ROUTE_CALL_SECONDS` (BR-12, CR-15).
    """
    return LLMClient(
        settings.llm_route_models or ROUTE_MODELS,
        record,
        api_keys=_api_keys(settings),
        completion=completion,
        timeout=ROUTE_CALL_SECONDS,
        reasoning_effort=ROUTE_REASONING_EFFORT,
    )


def edit_client(
    settings: Settings,
    record: CallRecorder,
    *,
    completion: Callable[..., Any] = litellm.completion,
) -> LLMClient:
    """The client for edit parsing and assistant chat (WBS-6.1, CR-16), with the API keys from the
    settings.

    Uses `LLM_EDIT_MODELS` when set, else `EDIT_MODELS`. Each call may take `EDIT_CALL_SECONDS`.
    """
    return LLMClient(
        settings.llm_edit_models or EDIT_MODELS,
        record,
        api_keys=_api_keys(settings),
        completion=completion,
        timeout=EDIT_CALL_SECONDS,
        reasoning_effort=EDIT_REASONING_EFFORT,
    )


def translation_client(
    settings: Settings,
    record: CallRecorder,
    *,
    completion: Callable[..., Any] = litellm.completion,
) -> LLMClient:
    """The client that translates explanations (CR-26), with the API keys from the settings.

    Each call may take `TRANSLATION_CALL_SECONDS`, all of them `TRANSLATION_SECONDS`.
    """
    return LLMClient(
        TRANSLATION_MODELS,
        record,
        api_keys=_api_keys(settings),
        completion=completion,
        timeout=TRANSLATION_CALL_SECONDS,
        reasoning_effort=TRANSLATION_REASONING_EFFORT,
    )
