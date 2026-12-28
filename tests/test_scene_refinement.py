"""Compare two auditions through the scene API using disposable audio and local model stand-ins."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from kakapo import book_project, llm
from kakapo.studio import chapter_strip
from kakapo.studio.conversation import tasks
from tests.chapter_fixture import rows
from tests.test_scene_production import desk as desk
from tests.test_scene_production import scenes as scenes
from tests.test_scene_production import sfx as sfx
from tests.test_scene_production import studio as studio


@pytest.fixture
def models(scenes, studio, monkeypatch, tmp_path):
    """Keep the actual review, validation, mix, preview, approval and undo paths."""
    state = SimpleNamespace(prompts=[], heard=[], renders=[], spoken=[],
                            answer=dict(summary="Listen to the balance.", levels=[], pauses=[], performances=[]))

    def listen(samples, checks):
        state.heard.append((len(samples), checks))
        return dict(delivery=[1, 4, 0, 2], words=[2, 0], fit=[0, 2, 1])

    def complete(prompt, schema, *, max_tokens):
        data = json.loads(prompt.split("Return JSON only.\n", 1)[1].split("\nYour previous answer")[0])
        state.prompts.append((data, schema))
        if isinstance(state.answer, Exception):
            raise state.answer
        return json.dumps(state.answer), {}

    listener = SimpleNamespace(folder=tmp_path / "listener", listen=listen)
    monkeypatch.setattr(llm, "reviewer_completion", lambda project: listener)
    monkeypatch.setattr(llm, "can_listen", lambda folder: folder == listener.folder)
    monkeypatch.setattr(llm, "assistant_completion", lambda project: complete)
    monkeypatch.setattr(llm, "assistant_identity", lambda: "agent")
    monkeypatch.setattr(llm, "assistant_label", lambda: "agent")
    monkeypatch.setattr(llm, "selection_identity", lambda: None)

    render = tasks._render

    def record(*args, **kwargs):
        state.renders.append(deepcopy(args[2]))
        return render(*args, **kwargs)

    monkeypatch.setattr(tasks, "_render", record)
    workflow = studio.workflow
    workflow.engine.plugin = lambda: SimpleNamespace(id="local.speech", remote=False)
    workflow.engine.speech.facts = lambda: {"words": True}
    source = rows(studio)

    def speak(req, job):
        state.spoken.append(deepcopy(req))
        return deepcopy(source[len(state.spoken)]["res"])

    workflow.narration = SimpleNamespace(book_line=speak)
    return state


@pytest.mark.parametrize("revised", [False, True])
def test_compare_apply_selected_mix_and_undo(scenes, models, desk, studio, revised):
    s = scenes
    plan = deepcopy(s.data["scenes"][s.key]["plan"])
    plan["cues"].append(dict(plan["cues"][0], kind="music", anchor="wind", line_id=s.key,
                             prompt="Sustained strings", gain_db=-19.))
    s.post("save", plan=plan)
    before = s.project()
    original = rows(studio)
    key2 = original[1]["id"]
    models.answer.update(levels=[dict(cue=1, gain_db=-9.)], pauses=[dict(line_id=key2, pause_before_s=1.2)])
    providers = s.post("check", refine=True)
    assert providers["review"] == dict(agent="agent", listener="listener")
    assert not models.heard and not models.renders and not models.prompts
    first = s.post("preview", refine=True, providers=providers)
    assert first["review"]["summary"] == models.answer["summary"]
    second = first["alternative"]
    assert first["token"] != second["token"] and first["url"] != second["url"]
    assert desk.client.get(first["url"]).content != desk.client.get(second["url"]).content
    assert len(models.renders) == 1 and len(models.renders[0]) == 2
    assert not models.spoken and len(models.heard) == 2 and len(models.prompts) == 1
    assert s.project() == before and rows(studio) == original
    data, schema = models.prompts[0]
    assert [m["line_id"] for m in data["measurements"]] == [s.key, key2]
    assert not any(m["can_redirect"] for m in data["measurements"])
    assert schema["properties"]["performances"]["maxItems"] == 0
    payload = json.dumps(data, allow_nan=False)
    for private in ("sp_sample_", str(studio.workflow.engine.root), original[2]["text"], original[3]["text"]):
        assert private not in payload
    assert data["brief"] == "Keep the cast." and data["cues"][0]["under_db"] == pytest.approx(15, abs=.2)
    assert [c["under_db"] for c in second["cues"]] == pytest.approx([9, 19], abs=.2)
    shift = second["cues"][0]["start_s"] - first["cues"][0]["start_s"]
    assert shift == pytest.approx(1.2 - data["measurements"][1]["gap_s"], abs=.005)
    assert second["cues"][1]["start_s"] == first["cues"][1]["start_s"]
    assert second["plan"]["cues"][0]["gain_db"] == -9
    choice, other = (second, first) if revised else (first, second)
    saved = s.post("apply", token=choice["token"])
    selected = saved["scenes"][s.key]["plan"]
    assert [c["gain_db"] for c in selected["cues"]] == ([-9, -19] if revised else [-15, -19])
    assert rows(studio)[1].get("production_gap_s") == (1.2 if revised else None)
    s.post("apply", 409, token=other["token"])
    assert len([c for t in chapter_strip.shown(s.project()) for c in t.clips]) == 2
    s.post("undo", token=saved["undo"])
    assert not chapter_strip.shown(s.project()) and rows(studio) == original
    assert s.data["scenes"][s.key]["plan"] == plan


def test_only_changed_performance_is_rerecorded_with_existing_text_and_cast(scenes, models, studio):
    s = scenes
    old = rows(studio)
    plan = deepcopy(s.data["scenes"][s.key]["plan"])
    plan["directions"].append(dict(line_id=old[1]["id"], delivery="delighted"))
    s.post("save", plan=plan)
    models.answer["performances"] = [dict(line_id=s.key, delivery="trembling"), dict(line_id=old[1]["id"], delivery=" DELIGHTED ")]
    providers = s.post("check", refine=True, direct=True)
    assert providers["lines"] == 2
    first = s.post("preview", providers=providers, refine=True, direct=True)
    assert [req["words"] for req in models.spoken] == ["quiet", "delighted", "trembling"]
    assert [row["can_redirect"] for row in first["review"]["lines"]] == [True, True]
    assert "quiet" in models.heard[0][1]["fit"][0]
    assert [row["line"] for row in first["review"]["retakes"]] == [1]
    assert len(models.heard) == 3 and "trembling" in models.heard[-1][1]["fit"][0]
    assert len(models.renders) == 1 and rows(studio) == old
    saved = s.post("apply", token=first["alternative"]["token"])
    new = rows(studio)
    assert [(r["text"], r["voice"]) for r in new] == [(r["text"], r["voice"]) for r in old]
    assert [r["req"]["words"] for r in new[:2]] == ["trembling", "delighted"]
    assert new[1]["res"] == old[2]["res"]
    assert new[2:] == old[2:]
    s.post("undo", token=saved["undo"])
    assert rows(studio) == old


def test_reviewer_requires_explicit_consent_and_matching_providers(scenes, models):
    s = scenes
    plain = s.post("check")
    checked = s.post("check", refine=True)
    assert "review" not in plain
    s.post("preview", 409, providers=plain, refine=True)
    s.post("preview", 409, providers=checked)
    altered = dict(checked, review=dict(checked["review"], listener="other"))
    s.post("preview", 409, providers=altered, refine=True)
    assert not models.prompts and not models.heard and not models.renders
    first = s.post("preview", providers=checked, refine=True)
    assert "alternative" not in first and first["review"]["summary"] == models.answer["summary"]
    s.post("apply", token=first["token"])


@pytest.mark.parametrize("attempt", ["script", "performance", "locked pause", "invalid level", "timeout"])
def test_reject_unsafe_or_failed_revision_and_keep_the_first_preview(scenes, models, desk, attempt):
    s = scenes
    if attempt == "script":
        models.answer["script"] = [{"line_id": s.key, "text": "Replace the story"}]
    elif attempt == "performance":
        models.answer["performances"] = [dict(line_id=s.key, delivery="in tears")]
    elif attempt == "locked pause":
        project = s.project()
        book_project.narration_clips(project)[0].extra["approved"] = True
        desk.store.save(project)
        s.data.update(desk.client.get(s.path).json())
        models.answer["pauses"] = [dict(line_id=s.key, pause_before_s=.5)]
    elif attempt == "invalid level":
        models.answer["levels"] = [dict(cue=True, gain_db=-9)]
    else:
        models.answer = TimeoutError("Do not expose local paths")
    original = deepcopy(s.data["scenes"][s.key]["plan"])
    before = s.project()
    checked = s.post("check", refine=True)
    first = s.post("preview", providers=checked, refine=True)
    assert "alternative" not in first and first["review"] == dict(checked["review"], unavailable=True)
    assert models.prompts and not models.spoken and len(models.renders) == 1
    if attempt == "locked pause":
        assert s.key not in models.prompts[0][0]["editable_pauses"]
    assert s.project() == before
    saved = s.post("apply", token=first["token"])
    original["cues"][0]["model"] = checked["layers"][0]
    assert saved["scenes"][s.key]["plan"] == original


def test_editing_the_plan_invalidates_both_auditions(scenes, models):
    s = scenes
    models.answer["levels"] = [dict(cue=1, gain_db=-10)]
    checked = s.post("check", refine=True)
    first = s.post("preview", providers=checked, refine=True)
    plan = deepcopy(s.data["scenes"][s.key]["plan"])
    plan["cues"][0]["gain_db"] = -7
    s.post("save", plan=plan)
    for candidate in (first, first["alternative"]):
        s.post("apply", 409, token=candidate["token"])
    assert not chapter_strip.shown(s.project())


def test_voice_only_without_listener_can_adjust_timing_but_cannot_redirect(scenes, models, studio, monkeypatch):
    monkeypatch.setattr(llm, "reviewer_completion", lambda project: None)
    s = scenes
    original = rows(studio)
    s.post("save", plan=dict(s.data["scenes"][s.key]["plan"], cues=[]))
    models.answer["pauses"] = [dict(line_id=original[1]["id"], pause_before_s=1.1)]
    checked = s.post("check", refine=True, direct=True)
    assert checked["review"]["listener"] is None
    first = s.post("preview", providers=checked, refine=True, direct=True)
    assert not models.renders and not models.heard and len(models.spoken) == 1
    assert all(not row["can_redirect"] and "listening" in row["evidence"]["missing"]
               for row in first["review"]["lines"])
    assert first["alternative"]["cues"] == first["cues"] == []
    assert models.prompts[0][1]["properties"]["performances"]["maxItems"] == 0
    saved = s.post("apply", token=first["alternative"]["token"])
    assert rows(studio)[1]["production_gap_s"] == 1.1
    s.post("undo", token=saved["undo"])
    assert rows(studio) == original


def test_ambience_reuses_original_source_when_review_adds_a_pause(scenes, models, desk):
    s = scenes
    a, b = s.data["lines"][:2]
    plan = deepcopy(s.data["scenes"][s.key]["plan"])
    plan["cues"][0].update(line_id=a["id"], anchor=a["text"], through_line_id=b["id"], duration_s=.5)
    plan["directions"].append(dict(line_id=b["id"], delivery="", pause_before_s=.25))
    s.post("save", plan=plan)
    models.answer["pauses"] = [dict(line_id=b["id"], pause_before_s=1.75)]
    first = s.post("preview", refine=True, providers=s.post("check", refine=True))
    second = first["alternative"]
    assert len(models.renders) == 1
    assert second["cues"][0]["span_s"] - first["cues"][0]["span_s"] == pytest.approx(1.5)
    s.post("apply", token=second["token"])
    [clip] = [c for c in s.project().clips.values() if c.kind == "effect"]
    assert len(clip.takes) == 2
    assert desk.store.artifacts.record(clip.take)["inputs"] == [clip.takes[0]]


def test_shortening_a_gap_held_open_by_a_sound_does_not_offer_the_same_mix(scenes, models):
    s = scenes
    plan = deepcopy(s.data["scenes"][s.key]["plan"])
    cue = plan["cues"][0]
    cue["placement"] = "before"
    s.post("save", plan=plan)
    models.answer["pauses"] = [dict(line_id=cue["line_id"], pause_before_s=0)]
    first = s.post("preview", refine=True, providers=s.post("check", refine=True))
    assert "alternative" not in first
    assert "summary" in first["review"]
    assert models.prompts[0][0]["cues"][0]["placement"] == "before"
