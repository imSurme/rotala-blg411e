"""WBS-11.1, #237: the Test Specification's index of unit test IDs, integration areas and matrix.

Each test builds a small repository in a temporary folder, so the rules are checked apart from the
real tests. The real repository is checked by `--check`, not here, so that a new test file of a
teammate does not fail this suite.
"""

from pathlib import Path

import pytest

from scripts.build_test_index import (
    UnitModule,
    assign_ids,
    build,
    code_under_test,
    expand_ids,
    integration_area,
    main,
    parse_requirements,
    parse_use_cases,
    python_tests,
    read_ids,
    typescript_tests,
    unit_component,
)

RS = """# Requirements

| Requirement ID | Task | Deliverable | Functional requirement | Priority | Verification | Source |
|---|---|---|---|---|---|---|
| FR-08 | T-02 | D-03 | The system **shall** register. | Must | Tests | Plan |
| FR-09 | T-02 | D-03 | The system **shall** check e-mails. | Should | Tests | Plan |
| FR-10 | T-02 | D-03 | The system **shall** keep a role. | Could | Tests | Plan |

| Requirement ID | Attribute | Non-functional requirement | Applies to | Verification | Source |
|---|---|---|---|---|---|
| NFR-07 | Security | Passwords **shall** be hashed. | API | Test | Plan |

- **BR-01 Fee lookup.** The fee of a visit is the place's fee.

#### 3.4.2 UC-01 — Register an account

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Related functional requirement(s)** | FR-08 to FR-09; FR-10 through UC-08 |
| **Related non-functional requirement(s)** | NFR-07 |
"""


def write(root: Path, rel: str, text: str = "") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    write(tmp_path, "docs/RequirementsSpec.md", RS)
    write(
        tmp_path,
        "tests/unit/backend/auth/test_tokens.py",
        '"""Tokens (FR-08, NFR-07)."""\n\ndef test_a():\n    pass\n\ndef helper():\n    pass\n',
    )
    write(
        tmp_path,
        "tests/unit/backend/test_trip.py",
        "from app.generation import x\nfrom app.generation.y import z\n"
        "from app.models import Place\n\n"
        "class TestTrip:\n    def test_b(self):\n        pass\n\n"
        "    async def test_c(self):\n        pass\n",
    )
    write(
        tmp_path,
        "tests/unit/frontend/Form.test.tsx",
        "import { F } from '@/trip/Form'\nimport { render } from '@testing-library/react'\n"
        "it('sends the form (FR-09)', () => {})\n",
    )
    for code in (
        "backend/app/generation/__init__.py",
        "backend/app/generation/y.py",
        "backend/app/models/__init__.py",
        "frontend/src/trip/Form.tsx",
    ):
        write(tmp_path, code)
    write(tmp_path, "tests/unit/data/load_test.py", "def test_d():\n    pass\n")
    write(
        tmp_path,
        "tests/integration/backend/auth/test_login.py",
        "def test_e():  # FR-08\n    pass\n",
    )
    write(tmp_path, "tests/integration/backend/test_schema_rules.py", "def test_f():\n    pass\n")
    write(
        tmp_path,
        "tests/acceptance/test_SC01_accounts.py",
        "def test_SC01_register():  # FR-08\n    pass\n\n"
        "def test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler():\n    pass\n",
    )
    write(
        tmp_path,
        "tests/acceptance/features/accounts.feature",
        "Feature: Accounts\n\n  @SC-01 @FR-08 @FR-09\n"
        "  Scenario: A guest registers and is logged in as a traveler\n    Given a guest\n",
    )
    write(
        tmp_path,
        "tests/unit/scripts/test_tool.py",
        '"""Parses FR-10."""\n\ndef test_t():\n    pass\n',
    )
    return tmp_path


# --- requirement IDs ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Implements FR-07.", ["FR-07"]),
        ("FR-50 to FR-53", ["FR-50", "FR-51", "FR-52", "FR-53"]),
        ("FR-14\u2013FR-17", ["FR-14", "FR-15", "FR-16", "FR-17"]),
        ("NFR-18 to NFR-21 and BR-01", ["BR-01", "NFR-18", "NFR-19", "NFR-20", "NFR-21"]),
        ("FR-08, FR-08 and FR-9", ["FR-08"]),
        ("FR-12 to NFR-14", ["FR-12", "NFR-14"]),
        ("UC-03 and CMP-05 are not requirements", []),
    ],
)
def test_requirement_ids_are_expanded_and_deduplicated(text: str, expected: list[str]) -> None:
    assert expand_ids(text) == expected


def test_a_reversed_range_keeps_only_its_ends() -> None:
    assert expand_ids("FR-20 to FR-18") == ["FR-18", "FR-20"]


def test_requirements_are_read_with_their_priority(repo: Path) -> None:
    reqs = parse_requirements((repo / "docs/RequirementsSpec.md").read_text(encoding="utf-8"))

    assert [(r.id, r.priority) for r in reqs] == [
        ("FR-08", "Must"),
        ("FR-09", "Should"),
        ("FR-10", "Could"),
        ("NFR-07", ""),
        ("BR-01", ""),
    ]


def test_use_cases_list_their_functional_and_non_functional_requirements(repo: Path) -> None:
    ucs = parse_use_cases((repo / "docs/RequirementsSpec.md").read_text(encoding="utf-8"))

    assert len(ucs) == 1
    assert ucs[0].id == "UC-01"
    assert ucs[0].name == "Register an account"
    assert ucs[0].requirements == ("FR-08", "FR-09", "FR-10", "NFR-07")


# --- test discovery -----------------------------------------------------------------------------


def test_python_tests_are_functions_and_methods_named_test(repo: Path) -> None:
    src = (repo / "tests/unit/backend/test_trip.py").read_text(encoding="utf-8")

    assert python_tests(src) == ["TestTrip::test_b", "TestTrip::test_c"]


def test_typescript_tests_include_each_tables_and_all_quote_styles() -> None:
    src = (
        "describe('form', () => {\n"
        "  it('plain', () => {})\n"
        '  test("double", () => {})\n'
        "  it.skip(`template`, () => {})\n"
        "  it.each(['a', 'b'])(\n    'each %s (FR-18)',\n    async (x) => {},\n  )\n"
        "})\n"
    )

    assert typescript_tests(src) == ["plain", "double", "template", "each %s (FR-18)"]


def test_typescript_typed_and_chained_each_tables_are_found() -> None:
    src = (
        "it.each<TextEditResult>([a, b])('typed %s', () => {})\n"
        "it.skip.each([1])('skipped %s', () => {})\n"
        "test.only.each`\n  a | b\n`('tagged $a', () => {})\n"
    )

    assert typescript_tests(src) == ["typed %s", "skipped %s", "tagged $a"]


def test_typescript_comments_and_other_calls_are_not_tests() -> None:
    src = (
        "// it('commented out', () => {})\n"
        "/* test('in a block', () => {}) */\n"
        "regex.test('abc')\n"
        "it('keeps // inside its name', () => {})\n"
    )

    assert typescript_tests(src) == ["keeps // inside its name"]


@pytest.mark.parametrize(
    ("rel", "imports", "expected"),
    [
        ("tests/unit/frontend/Form.test.tsx", "", "CMP-01"),
        ("tests/unit/data/load_test.py", "", "CMP-07"),
        ("tests/unit/scripts/test_x.py", "", "Test tooling"),
        ("tests/unit/backend/auth/test_x.py", "", "CMP-02"),
        ("tests/unit/backend/route_engine/test_x.py", "", "CMP-05"),
        ("tests/unit/backend/saved_routes/test_x.py", "", "CMP-06"),
        ("tests/unit/backend/weather/test_x.py", "", "CMP-04"),
        ("tests/unit/backend/test_x.py", "from app.text_edits import a\n", "CMP-04"),
        ("tests/unit/backend/test_x.py", "from backend.app.places import a\n", "CMP-03"),
        ("tests/unit/backend/test_x.py", "import app.models\nimport app.db\n", "CMP-08"),
        ("tests/unit/backend/test_x.py", "from app.core.config import s\n", "Shared"),
        (
            "tests/unit/backend/test_x.py",
            "from app.core import c\nfrom app.schemas.trip import T\n",
            "CMP-04",
        ),
        ("tests/unit/backend/test_x.py", "from app.community.service import a\n", "CMP-06"),
        ("tests/unit/backend/test_x.py", "from app.schemas.community import R\n", "CMP-06"),
        (
            "tests/unit/backend/test_assistant_hours.py",
            "from app.route_engine.hours import H\nfrom app.text_edits.service import f\n",
            "CMP-04",
        ),
        (
            "tests/unit/backend/test_assistant_museum_card.py",
            "from app.route_engine.a import x\nfrom app.route_engine.b import y\n"
            "from app.text_edits.museum_card import f\n",
            "CMP-04",
        ),
        ("tests/unit/backend/test_x.py", "from app.schemas.errors import E\n", "Shared"),
        ("tests/unit/backend/test_x.py", "from app.schemas import X\n", "Shared"),
        ("tests/unit/backend/test_trip_endpoint.py", "from app.db.session import s\n", "CMP-04"),
        (
            "tests/unit/backend/test_generation_route_inputs.py",
            "from app.route_engine.a import x\nfrom app.route_engine.b import y\n",
            "CMP-04",
        ),
        (
            "tests/unit/backend/test_generation_checked_route.py",
            "from app.route_engine.a import x\n",
            "CMP-04",
        ),
        ("tests/unit/backend/test_route.py", "from app.schemas.llm_route import R\n", "CMP-05"),
        ("tests/unit/backend/test_x.py", "import json\n", "Shared"),
    ],
)
def test_unit_modules_map_to_components(rel: str, imports: str, expected: str) -> None:
    assert unit_component(rel, imports) == expected


def test_a_tie_between_components_goes_to_the_first_import() -> None:
    src = "from app.places import a\nfrom app.auth import b\n"

    assert unit_component("tests/unit/backend/test_x.py", src) == "CMP-03"


@pytest.mark.parametrize(
    ("test", "source", "expected"),
    [
        (
            "tests/unit/backend/test_x.py",
            "from app.generation.y import z\n",
            ["backend/app/generation/y.py"],
        ),
        ("tests/unit/backend/test_x.py", "import app.models\n", ["backend/app/models/"]),
        (
            "tests/unit/backend/test_x.py",
            "from app.generation import y, x\n",
            ["backend/app/generation/", "backend/app/generation/y.py"],
        ),
        (
            "tests/unit/backend/test_x.py",
            "from backend.app.generation.y import z\n",
            ["backend/app/generation/y.py"],
        ),
        ("tests/unit/backend/test_x.py", "from app.missing import z\nimport json\n", []),
        (
            "tests/unit/data/test_x.py",
            "from data.scripts.load import f\n",
            ["data/scripts/load.py"],
        ),
        ("tests/unit/scripts/test_x.py", "from scripts import tool\n", ["scripts/tool.py"]),
        (
            "tests/unit/frontend/a.test.ts",
            "import { f } from '@/trip/Form'\n",
            ["frontend/src/trip/Form.tsx"],
        ),
        (
            "tests/unit/frontend/a.test.ts",
            "import x from '../../../frontend/src/api/http'\n",
            ["frontend/src/api/http.ts"],
        ),
        ("tests/unit/frontend/a.test.ts", "import { it } from 'vitest'\n", []),
        (
            "tests/unit/frontend/a.test.ts",
            "const { App } = await import('@/trip/Form')\n",
            ["frontend/src/trip/Form.tsx"],
        ),
        (
            "tests/unit/frontend/apiSchema.test.ts",
            "",
            ["frontend/src/api/openapi.json", "frontend/src/api/schema.d.ts"],
        ),
    ],
)
def test_the_code_under_test_comes_from_the_product_imports(
    tmp_path: Path, test: str, source: str, expected: list[str]
) -> None:
    for code in (
        "backend/app/generation/__init__.py",
        "backend/app/generation/y.py",
        "backend/app/models/__init__.py",
        "data/scripts/load.py",
        "scripts/tool.py",
        "frontend/src/trip/Form.tsx",
        "frontend/src/api/http.ts",
    ):
        write(tmp_path, code)

    assert list(code_under_test(tmp_path, test, source)) == expected


@pytest.mark.parametrize(
    ("rel", "expected"),
    [
        ("tests/integration/backend/auth/test_login.py", "IT-01"),
        ("tests/integration/backend/test_llm_usage_api.py", "IT-02"),
        ("tests/integration/backend/places/test_search.py", "IT-03"),
        ("tests/integration/backend/test_llm_call_log.py", "IT-04"),
        ("tests/integration/backend/text_edits/test_x.py", "IT-05"),
        ("tests/integration/backend/test_admission_pricing_text_edits.py", "IT-05"),
        ("tests/integration/backend/test_car_ride_minutes.py", "IT-06"),
        ("tests/integration/backend/test_museum_card_routes.py", "IT-06"),
        ("tests/integration/backend/manual_edits/test_x.py", "IT-07"),
        ("tests/integration/backend/saved_routes/test_x.py", "IT-08"),
        ("tests/integration/backend/test_category_defaults.py", "IT-09"),
        ("tests/integration/backend/test_schema_queries.py", "IT-10"),
        ("tests/integration/compose/test_compose_web.py", "IT-11"),
        ("tests/integration/scripts/test_export_pdf_cli.py", "IT-12"),
        ("tests/integration/backend/test_reviews_api.py", "IT-13"),
        ("tests/integration/backend/test_something_new.py", None),
    ],
)
def test_integration_files_map_to_their_area(rel: str, expected: str | None) -> None:
    assert integration_area(rel) == expected


# --- stable unit test IDs ------------------------------------------------------------------------


def test_new_modules_get_the_next_ids_and_old_ids_never_change(tmp_path: Path) -> None:
    ids = {"tests/unit/b.py": "UNIT-01", "tests/unit/gone.py": "UNIT-02"}

    result = assign_ids(ids, ["tests/unit/a.py", "tests/unit/b.py", "tests/unit/c.py"])

    assert result == {
        "tests/unit/b.py": "UNIT-01",
        "tests/unit/gone.py": "UNIT-02",
        "tests/unit/a.py": "UNIT-03",
        "tests/unit/c.py": "UNIT-04",
    }


def test_more_than_99_ids_get_three_digits() -> None:
    ids = {f"tests/unit/m{n:03}.py": f"UNIT-{n:02}" for n in range(1, 100)}

    assert assign_ids(ids, ["tests/unit/new.py"])["tests/unit/new.py"] == "UNIT-100"


def test_the_id_file_is_read_back_as_written(tmp_path: Path) -> None:
    path = write(tmp_path, "ids.csv", "id,path\nUNIT-01,tests/unit/b.py\nUNIT-02,tests/unit/a.py\n")

    assert read_ids(path) == {"tests/unit/b.py": "UNIT-01", "tests/unit/a.py": "UNIT-02"}
    assert read_ids(tmp_path / "missing.csv") == {}


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("UNIT-01,tests/unit/a.py\nUNIT-01,tests/unit/b.py\n", "ID used more than once: UNIT-01"),
        ("UNIT-01,tests/unit/a.py\nUNIT-02,tests/unit/a.py\n", "path used more than once"),
    ],
)
def test_a_repeated_id_or_path_in_the_id_file_is_an_error(
    tmp_path: Path, rows: str, message: str
) -> None:
    path = write(tmp_path, "unit-ids.csv", "id,path\n" + rows)

    with pytest.raises(ValueError, match=message):
        read_ids(path)


def test_main_refuses_an_id_file_with_a_repeated_id(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = repo / "docs/test"
    write(
        repo,
        "docs/test/unit-ids.csv",
        "id,path\nUNIT-01,tests/unit/a.py\nUNIT-01,tests/unit/b.py\n",
    )

    assert main(["--root", str(repo), "--out", str(out), "--update-ids"]) == 1
    assert "UNIT-01" in capsys.readouterr().err


# --- the generated index and matrix ---------------------------------------------------------------


def test_build_lists_every_unit_module_with_its_component_and_requirements(repo: Path) -> None:
    ids = assign_ids({}, [m for m in sorted(_unit_paths(repo))])
    index = build(repo, ids)

    modules = {m.path: m for m in index.units}
    assert modules["tests/unit/backend/auth/test_tokens.py"] == UnitModule(
        id=ids["tests/unit/backend/auth/test_tokens.py"],
        path="tests/unit/backend/auth/test_tokens.py",
        component="CMP-02",
        sources=(),
        tests=("test_a",),
        requirements=("FR-08", "NFR-07"),
    )
    assert modules["tests/unit/backend/test_trip.py"].component == "CMP-04"
    # a name imported from a package is the package; an imported module is the module
    assert modules["tests/unit/backend/test_trip.py"].sources == (
        "backend/app/generation/",
        "backend/app/generation/y.py",
        "backend/app/models/",
    )
    assert modules["tests/unit/frontend/Form.test.tsx"].sources == ("frontend/src/trip/Form.tsx",)
    assert modules["tests/unit/frontend/Form.test.tsx"].requirements == ("FR-09",)
    assert modules["tests/unit/data/load_test.py"].tests == ("test_d",)  # pytest's *_test.py


def test_the_matrix_names_unit_integration_and_scenario_tests_and_shows_gaps(repo: Path) -> None:
    ids = assign_ids({}, sorted(_unit_paths(repo)))
    index = build(repo, ids)

    row = index.matrix["FR-08"]
    assert row.unit == (ids["tests/unit/backend/auth/test_tokens.py"],)
    assert row.integration == ("IT-01",)
    # only through the scenario's tags in the traceability map, never through a test's comment
    assert row.scenarios == (
        "test_SC01_accounts.py::test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler",
    )
    assert index.matrix["FR-09"].scenarios == (
        "test_SC01_accounts.py::test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler",
    )
    # only a test of our own tooling names FR-10: that is not evidence
    assert index.matrix["FR-10"].links == 0
    assert index.unassigned == ()


def test_an_integration_file_outside_every_area_is_reported(repo: Path) -> None:
    write(repo, "tests/integration/backend/test_new.py", "def test_x():\n    pass\n")

    index = build(repo, assign_ids({}, sorted(_unit_paths(repo))))

    assert index.unassigned == ("tests/integration/backend/test_new.py",)


def test_main_writes_ids_index_and_matrix_and_check_finds_them_current(repo: Path) -> None:
    out = repo / "docs/test"

    assert main(["--root", str(repo), "--out", str(out), "--update-ids"]) == 0
    assert (out / "unit-ids.csv").read_text(encoding="utf-8").startswith("id,path\nUNIT-01,")
    index = (out / "unit-index.md").read_text(encoding="utf-8")
    assert (
        "| UNIT-01 | `tests/unit/backend/auth/test_tokens.py` | CMP-02 | \u2013 | 1 | "
        "FR-08, NFR-07 |" in index
    )
    assert "- `TestTrip::test_c`" in index
    matrix = (out / "requirement-matrix.md").read_text(encoding="utf-8")
    assert "| FR-10 | Could | \u2013 | \u2013 | \u2013 | **none** |" in matrix
    # the use case table counts the tests of its functional requirements only
    assert "| UC-01 | Register an account | FR-08, FR-09, FR-10 | 2 | IT-01 | 1 | FR-10 |" in matrix
    assert "| CMP-02 | 1 | 1 |" in matrix
    assert "| **Total** | 5 | 6 |" in matrix
    for name in ("unit-ids.csv", "unit-index.md", "requirement-matrix.md"):
        assert b"\r\n" not in (out / name).read_bytes()
    assert main(["--root", str(repo), "--out", str(out), "--check"]) == 0


def test_check_fails_when_a_file_has_windows_line_endings(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = repo / "docs/test"
    main(["--root", str(repo), "--out", str(out), "--update-ids"])
    index = out / "unit-index.md"
    index.write_bytes(index.read_bytes().replace(b"\n", b"\r\n"))

    assert main(["--root", str(repo), "--out", str(out), "--check"]) == 1
    assert "unit-index.md is out of date" in capsys.readouterr().err


def test_check_fails_when_a_module_has_no_id_or_a_file_is_out_of_date(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = repo / "docs/test"
    main(["--root", str(repo), "--out", str(out), "--update-ids"])
    write(repo, "tests/unit/data/test_new.py", "def test_x():\n    pass\n")
    write(repo, "tests/integration/backend/test_new.py", "def test_y():\n    pass\n")

    assert main(["--root", str(repo), "--out", str(out), "--check"]) == 1
    err = capsys.readouterr().err
    assert "tests/unit/data/test_new.py has no UNIT ID" in err
    assert "unit-index.md is out of date" in err
    assert "tests/integration/backend/test_new.py is in no integration area" in err


def test_without_update_ids_a_new_module_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = repo / "docs/test"

    assert main(["--root", str(repo), "--out", str(out)]) == 1
    assert "has no UNIT ID" in capsys.readouterr().err
    assert not (out / "unit-index.md").exists()


def _unit_paths(root: Path) -> list[str]:
    from scripts.build_test_index import unit_paths

    return unit_paths(root)


# --- second review: exact case, barrel files, strings, malformed ID files ------------------------


def test_an_import_resolves_only_to_a_file_with_the_same_letter_case(tmp_path: Path) -> None:
    write(tmp_path, "backend/app/models/__init__.py")
    write(tmp_path, "backend/app/models/route.py")

    # `Route` is a class of the package, not the module route.py: on Windows `Route.py` would
    # be found anyway, and the index would then differ from the one CI builds on Linux.
    found = code_under_test(
        tmp_path, "tests/unit/backend/test_x.py", "from app.models import Route\n"
    )

    assert found == ("backend/app/models/",)


def test_a_folder_import_resolves_to_its_index_file(tmp_path: Path) -> None:
    write(tmp_path, "frontend/src/i18n/index.ts")

    found = code_under_test(
        tmp_path, "tests/unit/frontend/a.test.ts", "import { t } from '@/i18n'\n"
    )

    assert found == ("frontend/src/i18n/index.ts",)


def test_an_import_in_a_comment_or_string_is_not_code_under_test(tmp_path: Path) -> None:
    write(tmp_path, "frontend/src/a.ts")
    source = "// import { x } from '@/a'\nconst s = \"from '@/a'\"\n"

    assert code_under_test(tmp_path, "tests/unit/frontend/a.test.ts", source) == ()


def test_the_whole_app_package_is_dropped_when_a_module_of_it_is_listed(tmp_path: Path) -> None:
    write(tmp_path, "backend/app/__init__.py")
    write(tmp_path, "backend/app/main.py")
    source = "import app as app_package\nfrom app.main import create_app\n"

    assert code_under_test(tmp_path, "tests/unit/backend/test_app.py", source) == (
        "backend/app/main.py",
    )


def test_a_test_call_inside_a_string_literal_is_not_a_test() -> None:
    source = (
        "const s = \"it('fake in string', () => {})\"\n"
        "const t = `do it('not a test', () => {})`\n"
        "it('real', () => {})\n"
    )

    assert typescript_tests(source) == ["real"]


def test_expand_ids_supports_shorthand_en_dash_ranges() -> None:
    from scripts.build_test_index import expand_ids

    assert expand_ids("(FR-44\u201349)") == ["FR-44", "FR-45", "FR-46", "FR-47", "FR-48", "FR-49"]
    assert expand_ids("(FR-50\u201353)") == ["FR-50", "FR-51", "FR-52", "FR-53"]
    assert expand_ids("NFR-01\u201303") == ["NFR-01", "NFR-02", "NFR-03"]


def test_unclosed_generic_in_it_each_does_not_loop_or_crash() -> None:
    source = "it.each<Record<string, number\n  ('broken', () => {})\nit('real', () => {})\n"
    eof_paren = "f())('stolen', () => {})\nit.each<T("

    assert typescript_tests(source) == ["real"]
    assert typescript_tests(eof_paren) == []


def test_python_tests_ignores_helpers_named_testing() -> None:
    from scripts.build_test_index import python_tests

    source = (
        "def testing_helper(): pass\n"
        "def test_real(): pass\n"
        "class TestGroup:\n"
        "    def testing_method(self): pass\n"
        "    def test_one(self): pass\n"
    )

    assert python_tests(source) == ["test_real", "TestGroup::test_one"]


def test_typescript_tests_with_nested_types_conditions_and_line_breaks_are_found() -> None:
    source = (
        "it.each<Record<string, number>>([{ a: 1 }])('nested type %s', () => {})\n"
        "it.each<() => void>([f])('function type', () => {})\n"
        "it.each(['a)(b'])('bracket in a string %s', () => {})\n"
        "it.each([1])\n  ('on the next line %i', () => {})\n"
        "test.skipIf(isCi)('skipped on CI', () => {})\n"
        "it.runIf(true)('run if', () => {})\n"
        "it.for([1, 2])('for %i', () => {})\n"
    )

    assert typescript_tests(source) == [
        "nested type %s",
        "function type",
        "bracket in a string %s",
        "on the next line %i",
        "skipped on CI",
        "run if",
        "for %i",
    ]


def test_escaped_quotes_in_a_test_name_are_unescaped() -> None:
    source = 'it(\'the traveler\\\'s route\', () => {})\nit("a \\"quoted\\" word", () => {})\n'

    assert typescript_tests(source) == ["the traveler's route", 'a "quoted" word']


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("id,path\nUNIT-01,a.py\nUNIT-001,b.py\n", "ID used more than once: UNIT-01"),
        ("id,path\nUNIT-01,a.py\nUNIT-1,b.py\n", "line 3"),
        ("id,path\nUNIT-01,\n", "line 2"),
        ("id,path\n,a.py\n", "line 2"),
        ("id,path\nUNIT-abc,a.py\n", "line 2"),
        ("id,path\nUNIT-01,a.py,extra\n", "line 2"),
        ("unit,file\nUNIT-01,a.py\n", "first line"),
    ],
)
def test_a_malformed_id_file_is_an_error(tmp_path: Path, text: str, message: str) -> None:
    path = write(tmp_path, "unit-ids.csv", text)

    with pytest.raises(ValueError, match=message):
        read_ids(path)


def test_check_also_refuses_a_malformed_id_file(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = repo / "docs/test"
    write(repo, "docs/test/unit-ids.csv", "id,path\nUNIT-01,tests/unit/a.py\nUNIT-01,b.py\n")

    assert main(["--root", str(repo), "--out", str(out), "--check"]) == 1
    assert "UNIT-01" in capsys.readouterr().err


def test_files_named_like_pytest_collects_them_are_found_and_sorted_by_letter_case(
    repo: Path,
) -> None:
    write(repo, "tests/unit/backend/test_B.py", "def test_b():\n    pass\n")
    write(repo, "tests/unit/backend/load_test.py", "def test_l():\n    pass\n")
    write(repo, "tests/integration/backend/auth/login_test.py", "def test_l():\n    pass\n")

    paths = _unit_paths(repo)
    index = build(repo, assign_ids({}, paths))

    assert "tests/unit/backend/load_test.py" in paths
    assert paths.index("tests/unit/backend/test_B.py") < paths.index(
        "tests/unit/backend/test_trip.py"
    )
    assert ("tests/integration/backend/auth/login_test.py", 1) in index.areas["IT-01"]


def test_update_ids_keeps_the_id_of_a_removed_module(repo: Path) -> None:
    out = repo / "docs/test"
    assert main(["--root", str(repo), "--out", str(out), "--update-ids"]) == 0
    before = read_ids(out / "unit-ids.csv")
    removed = next(iter(before))
    (repo / removed).unlink()

    assert main(["--root", str(repo), "--out", str(out), "--update-ids"]) == 0
    assert read_ids(out / "unit-ids.csv") == before


def test_reading_reviews_without_login_is_linked_to_its_requirement() -> None:
    """The public endpoint list has the reviews since #225, so its test belongs to FR-67 too."""
    path = "tests/unit/backend/auth/test_protected_endpoints.py"
    units = build(Path(__file__).parents[3], {}).units

    assert {"FR-14", "FR-67"} <= set(next(u for u in units if u.path == path).requirements)


def test_more_than_three_modules_of_one_package_are_shown_as_the_package() -> None:
    from scripts.build_test_index import _code_cell

    sources = [f"backend/app/route_engine/m{n}.py" for n in range(4)] + ["backend/app/db/x.py"]

    assert _code_cell(sources) == ("`backend/app/route_engine/` (4 modules), `backend/app/db/x.py`")
