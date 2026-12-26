# Test evidence

These files belong to the [Test Specification](../TestSpec.md) (WBS-11.1, #237).

| File | Content | How it is made |
|---|---|---|
| `unit-index.md` | Every unit test module (`UNIT-##`) with the code it tests and all its test functions | `uv run python -m scripts.build_test_index` |
| `unit-ids.csv` | The ID of each module; an ID is never given twice | The same command adds new modules |
| `requirement-matrix.md` | For each requirement, the tests that name it | The same command |
| `black-box-coverage.md` | For each functional requirement, the black-box cases (`BB-##`) that check it | Written by hand, checked against the names of the tests |
| `class-coverage.md` | For every equivalence class and boundary value, the test that uses it | Written by hand from the tests; the names are checked against the runs |
| `source-structure.md` | Every module of `v1.0.0` with its classes and functions | Counted once from the source on the tag |
| `results.md` | The latest result of every `UNIT-##`, `IT-##` and automated `BB-##` and `SEC-##` on `v1.0.0` | `scripts/build_test_results.py`, from the JUnit files of the runs |
| `runs/RUN-##.md` | One report per run: date, tester, build, environment, command, result, evidence | Written by the tester |

The raw outputs (JUnit files, logs, coverage reports) are in `test-evidence-v1.0.0.zip` at the
[release `test-spec-v1.0`](https://github.com/imSurme/rotala-blg411e/releases/tag/test-spec-v1.0),
in one folder per run. Traces of the browser tests are left out, because they hold login tokens.

Run numbers: Celil 01–49, Hikmet 50–69, Mustafa 70–89, Deniz 90–99, İbrahim 100–109. A number that
is missing here was not used.
