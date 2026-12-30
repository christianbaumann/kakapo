"""A German line's digits compare equal with the spoken words a recogniser writes for them."""

from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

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
    workflow.shelf.get.return_value = {"lang": lang}
    workflow.shelf.chapters.find.return_value = SimpleNamespace(policy="personal")

    check = workflow.check_line("take.wav", {"req": {"text": text}}, "book", 1)

    plugin, _, items = pool.run.call_args.args
    assert (plugin.id, items[0]["lang"]) == (model, lang)
    assert (check["model"], check["cer"]) == (model, 0)
