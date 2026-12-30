"""German numbers in one spelling, so a line's digits and the words a recogniser writes compare equal.

Number words become digits and ordinals lose their inflection. Both texts get the same treatment,
so a word that only looks like a number ("acht geben") still matches itself.
"""

import re

from kakapo.spoken_words import review_tokens

# Spellings as casefolded text has them (dreißig -> dreissig).
_UNITS = "eins zwei drei vier fünf sechs sieben acht neun".split()
_TEENS = "zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split()
_TENS = "zwanzig dreissig vierzig fünfzig sechzig siebzig achtzig neunzig".split()
_UNDER_100 = {word: n for n, word in enumerate(["null", *_UNITS, *_TEENS])} | {"ein": 1, "zwo": 2}
_UNDER_100 |= {word: n * 10 for n, word in enumerate(_TENS, 2)}
_UNDER_100 |= {f"{unit}und{ten}": _UNDER_100[ten] + _UNDER_100[unit]
               for unit in ["ein", "zwo", *_UNITS[1:]] for ten in _TENS}

# "ein Euro" is how "1 Euro" is read, but is otherwise the article.
_ARTICLES = {"ein", "eine", "einen", "einem", "einer", "eines"}

_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?(?!\d)")
_THOUSANDS_POINT = re.compile(r"(?<=\d)\.(?=\d{3}(?!\d))")
_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d)")


def _value(word):
    """The number a compound such as "zweihunderteins" spells, or None."""
    if word in _UNDER_100:
        return _UNDER_100[word]
    for name, scale, most in (("tausend", 1000, 999), ("hundert", 100, 99)):
        head, found, tail = word.partition(name)
        if found:
            high = _value(head) if head else 1
            low = _value(tail.removeprefix("und")) if tail else 0
            if high is None or low is None or high > most or low >= scale:
                return None
            return high * scale + low
    return None


def _ordinal(word):
    stem = re.sub(r"e[rsnm]?$", "", word)
    if stem == word:
        return None
    for ending, cardinal in (("erst", "eins"), ("dritt", "drei"), ("siebt", "sieben"), ("acht", "acht")):
        if stem.endswith(ending):
            return _value(stem.removesuffix(ending) + cardinal)
    # zweite to neunzehnte add "t", zwanzigste and hundertste add "st"
    for suffix, small in (("st", False), ("t", True)):
        if stem.endswith(suffix):
            n = _value(stem.removesuffix(suffix))
            if n is not None and (0 < n % 100 < 20) == small:
                return n
    return None


def _digits(word):
    if word == "ein":
        return word
    n = _value(word)
    if n is None:
        n = _ordinal(word)
    return word if n is None else str(n)


def _written(text):
    """Dates, thousands points and decimal commas as review_tokens reads numbers."""
    text = _DATE.sub(lambda m: f" {int(m[1])} {int(m[2])} {m[3] or ''} ", text or "")
    text = _DECIMAL_COMMA.sub(".", _THOUSANDS_POINT.sub("", text))
    return text.replace("%", " Prozent ")


def _decimals(units):
    """Join "3 komma 1 4" to "3.14"."""
    out, i = [], 0
    while i < len(units):
        if re.fullmatch(r"[+-]?\d+", units[i]) and units[i + 1:i + 2] == ["komma"] and "".join(units[i + 2:i + 3]).isdecimal():
            fraction, end = units[i + 2], i + 3
            if len(fraction) == 1:
                while end < len(units) and len(units[end]) == 1 and units[end].isdecimal():
                    fraction, end = fraction + units[end], end + 1
            out.append(f"{units[i]}.{fraction}")
            i = end
        else:
            out.append(units[i])
            i += 1
    return out


def units(ref, heard):
    """The words of both texts with their numbers as digits."""
    pair = [_decimals([_digits(u) for u in review_tokens(_written(text))]) for text in (ref, heard)]
    if any("1" in side for side in pair):
        pair = [["1" if u in _ARTICLES else u for u in side] for side in pair]
    return pair[0], pair[1]
