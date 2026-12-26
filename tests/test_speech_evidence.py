"""Speech evidence must survive Unicode and a change of generation or review path."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kakapo import agent_tools, director
from kakapo.casting.design import words_error
from kakapo.runtime.verify import error_rate
from kakapo.studio.narration import TTSReq, _prepare, line_request
from kakapo.tts.engine import language


@pytest.mark.parametrize("lang, text, different", [
    ("ru", "Доброе утро!", "тишина"),
    ("ar", "صباح الخير", "مرحبا"),
    ("ko", "안녕하세요", "반갑습니다"),
    ("ja", "おはよう", "さようなら"),
    ("ja", "今日は", "今日も"),
    ("hi", "की", "कि"),
    ("zh", "请找 Alice", "请找 Bob"),
    ("zh", "损失 -20%", "损失 20"),
])
def test_no_silent_or_unrelated_matches(lang, text, different):
    for heard in (different, "", text):
        rate, unit, diffs = agent_tools.error_rate(text, heard, lang)
        assert (rate == 0) == (text == heard)
        assert (words_error(text, heard, lang) == 0) == (text == heard)
        assert (error_rate(text, heard, lang) == 0) == (text == heard)
        assert (agent_tools.verdict(text, heard, rate, unit, diffs)["verdict"] == "pass") == (text == heard)


def test_no_evidence_is_inconclusive():
    rate, unit, diffs = agent_tools.error_rate("…", "", "ko")
    assert rate is None
    assert agent_tools.verdict("…", "", rate, unit, diffs)["verdict"] == "check"
    assert words_error("…", "", "ko") > 0 and error_rate("…", "", "ko") > 0


@pytest.mark.parametrize("words, lang", [
    ("アイス", "ja"), ("김치", "ko"), ("молоко", "ru"), ("صباح", "ar"),
])
def test_worker_language(words, lang):
    assert language(words) == lang.upper()


def test_language_is_part_of_speech_request_but_existing_keys_survive():
    line = {"text": "Bonjour", "voice": "V"}
    req = line_request(line)
    assert "lang" not in req
    fr = line_request(dict(line, req=req, lang="fr-CA"))
    assert fr["lang"] == "fr"
    assert line_request(dict(line, req=fr, lang="en")) == fr
    how, _ = _prepare(TTSReq(**fr), {"words": False, "sounds": False, "takes": False}, 1.)
    assert how["lang"] == "fr"
    assert "fr" in director.lang_of(line["text"], "fr")
    assert "Chinese" not in director.lang_of("…")


def test_mcp_uses_recognizer_evidence_and_reports_partial_checks():
    session = Mock()
    session.places.check.side_effect = lambda path, **kw: path
    session.choose.return_value = (SimpleNamespace(name="Test", id="test.asr"), None)
    session.run.return_value = {"items": [
        {"ok": True, "text": "salut", "segments": [], "flags": ["truncated"]},
        {"ok": True, "text": "salut", "segments": []},
        {"ok": True, "text": "", "segments": []},
    ]}
    take = {"audio": "/tmp/line", "text": "salut", "lang": "fr-CA"}
    result = agent_tools.Tools(session).verify({"takes": [take, take, take]})
    assert [line["verdict"] for line in result["takes"]] == ["check", "pass", "fail"]
    assert result["takes"][1]["language"] == "fr"
    session.choose.assert_called_once_with("transcribe/1", ["lang:fr"])
    for fields in ({"mood": "sad"}, {"reference": True}):
        assert agent_tools.verdict("salut", "salut", 0, "words", [], **fields)["verdict"] == "check"


def test_book_checks_only_use_a_ready_recognizer_in_the_chapter_policy():
    from threading import Lock

    from kakapo.speech_models import Scorer
    from kakapo.studio.book_workflow import BookWorkflow

    workflow = BookWorkflow.__new__(BookWorkflow)
    workflow.checker = Scorer()
    workflow.checker_lock = Lock()
    workflow.engine = SimpleNamespace(root="/tmp")
    workflow.takes = Mock()
    workflow.shelf = Mock()
    workflow.shelf.get.return_value = {"lang": "fr"}
    project = workflow.shelf.chapters.find.return_value
    plans = workflow.plans = Mock()
    plans.ready.return_value = {"demo"}
    plans.local_choice.return_value.plugin.using.return_value.id = "demo"
    row = {"ok": True, "segments": [{"text": "Salut."}], "lang": "fr"}
    plans.pool.run.return_value = {"items": [row]}
    check = lambda: workflow.check_line("take.wav", {"req": {"text": "Salut"}}, "book", 1)
    assert check() == {"model": "demo", "language": "fr", "heard": "Salut.", "unit": "words", "cer": 0, "extra": 0}
    plans.local_choice.assert_called_once_with("transcribe/1", ["lang:fr"], {"demo"}, project, step="judge")
    row["flags"] = ["truncated"]
    assert check() is None
    plans.local_choice.return_value = None
    assert check() is None
    workflow.takes.heard.assert_called_once()


def test_translation_timing_uses_measured_speaker_and_destination_language():
    from kakapo.studio.conversation.shared_translate import _cast_rates, _prompt

    clip = SimpleNamespace(payload={"text": "Bonjour tout le monde", "speaker": "A", "lang": "fr"}, kind="speech",
                           status="ok", take="one", trim={})
    project = SimpleNamespace(clips={"1": clip})
    store = SimpleNamespace(take_dur=lambda take: 1.)
    rates = _cast_rates(project, store, "fr")
    assert rates == {"A": 4}
    assert not _cast_rates(project, store, "es")
    prompt, _ = _prompt("en", "fr", [{"text": "Good morning", "dur_s": 2., "speaker": "A"}], "", rates=rates)
    assert '"limit": 8' in prompt
