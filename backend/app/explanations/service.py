"""A route's explanations in the language of the page (CR-26; FR-24, FR-26, FR-28, FR-29, NFR-31).

The LLM writes an explanation once, in the language the traveler had chosen then. When the route
is opened in the other language, the page asks for the texts that are missing in it:

1. Read the route's explanations and leave out those that are in the language already
   (`language_of`), then those whose translation is stored. When nothing is left, no LLM is asked
   and nothing is counted. A text without a visible language never causes a call; it goes along
   when others are translated.
2. Let one request at a time translate a route into a language. A second one waits and then finds
   the translations of the first.
3. Count one translation of the traveler's day (`TRANSLATIONS_PER_DAY`), just before the call.
4. Ask the LLM once for all missing texts and store what is usable, linked to the route by the
   original text.

Whatever fails, the answer has the translations that are stored, and the page keeps the original
text for the others (NFR-04). The route is only read: `version`, `updated_at` and the undo stay.
"""

import contextlib
import hashlib
import logging
import uuid
from collections.abc import Callable, Sequence
from typing import Any, Literal

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_owned_route_or_404
from app.core.clock import today_in_istanbul
from app.core.config import Settings
from app.core.text_language import language_of
from app.generation.usage import count_translation, has_translations_left
from app.llm.call_log import DbCallRecorder
from app.llm.client import TRANSLATION_SECONDS, translation_client
from app.llm.translation import Explanation, translate_explanations
from app.models import ExplanationTranslation, LlmCall, Place, RouteStop, User
from app.schemas.stored_route import ExplanationTranslations, TranslatedExplanation
from app.schemas.trip import Language

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
Completion = Callable[..., Any]
Status = Literal["complete", "unavailable", "daily_limit"]

# How long a request waits for another one that translates the same route: a little longer than the
# LLM calls of that one may take.
LOCK_SECONDS = int(TRANSLATION_SECONDS) + 5


def translate_route(
    db: Session,
    user: User,
    route_id: uuid.UUID,
    language: Language,
    *,
    settings: Settings,
    sessions: SessionFactory,
    completion: Completion,
) -> ExplanationTranslations:
    """The explanations of the user's route that were written in another language, in `language`.

    Implements FR-15, FR-24, FR-26, FR-28, FR-29 and NFR-04 (CR-26). Raises the 404 of
    `get_owned_route_or_404`; every later failure is a status of the answer.
    """
    get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    foreign = _in_another_language(db, route_id, language)
    known = _stored(db, route_id, language, foreign)
    db.commit()  # ends the read lock: a change of the route must not wait for the LLM (FR-63)

    status: Status = "complete"
    if _to_translate(foreign, known):
        try:
            status = _translate_missing(
                db,
                user,
                route_id,
                language,
                foreign,
                known,
                settings=settings,
                sessions=sessions,
                completion=completion,
            )
        except SQLAlchemyError as error:  # also the wait for another request's translation
            with contextlib.suppress(SQLAlchemyError):
                db.rollback()
            logger.warning("Translation of a route stopped: %s", type(error).__name__)
            status = "unavailable"
    return ExplanationTranslations(
        language=language,
        status=status,
        translations=[
            TranslatedExplanation(original=item.text, text=known[item.text])
            for item in foreign
            if item.text in known
        ],
    )


def _translate_missing(
    db: Session,
    user: User,
    route_id: uuid.UUID,
    language: Language,
    foreign: Sequence[Explanation],
    known: dict[str, str],
    *,
    settings: Settings,
    sessions: SessionFactory,
    completion: Completion,
) -> Status:
    """Translate what is missing in `known`, store it and add it to `known`."""
    db.execute(text(f"SET LOCAL lock_timeout = '{LOCK_SECONDS}s'"))
    db.execute(select(func.pg_advisory_xact_lock(_lock_key(route_id, language))))
    known.update(_stored(db, route_id, language, foreign))  # another request's, stored meanwhile
    missing = _to_translate(foreign, known)
    if not missing:
        db.commit()
        return "complete"

    limit, today = settings.translations_per_day, today_in_istanbul()
    if not has_translations_left(user, today, limit=limit) or not count_translation(
        sessions, user.id, today=today, limit=limit
    ):
        db.commit()
        return "daily_limit"

    recorder = DbCallRecorder(sessions)
    llm = translation_client(settings, recorder, completion=completion)
    found = translate_explanations(
        missing, language, client=llm, deadline=llm.clock() + TRANSLATION_SECONDS
    )
    # The route can have been deleted while the LLM answered: then there is nothing to store.
    get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    if found:
        db.execute(
            insert(ExplanationTranslation)
            .values(
                [
                    {
                        "route_id": route_id,
                        "language": language,
                        "source_hash": source_hash(original),
                        "text": translated,
                    }
                    for original, translated in found.items()
                ]
            )
            .on_conflict_do_nothing()
        )
    if recorder.ids:
        db.execute(update(LlmCall).where(LlmCall.id.in_(recorder.ids)).values(route_id=route_id))
    db.commit()
    known.update(found)
    return "unavailable" if _to_translate(foreign, known) else "complete"


def _in_another_language(db: Session, route_id: uuid.UUID, language: Language) -> list[Explanation]:
    """The route's explanations that are not in `language`, each text once, in route order, with
    the name of the place in `language`."""
    rows = db.execute(
        select(RouteStop.explanation, Place.name, Place.name_en)
        .join(Place, Place.id == RouteStop.place_id)
        .where(RouteStop.route_id == route_id, RouteStop.explanation.is_not(None))
        .order_by(RouteStop.day_number, RouteStop.position)
    )
    found: dict[str, Explanation] = {}
    for words, name, name_en in rows:
        if words not in found and language_of(words) != language:
            place = name if language == "tr" else name_en or name
            found[words] = Explanation(words, place=place)
    return list(found.values())


def _to_translate(foreign: Sequence[Explanation], known: dict[str, str]) -> list[Explanation]:
    """What the LLM is asked for: the texts without a translation, or nothing when none of them is
    clearly in the other language."""
    missing = [item for item in foreign if item.text not in known]
    return missing if any(language_of(item.text) for item in missing) else []


def _stored(
    db: Session, route_id: uuid.UUID, language: Language, explanations: Sequence[Explanation]
) -> dict[str, str]:
    """The stored translations of `explanations`, by original text."""
    originals = {source_hash(item.text): item.text for item in explanations}
    if not originals:
        return {}
    rows = db.execute(
        select(ExplanationTranslation.source_hash, ExplanationTranslation.text).where(
            ExplanationTranslation.route_id == route_id,
            ExplanationTranslation.language == language,
            ExplanationTranslation.source_hash.in_(originals),
        )
    )
    return {originals[row.source_hash]: row.text for row in rows}


def source_hash(original: str) -> str:
    """The key of an original text; the text itself can be too long for an index."""
    return hashlib.sha256(original.encode()).hexdigest()


def _lock_key(route_id: uuid.UUID, language: Language) -> int:
    """The advisory lock of a route and a language, as PostgreSQL's signed 64-bit number."""
    digest = hashlib.sha256(f"{route_id}:{language}".encode()).digest()
    return int.from_bytes(digest[:8], signed=True)
