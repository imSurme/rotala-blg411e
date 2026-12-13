"""One real route-generation call per model, to check the model IDs and measure latencies.

WBS-4.3, PR #21 review: confirms that every model in `ROUTE_MODELS` exists for our keys, accepts
`response_format={"type": "json_object"}` and answers in time for BR-12's provisional 10 s.
This is not a test (tests never call a real LLM) and it is not run in CI; a team member runs it
by hand with the keys from `.env`:

    uv run python backend/scripts/llm_smoke_check.py
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.5-flash-lite
    uv run python backend/scripts/llm_smoke_check.py --reasoning-effort low

Required places (Q-83, #144): `--required N` sends N fixed candidates as `required_ids`, as a
text edit's regeneration does, and reports how many of them each valid answer included:

    uv run python backend/scripts/llm_smoke_check.py --required 4 --runs 3 --pause 10

`--reasoning-effort` overrides the client's `ROUTE_REASONING_EFFORT` ("low"); LiteLLM maps it to
the thinking level on Gemini 3 and to the reasoning effort on Groq's gpt-oss.

To tell a slow model from a slow request:

    # a one-line JSON request instead of the route prompt (still one request of the quota)
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.8-flash --tiny
    # the same without `response_format={"type": "json_object"}`
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.8-flash --tiny \\
        --no-json-mode
    # write the route prompt to a file (made-up trip, no user data) and stop; no request is made
    uv run python backend/scripts/llm_smoke_check.py --dump-prompt route_prompt.txt

Each model costs one request of its free-tier quota (the Flash models allow 20 per day).
The output contains only numbers, outcomes and error class names: never an API key, the prompt
or the answer text, so it can be pasted into the PR. Nothing is written to the database.

Edit parsing (WBS-6.1, #57): `--edit` sends the sentences of `REAL_MODEL_CASES`
(`tests/unit/backend/edit_cases.py`, so it needs the repository checkout, not the Docker image)
through `parse_edit` to each model of `EDIT_MODELS`, case by case, and prints per sentence whether
the result matches the expected one, with result codes, latency and tokens:

    uv run python backend/scripts/llm_smoke_check.py --edit --list-cases
    uv run python backend/scripts/llm_smoke_check.py --edit --pause 5
    uv run python backend/scripts/llm_smoke_check.py --edit --cases korugan budget --save-fixtures

Each sentence costs one to three requests per model (BR-12 retries). The models take turns, so
with `--pause 5` Groq gets a request about every 10 s, within its 8K tokens per minute.
`--save-fixtures` writes the real answers to `tests/unit/backend/fixtures/edit_answers/` (one
file per model, merged by case), which `test_llm_edit_recorded.py` replays without a real call;
read them before committing. Calls that failed (timeout, rate limit) are not saved.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

# Use LiteLLM's bundled model cost map instead of downloading it (same as the Docker image).
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import litellm
from pydantic import ValidationError

from app.core.config import Settings
from app.llm.client import (
    EDIT_MODELS,
    EDIT_REASONING_EFFORT,
    ROUTE_MODELS,
    ROUTE_REASONING_EFFORT,
    LLMCallRecord,
    LLMClient,
    _api_keys,
)
from app.llm.edit_parser import EditRequest, parse_edit
from app.llm.edit_prompts import build_edit_messages
from app.llm.prompts import (
    DAILY_LOAD_MINUTES,
    PromptCandidate,
    TripPreferences,
    build_route_messages,
    parse_route_answer,
)
from app.schemas.candidate import WEEKDAY_NAMES
from app.schemas.llm_route import LLMRoute

REPO_ROOT = Path(__file__).resolve().parents[2]

TINY_MESSAGES = [
    {"role": "system", "content": "Answer with JSON only."},
    {"role": "user", "content": 'Return {"ok": true}.'},
]

# A 3-day request with 40 candidates, close to what WBS-4.2 will send. Real place names, made-up
# IDs; no descriptions, as most candidates will have none or a short one.
TRIP = TripPreferences(
    start_date=date(2026, 12, 26),  # Saturday, Sunday, Monday
    day_count=3,
    interests=["museum", "palace", "historic"],
    pace="normal",
    budget_level="mid_range",
)
_PLACES: list[tuple[str, str | None, str, list[str], str, int]] = [
    ("Ayasofya", "Hagia Sophia", "place_of_worship", ["historic"], "Fatih", 60),
    ("Topkapı Sarayı", "Topkapı Palace", "palace", ["museum"], "Fatih", 150),
    ("Sultanahmet Camii", "Blue Mosque", "place_of_worship", ["historic"], "Fatih", 45),
    ("Yerebatan Sarnıcı", "Basilica Cistern", "historic", ["attraction"], "Fatih", 45),
    ("İstanbul Arkeoloji Müzeleri", "Istanbul Archaeology Museums", "museum", [], "Fatih", 120),
    ("Türk ve İslam Eserleri Müzesi", "Turkish and Islamic Arts Museum", "museum", [], "Fatih", 75),
    ("Kapalıçarşı", "Grand Bazaar", "market", ["historic"], "Fatih", 90),
    ("Mısır Çarşısı", "Spice Bazaar", "market", [], "Fatih", 45),
    ("Süleymaniye Camii", "Süleymaniye Mosque", "place_of_worship", ["historic"], "Fatih", 45),
    ("Gülhane Parkı", "Gülhane Park", "park", [], "Fatih", 45),
    ("Kariye Camii", "Chora Church", "place_of_worship", ["museum"], "Fatih", 60),
    ("Fethiye Camii", "Pammakaristos Church", "place_of_worship", ["historic"], "Fatih", 40),
    ("Rüstem Paşa Camii", "Rüstem Pasha Mosque", "place_of_worship", [], "Fatih", 30),
    ("Büyük Saray Mozaikleri Müzesi", "Great Palace Mosaic Museum", "museum", [], "Fatih", 45),
    ("Dolmabahçe Sarayı", "Dolmabahçe Palace", "palace", ["museum"], "Beşiktaş", 120),
    ("Yıldız Parkı", "Yıldız Park", "park", [], "Beşiktaş", 60),
    ("Çırağan Sarayı", "Çırağan Palace", "palace", [], "Beşiktaş", 30),
    ("Deniz Müzesi", "Naval Museum", "museum", [], "Beşiktaş", 75),
    ("Ortaköy Camii", "Ortaköy Mosque", "place_of_worship", ["viewpoint"], "Beşiktaş", 30),
    ("Galata Kulesi", "Galata Tower", "viewpoint", ["historic"], "Beyoğlu", 60),
    ("Pera Müzesi", "Pera Museum", "museum", [], "Beyoğlu", 90),
    ("İstanbul Modern", "Istanbul Modern", "museum", [], "Beyoğlu", 90),
    ("Masumiyet Müzesi", "Museum of Innocence", "museum", [], "Beyoğlu", 60),
    ("Rahmi M. Koç Müzesi", "Rahmi M. Koç Museum", "museum", [], "Beyoğlu", 120),
    ("İstiklal Caddesi", "İstiklal Avenue", "attraction", [], "Beyoğlu", 60),
    ("Galata Mevlevihanesi", "Galata Mevlevi Lodge", "museum", ["historic"], "Beyoğlu", 45),
    ("Aynalıkavak Kasrı", "Aynalıkavak Pavilion", "palace", ["museum"], "Beyoğlu", 45),
    ("Beylerbeyi Sarayı", "Beylerbeyi Palace", "palace", ["museum"], "Üsküdar", 75),
    ("Kız Kulesi", "Maiden's Tower", "historic", ["viewpoint"], "Üsküdar", 60),
    ("Çamlıca Tepesi", "Çamlıca Hill", "viewpoint", ["park"], "Üsküdar", 45),
    ("Mihrimah Sultan Camii", "Mihrimah Sultan Mosque", "place_of_worship", [], "Üsküdar", 30),
    ("Küçüksu Kasrı", "Küçüksu Pavilion", "palace", ["museum"], "Beykoz", 45),
    ("Rumeli Hisarı", "Rumeli Fortress", "historic", ["museum"], "Sarıyer", 75),
    ("Sakıp Sabancı Müzesi", "Sakıp Sabancı Museum", "museum", [], "Sarıyer", 90),
    ("Emirgan Korusu", "Emirgan Park", "park", [], "Sarıyer", 60),
    ("Moda Sahili", "Moda Coast", "park", ["viewpoint"], "Kadıköy", 45),
    ("Haydarpaşa Garı", "Haydarpaşa Station", "historic", [], "Kadıköy", 20),
    ("Miniatürk", None, "attraction", ["museum"], "Beyoğlu", 90),
    ("Panorama 1453 Tarih Müzesi", "Panorama 1453 History Museum", "museum", [], "Zeytinburnu", 60),
    ("Eyüp Sultan Camii", "Eyüp Sultan Mosque", "place_of_worship", ["historic"], "Eyüpsultan", 45),
]
# Issue #26: closed weekdays as candidate selection sends them for places with real hours. Made up
# for this check (roughly the usual closing days, not verified); most fall on the trip's days.
_CLOSED_WEEKDAYS: dict[str, list[str]] = {
    "Topkapı Sarayı": ["Tuesday"],
    "Kapalıçarşı": ["Sunday"],
    "Dolmabahçe Sarayı": ["Monday"],
    "Beylerbeyi Sarayı": ["Monday"],
    "Pera Müzesi": ["Monday"],
    "İstanbul Modern": ["Monday"],
    "Masumiyet Müzesi": ["Monday"],
    "Rahmi M. Koç Müzesi": ["Monday"],
    "Sakıp Sabancı Müzesi": ["Monday"],
    "Deniz Müzesi": ["Sunday", "Monday"],
}
if not set(_CLOSED_WEEKDAYS) <= {place[0] for place in _PLACES}:
    raise SystemExit("_CLOSED_WEEKDAYS names a place that is not in _PLACES")
CANDIDATES = [
    PromptCandidate(
        place_id=100 + n,
        name=name,
        name_en=name_en,
        main_category=main,
        extra_categories=extra,
        district=district,
        visit_minutes=minutes,
        closed_weekdays=_CLOSED_WEEKDAYS.get(name, []),
    )
    for n, (name, name_en, main, extra, district, minutes) in enumerate(_PLACES, start=1)
]
# Q-83 (#144): `--required N` sends the first N of these as required_ids, as a text edit's
# regeneration does. Places outside the trip's interests and in other districts come first, the
# ones a model would leave out most likely; all are open on the trip's days.
_REQUIRED_ORDER = [
    "Emirgan Korusu",
    "Moda Sahili",
    "Mısır Çarşısı",
    "Çamlıca Tepesi",
    "İstiklal Caddesi",
    "Gülhane Parkı",
    "Yıldız Parkı",
    "Ortaköy Camii",
    "Rüstem Paşa Camii",
    "Mihrimah Sultan Camii",
    "Rumeli Hisarı",
    "Panorama 1453 Tarih Müzesi",
]
_ID_BY_NAME = {c.name: c.place_id for c in CANDIDATES}
if not set(_REQUIRED_ORDER) <= set(_ID_BY_NAME) or any(
    _CLOSED_WEEKDAYS.get(name) for name in _REQUIRED_ORDER
):
    raise SystemExit("_REQUIRED_ORDER names a place that is not a candidate or has closed days")


def required_trip(count: int) -> TripPreferences:
    """`TRIP` with the first `count` places of `_REQUIRED_ORDER` as required_ids (Q-83)."""
    ids = frozenset(_ID_BY_NAME[name] for name in _REQUIRED_ORDER[:count])
    return TripPreferences(**{**TRIP.model_dump(), "required_ids": ids})


class Probe:
    """Wraps `litellm.completion` and `parse_route_answer` to keep facts, never text."""

    def __init__(self, json_mode: bool = True) -> None:
        self.json_mode = json_mode
        self.error_class: str | None = None
        self.status_code: int | None = None
        self.validation: list[str] = []
        self.records: list[LLMCallRecord] = []

    def completion(self, **kwargs: Any) -> Any:
        if not self.json_mode:
            kwargs.pop("response_format", None)
        try:
            return litellm.completion(**kwargs)
        except Exception as error:
            self.error_class = type(error).__name__
            code = getattr(error, "status_code", None)
            self.status_code = code if isinstance(code, int) else None
            raise

    def parse(self, text: str) -> LLMRoute:
        try:
            return parse_route_answer(text)
        except ValidationError as error:
            # Locations and error types only: the messages can quote the answer.
            self.validation = [
                f"{'.'.join(map(str, e['loc'])) or '<root>'}:{e['type']}" for e in error.errors()
            ]
            raise

    def parse_tiny(self, text: str) -> dict[str, Any]:
        try:
            value = json.loads(text.strip().removeprefix("```json").strip("`").strip())
        except json.JSONDecodeError:
            self.validation = ["<root>:json_invalid"]
            raise
        if not isinstance(value, dict):
            self.validation = ["<root>:not_an_object"]
            raise ValueError("not a JSON object")
        return value

    def record(self, batch: Any) -> None:
        self.records.extend(batch)


def _matches_interests(candidate: PromptCandidate) -> bool:
    return bool({candidate.main_category, *candidate.extra_categories} & set(TRIP.interests))


def _weekday(day_number: int) -> str:
    return WEEKDAY_NAMES[(TRIP.start_date + timedelta(days=day_number - 1)).weekday()]


def _closed_on_a_trip_day(candidate: PromptCandidate) -> bool:
    trip_weekdays = {_weekday(n) for n in range(1, TRIP.day_count + 1)}
    return bool(set(candidate.closed_weekdays) & trip_weekdays)


def check_route(route: LLMRoute, required: frozenset[int] = frozenset()) -> str:
    """Format and quality figures computed from our candidate data, never from the answer text.

    districts/day: distinct districts per day (lower = better grouped). interest_match: share of
    the chosen places whose main or extra category is one of the trip's interests. visit_min/day:
    visit minutes per day, to compare with the pace's daily load (travel time not included).
    closed_day_visits: visits planned on one of the place's closed_weekdays (issue #26; should
    be 0, the route engine removes them anyway). required_in: required places in the route, with
    `--required` only (Q-83; should be all of them).
    """
    by_id = {c.place_id: c for c in CANDIDATES}
    ids = [stop.place_id for day in route.days for stop in day.stops]
    unknown = sum(1 for i in ids if i not in by_id)
    repeated = sum(n - 1 for n in Counter(ids).values() if n > 1)
    per_day = "/".join(str(len(day.stops)) for day in route.days)
    longest = max(len(stop.explanation) for day in route.days for stop in day.stops)
    chosen = [[by_id[s.place_id] for s in day.stops if s.place_id in by_id] for day in route.days]
    districts = "/".join(str(len({c.district for c in day})) for day in chosen)
    places = [c for day in chosen for c in day]
    match = round(100 * sum(map(_matches_interests, places)) / len(places)) if places else 0
    minutes = "/".join(str(sum(c.visit_minutes for c in day)) for day in chosen)
    closed = sum(
        _weekday(day.day_number) in by_id[stop.place_id].closed_weekdays
        for day in route.days
        for stop in day.stops
        if stop.place_id in by_id
    )
    figures = (
        f"days={len(route.days)} visits/day={per_day} unknown_ids={unknown} "
        f"repeated={repeated} longest_explanation={longest} districts/day={districts} "
        f"interest_match={match}% visit_min/day={minutes} closed_day_visits={closed}"
    )
    if required:
        figures += f" required_in={len(required & set(ids))}/{len(required)}"
    return figures


# --- Edit parsing (--edit) ----------------------------------------------------------------------


class EditProbe:
    """Wraps `litellm.completion` to keep each raw answer for the fixtures (`None` = failed)."""

    def __init__(self) -> None:
        self.answers: list[str | None] = []
        self.errors: list[str] = []

    def completion(self, **kwargs: Any) -> Any:
        try:
            response = litellm.completion(**kwargs)
            self.answers.append(response.choices[0].message.content or "")
        except Exception as error:
            self.answers.append(None)
            code = getattr(error, "status_code", None)
            self.errors.append(type(error).__name__ + (f" (HTTP {code})" if code else ""))
            raise
        return response


def _load_edit_cases() -> Any:
    sys.path.insert(0, str(REPO_ROOT))
    from tests.unit.backend import edit_cases  # only in a repository checkout

    return edit_cases


def _expected(cases_module: Any, case: Any) -> str:
    code = cases_module.result_code(case.expected)
    if not code.startswith("clarification"):
        return code
    options = {True: ", options", False: ", no options", None: ""}[case.options]
    return f"clarification (any, English{options})"


def _short(model: str) -> str:
    return model.rsplit("/", 1)[-1]


def _median(values: list[int | None]) -> str:
    known = [v for v in values if v is not None]
    return str(round(median(known))) if known else "-"


def run_edit(args: argparse.Namespace) -> int:
    """Send the edit-parser sentences to the real models (WBS-6.1, FR-45, FR-46, FR-49)."""
    cases_module = _load_edit_cases()
    cases = [
        case
        for case in cases_module.REAL_MODEL_CASES
        if not args.cases or any(part in case.id for part in args.cases)
    ]
    if args.list_cases:
        for case in cases:
            print(f"{case.id}  expects {_expected(cases_module, case)}")
        return 0
    if not cases:
        print("no case matches --cases", file=sys.stderr)
        return 2

    models = args.models or list(EDIT_MODELS)
    keys = _api_keys(Settings())
    missing = {model.split("/", 1)[0] for model in models} - set(keys)
    if missing:
        print(f"set {', '.join(sorted(missing)).upper()}_API_KEY in .env first", file=sys.stderr)
        return 2
    effort = args.reasoning_effort or EDIT_REASONING_EFFORT
    system = build_edit_messages(EditRequest(text="-"), cases_module.ROUTE)[0]["content"]
    prompt = cases_module.prompt_hash()  # the hash the replay test compares (#57 review)
    print(
        f"edit parsing: {len(cases)} sentences x {len(models)} models, system prompt "
        f"{len(system)} characters (sha256 {prompt}), reasoning_effort={effort}"
    )
    print()

    today = date.today().isoformat()
    results: dict[tuple[str, str], tuple[bool, str, int, int]] = {}
    calls: dict[str, list[LLMCallRecord]] = {model: [] for model in models}
    recordings: dict[str, list[Any]] = {model: [] for model in models}
    first = True
    for case in cases:
        for model in models:
            if not first:
                time.sleep(args.pause)
            first = False
            probe = EditProbe()
            records: list[LLMCallRecord] = []
            client = LLMClient(
                (model,),
                records.extend,
                api_keys=keys,
                completion=probe.completion,
                timeout=args.timeout,
                reasoning_effort=effort,
            )
            result = parse_edit(
                EditRequest(text=case.text, clarification=case.clarification),
                case.route,
                client=client,
                find_places=cases_module.FakeSearch(),
            )
            ok = cases_module.case_matches(case, result)
            code = cases_module.result_code(result)
            latency = sum(r.latency_ms for r in records)
            calls[model].extend(records)
            results[(case.id, model)] = (ok, code, len(records), latency)
            outcomes = ",".join(r.outcome for r in records)
            fields = [] if ok else cases_module.case_differences(case, result)
            detail = f" differs in {','.join(fields)}" if fields else ""
            errors = f" {'; '.join(probe.errors)}" if probe.errors else ""
            print(
                f"{'OK  ' if ok else 'MISS'} {_short(model)} {case.id}: {code} [{outcomes}] "
                f"{latency} ms, completion tokens "
                f"{'/'.join(str(r.completion_tokens) for r in records)}{detail}{errors}"
            )
            if None not in probe.answers:
                recordings[model].append(
                    cases_module.Recording(
                        case.id, case.text, probe.answers, ok, recorded=today, prompt=prompt
                    )
                )

    print()
    print(
        "| Model | Matched | Valid at first answer | Invalid answers | Failed calls "
        "| Latency per call, median / max (ms) | Tokens per call, median prompt / completion |"
    )
    print("|---|---|---|---|---|---|---|")
    for model in models:
        mine = [results[(case.id, model)] for case in cases]
        records = calls[model]
        latencies = [r.latency_ms for r in records] or [0]
        print(
            f"| {model} | {sum(r[0] for r in mine)}/{len(cases)} "
            f"| {sum(r[2] == 1 for r in mine)}/{len(cases)} "
            f"| {sum(r.outcome == 'invalid_output' for r in records)} "
            f"| {sum(r.outcome not in ('ok', 'invalid_output') for r in records)} "
            f"| {round(median(latencies))} / {max(latencies)} "
            f"| {_median([r.prompt_tokens for r in records])} / "
            f"{_median([r.completion_tokens for r in records])} |"
        )

    print()
    print("| Sentence (case) | Expected | " + " | ".join(map(_short, models)) + " |")
    print("|---|---|" + "---|" * len(models))
    for case in cases:
        cells = []
        for model in models:
            ok, code, attempts, latency = results[(case.id, model)]
            retries = f", {attempts} calls" if attempts != 1 else ""
            cells.append(f"{'ok' if ok else 'MISS ' + code} ({latency} ms{retries})")
        expected = _expected(cases_module, case)
        print(f"| {case.id} | {expected} | " + " | ".join(cells) + " |")

    if args.save_fixtures:
        for model in models:
            path = cases_module.fixture_path(model)
            cases_module.save_recordings(path, model, recordings[model])
            skipped = len(cases) - len(recordings[model])
            note = f", {skipped} with a failed call not saved" if skipped else ""
            saved = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
            print(f"saved {len(recordings[model])} recordings to {saved}{note}")

    return 0 if all(ok for ok, *_ in results.values()) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--models", nargs="+", help="default: ROUTE_MODELS, or EDIT_MODELS with --edit"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="seconds per call; higher than BR-12's 10 s so the real latency is measured",
    )
    parser.add_argument("--pause", type=float, default=5.0, help="seconds between calls")
    parser.add_argument(
        "--runs", type=int, default=1, help="calls per model (each one costs a request)"
    )
    parser.add_argument(
        "--reasoning-effort",
        choices=["minimal", "low", "medium", "high"],
        help="passed to LiteLLM as reasoning_effort (default: the client's, "
        f"{ROUTE_REASONING_EFFORT} for routes and {EDIT_REASONING_EFFORT} for edits)",
    )
    parser.add_argument(
        "--tiny", action="store_true", help="send a one-line JSON request instead of the route"
    )
    parser.add_argument(
        "--no-json-mode", action="store_true", help="do not send response_format=json_object"
    )
    parser.add_argument(
        "--dump-prompt",
        type=Path,
        metavar="FILE",
        help="write the route prompt to FILE and stop (for pasting into AI Studio)",
    )
    parser.add_argument(
        "--required",
        type=int,
        default=0,
        metavar="N",
        help=f"route only: send N (0 to {len(_REQUIRED_ORDER)}) candidates as required_ids (Q-83)",
    )
    parser.add_argument(
        "--edit", action="store_true", help="send the edit-parser sentences instead of a route"
    )
    parser.add_argument(
        "--cases", nargs="+", metavar="PART", help="with --edit: only cases whose ID contains PART"
    )
    parser.add_argument(
        "--list-cases", action="store_true", help="with --edit: list the cases and stop (no call)"
    )
    parser.add_argument(
        "--save-fixtures",
        action="store_true",
        help="with --edit: save the real answers for test_llm_edit_recorded.py",
    )
    args = parser.parse_args()
    if not 0 <= args.required <= len(_REQUIRED_ORDER) or (
        args.required and (args.edit or args.tiny)
    ):
        parser.error(f"--required takes 0 to {len(_REQUIRED_ORDER)}, for the route prompt only")
    if args.edit:
        return run_edit(args)
    trip = required_trip(args.required)
    args.models = args.models or list(ROUTE_MODELS)
    args.reasoning_effort = args.reasoning_effort or ROUTE_REASONING_EFFORT

    if args.dump_prompt:
        system, user = build_route_messages(trip, CANDIDATES)
        args.dump_prompt.write_text(
            f"=== System instructions ===\n{system['content']}\n\n"
            f"=== Prompt (user message) ===\n{user['content']}\n",
            encoding="utf-8",
        )
        print(f"wrote {args.dump_prompt}; no request was made")
        return 0

    keys = _api_keys(Settings())
    for provider in ("gemini", "groq"):
        print(f"{provider} key: {'set' if provider in keys else 'MISSING'}")
    missing = {model.split("/", 1)[0] for model in args.models} - set(keys)
    if missing:
        print(f"set {', '.join(sorted(missing)).upper()}_API_KEY in .env first", file=sys.stderr)
        return 2
    if args.tiny:
        messages = TINY_MESSAGES
        request = "tiny JSON request"
    else:
        messages = build_route_messages(trip, CANDIDATES)
        request = f"{TRIP.day_count} days, {len(CANDIDATES)} candidates"
        if trip.required_ids:
            request += f", {len(trip.required_ids)} required"
    print(
        f"request: {request}, {sum(len(m['content']) for m in messages)} prompt characters, "
        f"reasoning_effort={args.reasoning_effort}, "
        f"json_mode={'off' if args.no_json_mode else 'on'}"
    )
    if not args.tiny:
        matching = sum(map(_matches_interests, CANDIDATES))
        print(
            f"baseline: {matching}/{len(CANDIDATES)} candidates match the interests "
            f"({round(100 * matching / len(CANDIDATES))}%), "
            f"daily load for {TRIP.pace} pace {DAILY_LOAD_MINUTES[TRIP.pace]} min incl. travel, "
            f"{sum(map(_closed_on_a_trip_day, CANDIDATES))} candidates closed on a trip day"
        )
    print()

    rows = []
    required_in: dict[str, list[int]] = {model: [] for model in args.models}
    calls = [model for model in args.models for _ in range(args.runs)]
    for index, model in enumerate(calls):
        if index:
            time.sleep(args.pause)
        probe = Probe(json_mode=not args.no_json_mode)
        client = LLMClient(
            (model,),
            probe.record,
            api_keys=keys,
            completion=probe.completion,
            timeout=args.timeout,
            reasoning_effort=args.reasoning_effort,
        )
        parse = probe.parse_tiny if args.tiny else probe.parse
        result = client.attempt("generate", messages, parse)
        [call] = probe.records or [None]
        details = ""
        if result.status == "ok" and isinstance(result.value, LLMRoute):
            details = check_route(result.value, trip.required_ids)
            included = len(
                trip.required_ids & {s.place_id for d in result.value.days for s in d.stops}
            )
            required_in[model].append(included)
        elif result.status == "ok":
            details = "valid JSON object"
        elif result.status == "invalid_output":
            details = "validation: " + ", ".join(probe.validation[:5])
        elif probe.error_class:
            status = f" (HTTP {probe.status_code})" if probe.status_code else ""
            details = f"{probe.error_class}{status}"
        rows.append(
            (
                model,
                call.outcome if call else "no call",
                call.latency_ms if call else None,
                call.prompt_tokens if call else None,
                call.completion_tokens if call else None,
                details,
            )
        )
        print(f"{model}: {rows[-1][1]}, {rows[-1][2]} ms  {details}")

    print("\n| Model | Outcome | Latency (ms) | Prompt tokens | Completion tokens | Check |")
    print("|---|---|---|---|---|---|")
    for row in rows:
        print("| " + " | ".join("-" if v is None else str(v) for v in row) + " |")
    if trip.required_ids:
        # Q-83: share of the required places the valid answers included (should be 100%).
        print(
            f"\n| Model | Valid answers "
            f"| Required places included ({len(trip.required_ids)} each) |"
        )
        print("|---|---|---|")
        for model, counts in required_in.items():
            asked = len(counts) * len(trip.required_ids)
            share = f"{sum(counts)}/{asked} ({round(100 * sum(counts) / asked)}%)" if asked else "-"
            every = sum(n == len(trip.required_ids) for n in counts)
            print(f"| {model} | {len(counts)} | {share}, all of them in {every}/{len(counts)} |")
    return 0 if all(row[1] == "ok" for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
