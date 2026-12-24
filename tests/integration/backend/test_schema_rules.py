"""WBS-2.1 (#7): the database enforces the rules of docs/design/DatabaseSchema.md v1.0.

Valid rows are accepted; invalid rows are rejected by the intended constraint (the test checks the
constraint name, so a typo cannot pass as "rejected"). Every test runs in a transaction that is
rolled back, so tests do not see each other's rows.
"""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def ids(conn: Connection) -> dict[str, Any]:
    """Seed: one place, one user, one draft route with a visit and a meal.

    The categories are the eight rows of migration 0003.
    """
    place = conn.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, wikidata_id, name, category_code, location,"
            " popularity_score) VALUES ('way', 1, 'Q47476', 'Ayasofya', 'museum',"
            " 'SRID=4326;POINT(28.9802 41.0086)', 0.98) RETURNING id"
        )
    ).scalar_one()
    user = conn.execute(
        text(
            "INSERT INTO users (email, password_hash) VALUES ('celil@example.com', :h) RETURNING id"
        ),
        {"h": "argon2id$test"},
    ).scalar_one()
    route = conn.execute(
        text(
            "INSERT INTO routes (user_id, start_date, day_count, budget_try, budget_level, pace)"
            " VALUES (:u, '2026-12-26', 2, 5000, 'mid_range', 'normal') RETURNING id"
        ),
        {"u": user},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO route_stops (route_id, day_number, position, kind, place_id)"
            " VALUES (:r, 1, 1, 'visit', :p)"
        ),
        {"r": route, "p": place},
    )
    conn.execute(
        text(
            "INSERT INTO route_stops (route_id, day_number, position, kind, label, cost_try)"
            " VALUES (:r, 1, 2, 'meal', 'Lunch', 350)"
        ),
        {"r": route},
    )
    return {"p": place, "u": user, "r": route}


def run(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params)


def assert_rejected(conn: Connection, constraint: str, sql: str, **params: Any) -> None:
    """The statement fails, and the database names `constraint` as the reason."""

    def statement_then_deferred_checks() -> None:
        run(conn, sql, **params)
        run(conn, "SET CONSTRAINTS ALL IMMEDIATE")  # checks deferred keys now, not at commit

    with pytest.raises(DBAPIError) as caught, conn.begin_nested():
        statement_then_deferred_checks()
    assert caught.value.orig.diag.constraint_name == constraint


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return run(conn, sql, **params).scalar()


# --- Rejected: one row per rule, with the constraint that must reject it -----------------------

REJECTED = [
    (
        "category code with capitals",
        "ck_categories_code_format",
        "INSERT INTO categories VALUES ('Museum2', 'x', 'x', 10, NULL, NULL, 9)",
    ),
    (
        "category visit time of zero",
        "ck_categories_visit_positive",
        "INSERT INTO categories VALUES ('zoo', 'x', 'x', 0, NULL, NULL, 90)",
    ),
    (
        "negative category fee",
        "ck_categories_fee_not_negative",
        "INSERT INTO categories VALUES ('zoo', 'x', 'x', 10, -1, NULL, 90)",
    ),
    (
        "same osm_type + osm_id again",
        "uq_places_osm",
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('way', 1, 'dup', 'museum', 'SRID=4326;POINT(28.98 41.0)')",
    ),
    (
        "same Wikidata ID on another active place",
        "uq_places_wikidata_active",
        "INSERT INTO places (osm_type, osm_id, wikidata_id, name, category_code, location)"
        " VALUES ('node', 2, 'Q47476', 'dup', 'museum', 'SRID=4326;POINT(28.98 41.0)')",
    ),
    (
        "verified hours without a source",
        "ck_places_verified_hours_have_source",
        "UPDATE places SET hours_status = 'verified' WHERE id = :p",
    ),
    (
        "unknown category",
        "fk_places_category_code_categories",
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('node', 9, 'x', 'zoo', 'SRID=4326;POINT(28.98 41.0)')",
    ),
    (
        "swapped longitude and latitude",
        "ck_places_location_in_istanbul",
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('node', 20, 'swap', 'museum', 'SRID=4326;POINT(41.0086 28.9802)')",
    ),
    (
        "osm_id 0",
        "ck_places_osm_id_positive",
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('node', 0, 'x', 'museum', 'SRID=4326;POINT(28.98 41.0)')",
    ),
    (
        "empty name",
        "ck_places_name_length",
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('node', 21, '', 'museum', 'SRID=4326;POINT(28.98 41.0)')",
    ),
    (
        "javascript: link (OSM is open to anyone)",
        "ck_places_website_http",
        "UPDATE places SET website = :v WHERE id = :p",
        {"v": "javascript:alert(1)"},
    ),
    (
        "link without http(s)://",
        "ck_places_website_http",
        "UPDATE places SET website = 'www.topkapisarayi.gov.tr' WHERE id = :p",
    ),
    (
        "description over 1000 characters",
        "ck_places_description_length",
        "UPDATE places SET description = repeat('a', 1001) WHERE id = :p",
    ),
    (
        "active place marked as deactivated by an administrator (Q-34)",
        "ck_places_admin_deactivated_inactive",
        "UPDATE places SET deactivated_by_admin_at = now() WHERE id = :p",
    ),
    (
        "reactivated place that keeps the administrator's mark (Q-34)",
        "ck_places_admin_deactivated_inactive",
        "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
        " deactivated_by_admin_at) VALUES ('node', 22, 'x', 'museum',"
        " 'SRID=4326;POINT(28.98 41.0)', now())",
    ),
    (
        "extra category that does not exist",
        "fk_place_extra_categories_category_code_categories",
        "INSERT INTO place_extra_categories VALUES (:p, 'zoo')",
    ),
    (
        "closing before opening",
        "ck_place_opening_hours_order",
        "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
        " VALUES (:p, 1, 900, 600)",
    ),
    (
        "weekday 7",
        "ck_place_opening_hours_weekday",
        "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
        " VALUES (:p, 7, 0, 100)",
    ),
    (
        "valid_from after valid_to",
        "ck_place_opening_hours_valid_range",
        "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute,"
        " valid_from, valid_to) VALUES (:p, 3, 540, 600, '2027-01-02', '2027-01-01')",
    ),
    (
        "last entry after closing",
        "ck_place_opening_hours_last_entry",
        "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute,"
        " last_entry_minute) VALUES (:p, 3, 540, 1020, 1030)",
    ),
    (
        "negative fee",
        "ck_place_fees_amount_not_negative",
        "INSERT INTO place_fees (place_id, visitor_type, amount) VALUES (:p, 'standard', -1)",
    ),
    (
        "fee in US dollars",
        "ck_place_fees_currency",
        "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
        " VALUES (:p, 'citizen', 5, 'USD')",
    ),
    (
        "fee source that is not http(s)",
        "ck_place_fees_source_http",
        "INSERT INTO place_fees (place_id, amount, source_url) VALUES (:p, 5, :v)",
        {"v": "ftp://x"},
    ),
    (
        "email in capitals",
        "ck_users_email_lower",
        "INSERT INTO users (email, password_hash) VALUES ('Celil@Example.com', 'h')",
    ),
    (
        "email without @",
        "ck_users_email_format",
        "INSERT INTO users (email, password_hash) VALUES ('celil.example.com', 'h')",
    ),
    (
        "email over 254 characters",
        "ck_users_email_format",
        "INSERT INTO users (email, password_hash) VALUES (repeat('a', 250) || '@x.co', 'h')",
    ),
    (
        "role 'superuser'",
        "ck_users_role",
        "INSERT INTO users (email, password_hash, role) VALUES ('a@b.c', 'h', 'superuser')",
    ),
    (
        "negative generation count (FR-29)",
        "ck_users_generations_not_negative",
        "UPDATE users SET usage_day = '2026-12-01', generations = -1 WHERE id = :u",
    ),
    (
        "negative text-edit count (FR-29)",
        "ck_users_text_edits_not_negative",
        "UPDATE users SET usage_day = '2026-12-01', text_edits = -1 WHERE id = :u",
    ),
    (
        "a count without the day it belongs to (FR-29)",
        "ck_users_counts_need_day",
        "UPDATE users SET generations = 1 WHERE id = :u",
    ),
    (
        "a text-edit count without the day it belongs to (FR-29)",
        "ck_users_counts_need_day",
        "UPDATE users SET text_edits = 1 WHERE id = :u",
    ),
    (
        "negative translation count (FR-29, CR-26)",
        "ck_users_translations_not_negative",
        "UPDATE users SET usage_day = '2026-12-01', translations = -1 WHERE id = :u",
    ),
    (
        "a translation count without the day it belongs to (FR-29, CR-26)",
        "ck_users_translations_need_day",
        "UPDATE users SET translations = 1 WHERE id = :u",
    ),
    (
        "a translation into a language the page does not have (CR-26)",
        "ck_explanation_translations_language",
        "INSERT INTO explanation_translations (route_id, language, source_hash, text)"
        " VALUES (:r, 'de', repeat('a', 64), 'Der Palast.')",
    ),
    (
        "an empty translation (CR-26)",
        "ck_explanation_translations_text_length",
        "INSERT INTO explanation_translations (route_id, language, source_hash, text)"
        " VALUES (:r, 'tr', repeat('a', 64), '')",
    ),
    (
        "a translation without the hash of its original (CR-26)",
        "ck_explanation_translations_source_hash_length",
        "INSERT INTO explanation_translations (route_id, language, source_hash, text)"
        " VALUES (:r, 'tr', 'abc', 'Saray.')",
    ),
    (
        "an LLM call with an unknown purpose (FR-28)",
        "ck_llm_calls_purpose",
        "INSERT INTO llm_calls (purpose, provider, model, outcome)"
        " VALUES ('chat', 'gemini', 'gemini-3.5-flash-lite', 'ok')",
    ),
    (
        "saved route without a title",
        "ck_routes_saved_has_title",
        "UPDATE routes SET status = 'saved' WHERE id = :r",
    ),
    ("8-day route", "ck_routes_day_count", "UPDATE routes SET day_count = 8 WHERE id = :r"),
    (
        "accommodation name without a location",
        "ck_routes_accommodation_name_needs_location",
        "UPDATE routes SET accommodation_name = 'Hotel' WHERE id = :r",
    ),
    (
        "accommodation outside Istanbul (Bursa)",
        "ck_routes_accommodation_in_istanbul",
        "UPDATE routes SET accommodation_location = 'SRID=4326;POINT(29.06 40.19)' WHERE id = :r",
    ),
    (
        "constraints stored as a list",
        "ck_routes_constraints_object",
        "UPDATE routes SET constraints = '[]' WHERE id = :r",
    ),
    (
        "warnings stored as an object",
        "ck_routes_warnings_array",
        "UPDATE routes SET warnings = '{}' WHERE id = :r",
    ),
    (
        "negative total cost",
        "ck_routes_total_cost_not_negative",
        "UPDATE routes SET total_cost_try = -1 WHERE id = :r",
    ),
    (
        "title over 200 characters",
        "ck_routes_title_length",
        "UPDATE routes SET title = repeat('t', 201) WHERE id = :r",
    ),
    ("empty title", "ck_routes_title_length", "UPDATE routes SET title = '' WHERE id = :r"),
    ("version 0", "ck_routes_version_positive", "UPDATE routes SET version = 0 WHERE id = :r"),
    (
        "visit without a place",
        "ck_route_stops_visit_has_place",
        "INSERT INTO route_stops (route_id, day_number, position, kind) VALUES (:r, 1, 3, 'visit')",
    ),
    (
        "meal with a place",
        "ck_route_stops_visit_has_place",
        "INSERT INTO route_stops (route_id, day_number, position, kind, place_id)"
        " VALUES (:r, 1, 3, 'meal', :p)",
    ),
    (
        "two stops at the same position",
        "uq_route_stops_order",
        "INSERT INTO route_stops (route_id, day_number, position, kind, label)"
        " VALUES (:r, 1, 1, 'meal', 'x')",
    ),
    (
        "the same place twice in one route",
        "uq_route_stops_place",
        "INSERT INTO route_stops (route_id, day_number, position, kind, place_id)"
        " VALUES (:r, 2, 1, 'visit', :p)",
    ),
    (
        "stop on day 8",
        "ck_route_stops_day_number",
        "INSERT INTO route_stops (route_id, day_number, position, kind, label)"
        " VALUES (:r, 8, 1, 'meal', 'x')",
    ),
    (
        "negative travel minutes",
        "ck_route_stops_travel_not_negative",
        "UPDATE route_stops SET travel_minutes_from_previous = -5, travel_mode = 'walking'"
        " WHERE kind = 'meal'",
    ),
    (
        "travel minutes without a travel mode",
        "ck_route_stops_travel_together",
        "UPDATE route_stops SET travel_minutes_from_previous = 5 WHERE kind = 'meal'",
    ),
    (
        "arrival without departure",
        "ck_route_stops_times_together",
        "UPDATE route_stops SET arrival_minute = 600 WHERE kind = 'meal'",
    ),
    (
        "explanation over 1000 characters",
        "ck_route_stops_explanation_length",
        "UPDATE route_stops SET explanation = repeat('e', 1001) WHERE kind = 'visit'",
    ),
    (
        "deleting a place a route uses",
        "fk_route_stops_place_id_places",
        "DELETE FROM places WHERE id = :p",
    ),
    (
        "interest that is not a category",
        "fk_route_interests_category_code_categories",
        "INSERT INTO route_interests VALUES (:r, 'zoo')",
    ),
    (
        "travel time from a place to itself",
        "ck_travel_times_different_places",
        "INSERT INTO travel_times (origin_place_id, destination_place_id, mode, duration_seconds,"
        " distance_meters, source) VALUES (:p, :p, 'walking', 0, 0, 'ors')",
    ),
    (
        "negative token count",
        "ck_llm_calls_prompt_tokens",
        "INSERT INTO llm_calls (purpose, provider, model, outcome, prompt_tokens)"
        " VALUES ('generate', 'gemini', 'flash', 'ok', -1)",
    ),
    (
        "unknown LLM outcome",
        "ck_llm_calls_outcome",
        "INSERT INTO llm_calls (purpose, provider, model, outcome)"
        " VALUES ('generate', 'gemini', 'flash', 'quota')",
    ),
]


@pytest.mark.parametrize(
    ("constraint", "sql", "extra"),
    [(c[1], c[2], c[3] if len(c) > 3 else {}) for c in REJECTED],
    ids=[c[0] for c in REJECTED],
)
def test_rejected(
    conn: Connection, ids: dict[str, Any], constraint: str, sql: str, extra: dict[str, Any]
) -> None:
    params = {k: v for k, v in ids.items() if f":{k}" in sql} | extra
    assert_rejected(conn, constraint, sql, **params)


# --- Rules that need a first row, then a second one ------------------------------------------


def test_one_fee_per_visitor_type(conn: Connection, ids: dict[str, Any]) -> None:
    run(
        conn,
        "INSERT INTO place_fees (place_id, visitor_type, amount) VALUES (:p, 'foreign', 1000)",
        p=ids["p"],
    )
    run(
        conn,
        "INSERT INTO place_fees (place_id, visitor_type, amount) VALUES (:p, 'citizen', 0)",
        p=ids["p"],
    )
    assert_rejected(
        conn,
        "uq_place_fees_place_visitor",
        "INSERT INTO place_fees (place_id, visitor_type, amount) VALUES (:p, 'foreign', 5)",
        p=ids["p"],
    )


def test_extra_category_once(conn: Connection, ids: dict[str, Any]) -> None:
    run(conn, "INSERT INTO place_extra_categories VALUES (:p, 'historic')", p=ids["p"])
    assert_rejected(
        conn,
        "pk_place_extra_categories",
        "INSERT INTO place_extra_categories VALUES (:p, 'historic')",
        p=ids["p"],
    )


HOURS = (
    "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute,"
    " last_entry_minute, valid_from, valid_to) VALUES (:p, :d, :o, :c, :le, :vf, :vt)"
)


def add_hours(
    conn: Connection,
    p: int,
    d: int,
    o: int,
    c: int,
    le: int | None = None,
    vf: str | None = None,
    vt: str | None = None,
) -> None:
    run(conn, HOURS, p=p, d=d, o=o, c=c, le=le, vf=vf, vt=vt)


def test_overlapping_intervals_rejected_lunch_break_accepted(
    conn: Connection, ids: dict[str, Any]
) -> None:
    add_hours(conn, ids["p"], 0, 540, 1020)
    with pytest.raises(DBAPIError) as caught, conn.begin_nested():
        add_hours(conn, ids["p"], 0, 1000, 1100)
    assert caught.value.orig.diag.constraint_name == "ex_place_opening_hours_overlap"
    add_hours(conn, ids["p"], 2, 540, 720)  # a lunch break: two intervals that only touch
    add_hours(conn, ids["p"], 2, 720, 1020)


def test_seasons_accepted_and_year_round_row_on_top_rejected(
    conn: Connection, ids: dict[str, Any]
) -> None:
    add_hours(conn, ids["p"], 0, 540, 1005, 960, "2026-10-30", "2027-04-14")
    add_hours(conn, ids["p"], 0, 540, 1125, 1080, "2027-04-15", "2027-10-29")
    with pytest.raises(DBAPIError) as caught, conn.begin_nested():
        add_hours(conn, ids["p"], 0, 600, 700)
    assert caught.value.orig.diag.constraint_name == "ex_place_opening_hours_overlap"


# --- Accepted ---------------------------------------------------------------------------------


def test_valid_place_data_is_accepted(conn: Connection, ids: dict[str, Any]) -> None:
    run(
        conn,
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('node', 1, 'Same id as a way', 'museum', 'SRID=4326;POINT(28.98 41.0)')",
    )
    run(
        conn,
        "INSERT INTO places (osm_type, osm_id, wikidata_id, name, category_code, location,"
        " is_active) VALUES ('node', 3, 'Q47476', 'Inactive duplicate', 'museum',"
        " 'SRID=4326;POINT(28.98 41.0)', false)",
    )
    run(
        conn,
        "UPDATE places SET hours_status = 'verified', hours_source_url = :u,"
        " hours_checked_at = '2026-10-31', website = :w WHERE id = :p",
        u="https://muze.gov.tr",
        w="HTTPS://muze.gov.tr",
        p=ids["p"],
    )
    add_hours(conn, ids["p"], 4, 1200, 1560)  # Friday 20:00-02:00 in one row
    add_hours(conn, ids["p"], 3, 540, 1020, 960)  # last entry one hour before closing
    run(
        conn,
        "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
        " VALUES (:p, 'foreign', 30, 'EUR')",
        p=ids["p"],
    )
    run(conn, "INSERT INTO place_extra_categories VALUES (:p, 'historic')", p=ids["p"])
    assert scalar(conn, "SELECT count(*) FROM places") == 3


def test_an_inactive_place_can_carry_the_administrators_mark(
    conn: Connection, ids: dict[str, Any]
) -> None:
    run(
        conn,
        "UPDATE places SET is_active = false, deactivated_by_admin_at = now() WHERE id = :p",
        p=ids["p"],
    )
    run(
        conn,
        "UPDATE places SET is_active = true, deactivated_by_admin_at = NULL WHERE id = :p",
        p=ids["p"],
    )
    assert scalar(conn, "SELECT count(*) FROM places WHERE is_active") == 1


def test_a_new_user_has_no_usage_and_counts_can_be_kept_per_day(
    conn: Connection, ids: dict[str, Any]
) -> None:
    """FR-29 (#92): the counts belong to `usage_day`, the Istanbul date; none before the first."""
    usage = "SELECT usage_day, generations, text_edits FROM users WHERE id = :u"

    assert tuple(run(conn, usage, u=ids["u"]).one()) == (None, 0, 0)

    run(
        conn,
        "UPDATE users SET usage_day = '2026-12-01', generations = 5, text_edits = 20 WHERE id = :u",
        u=ids["u"],
    )
    assert tuple(run(conn, usage, u=ids["u"]).one()) == (date(2026, 12, 1), 5, 20)


def test_valid_route_data_is_accepted(conn: Connection, ids: dict[str, Any]) -> None:
    run(
        conn,
        "UPDATE routes SET accommodation_name = 'Hotel',"
        " accommodation_location = 'SRID=4326;POINT(28.9768 41.0055)' WHERE id = :r",
        r=ids["r"],
    )
    run(conn, "INSERT INTO route_interests VALUES (:r, 'museum')", r=ids["r"])
    run(
        conn,
        "INSERT INTO route_stops (route_id, day_number, position, kind, label)"
        " VALUES (:r, 1, 3, 'meal', 'Dinner')",
        r=ids["r"],
    )  # a second meal: no place
    run(
        conn,
        "INSERT INTO llm_calls (route_id, purpose, provider, model, outcome)"
        " VALUES (:r, 'generate', 'gemini', 'flash', 'ok')",
        r=ids["r"],
    )
    run(
        conn,
        "INSERT INTO llm_calls (purpose, provider, model, outcome, prompt_tokens,"
        " completion_tokens) VALUES ('generate', 'gemini', 'flash', 'rate_limited', NULL, NULL)",
    )
    assert scalar(conn, "SELECT count(*) FROM route_stops WHERE route_id = :r", r=ids["r"]) == 3


def test_two_stops_can_swap_positions_in_one_edit(conn: Connection, ids: dict[str, Any]) -> None:
    run(conn, "UPDATE route_stops SET position = 3 - position WHERE route_id = :r", r=ids["r"])
    run(conn, "SET CONSTRAINTS ALL IMMEDIATE")
    assert scalar(conn, "SELECT kind FROM route_stops WHERE position = 1") == "meal"


def test_two_stops_can_swap_places_in_one_edit(conn: Connection, ids: dict[str, Any]) -> None:
    other = run(
        conn,
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('relation', 22, 'Topkapı Sarayı', 'palace', 'SRID=4326;POINT(28.98 41.0)')"
        " RETURNING id",
    ).scalar_one()
    run(
        conn,
        "INSERT INTO route_stops (route_id, day_number, position, kind, place_id)"
        " VALUES (:r, 2, 1, 'visit', :o)",
        r=ids["r"],
        o=other,
    )
    run(
        conn,
        "UPDATE route_stops SET place_id = CASE WHEN day_number = 1 THEN :o ELSE :p END"
        " WHERE kind = 'visit'",
        o=other,
        p=ids["p"],
    )
    run(conn, "SET CONSTRAINTS ALL IMMEDIATE")
    assert (
        scalar(conn, "SELECT place_id FROM route_stops WHERE day_number = 1 AND kind = 'visit'")
        == other
    )


def test_places_within_one_km_use_the_location(conn: Connection, ids: dict[str, Any]) -> None:
    near = scalar(
        conn,
        "SELECT count(*) FROM places WHERE ST_DWithin(location,"
        " 'SRID=4326;POINT(28.9768 41.0055)'::geography, 1000)",
    )
    assert near == 1


# --- Timestamps, optimistic locking, delete rules -------------------------------------------


def test_updated_at_moves_only_on_a_real_change(conn: Connection, ids: dict[str, Any]) -> None:
    old = "2020-01-01 00:00:00+00"
    run(conn, "ALTER TABLE places DISABLE TRIGGER trg_places_updated_at")
    run(conn, "UPDATE places SET updated_at = :t WHERE id = :p", t=old, p=ids["p"])
    run(conn, "ALTER TABLE places ENABLE TRIGGER trg_places_updated_at")

    run(conn, "UPDATE places SET name = name WHERE id = :p", p=ids["p"])  # a loader re-run
    assert str(scalar(conn, "SELECT updated_at FROM places WHERE id = :p", p=ids["p"])).startswith(
        "2020"
    )

    run(conn, "UPDATE places SET name = 'Hagia Sophia' WHERE id = :p", p=ids["p"])
    assert scalar(conn, "SELECT updated_at > :t FROM places WHERE id = :p", t=old, p=ids["p"])


@pytest.mark.parametrize("table", ["places", "users", "routes"])
def test_every_table_with_updated_at_has_the_trigger(conn: Connection, table: str) -> None:
    assert (
        scalar(
            conn, "SELECT count(*) FROM pg_trigger WHERE tgname = :n", n=f"trg_{table}_updated_at"
        )
        == 1
    )


def test_stale_version_updates_nothing(conn: Connection, ids: dict[str, Any]) -> None:
    sql = "UPDATE routes SET title = 'T', version = version + 1 WHERE id = :r AND version = :v"
    assert run(conn, sql, r=ids["r"], v=99).rowcount == 0
    assert run(conn, sql, r=ids["r"], v=1).rowcount == 1
    assert scalar(conn, "SELECT version FROM routes WHERE id = :r", r=ids["r"]) == 2


def test_deleting_a_user_deletes_their_routes_but_keeps_the_llm_log(
    conn: Connection, ids: dict[str, Any]
) -> None:
    run(conn, "INSERT INTO route_interests VALUES (:r, 'museum')", r=ids["r"])
    run(
        conn,
        "INSERT INTO llm_calls (route_id, purpose, provider, model, outcome)"
        " VALUES (:r, 'generate', 'gemini', 'flash', 'ok')",
        r=ids["r"],
    )
    run(conn, "DELETE FROM users WHERE id = :u", u=ids["u"])
    assert scalar(conn, "SELECT count(*) FROM routes") == 0
    assert scalar(conn, "SELECT count(*) FROM route_stops") == 0
    assert scalar(conn, "SELECT count(*) FROM route_interests") == 0
    assert scalar(conn, "SELECT count(*) FROM llm_calls WHERE route_id IS NULL") == 1


def test_deleting_an_unused_place_deletes_its_rows(conn: Connection, ids: dict[str, Any]) -> None:
    other = run(
        conn,
        "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
        " VALUES ('node', 30, 'Other', 'park', 'SRID=4326;POINT(28.98 41.0)') RETURNING id",
    ).scalar_one()
    add_hours(conn, ids["p"], 0, 540, 1020)
    run(conn, "INSERT INTO place_fees (place_id, amount) VALUES (:p, 10)", p=ids["p"])
    run(conn, "INSERT INTO place_extra_categories VALUES (:p, 'historic')", p=ids["p"])
    run(
        conn,
        "INSERT INTO travel_times (origin_place_id, destination_place_id, mode,"
        " duration_seconds, distance_meters, source) VALUES (:o, :p, 'walking', 60, 80, 'ors')",
        o=other,
        p=ids["p"],
    )
    run(conn, "DELETE FROM users")  # the route no longer uses the place
    run(conn, "DELETE FROM places WHERE id = :p", p=ids["p"])
    for table in ("place_opening_hours", "place_fees", "place_extra_categories", "travel_times"):
        assert scalar(conn, f"SELECT count(*) FROM {table}") == 0, table  # noqa: S608
