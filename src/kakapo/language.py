"""Language hints for audio requests. A locale is evidence only when attached to the material.

Use a real tag supplied with a take, chapter or translation before considering the writing
system. Script is a weak hint, particularly for shared alphabets. Never use a UI locale to
label alphabetic text. Callers that can detect the language should preserve an unknown.
"""

import re
import unicodedata
from collections import Counter

TAG = r"[a-z]{2,3}(-[A-Za-z0-9]{1,8})*"

# Common German words. Left out: words that English or Dutch prose also uses (die, war, man, in, was).
_GERMAN = frozenset("""
aber auch auf aus bei bitte danke das dass daß dein dem der dich diese diesem diesen dieser dieses dir doch durch
ein eine einem einen einer etwas für gegen geht gibt habe haben hatte heute ich ihm ihn ihnen ihr ihre immer ist jetzt kann kein
keine können mein meine mich mir mit muss möchte nach nein nicht nichts noch nur oder ohne sagte schon sehr seine
sich sie sind sollte uns und über weil wenn wieder wir wird wollte wurde zu zum zur zwischen
""".split())
# Also used by Danish, Dutch or Luxembourgish, or joining names: they count, but never decide without another word.
_WEAK = frozenset("der dir doch mir mit noch und".split())
# Frequent in English, Dutch or Scandinavian prose: where they match the German words, a quote does not decide.
_OTHER = frozenset("""
and are but for from have he her his it not of she that the they this to with you
een het ik niet det ikke inte och og
""".split())
_GERMAN_MIN_HITS = 2
DETECTABLE = ("de",)  # what detect() can answer
_GERMAN_MIN_SHARE = 0.15


def tag(value):
    """Canonical primary tag for operation capability matching, or None for an unspecified language."""
    if not isinstance(value, str):
        return None
    code = value.strip().replace("_", "-").lower()
    if re.fullmatch(TAG, code) and code.partition("-")[0] != "und":
        return code.partition("-")[0]
    return None


def script(text):
    """Use Unicode character names so a script outside our locale tables remains distinguishable."""
    if not isinstance(text, str):
        return ""
    letters = Counter(unicodedata.name(c, "").partition(" ")[0] for c in unicodedata.normalize("NFKC", text) if c.isalpha())
    if letters.keys() & {"HIRAGANA", "KATAKANA"}:
        return "KANA"
    if "HANGUL" in letters:
        return "HANGUL"
    if "CJK" in letters:
        return "CJK"
    return letters.most_common(1)[0][0] if letters else ""


def detect(text):
    """"de" for text that is clearly German, else None. Short or unclear text stays undecided."""
    if script(text) != "LATIN":
        return None
    words = re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", text).lower())
    # Names have ß and umlauts too, so those only add to a German word.
    if not any(w in _GERMAN and w not in _WEAK for w in words):
        return None
    hits = sum(w in _GERMAN or any(c in "äöüß" for c in w) for w in words)
    if hits < _GERMAN_MIN_HITS or hits < _GERMAN_MIN_SHARE * len(words) or hits <= sum(w in _OTHER for w in words):
        return None
    return "de"


# Compatibility hints for tools that require a spoken language. This never filters the
# languages a worker can declare, and never overrides the user's own language tag.
_HINTS = {"KANA": "ja", "HANGUL": "ko", "CJK": "zh", "LATIN": "en", "CYRILLIC": "ru",
          "ARABIC": "ar", "DEVANAGARI": "hi", "THAI": "th", "GREEK": "el", "HEBREW": "he"}


def book_hint(text, locale):
    """A book-wide default is weaker than line metadata. Keep a foreign-language passage's script."""
    lang = tag(locale)
    writing = script(text)
    if writing and lang in _HINTS.values() and _HINTS.get(writing) != lang:
        if writing != "CJK" or lang not in {"ja", "ko"}:
            return None
    return lang


def script_hint(text, default=None):
    """The writing system's usual language, for text that is not speech: a description may be in any."""
    return _HINTS.get(script(text), default)


def resolve(text, *hints, default=None):
    for hint in hints:
        if code := tag(hint):
            return code
    return detect(text) or script_hint(text, default)
