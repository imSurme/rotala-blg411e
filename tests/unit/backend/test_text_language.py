"""The language of a stored explanation (CR-26, FR-24, NFR-31).

Routes planned before CR-26 do not say in which language their explanations are, and one route can
have both languages, so the text itself decides. Place names keep their Turkish letters in English
texts, so letters of a name must not count.
"""

import pytest

from app.core.text_language import language_of

ENGLISH = (
    "The palace of the Ottoman sultans, for your interest in palaces.",
    "A lovely 18th-century Ottoman imperial mosque built in classical style in central Üsküdar.",
    "A ruined Byzantine fortress in Çatalca offering authentic historic heritage.",
    "Süleymaniye Camii crowns the hill with Mimar Sinan's masterpiece.",
    "Beşiktaş ferry pier and Çırağan Sarayı are close to this museum.",
    "Iconic views over Boğaziçi.",
    "Byzantine mosaics.",
    "Ottoman palace.",
    "Chosen for your interests.",
    "Istanbul's Galata\u2019s Karaköy.",
    "You'll love Beyoğlu.",
)
TURKISH = (
    "Üsküdar meydanına yakın konumuyla 18. yüzyıl Osmanlı mimarisinin zarafetini yansıtır.",
    "Osmanlı padişahlarının yaşadığı bu tarihi sarayda zengin koleksiyonları görebilirsiniz.",
    "Haliç manzaralı tarihi kule.",
    "Bizans mozaikleri.",
    "Mimar Sinan'ın Beşiktaş sahilindeki zarif Osmanlı mimarisine sahip ibadethanesi.",
    "Galata\u2019nın simgesi.",
    "Modern sanat ve Pera Museum koleksiyonu.",
    "MÜZE GEZMEYİ SEVENLER İÇİN.",
    "Dolmabahce Sarayi, tarihi ve mimari dokusuyla one cikar.",
)


@pytest.mark.parametrize("text", ENGLISH)
def test_an_english_explanation_is_english_also_with_turkish_names(text: str) -> None:
    assert language_of(text) == "en"


@pytest.mark.parametrize("text", TURKISH)
def test_a_turkish_explanation_is_turkish(text: str) -> None:
    assert language_of(text) == "tr"


@pytest.mark.parametrize("text", ["", "   ", "Topkapı Sarayı", "Galata", "1453", "Hagia Sophia!"])
def test_a_text_that_shows_no_language_has_none(text: str) -> None:
    assert language_of(text) is None
