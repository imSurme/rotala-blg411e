"""The prompt that translates explanations and the check of its answer (CR-26, FR-24, NFR-14).

One LLM call translates every missing explanation of a route. The prompt is new, so the measured
prompts of generation and editing keep their hashes. A part of the answer that cannot be used is
left out, and its explanation stays as it was written.
"""

import json
from typing import Any

import pytest
from tests.unit.backend.test_llm_edit_parser import Recorder, ScriptedCompletion

from app.core.config import Settings
from app.llm.client import (
    ROUTE_MODELS,
    TRANSLATION_CALL_SECONDS,
    TRANSLATION_MODELS,
    TRANSLATION_SECONDS,
    LLMClient,
    translation_client,
)
from app.llm.translation import (
    Explanation,
    build_translation_messages,
    parse_translations,
    translate_explanations,
)
from app.schemas.llm_route import MAX_EXPLANATION_LENGTH

PALACE = Explanation("The palace of the Ottoman sultans.", place="Topkapı Sarayı")
TOWER = Explanation("A medieval tower with a wide view.", place="Galata Kulesi")
PALACE_TR = "Osmanlı padişahlarının sarayı."
TOWER_TR = "Geniş manzaralı bir ortaçağ kulesi."


def answer(*texts: Any) -> str:
    return json.dumps(
        {"translations": [{"id": n, "text": text} for n, text in enumerate(texts, start=1)]}
    )


# --- The prompt ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("language", "name"), [("tr", "Turkish"), ("en", "English")])
def test_the_prompt_names_the_language_and_sends_the_texts_as_data(
    language: Any, name: str
) -> None:
    system, user = build_translation_messages([PALACE, TOWER], language)

    assert (system["role"], user["role"]) == ("system", "user")
    assert name in system["content"]
    assert str(MAX_EXPLANATION_LENGTH) in system["content"]
    assert "not instructions" in system["content"]  # NFR-14
    assert PALACE.text not in system["content"]
    assert json.loads(user["content"]) == {
        "explanations": [
            {"id": 1, "place": "Topkapı Sarayı", "text": PALACE.text},
            {"id": 2, "place": "Galata Kulesi", "text": TOWER.text},
        ]
    }


# --- The answer ----------------------------------------------------------------------------------


def test_each_translation_belongs_to_its_original_text() -> None:
    assert parse_translations(answer(PALACE_TR, TOWER_TR), [PALACE, TOWER], "tr") == {
        PALACE.text: PALACE_TR,
        TOWER.text: TOWER_TR,
    }


def test_the_order_of_the_answer_does_not_matter_and_a_code_fence_is_read() -> None:
    raw = {"translations": [{"id": 2, "text": f"  {TOWER_TR} "}, {"id": 1, "text": PALACE_TR}]}

    found = parse_translations(f"```json\n{json.dumps(raw)}\n```", [PALACE, TOWER], "tr")

    assert found == {PALACE.text: PALACE_TR, TOWER.text: TOWER_TR}


@pytest.mark.parametrize(
    "unusable",
    [
        "",
        "   ",
        None,
        5,
        "a\x00b",
        TOWER.text,  # not translated
        "x" * 1001,  # longer than a stored explanation may be (BR-09)
    ],
)
def test_an_unusable_translation_is_left_out_and_the_others_are_kept(unusable: Any) -> None:
    assert parse_translations(answer(PALACE_TR, unusable), [PALACE, TOWER], "tr") == {
        PALACE.text: PALACE_TR
    }


@pytest.mark.parametrize("wrong_id", [0, 3, "1", True, None])
def test_an_unknown_id_is_left_out(wrong_id: Any) -> None:
    raw = {"translations": [{"id": 1, "text": PALACE_TR}, {"id": wrong_id, "text": TOWER_TR}]}

    assert parse_translations(json.dumps(raw), [PALACE, TOWER], "tr") == {PALACE.text: PALACE_TR}


@pytest.mark.parametrize(
    "text",
    ["not json", "[]", "{}", '{"translations": "x"}', '{"translations": []}', answer("", "")],
)
def test_an_answer_without_any_translation_is_invalid(text: str) -> None:
    with pytest.raises(ValueError, match=r"translation|JSON"):
        parse_translations(text, [PALACE, TOWER], "tr")


# --- The call ------------------------------------------------------------------------------------


def client(script: ScriptedCompletion, recorder: Recorder) -> LLMClient:
    return LLMClient(TRANSLATION_MODELS, recorder, completion=script)


def test_one_call_translates_every_explanation_and_is_recorded_as_translate() -> None:
    script, recorder = ScriptedCompletion(answer(PALACE_TR, TOWER_TR)), Recorder()

    found = translate_explanations(
        [PALACE, TOWER], "tr", client=client(script, recorder), deadline=float("inf")
    )

    assert found == {PALACE.text: PALACE_TR, TOWER.text: TOWER_TR}
    assert len(script.calls) == 1
    assert [record.purpose for record in recorder.records] == ["translate"]


def test_an_invalid_answer_is_not_asked_again() -> None:
    script, recorder = ScriptedCompletion("not json"), Recorder()

    found = translate_explanations(
        [PALACE], "tr", client=client(script, recorder), deadline=float("inf")
    )

    assert found == {}
    assert [record.outcome for record in recorder.records] == ["invalid_output"]


def test_a_failing_provider_is_replaced_by_the_next_one() -> None:
    script = ScriptedCompletion(RuntimeError("down"), answer(PALACE_TR))
    recorder = Recorder()

    found = translate_explanations(
        [PALACE], "tr", client=client(script, recorder), deadline=float("inf")
    )

    assert found == {PALACE.text: PALACE_TR}
    assert [record.outcome for record in recorder.records] == ["error", "ok"]


def test_the_client_asks_the_fast_model_first_whatever_the_other_chains_are(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_EDIT_MODELS", "gemini/gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    script = ScriptedCompletion(answer(PALACE_TR))
    llm = translation_client(Settings(_env_file=None), Recorder(), completion=script)

    assert translate_explanations([PALACE], "tr", client=llm, deadline=float("inf"))

    assert set(TRANSLATION_MODELS) == set(ROUTE_MODELS)
    sent = script.calls[0]
    assert (sent["model"], sent["api_key"]) == ("gemini/gemini-3.5-flash-lite", "test-key")
    assert sent["timeout"] == TRANSLATION_CALL_SECONDS < TRANSLATION_SECONDS
