"""German numbers in one spelling, so a line's digits and the words a recogniser writes compare equal.

Number words become digits and ordinals lose their inflection. An ordinal is not a cardinal where the
other text spells the cardinal ("dritte" is not "drei") or writes its digits without a dot ("3"), and
"achte" may be a verb.
"""

import re
from difflib import SequenceMatcher
from typing import NamedTuple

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

_MONTHS = "januar februar märz april mai juni juli august september oktober november dezember".split()
_MONTHS = {name: n for n, name in enumerate(_MONTHS, 1)} | {"jänner": 1}
_SCALES = {"million": 10**6, "millionen": 10**6, "milliarde": 10**9, "milliarden": 10**9}
_EIGHTH = {"achte", "achten", "achter", "achtes", "achtem"}  # also forms of the verb "achten"
_DETERMINERS = _ARTICLES | set("der die das den dem des am im zum zur vom beim jeder jede jedes jeden jedem".split())
# "dreimal" and "3-jährige" are a number and a word
_COUNTING_WORD = re.compile(r"mal|jährig(?:e[rsnm]?)?")
_COUNTED = re.compile(rf"(.+?)({_COUNTING_WORD.pattern})")
_SIGNS = {"€": "Euro", "$": "Dollar", "£": "Pfund"}
_DIGITS = r"\d+(?:[.,]\d+)*"
# a sign written before its amount, which is said after it; "€5-10" is a range, not minus ten
_SIGN_FIRST = re.compile(rf"([€$£])[ \t]*([-−+]?{_DIGITS})(?:([ \t]*)[-–]\3(?:\1[ \t]*)?({_DIGITS}))?"
                         r"((?:[ \t]+(?:Million(?:en)?|Milliarden?)\b)?)")
_AMOUNT_BEFORE = re.compile(r"(?:\d|illion(?:en)?|illiarden?)[ \t]*$")  # the sign after it belongs to it
# the dash of "5 € - 10 €" or "5%-10%": the same unit on both sides, spaced on both sides or on neither
_DASHED = re.compile(rf"(?<=\d)([ \t]*(€|\$|£|%|Euro\b|Dollar\b|Pfund\b|Prozent\b))([ \t]*)[-–]\3(?={_DIGITS}[ \t]*\2)")
_SMALL_COINS = {"euro": {"cent"}, "dollar": {"cent"}, "pfund": {"pence", "penny"}}  # currency -> its hundredths
_DATE_MONTH = "monat"  # marks the month of a written date, which may be read as a number or a name
_ORDINAL_DIGITS = "ordpunkt"  # marks written digits that may be read as an ordinal: "3.", or "23" before a month

# the dash is spaced on both sides or on neither
_RANGE = re.compile(r"(?<![\d.,-])(\d{1,4})(\s*)[-–]\2(\d{1,4})(?![\d-])")
_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?(?!\d)")
_THOUSANDS_POINT = re.compile(r"(?<=\d)\.(?=\d{3}(?!\d))")
_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d)")
_DOTTED = re.compile(r"(?<![\d.])(\d+)\.(?!\d)")
_DAY_OF_MONTH = re.compile(rf"(?<![\d.])(\d{{1,2}})(?=\s+(?:{'|'.join(_MONTHS)})\b)", re.IGNORECASE)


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


class _Token(NamedTuple):
    word: str  # as the text has it
    value: str  # what it is compared as
    kind: str = ""  # "" (a word or written digits), "card", "ord", "decade", "month" or "date"


def _token(word):
    if word.endswith(_DATE_MONTH) and word.removesuffix(_DATE_MONTH).isdecimal():
        return _Token(word, word.removesuffix(_DATE_MONTH), "date")
    if word.endswith(_ORDINAL_DIGITS):  # also after "B12" or "-5": the mark never stays in the compared text
        unmarked = word.removesuffix(_ORDINAL_DIGITS)
        return _Token(unmarked, unmarked)
    if re.fullmatch(r"[+-]?\d+", word):
        return _Token(word, word, "card")
    if word in _MONTHS:
        return _Token(word, str(_MONTHS[word]), "month")
    if word == "ein":
        return _Token(word, word)
    if (n := _value(word)) is not None:
        return _Token(word, str(n), "card")
    decade = re.fullmatch(r"(.+(?:zig|ssig))(ern?)", word)
    if decade and (n := _value(decade[1])) is not None:
        return _Token(word, f"{n}{decade[2]}", "decade")
    if (n := _ordinal(word)) is not None:
        return _Token(word, str(n), "ord")
    return _Token(word, word)


def _written(text):
    """Dates, ranges, thousands points and decimal commas as review_tokens reads numbers, ordinal digits marked."""
    def date(m):
        day, month = int(m[1]), int(m[2])
        return f" {day}{_ORDINAL_DIGITS} {month}{_DATE_MONTH if 1 <= month <= 12 else _ORDINAL_DIGITS} {m[3] or ''} "

    def sign_last(m):
        if _AMOUNT_BEFORE.search(m.string[: m.start()]):
            return m[0]
        amount = f"{m[2]} bis {m[4]}" if m[4] else m[2]
        return f" {amount}{m[5]} {_SIGNS[m[1]]} "

    text = _SIGN_FIRST.sub(sign_last, _DASHED.sub(r"\1 bis ", text or ""))
    text = re.sub("[€$£]", lambda m: f" {_SIGNS[m[0]]} ", text)
    text = _DATE.sub(date, text)
    text = _RANGE.sub(r"\1 bis \3", _DECIMAL_COMMA.sub(".", _THOUSANDS_POINT.sub("", text)))
    text = _DAY_OF_MONTH.sub(rf"\1{_ORDINAL_DIGITS}", _DOTTED.sub(rf"\1{_ORDINAL_DIGITS} ", text))
    return text.replace("%", " Prozent ")


def _split(unit):
    """"3mal" and "dreimal" as their number and word; "manchmal" stays whole."""
    found = _COUNTED.fullmatch(unit)
    if found and (found[1] == "ein" or re.fullmatch(r"-?\d+", found[1]) or _value(found[1]) is not None):
        return [found[1], found[2]]
    return [unit]


def _compounds(tokens):
    """Join what is said in several words: "neunzehnhundert neunundachtzig", "zwölf Millionen", "drei Komma eins vier"."""
    out, i = [], 0
    while i < len(tokens):
        token, after = tokens[i], tokens[i + 1] if i + 1 < len(tokens) else _Token("", "")
        i += 1
        number = re.fullmatch(r"[+-]?\d{1,15}", token.value) and token.kind in ("", "card")
        if (token.kind == after.kind == "card" and token.word.endswith("hundert")
                and int(token.value) >= 1100 and len(after.value) <= 2):
            token, i = _Token(token.word, str(int(token.value) + int(after.value)), "card"), i + 1
        elif after.value in _SCALES and (number or token.word in _ARTICLES):
            n = int(token.value) if number else 1
            token, i = _Token(token.word, str(n * _SCALES[after.value]), "card"), i + 1
        elif number and after.value == "komma" and i + 1 < len(tokens) and _is_fraction(tokens[i + 1]):
            fraction, i = tokens[i + 1].value, i + 2
            if len(fraction) == 1:
                while i < len(tokens) and len(tokens[i].value) == 1 and _is_fraction(tokens[i]):
                    fraction, i = fraction + tokens[i].value, i + 1
            token = _Token(token.word, f"{token.value}.{fraction}", token.kind)
        out.append(token)
    return _amounts(_counted(_signed(out)))


def _signed(tokens):
    """Join "minus" to the whole number after it, once "drei Komma fünf" or "zwölf Millionen" is one token."""
    out = []
    for token in tokens:
        if out and out[-1].word == "minus" and token.kind in ("", "card") and re.fullmatch(r"\d+(\.\d+)?", token.value):
            out[-1] = _Token("minus", f"-{token.value}", "card")
        else:
            out.append(token)
    return out


def _counted(tokens):
    """"3mal", "3 Mal" and "dreimal" as one unit. A dotted number is an ordinal there, as in "das 3. Mal"."""
    out = []
    for token in tokens:
        before = out[-1] if out else _Token("", "")
        if _COUNTING_WORD.fullmatch(token.word) and (before.kind == "card" or before.word == "ein"):
            number = "1" if before.word == "ein" else before.value
            out[-1] = _Token(before.word + token.word, number + token.word)
        else:
            out.append(token)
    return out


def _amounts(tokens):
    """One spelling for money: "neunzehn Euro neunzig" as "19.90 euro", "0,50 €" as "50 cent"."""
    def word(i):
        return tokens[i].word if i < len(tokens) else ""

    def coins(i, named=False):
        """The hundredths said at i, or None. Without "Cent" after them they have two digits ("1 Euro, 1 Stunde" loses
        its comma), and neither a day nor the next amount is one."""
        if word(i) == "ein" and word(i + 1) in _SMALL_COINS[currency]:
            return 1
        if i < len(tokens) and _is_fraction(tokens[i]) and len(tokens[i].value) <= 2:
            after = word(i + 1)
            if named or after in _SMALL_COINS[currency] or (
                    len(tokens[i].value) == 2 and after not in _SMALL_COINS
                    and (i + 1 == len(tokens) or tokens[i + 1].kind not in ("date", "month"))):
                return int(tokens[i].value)

    out, i = [], 0
    while i < len(tokens):
        token, currency = tokens[i], word(i + 1)
        number = token.kind in ("", "card") and re.fullmatch(r"-?\d+(\.\d{1,2})?", token.value)
        if currency not in _SMALL_COINS or not (number or token.word == "ein"):
            out.append(token)
            i += 1
            continue
        value, i = token.value if number else "1", i + 2
        cents = None
        if "." not in value:
            if word(i) == "und" and word(i + 2) in _SMALL_COINS[currency]:
                cents = coins(i + 1, named=True)
                i += 3 if cents is not None else 0
            elif (cents := coins(i)) is not None:
                i += 2 if word(i + 1) in _SMALL_COINS[currency] else 1
        if cents is None and not number:
            out += [token, tokens[i - 1]]  # "ein Euro": the article, as the other text may write it
            continue
        whole, _, fraction = value.partition(".")
        fraction = f"{cents:02d}" if cents is not None else fraction.ljust(2, "0") if fraction else ""
        if currency == "euro" and whole == "0" and fraction not in ("", "00"):
            out += [_Token(str(int(fraction)), str(int(fraction)), "card"), _Token("cent", "cent")]
        else:
            amount = whole if fraction in ("", "00") else f"{whole}.{fraction}"
            out += [_Token(amount, amount, "card"), _Token(currency, currency)]  # "1,00" is a written 1
    return _once_in_a_range(out)


def _once_in_a_range(tokens):
    """"fünf Euro bis zehn Euro" as "5 bis 10 euro", and percentages alike."""
    out = list(tokens)
    for i in range(len(tokens) - 5, -1, -1):
        first, currency, to, second, again = tokens[i : i + 5]
        numbers = (first.value.lstrip("-")[:1].isdigit() or first.word == "ein") and second.value.lstrip("-")[:1].isdigit()
        if numbers and currency.word in (*_SMALL_COINS, "prozent") and to.word == "bis" and again.word == currency.word:
            del out[i + 1]
    return out


def _is_fraction(token):
    return token.value.isdecimal() and token.kind in ("", "card")


def _may_be_verb(tokens, i):
    """An "achte" with no article before it."""
    return tokens[i].word in _EIGHTH and (i == 0 or tokens[i - 1].word not in _DETERMINERS)


def _is_one(tokens, i):
    """A written 1 that an article may say; the day of a date is not one."""
    return tokens[i].word == "1" and (i + 1 == len(tokens) or tokens[i + 1].kind != "date")


def units(ref, heard):
    """The words of both texts, with numbers as digits where they say the same as the other text's."""
    pair = [_compounds([_token(u) for unit in review_tokens(_written(text)) for u in _split(unit)]) for text in (ref, heard)]
    # A month name is a number only against a written date's month.
    out = [[t.word if t.kind == "month" else t.value for t in side] for side in pair]
    ref_tokens, heard_tokens = pair
    matcher = SequenceMatcher(None, [t.value for t in ref_tokens], [t.value for t in heard_tokens], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if i2 - i1 != j2 - j1:
            continue
        for i, j in zip(range(i1, i2), range(j1, j2)):
            a, b = ref_tokens[i], heard_tokens[j]
            if tag == "equal":
                kinds = {a.kind, b.kind}
                if kinds == {"month", "date"}:
                    out[0][i], out[1][j] = a.value, b.value
                elif kinds == {"ord", "card"} or (kinds == {"ord"} and a.word != b.word
                                                  and (_may_be_verb(ref_tokens, i) or _may_be_verb(heard_tokens, j))):
                    out[0][i], out[1][j] = a.word, b.word
            elif _is_one(ref_tokens, i) and b.word in _ARTICLES:
                out[1][j] = "1"
            elif _is_one(heard_tokens, j) and a.word in _ARTICLES:
                out[0][i] = "1"
    return out[0], out[1]
