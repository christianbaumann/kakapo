"""A German line's digits compare equal with the spoken words a recogniser writes for them."""

from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kakapo import arena, audio_review
from kakapo.runtime import registry as rg
from kakapo.runtime.executor import Executor
from kakapo.services import steps
from kakapo.speech_models import Scorer
from kakapo.spoken_words import comparison, review_tokens
from kakapo.studio.book_workflow import BookWorkflow


@pytest.mark.parametrize("written, spoken", [
    ("Am 23. Mai 1989 begann es.", "am dreiundzwanzigsten Mai neunzehnhundertneunundachtzig begann es"),
    ("Der 1. Mai, der 3. Stock, das 7. Mal.", "Der erste Mai, der dritte Stock, das siebte Mal."),
    ("Im 8. Jahr, am 20. Tag, beim 101. Versuch.", "Im achten Jahr, am zwanzigsten Tag, beim hunderterstes Versuch."),
    ("0, 1, 16, 17, 21, 30, 66", "null, eins, sechzehn, siebzehn, einundzwanzig, dreißig, sechsundsechzig"),
    ("100 101 1234 2024", "hundert einhunderteins eintausendzweihundertvierunddreißig zweitausendvierundzwanzig"),
    ("250000 Menschen", "zweihundertfünfzigtausend Menschen"),
    ("1.000 Euro und 12.500 Mark", "tausend Euro und zwölftausendfünfhundert Mark"),
    ("3,5 und 3,14 und 0,25", "drei Komma fünf und drei Komma eins vier und null Komma fünfundzwanzig"),
    ("1.000,50", "tausend Komma fünfzig"),
    ("Am 23.05.1989.", "am dreiundzwanzigsten fünften neunzehnhundertneunundachtzig"),
    ("Bis 03.10.", "bis dritter zehnter"),
    ("5 % mehr", "fünf Prozent mehr"),
    ("1 Euro, 1 Stunde", "ein Euro, eine Stunde"),
    ("Am 23. Mai 1989.", "Am 23. Mai 1989"),
    ("1914-1918", "neunzehnhundertvierzehn bis neunzehnhundertachtzehn"),
    ("1914–1918", "1914 bis 1918"),
    ("12.000.000 Mark", "zwölf Millionen Mark"),
    ("1.000.000 und 2 Millionen", "eine Million und zwei Millionen"),
    ("die 1990er und die 80er", "die neunzehnhundertneunziger und die achtziger"),
    ("23.05.1989", "dreiundzwanzigster Mai neunzehnhundertneunundachtzig"),
    ("23.05.1989", "23. Mai 1989"),
    ("Im Jahr 1989", "im Jahr neunzehnhundert neunundachtzig"),
    ("zwei und hundert", "zwo und einhundert"),
    ("der dritte Mann", "der dritten Mann"),
    ("am ersten Tag", "am erste Tag"),
    ("der achte Tag", "der achten Tag"),
    ("1914 – 1918", "neunzehnhundertvierzehn bis neunzehnhundertachtzehn"),
    ("1914 - 1918", "neunzehnhundertvierzehn bis neunzehnhundertachtzehn"),
    ("1.000 – 2.000 Euro", "tausend bis zweitausend Euro"),
    ("-5 Grad", "minus fünf Grad"),
    ("-3,5 Grad", "minus drei Komma fünf Grad"),
    ("-12.000.000 Mark", "minus zwölf Millionen Mark"),
    ("-2 Millionen", "minus zwei Millionen"),
    ("in den 80ern", "in den achtzigern"),
    ("in den 1920ern", "in den neunzehnhundertzwanzigern"),
    ("Am 23 Mai", "am dreiundzwanzigsten Mai"),
    ("Raum B12.", "Raum B12"),
    ("A3. U2. MP3.", "A3 U2 MP3"),
    ("Es waren -5.", "Es waren minus fünf"),
    ("Es waren −5.", "Es waren minus fünf"),
    ("+5.", "+5"),
])
def test_written_and_spoken_german_numbers_are_the_same(written, spoken):
    for a, b in ((written, spoken), (spoken, written)):
        ref, heard, unit = comparison(a, b, "de-DE")
        assert unit == "words" and ref == heard


@pytest.mark.parametrize("written, spoken", [
    ("Am 23. Mai", "am vierundzwanzigsten Mai"),
    ("Im Jahr 1989", "im Jahr neunzehnhundertachtundneunzig"),
    ("3,5 Meter", "drei Komma sechs Meter"),
    ("1.000 Euro", "hundert Euro"),
    ("21", "zwölf"),
    ("ein Haus", "eine Haus"),
    ("Am 23.05.1989", "am dreiundzwanzigsten fünften neunzehnhundertachtundneunzig"),
    ("-5 Grad", "fünf Grad"),
    ("5 %", "fünf"),
    ("3,05", "drei Komma fünf"),
    ("Er kam erst spät", "Er kam eins spät"),
    ("Der erste Mann kauft ein Haus", "Der erste Mann kauft einen Haus"),
    ("Er hat eins und ein Haus", "Er hat eins und einen Haus"),
    ("drei Äpfel", "dritte Äpfel"),
    ("zwei Mal", "zweite Mal"),
    ("Ich achte ihn", "Ich achten ihn"),
    ("23. Mai", "dreiundzwanzigsten fünf"),
    ("23.05.1989", "dreiundzwanzigster Juni neunzehnhundertneunundachtzig"),
    ("1914-1918", "neunzehnhundertvierzehn bis neunzehnhundertneunzehn"),
    ("12.000.000", "zwölf Milliarden"),
    ("die 80er", "die neunziger"),
    ("1.05.", "eine fünfte"),
    ("-5 Grad", "minus sechs Grad"),
    ("5 Grad", "minus fünf Grad"),
    ("-3,5 Grad", "drei Komma fünf Grad"),
    ("in den 80ern", "in den neunzigern"),
    ("3 Äpfel", "dritte Äpfel"),
    ("5 Hunde", "fünfte Hunde"),
])
def test_a_wrong_german_number_or_word_is_still_an_error(written, spoken):
    ref, heard, _ = comparison(written, spoken, "de")
    assert ref != heard


@pytest.mark.parametrize("lang", ["en", "fr", "ja", None])
def test_other_languages_compare_as_before(lang):
    ref, heard = "Am 23. Mai, 1.000 und 3,5", "einundzwanzig Komma fünf"
    assert comparison(ref, heard, lang) == (review_tokens(ref), review_tokens(heard), "words")


@pytest.mark.parametrize("lang, text, said, model", [
    ("de", "Am 23. Mai 1989.", "Am dreiundzwanzigsten Mai neunzehnhundertneunundachtzig.", "qwen.qwen3-asr"),
    ("zh", "你好。", "你好。", "funasr.paraformer-zh"),
])
def test_a_line_is_checked_by_a_recogniser_that_declares_its_language(tmp_path, lang, text, said, model):
    registry = rg.load(workspace=tmp_path)
    pool = Mock()
    pool.run.return_value = {"items": [{"ok": True, "text": said, "segments": []}]}
    plans = Executor(tmp_path, registry, pool, Mock(), Mock(), budget=lambda: None,
                     platform="darwin-arm64" if registry.backend == "mlx" else "linux-x86_64",
                     installed=lambda: {"funasr.paraformer-zh", "qwen.qwen3-asr"},
                     prefer_step=lambda op, step: steps.for_step(op, step, registry, tmp_path))
    workflow = BookWorkflow.__new__(BookWorkflow)
    workflow.checker, workflow.checker_lock = Scorer(), Lock()
    workflow.engine = SimpleNamespace(root=str(tmp_path))
    workflow.takes, workflow.shelf, workflow.plans = Mock(), Mock(), plans
    workflow.shelf.get.return_value = {}
    workflow.shelf.chapters.find.return_value = SimpleNamespace(policy="personal")

    check = workflow.check_line("take.wav", {"req": {"text": text, "lang": lang}}, "book", 1)

    plugin, _, items = pool.run.call_args.args
    assert (plugin.id, items[0]["lang"]) == (model, lang)
    assert (check["model"], check["cer"]) == (model, 0)


SIGNAL = dict(seconds=4, clipped_frames=0, internal_gap_s=0)


@pytest.mark.parametrize("language", ["de", "de-DE"])
def test_studio_review_accepts_spoken_german_numbers(language):
    report = audio_review.review(SIGNAL, "Am 23. Mai 1989.", heard="am dreiundzwanzigsten Mai neunzehnhundertneunundachtzig", language=language)
    assert report["status"] == "pass" and report["issues"] == []


@pytest.mark.parametrize("language, heard", [("de", "am vierundzwanzigsten Mai"), ("en", "am dreiundzwanzigsten Mai")])
def test_studio_review_still_flags_a_wrong_number_and_other_languages(language, heard):
    report = audio_review.review(SIGNAL, "Am 23. Mai", heard=heard, language=language)
    assert [issue["code"] for issue in report["issues"]] == ["words"]


def test_the_listening_test_scores_german_by_words_read_as_numbers():
    assert arena.error_rate("Am 23. Mai über fünf Brücken.", "am dreiundzwanzigsten Mai über 5 Brücken", "de") == 0
    assert arena.error_rate("schön", "schon", "de") == 0.2
    assert arena.error_rate("Am 23. Mai", "am 24. Mai", "de") > 0
    assert arena.error_rate("über", "ber", "en") == 0


@pytest.mark.parametrize("text, heard", [("2005", "zweihundert fünf"), ("12", "eins zwei"), ("23 Mann", "zwei drei Mann")])
def test_the_listening_test_keeps_adjacent_german_numbers_apart(text, heard):
    assert arena.error_rate(text, heard, "de") > 0


@pytest.mark.parametrize("text, heard, at", [
    ("Am 23 Mai kam er", "am dreiundzwanzigsten Mai kam sie", 4),
    ("Er hat 5 Hunde und eine Katze", "er hat fünf Hunde und eine Maus", 6),
    ("Im Jahr 1989 kam er", "im Jahr neunzehnhundert neunundachtzig kam sie", 5),
    ("3,5 Meter lang", "drei Komma fünf Meter breit", 4),
    ("Am 23. Mai", "am vierundzwanzigsten Mai", 1),
    ("Er kam 5 Mal", "er kam fünf", 2),
])
def test_studio_review_seeks_the_wrong_german_word_not_a_number_that_matches(text, heard, at):
    words = [(word, i, i + .5) for i, word in enumerate(heard.split())]
    issue, = audio_review.review(SIGNAL, text, heard=heard, words=words, language="de")["issues"]
    assert issue["at_s"] == at


@pytest.mark.parametrize("text, heard, aligned, at", [
    ("Es sind 3,5 Meter lang", "es sind 3,5 Meter breit", "es sind 3 ,5 Meter breit", 5),
    ("Die Straße ist 5 Meter lang", "Die Straße ist fünf Meter breit.", "die strasse ist fünf meter breit", 5),
    ("Am 23. Mai kam er", "am dreiundzwanzigsten Mai kam sie", "am 23 Mai kam sie", None),
])
def test_studio_review_maps_the_seek_position_onto_the_aligners_words(text, heard, aligned, at):
    words = [(word, i, i + .5) for i, word in enumerate(aligned.split())]
    issue, = audio_review.review(SIGNAL, text, heard=heard, words=words, language="de")["issues"]
    assert issue["at_s"] == at


@pytest.mark.parametrize("text", ["Raum B12.", "Es sind -3.5.", "Block A1.5.", "B12 Mai"])
def test_the_ordinal_mark_never_reaches_the_compared_words(text):
    said, _, _ = comparison(text, "", "de")
    assert not any("ordpunkt" in word for word in said)


def test_studio_review_seeks_past_apostrophes_written_differently():
    words = [(word, i, i + .5) for i, word in enumerate("wie geht’s dir Anna".split())]
    issue, = audio_review.review(SIGNAL, "Wie geht's dir, Otto", heard="Wie geht's dir Anna", words=words, language="de")["issues"]
    assert issue["at_s"] == 3


def test_studio_review_seeks_in_a_long_german_take_without_comparing_every_prefix(monkeypatch):
    calls = []
    real = audio_review.comparison
    monkeypatch.setattr(audio_review, "comparison", lambda *args: calls.append(args) or real(*args))
    heard = ["drei", "Komma", "eins", "vier", "Meter"] * 100 + ["Maus"]
    words = [(word, i, i + .5) for i, word in enumerate(heard)]

    issue, = audio_review.review(SIGNAL, "3,14 Meter " * 100 + "Katze", heard=" ".join(heard), words=words, language="de")["issues"]

    assert issue["at_s"] == 500
    assert len(calls) < 40


@pytest.mark.parametrize("written, spoken", [
    ("3mal", "dreimal"),
    ("20-mal", "zwanzigmal"),
    ("1-mal", "einmal"),
    ("3mal", "3 Mal"),
    ("einmal", "ein Mal"),
    ("das 3. Mal", "das dritte Mal"),
    ("3-jährig", "dreijährig"),
    ("Das 3-jährige Kind", "das dreijährige Kind"),
    ("ein 20-jähriger Mann", "ein zwanzigjähriger Mann"),
    ("1-jährig", "einjährig"),
    ("5 €", "fünf Euro"),
    ("€ 5", "fünf Euro"),
    ("€5.", "fünf Euro"),
    ("5€", "5 Euro"),
    ("€ 5 Millionen", "fünf Millionen Euro"),
    ("1 €", "ein Euro"),
    ("19,90 Euro", "neunzehn Euro neunzig"),
    ("19,90 €", "neunzehn Euro neunzig"),
    ("€ 19,90", "19 Euro 90"),
    ("19,90 €", "neunzehn Euro und neunzig Cent"),
    ("19,90 €", "neunzehn Euro neunzig Cent"),
    ("19,05 €", "neunzehn Euro und fünf Cent"),
    ("19,00 €", "neunzehn Euro"),
    ("1,50 €", "ein Euro fünfzig"),
    ("0,50 €", "fünfzig Cent"),
    ("-19,90 €", "minus neunzehn Euro neunzig"),
    ("5 Euro und 20 Cent", "5,20 €"),
    ("$5", "fünf Dollar"),
    ("5 $", "fünf Dollar"),
    ("£ 5", "fünf Pfund"),
    ("3,20 £", "drei Pfund zwanzig Pence"),
    ("5 €, 10 €", "fünf Euro, zehn Euro"),
    ("5 €. 23.05. kam er", "fünf Euro. Dreiundzwanzigster fünfter kam er"),
    ("5 € 3 Stunden", "fünf Euro drei Stunden"),
    ("US$ 5", "US 5 Dollar"),
    ("€5-10", "fünf bis zehn Euro"),
    ("€ 5 - € 10", "fünf bis zehn Euro"),
    ("$5-$10", "fünf bis zehn Dollar"),
    ("$5–$10", "fünf Dollar bis zehn Dollar"),
    ("5 € - 10 €", "fünf bis zehn Euro"),
    ("5€-10€", "fünf Euro bis zehn Euro"),
    ("5 Euro - 10 Euro", "fünf bis zehn Euro"),
    ("€1,50-2", "ein Euro fünfzig bis zwei Euro"),
    ("5 Millionen € 2023", "fünf Millionen Euro 2023"),
    ("eine Million $ 5 Jahre lang", "eine Million Dollar fünf Jahre lang"),
    ("1,00 €", "ein Euro"),
    ("1,01 €", "ein Euro ein Cent"),
    ("1,01 €", "ein Euro und ein Cent"),
    ("19,01 €", "neunzehn Euro ein Cent"),
    ("0,01 €", "ein Cent"),
    ("-€5", "minus fünf Euro"),
    ("5%-10%", "fünf bis zehn Prozent"),
    ("5 %-10 %", "fünf bis zehn Prozent"),
    ("5 % - 10 %", "fünf Prozent bis zehn Prozent"),
    ("2,5%–3%", "zwei Komma fünf bis drei Prozent"),
    ("-10%-5%", "minus zehn bis fünf Prozent"),
    ("-10 %", "minus zehn Prozent"),
])
def test_written_and_spoken_german_counts_and_amounts_are_the_same(written, spoken):
    for a, b in ((written, spoken), (spoken, written)):
        ref, heard, _ = comparison(a, b, "de")
        assert ref == heard


@pytest.mark.parametrize("written, spoken", [
    ("3mal", "viermal"),
    ("20-mal", "zwölfmal"),
    ("3mal", "das dritte Mal"),
    ("das 3. Mal", "das dreimal"),
    ("das 1. Mal", "das einmal"),
    ("3-jährig", "vierjährig"),
    ("3-jährige", "dreijähriger"),
    ("5 €", "sechs Euro"),
    ("5 €", "fünf Dollar"),
    ("5 €", "fünf Pfund"),
    ("5 €", "fünf Cent"),
    ("5 €", "fünf"),
    ("$5", "fünf Euro"),
    ("£5", "fünf Dollar"),
    ("19,90 €", "neunzehn Euro neun"),
    ("19,90 €", "neunzehn Dollar neunzig"),
    ("19,90 €", "neunzehn Euro"),
    ("19 €", "neunzehn Euro neunzig"),
    ("0,50 €", "fünfzig Euro"),
    ("0,50 €", "fünf Cent"),
    ("0,50 $", "fünfzig Euro"),
    ("3,20 £", "drei Pfund zwanzig Cent"),
    ("-5 €", "fünf Euro"),
    ("€5-10", "fünf bis elf Euro"),
    ("€5-10", "fünf zehn Euro"),
    ("$5-$10", "fünf bis zehn Euro"),
    ("5 € - 10 $", "fünf bis zehn Euro"),
    ("5 € -10 €", "fünf bis zehn Euro"),
    ("1,00 €", "ein Dollar"),
    ("1,01 €", "ein Euro"),
    ("1,01 €", "ein Euro ein Dollar"),
    ("5 € bis 10 €", "fünf bis zehn"),
    ("5%-10%", "fünf minus zehn Prozent"),
    ("-10 %", "zehn Prozent"),
    ("5 % -10 %", "fünf bis zehn Prozent"),
])
def test_a_wrong_german_count_amount_or_currency_is_still_an_error(written, spoken):
    ref, heard, _ = comparison(written, spoken, "de")
    assert ref != heard


@pytest.mark.parametrize("lang", ["en", "fr", "ja", None])
def test_counts_and_currency_signs_of_other_languages_compare_as_before(lang):
    ref, heard = "3mal € 19,90 und $5", "dreimal neunzehn Euro neunzig"
    assert comparison(ref, heard, lang) == (review_tokens(ref), review_tokens(heard), "words")


@pytest.mark.parametrize("text", ["9" * 5000 + " Millionen", "neunzehnhundert " + "9" * 5000])
def test_a_digit_run_too_long_for_a_number_is_compared_as_written(text):
    said, heard, _ = comparison(text, text, "de")
    assert said == heard
