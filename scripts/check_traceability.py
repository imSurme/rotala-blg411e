"""Scenario-to-test traceability (WBS-10.2, #100; the scenario part of NFR-24's check).

Lists every Scenario and Scenario Outline of `tests/acceptance/features/*.feature` with the
acceptance test that checks it and its status:

- **linked:** every test the map names exists;
- **partial:** a test says it covers only part of the scenario, or one of its tests is missing;
- **missing:** no test the map names exists.

Tags such as `@SC-01` are shared by many scenarios and test names shorten titles, so the link is
the explicit `MAP` below, never a guess from names. `test_SC*` functions that map to no scenario
(helpers, checks of details) are listed apart, and a map entry whose scenario no longer exists
fails the check, so a renamed scenario or test shows up. The code-to-FR part of NFR-24
(`Implements FR-xx`) is out of scope.

    uv run python -m scripts.check_traceability > traceability.md

Standard library only.
"""

import argparse
import ast
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "tests" / "acceptance" / "features"
TESTS = ROOT / "tests" / "acceptance"
OPTIONAL_FEATURE = "optional_extensions.feature"  # T-12 to T-14, only from the effort reserve

_SCENARIO = re.compile(r"^\s*Scenario( Outline)?:\s*(.+?)\s*$")


@dataclass(frozen=True)
class Scenario:
    feature: str  # file name
    title: str
    tags: tuple[str, ...]
    outline: bool
    optional: bool


@dataclass(frozen=True)
class Link:
    test: str  # "<file>::<function>" in tests/acceptance
    partial: str | None = None  # why the test covers only part of the scenario


@dataclass(frozen=True)
class Row:
    scenario: Scenario
    links: tuple[Link, ...]
    found: tuple[Link, ...]  # the links whose test exists

    @property
    def status(self) -> str:
        if not self.found:
            return "missing"
        if len(self.found) < len(self.links) or any(link.partial for link in self.found):
            return "partial"
        return "linked"


@dataclass(frozen=True)
class Report:
    rows: list[Row]
    unmapped_tests: list[str]
    stale_entries: list[tuple[str, str]]

    def markdown(self) -> str:
        """The report as Markdown: the scenario table, the unmapped tests, the stale entries."""
        lines = [
            "## Scenarios",
            "",
            "| Feature | Scenario | Tags | Test | Status |",
            "|---|---|---|---|---|",
        ]
        for row in self.rows:
            tests = "<br>".join(f"`{link.test}`" for link in row.links) or "none"
            status = row.status
            notes = [link.partial for link in row.found if link.partial]
            if notes:
                status += ": " + "; ".join(notes)
            if row.scenario.optional:
                status += " (optional)"
            cells = (
                row.scenario.feature,
                row.scenario.title,
                " ".join(row.scenario.tags),
                tests,
                status,
            )
            lines.append("| " + " | ".join(_cell(cell) for cell in cells) + " |")
        counts = {s: sum(row.status == s for row in self.rows) for s in ("linked", "partial")}
        lines += [
            "",
            f"{len(self.rows)} scenarios: {counts['linked']} linked, {counts['partial']} partial, "
            f"{len(self.rows) - counts['linked'] - counts['partial']} missing.",
            "",
            "## Tests that map to no scenario",
            "",
        ]
        lines += [f"- `{test}`" for test in self.unmapped_tests] or ["None."]
        if self.stale_entries:
            lines += ["", "## Map entries without a scenario (fix the map)", ""]
            lines += [f"- {feature}: {title}" for feature, title in self.stale_entries]
        return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def parse_features(folder: Path = FEATURES) -> list[Scenario]:
    """Every Scenario and Scenario Outline with the tags written just above it (NFR-24)."""
    scenarios: list[Scenario] = []
    for path in sorted(folder.glob("*.feature")):
        tags: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("@"):
                tags += stripped.split()
                continue
            match = _SCENARIO.match(line)
            if match:
                scenarios.append(
                    Scenario(
                        feature=path.name,
                        title=match.group(2),
                        tags=tuple(tags),
                        outline=match.group(1) is not None,
                        optional=path.name == OPTIONAL_FEATURE,
                    )
                )
            if stripped:
                tags = []
    return scenarios


def acceptance_tests(folder: Path = TESTS) -> set[str]:
    """The `test_SC*` functions of the acceptance test files, as `<file>::<function>`."""
    found: set[str] = set()
    for path in sorted(folder.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found |= {
            f"{path.name}::{node.name}"
            for node in tree.body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name.startswith("test_SC")
        }
    return found


def trace(
    scenarios: Sequence[Scenario],
    tests: set[str],
    mapping: Mapping[tuple[str, str], Sequence[Link]],
) -> Report:
    """Link the scenarios to the tests through the map. Implements the scenario part of NFR-24."""
    rows = []
    for scenario in scenarios:
        links = tuple(mapping.get((scenario.feature, scenario.title), ()))
        rows.append(Row(scenario, links, tuple(link for link in links if link.test in tests)))
    known = {(s.feature, s.title) for s in scenarios}
    # a test linked only to a scenario that no longer exists is unmapped too (review of #124)
    mapped = {link.test for key, links in mapping.items() if key in known for link in links}
    return Report(
        rows=rows,
        unmapped_tests=sorted(tests - mapped),
        stale_entries=[key for key in mapping if key not in known],
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    mapping: Mapping[tuple[str, str], Sequence[Link]] | None = None,
) -> int:
    """Print the report; 1 when a map entry names no scenario."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--features", type=Path, default=FEATURES, help="feature files folder")
    parser.add_argument("--tests", type=Path, default=TESTS, help="acceptance tests folder")
    args = parser.parse_args(argv)
    report = trace(
        parse_features(args.features),
        acceptance_tests(args.tests),
        MAP if mapping is None else mapping,
    )
    sys.stdout.write(report.markdown())
    return 1 if report.stale_entries else 0


# --- the map -------------------------------------------------------------------------------------
# (feature file, scenario title) -> the tests that check it. A partial link says what is not
# covered yet, as the test or its module says. Update it with every new or renamed test.

_V01 = "test_SC01_validation.py::"
_Q01 = "test_SC01_required_places.py::"
_V05 = "test_SC05_validation.py::"
_A01 = "test_SC01_accounts.py::"
_A04 = "test_SC04_accounts.py::"
_P04 = "test_SC04_account_page.py::"
_S04 = "test_SC04_saved_routes.py::"
_P06 = "test_SC06_place_data.py::"
_T05 = "test_SC05_trip_request.py::"
_D07 = "test_SC07_administration.py::"
_G01 = "test_SC01_route_generation.py::"
_G08 = "test_SC08_route_generation.py::"
_M03 = "test_SC03_manual_editing.py::"
_N02 = "test_SC02_natural_language_editing.py::"
_X09 = "test_SC09_museum_card.py::"
_X09_PAGE = "the stored calculation; the page's texts are tested in cardLine.test.tsx (Vitest)"
_X10 = "test_SC10_place_reviews.py::"
_X11 = "test_SC11_public_transport.py::"
_X11_PAGE = "the API's answer; the page's texts and map are tested in transit.test.tsx (Vitest)"
_R01 = "test_SC01_meal_dishes.py::"


def _one(test: str, partial: str | None = None) -> tuple[Link, ...]:
    return (Link(test, partial),)


MAP: dict[tuple[str, str], tuple[Link, ...]] = {
    # accounts.feature
    ("accounts.feature", "A guest registers and is logged in as a traveler"): _one(
        _A01 + "test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler"
    ),
    ("accounts.feature", "A registration with an extra field is rejected"): _one(
        _A01 + "test_SC01_a_registration_with_an_extra_field_is_rejected"
    ),
    ("accounts.feature", "An e-mail address can have only one account"): _one(
        _A01 + "test_SC01_an_email_address_can_have_only_one_account"
    ),
    ("accounts.feature", "A common password is rejected"): _one(
        _A01 + "test_SC01_a_common_password_is_rejected"
    ),
    ("accounts.feature", "A failed login does not reveal which value was wrong"): _one(
        _A04 + "test_SC04_a_failed_login_does_not_reveal_which_value_was_wrong"
    ),
    ("accounts.feature", "An access token expires after 60 minutes"): _one(
        _A04 + "test_SC04_an_access_token_expires_after_60_minutes"
    ),
    ("accounts.feature", "Route operations need a login"): _one(
        _A04 + "test_SC04_route_operations_need_a_login"
    ),
    ("accounts.feature", "A traveler cannot open another traveler's route"): _one(
        _A04 + "test_SC04_a_traveler_cannot_open_another_travelers_route"
    ),
    ("accounts.feature", "Deleting the account deletes the traveler's routes and access"): _one(
        _A04 + "test_SC04_deleting_the_account_deletes_the_travelers_routes_and_access"
    ),
    ("accounts.feature", "The account page shows each place of the saved routes once"): _one(
        _P04 + "test_SC04_the_account_page_shows_each_place_of_the_saved_routes_once"
    ),
    ("accounts.feature", "The account page shows what is left of today's limits"): _one(
        _P04 + "test_SC04_the_account_page_shows_what_is_left_of_todays_limits"
    ),
    ("accounts.feature", "The account page lists only the traveler's own reviews"): _one(
        _P04 + "test_SC04_the_account_page_lists_only_the_travelers_own_reviews"
    ),
    ("accounts.feature", "A traveler downloads their own data"): _one(
        _P04 + "test_SC04_a_traveler_downloads_their_own_data"
    ),
    ("accounts.feature", "Changing the password logs out the other devices"): _one(
        _P04 + "test_SC04_changing_the_password_logs_out_the_other_devices"
    ),
    ("accounts.feature", "Trip preferences are kept for the next trip"): _one(
        _P04 + "test_SC04_trip_preferences_are_kept_for_the_next_trip",
        "the API's answer; the form is tested in accountPreferences.test.tsx (Vitest)",
    ),
    ("accounts.feature", "A favorite that is no longer active is marked"): _one(
        _P04 + "test_SC04_a_favorite_that_is_no_longer_active_is_marked",
        "the API's answer; the button is tested in accountFavorites.test.tsx (Vitest)",
    ),
    ("trip_request.feature", "A place found by name is part of the new trip"): _one(
        "test_SC01_chosen_places.py::test_SC01_a_place_found_by_name_is_part_of_the_new_trip",
        "the API's answers; the form is tested in tripPlaces.test.tsx (Vitest)",
    ),
    # administration.feature
    (
        "administration.feature",
        "A deactivated place is no longer planned and is flagged in saved routes",
    ): _one(
        _D07 + "test_SC07_a_deactivated_place_is_no_longer_planned",
        "the API steps; the page's text is tested in RouteView.test.tsx (Vitest)",
    ),
    ("administration.feature", "A traveler cannot use administrator operations"): _one(
        _D07 + "test_SC07_a_traveler_cannot_use_administrator_operations"
    ),
    ("administration.feature", "A later data load keeps a deactivated place inactive"): _one(
        _D07 + "test_SC07_a_later_data_load_keeps_a_deactivated_place_inactive"
    ),
    # optional_extensions.feature (WBS-14.1; CR-07, R16 #176)
    ("optional_extensions.feature", "A museum card is chosen when it is cheaper"): _one(
        _X09 + "test_SC09_a_museum_card_is_chosen_when_it_is_cheaper", _X09_PAGE
    ),
    ("optional_extensions.feature", "Single tickets are kept when the card is not cheaper"): _one(
        _X09 + "test_SC09_single_tickets_are_kept_when_the_card_is_not_cheaper", _X09_PAGE
    ),
    (
        "optional_extensions.feature",
        "A card for one covered museum is used only when it is cheaper",
    ): _one(
        _X09 + "test_SC09_a_card_for_one_covered_museum_is_used_only_when_it_is_cheaper", _X09_PAGE
    ),
    (
        "optional_extensions.feature",
        "A museum that opens only with the MüzeKart adds one card",
    ): _one(_X09 + "test_SC09_a_museum_that_opens_only_with_the_muzekart_adds_one_card", _X09_PAGE),
    (
        "optional_extensions.feature",
        "A palace ticket pays for its second museum before the card is compared",
    ): _one(
        _X09 + "test_SC09_a_palace_ticket_pays_for_its_second_museum_before_the_card_is_compared",
        _X09_PAGE,
    ),
    (
        "optional_extensions.feature",
        "The ticket of Topkapı Palace pays for Hagia Irene on the same day only",
    ): _one(
        _X09 + "test_SC09_the_ticket_of_topkapi_palace_pays_for_hagia_irene_on_the_same_day_only"
    ),
    (
        "optional_extensions.feature",
        "A card-only visit without a price makes the total a lower bound",
    ): _one(
        _X09 + "test_SC09_a_card_only_visit_without_a_price_makes_the_total_a_lower_bound",
        _X09_PAGE,
    ),
    (
        "optional_extensions.feature",
        "A late card-only visit does not hide the comparison of the other museums",
    ): _one(
        _X09 + "test_SC09_a_late_card_only_visit_does_not_hide_the_comparison_of_the_other_museums",
        _X09_PAGE,
    ),
    (
        "optional_extensions.feature",
        "The MuseumPass starts on its best day on a seven-day trip",
    ): _one(
        _X09 + "test_SC09_the_museumpass_starts_on_its_best_day_on_a_seven_day_trip", _X09_PAGE
    ),
    # manual_editing.feature
    ("manual_editing.feature", "Moving a visit up keeps the traveler's order"): _one(
        _M03 + "test_SC03_moving_a_visit_up_keeps_the_travelers_order"
    ),
    ("manual_editing.feature", "A search without Turkish letters finds a place"): _one(
        _M03 + "test_SC03_a_search_without_turkish_letters_finds_a_place"
    ),
    ("manual_editing.feature", "The API rejects removing the last visit of a day"): _one(
        _M03 + "test_SC03_the_api_rejects_removing_the_last_visit_of_a_day"
    ),
    # natural_language_editing.feature
    (
        "natural_language_editing.feature",
        "Caner lowers the budget and removes a place in one sentence",
    ): _one(
        _N02 + "test_SC02_caner_lowers_the_budget_and_removes_a_place_in_one_sentence",
        "the API's answer with the changes; the summary's text is a page step (WBS-6.3)",
    ),
    (
        "natural_language_editing.feature",
        "A removed place does not come back after a later change",
    ): _one(_N02 + "test_SC02_a_removed_place_does_not_come_back_after_a_later_change"),
    ("natural_language_editing.feature", "A place removed and added again is required"): _one(
        _N02 + "test_SC02_a_place_removed_and_added_again_is_required"
    ),
    (
        "natural_language_editing.feature",
        "A required place outside the chosen interests stays in the route",
    ): _one(_N02 + "test_SC02_a_required_place_outside_the_chosen_interests_stays_in_the_route"),
    ("natural_language_editing.feature", "An unclear request gets a clarification question"): _one(
        _N02 + "test_SC02_an_unclear_request_gets_a_clarification_question",
        "the API's answer; showing the question is a page step (WBS-6.3)",
    ),
    (
        "natural_language_editing.feature",
        "An unsupported or manipulative request changes nothing",
    ): _one(
        _N02 + "test_SC02_an_unsupported_or_manipulative_request_changes_nothing",
        "the API's answer; showing the supported changes is a page step (WBS-6.3)",
    ),
    ("natural_language_editing.feature", "An edit request in Turkish is understood"): _one(
        _N02 + "test_SC02_an_edit_request_in_turkish_is_understood"
    ),
    (
        "natural_language_editing.feature",
        "An e-mail address in an edit request does not reach an LLM provider",
    ): _one(_N02 + "test_SC02_an_email_address_in_an_edit_request_does_not_reach_an_llm_provider"),
    ("natural_language_editing.feature", "Caner moves a place to another day"): _one(
        _N02 + "test_SC02_caner_moves_a_place_to_another_day",
        "the API's answer with the changes; the summary's text is a page step (WBS-6.3)",
    ),
    (
        "natural_language_editing.feature",
        "A change that meets a closed place is applied only when Caner confirms it",
    ): _one(
        _N02
        + "test_SC02_a_change_that_meets_a_closed_place_is_applied_only_when_caner_confirms_it",
        "the API's answer; showing the question and its options is a page step (WBS-6.3)",
    ),
    ("natural_language_editing.feature", "Caner undoes the last assistant edit"): _one(
        _N02 + "test_SC02_caner_undoes_the_last_assistant_edit"
    ),
    (
        "natural_language_editing.feature",
        "A question is answered with the opening hours of the database",
    ): _one(
        _N02 + "test_SC02_a_question_is_answered_with_the_opening_hours_of_the_database",
        "the hours the LLM is sent and the API's answer; the LLM is scripted, so whether a real"
        " model repeats the hours is not checked",
    ),
    (
        "natural_language_editing.feature",
        "Caner switches from the car to public transport",
    ): _one(
        _N02 + "test_SC02_caner_switches_from_the_car_to_public_transport",
        "the API's answer with the changes; the summary's text is a page step (WBS-6.3)",
    ),
    # optional_extensions.feature (WBS-12.1, #173; CR-11, R17 #177)
    ("optional_extensions.feature", "Anyone can read reviews"): _one(
        _X10 + "test_SC10_anyone_can_read_reviews"
    ),
    ("optional_extensions.feature", "Writing a review needs a login"): _one(
        _X10 + "test_SC10_writing_a_review_needs_a_login"
    ),
    (
        "optional_extensions.feature",
        "A leg gets a public transport suggestion where one exists",
    ): _one(
        _X11 + "test_SC11_a_leg_gets_a_public_transport_suggestion_where_one_exists", _X11_PAGE
    ),
    ("optional_extensions.feature", "Suggestions do not change the route"): _one(
        _X11 + "test_SC11_suggestions_do_not_change_the_route"
    ),
    ("optional_extensions.feature", "A leg without a suggestion says why"): _one(
        _X11 + "test_SC11_a_leg_without_a_suggestion_says_why", _X11_PAGE
    ),
    ("optional_extensions.feature", "Public transport information is not available"): _one(
        _X11 + "test_SC11_public_transport_information_is_not_available", _X11_PAGE
    ),
    (
        "optional_extensions.feature",
        "A leg asked for a short time before comes from the cache",
    ): _one(_X11 + "test_SC11_a_leg_asked_for_a_short_time_before_comes_from_the_cache"),
    # place_data.feature
    (
        "place_data.feature",
        "The loaded database has at least 300 active places across all eight categories",
    ): _one(_P06 + "test_SC06_top_100_places_and_active_museums_have_checked_data_with_sources"),
    ("place_data.feature", "Loading the same data twice creates no duplicates"): _one(
        _P06 + "test_SC06_loading_same_data_twice_creates_no_duplicates"
    ),
    ("place_data.feature", "A place missing from a complete run is deactivated"): _one(
        _P06 + "test_SC06_place_missing_from_complete_run_is_deactivated"
    ),
    ("place_data.feature", "A place missing from an incomplete run stays active"): _one(
        _P06 + "test_SC06_place_missing_from_incomplete_run_stays_active"
    ),
    ("place_data.feature", "The top 100 places have checked data with sources"): _one(
        _P06 + "test_SC06_top_100_places_and_active_museums_have_checked_data_with_sources",
        "verified rows are checked for a source and a date; whether an official page publishes"
        " the hours is not checked",
    ),
    ("place_data.feature", "The Google check lists differences without storing Google data"): _one(
        "test_SC06_google_check.py::"
        "test_SC06_google_check_lists_differences_without_storing_google_data"
    ),
    # route_generation.feature
    ("route_generation.feature", "Elena gets a 3-day route made only of database places"): _one(
        _G01 + "test_SC01_elena_gets_a_3_day_route_made_only_of_database_places"
    ),
    ("route_generation.feature", "Fewer matching places than trip days give no route"): _one(
        _G01 + "test_SC01_fewer_matching_places_than_trip_days_give_no_route"
    ),
    ("route_generation.feature", "The daily limit of route generations is reached"): _one(
        "test_SC05_route_generation.py::test_SC05_the_daily_limit_of_route_generations_is_reached"
    ),
    (
        "route_generation.feature",
        "Invalid LLM answers are retried and then replaced by Rotala's own ordering",
    ): _one(
        _G08
        + "test_SC08_invalid_llm_answers_are_retried_and_then_replaced_by_rotalas_own_ordering",
        "the API's answer; seeing the notice's text is a page step",
    ),
    ("route_generation.feature", "An LLM day with more than 13 visits is not accepted"): _one(
        _G01 + "test_SC01_an_llm_day_with_more_than_13_visits_is_not_accepted"
    ),
    (
        "route_generation.feature",
        "The fallback provider is used when the main provider is rate-limited",
    ): _one(
        _G08 + "test_SC08_the_fallback_provider_is_used_when_the_main_provider_is_rate_limited",
        "the API's answer; seeing the route without an error message is a page step",
    ),
    ("route_generation.feature", "A route is still produced when both providers fail"): _one(
        _G08 + "test_SC08_a_route_is_still_produced_when_both_providers_fail",
        "the API's answer; seeing the notice's text is a page step",
    ),
    # route_view.feature (CR-06's dishes). The page's part of these scenarios ("Dish to try: …")
    # and the whole of "The dish is shown in the chosen language" are frontend tests,
    # tests/unit/frontend/mealDishes.test.tsx, which this map does not read; that scenario stays
    # missing here.
    (
        "route_view.feature",
        "A place marked as visited on the phone is marked on every device",
    ): _one(
        "test_SC04_visited_places.py"
        "::test_SC04_a_place_marked_as_visited_on_the_phone_is_marked_on_every_device",
        "the API's answers; the button and the pin are tested in visitedPlaces.test.tsx (Vitest)",
    ),
    ("route_view.feature", "The explanations are shown in the chosen language"): _one(
        "test_SC01_explanation_language.py"
        "::test_SC01_the_explanations_are_shown_in_the_chosen_language",
        "the API's answers; the texts on the page are tested in explanationLanguage.test.tsx"
        " (Vitest)",
    ),
    ("route_view.feature", "Every meal break suggests a local dish of the budget level"): _one(
        _R01 + "test_SC01_every_meal_break_suggests_a_local_dish_of_the_budget_level",
        "the API's dish for each break; the line on the page is a frontend test",
    ),
    (
        "route_view.feature",
        "A suggestion names a dish of the area, never a restaurant or a price",
    ): _one(
        _R01 + "test_SC01_a_suggestion_names_a_dish_of_the_area_never_a_restaurant_or_a_price",
        "the API's names and cost; the text 'Dish to try: fish sandwich' is a frontend test",
    ),
    ("route_view.feature", "No dish is suggested on two days in a row"): _one(
        _R01 + "test_SC01_no_dish_is_suggested_on_two_days_in_a_row"
    ),
    (
        "route_view.feature",
        "After an edit every day still has one lunch and one dinner, each with a dish",
    ): _one(
        _R01
        + "test_SC01_after_an_edit_every_day_still_has_one_lunch_and_one_dinner_each_with_a_dish"
    ),
    # saved_routes.feature
    ("saved_routes.feature", "Elena saves her route and opens it on her phone"): _one(
        _S04 + "test_SC04_elena_saves_her_route_and_opens_it_on_her_phone"
    ),
    ("saved_routes.feature", "Saved routes are listed with the most recently changed first"): _one(
        _S04 + "test_SC04_saved_routes_are_listed_with_the_most_recently_changed_first"
    ),
    ("saved_routes.feature", "A change from an outdated tab is rejected"): _one(
        _S04 + "test_SC04_a_change_from_an_outdated_tab_is_rejected"
    ),
    (
        "saved_routes.feature",
        "Old drafts are deleted at the next generation, saved routes are kept",
    ): _one(_S04 + "test_SC04_old_drafts_are_deleted_at_the_next_generation_saved_routes_are_kept"),
    ("saved_routes.feature", "Confirming the deletion deletes a saved route"): _one(
        _S04 + "test_SC04_confirming_the_deletion_deletes_a_saved_route",
        "the API's answer; choosing and confirming on the page is WBS-9.2",
    ),
    ("saved_routes.feature", "Confirming the deletion deletes a draft"): _one(
        _S04 + "test_SC04_confirming_the_deletion_deletes_a_draft",
        "the API's answer; choosing and confirming on the page is WBS-9.2",
    ),
    # trip_request.feature
    (
        "trip_request.feature",
        "An invalid trip request is rejected with a message for the field",
    ): _one(_T05 + "test_SC05_an_invalid_trip_request_is_rejected_with_a_message_for_the_field"),
    ("trip_request.feature", "Entered values are kept after a rejection"): _one(
        _T05 + "test_SC05_entered_values_are_kept_after_a_rejection",
        "the API's answer; the form itself is tested in WBS-3.2",
    ),
    # validation.feature
    ("validation.feature", "A visit must fit inside one opening interval"): _one(
        _V01 + "test_SC01_a_visit_must_fit_inside_one_opening_interval"
    ),
    ("validation.feature", "Unknown opening hours give a warning, not a closed visit"): _one(
        _V01 + "test_SC01_unknown_opening_hours_give_a_warning_not_a_closed_visit"
    ),
    ("validation.feature", "No place is planned on a day it is closed"): _one(
        _V01 + "test_SC01_no_place_is_planned_on_a_day_it_is_closed"
    ),
    ("validation.feature", "No day is planned beyond the daily load of the pace"): _one(
        _V01 + "test_SC01_no_day_is_planned_beyond_the_daily_load_of_the_pace"
    ),
    ("validation.feature", "Reordering a day does not increase its travel time"): _one(
        _V01 + "test_SC01_reordering_a_day_does_not_increase_its_travel_time"
    ),
    ("validation.feature", "A route over budget is repaired with free places"): _one(
        _V05 + "test_SC05_a_route_over_budget_is_repaired_with_free_places"
    ),
    ("validation.feature", "A budget that cannot be met gives a warning"): _one(
        _V05 + "test_SC05_a_budget_that_cannot_be_met_gives_a_warning",
        "the warning's code; its text is tested in warnings.test.ts (Vitest)",
    ),
    ("validation.feature", "The fee for the traveler's visitor type is used"): _one(
        _V05 + "test_SC05_the_fee_for_the_travelers_visitor_type_is_used"
    ),
    ("validation.feature", "An unknown fee makes the total a lower bound"): _one(
        _V01 + "test_SC01_an_unknown_fee_makes_the_total_a_lower_bound",
        "the cost check alone; the recalculation after a manual edit and the 'at least' text"
        " are not tested",
    ),
    (
        "validation.feature",
        "Every day has a lunch and a dinner break with the estimates of the budget level",
    ): _one(
        _V01 + "test_SC01_every_day_has_a_lunch_and_a_dinner_break"
        "_with_the_estimates_of_the_budget_level",
        "the timeline is built directly; generating the route is not tested",
    ),
    (
        "validation.feature",
        "A full day gives a visit to a day with room so that lunch is in its window",
    ): _one(
        _V01
        + "test_SC01_a_full_day_gives_a_visit_to_a_day_with_room_so_that_lunch_is_in_its_window"
    ),
    ("validation.feature", "A required place that is closed on every trip day is reported"): _one(
        _Q01 + "test_SC01_a_required_place_that_is_closed_on_every_trip_day_is_reported",
        "the warning and the place's name; its text is tested in requiredPlaceWarnings.test.tsx"
        " (Vitest)",
    ),
    (
        "validation.feature",
        "A required place that is no longer active is reported, not planned",
    ): _one(
        _Q01 + "test_SC01_a_required_place_that_is_no_longer_active_is_reported_not_planned",
        "the warning and the place's name; its text is tested in requiredPlaceWarnings.test.tsx"
        " (Vitest)",
    ),
    ("validation.feature", "A car ride counts the extra minutes"): _one(
        _V01 + "test_SC01_a_car_ride_counts_the_extra_minutes"
    ),
    ("validation.feature", "Validating a route again does not add meal breaks"): _one(
        _V01 + "test_SC01_validating_a_route_again_does_not_add_meal_breaks"
    ),
}

if __name__ == "__main__":
    raise SystemExit(main())
