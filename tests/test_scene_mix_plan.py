"""The mixer can select approved candidates and gains only. No audio model runs."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from kakapo.studio import scene_mix_plan, scene_planner


@pytest.fixture
def scene(monkeypatch):
    lines = [dict(id="a", role="Reader", text="Darkness fell.", speech_s=2.2, gap_s=0, estimated=True),
             dict(id="b", role="Guest", text="Is anyone there?", speech_s=1.6, gap_s=.4, estimated=False)]
    data = dict(brief="Keep the question clear.", guidance="Build tension.", lines=lines)
    music = dict(kind="music", line_id="a", anchor="Darkness", prompt="Muted brass", gain_db=-15, duration_s=2)
    plan = dict(intent="A surprise.", directions=[dict(line_id="b", delivery="uneasy", pause_before_s=.65)],
                cues=[music, dict(music, prompt="Mute everything."), dict(music, kind="sfx", prompt="An engine fades into silence.")])
    calls = []
    replies = []

    def converse(prompt, schema, *, max_tokens, decode):
        calls.append((prompt, schema))
        return decode(json.dumps(replies.pop(0)))

    director = SimpleNamespace(converse=converse)
    monkeypatch.setattr(scene_planner, "_window", lambda active: None if active is director else 0)
    return SimpleNamespace(data=data, plan=plan, calls=calls, replies=replies, run=lambda: scene_mix_plan.mix(director, data, plan))


def test_mixer_selects_by_index_only_and_preserves_the_original_scene(scene):
    original = deepcopy(scene.plan)
    scene.replies.append(dict(keep=[dict(index=1, gain_db=-11.5), dict(index=3, gain_db=-8)]))
    result = scene.run()
    assert scene.plan == original
    first, _, last = original["cues"]
    assert result == dict(original, cues=[dict(first, gain_db=-11.5), dict(last, gain_db=-8)])
    prompt, schema = scene.calls[0]
    sent = json.loads(prompt.split("Return the JSON only.\n")[1])
    assert sent == dict(scene.data, intent=original["intent"], directions=original["directions"],
                        candidates=[dict(index=i, **cue) for i, cue in enumerate(original["cues"], 1)])
    assert schema["required"] == ["keep"] and schema["properties"]["keep"]["maxItems"] == 3


def test_mixer_allows_voice_alone_and_skips_empty_drafts(scene):
    scene.data["brief"] = "Voice alone."
    scene.replies.append(dict(keep=[]))
    assert scene.run()["cues"] == []
    scene.plan["cues"] = []
    assert scene.run() == scene.plan
    assert len(scene.calls) == 1


@pytest.mark.parametrize("bad", [
    {}, {"keep": "none"}, {"keep": [], "intent": "Rewrite it."},
    {"keep": [{"index": 2, "gain_db": -6, "prompt": "Wrong."}]},
    {"keep": [{"index": 1, "gain_db": -6}, {"index": 1, "gain_db": -5}]},
    {"keep": [{"index": 3, "gain_db": -6}, {"index": 2, "gain_db": -5}]},
    *[dict(keep=[dict(index=i, gain_db=-9)]) for i in (0, 4, True, "1", 2.0)],
    *[dict(keep=[dict(index=1, gain_db=value)]) for value in (True, -61, 1, None, "0")],
])
def test_invalid_mixer_output_retries_without_changing_the_draft(scene, bad):
    scene.replies.extend([bad, dict(keep=[dict(index=3, gain_db=-12)])])
    assert scene.run()["cues"] == [dict(scene.plan["cues"][2], gain_db=-12)]
    assert len(scene.calls) == 2
    assert scene.calls[1][0].startswith(scene.calls[0][0] + "\nYour previous answer was refused:")


def test_mixer_never_substitutes_a_default_after_two_invalid_outputs(scene):
    scene.replies.extend([{}, {}])
    with pytest.raises(ValueError, match=r"usable scene plan \(mix\)"):
        scene.run()


def test_grammar_accepts_a_noncontiguous_subset(scene):
    xgrammar = pytest.importorskip("xgrammar")
    testing = pytest.importorskip("xgrammar.testing")
    answer = dict(keep=[dict(index=1, gain_db=-13), dict(index=3, gain_db=-8.5)])
    scene.replies.append(answer)
    scene.run()
    grammar = xgrammar.Grammar.from_json_schema(json.dumps(scene.calls[0][1]), any_whitespace=False, strict_mode=True)
    assert testing._is_grammar_accept_string(grammar, json.dumps(answer))


def test_duplicate_layer_across_generators_gets_one_creative_choice(scene):
    score = scene.plan["cues"][0]
    scene.plan["cues"][2] = dict(score, kind="sfx", prompt="muted   brass", through_line_id="b")
    music, effect = dict(index=1, gain_db=-12), dict(index=3, gain_db=-16)
    scene.replies.extend([dict(keep=[music, effect]), dict(keep=[music])])
    assert scene.run()["cues"] == [dict(score, gain_db=-12)]
    assert "duplicate one sound" in scene.calls[1][0]
