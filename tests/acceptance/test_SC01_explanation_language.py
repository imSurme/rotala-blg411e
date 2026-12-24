"""Acceptance test: the CR-26 scenario of route_view.feature (FR-24, NFR-31).

The LLM is a script. The page's part, which shows the texts it gets here and the original ones
until then, is tested in explanationLanguage.test.tsx (Vitest).
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    prompt_data,
    share_sessions,
    use_llm,
)
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit

pytestmark = pytest.mark.integration

TURKISH = {
    "The palace of the Ottoman sultans.": "Osmanlı padişahlarının sarayı.",
    "A medieval tower with a wide view.": "Geniş manzaralı bir ortaçağ kulesi.",
}


def test_SC01_the_explanations_are_shown_in_the_chosen_language(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    # Given Elena's route was planned in English, with an explanation for each visit
    elena = make_user("elena@example.com")
    headers = {"Authorization": f"Bearer {issue_token(elena.id, datetime.now(UTC))}"}
    stops = [
        visit(add_place(db_session, f"Place {n}"), explanation=text)
        for n, text in enumerate(TURKISH)
    ]
    route = store_route(db_session, elena, [stops], title="Trip")
    url = f"/api/v1/routes/{route.id}"
    share_sessions(api_app, db_session)
    llm = ScriptedLLM(
        lambda messages: json.dumps(
            {
                "translations": [
                    {"id": item["id"], "text": TURKISH[item["text"]]}
                    for item in prompt_data(messages)["explanations"]
                ]
            }
        )
    )
    use_llm(api_app, llm)
    before = api_client.get(url, headers=headers).json()
    assert before["explanation_languages"] == ["en"]

    # When she switches the language to Turkish
    def in_turkish() -> dict[str, str]:
        answer = api_client.post(
            f"{url}/explanations", json={"language": "tr"}, headers=headers
        ).json()
        return {item["original"]: item["text"] for item in answer["translations"]}

    # Then every visit shows its explanation in Turkish
    assert in_turkish() == TURKISH
    # And opening the route in Turkish again asks the LLM for nothing
    assert in_turkish() == TURKISH
    assert len(llm.calls) == 1
    # And the times, the costs and the version of the route are the same as before
    assert api_client.get(url, headers=headers).json() == before
