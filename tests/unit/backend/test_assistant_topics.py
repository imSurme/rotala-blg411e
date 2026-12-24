"""CR-23: the stored facts that the route assistant gets only for a question about them."""

import pytest

from app.llm.edit_prompts import ChatTurn
from app.text_edits.topics import topics_of


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Why is Galata Tower in my route?", {"reasons"}),
        ("Burayı neden seçtin?", {"reasons"}),
        ("Pera Müzesi hakkında bilgi ver", {"reasons"}),
        ("What should I eat for lunch?", {"meals"}),
        ("Öğle yemeğinde ne yiyelim?", {"meals"}),
        ("Akşam yemeği kaçta?", {"meals"}),
        ("Topkapı Sarayı'nın puanı kaç?", {"ratings"}),
        ("How many stars does it have?", {"ratings"}),
        ("Kaç yıldız almış?", {"ratings"}),
        ("Yıldız Parkı'nı çıkar", set()),  # a place, not a star
        ("What do you recommend near here?", {"ratings"}),
        ("Bana bir müze önerir misin?", {"ratings"}),
        ("Add one of my favourites", {"favorites"}),
        ("Favorilerimden birini ekle", {"favorites"}),
        ("Kaydettiğim yerlerden birini ekle", {"favorites"}),
        ("Remove Galata Tower", set()),
        ("Bütçemi 9000 TL yap", set()),
        ("Bir yer daha ekle", set()),
        ("2. güne bir müze ekle", set()),
    ],
)
def test_the_topics_of_a_message(text: str, expected: set[str]) -> None:
    assert topics_of(text) == expected


def said(*texts: str) -> list[ChatTurn]:
    return [ChatTurn(role="user", text=text) for text in texts]


def test_a_follow_up_keeps_the_topic_of_the_last_two_turns() -> None:
    turns = said("Favorilerim hangileri?", "Çamlıca Tepesi ve Yıldız Parkı.")

    assert topics_of("İlkini ekle", turns) == {"favorites"}
    assert topics_of("İlkini ekle", [*turns, *said("Tamam", "Başka?")]) == set()
