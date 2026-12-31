"""German."""
import re

ABBREVIATIONS = frozenset({"nr", "bzw", "ca", "ggf", "vgl", "str", "evtl", "inkl", "bzgl", "sog", "frl", "mio", "mrd", "z.b", "d.h", "u.a",
                           "febr", "feb", "aug", "sept", "septbr", "okt", "nov", "dez", "jahrh", "jh", "bd"})
CAPITALISED_ABBREVIATIONS = frozenset({"Hr", "Fr"})  # Herr, Frau; "hr." is an hour and may end a sentence
# nouns that "23." counts ("am 23. Mai"); compounds count by their last part
ORDINAL_NOUNS = re.compile(
    r"(?:Januar|Jänner|Februar|Feber|März|Merz|April|Mai|Juni|Junius|Juli|Julius|August|September|Septbr|Oktober|October|November|Dezember|December"
    r"|Jan|Feb|Febr|Aug|Sept|Okt|Nov|Dez|Jh|Jahrh|Jahrhunderts?|Jahrtausends?|Jahrzehnts?|Stock|Stockwerk|Etage|Kapitels?|Teil|Band|Akt|Szene|Auflage|Dynastie|Lebensjahre"
    r"|Mal|Male|Klasse|Grad|Weltkriegs?|\w*(?:[Jj]ahr(?:es)?|[Tt]ag(?:es)?|[Kk]ompa(?:g)?nie|[Bb]ataillons?|[Rr]egiments?|[Dd]ivision|[Aa]rmee(?:korps)?))\b")

PRONOUNS = frozenset({"ich", "mich", "dich", "du", "er", "es", "sie", "mir", "dir", "ihn", "ihm", "ihr", "ihnen", "wir", "uns", "euch"})
FIRST_PERSON = ("ich", "mich", "mir")


def _ordinal(before):
    """True when before ends in a one or two digit number that is not the end of "3,50" or "10:15"."""
    return bool(re.search(r"(?<![\w.])(?<!\d[,:])\d{1,2}$", before))


def joins(before, after):
    """True when the full stop between before and after does not end a sentence, where the word alone does not tell:
    "Hr.", "Hauptstr.", "Jan." in "12. Jan." (alone it is a name), and an ordinal before its noun."""
    found = re.search(r"[\w.]+$", before)
    word = found.group() if found else ""
    return (word in CAPITALISED_ABBREVIATIONS or len(word) > 3 and word.lower().endswith("str")
            or word == "Jan" and before.endswith(". Jan") and _ordinal(before.removesuffix(". Jan"))
            or _ordinal(before) and bool(ORDINAL_NOUNS.match(after)))


_ORDINAL_WORD = r"(?:erst|zweit|dritt|viert|fünft|sechst|siebte|siebent|acht|neunt|zehnt|elft|zwölft|\w+zehnt|\w+(?:zig|ßig)st)e?[rs]"
_NUMBER = r"(?:[0-9]+|[ivxlc]+)(?!\w)"
_TITLE = r"(?:\s*[.:–—]|\s+-)\s*\S.{0,30}"  # "Prolog-Programme" is a compound, no title
# A title follows punctuation, or starts with a capital and ends without a full stop: German nouns have capitals, so prose
# ("Teil der Gruppe", "Teil 2 Millionen Euro fehlen.") is no heading
CHAPTER_HEADING = (rf"(?:(?:kapitel|teil)\s+{_NUMBER}|{_ORDINAL_WORD}\s+(?:kapitel|teil))"
                   rf"(?:{_TITLE}|\s+(?-i:[A-ZÄÖÜ„»]).{{0,30}}(?<![.,;])|[.:])?"
                   rf"|(?:prolog|epilog|vorwort)(?:{_TITLE}|[.:])?")
VOLUME_HEADING = rf"teil\s+{_NUMBER}|{_ORDINAL_WORD}\s+teil\b"

# Common German words. Left out: words that English or Dutch prose also uses (die, war, man, in, was).
WORDS = frozenset("""
aber auch auf aus bei bitte danke das dass daß dein dem der dich diese diesem diesen dieser dieses dir doch durch
ein eine einem einen einer etwas für gegen geht gibt habe haben hatte heute ich ihm ihn ihnen ihr ihre immer ist jetzt kann kein
keine können mein meine mich mir mit muss möchte nach nein nicht nichts noch nur oder ohne sagte schon sehr seine
sich sie sind sollte uns und über weil wenn wieder wir wird wollte wurde zu zum zur zwischen
""".split())
# Also used by Danish, Dutch or Luxembourgish, or joining names: they count, but never decide without another word.
WEAK_WORDS = frozenset("der dir doch mir mit noch und".split())
LETTERS = "äöüß"  # names have them too, so they only add to a German word
