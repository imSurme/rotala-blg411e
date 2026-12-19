"""A few real Google Routes transit requests, to check the key and see what the page would show.

FR-69 (R17, #177). This is not a test (tests never call Google) and it is not run in CI; a team
member runs it by hand with `GOOGLE_ROUTES_API_KEY` from `.env`:

    uv run python backend/scripts/transit_smoke_check.py
    uv run python backend/scripts/transit_smoke_check.py --legs 2 --hour 15

It asks for fixed legs between well-known places (coordinates written here, no database), on
the coming Tuesday at `--hour` Istanbul time, through the same client the endpoint uses. Each leg
is one request of the Routes Essentials quota (10,000 a month free). The output has only
minutes, line names, stops and errors' short reasons: never the key, so it can go into a PR.
"""

import argparse
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.clock import ISTANBUL
from app.core.config import Settings
from app.route_engine.distance import Coordinate
from app.transit.client import GoogleRoutesClient, TransitUnavailableError

LEGS: list[tuple[str, Coordinate, str, Coordinate]] = [
    ("Ayasofya", Coordinate(41.00862, 28.97802), "Galata Kulesi", Coordinate(41.02567, 28.97412)),
    ("Süleymaniye", Coordinate(41.01606, 28.96398), "Pera Müzesi", Coordinate(41.03215, 28.97523)),
    ("Dolmabahçe", Coordinate(41.03916, 29.00049), "Ayasofya", Coordinate(41.00862, 28.97802)),
    ("Kariye", Coordinate(41.03114, 28.93900), "Mısır Çarşısı", Coordinate(41.01650, 28.97060)),
    ("Topkapı", Coordinate(41.01152, 28.98336), "Kız Kulesi", Coordinate(41.02110, 29.00410)),
]


def coming_tuesday(hour: int) -> datetime:
    now = datetime.now(ISTANBUL)
    days = (1 - now.weekday()) % 7 or 7
    day = (now + timedelta(days=days)).date()
    return datetime(day.year, day.month, day.day, hour, tzinfo=ISTANBUL)


def main() -> int:
    # "→" and Turkish stop names, also when the output goes to a file on Windows (cp1254).
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--legs", type=int, default=len(LEGS), help="how many of the fixed legs")
    parser.add_argument("--hour", type=int, default=11, help="departure hour, Istanbul time")
    parser.add_argument("--timeout", type=float, default=5.0, help="seconds per request")
    args = parser.parse_args()

    key = Settings().google_routes_api_key
    if key is None:
        print("GOOGLE_ROUTES_API_KEY is not set; nothing asked.")
        return 1
    client = GoogleRoutesClient(key.get_secret_value(), timeout=args.timeout)
    departure = coming_tuesday(args.hour)
    print(f"Departure {departure:%a %d %b %H:%M} Istanbul time")
    failed = 0
    for origin_name, origin, destination_name, destination in LEGS[: args.legs]:
        started = time.monotonic()
        try:
            suggestion = client.transit(origin, destination, departure)
        except TransitUnavailableError as error:
            failed += 1
            print(f"{origin_name} → {destination_name}: unavailable ({error})")
            continue
        seconds = time.monotonic() - started
        if suggestion is None:
            print(f"{origin_name} → {destination_name}: no transit ({seconds:.1f} s)")
            continue
        rides = ", then ".join(
            f"{line.name or line.vehicle} {line.from_stop} → {line.to_stop} "
            f"({line.stop_count} stops, {len(line.path)} points)"
            for line in suggestion.lines
        )
        print(
            f"{origin_name} → {destination_name}: {suggestion.minutes} min, walking "
            f"{suggestion.walking_minutes} min, {rides or 'walking only'} ({seconds:.1f} s)"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
