"""What a message to the route assistant is about (CR-16, CR-23).

The prompt of a week with 28 visits is close to the 8K tokens a minute that Groq takes, so the
facts that only answer a question (the forecast, transit lines, explanations, dishes, ratings and
favorites) go to the LLM only when the message, or the turns just before it, are about them.
"""

import re
from collections.abc import Sequence
from typing import Any

from app.core.text import fold
from app.llm.edit_prompts import Topic

# In folded text: no Turkish letters, punctuation or capitals.
_TOPICS: dict[Topic, re.Pattern[str]] = {
    "reasons": re.compile(  # why a visit is in the route (FR-24)
        r"\b(neden\w*|niye|nicin|sebep\w*|sebeb\w*|hakkinda|anlat\w*|"
        r"why|reasons?|explain\w*|explanation\w*|about|tell\s+me)\b"
    ),
    "meals": re.compile(  # the dish of a meal break (FR-37)
        r"\b(yeme[kg]\w*|yiye\w*|yiyo\w*|yesem|yesek|yenir|ogun\w*|lezzet\w*|mutfa\w*|"
        r"restoran\w*|lokanta\w*|"
        r"eat\w*|foods?|dish\w*|meals?|lunch\w*|dinner\w*|restaurants?|cuisine|hungry)\b"
    ),
    # Stars, reviews and recommendations (FR-67, FR-68). "Yıldız" alone is also a palace and a park.
    "ratings": re.compile(
        r"\b(puan\w*|(?:kac|\d)\s+yildiz\w*|yildizli|yorum\w*|degerlendir\w*|oner\w*|tavsiye\w*|en\s+iyi\w*|"
        r"begenil\w*|rating\w*|rated|stars?|scores?|review\w*|recommend\w*|suggest\w*|best|"
        r"popular|worth)\b"
    ),
    "favorites": re.compile(  # FR-78
        r"\b(favori\w*|kaydettig\w*|begendig\w*|kalp\w*|favou?rite\w*|saved|liked|hearts?)\b"
    ),
}


def conversation(text: str, history: Sequence[Any] = (), clarification: Any = None) -> list[str]:
    """The message, the request and question it answers, and the last two turns, latest first."""
    texts = [text]
    if clarification is not None:
        texts += [getattr(clarification, f, "") or "" for f in ("original_request", "question")]
    return texts + [getattr(turn, "text", "") or "" for turn in reversed(history[-2:])]


def mentions(
    pattern: re.Pattern[str],
    text: str,
    history: Sequence[Any] = (),
    clarification: Any = None,
) -> bool:
    """Whether the message, the question it answers or one of the last two turns matches."""
    return any(pattern.search(fold(item)) for item in conversation(text, history, clarification))


def topics_of(
    text: str, history: Sequence[Any] = (), clarification: Any = None
) -> frozenset[Topic]:
    """The topics whose stored facts the assistant needs for the message."""
    return frozenset(
        topic
        for topic, pattern in _TOPICS.items()
        if mentions(pattern, text, history, clarification)
    )
