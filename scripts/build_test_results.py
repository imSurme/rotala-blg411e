"""Test results of the Test Specification (WBS-11.1, #237).

Reads the JUnit XML files of the runs on the build under test (pytest, Vitest, Playwright) and
writes `docs/test/results.md`: the result of every unit module (`UNIT-##`), integration area
(`IT-##`) and automated black-box or security case (`BB-##`, `SEC-##` whose table row in
`docs/TestSpec.md` names a test as `` `file::test` ``), with the run that produced it.

    uv run pytest --junitxml=pytest.xml                                  # from the repository root
    npx vitest run --reporter=junit --outputFile=../vitest.xml           # in frontend/
    uv run python -m scripts.build_test_results --build v1.0.0 \\
        --junit RUN-01=pytest.xml --junit RUN-02=vitest.xml

Give the runs in the order they happened: a test counts with its latest result (template §4.1).
The status of an ID follows the Test Specification (§4): **Failed** if one of its tests failed or
is a known deviation (`xfail`); otherwise **Blocked** if one was skipped, with the reason;
otherwise **Passed**; **Not run** if no run has a test of it, or a test a case names is missing.
A case without a named test is run by hand: its result comes from its run file, not from here.
A long test title may be cut with an ellipsis (`file.spec.ts::the map ends…`) if only one test of
the file starts that way; such a title may also leave out its describe blocks. A scenario test may
stand without its file (`test_SC09_a_card…`), because it is always in `tests/acceptance/`. The
results give the whole path and title.
Standard library only.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from scripts.build_test_index import AREAS, ROOT, _number, integration_area, read_ids

ORDER = ("Failed", "Blocked", "Passed")  # the worst status of an ID's tests wins
_CASE_ROW = re.compile(r"^\|\s*((?:BB|SEC)-\d{2,})\s*\|")
_REF = re.compile(r"`([^`]+?::[^`]+|test_SC\d+_[\w…]+(?:\[[^`]+\])?)`")
_RESULTS_SECTION = re.compile(r"^## 4\. ", re.MULTILINE)
_CUT = re.compile(r"(.*)…(\[.*\])?")  # a title cut short, perhaps with one parameter


@dataclass(frozen=True)
class RunCase:
    run: str
    file: str  # repository path, or the name as JUnit gave it when no file matched
    name: str  # function (with class and parameters) or the test title
    status: str  # Passed, Failed, Blocked
    note: str = ""  # reason of a skip, `known deviation` of an xfail, first line of a failure
    setup: str = ""  # a run's configuration (e.g. `scripted`): a later run replaces only its own


@dataclass
class Result:
    id: str
    title: str
    status: str = "Not run"
    tests: list[RunCase] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def runs(self) -> list[str]:
        return sorted({t.run for t in self.tests}, key=_run_key)

    def count(self, status: str) -> int:
        return sum(t.status == status for t in self.tests)


def _run_key(run: str) -> tuple[int, str]:
    digits = re.sub(r"\D", "", run)
    return (int(digits) if digits else 0, run)


# --- JUnit --------------------------------------------------------------------------------------


def _python_file(root: Path, classname: str) -> str | None:
    """`tests.unit.backend.test_x.TestY` -> `tests/unit/backend/test_x.py`, if the file exists."""
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        rel = "/".join(parts[:end]) + ".py"
        if (root / rel).is_file():
            return rel
    return None


def _script_file(root: Path, classname: str) -> str | None:
    """A Vitest or Playwright file name (relative to `frontend/` or the e2e folder) -> its path."""
    name = classname.replace("\\", "/")
    while name.startswith(("../", "./")):
        name = name.removeprefix("../").removeprefix("./")
    for rel in (name, f"tests/e2e/{name}", f"frontend/{name}"):
        if (root / rel).is_file():
            return rel
    return None


def _status(case: ET.Element) -> tuple[str, str]:
    for tag in ("failure", "error"):
        element = case.find(tag)
        if element is not None:
            message = element.get("message") or (element.text or "").strip()
            return "Failed", message.splitlines()[0][:200] if message else tag
    skipped = case.find("skipped")
    if skipped is not None:
        message = skipped.get("message") or ""
        if skipped.get("type") == "pytest.xfail":
            return "Failed", f"xfail: {message or 'known deviation'}"
        return "Blocked", message or "skipped"
    return "Passed", ""


def read_junit(root: Path, run: str, path: Path, setup: str = "") -> list[RunCase]:
    """Every test case of one JUnit file, mapped to the test file it belongs to. A Playwright
    case keeps its browser project (the suite's `hostname`) in its name."""
    cases: list[RunCase] = []
    # our own runs' output, written on this machine: not untrusted input
    tree = ET.parse(path)  # noqa: S314
    for suite in tree.iter("testsuite"):
        for case in suite.findall("testcase"):
            cases.append(_case(root, run, setup, suite.get("hostname") or "", case))
    return cases


def _case(root: Path, run: str, setup: str, host: str, case: ET.Element) -> RunCase:
    classname = case.get("classname") or case.get("file") or ""
    name = case.get("name") or ""
    if "/" in classname or "\\" in classname or classname.endswith((".ts", ".tsx")):
        file = _script_file(root, classname)
    else:
        file = _python_file(root, classname)
        module = (file or "").removesuffix(".py").replace("/", ".")
        inner = classname[len(module) + 1 :] if file else ""
        name = f"{inner.replace('.', '::')}::{name}" if inner else name
    if file and file.startswith("tests/e2e/") and host and f"[{host}]" not in name:
        name = f"[{host}] {name}"  # one result per browser project
    status, note = _status(case)
    return RunCase(run, file or classname, name, status, note, setup)


# --- the cases named in the Test Specification --------------------------------------------------


def spec_cases(text: str) -> tuple[dict[str, list[str]], list[str]]:
    """Each BB or SEC case of the document with the tests its row names (none: run by hand), and
    the IDs used by more than one row. Section 4 holds results, so its rows define nothing."""
    cases: dict[str, list[str]] = {}
    repeated: list[str] = []
    for line in _RESULTS_SECTION.split(text)[0].splitlines():
        if m := _CASE_ROW.match(line.strip()):
            if m.group(1) in cases:
                repeated.append(m.group(1))
            cases[m.group(1)] = _REF.findall(line)
    return cases, repeated


def latest(cases: Iterable[RunCase]) -> list[RunCase]:
    """The last result of each test, with the runs in the order they were given (template §4.1:
    only the latest applicable result counts; earlier runs stay in §4.2 and their run files).
    Tests of one run that share a title (Vitest's `it.each`) are different tests: all count."""
    last: dict[tuple[str, str, str], list[RunCase]] = {}
    for case in cases:
        key = (case.setup, case.file, case.name)
        same = [c for c in last.pop(key, []) if c.run == case.run]
        last[key] = [*same, case]
    return [case for same in last.values() for case in same]


def _title(case: RunCase) -> str:
    return re.sub(r"^\[[^\]]*\] ", "", case.name)  # without the browser project


def _function(case: RunCase) -> str:
    """The test's title without pytest's parameters."""
    title = _title(case)
    return re.sub(r"\[.*\]$", "", title) if case.file.endswith(".py") else title


def _matches(case: RunCase, ref: str) -> bool:
    """Whether a test case is the test a reference names (`path::name`, the path's end enough;
    a scenario test by its name alone)."""
    path, separator, name = ref.partition("::")
    if separator:
        path = path.strip().lstrip("./")
        if not (case.file == path or case.file.endswith("/" + path)):
            return False
    elif not case.file.startswith("tests/acceptance/"):
        return False
    else:
        name = ref
    title = _title(case)  # a reference covers every browser project
    if cut := _CUT.fullmatch(name):
        blocks = title.split(" > ")  # Vitest: `describe > describe > test`
        start = cut.group(1).rstrip()
        if not any(" > ".join(blocks[i:]).startswith(start) for i in range(len(blocks))):
            return False
        name = _function(case) + (cut.group(2) or "")
    if name.endswith("]"):  # one parameter: `f[7]` is also pytest's `f[7-string_too_short-...]`
        return title == name or title.startswith(name[:-1] + "-")
    return title == name or title.startswith(name + "[")


def _whole_name(ref: str, found: Sequence[RunCase]) -> str:
    """The reference with the whole path and title of the one test it selects."""
    names = {f"{case.file}::{_function(case)}" for case in found}
    if len(names) != 1:
        return ref
    name = names.pop()
    parameter = re.search(r"\[[^\[]*\]$", ref) if ".py::" in name else None
    return name + (parameter.group() if parameter else "")


# --- results ------------------------------------------------------------------------------------


def _settle(result: Result) -> Result:
    if result.tests:
        result.status = next(s for s in ORDER if any(t.status == s for t in result.tests))
    return result


def collect(
    root: Path, ids: dict[str, str], spec: str, cases: Iterable[RunCase]
) -> tuple[list[Result], list[Result], list[Result], list[RunCase]]:
    """Results per UNIT ID, per IT area and per named BB/SEC case; and tests no ID claims."""
    cases = latest(cases)
    units = {path: Result(unit_id, path) for path, unit_id in ids.items()}
    titles = {area_id: title for area_id, title, _ in AREAS}
    areas = {area_id: Result(area_id, titles[area_id]) for area_id in titles}
    unclaimed: list[RunCase] = []
    for case in cases:
        if case.file in units:
            units[case.file].tests.append(case)
        elif case.file.startswith("tests/integration/") and (area := integration_area(case.file)):
            areas[area].tests.append(case)
        elif not case.file.startswith("tests/acceptance/") and not case.file.startswith(
            "tests/e2e/"
        ):
            unclaimed.append(case)
    for path, result in units.items():
        if not (root / path).is_file():
            result.status = "Removed"
            result.problems.append("the module is not in this build")
    named: list[Result] = []
    spec_ids, repeated = spec_cases(spec)
    for case_id, refs in spec_ids.items():
        result = Result(case_id, "by hand")
        titles: list[str] = []
        for ref in refs:
            found = [c for c in cases if _matches(c, ref)]
            if not found:
                result.problems.append(f"no run has `{ref}`")
            functions = {(c.file, _function(c)) for c in found}
            if "…" in ref and len(functions) > 1:
                result.problems.append(f"`{ref}` fits {len(functions)} tests")
            titles.append(_whole_name(ref, found))
            result.tests += found
        if titles:
            result.title = ", ".join(titles)
        if case_id in repeated:
            result.problems.append("the ID is used by more than one row")
        if refs or case_id in repeated:
            _settle(result)
            if result.problems and result.status == "Passed":  # a missing test is no pass
                result.status = "Not run"
            named.append(result)
    unclaimed.sort(key=lambda t: (t.file, t.name, t.setup, t.run))
    unit_results = sorted(
        (_settle(r) if r.status != "Removed" else r for r in units.values()),
        key=lambda r: _number(r.id),
    )
    return unit_results, [_settle(r) for r in areas.values()], named, unclaimed


# --- output -------------------------------------------------------------------------------------

STATUSES = ("Passed", "Failed", "Blocked", "Not run")


def _summary_row(group: str, results: Sequence[Result]) -> str:
    counted = [r for r in results if r.status != "Removed"]
    cells = [str(sum(r.status == s for r in counted)) for s in STATUSES]
    return f"| {group} | {len(counted)} | {' | '.join(cells)} |"


def _code(text: str) -> str:
    """Text inside a Markdown code span in a table cell (no HTML escaping)."""
    return " ".join(text.split()).replace("|", "\\|")


def _cell(text: str) -> str:
    """Text that stays inside one Markdown table cell without raw HTML."""
    return (
        " ".join(text.split())
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "\\|")
    )


def _note(text: str) -> str:
    """Escape a note for a table cell while keeping missing-ref code spans literal."""
    if text.startswith("no run has `") and text.endswith("`"):
        return f"no run has `{_code(text[12:-1])}`"
    return _cell(text)


def _table(results: Sequence[Result], heading: str) -> list[str]:
    lines = [
        "",
        f"## {heading}",
        "",
        "| ID | Tests of | Status | Passed | Failed | Blocked | Runs | Note |",
        "|---|---|---|---:|---:|---:|---|---|",
    ]
    for r in results:
        notes = r.problems + sorted(
            {f"{t.name}: {t.note}" for t in r.tests if t.status != "Passed"}
        )
        notes = [_note(n) for n in notes]
        lines.append(
            f"| {r.id} | `{_code(r.title)}` | {r.status} | {r.count('Passed')} | "
            f"{r.count('Failed')} | {r.count('Blocked')} | {', '.join(r.runs) or '\u2013'} | "
            f"{'; '.join(notes) or '\u2013'} |"
        )
    return lines


def render(
    build: str,
    runs: Sequence[tuple[str, str]],
    units: Sequence[Result],
    areas: Sequence[Result],
    named: Sequence[Result],
    unclaimed: Sequence[RunCase],
) -> str:
    lines = [
        "<!-- Generated by `uv run python -m scripts.build_test_results`; do not edit by hand. -->",
        "",
        "# Test results",
        "",
        f"Build: `{build}`. Runs: " + ", ".join(f"{run} (`{name}`)" for run, name in runs) + ".",
        "",
        "Each test counts with its latest result in the runs above, taken in the order they "
        "happened; a run with its own setup (after the colon) replaces only results of that "
        "setup. Each ID has the worst status of those results: Failed (a test failed, or is a "
        "known deviation marked xfail), then Blocked (a test was skipped), then Passed. Not run: "
        "no run has a test of it, or a test a case names is missing. Cases tested by hand are not "
        "listed, and a case with a part tested by hand shows only its automated part: those "
        "results are in the run files, and §4 of the Test Specification has the whole result.",
        "",
        "| Group | IDs | Passed | Failed | Blocked | Not run |",
        "|---|---:|---:|---:|---:|---:|",
        _summary_row("Unit (UNIT)", units),
        _summary_row("Integration (IT)", areas),
        _summary_row("Black box and security, automated", named),
    ]
    lines += _table(units, "Unit modules")
    lines += _table(areas, "Integration areas")
    lines += _table(named, "Automated black-box and security cases")
    if unclaimed:
        lines += ["", "## Tests no ID claims", ""]
        lines += [f"- `{t.file}::{t.name}` ({t.run}, {t.status})" for t in unclaimed]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test results of the Test Specification.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    parser.add_argument("--build", required=True, help="tag or commit the runs tested")
    parser.add_argument(
        "--junit",
        action="append",
        required=True,
        metavar="RUN-##[:SETUP]=FILE",
        help="a run's JUnit XML, in the order the runs happened",
    )
    parser.add_argument("--out", type=Path, default=None, help="default: docs/test/results.md")
    parser.add_argument("--ids", type=Path, default=None, help="default: docs/test/unit-ids.csv")
    parser.add_argument("--spec", type=Path, default=None, help="default: docs/TestSpec.md")
    args = parser.parse_args(argv)
    root: Path = args.root

    runs: list[tuple[str, str]] = []
    cases: list[RunCase] = []
    try:
        ids_file: Path = args.ids or root / "docs" / "test" / "unit-ids.csv"
        if not ids_file.is_file():
            raise ValueError(f"{ids_file} is missing: run scripts.build_test_index first")
        ids = read_ids(ids_file)
        for item in args.junit:
            label, sep, file = item.partition("=")
            run, _, setup = label.partition(":")
            if not sep or not re.fullmatch(r"RUN-\d{2,}", run):
                raise ValueError(f"--junit {item}: expected RUN-##=FILE or RUN-##:SETUP=FILE")
            runs.append((label, Path(file).name))
            found = read_junit(root, run, Path(file), setup)
            if not found:
                raise ValueError(f"{file} has no test case: the run did not finish")
            cases += found
    except (ValueError, OSError, ET.ParseError) as error:
        print(error, file=sys.stderr)
        return 1
    spec_file: Path = args.spec or root / "docs" / "TestSpec.md"
    spec = spec_file.read_text(encoding="utf-8") if spec_file.is_file() else ""
    problems = [] if spec else [f"{spec_file} is missing: no BB or SEC case is listed"]
    units, areas, named, unclaimed = collect(root, ids, spec, cases)
    out: Path = args.out or root / "docs" / "test" / "results.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render(args.build, runs, units, areas, named, unclaimed), encoding="utf-8", newline="\n"
    )
    problems += [f"{r.id}: {p}" for r in named for p in r.problems]
    problems += [f"{t.file}::{t.name} belongs to no UNIT or IT ID" for t in unclaimed]
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
