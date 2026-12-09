"""The OpenAPI document shows the search and the three edits with their errors (WBS-7.1, #73).

Hikmet's buttons (WBS-7.2) are built from it, so each endpoint lists the answers it can give.
"""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

VISIT = "/api/v1/routes/{route_id}/visits/{place_id}"


@pytest.mark.parametrize(
    ("path", "method", "codes"),
    [
        ("/api/v1/places/search", "get", {"200", "401", "404", "422"}),
        (VISIT, "delete", {"200", "401", "404", "409", "422"}),
        (f"{VISIT}/move", "post", {"200", "401", "404", "409", "422"}),
        ("/api/v1/routes/{route_id}/visits", "post", {"200", "401", "404", "409", "422"}),
    ],
)
def test_each_endpoint_is_documented_with_its_answers(
    api_client: TestClient, path: str, method: str, codes: set[str]
) -> None:
    paths = api_client.get("/openapi.json").json()["paths"]

    assert path in paths, sorted(paths)
    operation = paths[path][method]
    assert codes <= set(operation["responses"])
    assert all(operation["responses"][code].get("description") for code in codes)
