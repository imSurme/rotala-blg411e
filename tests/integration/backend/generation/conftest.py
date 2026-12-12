"""Fixtures shared by the route generation tests (WBS-4.4 B1, #108)."""

from typing import Any

import pytest
from tests.integration.backend.generation.support import offline


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """The app's settings without an ORS key: the generation tests stay offline."""
    return offline(api_settings)
