"""Daily load and day window of a route (WBS-5.2d).

Implements FR-36 and the matching FR-42 warnings (BR-11). Runs on a route whose timeline is built
(`build_timeline`), so every stop has its planned times.

- **Daily load:** the minutes of visits and travel of a day; meal breaks and waiting are not
  counted. A day above the limit of the traveler's pace (relaxed 300, normal 420, intensive 480
  minutes; settings) gets `DAY_OVERLOADED` for the whole day.
- **Day window:** the day's stops are planned from 09:00 (`DAY_START_MINUTE`, where the timeline
  starts) to 22:00. The first stop that ends after 22:00 gets `DAY_WINDOW_EXCEEDED`.

Shortening such a day is WBS-5.3's job (repair); this module only reports. A day that ends after
48:00 never reaches this check: `build_timeline` gives no route and `DAY_DOES_NOT_FIT` for it.
"""

from typing import Literal

from app.core.config import Settings
from app.route_engine.warning_codes import DAY_OVERLOADED, DAY_WINDOW_EXCEEDED
from app.schemas.route import Route, RouteDay, RouteWarning

Pace = Literal["relaxed", "normal", "intensive"]

# BR-11 (PO, 6 Nov, Q-18): the day window is 09:00-22:00 for every pace.
DAY_END_MINUTE = 22 * 60


def daily_load_limit(settings: Settings, pace: Pace) -> int:
    """The load limit of a pace in minutes, from the settings. Implements FR-36 (BR-11)."""
    return getattr(settings, f"daily_load_minutes_{pace}")


def day_load_minutes(day: RouteDay) -> int:
    """Minutes of visits and travel of a day; meals and waiting not counted. Implements FR-36."""
    visits = sum(
        stop.departure_minute - stop.arrival_minute for stop in day.stops if stop.kind == "visit"
    )
    travel = sum(stop.travel_minutes_from_previous or 0 for stop in day.stops)
    return visits + travel


def check_day_load(route: Route, limit: int) -> list[RouteWarning]:
    """Daily load and day window warnings, in day order. Implements FR-36, FR-42 (BR-11).

    A day above `limit` gets `DAY_OVERLOADED` (no position: it is the whole day); the first stop
    of a day that ends after 22:00 gets `DAY_WINDOW_EXCEEDED`.
    """
    warnings: list[RouteWarning] = []
    for day in route.days:
        if day_load_minutes(day) > limit:
            warnings.append(RouteWarning(code=DAY_OVERLOADED, day=day.day_number))
        late = next((s for s in day.stops if s.departure_minute > DAY_END_MINUTE), None)
        if late is not None:
            warnings.append(
                RouteWarning(code=DAY_WINDOW_EXCEEDED, day=day.day_number, position=late.position)
            )
    return warnings
