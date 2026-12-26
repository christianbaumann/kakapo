"""Profile selection and project-scoped comparisons with disposable stand-in workers."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kakapo import agent_tools, audio_review, books
from kakapo.reviewer import speech_profiles as profiles
from kakapo.studio.listening import ListeningPass


def bundle():
    return {
        "schema": profiles.SCHEMA,
        "speakers": {"studio.new-space": dict(dim=2, weak=.5, separation=.12, neutral=.83, expressive=.68)},
        "emotions": {"studio.actor": dict(labels=["a", "b"], aliases={"warm": "a"}, strong=.75, weak=.08, contrast=.3, rise=.25)},
        "recognizers": {"studio.asr": dict(error=.1, units_per_second={"fr": 3})},
    }


@pytest.fixture
def configured(monkeypatch, tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(bundle()))
    active = profiles._load(str(path))
    monkeypatch.setattr(profiles, "RECOGNIZERS", active["recognizers"])
    monkeypatch.setattr(profiles, "SPEAKERS", active["speakers"])
    monkeypatch.setattr(profiles, "EMOTIONS", active["emotions"])


@pytest.mark.parametrize("row, field, value", [
    ("speakers", "dim", True), ("speakers", "weak", .8), ("speakers", "separation", 0),
    ("emotions", "aliases", {"alias": "bad"}), ("emotions", "neutral", "other"),
    ("emotions", "labels", [["a"], "b"]), ("emotions", "weak", float("nan")),
    ("recognizers", "error", 1), ("recognizers", "units_per_second", {"FR": 3}),
])
def test_invalid_file_cannot_partially_override_another_profile(row, field, value, tmp_path):
    doc = bundle()
    next(iter(doc[row].values()))[field] = value
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(doc))
    with pytest.warns(RuntimeWarning, match="Invalid speech profiles"):
        assert profiles._load(str(path)) == profiles._load(None)


def plugin(name, space="studio.new-space", dim=2, labels=("a", "b")):
    return SimpleNamespace(id=name, name=name, op=lambda _: SimpleNamespace(space=space, dim=dim, labels=labels))


def test_review_requires_a_matching_measurement(configured):
    assert profiles.speaker(plugin("anything")).weak == .5
    assert profiles.speaker(plugin("anything", dim=3)) is None
    assert profiles.speaker(plugin("anything", space="another")) is None
    profile = profiles.emotion(plugin("studio.actor"))
    assert profile.target("warm") == "a"
    assert not profile.accepts({"a": .1})
    assert not profile.accepts({"a": float("nan"), "b": 1.})
    assert profile.accepts({"a": .1, "b": .9})
    assert profiles.emotion(plugin("studio.actor", labels=("a", "b", "other"))) is None
    assert profiles.emotion(plugin("other")) is None
    assert profiles.match([1, 0], [float("nan"), 1]) is None
    assert profiles.match([0, 0], [1, 0]) is None
    assert profiles.match([1, 0], [1]) is None


def test_new_thresholds_do_not_relax_the_reference_or_silence_guards(configured):
    assert books.mark({"cer": .15, "model": "studio.asr"})["flag"]
    assert not books.mark({"cer": .15, "model": "other"})["flag"]
    assert books.mark({"cer": .01, "extra": 10, "model": "studio.asr"})["flag"]
    report = audio_review.review({"fault": "silent"}, "hello", speaker_profile=profiles.speaker(plugin("any")))
    assert report["status"] == "retry"


def test_local_reports_honor_language_and_provider(configured):
    signal = dict(clipped_frames=0, internal_gap_s=0)
    settings = dict(speaker_profile=profiles.speaker(plugin("any")), emotion_profile=profiles.emotion(plugin("studio.actor")),
                    recognition_profile=profiles.recognition("studio.asr"))
    result = audio_review.review(signal, "bonjour", words=[("ah", 0., 1.)] * 6, language="fr-CA",
                                 similarity=.4, mood="warm", scores={"a": .05, "b": .95}, **settings)
    assert {x["code"] for x in result["issues"]} == {"rushed", "voice", "delivery"}
    assert not audio_review.review(signal, "casa", words=[("ah", 0., 1.)] * 6, language="it", **settings)["issues"]
    assert not audio_review.review(signal, "hello", mood="warm", scores={"a": .10, "b": .90}, **settings)["issues"]


def test_studio_declines_unknown_profile_before_running_the_worker(configured):
    executor = Mock()
    executor.local_choice.return_value.plugin.using.return_value = plugin("new", space="unknown")
    session = ListeningPass(executor, object())
    for op in ("embed_speaker/1", "emotion/1"):
        missing = {}
        assert session.run({}, missing, op, ["a.wav"]) == []
        assert missing == {op: "uncalibrated_model"}
    executor.pool.run.assert_not_called()


@pytest.mark.parametrize("case,want", [("ok", "pass"), ("changed", "fail"), ("unknown", "check"), ("truncated", "check"), ("invalid", "check")])
def test_mcp_routes_comparison_by_capability_and_preserves_incomplete_results(configured, case, want):
    session = Mock()
    session.places.check.side_effect = lambda path, **kw: path
    workers = {"transcribe/1": plugin("studio.asr"), "emotion/1": plugin("studio.actor"),
               "embed_speaker/1": plugin("alternative", dim=3 if case == "unknown" else 2)}
    session.choose.side_effect = lambda op, *rest: (workers[op], None)

    def run(provider, op, items, **kwargs):
        assert provider == workers[op]
        if op == "transcribe/1":
            return dict(items=[dict(ok=True, text="bonjour")])
        results = []
        for item in items:
            take = item["audio"] == "clip.wav"
            row = dict(ok=True, key=item["key"])
            if op == "emotion/1":
                row["scores"] = {"a": .9, "b": .1}
            else:
                row["vector"] = [1., 0.] if take or case != "changed" else [0., 1.]
                if not take and case == "truncated":
                    row["flags"] = ["truncated"]
                if not take and case == "invalid":
                    row["vector"] = [0., 0.]
            results.append(row)
        return {"items": results[::-1]}

    session.run.side_effect = run
    result = agent_tools.Tools(session).verify({"takes": [dict(audio="clip.wav", reference="ref.wav", text="bonjour", lang="fr", mood="warm")]})
    assert result["takes"][0]["verdict"] == want
    assert result["takes"][0]["emotion_model"] == "studio.actor"
    assert "vector" not in json.dumps(result)
    session.scorer.assert_not_called()


def test_bundled_profiles_match_real_operation_metadata():
    from kakapo.runtime import registry

    reg = registry.load(backend="mlx", installed=False)
    assert profiles.speaker(reg.get("funasr.paraformer-zh")) == profiles.DEFAULT_SPEAKER
    assert profiles.emotion(reg.get("astar.meralion-ser")) == profiles.DEFAULT_EMOTION
