"""A developer's LLM settings never reach the tests (FR-26 #27, NFR-13; found in #204).

Importing LiteLLM loads the nearest `.env` into `os.environ`, so `Settings(_env_file=None)` saw a
developer's `LLM_ROUTE_MODELS` and keys. `tests/conftest.py` prevents it. Each test starts a new
Python process, because in this one `tests/conftest.py` has already run. All values are synthetic.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
CONFTEST = REPO / "tests" / "conftest.py"
SYNTHETIC = {
    "LLM_ROUTE_MODELS": "gemini/synthetic-model",
    "LLM_EDIT_MODELS": "gemini/synthetic-edit-model",
    "GEMINI_API_KEY": "synthetic-gemini-key",
    "GOOGLE_API_KEY": "synthetic-google-key",  # LiteLLM prefers it to GEMINI_API_KEY
    "PALM_API_KEY": "synthetic-palm-key",  # LiteLLM's last choice for Gemini
    "GROQ_API_KEY": "synthetic-groq-key",
}
# Only in the synthetic `.env`: shows whether LiteLLM loaded the file at all.
DOTENV_MARKER = "ROTALA_TEST_DOTENV_MARKER"

# What a test run does: load tests/conftest.py, then import the app (and LiteLLM with it).
# Run with `python -c`, python-dotenv looks for `.env` from the working directory upwards.
PROBE = """
import importlib.util, json, os, sys

spec = importlib.util.spec_from_file_location("root_conftest", sys.argv[1])
spec.loader.exec_module(importlib.util.module_from_spec(spec))

import app.llm.client
from app.core.config import Settings

settings = Settings(_env_file=None)
print(json.dumps({
    "environment": [name for name in os.environ if name.upper() in sys.argv[2:]],
    "route_models": settings.llm_route_models,
    "edit_models": settings.llm_edit_models,
    "has_gemini_key": settings.gemini_api_key is not None,
    "has_groq_key": settings.groq_api_key is not None,
}))
"""


def probe(cwd: Path, **env: str) -> dict[str, object]:
    """What a new test process sees, started in `cwd` with `env` as its only LLM variables."""
    # PYTHON_DOTENV_DISABLED would keep `.env` out without the fix.
    dropped = {*SYNTHETIC, DOTENV_MARKER, "PYTHON_DOTENV_DISABLED"}
    inherited = {name: value for name, value in os.environ.items() if name.upper() not in dropped}
    result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [sys.executable, "-c", PROBE, str(CONFTEST), *SYNTHETIC, DOTENV_MARKER],
        cwd=cwd,
        # DEV is LiteLLM's default mode, the one that loads `.env`; this process may have
        # inherited another one from tests/conftest.py.
        env={**inherited, "PYTHONPATH": str(REPO / "backend"), "LITELLM_MODE": "DEV", **env},
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.splitlines()[-1])


@pytest.mark.parametrize("source", ["dotenv", "shell"])
def test_llm_settings_of_the_developer_do_not_reach_the_tests(tmp_path: Path, source: str) -> None:
    if source == "dotenv":
        lines = [f"{name}={value}\n" for name, value in {**SYNTHETIC, DOTENV_MARKER: "1"}.items()]
        (tmp_path / ".env").write_text("".join(lines), encoding="utf-8")
        seen = probe(tmp_path)
    else:
        # Settings ignores the case of a name, so on Linux a lower-case variable counts too.
        shell = {**SYNTHETIC, "groq_api_key": SYNTHETIC["GROQ_API_KEY"]}
        del shell["GROQ_API_KEY"]
        seen = probe(tmp_path, **shell)

    assert seen == {
        "environment": [],
        "route_models": None,
        "edit_models": None,
        "has_gemini_key": False,
        "has_groq_key": False,
    }
