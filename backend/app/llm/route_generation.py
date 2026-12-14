"""The LLM part of route generation: ask, check the answer, ask again (WBS-4.4, issue #108).

`generate_llm_route` sends the route prompt (`build_route_messages`) through the client's model
chain and accepts an answer only when it passes FR-25's checks (`check_route_answer`). An invalid
answer is sent back with its error, at most three attempts in all (BR-12). When no usable answer
comes, the result has no route and the caller builds one by Rotala's own ordering (FR-26).

Time (Q-77): the LLM calls and the repair of a generation end `GENERATION_SECONDS` (25 s,
BR-12) after the request started; one deadline bounds these attempts, the repair's LLM
corrections (FR-39, the `correct` callback of the repair) and the deterministic repair, which
then keeps the best route found so far. Generation passes these attempts a deadline
`REPAIR_SECONDS` earlier, so the repair always has time left. No call starts after the deadline,
and a call's timeout is cut to the time left; a call that still ends after it, because the
provider overran its timeout, keeps its answer. The rest of NFR-01's 30 s is for storing the
draft.

Opening hours, costs and travel times are not checked here: a visit on a closed day is a valid
answer that the route engine checks and repairs (FR-34, FR-39; decided on #86).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from typing import Literal

from app.llm.client import LLMClient
from app.llm.prompts import PromptCandidate, TripPreferences, build_route_messages
from app.llm.prompts import parse_route_answer as parse_route_format
from app.schemas.llm_route import LLMRoute

MAX_ATTEMPTS = 3  # BR-12, FR-25: the first answer and at most two retries with the error
# BR-12, UC-08: the LLM calls and the repair end 25 s after the request started; then Rotala's
# own ordering is used. One deadline for the attempts, the repair's corrections (FR-39) and the
# deterministic repair; the rest of NFR-01's 30 s is for storing the draft (Q-77).
GENERATION_SECONDS = 25.0
# Of those 25 s, the last REPAIR_SECONDS are kept for the repair: the LLM attempts end that much
# earlier, so Rotala's own route is still repaired when every model hangs until its timeout
# (Q-77, Celil's review of #156). The repair took 0.03 s in the median and 3.5 s at most in his
# 525 trips; only the chain's last model loses time (2 s instead of 5).
REPAIR_SECONDS = 3.0
# A retry carries only the last invalid answer and its error, both cut, so the prompt stays within
# Groq's free tier (8K tokens per minute; a generation takes about 2.9K).
MAX_ANSWER_CHARS = 2000
_MAX_FEEDBACK_CHARS = 1000

FallbackReason = Literal["invalid_output", "no_provider"]


@dataclass(frozen=True)
class LLMRouteResult:
    """The outcome of the LLM part of one generation.

    `route` is the accepted answer, or None when Rotala's own ordering is needed (FR-26):
    `fallback_reason` is `invalid_output` after three invalid answers and `no_provider` when
    every model failed or the deadline passed. `attempts` counts the attempts that were started;
    every call of each attempt is in the call log (FR-28).
    """

    route: LLMRoute | None
    attempts: int
    model: str | None = None
    fallback_reason: FallbackReason | None = None


def check_route_answer(text: str, *, candidate_ids: frozenset[int], day_count: int) -> LLMRoute:
    """Parse an answer and check it against the request. Implements FR-25 (BR-04).

    Accepted only when it has the route format (1 to 13 visits a day, each place at most once,
    explanations of at most 200 characters, in `LLMRoute`), exactly `day_count` days and only
    candidate places. Raises ValueError (pydantic.ValidationError included) naming the problem.
    """
    route = parse_route_format(text)
    if len(route.days) != day_count:
        raise ValueError(f"the route must have exactly {day_count} days; got {len(route.days)}")
    unknown = sorted({stop.place_id for day in route.days for stop in day.stops} - candidate_ids)
    if unknown:
        raise ValueError(f"place_id values not in the candidate list: {unknown}")
    return route


def generate_llm_route(
    trip: TripPreferences,
    candidates: Sequence[PromptCandidate],
    *,
    client: LLMClient,
    deadline: float,
    max_attempts: int = MAX_ATTEMPTS,
) -> LLMRouteResult:
    """Ask the LLM for a route of the candidates. Implements FR-24, FR-25, FR-26 and BR-12.

    At most `max_attempts` attempts (`MAX_ATTEMPTS`; a text edit's regeneration gets the ones
    its parser left, Q-88); after an invalid answer the next attempt sends the first messages
    again with only that answer (cut to `MAX_ANSWER_CHARS`) and its error (FR-25), not the
    earlier ones. An attempt in which every model failed ends the loop at once: the chain has
    just been tried, and trying it again would only spend quota and time. `deadline` is a value
    of the client's clock, `GENERATION_SECONDS` after the request started (BR-12, Q-77): no LLM
    call starts after it, in any attempt. It is required so that no caller can leave the calls
    unbounded. The caller ends it `REPAIR_SECONDS` before the repair's own deadline, so the
    repair still has time after the calls (Q-77).
    """
    if not 1 <= max_attempts <= MAX_ATTEMPTS:
        raise ValueError(f"max_attempts must be 1 to {MAX_ATTEMPTS} (BR-12), not {max_attempts}")
    if not candidates:
        raise ValueError("route generation needs at least one candidate")
    prompt = build_route_messages(trip, list(candidates))
    messages = prompt
    parse = partial(
        check_route_answer,
        candidate_ids=frozenset(c.place_id for c in candidates),
        day_count=trip.day_count,
    )
    for attempt in range(1, max_attempts + 1):
        result = client.attempt("generate", messages, parse, deadline=deadline)
        if result.status == "no_provider":
            return LLMRouteResult(None, attempt, fallback_reason="no_provider")
        if result.status == "ok" and result.value is not None:
            return LLMRouteResult(result.value, attempt, model=result.model)
        messages = [
            *prompt,
            {"role": "assistant", "content": (result.raw_text or "")[:MAX_ANSWER_CHARS]},
            {"role": "user", "content": _feedback(result.error or "")},
        ]
    return LLMRouteResult(None, max_attempts, fallback_reason="invalid_output")


def _feedback(error: str) -> str:
    return (
        f"Your answer was not valid: {error[:_MAX_FEEDBACK_CHARS]}\n"
        "Answer again with JSON only, in the format given, using only candidate ids."
    )
