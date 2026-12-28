"""Tests of scripts/build_test_results.py: JUnit runs to one result per test ID (WBS-11.1, #237).

The JUnit samples copy the formats that pytest 9, Vitest 5 and Playwright write.
"""

from pathlib import Path

import pytest

from scripts.build_test_results import (
    RunCase,
    collect,
    main,
    read_junit,
    spec_cases,
)


def _pytest_case(classname: str, name: str, inner: str = "") -> str:
    return f'<testcase classname="{classname}" name="{name}" time="0.1">{inner}</testcase>'


_REGISTER = "tests.integration.backend.auth.test_register"
_SEVEN = "test_register_password_of_7_or_129_characters_is_rejected"
PYTEST = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<testsuites name="pytest tests"><testsuite name="pytest">'
    + _pytest_case("tests.unit.backend.auth.test_tokens", "test_a")
    + _pytest_case("tests.unit.backend.auth.test_tokens", "test_b[7]")
    + _pytest_case("tests.unit.backend.test_trip.TestTrip", "test_c")
    + _pytest_case(
        "tests.unit.backend.test_recorded",
        "test_r[groq]",
        '<skipped type="pytest.xfail" message="known deviation" />',
    )
    + _pytest_case(_REGISTER, f"{_SEVEN}[7]")
    + _pytest_case(_REGISTER, f"{_SEVEN}[129]")
    + _pytest_case(
        "tests.integration.backend.places.test_search",
        "test_s",
        '<skipped type="pytest.skip" message="no database" />',
    )
    + _pytest_case(
        "tests.integration.backend.text_edits.test_edit",
        "test_e",
        '<failure message="assert 1 == 2">long text</failure>',
    )
    + "</testsuite></testsuites>\n"
)

_AUTH_PAGE = "../tests/unit/frontend/AuthPage.test.tsx"
VITEST = f"""<?xml version="1.0" encoding="UTF-8" ?>
<testsuites name="vitest tests" tests="2" failures="0" errors="0">
    <testsuite name="{_AUTH_PAGE}" tests="2">
        <testcase classname="{_AUTH_PAGE}" name="the form &gt; shows the error" time="0.1">
        </testcase>
        <testcase classname="{_AUTH_PAGE}" name="the form &gt; logs in" time="0.1">
            <skipped/>
        </testcase>
    </testsuite>
</testsuites>
"""

PLAYWRIGHT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites tests="1"><testsuite name="smoke.spec.ts" tests="1">
<testcase name="a visitor can open the planner" classname="smoke.spec.ts" time="1.2"></testcase>
</testsuite></testsuites>
"""

SPEC = f"""## 2.3.2

| ID | Use case and flow | Classes | Input | Expected result | Test |
|---|---|---|---|---|---|
| BB-80 | UC-01 A2 | I2 | 7 characters | 422 | `{_REGISTER.replace(".", "/")}.py::{_SEVEN}` |
| BB-81 | UC-01 E1 | none | database down | 503 | by hand: stop the database, register |
| BB-60 | UC-04 main | V1 | a route | map | `smoke.spec.ts::a visitor can open the planner` |
| BB-61 | UC-04 A1 | I1 | none | none | `auth/test_register.py::test_missing` |

| ID | Threat | Requirement | Test or tool | Pass criterion |
|---|---|---|---|---|
| SEC-01 | stolen token | NFR-10 | `tests/unit/backend/auth/test_tokens.py::test_a`, \
`test_tokens.py::test_b` | 401 |
"""

FILES = (
    "tests/unit/backend/auth/test_tokens.py",
    "tests/unit/backend/test_trip.py",
    "tests/unit/backend/test_recorded.py",
    "tests/unit/frontend/AuthPage.test.tsx",
    "tests/integration/backend/auth/test_register.py",
    "tests/integration/backend/places/test_search.py",
    "tests/integration/backend/text_edits/test_edit.py",
    "tests/e2e/smoke.spec.ts",
)


def write(root: Path, rel: str, text: str = "") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for rel in FILES:
        write(tmp_path, rel)
    write(
        tmp_path,
        "docs/test/unit-ids.csv",
        "id,path\n"
        "UNIT-01,tests/unit/backend/auth/test_tokens.py\n"
        "UNIT-02,tests/unit/backend/test_trip.py\n"
        "UNIT-03,tests/unit/backend/test_recorded.py\n"
        "UNIT-04,tests/unit/frontend/AuthPage.test.tsx\n"
        "UNIT-05,tests/unit/backend/test_removed.py\n"
        "UNIT-06,tests/unit/backend/test_not_run.py\n",
    )
    write(tmp_path, "tests/unit/backend/test_not_run.py")
    write(tmp_path, "docs/TestSpec.md", SPEC)
    write(tmp_path, "runs/pytest.xml", PYTEST)
    write(tmp_path, "runs/vitest.xml", VITEST)
    write(tmp_path, "runs/playwright.xml", PLAYWRIGHT)
    return tmp_path


def _cases(repo: Path) -> list[RunCase]:
    return (
        read_junit(repo, "RUN-01", repo / "runs/pytest.xml")
        + read_junit(repo, "RUN-02", repo / "runs/vitest.xml")
        + read_junit(repo, "RUN-03", repo / "runs/playwright.xml")
    )


def test_pytest_cases_map_to_their_file_with_class_and_parameters(repo: Path) -> None:
    cases = read_junit(repo, "RUN-01", repo / "runs/pytest.xml")

    assert cases[1] == RunCase(
        "RUN-01", "tests/unit/backend/auth/test_tokens.py", "test_b[7]", "Passed"
    )
    assert (cases[2].file, cases[2].name) == ("tests/unit/backend/test_trip.py", "TestTrip::test_c")


def test_an_xfail_is_failed_a_skip_is_blocked_and_a_failure_keeps_its_message(
    repo: Path,
) -> None:
    by_name = {c.name: c for c in read_junit(repo, "RUN-01", repo / "runs/pytest.xml")}

    assert (by_name["test_r[groq]"].status, by_name["test_r[groq]"].note) == (
        "Failed",
        "xfail: known deviation",
    )
    assert (by_name["test_s"].status, by_name["test_s"].note) == ("Blocked", "no database")
    assert (by_name["test_e"].status, by_name["test_e"].note) == ("Failed", "assert 1 == 2")


def test_vitest_and_playwright_cases_map_to_their_files(repo: Path) -> None:
    vitest = read_junit(repo, "RUN-02", repo / "runs/vitest.xml")
    playwright = read_junit(repo, "RUN-03", repo / "runs/playwright.xml")

    assert [(c.file, c.name, c.status) for c in vitest] == [
        ("tests/unit/frontend/AuthPage.test.tsx", "the form > shows the error", "Passed"),
        ("tests/unit/frontend/AuthPage.test.tsx", "the form > logs in", "Blocked"),
    ]
    assert playwright[0].file == "tests/e2e/smoke.spec.ts"


def test_the_document_names_the_tests_of_each_case_or_none_for_a_manual_one() -> None:
    cases, repeated = spec_cases(SPEC)

    assert repeated == []

    assert cases["BB-80"] == [
        "tests/integration/backend/auth/test_register.py::"
        "test_register_password_of_7_or_129_characters_is_rejected"
    ]
    assert cases["BB-81"] == []
    assert cases["SEC-01"] == [
        "tests/unit/backend/auth/test_tokens.py::test_a",
        "test_tokens.py::test_b",
    ]


def test_each_id_gets_the_worst_status_of_its_tests(repo: Path) -> None:
    ids = {
        line.split(",")[1]: line.split(",")[0]
        for line in (repo / "docs/test/unit-ids.csv").read_text().splitlines()[1:]
    }
    units, areas, named, unclaimed = collect(repo, ids, SPEC, _cases(repo))

    assert [(r.id, r.status) for r in units] == [
        ("UNIT-01", "Passed"),
        ("UNIT-02", "Passed"),
        ("UNIT-03", "Failed"),
        ("UNIT-04", "Blocked"),
        ("UNIT-05", "Removed"),
        ("UNIT-06", "Not run"),
    ]
    status = {r.id: r.status for r in areas}
    assert (status["IT-01"], status["IT-03"], status["IT-05"], status["IT-02"]) == (
        "Passed",
        "Blocked",
        "Failed",
        "Not run",
    )
    named_status = {r.id: (r.status, r.count("Passed"), r.problems) for r in named}
    # both parameters of BB-80's test count; a manual case (BB-81) is not listed
    assert named_status == {
        "BB-80": ("Passed", 2, []),
        "BB-60": ("Passed", 1, []),
        "BB-61": ("Not run", 0, ["no run has `auth/test_register.py::test_missing`"]),
        "SEC-01": ("Passed", 2, []),
    }
    assert unclaimed == []


def test_main_writes_the_results_and_reports_a_named_test_that_did_not_run(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--root",
            str(repo),
            "--build",
            "v1.0.0",
            "--junit",
            f"RUN-01={repo / 'runs/pytest.xml'}",
            "--junit",
            f"RUN-02={repo / 'runs/vitest.xml'}",
            "--junit",
            f"RUN-03={repo / 'runs/playwright.xml'}",
        ]
    )

    assert code == 1
    assert "BB-61: no run has" in capsys.readouterr().err
    text = (repo / "docs/test/results.md").read_bytes().decode("utf-8")
    assert "\r\n" not in text
    assert "Build: `v1.0.0`. Runs: RUN-01 (`pytest.xml`), RUN-02 (`vitest.xml`)" in text
    assert "| Unit (UNIT) | 5 | 2 | 1 | 1 | 1 |" in text
    assert "| Integration (IT) | 13 | 1 | 1 | 1 | 10 |" in text
    assert "| Black box and security, automated | 4 | 3 | 0 | 0 | 1 |" in text
    assert (
        "| UNIT-03 | `tests/unit/backend/test_recorded.py` | Failed | 0 | 1 | 0 | RUN-01 |" in text
    )
    assert "test_r[groq]: xfail: known deviation" in text


def test_a_test_outside_every_id_is_reported(repo: Path) -> None:
    write(repo, "tests/unit/backend/test_new.py")
    case = RunCase("RUN-01", "tests/unit/backend/test_new.py", "test_n", "Passed")

    *_, unclaimed = collect(repo, {}, "", [case])

    assert unclaimed == [case]


@pytest.mark.parametrize("junit", ["RUN-01", "pytest.xml", "RUN-x=pytest.xml"])
def test_a_run_needs_an_id_and_a_file(
    repo: Path, junit: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--root", str(repo), "--build", "v1.0.0", "--junit", junit]) == 1
    assert "RUN-##=FILE" in capsys.readouterr().err


def test_without_the_id_file_nothing_is_written(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "docs/test/unit-ids.csv").unlink()
    junit = f"RUN-01={repo / 'runs/pytest.xml'}"

    assert main(["--root", str(repo), "--build", "v1.0.0", "--junit", junit]) == 1
    assert "build_test_index" in capsys.readouterr().err
    assert not (repo / "docs/test/results.md").exists()


def test_other_id_and_document_files_can_be_given(repo: Path) -> None:
    (repo / "docs/test/unit-ids.csv").rename(repo / "ids.csv")
    (repo / "docs/TestSpec.md").rename(repo / "spec.md")
    junit = f"RUN-03={repo / 'runs/playwright.xml'}"
    args = ["--root", str(repo), "--build", "abc1234", "--junit", junit]

    assert main([*args, "--ids", str(repo / "ids.csv"), "--spec", str(repo / "spec.md")]) == 1
    assert "| BB-60 | `tests/e2e/smoke.spec.ts::a visitor can open the planner` | Passed |" in (
        repo / "docs/test/results.md"
    ).read_text(encoding="utf-8")


def _run_case(run: str, status: str, name: str = "test_a") -> RunCase:
    return RunCase(run, "tests/unit/backend/auth/test_tokens.py", name, status)


def test_only_the_latest_result_of_a_test_counts(repo: Path) -> None:
    ids = {"tests/unit/backend/auth/test_tokens.py": "UNIT-01"}
    retest = [_run_case("RUN-01", "Failed"), _run_case("RUN-05", "Passed")]

    units, *_ = collect(repo, ids, "", retest)

    assert (units[0].status, units[0].runs) == ("Passed", ["RUN-05"])


def test_tests_of_one_run_with_the_same_title_all_count(repo: Path) -> None:
    """Vitest's `it.each` can give two tests one title: neither may hide the other's result."""
    page = "tests/unit/frontend/AuthPage.test.tsx"
    first = [RunCase("RUN-02", page, "each", status) for status in ("Failed", "Passed", "Passed")]
    again = [RunCase("RUN-03", page, "each", "Passed") for _ in range(3)]

    units, _, _, _ = collect(repo, {page: "UNIT-04"}, "", first)
    assert (units[0].status, units[0].count("Passed"), units[0].count("Failed")) == ("Failed", 2, 1)

    units, _, _, _ = collect(repo, {page: "UNIT-04"}, "", [*first, *again])
    assert (units[0].status, units[0].count("Passed"), units[0].runs) == ("Passed", 3, ["RUN-03"])


def test_a_case_with_one_test_missing_is_not_passed(repo: Path) -> None:
    spec = "| BB-01 | x | `test_tokens.py::test_a`, `test_tokens.py::test_gone` |\n"

    *_, named, _ = collect(repo, {}, spec, [_run_case("RUN-01", "Passed")])

    assert (named[0].status, named[0].problems) == (
        "Not run",
        ["no run has `test_tokens.py::test_gone`"],
    )


def test_an_id_used_by_two_rows_is_reported(repo: Path) -> None:
    spec = "| BB-01 | `test_tokens.py::test_a` |\n| BB-01 | `test_tokens.py::test_b` |\n"

    assert spec_cases(spec)[1] == ["BB-01"]
    *_, named, _ = collect(repo, {}, spec, [_run_case("RUN-01", "Passed", "test_b")])
    assert "the ID is used by more than one row" in named[0].problems


def test_the_result_rows_of_section_4_are_no_second_definition(repo: Path) -> None:
    cases = [RunCase("RUN-01", "tests/unit/backend/auth/test_tokens.py", "test_a", "Passed")]
    spec = (
        "| SEC-01 | `test_tokens.py::test_a` |\n\n## 4. Test Results\n\n"
        "| SEC-01 | criterion met | Passed |\n"
    )

    *_, named, _ = collect(repo, {}, spec, cases)

    assert [(r.id, r.status, r.problems) for r in named] == [("SEC-01", "Passed", [])]


def test_a_junit_file_without_test_cases_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = write(repo, "runs/empty.xml", '<testsuites errors="1"></testsuites>')

    assert main(["--root", str(repo), "--build", "v1", "--junit", f"RUN-01={empty}"]) == 1
    assert "no test case" in capsys.readouterr().err
    assert not (repo / "docs/test/results.md").exists()


def test_a_note_with_a_pipe_or_line_break_stays_in_its_cell() -> None:
    from scripts.build_test_results import _cell

    assert _cell("assert a | b\n  == c") == "assert a \\| b == c"


def test_a_reference_with_a_parameter_selects_only_that_parameter() -> None:
    from scripts.build_test_results import _matches

    path = "tests/integration/backend/auth/test_register.py"
    seven = RunCase("RUN-01", path, "test_len[7-string_too_short-too short]", "Passed")
    long = RunCase("RUN-01", path, "test_len[129-string_too_long-too long]", "Passed")
    ref = "auth/test_register.py::test_len[7]"

    assert (_matches(seven, ref), _matches(long, ref)) == (True, False)
    assert _matches(long, "auth/test_register.py::test_len")


def test_a_title_shortened_with_an_ellipsis_selects_the_test_that_starts_with_it(
    repo: Path,
) -> None:
    path = "tests/unit/frontend/AuthPage.test.tsx"
    cases = [
        RunCase("RUN-02", path, "AuthPage > logs in with a long, long title", "Passed"),
        RunCase("RUN-02", path, "AuthPage > logs out", "Failed"),
    ]
    spec = "| BB-01 | `AuthPage.test.tsx::AuthPage > logs in…` |\n"

    *_, named, _ = collect(repo, {}, spec, cases)

    assert (named[0].status, len(named[0].tests)) == ("Passed", 1)


def test_a_shortened_title_may_leave_out_its_describe_blocks(repo: Path) -> None:
    path = "tests/unit/frontend/AuthPage.test.tsx"
    cases = [
        RunCase("RUN-02", path, "AuthPage > the form > shows the error of the API", "Passed"),
        RunCase("RUN-02", path, "AuthPage > the form > shows nothing", "Failed"),
        RunCase("RUN-02", path, "AuthPage > after a login > shows the error of the page", "Passed"),
    ]

    def named(ref: str) -> tuple[str, list[str]]:
        *_, results, _ = collect(repo, {}, f"| BB-01 | `AuthPage.test.tsx::{ref}` |\n", cases)
        return results[0].status, results[0].problems

    assert named("shows the error of the A…") == ("Passed", [])
    assert named("the form > shows the error…") == ("Passed", [])
    assert named("shows the error…") == (
        "Not run",
        ["`AuthPage.test.tsx::shows the error…` fits 2 tests"],
    )
    assert named("the error of the A…")[0] == "Not run"  # a title is cut only at its end


def test_a_shortened_title_that_fits_two_tests_is_reported(repo: Path) -> None:
    path = "tests/e2e/smoke.spec.ts"
    cases = [
        RunCase("RUN-03", path, "[phone-360] the map zooms in", "Passed"),
        RunCase("RUN-03", path, "[desktop-1920] the map zooms in", "Passed"),
    ]
    spec = "| BB-01 | `smoke.spec.ts::the map…` |\n"

    *_, named, _ = collect(repo, {}, spec, cases)
    assert (named[0].status, named[0].problems) == ("Passed", [])  # one test in two browsers

    cases.append(RunCase("RUN-03", path, "[phone-360] the map ends at the region", "Passed"))
    *_, named, _ = collect(repo, {}, spec, cases)
    assert (named[0].status, named[0].problems) == (
        "Not run",
        ["`smoke.spec.ts::the map…` fits 2 tests"],
    )


def test_a_shortened_pytest_name_covers_every_parameter_or_the_one_it_names(repo: Path) -> None:
    path = "tests/integration/backend/auth/test_register.py"
    common = "test_register_common_password_is_rejected"
    cases = [
        RunCase("RUN-01", path, f"{common}[Password123-422]", "Passed"),
        RunCase("RUN-01", path, f"{common}[Password1234-422]", "Failed"),
        RunCase("RUN-01", path, "test_register_invalid_email_is_rejected", "Passed"),
    ]
    spec = (
        "| BB-01 | `test_register.py::test_register_common…` |\n"
        "| BB-02 | `test_register.py::test_register_common…[Password123]` |\n"
        "| BB-03 | `test_register.py::test_register…` |\n"
    )

    *_, named, _ = collect(repo, {}, spec, cases)

    assert [(r.status, len(r.tests), r.problems) for r in named] == [
        ("Failed", 2, []),
        ("Passed", 1, []),
        ("Failed", 3, ["`test_register.py::test_register…` fits 2 tests"]),
    ]


def test_a_scenario_test_is_found_by_its_name_alone(repo: Path) -> None:
    name = "test_SC09_a_museum_card_is_chosen"
    cases = [
        RunCase("RUN-01", "tests/acceptance/test_SC09_museum_card.py", name, "Passed"),
        RunCase("RUN-01", "tests/unit/scripts/test_check_traceability.py", name, "Failed"),
    ]
    spec = "| BB-28 | `test_SC09_a_museum…` |\n| BB-29 | see `test_SC09_museum_card.py` |\n"

    *_, named, _ = collect(repo, {}, spec, cases)

    assert [(r.id, r.status, len(r.tests)) for r in named] == [("BB-28", "Passed", 1)]


def test_the_results_give_the_whole_path_and_title_of_a_shortened_reference(repo: Path) -> None:
    cases = [
        RunCase(
            "RUN-01",
            "tests/acceptance/test_SC09_museum_card.py",
            "test_SC09_a_visit_without_a_price[at 19:00]",
            "Passed",
        ),
        RunCase(
            "RUN-03", "tests/e2e/smoke.spec.ts", "[phone-360] the map ends at a building", "Passed"
        ),
    ]
    spec = (
        "| BB-32 | `test_SC09_a_visit…[at 19:00]`, `smoke.spec.ts::the map ends…`, "
        "`test_tokens.py::test_gone…` |\n"
    )

    *_, named, _ = collect(repo, {}, spec, cases)

    assert named[0].title == (
        "tests/acceptance/test_SC09_museum_card.py::test_SC09_a_visit_without_a_price[at 19:00], "
        "tests/e2e/smoke.spec.ts::the map ends at a building, test_tokens.py::test_gone…"
    )


PROJECTS = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites><testsuite name="smoke.spec.ts" hostname="phone-360">
<testcase name="a visitor can open the planner" classname="smoke.spec.ts">
<failure message="x"/></testcase>
</testsuite><testsuite name="smoke.spec.ts" hostname="desktop-1920">
<testcase name="a visitor can open the planner" classname="smoke.spec.ts"></testcase>
</testsuite></testsuites>
"""


def test_each_browser_project_keeps_its_own_result(repo: Path) -> None:
    path = write(repo, "runs/projects.xml", PROJECTS)
    cases = read_junit(repo, "RUN-50", path)
    spec = "| BB-60 | `smoke.spec.ts::a visitor can open the planner` |\n"

    *_, named, _ = collect(repo, {}, spec, cases)

    assert [c.name for c in cases] == [
        "[phone-360] a visitor can open the planner",
        "[desktop-1920] a visitor can open the planner",
    ]
    assert (named[0].status, named[0].count("Failed")) == ("Failed", 1)


def test_a_run_with_another_setup_does_not_replace_a_result(repo: Path) -> None:
    compose = RunCase("RUN-50", "tests/e2e/smoke.spec.ts", "t", "Failed", setup="compose")
    scripted = RunCase("RUN-51", "tests/e2e/smoke.spec.ts", "t", "Passed", setup="scripted")
    spec = "| BB-60 | `smoke.spec.ts::t` |\n"

    *_, named, _ = collect(repo, {}, spec, [compose, scripted])

    assert named[0].status == "Failed"


def test_a_repeated_id_is_reported_when_its_last_row_is_manual(repo: Path) -> None:
    spec = "| BB-01 | `test_tokens.py::test_a` |\n| BB-01 | by hand |\n"

    *_, named, _ = collect(repo, {}, spec, [])

    assert "the ID is used by more than one row" in named[0].problems


def test_markdown_cells_escape_angle_brackets_and_title_pipes() -> None:
    from scripts.build_test_results import Result, render

    failing = RunCase(
        "RUN-01",
        "tests/unit/backend/test_a.py",
        "test_fail",
        "Failed",
        note="got <Response [500]> and <div>",
    )
    row = Result(
        "BB-01",
        "a | b <c>",
        "Failed",
        [failing],
        problems=["no run has `App.test.tsx::App > logs out | now`"],
    )
    text = render("v1.0.0", [("RUN-01", "pytest.xml")], [], [], [row], [])

    assert "&lt;Response [500]&gt;" in text
    assert "&lt;div&gt;" in text
    assert "`a \\| b <c>`" in text
    assert "no run has `App.test.tsx::App > logs out \\| now`" in text


def test_unclaimed_tests_are_sorted_deterministically(repo: Path) -> None:
    c1 = RunCase("RUN-02", "tests/misc/test_b.py", "test_z", "Passed")
    c2 = RunCase("RUN-01", "tests/misc/test_a.py", "test_a", "Passed")
    c3 = RunCase("RUN-01", "tests/misc/test_a.py", "test_b", "Passed")

    *_, unclaimed = collect(repo, {}, "", [c1, c3, c2])

    assert [(u.file, u.name) for u in unclaimed] == [
        ("tests/misc/test_a.py", "test_a"),
        ("tests/misc/test_a.py", "test_b"),
        ("tests/misc/test_b.py", "test_z"),
    ]


def test_script_file_strips_leading_dot_slash(repo: Path) -> None:
    from scripts.build_test_results import _script_file

    write(repo, "tests/e2e/smoke.spec.ts", "")

    assert _script_file(repo, "./smoke.spec.ts") == "tests/e2e/smoke.spec.ts"
