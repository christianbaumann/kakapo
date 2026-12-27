"""The scene planner is the only mocked decision. Studio stages and mixes actual test worker outputs."""
from types import SimpleNamespace

import pytest

from kakapo import book_project
from kakapo.studio import chapter_strip, scene_planner, scene_plans_api
from kakapo.studio.conversation import skills
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import desk as desk


@pytest.fixture
def scenes(studio, desk, sfx, monkeypatch):
    scene_plans_api.mount(desk.client.app, desk.service)
    bid = studio.context["book"]
    path = f"/api/books/{bid}/chapters/1/scenes"
    calls = []

    def planner(_, skill, brief, lines, *, project, timing, max_cue_s):
        calls.append((skill.name, brief, lines, timing))
        return dict(intent="Refuse to hurry", directions=[dict(line_id=lines[0]["id"], delivery="quiet")],
                    cues=[dict(kind="sfx", line_id=lines[1]["id"], anchor="anyone", prompt="distant chime",
                               duration_s=1., gain_db=-15.)])

    monkeypatch.setattr(scene_planner, "plan_scene", planner)
    view = desk.client.get(path)
    assert view.is_success, view.text
    key = view.json()["lines"][0]["id"]
    skill = skills.bundled()["cinematic-storytelling"]
    reply = desk.client.post(path + "/plan", json=dict(first=1, last=2, skill_id="studio:" + skill.name,
                                                     skill_revision=skill.revision, brief="Keep the cast.",
                                                     revision=view.json()["revision"]))
    assert reply.is_success, reply.text
    state = reply.json()

    def post(action, status=200, **kwargs):
        payload = {"revision": state["revision"], **kwargs}
        if action in ("preview", "check", "save", "forget"):
            payload["key"] = key
        response = desk.client.post(path + "/" + action, json=payload)
        assert response.status_code == status, response.text
        data = response.json()
        if response.is_success and "revision" in data:
            state.clear()
            state.update(data)
        return data

    return SimpleNamespace(post=post, key=key, data=state, path=path, calls=calls, bid=bid,
                           project=lambda: chapter_strip.find_companion(desk.store, bid, 1))


def test_scene_audio_first_then_one_apply_and_undo(scenes, desk):
    s = scenes
    view = desk.client.get(s.path).json()
    assert view.pop("models")["sfx"]
    assert view == s.data
    assert len(s.calls) == 1
    plan = s.data["scenes"][s.key]["plan"]
    plan["cues"][0]["prompt"] = "A bell in an empty hall"
    s.post("save", plan=plan)
    before = s.project()
    providers = s.post("check")
    assert providers["lines"] == 0 and len(providers["layers"]) == 1
    rendered = s.post("preview", providers=providers)
    assert desk.client.get(rendered["url"], headers={"Range": "bytes=0-99"}).content.startswith(b"RIFF")
    assert rendered["cues"][0]["timing"] == "estimated"
    assert s.project() == before
    saved = s.post("apply", token=rendered["token"])
    assert saved["scenes"][s.key]["applied"]
    assert len(s.calls) == 1
    after = s.project()
    [cid] = [cid for track in chapter_strip.shown(after) for cid in track.clips]
    cue = after.clip(cid)
    from kakapo.studio.conversation import balance
    assert cue.take
    from kakapo.studio.conversation.score_edit import listening_view
    wf = desk.service.workflow
    layout = chapter_strip.layout(wf.engine.root, wf.shelf.view(s.bid, 1)[0], wf.engine.pace)
    gap = balance.speech(desk.store, listening_view(after, layout), cue) - balance.source(desk.store, cue) - cue.gain_db
    assert gap == pytest.approx(15., abs=.2)
    s.post("forget", 409)
    assert cue.placement["anchor"] == book_project.narration_clips(after)[1].id
    assert cue.extra["scene_cue"]["offset_s"] == cue.placement["offset_s"]
    s.post("undo", token=saved["undo"])
    assert not chapter_strip.shown(s.project())
    assert s.data["scenes"][s.key]["plan"] == plan


def test_refuse_stale_selection_unquoted_words_and_wrong_provider(scenes, desk):
    s = scenes
    plan = s.data["scenes"][s.key]["plan"]
    plan["cues"][0]["anchor"] = "invented"
    s.post("save", 409, plan=plan)
    s.post("preview", 409, providers={})
    rendered = s.post("preview", providers=s.post("check"))
    p = s.project()
    p.name = "A manual change"
    desk.store.save(p)
    s.post("apply", 409, token=rendered["token"])
    assert s.project().name == p.name and not chapter_strip.shown(s.project())


def test_directions_render_only_changed_lines_without_mutating_saved_takes(scenes, desk, studio):
    s = scenes
    workflow = studio.workflow
    engine = workflow.engine
    engine.plugin = lambda: SimpleNamespace(id="test-speech", remote=False)
    engine.speech.facts = lambda: dict(words=True)
    spoken = []
    old = workflow.shelf.view(s.bid, 1)[0]
    def speak(req, job):
        spoken.append(req)
        return old[3]["res"]
    workflow.narration = SimpleNamespace(book_line=speak)
    providers = s.post("check", direct=True)
    assert providers["lines"] == 1
    rendered = s.post("preview", direct=True, providers=providers)
    assert [x["words"] for x in spoken] == ["quiet"]
    assert old == workflow.shelf.view(s.bid, 1)[0]
    s.post("apply", token=rendered["token"])
    now = workflow.shelf.view(s.bid, 1)[0]
    assert now[0]["req"]["words"] == "quiet" and now[0]["res"]
    assert now[1:] == old[1:]


def test_listener_silence_and_performance_pauses(scenes, desk, studio):
    s = scenes
    plan = s.data["scenes"][s.key]["plan"]
    plan["clear_lines"] = [s.data["lines"][1]["id"]]
    s.post("save", 409, plan=plan)
    cue = plan["cues"][0]
    cue.update(line_id=s.key, anchor="wind", duration_s=4.)
    plan["directions"][0].update(pause_before_s=1.25)
    s.post("save", plan=plan)
    denied = s.post("preview", 409, providers=s.post("check"))
    assert "overlaps" in denied["detail"]
    assert not studio.workflow.plans.jobs
    plan["cues"].clear()
    s.post("save", plan=plan)
    render = s.post("preview", providers=s.post("check"))
    assert render["start_s"] == 0.
    s.post("apply", token=render["token"])
    assert studio.workflow.shelf.view(s.bid, 1)[0][0]["production_gap_s"] == 1.25


def test_explicit_models_and_real_mixer_keep_each_layer_on_its_anchor(scenes, desk):
    s = scenes
    catalog = desk.client.get(s.path).json()["models"]
    plan = s.data["scenes"][s.key]["plan"]
    cue, = plan["cues"]
    cue["model"] = catalog["sfx"][0]["id"]
    plan["cues"].append(dict(cue, line_id=s.key, kind="music", duration_s=2., anchor="orchard",
                             prompt="A quiet instrumental texture", model=catalog["music"][0]["id"]))
    s.post("save", plan=plan)
    providers = s.post("check")
    assert providers["layers"] == [c["model"] for c in plan["cues"]]
    preview = s.post("preview", providers=providers)
    assert len(preview["cues"]) == 2
    s.post("apply", token=preview["token"])
    project = s.project()
    assert {project.clip(cid).kind for t in chapter_strip.shown(project) for cid in t.clips} == {"effect", "music"}


def test_note_only_and_protected_delivery_keep_existing_audio(scenes, desk):
    s = scenes
    plan = s.data["scenes"][s.key]["plan"]
    plan["directions"][0]["delivery"] = "A" * 101
    s.post("save", plan=plan)
    assert s.post("check", direct=True)["notes"] == [1]
    plan["directions"][0]["delivery"] = "Softly"
    s.post("save", plan=plan)
    project = s.project()
    book_project.narration_clips(project)[0].extra["approved"] = True
    desk.store.save(project)
    s.data.update(desk.client.get(s.path).json())
    checked = s.post("check", direct=True)
    assert checked["notes"] == [1] and not checked["lines"]
    plan["directions"][0].update(pause_before_s=1.5)
    s.post("save", plan=plan)
    assert "protected" in s.post("check", 409, direct=True)["detail"]


def test_edited_script_requires_review_even_if_line_id_remains(scenes, studio, desk):
    s = scenes
    shelf = studio.workflow.shelf
    lines, _ = shelf.view(s.bid, 1)
    lines[0]["label"] = "Another actor"
    shelf.save_lines(s.bid, 1, lines)
    s.data.update(desk.client.get(s.path).json())
    assert "speakers changed" in s.post("check", 409)["detail"]
    s.post("save", plan=s.data["scenes"][s.key]["plan"])
    assert s.post("check")["layers"]


@pytest.mark.parametrize("failure, message", [(TimeoutError(), "timed out"), (RuntimeError(), "could not finish")])
def test_worker_failure_does_not_mutate_plan(scenes, studio, monkeypatch, failure, message):
    s = scenes
    before = s.project()
    def fail(*args, **kwargs):
        raise failure
    monkeypatch.setattr(scene_planner, "plan_scene", fail)
    skill = skills.bundled()["cinematic-storytelling"]
    reply = s.post("plan", 409, first=3, last=4, skill_id="studio:" + skill.name, skill_revision=skill.revision)
    assert message in reply["detail"] and s.project() == before


def test_batch_defaults_only_fill_unassigned_models(scenes):
    s = scenes
    plugin = s.post("check")["layers"][0]
    s.post("check", 409, models={"sfx": "missing"})
    assert s.post("check", models={"sfx": plugin})["layers"] == [plugin]
    plan = s.data["scenes"][s.key]["plan"]
    plan["cues"][0]["model"] = plugin
    s.post("save", plan=plan)
    assert s.post("check", models={"sfx": "missing"})["layers"] == [plugin]


def test_timing_uses_only_selected_narration_and_keeps_estimates_distinct(scenes, studio):
    from kakapo.project.model import PLACEHOLDER
    from kakapo.studio import scene_production

    executor = studio.workflow.plans
    project = scenes.project()
    _, _, lines, timing = scenes.calls[0]
    ids = [line["id"] for line in lines]
    assert list(timing) == ids
    assert all(t["speech_s"] > 0 and not t["estimated"] for t in timing.values())
    clip = book_project.narration_clips(project)[1]
    clip.status = "pending"
    clip.extra[PLACEHOLDER] = 1.321
    clip.placement["gap_s"] = .65
    now, _ = scene_production.planning_context(executor, project, ids[1:])
    assert now == {ids[1]: dict(speech_s=1.321, gap_s=.65, estimated=True)}


def test_planner_duration_hints_use_ready_local_options_only(scenes, studio, monkeypatch):
    from kakapo.studio import scene_production

    executor = studio.workflow.plans

    def plugin(name, limit, remote=False):
        return SimpleNamespace(id=name, remote=remote, manifest=SimpleNamespace(licence=None),
                               op=lambda op: SimpleNamespace(max_s=limit))

    choices = [plugin("one", 2), plugin("two", 7), plugin("network", 15, True), plugin("missing", 30)]
    monkeypatch.setattr(executor, "refresh", lambda: None)
    monkeypatch.setattr(executor, "ready", lambda: {"one", "two", "network"})
    monkeypatch.setattr(executor, "candidates", lambda op: choices if op == "sfx/1" else [])
    assert scene_production.planning_context(executor, scenes.project(), [scenes.key])[1] == {"sfx": 7}
    choices[0] = plugin("one", None)
    assert scene_production.planning_context(executor, scenes.project(), [scenes.key])[1] == {}


@pytest.mark.parametrize("seconds", [0.5, 5.])
def test_ambient_span_fits_actual_voice_and_pause_and_preserves_source(scenes, desk, seconds):
    s = scenes
    a, b = s.data["lines"][:2]
    plan = s.data["scenes"][s.key]["plan"]
    plan["directions"].append(dict(line_id=b["id"], delivery="", pause_before_s=1.2))
    plan["cues"][0].update(line_id=a["id"], anchor=a["text"], through_line_id=b["id"], duration_s=seconds)
    s.post("save", plan=plan)
    result = s.post("preview", providers=s.post("check"))
    saved = s.post("apply", token=result["token"])
    project = s.project()
    [cid] = [cid for track in chapter_strip.shown(project) for cid in track.clips]
    times = desk.store.times(project)
    last = book_project.narration_clips(project)[1]
    assert sum(times[cid]) == pytest.approx(sum(times[last.id]), abs=.001)
    assert result["cues"][0]["span_s"] == pytest.approx(times[cid][1], abs=.001)
    clip = project.clip(cid)
    if seconds < times[cid][1]:
        assert desk.store.artifacts.record(clip.take)["inputs"] == [clip.takes[0]]
    else:
        assert clip.trim["end_s"] < seconds
    s.post("undo", token=saved["undo"])
    assert not chapter_strip.shown(s.project())


def test_ambient_span_cannot_run_backwards_or_across_a_clear_line(scenes):
    s = scenes
    a, b = s.data["lines"][:2]
    plan = s.data["scenes"][s.key]["plan"]
    cue = plan["cues"][0]
    cue["through_line_id"] = a["id"]
    s.post("save", 409, plan=plan)
    cue.update(line_id=a["id"], anchor=a["text"], through_line_id=b["id"], duration_s=.3)
    plan["clear_lines"] = [b["id"]]
    s.post("save", plan=plan)
    assert "protected" in s.post("preview", 409, providers=s.post("check"))["detail"]
