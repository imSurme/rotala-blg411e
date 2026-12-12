"""WBS-10.2, #100: the scenario-to-test map of NFR-24's traceability check.

Each test builds a small fixture of feature files and acceptance tests in a temporary folder, so
the rules are checked apart from the real map; the last tests check the real map against the
repository.
"""

from pathlib import Path

import pytest

from scripts.check_traceability import (
    MAP,
    Link,
    Row,
    Scenario,
    acceptance_tests,
    main,
    parse_features,
    trace,
)

FEATURE = """Feature: Validation
  Every route is checked.

  @SC-01 @US-14 @FR-34
  Scenario: No place is planned on a day it is closed
    Given a museum closed on Tuesdays

  @SC-01 @FR-35
  Scenario Outline: An unknown fee makes the total a lower bound
    Given <known> TL

    Examples:
      | known |
      | 2800  |

  @SC-01 @FR-37
  Scenario: Validating a route again does not add meal breaks
    Given a route
"""

OPTIONAL = """Feature: Optional extensions

  @SC-09 @FR-70
  Scenario: A museum card is chosen when it is cheaper
    Given a museum card
"""

TESTS = '''"""Acceptance tests."""


def test_SC01_closed_day() -> None:
    pass


def test_SC01_unknown_fee() -> None:
    pass


def test_SC01_meals_again() -> None:
    pass


def test_SC01_a_detail() -> None:
    pass


def helper() -> None:
    pass
'''

FIXTURE_MAP = {
    ("validation.feature", "No place is planned on a day it is closed"): (
        Link("test_SC01_validation.py::test_SC01_closed_day"),
    ),
    ("validation.feature", "An unknown fee makes the total a lower bound"): (
        Link("test_SC01_validation.py::test_SC01_unknown_fee"),
    ),
    ("validation.feature", "Validating a route again does not add meal breaks"): (
        Link("test_SC01_validation.py::test_SC01_meals_again", partial="only rebuilt days"),
    ),
}


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path]:
    features = tmp_path / "features"
    features.mkdir()
    (features / "validation.feature").write_text(FEATURE, encoding="utf-8")
    (features / "optional_extensions.feature").write_text(OPTIONAL, encoding="utf-8")
    (tmp_path / "test_SC01_validation.py").write_text(TESTS, encoding="utf-8")
    return features, tmp_path


def by_title(rows: list[Row], title: str) -> Row:
    return next(row for row in rows if row.scenario.title == title)


def test_every_scenario_and_outline_is_read_with_its_tags(repo: tuple[Path, Path]) -> None:
    scenarios = parse_features(repo[0])

    assert [(s.feature, s.title, s.tags, s.outline) for s in scenarios] == [
        ("optional_extensions.feature", "A museum card is chosen when it is cheaper",
         ("@SC-09", "@FR-70"), False),
        ("validation.feature", "No place is planned on a day it is closed",
         ("@SC-01", "@US-14", "@FR-34"), False),
        ("validation.feature", "An unknown fee makes the total a lower bound",
         ("@SC-01", "@FR-35"), True),
        ("validation.feature", "Validating a route again does not add meal breaks",
         ("@SC-01", "@FR-37"), False),
    ]  # fmt: skip
    assert [s.optional for s in scenarios] == [True, False, False, False]


def test_only_the_test_sc_functions_are_acceptance_tests(repo: tuple[Path, Path]) -> None:
    assert acceptance_tests(repo[1]) == {
        "test_SC01_validation.py::test_SC01_closed_day",
        "test_SC01_validation.py::test_SC01_unknown_fee",
        "test_SC01_validation.py::test_SC01_meals_again",
        "test_SC01_validation.py::test_SC01_a_detail",
    }


def test_linked_partial_missing_and_optional(repo: tuple[Path, Path]) -> None:
    report = trace(parse_features(repo[0]), acceptance_tests(repo[1]), FIXTURE_MAP)

    assert by_title(report.rows, "No place is planned on a day it is closed").status == "linked"
    assert by_title(report.rows, "Validating a route again does not add meal breaks").status == (
        "partial"
    )
    card = by_title(report.rows, "A museum card is chosen when it is cheaper")
    assert card.status == "missing"
    assert card.scenario.optional


def test_removing_one_test_marks_only_its_own_scenario_missing(repo: tuple[Path, Path]) -> None:
    """All three validation scenarios share @SC-01; the link is the map, not the tag."""
    source = repo[1] / "test_SC01_validation.py"
    source.write_text(
        TESTS.replace("def test_SC01_unknown_fee() -> None:\n    pass\n", ""), encoding="utf-8"
    )

    report = trace(parse_features(repo[0]), acceptance_tests(repo[1]), FIXTURE_MAP)

    statuses = {row.scenario.title: row.status for row in report.rows}
    assert statuses == {
        "A museum card is chosen when it is cheaper": "missing",
        "No place is planned on a day it is closed": "linked",
        "An unknown fee makes the total a lower bound": "missing",
        "Validating a route again does not add meal breaks": "partial",
    }


def test_a_scenario_with_one_of_two_tests_missing_is_partial(repo: tuple[Path, Path]) -> None:
    two = {
        **FIXTURE_MAP,
        ("validation.feature", "No place is planned on a day it is closed"): (
            Link("test_SC01_validation.py::test_SC01_closed_day"),
            Link("test_SC01_validation.py::test_SC01_gone"),
        ),
    }

    report = trace(parse_features(repo[0]), acceptance_tests(repo[1]), two)

    assert by_title(report.rows, "No place is planned on a day it is closed").status == "partial"


def test_tests_that_map_to_no_scenario_are_listed_apart(repo: tuple[Path, Path]) -> None:
    report = trace(parse_features(repo[0]), acceptance_tests(repo[1]), FIXTURE_MAP)

    assert report.unmapped_tests == ["test_SC01_validation.py::test_SC01_a_detail"]


def test_a_map_entry_without_its_scenario_is_reported(repo: tuple[Path, Path]) -> None:
    stale = {**FIXTURE_MAP, ("validation.feature", "A scenario that was renamed"): ()}

    report = trace(parse_features(repo[0]), acceptance_tests(repo[1]), stale)

    assert report.stale_entries == [("validation.feature", "A scenario that was renamed")]


def test_the_report_is_a_markdown_table_with_one_row_per_scenario(
    repo: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--features", str(repo[0]), "--tests", str(repo[1])], mapping=FIXTURE_MAP)

    out = capsys.readouterr().out
    assert code == 0
    table = [line for line in out.splitlines() if line.startswith("| ")]
    assert table[0] == "| Feature | Scenario | Tags | Test | Status |"
    assert len(table) == 1 + 4  # header and one row per scenario
    assert (
        "| validation.feature | Validating a route again does not add meal breaks | @SC-01 @FR-37 "
        "| `test_SC01_validation.py::test_SC01_meals_again` | partial: only rebuilt days |"
    ) in table
    assert "| optional_extensions.feature | A museum card is chosen when it is cheaper " in out
    assert "missing (optional) |" in out
    assert "`test_SC01_validation.py::test_SC01_a_detail`" in out.split("## Tests")[1]


def test_a_stale_map_entry_fails_the_check(
    repo: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stale = {**FIXTURE_MAP, ("validation.feature", "A scenario that was renamed"): ()}

    code = main(["--features", str(repo[0]), "--tests", str(repo[1])], mapping=stale)

    assert code == 1
    assert "A scenario that was renamed" in capsys.readouterr().out


def test_a_pipe_in_a_title_does_not_break_the_table(tmp_path: Path) -> None:
    features = tmp_path / "f"
    features.mkdir()
    (features / "x.feature").write_text(
        "Feature: X\n\n  @SC-01\n  Scenario: A | B\n", encoding="utf-8"
    )
    report = trace(parse_features(features), set(), {})

    assert report.rows[0].scenario == Scenario("x.feature", "A | B", ("@SC-01",), False, False)
    assert "A \\| B" in report.markdown()


def test_a_test_linked_only_to_a_renamed_scenario_shows_as_unmapped(
    repo: tuple[Path, Path],
) -> None:
    """Review of #124: the entry is stale, and its test is listed with the unmapped tests too."""
    renamed = {
        key: links
        for key, links in FIXTURE_MAP.items()
        if key[1] != "An unknown fee makes the total a lower bound"
    }
    renamed[("validation.feature", "An unknown fee makes the total at least a lower bound")] = (
        Link("test_SC01_validation.py::test_SC01_unknown_fee"),
    )

    report = trace(parse_features(repo[0]), acceptance_tests(repo[1]), renamed)

    assert report.stale_entries == [
        ("validation.feature", "An unknown fee makes the total at least a lower bound")
    ]
    assert "test_SC01_validation.py::test_SC01_unknown_fee" in report.unmapped_tests


# --- the real map ----------------------------------------------------------------------------


def test_every_entry_of_the_real_map_names_a_scenario_of_the_feature_files() -> None:
    report = trace(parse_features(), acceptance_tests(), MAP)

    assert report.stale_entries == []


def test_every_test_of_the_real_map_exists() -> None:
    tests = acceptance_tests()

    assert [link.test for links in MAP.values() for link in links if link.test not in tests] == []
