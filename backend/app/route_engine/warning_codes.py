"""Warning codes of the validation layer (FR-42), in one place.

The validator owns this list (DatabaseSchema.md §3.3: warnings are codes, the UI turns them into
text, FR-58). A new code is added here first, so the frontend table can follow it.

| Code | Where | Meaning |
|---|---|---|
| `PLACE_CLOSED` | stop | The visit is outside the place's opening hours on that date (FR-34) |
| `HOURS_UNKNOWN` | stop | No opening hours are known for that date; not treated as closed (FR-34) |
| `HOURS_UNVERIFIED` | stop | The hours are the category default; check before going (R-07, FR-42) |
| `PRAYER_TIMES` | stop | A place of worship; visits may be restricted at prayer times (FR-42) |
"""

PLACE_CLOSED = "PLACE_CLOSED"
HOURS_UNKNOWN = "HOURS_UNKNOWN"
HOURS_UNVERIFIED = "HOURS_UNVERIFIED"
PRAYER_TIMES = "PRAYER_TIMES"
