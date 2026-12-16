"""Fixtures shared by the text edit tests (WBS-6.2, #144)."""

from typing import Any

import pytest
from tests.integration.backend.generation.support import offline


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """The app's settings without an ORS key: the text edit tests stay offline (Deniz, #164)."""
    return offline(api_settings)
