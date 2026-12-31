"""Shared word boundaries for transcript edits and listening checks."""

import re
import unicodedata

_WORD = r"[^\W_\u3400-\u9fff]"
SPOKEN_UNIT = re.compile(rf"[\u3400-\u9fff]|{_WORD}+(?:['’]{_WORD}+)*")

# A sign is part of the quantity. An ASCII hyphen inside a name, date
# or range (RX-3, 2026-01, 4-8) is a separator. Han prose needs no space.
_RANGE = re.compile(r"(?<=\d)[ \t]+-[ \t]+(?=\d)")
_NUMBER = re.compile(
    rf"(?:(?:[+−]|(?<!{_WORD})-)[ \t]*)?"
    rf"(?:(?:\d{{1,3}}(?:,\d{{3}})+(?!\d)|\d+)(?:[.:]\d+)*|(?<!{_WORD})\.\d+)"
    r"(?:[ \t]*[%‰])?"
)
# Keep alphanumeric words intact (a required "20" cannot match "20th").
_REVIEW_UNIT = re.compile(rf"({_NUMBER.pattern})({_WORD}*)|{SPOKEN_UNIT.pattern}")


def _normalized(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'")


def _quantity(raw):
    value = "".join(raw.split()).replace("−", "-").replace(",", "")
    return re.sub(r"^([+-]?)\.", r"\g<1>0.", value)


def written_numbers(text):
    """Keep quantities embedded in identifiers too when comparing translated text."""
    text = _RANGE.sub(" ", _normalized(text))
    return [_quantity(m[0]) for m in _NUMBER.finditer(text)]


def _review_units(text):
    """Keep signed values and percentages together in normalized speech evidence."""
    text = _RANGE.sub(" ", text)
    return [_quantity(m[1]) + m[2] if m[1] else m[0] for m in _REVIEW_UNIT.finditer(text)]


def tokens(text):
    """Transcript edit indices must remain aligned with the original word marks."""
    return SPOKEN_UNIT.findall(_normalized(text))


def review_tokens(text):
    """Keep combining signs with the letters they modify, including in scripts without precomposed forms.

    Transcript edit offsets must keep their original indices. This normalization only affects verification.
    """
    text = _normalized(text or "")
    if not any(unicodedata.category(c).startswith("M") for c in text):
        return _review_units(text)
    result = []
    start = 0
    for i, c in enumerate(text):
        if unicodedata.category(c).startswith("M"):
            result.extend(_review_units(text[start:i]))
            if result and i and (text[i - 1].isalnum() or unicodedata.category(text[i - 1]).startswith("M")):
                result[-1] += c
            start = i + 1
    result.extend(_review_units(text[start:]))
    return result


def comparison(ref, heard, lang):
    """Return comparable units without losing kana, Latin names or other scripts in mixed lines.

    Mandarin sound matching is valid only for material that can actually be converted to pinyin.
    """
    from kakapo.languages import pack  # here: a pack reads review_tokens from this module

    units = getattr(pack(lang), "units", None)
    if units:
        return *units(ref, heard), "words"
    if (lang or "").partition("-")[0].lower() == "zh" and not any(
        not quantity.isdecimal() for s in (ref, heard) for quantity in written_numbers(s or "")
    ) and all(
        not ch.isalnum() or "一" <= ch <= "鿿" or ch == "〇" or ch.isdecimal()
        for s in (ref, heard) for ch in (s or "")
    ):
        from kakapo.speech_models import _sounds

        return _sounds(ref or ""), _sounds(heard or ""), "characters"
    return review_tokens(ref), review_tokens(heard), "words"
