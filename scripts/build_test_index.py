"""Test index of the Test Specification (WBS-11.1, #237).

Writes three files to `docs/test/`:

- `unit-ids.csv`: the stable `UNIT-##` ID of every unit test module. A new module gets the next
  free ID with `--update-ids`; an ID is never renumbered or reused, so it keeps its meaning. Only
  the Test Specification's editor runs `--update-ids`, on `docs/test-spec`, so that two branches
  never hand out the same number.
- `unit-index.md`: every unit test module with its component (CMP-xx of the Design
  Specification), the product code it imports, the requirement IDs it names and each of its test
  functions, and the integration areas (`IT-##`) with their files.
- `requirement-matrix.md`: a summary per component; for every FR, NFR and BR of
  `docs/RequirementsSpec.md`, the unit modules, integration areas and Gherkin scenario tests linked
  to it; and the same per use case for its functional requirements.

A unit module or integration area is linked to a requirement when its files mention the ID, with
ranges such as `FR-50 to FR-53` expanded: an upper bound, since a mention does not prove that the
test checks the requirement. A scenario test is linked through the tags of the scenarios that
`scripts/check_traceability.py` maps it to.

    uv run python -m scripts.build_test_index --update-ids   # after adding a test module
    uv run python -m scripts.build_test_index --check        # exit 1 if a file is out of date

Standard library only.
"""

import argparse
import ast
import csv
import io
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.check_traceability import MAP, acceptance_tests, parse_features, trace

ROOT = Path(__file__).resolve().parent.parent

DASH = "\u2013"  # en dash: in ranges such as FR-14 to FR-17, and for an empty table cell
_ID = re.compile(r"(?<![A-Z])(NFR|FR|BR)-(\d{2,3})(?!\d)")  # IDs have two or three digits
_RANGE = re.compile(
    r"(?<![A-Z])(NFR|FR|BR)-(\d{2,3})\s*(?:(?:to|-|\u2013)\s*\1-|\u2013)(\d{2,3})(?!\d)"
)
_PREFIX_ORDER = {"BR": 0, "FR": 1, "NFR": 2}
_UNIT_ID = re.compile(r"UNIT-(\d{2,})")

# Backend packages (`backend/app/<package>`) and the Design Specification component that owns them.
PACKAGES = {
    "auth": "CMP-02",
    "admin": "CMP-02",
    "candidates": "CMP-03",
    "places": "CMP-03",
    "geo": "CMP-03",
    "generation": "CMP-04",
    "llm": "CMP-04",
    "text_edits": "CMP-04",
    "weather": "CMP-04",  # CR-16: called only by the text edits (EI-10)
    "route_engine": "CMP-05",
    "saved_routes": "CMP-06",
    "manual_edits": "CMP-06",
    "meals": "CMP-06",
    "transit": "CMP-06",
    "community": "CMP-06",  # UC-12 (#225): shown in the visit details, like meals and transit
    "models": "CMP-08",
    "db": "CMP-08",
}
# Unit test folders under tests/unit/backend/ that are named after the code they test.
_FOLDERS = {**PACKAGES, "fixtures": "CMP-04"}
# Schema modules by owner: the Design Specification names CMP-03's and CMP-04's and the shared ones
# (errors, dates); the rest follow the feature they describe.
SCHEMAS = {
    "candidate": "CMP-03",
    "place": "CMP-03",
    "trip": "CMP-04",
    "llm_route": "CMP-04",
    "llm_edit": "CMP-04",
    "text_edit": "CMP-04",
    "auth": "CMP-02",
    "admin": "CMP-02",
    "route": "CMP-05",
    "admission_pricing": "CMP-05",
    "manual_edit": "CMP-06",
    "stored_route": "CMP-06",
    "transit": "CMP-06",
    "community": "CMP-06",
}
SHARED = "Shared"
TOOLING = "Test tooling"  # tests of our own scripts: not evidence for a product requirement
TOOLING_AREAS = frozenset({"IT-12"})

# Top-level unit modules whose imports do not show what they test.
OVERRIDES = {
    "tests/unit/backend/test_trip_endpoint.py": "CMP-04",  # the endpoint, through api.routes
    "tests/unit/backend/test_migration_scripts.py": "CMP-08",  # Alembic only
    "tests/unit/backend/test_validation_errors.py": SHARED,  # API error format
    "tests/unit/backend/test_render_blueprint.py": SHARED,  # deployment configuration
    "tests/unit/backend/test_health.py": SHARED,  # health endpoint of the API entry point
    "tests/unit/backend/test_generation_checked_route.py": "CMP-04",  # generation/checked_route.py
    "tests/unit/backend/test_generation_route_inputs.py": "CMP-04",  # generation/route_inputs.py
    "tests/unit/backend/test_route.py": "CMP-05",  # the route schema the engine returns
    "tests/unit/backend/test_llm_env_isolation.py": "CMP-04",  # LLM client, in a subprocess
    "tests/unit/backend/test_text_edit_planned_fees.py": "CMP-04",  # text_edits/apply.py
    "tests/unit/backend/test_assistant_hours.py": "CMP-04",  # text_edits/service.py
    "tests/unit/backend/test_assistant_museum_card.py": "CMP-04",  # text_edits/museum_card.py
}
# Unit modules that reach their code without importing it: a subprocess, Alembic, a file, a fixture.
SOURCE_OVERRIDES = {
    "tests/unit/backend/test_llm_env_isolation.py": (
        "backend/app/core/config.py",
        "backend/app/llm/client.py",
    ),
    "tests/unit/backend/test_migration_scripts.py": ("backend/migrations/",),
    "tests/unit/backend/test_health.py": ("backend/app/api/routes/health.py",),
    "tests/unit/backend/test_render_blueprint.py": ("render.yaml",),
    "tests/unit/frontend/apiSchema.test.ts": (
        "frontend/src/api/openapi.json",
        "frontend/src/api/schema.d.ts",
    ),
}
# Mentions that are not links: the file names a requirement that the build does not have yet.
IGNORED_MENTIONS = {
    ("tests/unit/backend/auth/test_protected_endpoints.py", "FR-67"),  # "when FR-67 is built"
}

# Integration areas of Test Specification §2.2: (ID, title, path prefixes under tests/integration/).
AREAS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("IT-01", "Accounts and access", ("backend/auth/",)),
    (
        "IT-02",
        "Administration",
        ("backend/test_admin_places_api.py", "backend/test_llm_usage_api.py"),
    ),
    ("IT-03", "Candidates and place search", ("backend/test_candidates.py", "backend/places/")),
    (
        "IT-04",
        "Trip request and generation",
        ("backend/generation/", "backend/test_trip_request_api.py", "backend/test_llm_call_log.py"),
    ),
    (
        "IT-05",
        "Text edits",
        ("backend/text_edits/", "backend/test_admission_pricing_text_edits.py"),  # second: CR-16
    ),
    (
        "IT-06",
        "Route engine with SQL",
        (
            "backend/route_engine/",
            "backend/test_admission_pricing_api.py",
            "backend/test_museum_card_routes.py",
            "backend/test_car_ride_minutes.py",
            "backend/test_configured_straight_line.py",
        ),
    ),
    ("IT-07", "Manual edits", ("backend/manual_edits/",)),
    ("IT-08", "Saved routes", ("backend/saved_routes/",)),
    (
        "IT-09",
        "Place loading",
        ("backend/test_load_places.py", "backend/test_category_defaults.py"),
    ),
    ("IT-10", "Schema and migrations", ("backend/test_schema_", "backend/test_migrations.py")),
    ("IT-11", "Health check and Compose", ("backend/test_health_db.py", "compose/")),
    ("IT-12", "PDF export", ("scripts/test_export_pdf_cli.py",)),
    ("IT-13", "Place reviews", ("backend/test_reviews_api.py",)),  # UC-12 (#225)
)


@dataclass(frozen=True)
class Requirement:
    id: str
    priority: str  # MoSCoW for FRs; empty for NFRs and BRs


@dataclass(frozen=True)
class UseCase:
    id: str
    name: str
    requirements: tuple[str, ...]


@dataclass(frozen=True)
class UnitModule:
    id: str  # empty while the module has no UNIT ID yet
    path: str
    component: str
    sources: tuple[str, ...]  # the product code it imports: modules, or packages with a slash
    tests: tuple[str, ...]
    requirements: tuple[str, ...]


@dataclass(frozen=True)
class MatrixRow:
    requirement: Requirement
    unit: tuple[str, ...]
    integration: tuple[str, ...]
    scenarios: tuple[str, ...]

    @property
    def links(self) -> int:
        return len(self.unit) + len(self.integration) + len(self.scenarios)


@dataclass(frozen=True)
class Index:
    units: tuple[UnitModule, ...]
    areas: dict[str, tuple[tuple[str, int], ...]]  # IT ID -> (file, test functions)
    unassigned: tuple[str, ...]  # integration files in no area
    matrix: dict[str, MatrixRow]
    use_cases: tuple[UseCase, ...]


# --- requirements -------------------------------------------------------------------------------


def _key(req_id: str) -> tuple[int, int]:
    prefix, number = req_id.split("-")
    return _PREFIX_ORDER[prefix], int(number)


def expand_ids(text: str) -> list[str]:
    """Every FR, NFR and BR ID the text names, with ranges expanded, sorted and without repeats."""
    found: set[str] = set()
    for prefix, start, end in _RANGE.findall(text):
        low, high = int(start), int(end)
        if low <= high:
            found.update(f"{prefix}-{n:0{len(start)}}" for n in range(low, high + 1))
    found.update(f"{prefix}-{number}" for prefix, number in _ID.findall(text))
    return sorted(found, key=_key)


def parse_requirements(spec: str) -> list[Requirement]:
    """The FRs and NFRs of the requirement tables and the BRs of the rule list, in order."""
    reqs: list[Requirement] = []
    for line in spec.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| FR-") and len(cells) >= 5:
            reqs.append(Requirement(cells[0], cells[4]))
        elif line.startswith("| NFR-"):
            reqs.append(Requirement(cells[0], ""))
        elif m := re.match(r"- \*\*(BR-\d{2})\b", line):
            reqs.append(Requirement(m.group(1), ""))
    return reqs


def parse_use_cases(spec: str) -> list[UseCase]:
    """Each use case of §3.4 with the requirements its table relates it to."""
    cases: list[UseCase] = []
    parts = re.split(r"^#### [\d.]+ (UC-\d{2}) — (.+)$", spec, flags=re.M)
    for uc_id, name, body in zip(parts[1::3], parts[2::3], parts[3::3], strict=True):
        related = re.findall(
            r"^\| \*\*Related (?:non-)?functional requirement\(s\)\*\* \| (.*)\|$", body, re.M
        )
        cases.append(UseCase(uc_id, name.strip(), tuple(expand_ids(" ".join(related)))))
    return cases


# --- Python test modules ------------------------------------------------------------------------


def python_tests(source: str) -> list[str]:
    """Test functions of a pytest module: top-level `test_*` and the `test_*` methods of `Test*`."""
    names: list[str] = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            if node.name.startswith("test_"):
                names.append(node.name)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            names.extend(
                f"{node.name}::{item.name}"
                for item in node.body
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
                and item.name.startswith("test_")
            )
    return names


def _python_imports(source: str) -> list[tuple[str, tuple[str, ...]]]:
    """Each absolute import of a module, in source order: (module, names imported from it)."""
    found: list[tuple[str, tuple[str, ...]]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [(alias.name, ()) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.append((node.module, tuple(alias.name for alias in node.names)))
    return sorted(found, key=lambda item: _line_of(source, item[0]))


def _line_of(source: str, module: str) -> int:
    position = source.find(module)
    return position if position >= 0 else len(source)


def unit_component(path: str, source: str) -> str:
    """The component a unit test module tests: its folder, an override, else the code it imports."""
    parts = path.split("/")
    folder = parts[2]
    if folder == "frontend":
        return "CMP-01"
    if folder == "data":
        return "CMP-07"
    if folder == "scripts":
        return TOOLING
    if len(parts) > 4 and parts[3] in _FOLDERS:
        return _FOLDERS[parts[3]]
    if path in OVERRIDES:
        return OVERRIDES[path]
    owners: list[str] = []
    for module, _ in _python_imports(source):
        names = module.removeprefix("backend.").split(".")
        if names[0] != "app" or len(names) < 2:
            continue
        if names[1] == "schemas":
            owners.append(SCHEMAS.get(names[2], SHARED) if len(names) > 2 else SHARED)
        else:
            owners.append(PACKAGES.get(names[1], SHARED))
    owners = [owner for owner in owners if owner != SHARED]  # shared imports say little
    if not owners:
        return SHARED
    counts = Counter(owners)
    best = max(counts.values())
    return next(owner for owner in owners if counts[owner] == best)


# --- code under test ----------------------------------------------------------------------------

_PY_ROOTS = (
    ("backend.app", "backend/app"),
    ("app", "backend/app"),
    ("data.scripts", "data/scripts"),
    ("scripts", "scripts"),
)


def _exists(root: Path, rel: str, *, folder: bool = False) -> bool:
    """Whether the file or folder exists with exactly this letter case (Windows ignores case)."""
    path = root
    for part in rel.split("/"):
        if not path.is_dir() or part not in {child.name for child in path.iterdir()}:
            return False
        path = path / part
    return path.is_dir() if folder else path.is_file()


def _python_target(root: Path, dotted: str) -> str | None:
    """The file or package (with a trailing slash) of an import of our own code, or None."""
    for prefix, folder in _PY_ROOTS:
        if dotted == prefix or dotted.startswith(prefix + "."):
            rel = "/".join([folder, *dotted[len(prefix) :].split(".")[1:]])
            if _exists(root, f"{rel}.py"):
                return f"{rel}.py"
            if _exists(root, f"{rel}/__init__.py"):
                return f"{rel}/"
            return None
    return None


def _typescript_target(root: Path, test: str, spec: str) -> str | None:
    """The file of a relative or `@/` import inside `frontend/src/`, or None."""
    if spec.startswith("@/"):
        base = f"frontend/src/{spec[2:]}"
    elif spec.startswith("."):
        resolved = ((root / test).parent / spec).resolve()
        try:
            base = resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            return None
    else:
        return None  # a package such as vitest
    candidates = (base, f"{base}.ts", f"{base}.tsx", f"{base}/index.ts", f"{base}/index.tsx")
    for rel in candidates:
        if rel.startswith("frontend/src/") and _exists(root, rel):
            return rel
    return None


def _most_specific(paths: Iterable[str]) -> tuple[str, ...]:
    """Drops a package when one of its own modules is listed too (`backend/app/` and `main.py`)."""
    found = set(paths)
    return tuple(
        sorted(
            p
            for p in found
            if not (
                p.endswith("/")
                and p.count("/") <= 2
                and any(o.startswith(p) and o != p for o in found)
            )
        )
    )


def code_under_test(root: Path, test: str, source: str) -> tuple[str, ...]:
    """The product code a unit test module imports (template §2.4.2: the source artifact)."""
    if test in SOURCE_OVERRIDES:
        return SOURCE_OVERRIDES[test]
    found: set[str] = set()
    if test.endswith(".py"):
        for module, names in _python_imports(source):
            if not names:
                target = _python_target(root, module)
                if target:
                    found.add(target)
            for name in names:  # `from package import module` names the module
                target = _python_target(root, f"{module}.{name}") or _python_target(root, module)
                if target:
                    found.add(target)
    else:
        code, _ = _mask_typescript(source)
        for m in _TS_IMPORT.finditer(code):
            spec = source[m.start(1) + 1 : m.end(1) - 1]
            target = _typescript_target(root, test, spec)
            if target:
                found.add(target)
    return _most_specific(found)


# --- Vitest files -------------------------------------------------------------------------------

_TS_TOKEN = re.compile(
    r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`|//[^\n]*|/\*[\s\S]*?\*/"""
)
# In the masked code: `from '...'`, `import '...'` and `import('...')`, the string still blank.
_TS_IMPORT = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*('[ ]*'|"[ ]*")""")
_TS_TEST = re.compile(r"(?<![\w.$])(?:it|test)\b")
_TS_MODIFIER = re.compile(
    r"\.\s*(only|skip|todo|concurrent|sequential|fails|each|for|skipIf|runIf)\b"
)


def _mask_typescript(source: str) -> tuple[str, list[tuple[int, int]]]:
    """The source with comments blanked and string contents replaced by spaces, so that positions
    stay the same; and the (start, end) of every string literal, quotes included."""
    out = list(source)
    strings: list[tuple[int, int]] = []
    for m in _TS_TOKEN.finditer(source):
        start, end = m.span()
        if source[start] in "'\"`":
            strings.append((start, end))
            out[start + 1 : end - 1] = " " * (end - start - 2)
        else:
            out[start:end] = " " * (end - start)
    return "".join(out), strings


def _skip_space(code: str, i: int) -> int:
    while 0 <= i < len(code) and code[i].isspace():
        i += 1
    return i


def _matching(code: str, i: int, opening: str, closing: str) -> int:
    """The index after the bracket that closes the one at `i`, or -1."""
    depth = 0
    for j in range(i, len(code)):
        if code[j] == opening:
            depth += 1
        elif code[j] == closing and not (closing == ">" and code[j - 1] == "="):  # not `=>`
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def typescript_tests(source: str) -> list[str]:
    """Names of the Vitest tests in a file: `it` and `test` with their modifiers, `.each` and
    `.for` tables and `.skipIf`/`.runIf`; not in comments or strings, and not `obj.test()`."""
    code, strings = _mask_typescript(source)
    starts = {start: end for start, end in strings}
    names: list[str] = []
    for m in _TS_TEST.finditer(code):
        i = m.end()
        while modifier := _TS_MODIFIER.match(code, i):
            i = modifier.end()
            if modifier.group(1) in {"each", "for", "skipIf", "runIf"}:
                i = _skip_space(code, i)
                if i < len(code) and code[i] == "<":  # it.each<Record<string, number>>(...)
                    i = _skip_space(code, _matching(code, i, "<", ">"))
                if i < 0:
                    break
                if i < len(code) and code[i] == "`":  # it.each`table`
                    i = starts.get(i, -1)
                elif i < len(code) and code[i] == "(":
                    i = _matching(code, i, "(", ")")
                if i < 0:
                    break
        if i < 0:
            continue
        i = _skip_space(code, i)
        if i >= len(code) or code[i] != "(":
            continue
        i = _skip_space(code, i + 1)
        if i in starts:
            names.append(_unescape(source[i + 1 : starts[i] - 1]))
    return names


# --- files and IDs ------------------------------------------------------------------------------


def _python_test_files(folder: Path, *, recursive: bool = True) -> set[Path]:
    """The files pytest collects (`test_*.py` and `*_test.py`), without caches."""
    glob = folder.rglob if recursive else folder.glob
    files = {*glob("test_*.py"), *glob("*_test.py")}
    return {f for f in files if "__pycache__" not in f.parts}


def unit_paths(root: Path) -> list[str]:
    """Every unit test module, as a POSIX path relative to the repository."""
    unit = root / "tests" / "unit"
    files = _python_test_files(unit) | {*unit.rglob("*.test.ts"), *unit.rglob("*.test.tsx")}
    return sorted(p.relative_to(root).as_posix() for p in files if "node_modules" not in p.parts)


def read_ids(path: Path) -> dict[str, str]:
    """The ID file as `{module path: UNIT ID}`; empty if missing. A malformed file is an error."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        rows = list(reader)
    if header != ["id", "path"]:
        raise ValueError(f"{path.name}: the first line must be 'id,path'")
    numbers: list[int] = []
    for line, row in enumerate(rows, start=2):
        match = _UNIT_ID.fullmatch(row[0]) if len(row) == 2 else None
        if not match or not row[1]:
            raise ValueError(f"{path.name}, line {line}: expected 'UNIT-<number>,<path>'")
        numbers.append(int(match.group(1)))
    shown = [f"UNIT-{n:02}" for n in numbers]
    for values, name in ((shown, "ID"), ([row[1] for row in rows], "path")):
        repeated = sorted(v for v, count in Counter(values).items() if count > 1)
        if repeated:
            raise ValueError(f"{path.name}: {name} used more than once: {', '.join(repeated)}")
    return {module: unit_id for unit_id, module in rows}


def _number(unit_id: str) -> int:
    return int(unit_id.split("-")[1])


def assign_ids(ids: Mapping[str, str], paths: Sequence[str]) -> dict[str, str]:
    """Keeps every existing ID, removed modules included; each new module gets the next number."""
    result = dict(ids)
    next_number = max((_number(i) for i in ids.values()), default=0) + 1
    for path in paths:
        if path not in result:
            result[path] = f"UNIT-{next_number:02}"
            next_number += 1
    return result


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def integration_area(path: str) -> str | None:
    """The `IT-##` area of an integration test file, or None when no area claims it."""
    rel = path.removeprefix("tests/integration/")
    for area_id, _, prefixes in AREAS:
        if any(rel.startswith(prefix) for prefix in prefixes):
            return area_id
    return None


def scenario_requirements(root: Path) -> dict[str, set[str]]:
    """Each Gherkin scenario test (`file::function`) with the requirements tagged on the scenarios
    that `check_traceability.MAP` links it to (the project's rule: the map, never a guess)."""
    folder = root / "tests" / "acceptance"
    found: dict[str, set[str]] = {test: set() for test in acceptance_tests(folder)}
    for row in trace(parse_features(folder / "features"), set(found), MAP).rows:
        tagged = {tag[1:] for tag in row.scenario.tags if _ID.fullmatch(tag[1:])}
        for link in row.found:
            found[link.test] |= tagged
    return dict(sorted(found.items()))


def _mentions(rel: str, source: str) -> set[str]:
    return {r for r in expand_ids(source) if (rel, r) not in IGNORED_MENTIONS}


def build(root: Path, ids: Mapping[str, str]) -> Index:
    """Collects the unit modules, integration areas and the requirement matrix of a repository."""
    units: list[UnitModule] = []
    for rel in unit_paths(root):
        source = _read(root / rel)
        tests = python_tests(source) if rel.endswith(".py") else typescript_tests(source)
        units.append(
            UnitModule(
                ids.get(rel, ""),
                rel,
                unit_component(rel, source),
                code_under_test(root, rel, source),
                tuple(tests),
                tuple(sorted(_mentions(rel, source), key=_key)),
            )
        )
    units.sort(key=lambda u: (u.id == "", _number(u.id) if u.id else 0, u.path))

    areas: dict[str, list[tuple[str, int]]] = {area_id: [] for area_id, _, _ in AREAS}
    area_reqs: dict[str, set[str]] = {area_id: set() for area_id, _, _ in AREAS}
    unassigned: list[str] = []
    integration = root / "tests" / "integration"
    for rel in sorted(f.relative_to(root).as_posix() for f in _python_test_files(integration)):
        area = integration_area(rel)
        if area is None:
            unassigned.append(rel)
            continue
        source = _read(root / rel)
        areas[area].append((rel, len(python_tests(source))))
        area_reqs[area] |= _mentions(rel, source)

    scenario_reqs = scenario_requirements(root)
    spec = _read(root / "docs" / "RequirementsSpec.md")
    matrix = {
        req.id: MatrixRow(
            req,
            tuple(
                u.id or u.path for u in units if req.id in u.requirements and u.component != TOOLING
            ),
            tuple(a for a in areas if req.id in area_reqs[a] and a not in TOOLING_AREAS),
            tuple(test for test, named in scenario_reqs.items() if req.id in named),
        )
        for req in parse_requirements(spec)
    }
    return Index(
        tuple(units),
        {a: tuple(files) for a, files in areas.items()},
        tuple(unassigned),
        matrix,
        tuple(parse_use_cases(spec)),
    )


# --- output -------------------------------------------------------------------------------------


def _list(items: Iterable[str]) -> str:
    items = list(items)
    return ", ".join(items) if items else DASH


def _code_cell(sources: Sequence[str]) -> str:
    """The code under test; more than three modules of one package are shown as the package."""
    packages = Counter(s.rsplit("/", 1)[0] + "/" for s in sources if not s.endswith("/"))
    shown: list[str] = []
    for s in sources:
        package = s.rsplit("/", 1)[0] + "/"
        if not s.endswith("/") and packages[package] > 3:
            label = f"`{package}` ({packages[package]} modules)"
            if label not in shown:
                shown.append(label)
        else:
            shown.append(f"`{s}`")
    return _list(shown)


_HEADER = (
    "<!-- Generated by `uv run python -m scripts.build_test_index`; do not edit by hand. -->\n\n"
)


def render_ids(ids: Mapping[str, str]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["id", "path"])
    for path, unit_id in sorted(ids.items(), key=lambda item: _number(item[1])):
        writer.writerow([unit_id, path])
    return out.getvalue()


def render_index(index: Index) -> str:
    lines = [
        _HEADER + "# Unit test index",
        "",
        "Every unit test module with its stable ID, the component it tests, the product code it "
        "imports, its number of test functions and the requirement IDs it names (Test "
        "Specification §2.4.2). A trailing slash marks a package. Parametrized tests count once.",
        "",
        "| ID | Module | Component | Code under test | Tests | Requirements named |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {u.id or '?'} | `{u.path}` | {u.component} | {_code_cell(u.sources)} | "
        f"{len(u.tests)} | {_list(u.requirements)} |"
        for u in index.units
    ]
    lines += ["", "## Integration areas", "", "| ID | Area | File | Tests |", "|---|---|---|---|"]
    titles = {area_id: title for area_id, title, _ in AREAS}
    for area_id, files in index.areas.items():
        lines += [
            f"| {area_id} | {titles[area_id]} | `{file}` | {count} |" for file, count in files
        ]
    lines += ["", "## Test functions"]
    for u in index.units:
        lines += ["", f"### {u.id or '?'} `{u.path}`", ""]
        lines += [f"- `{name}`" for name in u.tests]
    return "\n".join(lines) + "\n"


def _components(index: Index) -> list[str]:
    order = [f"CMP-0{n}" for n in range(1, 9)] + [SHARED, TOOLING]
    lines = [
        "## By component",
        "",
        "| Component | Unit modules | Unit test functions |",
        "|---|---:|---:|",
    ]
    for component in order:
        modules = [u for u in index.units if u.component == component]
        if modules:
            tests = sum(len(u.tests) for u in modules)
            lines.append(f"| {component} | {len(modules)} | {tests} |")
    total = sum(len(u.tests) for u in index.units)
    lines.append(f"| **Total** | {len(index.units)} | {total} |")
    return lines


def render_matrix(index: Index) -> str:
    lines = [
        _HEADER + "# Requirement test matrix",
        "",
        "Which tests are linked to each requirement of the Requirements Specification. A unit "
        "module or integration area is linked when its files mention the requirement's ID, so a "
        "link is not proof that the test checks the requirement. A scenario test is linked "
        "through the tags of its scenarios in the traceability map. **none** marks a requirement "
        "without a link. "
        "Tests of our own tooling are left out, and so are the measurements, checks and procedures "
        "of Test Specification §3 (performance, security, usability).",
        "",
        *_components(index),
        "",
        "## By requirement",
        "",
        "| Requirement | Priority | Unit | Integration | Scenario tests | Links |",
        "|---|---|---|---|---|---|",
    ]
    for row in index.matrix.values():
        lines.append(
            f"| {row.requirement.id} | {row.requirement.priority or DASH} | {_list(row.unit)} | "
            f"{_list(row.integration)} | {_list(row.scenarios)} | {row.links or '**none**'} |"
        )
    lines += [
        "",
        "## By use case",
        "",
        "The functional requirements each use case relates to, and the tests linked to them. Its "
        "non-functional requirements are left out here, because most of them apply to every use "
        "case; they are in the table above.",
        "",
        "| Use case | Name | Functional requirements | Unit modules | Integration areas "
        "| Scenario tests | Without a link |",
        "|---|---|---|---:|---|---:|---|",
    ]
    for uc in index.use_cases:
        rows = [
            index.matrix[r] for r in uc.requirements if r.startswith("FR-") and r in index.matrix
        ]
        unit = {u for row in rows for u in row.unit}
        integration = sorted({a for row in rows for a in row.integration})
        scenarios = {s for row in rows for s in row.scenarios}
        missing = [row.requirement.id for row in rows if not row.links]
        lines.append(
            f"| {uc.id} | {uc.name} | {_list(row.requirement.id for row in rows)} | {len(unit)} | "
            f"{_list(integration)} | {len(scenarios)} | {_list(missing)} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test index of the Test Specification.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    parser.add_argument("--out", type=Path, default=None, help="output folder (default: docs/test)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--update-ids", action="store_true", help="give new unit test modules the next IDs"
    )
    mode.add_argument(
        "--check", action="store_true", help="exit 1 if a generated file is out of date"
    )
    args = parser.parse_args(argv)
    out: Path = args.out or args.root / "docs" / "test"

    try:
        ids = read_ids(out / "unit-ids.csv")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    paths = unit_paths(args.root)
    if args.update_ids:
        ids = assign_ids(ids, paths)
    errors = [f"{p} has no UNIT ID; run with --update-ids" for p in paths if p not in ids]
    index = build(args.root, ids)
    errors += [f"{p} is in no integration area; add it to AREAS" for p in index.unassigned]
    files = {
        "unit-ids.csv": render_ids(ids),
        "unit-index.md": render_index(index),
        "requirement-matrix.md": render_matrix(index),
    }

    if args.check:
        errors += [
            f"{name} is out of date"
            for name, text in files.items()
            if not (out / name).exists() or (out / name).read_bytes() != text.encode("utf-8")
        ]
    elif not errors:
        out.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (out / name).write_text(text, encoding="utf-8", newline="\n")

    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
