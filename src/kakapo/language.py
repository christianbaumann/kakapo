"""Language hints for audio requests. A locale is evidence only when attached to the material.

Use a real tag supplied with a take, chapter or translation before considering the writing
system. Script is a weak hint, particularly for shared alphabets. Never use a UI locale to
label alphabetic text. Callers that can detect the language should preserve an unknown.
"""

import re
import unicodedata
from collections import Counter

TAG = r"[a-z]{2,3}(-[A-Za-z0-9]{1,8})*"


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


def resolve(text, *hints, default=None):
    for hint in hints:
        if code := tag(hint):
            return code
    return _HINTS.get(script(text), default)
