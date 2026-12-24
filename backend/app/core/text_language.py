"""Whether a short text is English or Turkish, decided by its words (CR-26, FR-24, NFR-31).

The stored explanations do not say in which language they are: routes planned before CR-26 have no
such field, and one route can have both languages after a text edit. So the text decides, without
an LLM call. Three things count:

- common words of one language ("the", "of"; "ve", "bir"), and words of the kind the explanations
  use ("palace"; "sarayı"), compared without case and Turkish letters (`fold`);
- a Turkish letter in a word that starts with a small letter. A capital may start a name, and an
  English text keeps the Turkish letters of names ("in central Üsküdar");
- a Turkish case or plural ending on such a word, for texts typed without Turkish letters, and
  what follows an apostrophe: "Sinan's" is English, "Sinan'ın" Turkish.

A text of names only shows no language.
"""

import re

from app.core.text import fold
from app.schemas.trip import Language

_WORD = re.compile(r"(['\u2019]?)([^\W\d_]+)")
_TURKISH_LETTER = re.compile(r"[çğıöşüâîû]")
_TURKISH_ENDING = re.compile(
    r".{3,}(?:l[ae]r[iu]|[iu]n[iu]n?|[iu]nd[ae](?:n|ki)?|[iu]yl[ae]|[iu]yor|m[ae]kt[ae])$"
)
# "Istanbul's", "you'll"; every other ending after an apostrophe is a Turkish case of a name.
_CONTRACTIONS = frozenset({"s", "ll", "re", "ve", "d", "t", "m"})
# Written without Turkish letters, as `fold` leaves them. No word that is also common in the other
# language ("an", "on" and "at" are Turkish words too; "park" is both).
_ENGLISH_WORDS = """
a the of and with in for to its is are was were this that from by your you it as where which who
near into over under one most more than has have offers offering showcasing featuring along through
between around about while also not these their they
ancient architecture art beautiful bazaar building byzantine castle century chosen church classic
classical collection collections culture cultural exhibits exhibitions famous fascinating fits
fortress garden gardens grand great heritage historic historical history iconic imperial interest
interests island islands landmark lovely magnificent market masterpiece medieval mosaics mosque
museum museums old ottoman palace palaces panoramic rich scenic stunning tower traditional unique
view views visit
"""
_TURKISH_WORDS = """
ve bir bu ile icin en cok de da olan olarak eden sunan sunar gibi hem daha kadar sonra once yer
alan biri birini bulunan yapan gelen
antik bizans camii cami deniz donemi eser eseri eserleri essiz etkileyici guzel ilgi kale kalesi
kilise koleksiyonu kulesi kule kultur kulturel manzara manzarasi manzarali mekan mimari mimarisi
mozaik mozaikleri muze muzesi muhtesem osmanli saray sarayi sanat sanati sehir sehrin tarih tarihi
unlu yuzyil zengin ziyaret
"""
# With a capital, these can be part of a name in a text of the other language: "Topkapı Sarayı",
# "Pera Museum".
_NAME_WORDS = """
art camii cami castle church kale kalesi kilise kule kulesi mosque museum muze muzesi palace saray
sarayi tower
"""
_ENGLISH = frozenset(_ENGLISH_WORDS.split())
_TURKISH = frozenset(_TURKISH_WORDS.split())
_IN_NAMES = frozenset(_NAME_WORDS.split())


def language_of(text: str) -> Language | None:
    """The language of `text`, or None when its words do not show one."""
    english = turkish = 0
    for apostrophe, word in _WORD.findall(text):
        folded = fold(word)
        if apostrophe and folded in _CONTRACTIONS:
            english += 1
            continue
        if apostrophe and word[0].islower():
            turkish += 1
            continue
        small = word[0].islower()
        if folded in _IN_NAMES and not small:
            continue
        if folded in _ENGLISH:
            english += 1
        elif folded in _TURKISH or (
            small and (_TURKISH_LETTER.search(word) or _TURKISH_ENDING.match(folded))
        ):
            turkish += 1
    if english == turkish:
        return None
    return "en" if english > turkish else "tr"
