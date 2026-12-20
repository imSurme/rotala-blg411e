"""R15 (#175), CR-05 (#202): the traveler's language for the LLM's texts (FR-24, FR-49, NFR-31).

The trip request and the text-edit request carry an optional `language`, "en" or "tr" (default
"en"). With "tr" the route prompt asks for Turkish explanations, the edit prompt for Turkish
questions and options, and the parser writes its own questions in Turkish. The English prompts
stay word for word as measured: their pinned hashes (`GENERATION_PROMPT_HASHES`, the edit
recordings' `prompt`) are checked by test_llm_prompts.py and test_llm_edit_recorded.py, and the
Turkish ones are pinned here. The language is no personal data (NFR-15) and is never sent as
data: it only chooses the wording of one rule.
"""

import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import Any, get_args

import pytest
from pydantic import ValidationError
from tests.unit.backend.edit_cases import (
    ROUTE,
    SULEYMANIYE,
    FakeSearch,
    add,
    budget,
    changes,
    days,
    in_language,
    is_english,
    is_turkish,
    remove,
    walking,
    weight,
)
from tests.unit.backend.test_llm_edit_parser import Recorder, ScriptedCompletion

from app.generation.route_inputs import trip_preferences
from app.llm.client import LLMClient
from app.llm.edit_parser import (
    EditClarification,
    EditRequest,
    EditRouteContext,
    parse_edit,
)
from app.llm.edit_prompts import build_edit_messages
from app.llm.prompts import PromptCandidate, TripPreferences, build_route_messages
from app.route_engine.costs import DayPlanCosts
from app.route_engine.validate import TripRules
from app.schemas.llm_edit import MAX_OPTION_LENGTH
from app.schemas.text_edit import TextEditRequest
from app.schemas.trip import LANGUAGES, CategoryCode, Language, TripRequest

ENGLISH_RULE = "write an explanation in English of at most"
TURKISH_RULE = "write an explanation in Turkish of at most"
ENGLISH_QUESTIONS = (
    "always in English, even if the request is in Turkish; write any reply, question and "
    "options in English."
)
TURKISH_QUESTIONS = (
    'always in Turkish, addressing the traveler as "sen", even if the request is in English; '
    "write any reply, question and options in Turkish."
)


def short_hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()[:12]


# --- The request fields --------------------------------------------------------------------------


def test_the_two_languages_are_english_and_turkish() -> None:
    assert get_args(Language) == ("en", "tr")
    assert LANGUAGES == ("en", "tr")


TRIP: dict[str, Any] = {
    "start_date": "2099-01-05",
    "day_count": 2,
    "budget_try": "6000.00",
    "budget_level": "mid_range",
    "pace": "normal",
    "interests": ["museum"],
}


@pytest.mark.parametrize(
    ("body", "language"),
    [
        pytest.param({}, "en", id="left-out"),
        pytest.param({"language": None}, "en", id="null"),
        pytest.param({"language": "en"}, "en", id="english"),
        pytest.param({"language": "tr"}, "tr", id="turkish"),
    ],
)
def test_a_trip_request_takes_the_language_english_by_default(
    body: dict[str, Any], language: str
) -> None:
    assert TripRequest.model_validate({**TRIP, **body}).language == language


@pytest.mark.parametrize("value", ["de", "TR", "turkish", "", 1])
def test_a_trip_request_rejects_another_language(value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        TripRequest.model_validate({**TRIP, "language": value})

    [error] = caught.value.errors()
    assert error["loc"] == ("language",)
    assert error["type"] == "literal_error"


def test_a_text_edit_request_takes_the_language_english_by_default() -> None:
    assert TextEditRequest(version=1, text="x").language == "en"
    assert TextEditRequest(version=1, text="x", language="tr").language == "tr"


@pytest.mark.parametrize("value", ["de", "TR", None])
def test_a_text_edit_request_rejects_another_language(value: object) -> None:
    with pytest.raises(ValidationError):
        TextEditRequest.model_validate({"version": 1, "text": "x", "language": value})


@pytest.mark.parametrize("model", [TripRequest, TextEditRequest])
def test_the_language_is_optional_in_the_api_description(model: type[Any]) -> None:
    # openapi-typescript makes a field with a default required; without it in the document, the
    # frontend's requests stay valid until it sends the language (#201).
    schema = model.model_json_schema()

    assert schema["properties"]["language"]["enum"] == ["en", "tr"]
    assert "default" not in schema["properties"]["language"]
    assert "language" not in schema.get("required", [])


# --- Route prompt (FR-24) ------------------------------------------------------------------------


def candidate(place_id: int, **overrides: Any) -> PromptCandidate:
    data: dict[str, Any] = {
        "place_id": place_id,
        "name": f"Yer {place_id}",
        "name_en": f"Place {place_id}",
        "main_category": "museum",
        "extra_categories": ["historic"],
        "district": "Fatih",
        "visit_minutes": 90,
        "description": "Ottoman palace with a large collection.",
        "area": "Historic Peninsula",
        "fee_try": 500,
    }
    data.update(overrides)
    return PromptCandidate(**data)


def trip(**overrides: Any) -> TripPreferences:
    data: dict[str, Any] = {
        "start_date": date(2026, 12, 26),
        "day_count": 3,
        "interests": ["museum", "palace"],
        "pace": "relaxed",
        "budget_level": "mid_range",
        "entry_budget_try": 4000,
        "day_visit_minutes": 240,
    }
    data.update(overrides)
    return TripPreferences(**data)


CANDIDATES = [candidate(1), candidate(2, closed_weekdays=["Sunday"])]


def route_messages(**overrides: Any) -> list[dict[str, str]]:
    return build_route_messages(trip(**overrides), CANDIDATES)


def test_the_route_prompt_is_english_by_default() -> None:
    assert trip().language == "en"
    assert ENGLISH_RULE in route_messages()[0]["content"]
    assert route_messages() == route_messages(language="en")


def test_in_turkish_the_route_prompt_asks_for_turkish_explanations() -> None:
    system = route_messages(language="tr")[0]["content"]

    assert TURKISH_RULE in system
    assert "in English" not in system


def test_the_turkish_route_prompt_differs_only_in_the_language_of_the_explanations() -> None:
    english, turkish = route_messages(), route_messages(language="tr")

    assert turkish[0]["content"].replace(TURKISH_RULE, ENGLISH_RULE) == english[0]["content"]
    assert turkish[1] == english[1]  # the data: the language is never sent as a value


def test_the_required_rule_is_kept_in_turkish() -> None:
    english = route_messages(required_ids={2})[0]["content"]
    turkish = route_messages(required_ids={2}, language="tr")[0]["content"]

    assert turkish.replace(TURKISH_RULE, ENGLISH_RULE) == english


def test_trip_preferences_reject_another_language() -> None:
    with pytest.raises(ValidationError):
        trip(language="de")


# Short sha256 of the Turkish route prompt per pace (built like `GENERATION_PROMPT_HASHES` in
# test_llm_prompts.py): a change fails here and is measured again before the hash is updated.
TURKISH_PROMPT_HASHES = {
    "relaxed": "19c760f4cf38",
    "normal": "615d790c33da",
    "intensive": "c65d820f13da",
}


@pytest.mark.parametrize("pace", sorted(TURKISH_PROMPT_HASHES))
def test_the_turkish_route_prompt_is_pinned(pace: str) -> None:
    assert short_hash(route_messages(pace=pace, language="tr")) == TURKISH_PROMPT_HASHES[pace]


def rules() -> TripRules:
    return TripRules(
        start_date=date(2026, 12, 26),
        visitor_type="foreign",
        budget_try=Decimal("9000"),
        plan=DayPlanCosts(
            lunch_try=Decimal("800"), dinner_try=Decimal("1200"), transport_try=Decimal("500")
        ),
        eur_try_rate=Decimal("50"),
        load_limit=300,
    )


@pytest.mark.parametrize("language", ["en", "tr"])
def test_trip_preferences_carry_the_language(language: Language) -> None:
    preferences = trip_preferences(
        day_count=2,
        interests=["museum"],
        pace="relaxed",
        budget_level="mid_range",
        rules=rules(),
        language=language,
    )

    assert preferences.language == language


def test_trip_preferences_are_english_without_a_language() -> None:
    preferences = trip_preferences(
        day_count=2, interests=["museum"], pace="relaxed", budget_level="mid_range", rules=rules()
    )

    assert preferences.language == "en"


# --- Edit prompt (FR-49) -------------------------------------------------------------------------


def edit_messages(language: Language | None = None) -> list[dict[str, str]]:
    request = EditRequest(text="Müze istemiyorum")
    if language is None:
        return build_edit_messages(request, ROUTE)
    return build_edit_messages(request, ROUTE, language=language)


def test_the_edit_prompt_is_english_by_default() -> None:
    assert ENGLISH_QUESTIONS in edit_messages()[0]["content"]
    assert edit_messages() == edit_messages("en")


def test_in_turkish_the_edit_prompt_asks_for_turkish_questions_and_options() -> None:
    system = edit_messages("tr")[0]["content"]

    assert TURKISH_QUESTIONS in system
    assert "always in English" not in system


def test_the_turkish_edit_prompt_differs_only_in_the_language_of_the_questions() -> None:
    english, turkish = edit_messages(), edit_messages("tr")

    assert (
        turkish[0]["content"].replace(TURKISH_QUESTIONS, ENGLISH_QUESTIONS) == english[0]["content"]
    )
    assert turkish[1] == english[1]  # the request and the route, never the language


# Short sha256 of the Turkish edit prompt's system message (like `edit_cases.prompt_hash`).
TURKISH_EDIT_PROMPT_HASH = "0ac96496344a"


def test_the_turkish_edit_prompt_is_pinned() -> None:
    system = edit_messages("tr")[0]["content"]

    assert hashlib.sha256(system.encode()).hexdigest()[:12] == TURKISH_EDIT_PROMPT_HASH


# --- The parser's own questions in Turkish (FR-46, FR-49) ----------------------------------------


def run_tr(
    text: str, *answers: object, route: EditRouteContext = ROUTE, search: FakeSearch | None = None
) -> tuple[Any, ScriptedCompletion]:
    completion = ScriptedCompletion(*answers)
    client = LLMClient(("gemini/main", "groq/fallback"), Recorder(), completion=completion)
    result = parse_edit(
        EditRequest(text=text),
        route,
        client=client,
        find_places=search or FakeSearch(),
        language="tr",
    )
    return result, completion


def test_the_parser_sends_the_turkish_edit_prompt() -> None:
    _, completion = run_tr("Bütçe 2600 TL olsun", changes(budget(2600)))

    assert TURKISH_QUESTIONS in completion.calls[0]["messages"][0]["content"]


def test_a_question_of_the_llm_is_passed_on_as_it_is() -> None:
    question = {"kind": "clarify", "question": "Bütçe ne kadar olsun?"}

    result, _ = run_tr("Daha ucuz olsun", question)

    assert result == EditClarification(reason="llm", question="Bütçe ne kadar olsun?")


def test_budget_question_in_turkish() -> None:
    result, _ = run_tr("5000 TL daha ucuz", changes(budget(change=-5000)))

    assert result == EditClarification(
        reason="budget_not_positive", question="Yeni toplam bütçe ne kadar olsun?"
    )


def test_budget_too_high_question_in_turkish() -> None:
    route = ROUTE.model_copy(update={"budget_try": Decimal("99999999")})

    result, _ = run_tr("2 TL daha", changes(budget(change=2)), route=route)

    assert result == EditClarification(
        reason="budget_too_high",
        question="Bütçe en fazla 99999999.99 TL olabilir. Yeni toplam bütçe ne kadar olsun?",
    )


def test_category_level_question_in_turkish() -> None:
    result, _ = run_tr("Daha az müze", changes(weight("museum", "less")))

    assert result == EditClarification(
        reason="category_level",
        question="Müzeler tamamen çıkarılsın mı?",
        options=["Evet", "Hayır"],
    )


def test_ambiguous_place_question_in_turkish() -> None:
    result, _ = run_tr("Korugan ekle", changes(add("Korugan")))

    assert result == EditClarification(
        reason="ambiguous_place",
        question="Hangi yeri kastediyorsun: Korugan (Beşiktaş), Korugan (Fatih), "
        "Korugan (Üsküdar)? Lütfen ilçeyi yaz.",
        options=["Korugan (Beşiktaş)", "Korugan (Fatih)", "Korugan (Üsküdar)"],
    )


@pytest.mark.parametrize(
    ("llm_changes", "what", "options"),
    [
        pytest.param([budget(2600), budget(2800)], "bütçe", ["2600 TL", "2800 TL"], id="budget"),
        pytest.param([days(1), days(3)], "gün sayısı", ["1 gün", "3 gün"], id="days"),
        pytest.param(
            [walking(0), walking(1), walking(10)],
            "yürüme sınırı",
            ["Yürüme olmasın", "1 dakika", "10 dakika"],
            id="walking",
        ),
        pytest.param(
            [add("Süleymaniye Camii", day=1), add("Süleymaniye Camii", day=2)],
            "Süleymaniye Camii eklenecek gün",
            ["1. gün", "2. gün"],
            id="day-of-a-place",
        ),
    ],
)
def test_contradiction_questions_in_turkish(
    llm_changes: list[dict[str, Any]], what: str, options: list[str]
) -> None:
    result, _ = run_tr("çelişki", changes(*llm_changes))

    assert result == EditClarification(
        reason="contradiction",
        question=f"İsteğinde {what} için farklı değerler var. Hangisini istiyorsun?",
        options=options,
    )


# The categories as the Turkish interface names them (#201, `frontend/src/i18n/tr.ts`): plural
# for the interests, singular for one place.
TURKISH_CATEGORIES: dict[str, tuple[str, str]] = {
    "museum": ("müzeler", "müze"),
    "palace": ("saraylar", "saray"),
    "historic": ("tarihî yerler", "tarihî yer"),
    "place_of_worship": ("ibadethaneler", "ibadethane"),
    "viewpoint": ("manzara noktaları", "manzara noktası"),
    "park": ("parklar", "park"),
    "market": ("çarşılar", "çarşı"),
    "attraction": ("diğer gezi yerleri", "gezi yeri"),
}


def test_every_category_has_turkish_labels() -> None:
    assert set(TURKISH_CATEGORIES) == set(get_args(CategoryCode))


def turkish_capitalized(text: str) -> str:
    first = {"i": "İ", "ı": "I"}.get(text[0], text[0].upper())
    return first + text[1:]


@pytest.mark.parametrize(("category", "labels"), TURKISH_CATEGORIES.items())
def test_a_category_contradiction_in_turkish(category: str, labels: tuple[str, str]) -> None:
    plural, singular = labels

    result, _ = run_tr(
        "çelişki",
        changes(weight(category, "none"), weight(category, "default"), weight(category, "more")),
    )

    expected = [
        f"{turkish_capitalized(singular)} olmasın",
        f"{turkish_capitalized(plural)} her zamanki gibi",
        f"Daha çok {singular}",
    ]
    assert result == EditClarification(
        reason="contradiction",
        question=f"İsteğinde {plural} için farklı değerler var. Hangisini istiyorsun?",
        options=expected,
    )
    assert all(len(option) <= MAX_OPTION_LENGTH for option in expected)


def test_the_dotted_capital_i_is_used_in_turkish() -> None:
    # Python's "i".upper() is "I"; Turkish writes "İbadethaneler".
    result, _ = run_tr("çelişki", changes(weight("place_of_worship", "less")))

    assert result.question == "İbadethaneler tamamen çıkarılsın mı?"


def test_day_out_of_range_question_in_turkish() -> None:
    result, _ = run_tr("5. güne Süleymaniye ekle", changes(add("Süleymaniye Camii", day=5)))

    assert result == EditClarification(
        reason="day_out_of_range",
        question="Gezi 2 gün. Süleymaniye Camii hangi güne eklensin?",
        options=["1. gün", "2. gün"],
    )


def test_all_interests_excluded_question_in_turkish() -> None:
    result, _ = run_tr(
        "Müze, manzara ve tarihî yer olmasın",
        changes(weight("museum", "none"), weight("viewpoint", "none"), weight("historic", "none")),
    )

    assert result == EditClarification(
        reason="all_interests_excluded",
        question="Bu istek tüm ilgi alanlarını dışarıda bırakıyor (müzeler, manzara noktaları, "
        "tarihî yerler). Rotada hangi tür yerler olsun?",
        options=["Müzeler", "Manzara noktaları", "Tarihî yerler"],
    )


def test_adds_and_removes_question_in_turkish() -> None:
    result, _ = run_tr(
        "Süleymaniye ekle ve çıkar", changes(add(SULEYMANIYE.name), remove(SULEYMANIYE.name))
    )

    assert result == EditClarification(
        reason="contradiction",
        question="İsteğin Süleymaniye Camii için hem ekleme hem çıkarma istiyor. "
        "Hangisini istiyorsun?",
        options=["Süleymaniye Camii eklensin", "Süleymaniye Camii çıkarılsın"],
    )


def test_without_a_language_the_parsers_questions_stay_english() -> None:
    completion = ScriptedCompletion(changes(weight("museum", "less")))
    client = LLMClient(("gemini/main",), Recorder(), completion=completion)

    result = parse_edit(
        EditRequest(text="Fewer museums"), ROUTE, client=client, find_places=FakeSearch()
    )

    assert result == EditClarification(
        reason="category_level",
        question="Should I leave out museums completely?",
        options=["Yes", "No"],
    )


@pytest.mark.parametrize(
    "llm_changes",
    [
        pytest.param([budget(change=-5000)], id="budget"),
        pytest.param([weight("museum", "less")], id="category-level"),
        pytest.param([add("Korugan")], id="ambiguous-place"),
        pytest.param([days(1), days(3)], id="contradiction"),
        pytest.param([add("Süleymaniye Camii", day=5)], id="day-out-of-range"),
        pytest.param(
            [weight("museum", "none"), weight("viewpoint", "none"), weight("historic", "none")],
            id="all-interests",
        ),
        pytest.param([add(SULEYMANIYE.name), remove(SULEYMANIYE.name)], id="adds-and-removes"),
    ],
)
def test_the_real_model_check_reads_each_question_in_its_language(
    llm_changes: list[dict[str, Any]],
) -> None:
    """`llm_smoke_check.py --edit --language tr` matches a question only if it reads as Turkish
    (`edit_cases.is_turkish`, a word list): every question the parser writes must pass it."""
    turkish, _ = run_tr("x", changes(*llm_changes))
    completion = ScriptedCompletion(changes(*llm_changes))
    client = LLMClient(("gemini/main",), Recorder(), completion=completion)
    english = parse_edit(EditRequest(text="x"), ROUTE, client=client, find_places=FakeSearch())

    assert is_turkish(turkish.question)
    assert not is_english(turkish.question)
    assert is_english(english.question)
    assert not is_turkish(english.question)
    assert in_language(turkish.question, "tr")
    assert in_language(english.question, "en")
