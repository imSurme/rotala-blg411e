"""One real route-generation call per model, to check the model IDs and measure latencies.

WBS-4.3, PR #21 review: confirms that every model in `ROUTE_MODELS` exists for our keys, accepts
`response_format={"type": "json_object"}` and answers in time for BR-12's provisional 10 s.
This is not a test (tests never call a real LLM) and it is not run in CI; a team member runs it
by hand with the keys from `.env`:

    uv run python backend/scripts/llm_smoke_check.py
    uv run python backend/scripts/llm_smoke_check.py --models gemini/gemini-3.5-flash-lite
    uv run python backend/scripts/llm_smoke_check.py --reasoning-effort low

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
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

# Use LiteLLM's bundled model cost map instead of downloading it (same as the Docker image).
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import litellm
from pydantic import ValidationError

from app.core.config import Settings
from app.llm.client import (
    ROUTE_MODELS,
    ROUTE_REASONING_EFFORT,
    LLMCallRecord,
    LLMClient,
    _api_keys,
)
from app.llm.prompts import (
    DAILY_LOAD_MINUTES,
    PromptCandidate,
    TripPreferences,
    build_route_messages,
    parse_route_answer,
)
from app.schemas.llm_route import LLMRoute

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
CANDIDATES = [
    PromptCandidate(
        place_id=100 + n,
        name=name,
        name_en=name_en,
        main_category=main,
        extra_categories=extra,
        district=district,
        visit_minutes=minutes,
    )
    for n, (name, name_en, main, extra, district, minutes) in enumerate(_PLACES, start=1)
]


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


def check_route(route: LLMRoute) -> str:
    """Format and quality figures computed from our candidate data, never from the answer text.

    districts/day: distinct districts per day (lower = better grouped). interest_match: share of
    the chosen places whose main or extra category is one of the trip's interests. visit_min/day:
    visit minutes per day, to compare with the pace's daily load (travel time not included).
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
    return (
        f"days={len(route.days)} visits/day={per_day} unknown_ids={unknown} "
        f"repeated={repeated} longest_explanation={longest} districts/day={districts} "
        f"interest_match={match}% visit_min/day={minutes}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="+", default=list(ROUTE_MODELS))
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
        default=ROUTE_REASONING_EFFORT,
        help=f"passed to LiteLLM as reasoning_effort (default: {ROUTE_REASONING_EFFORT})",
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
    args = parser.parse_args()

    if args.dump_prompt:
        system, user = build_route_messages(TRIP, CANDIDATES)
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
        messages = build_route_messages(TRIP, CANDIDATES)
        request = f"{TRIP.day_count} days, {len(CANDIDATES)} candidates"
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
            f"daily load for {TRIP.pace} pace {DAILY_LOAD_MINUTES[TRIP.pace]} min incl. travel"
        )
    print()

    rows = []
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
            details = check_route(result.value)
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
    return 0 if all(row[1] == "ok" for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
