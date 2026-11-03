"""Create the Rotala schema v1.0: place data, users, routes, travel-time cache and LLM log.

Implements docs/design/DatabaseSchema.md v1.0 (WBS-2.1, issue #7). The statements are frozen SQL
(compiled once from the models in app.models) so this migration never changes when a model does;
tests/integration/backend/test_schema_matches_models.py checks that both still agree.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = [  # in dependency order; dropped in reverse
    "categories",
    "users",
    "places",
    "routes",
    "llm_calls",
    "place_extra_categories",
    "place_fees",
    "place_opening_hours",
    "route_interests",
    "route_stops",
    "travel_times",
]

# Tables whose updated_at the database sets on every real change (DatabaseSchema.md §2).
UPDATED_AT_TABLES = ["places", "users", "routes"]

CREATE = [
    r"""
    CREATE TABLE categories (
        code TEXT NOT NULL,
        name_en TEXT NOT NULL,
        name_tr TEXT NOT NULL,
        default_visit_minutes SMALLINT NOT NULL,
        default_fee_try NUMERIC(10, 2),
        default_opening_hours TEXT,
        sort_order SMALLINT NOT NULL,
        CONSTRAINT pk_categories PRIMARY KEY (code),
        CONSTRAINT ck_categories_code_format CHECK (code ~ '^[a-z_]+$'),
        CONSTRAINT ck_categories_visit_positive CHECK (default_visit_minutes > 0),
        CONSTRAINT ck_categories_fee_not_negative CHECK (default_fee_try >= 0)
    )
    """,
    r"""
    CREATE TABLE users (
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        email TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT DEFAULT 'traveler' NOT NULL,
        is_active BOOLEAN DEFAULT true NOT NULL,
        last_login_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        CONSTRAINT pk_users PRIMARY KEY (id),
        CONSTRAINT ck_users_email_lower CHECK (email = lower(email)),
        CONSTRAINT ck_users_email_format CHECK (email ~ '^[^@\s]+@[^@\s]+$' AND char_length(email) <= 254),
        CONSTRAINT ck_users_role CHECK (role IN ('traveler', 'admin')),
        CONSTRAINT uq_users_email UNIQUE (email)
    )
    """,
    r"""
    CREATE TABLE places (
        id BIGINT GENERATED ALWAYS AS IDENTITY,
        osm_type TEXT NOT NULL,
        osm_id BIGINT NOT NULL,
        wikidata_id TEXT,
        name TEXT NOT NULL,
        name_en TEXT,
        description TEXT,
        category_code TEXT NOT NULL,
        location geography(POINT,4326) NOT NULL,
        address TEXT,
        website TEXT,
        wikidata_sitelinks INTEGER,
        popularity_score REAL DEFAULT 0 NOT NULL,
        visit_minutes SMALLINT,
        opening_hours_raw TEXT,
        hours_status TEXT DEFAULT 'unknown' NOT NULL,
        hours_source_url TEXT,
        hours_checked_at DATE,
        fee_status TEXT DEFAULT 'unknown' NOT NULL,
        is_active BOOLEAN DEFAULT true NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        CONSTRAINT pk_places PRIMARY KEY (id),
        CONSTRAINT uq_places_osm UNIQUE (osm_type, osm_id),
        CONSTRAINT ck_places_osm_type CHECK (osm_type IN ('node', 'way', 'relation')),
        CONSTRAINT ck_places_osm_id_positive CHECK (osm_id > 0),
        CONSTRAINT ck_places_wikidata_format CHECK (wikidata_id ~ '^Q[0-9]+$'),
        CONSTRAINT ck_places_name_length CHECK (char_length(name) BETWEEN 1 AND 200),
        CONSTRAINT ck_places_name_en_length CHECK (char_length(name_en) BETWEEN 1 AND 200),
        CONSTRAINT ck_places_description_length CHECK (char_length(description) <= 1000),
        CONSTRAINT ck_places_location_in_istanbul CHECK (ST_X(location::geometry) BETWEEN 27.9 AND 30.0 AND ST_Y(location::geometry) BETWEEN 40.7 AND 41.7),
        CONSTRAINT ck_places_address_length CHECK (char_length(address) <= 200),
        CONSTRAINT ck_places_website_http CHECK (website ~* '^https?://' AND char_length(website) <= 2000),
        CONSTRAINT ck_places_sitelinks_not_negative CHECK (wikidata_sitelinks >= 0),
        CONSTRAINT ck_places_popularity_range CHECK (popularity_score BETWEEN 0 AND 1),
        CONSTRAINT ck_places_visit_positive CHECK (visit_minutes > 0),
        CONSTRAINT ck_places_hours_status CHECK (hours_status IN ('verified', 'osm', 'default', 'unknown')),
        CONSTRAINT ck_places_hours_source_http CHECK (hours_source_url ~* '^https?://' AND char_length(hours_source_url) <= 2000),
        CONSTRAINT ck_places_fee_status CHECK (fee_status IN ('verified', 'osm', 'default', 'synthetic', 'unknown')),
        CONSTRAINT ck_places_verified_hours_have_source CHECK (hours_status <> 'verified' OR (hours_source_url IS NOT NULL AND hours_checked_at IS NOT NULL)),
        CONSTRAINT fk_places_category_code_categories FOREIGN KEY(category_code) REFERENCES categories (code)
    )
    """,
    r"""
    CREATE INDEX ix_places_location ON places USING gist (location)
    """,
    r"""
    CREATE UNIQUE INDEX uq_places_wikidata_active ON places (wikidata_id) WHERE is_active
    """,
    r"""
    CREATE TABLE routes (
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        user_id UUID NOT NULL,
        status TEXT DEFAULT 'draft' NOT NULL,
        title TEXT,
        start_date DATE NOT NULL,
        day_count SMALLINT NOT NULL,
        budget_try NUMERIC(10, 2) NOT NULL,
        budget_level TEXT NOT NULL,
        pace TEXT NOT NULL,
        visitor_type TEXT DEFAULT 'foreign' NOT NULL,
        accommodation_name TEXT,
        accommodation_location geography(POINT,4326),
        constraints JSONB DEFAULT '{}'::jsonb NOT NULL,
        total_cost_try NUMERIC(10, 2),
        total_travel_minutes INTEGER,
        warnings JSONB DEFAULT '[]'::jsonb NOT NULL,
        version INTEGER DEFAULT 1 NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        CONSTRAINT pk_routes PRIMARY KEY (id),
        CONSTRAINT ck_routes_status CHECK (status IN ('draft', 'saved')),
        CONSTRAINT ck_routes_title_length CHECK (char_length(title) BETWEEN 1 AND 200),
        CONSTRAINT ck_routes_day_count CHECK (day_count BETWEEN 1 AND 7),
        CONSTRAINT ck_routes_budget_positive CHECK (budget_try > 0),
        CONSTRAINT ck_routes_budget_level CHECK (budget_level IN ('economy', 'mid_range', 'high')),
        CONSTRAINT ck_routes_pace CHECK (pace IN ('relaxed', 'normal', 'intensive')),
        CONSTRAINT ck_routes_visitor_type CHECK (visitor_type IN ('foreign', 'citizen')),
        CONSTRAINT ck_routes_accommodation_name_length CHECK (char_length(accommodation_name) BETWEEN 1 AND 200),
        CONSTRAINT ck_routes_accommodation_in_istanbul CHECK (ST_X(accommodation_location::geometry) BETWEEN 27.9 AND 30.0 AND ST_Y(accommodation_location::geometry) BETWEEN 40.7 AND 41.7),
        CONSTRAINT ck_routes_constraints_object CHECK (jsonb_typeof(constraints) = 'object'),
        CONSTRAINT ck_routes_total_cost_not_negative CHECK (total_cost_try >= 0),
        CONSTRAINT ck_routes_total_travel_not_negative CHECK (total_travel_minutes >= 0),
        CONSTRAINT ck_routes_warnings_array CHECK (jsonb_typeof(warnings) = 'array'),
        CONSTRAINT ck_routes_version_positive CHECK (version >= 1),
        CONSTRAINT ck_routes_saved_has_title CHECK (status <> 'saved' OR title IS NOT NULL),
        CONSTRAINT ck_routes_accommodation_name_needs_location CHECK (accommodation_name IS NULL OR accommodation_location IS NOT NULL),
        CONSTRAINT fk_routes_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE INDEX ix_routes_draft_updated ON routes (updated_at) WHERE status = 'draft'
    """,
    r"""
    CREATE INDEX ix_routes_user_updated ON routes (user_id, updated_at DESC)
    """,
    r"""
    CREATE TABLE llm_calls (
        id BIGINT GENERATED ALWAYS AS IDENTITY,
        route_id UUID,
        purpose TEXT NOT NULL,
        provider TEXT NOT NULL,
        model TEXT NOT NULL,
        prompt_tokens INTEGER,
        completion_tokens INTEGER,
        latency_ms INTEGER,
        outcome TEXT NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        CONSTRAINT pk_llm_calls PRIMARY KEY (id),
        CONSTRAINT ck_llm_calls_purpose CHECK (purpose IN ('generate', 'repair', 'edit_parse')),
        CONSTRAINT ck_llm_calls_prompt_tokens CHECK (prompt_tokens >= 0),
        CONSTRAINT ck_llm_calls_completion_tokens CHECK (completion_tokens >= 0),
        CONSTRAINT ck_llm_calls_latency CHECK (latency_ms >= 0),
        CONSTRAINT ck_llm_calls_outcome CHECK (outcome IN ('ok', 'invalid_output', 'timeout', 'rate_limited', 'error')),
        CONSTRAINT fk_llm_calls_route_id_routes FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE SET NULL
    )
    """,
    r"""
    CREATE INDEX ix_llm_calls_route ON llm_calls (route_id)
    """,
    r"""
    CREATE TABLE place_extra_categories (
        place_id BIGINT NOT NULL,
        category_code TEXT NOT NULL,
        CONSTRAINT pk_place_extra_categories PRIMARY KEY (place_id, category_code),
        CONSTRAINT fk_place_extra_categories_place_id_places FOREIGN KEY(place_id) REFERENCES places (id) ON DELETE CASCADE,
        CONSTRAINT fk_place_extra_categories_category_code_categories FOREIGN KEY(category_code) REFERENCES categories (code)
    )
    """,
    r"""
    CREATE TABLE place_fees (
        id BIGINT GENERATED ALWAYS AS IDENTITY,
        place_id BIGINT NOT NULL,
        visitor_type TEXT DEFAULT 'standard' NOT NULL,
        amount NUMERIC(10, 2) NOT NULL,
        currency TEXT DEFAULT 'TRY' NOT NULL,
        is_synthetic BOOLEAN DEFAULT false NOT NULL,
        source_url TEXT,
        checked_at DATE,
        CONSTRAINT pk_place_fees PRIMARY KEY (id),
        CONSTRAINT uq_place_fees_place_visitor UNIQUE (place_id, visitor_type),
        CONSTRAINT ck_place_fees_visitor_type CHECK (visitor_type IN ('standard', 'foreign', 'citizen')),
        CONSTRAINT ck_place_fees_amount_not_negative CHECK (amount >= 0),
        CONSTRAINT ck_place_fees_currency CHECK (currency IN ('TRY', 'EUR')),
        CONSTRAINT ck_place_fees_source_http CHECK (source_url ~* '^https?://' AND char_length(source_url) <= 2000),
        CONSTRAINT fk_place_fees_place_id_places FOREIGN KEY(place_id) REFERENCES places (id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE place_opening_hours (
        id BIGINT GENERATED ALWAYS AS IDENTITY,
        place_id BIGINT NOT NULL,
        weekday SMALLINT NOT NULL,
        opens_minute SMALLINT NOT NULL,
        closes_minute SMALLINT NOT NULL,
        last_entry_minute SMALLINT,
        valid_from DATE,
        valid_to DATE,
        CONSTRAINT pk_place_opening_hours PRIMARY KEY (id),
        CONSTRAINT ck_place_opening_hours_weekday CHECK (weekday BETWEEN 0 AND 6),
        CONSTRAINT ck_place_opening_hours_opens_range CHECK (opens_minute >= 0 AND opens_minute < 1440),
        CONSTRAINT ck_place_opening_hours_closes_max CHECK (closes_minute <= 2880),
        CONSTRAINT ck_place_opening_hours_order CHECK (opens_minute < closes_minute),
        CONSTRAINT ck_place_opening_hours_last_entry CHECK (last_entry_minute IS NULL OR (last_entry_minute >= opens_minute AND last_entry_minute < closes_minute)),
        CONSTRAINT ck_place_opening_hours_valid_range CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to),
        CONSTRAINT ex_place_opening_hours_overlap EXCLUDE USING gist (place_id WITH =, weekday WITH =, daterange(valid_from, valid_to, '[]') WITH &&, int4range(opens_minute, closes_minute) WITH &&),
        CONSTRAINT fk_place_opening_hours_place_id_places FOREIGN KEY(place_id) REFERENCES places (id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE route_interests (
        route_id UUID NOT NULL,
        category_code TEXT NOT NULL,
        CONSTRAINT pk_route_interests PRIMARY KEY (route_id, category_code),
        CONSTRAINT fk_route_interests_route_id_routes FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE CASCADE,
        CONSTRAINT fk_route_interests_category_code_categories FOREIGN KEY(category_code) REFERENCES categories (code)
    )
    """,
    r"""
    CREATE TABLE route_stops (
        id BIGINT GENERATED ALWAYS AS IDENTITY,
        route_id UUID NOT NULL,
        day_number SMALLINT NOT NULL,
        position SMALLINT NOT NULL,
        kind TEXT NOT NULL,
        place_id BIGINT,
        label TEXT,
        arrival_minute SMALLINT,
        departure_minute SMALLINT,
        travel_minutes_from_previous SMALLINT,
        travel_mode TEXT,
        cost_try NUMERIC(10, 2),
        explanation TEXT,
        CONSTRAINT pk_route_stops PRIMARY KEY (id),
        CONSTRAINT ck_route_stops_day_number CHECK (day_number BETWEEN 1 AND 7),
        CONSTRAINT ck_route_stops_position CHECK (position >= 1),
        CONSTRAINT ck_route_stops_kind CHECK (kind IN ('visit', 'meal')),
        CONSTRAINT ck_route_stops_label_length CHECK (char_length(label) BETWEEN 1 AND 200),
        CONSTRAINT ck_route_stops_arrival_range CHECK (arrival_minute BETWEEN 0 AND 2880),
        CONSTRAINT ck_route_stops_departure_range CHECK (departure_minute BETWEEN 0 AND 2880),
        CONSTRAINT ck_route_stops_travel_not_negative CHECK (travel_minutes_from_previous >= 0),
        CONSTRAINT ck_route_stops_travel_mode CHECK (travel_mode IN ('walking', 'driving')),
        CONSTRAINT ck_route_stops_cost_not_negative CHECK (cost_try >= 0),
        CONSTRAINT ck_route_stops_explanation_length CHECK (char_length(explanation) <= 1000),
        CONSTRAINT ck_route_stops_visit_has_place CHECK ((kind = 'visit') = (place_id IS NOT NULL)),
        CONSTRAINT ck_route_stops_arrival_before_departure CHECK (arrival_minute <= departure_minute),
        CONSTRAINT ck_route_stops_times_together CHECK ((arrival_minute IS NULL) = (departure_minute IS NULL)),
        CONSTRAINT ck_route_stops_travel_together CHECK ((travel_minutes_from_previous IS NULL) = (travel_mode IS NULL)),
        CONSTRAINT uq_route_stops_order UNIQUE (route_id, day_number, position) DEFERRABLE INITIALLY DEFERRED,
        CONSTRAINT uq_route_stops_place UNIQUE (route_id, place_id) DEFERRABLE INITIALLY DEFERRED,
        CONSTRAINT fk_route_stops_route_id_routes FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE CASCADE,
        CONSTRAINT fk_route_stops_place_id_places FOREIGN KEY(place_id) REFERENCES places (id) ON DELETE RESTRICT
    )
    """,
    r"""
    CREATE INDEX ix_route_stops_place ON route_stops (place_id)
    """,
    r"""
    CREATE TABLE travel_times (
        origin_place_id BIGINT NOT NULL,
        destination_place_id BIGINT NOT NULL,
        mode TEXT NOT NULL,
        duration_seconds INTEGER NOT NULL,
        distance_meters INTEGER NOT NULL,
        source TEXT NOT NULL,
        fetched_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        CONSTRAINT pk_travel_times PRIMARY KEY (origin_place_id, destination_place_id, mode),
        CONSTRAINT ck_travel_times_mode CHECK (mode IN ('walking', 'driving')),
        CONSTRAINT ck_travel_times_duration_not_negative CHECK (duration_seconds >= 0),
        CONSTRAINT ck_travel_times_distance_not_negative CHECK (distance_meters >= 0),
        CONSTRAINT ck_travel_times_source CHECK (source IN ('ors', 'straight_line')),
        CONSTRAINT ck_travel_times_different_places CHECK (origin_place_id <> destination_place_id),
        CONSTRAINT fk_travel_times_origin_place_id_places FOREIGN KEY(origin_place_id) REFERENCES places (id) ON DELETE CASCADE,
        CONSTRAINT fk_travel_times_destination_place_id_places FOREIGN KEY(destination_place_id) REFERENCES places (id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE INDEX ix_travel_times_destination ON travel_times (destination_place_id)
    """,
]

SET_UPDATED_AT = """
CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    # btree_gist lets the opening-hours overlap rule use "=" on place_id and weekday.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    for statement in CREATE:
        op.execute(statement)
    op.execute(SET_UPDATED_AT)
    for table in UPDATED_AT_TABLES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table}"
            " FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*) EXECUTE FUNCTION set_updated_at()"
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP FUNCTION set_updated_at()")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
