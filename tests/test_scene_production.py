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


def _unrecord(shelf, bid, number):
    """A line has no audio only when it asks for something new. Otherwise its last take is found again."""
    lines = shelf.view(bid, 1)[0]
    line = lines[number - 1]
    line.update(res=None, key=f"changed-{number}", req=dict(line["req"], take=99))
    shelf.save_lines(bid, 1, lines)
    assert not shelf.view(bid, 1)[0][number - 1]["res"]


AIR = .2  # chapter_fixture: the pause between two lines of one voice


@pytest.fixture
def beats(scenes, desk, studio, monkeypatch):
    """Isolated sounds through the scene API, with a worker that need not return the length requested."""
    from kakapo.studio.conversation import tasks

    state = SimpleNamespace(stretch=1., renders=0)
    render = tasks._render

    def resized(executor, project, jobs, *args, **kwargs):
        state.renders += 1
        jobs = [dict(j, args=dict(j["args"], dur_s=round(j["args"]["dur_s"] * state.stretch, 3))) for j in jobs]
        return render(executor, project, jobs, *args, **kwargs)

    monkeypatch.setattr(tasks, "_render", resized)

    def cue(line, side, name, seconds=1.):
        row = scenes.data["lines"][line - 1]
        return dict(kind="sfx", line_id=row["id"], anchor=row["text"], prompt=name, duration_s=seconds, gain_db=-6.,
                    **({"placement": side} if side else {}))

    def plan(*cues, key=None, pauses=None):
        saved = scenes.data["scenes"][key or scenes.key]["plan"]
        saved["cues"] = list(cues)
        saved["directions"] = [dict(line_id=scenes.data["lines"][i - 1]["id"], delivery="", pause_before_s=s)
                               for i, s in (pauses or {}).items()]
        scenes.post("save", **({"key": key} if key else {}), plan=saved)

    def clock():
        """Start and end of every line, and of every sound by name, as saved."""
        project = scenes.project()
        times = desk.store.times(project)
        span = {cid: (start, start + length) for cid, (start, length) in times.items()}
        sounds = [project.clip(cid) for t in chapter_strip.shown(project) for cid in t.clips]
        return ([span[c.id] for c in book_project.narration_clips(project)],
                {c.payload["prompt"]: span[c.id] for c in sounds})

    state.cue, state.plan, state.clock = cue, plan, clock
    return state


@pytest.mark.parametrize("stretch", [.5, 1., 1.7])
def test_isolated_sounds_share_a_gap_in_order_and_undo_exactly(scenes, desk, beats, stretch):
    import io

    import numpy as np
    import soundfile as sf

    s = scenes
    beats.stretch = stretch
    cue = beats.cue
    # Listed out of order on purpose: what follows line 1 is heard before what leads into line 2.
    beats.plan(cue(2, "before", "c"), cue(1, "after", "a"), cue(2, "before", "d", .5), cue(1, "after", "b", .7))
    before = s.project()
    preview = s.post("preview", providers=s.post("check"))
    assert s.project() == before
    saved = s.post("apply", token=preview["token"])
    lines, sounds = beats.clock()
    assert [preview["cues"][k]["start_s"] for k in (1, 3, 0, 2)] == pytest.approx([sounds[x][0] for x in "abcd"], abs=1e-4)
    points = [lines[0], *(sounds[x] for x in "abcd"), lines[1]]
    assert [b[0] - a[1] for a, b in zip(points, points[1:])] == pytest.approx([AIR] * 5, abs=1e-3)
    assert [end - start for start, end in points[1:-1]] == pytest.approx([x * stretch for x in (1, .7, 1, .5)], abs=.01)

    # Listen to the audition itself: every sound is heard and the air around it is silent.
    audio, rate = sf.read(io.BytesIO(desk.client.get(preview["url"]).content), always_2d=True)

    def level(a, b):
        return float(np.sqrt(np.mean(audio[round((a + .03) * rate):round((b - .03) * rate)] ** 2)))

    assert min(level(*sounds[x]) for x in "abcd") > 100 * max(level(a[1], b[0]) for a, b in zip(points, points[1:]))

    # Opening the chapter again settles nothing, so the approved revision and Undo stay valid.
    assert desk.client.get(s.path).json()["revision"] == saved["revision"]
    assert beats.clock() == (lines, sounds)
    s.post("undo", token=saved["undo"])
    assert s.project().to_dict() | {"updated": None} == before.to_dict() | {"updated": None}


def test_an_existing_pause_counts_towards_the_room(scenes, beats):
    s = scenes
    beats.plan(beats.cue(1, "after", "a"), beats.cue(2, "before", "b"), pauses={2: 5.})
    s.post("apply", token=s.post("preview", providers=s.post("check"))["token"])
    lines, sounds = beats.clock()
    assert lines[1][0] - lines[0][1] == pytest.approx(5., abs=1e-3)
    assert sounds["a"][0] - lines[0][1] == pytest.approx(AIR, abs=1e-3)
    assert lines[1][0] - sounds["b"][1] == pytest.approx(AIR, abs=1e-3)


def test_isolated_sounds_open_and_close_the_chapter(scenes, desk, beats, studio):
    s = scenes
    s.post("forget")
    skill = skills.bundled()["cinematic-storytelling"]
    n = len(s.data["lines"])
    s.post("plan", first=1, last=n, skill_id="studio:" + skill.name, skill_revision=skill.revision)
    beats.plan(beats.cue(1, "before", "open"), beats.cue(n, "after", "close"))
    preview = s.post("preview", providers=s.post("check"))
    s.post("apply", token=preview["token"])
    lines, sounds = beats.clock()
    assert sounds["open"][1] + AIR == pytest.approx(lines[0][0], abs=1e-3)
    assert sounds["close"][0] - AIR == pytest.approx(lines[-1][1], abs=1e-3)
    assert preview["start_s"] == 0 and preview["end_s"] == pytest.approx(sounds["close"][1], abs=1e-3)


def test_neighbouring_scenes_share_the_gap_between_them(scenes, desk, beats, studio):
    s = scenes
    takes = [x["res"] for x in studio.workflow.shelf.view(s.bid, 1)[0]]
    beats.plan(beats.cue(2, "after", "first"))
    s.post("apply", token=s.post("preview", providers=s.post("check"))["token"])
    lines, sounds = beats.clock()
    offset = sounds["first"][0] - lines[1][1]
    skill = skills.bundled()["cinematic-storytelling"]
    s.post("plan", first=3, last=4, skill_id="studio:" + skill.name, skill_revision=skill.revision)
    key = s.data["lines"][2]["id"]
    # The next scene asks for a shorter pause than the sound already there needs.
    for cues, expected in [((beats.cue(3, "before", "second"),), 2 + 3 * AIR), ((), 1 + 2 * AIR)]:
        body = dict(key=key, revision=s.data["revision"])
        plan = dict(s.data["scenes"][key]["plan"], cues=list(cues),
                    directions=[dict(line_id=key, delivery="", pause_before_s=.1)])
        s.data.update(desk.client.post(s.path + "/save", json=dict(body, plan=plan)).json())
        body["revision"] = s.data["revision"]
        providers = desk.client.post(s.path + "/check", json=body).json()
        preview = desk.client.post(s.path + "/preview", json=dict(body, providers=providers)).json()
        saved = s.post("apply", token=preview["token"])
        lines, sounds = beats.clock()
        assert lines[2][0] - lines[1][1] == pytest.approx(expected, abs=1e-3)
        assert sounds["first"][0] - lines[1][1] == pytest.approx(offset, abs=1e-3)
        if cues:
            assert sounds["second"][0] - sounds["first"][1] == pytest.approx(AIR, abs=1e-3)
        s.post("undo", token=saved["undo"])
    assert [x["res"] for x in studio.workflow.shelf.view(s.bid, 1)[0]] == takes


def test_a_protected_next_line_or_an_endless_gap_is_refused_before_rendering(scenes, desk, beats):
    s = scenes
    beats.plan(beats.cue(2, "after", "a"))
    project = s.project()
    following = book_project.narration_clips(project)[2]
    following.extra["approved"] = True
    desk.store.save(project)
    s.data.update(desk.client.get(s.path).json())
    assert "Line 3 is protected" in s.post("check", 409)["detail"]
    # Enough room already: nothing about the protected line has to change.
    project = s.project()
    project.extra["production_gaps"] = {following.id: 2.}
    desk.store.save(project)
    s.data.update(desk.client.get(s.path).json())
    assert s.post("check")["layers"]
    beats.plan(beats.cue(2, "before", "a", 60.))
    assert "more than 60 seconds" in s.post("check", 409)["detail"]
    assert not beats.renders


def test_isolated_sounds_stay_clear_after_a_retake(scenes, desk, beats, studio, tmp_path):
    import numpy as np
    import soundfile as sf

    s = scenes
    beats.plan(beats.cue(1, "after", "a"), beats.cue(2, "before", "b"))
    s.post("apply", token=s.post("preview", providers=s.post("check"))["token"])
    shelf = studio.workflow.shelf
    for seconds in (4, 1):
        name = f"retake{seconds}.wav"
        sf.write(tmp_path / name, .1 * np.sin(np.arange(24000 * seconds) / 20), 24000)
        source = shelf.view(s.bid, 1)[0]
        source[0]["res"] = dict(path=name, dur=seconds)
        shelf.save_lines(s.bid, 1, source)
        assert desk.client.get(s.path).is_success
        lines, sounds = beats.clock()
        assert lines[0][1] - lines[0][0] == pytest.approx(seconds, abs=1e-3)
        points = [lines[0], sounds["a"], sounds["b"], lines[1]]
        assert [b[0] - a[1] for a, b in zip(points, points[1:])] == pytest.approx([AIR] * 3, abs=1e-3)


def test_a_revised_preview_keeps_the_recordings_and_fits_the_new_pause(scenes, desk, beats, studio):
    import threading
    from copy import deepcopy

    from kakapo.studio import scene_production

    s = scenes
    beats.stretch = 1.4
    beats.plan(beats.cue(2, "before", "a"))
    expected = s.post("check")
    project, lines = s.project(), studio.workflow.shelf.view(s.bid, 1)[0]
    scene = project.extra[scene_production.SCENES][s.key]
    capture = {}

    def stage(**kwargs):
        draft, audio = scene_production.stage(desk.service, project, deepcopy(lines), scene, False, expected,
                                              threading.Event(), {}, **kwargs)
        [sound] = [draft.clip(cid) for t in chapter_strip.shown(draft) for cid in t.clips]
        voice = book_project.narration_clips(draft)[1]
        return sound, voice.placement["gap_s"], audio["cues"][0]["start_s"]

    first, gap, start = stage(capture=capture)
    assert gap == pytest.approx(1.4 + 2 * AIR, abs=.01)
    scene["plan"]["directions"] = [dict(line_id=s.data["lines"][1]["id"], delivery="", pause_before_s=4.)]
    second, longer, later = stage(reuse=capture)
    assert longer == 4. and second.take == first.take and beats.renders == 1
    assert later - start == pytest.approx(longer - gap, abs=1e-3)
    assert second.placement["offset_s"] == first.placement["offset_s"] == pytest.approx(-1.4 - AIR, abs=.01)


def test_isolated_sounds_fit_with_ambience_and_words_beside_an_unrecorded_line(scenes, desk, beats, studio):
    s = scenes
    shelf = studio.workflow.shelf
    _unrecord(shelf, s.bid, 3)
    s.data.update(desk.client.get(s.path).json())
    beats.stretch = 1.5
    ambience = dict(beats.cue(1, None, "room", 2.), through_line_id=s.data["lines"][1]["id"])
    beats.plan(ambience, beats.cue(2, "before", "knock"), dict(beats.cue(2, None, "word", .5), anchor="anyone"),
               beats.cue(2, "after", "slam"))
    preview = s.post("preview", providers=s.post("check"))
    s.post("apply", token=preview["token"])
    lines, sounds = beats.clock()
    # The background holds through the longer gap and its own closing sound. The word cue moves with its line.
    assert sounds["room"] == pytest.approx((lines[0][0], sounds["slam"][1]), abs=1e-3)
    assert [c.get("span_s") for c in preview["cues"]] == pytest.approx([sounds["room"][1] - sounds["room"][0], 1.5, None, 1.5], abs=1e-3)
    assert lines[1][0] < sounds["word"][0] < lines[1][1]
    points = [lines[0], sounds["knock"], lines[1], sounds["slam"], lines[2]]
    assert [b[0] - a[1] for a, b in zip(points, points[1:])] == pytest.approx([AIR] * 4, abs=1e-3)
    assert [c["start_s"] for c in preview["cues"]] == pytest.approx([sounds[x][0] for x in ("room", "knock", "word", "slam")], abs=1e-4)
    # A sound with no speech under it is still levelled against its own line.
    assert preview["cues"][1]["under_db"] == preview["cues"][3]["under_db"] == pytest.approx(6., abs=.2)


def _settings(beats, scenes, *cues):
    """One background on each of the first two lines, with the sounds given."""
    ids = [x["id"] for x in scenes.data["lines"]]
    return [dict(beats.cue(1, None, "one", 2.), through_line_id=ids[0]), dict(beats.cue(2, None, "two", 5.), through_line_id=ids[1]), *cues]


def test_backgrounds_hold_their_own_opening_and_closing_sounds_and_stay_apart(scenes, desk, beats, studio, tmp_path):
    import numpy as np
    import soundfile as sf

    s = scenes
    beats.stretch = 1.3
    cue = beats.cue
    beats.plan(*_settings(beats, s, cue(1, "before", "open"), cue(1, "after", "leave"), cue(1, "after", "leave again"),
                          cue(2, "before", "arrive"), cue(2, "after", "close")))
    preview = s.post("preview", providers=s.post("check"))
    saved = s.post("apply", token=preview["token"])

    def check():
        lines, sounds = beats.clock()
        assert sounds["one"][0] == pytest.approx(sounds["open"][0], abs=1e-3)
        assert sounds["two"][0] == pytest.approx(sounds["arrive"][0], abs=1e-3)
        return lines, sounds

    lines, sounds = check()
    assert sounds["one"][1] == pytest.approx(sounds["leave again"][1], abs=1e-3)
    assert sounds["two"][1] == pytest.approx(sounds["close"][1], abs=1e-3)
    assert sounds["two"][0] - sounds["one"][1] == pytest.approx(AIR, abs=1e-3)
    assert [c["span_s"] for c in preview["cues"][2:]] == pytest.approx([1.3] * 5, abs=1e-3)
    assert desk.client.get(s.path).json()["revision"] == saved["revision"]

    # A retake keeps each background's entrance with the sound that opens its setting.
    sf.write(tmp_path / "longer.wav", .1 * np.sin(np.arange(24000 * 3) / 20), 24000)
    shelf = studio.workflow.shelf
    source = shelf.view(s.bid, 1)[0]
    source[0]["res"] = dict(path="longer.wav", dur=3)
    shelf.save_lines(s.bid, 1, source)
    assert desk.client.get(s.path).is_success
    assert check()[0][0][1] - lines[0][1] == pytest.approx(1, abs=1e-3)


def test_a_background_keeps_a_chosen_entrance_and_ignores_the_next_settings_sounds(scenes, beats):
    s = scenes
    late, _, *rest = _settings(beats, s, beats.cue(1, "before", "open"), beats.cue(2, "before", "arrive"))
    late["anchor"] = "wind"
    beats.plan(late, *rest)
    s.post("apply", token=s.post("preview", providers=s.post("check"))["token"])
    lines, sounds = beats.clock()
    assert lines[0][0] < sounds["one"][0] < lines[0][1]
    assert sounds["one"][1] == pytest.approx(lines[0][1], abs=1e-3)


def test_spacing_follows_the_chapter_pace(scenes, beats, studio):
    s = scenes
    studio.workflow.engine.pace.update(gap_same=.6)
    beats.plan(beats.cue(1, "after", "a"), beats.cue(2, "before", "b"))
    s.post("apply", token=s.post("preview", providers=s.post("check"))["token"])
    lines, sounds = beats.clock()
    points = [lines[0], sounds["a"], sounds["b"], lines[1]]
    assert [b[0] - a[1] for a, b in zip(points, points[1:])] == pytest.approx([.6] * 3, abs=1e-3)


@pytest.fixture
def beds(scenes, desk, beats, studio, tmp_path):
    """Two adjacent backgrounds, applied. Retakes and reads go through the chapter as the editor does."""
    import numpy as np
    import soundfile as sf

    s = scenes
    beats.plan(*_settings(beats, s, beats.cue(1, "after", "leave")))
    s.post("apply", token=s.post("preview", providers=s.post("check"))["token"])
    shelf = studio.workflow.shelf

    def retake(line, seconds):
        if seconds:
            source = shelf.view(s.bid, 1)[0]
            name = f"line{line}-{seconds}.wav"
            sf.write(tmp_path / name, .1 * np.sin(np.arange(round(24000 * seconds)) / 20), 24000)
            source[line - 1]["res"] = dict(path=name, dur=seconds)
            shelf.save_lines(s.bid, 1, source)
        else:
            _unrecord(shelf, s.bid, line)
        assert desk.client.get(s.path).is_success

    def bed(name="one"):
        project = s.project()
        return next(project.clip(cid) for t in chapter_strip.shown(project) for cid in t.clips
                    if project.clip(cid).payload["prompt"] == name)

    def edit(change, name="one"):
        project = s.project()
        change(project, project.clip(bed(name).id))
        desk.store.save(project)

    return SimpleNamespace(retake=retake, bed=bed, edit=edit)


def test_backgrounds_keep_the_length_of_their_lines_after_retakes(scenes, desk, beats, beds, monkeypatch):
    first = beds.bed()
    source = first.extra["scene_cue"]["fit"]["source"]
    assert first.takes[0] == source and len(first.takes) == 2  # 2 s of source under 3.2 s of line and sound
    history = {}
    for seconds in (1, 3, 2, .5, 3, 2.4):
        beds.retake(1, seconds)
        lines, sounds = beats.clock()
        assert sounds["one"] == pytest.approx((lines[0][0], sounds["leave"][1]), abs=2e-3)
        assert sounds["two"] == pytest.approx(lines[1], abs=2e-3)
        assert sounds["two"][0] - sounds["one"][1] == pytest.approx(AIR, abs=2e-3)
        clip = beds.bed()
        history[seconds] = list(clip.takes)
        assert clip.takes[0] == source and clip.gain_db == first.gain_db and len(set(clip.takes)) == len(clip.takes)
        # Under the length of the source, the source itself plays.
        assert (clip.take == source) == (sounds["one"][1] - sounds["one"][0] <= 2)
    # Only the one retake longer than every recording needed a new loop.
    assert history[1] == first.takes and history[3] == history[2.4] and len(history[3]) == 3
    records = desk.store.artifacts.records
    before = len(list(records()))
    monkeypatch.setattr(desk.store, "save", lambda p: pytest.fail("Reopening an unchanged chapter rewrote it"))
    assert desk.client.get(scenes.path).is_success
    assert len(list(records())) == before


@pytest.mark.parametrize("change", ["move", "trim", "take", "clip-lock", "track-lock", "project-lock"])
def test_a_background_edited_or_locked_by_hand_is_left_alone(desk, beds, change):
    clip = beds.bed()
    if change == "move":
        desk.store.move_clip(desk_project(desk, clip), clip.id, start_s=clip.placement["start_s"] + .4)
    elif change == "trim":
        desk.store.trim_clip(desk_project(desk, clip), clip.id, 0, 1.5)
    elif change == "take":
        desk.store.choose_take(desk_project(desk, clip), clip.id, 0)
    else:
        beds.edit(lambda p, c: dict(zip(("clip-lock", "track-lock", "project-lock"), (c, p.track(c.track), p)))[change].extra.update(locked=True))
    before = beds.bed()
    beds.retake(1, 1)
    after = beds.bed()
    assert (after.takes, after.chosen, after.trim) == (before.takes, before.chosen, before.trim)


def desk_project(desk, clip):
    return next(p.id for p in desk.store.list() if clip.id in p.clips)


def test_a_level_or_an_approved_line_does_not_stop_a_background_from_fitting(scenes, desk, beats, beds):
    clip = beds.bed("two")
    desk.store.level_clip(desk_project(desk, clip), clip.id, -21.)
    beds.edit(lambda p, c: book_project.narration_clips(p)[1].extra.update(approved=True), "two")
    beds.edit(lambda p, c: c.extra["scene_cue"].update(through_line_id=scenes.data["lines"][2]["id"]), "two")
    # The approved first line keeps its take. The line at the other end is the one recorded again.
    beds.retake(3, 1)
    lines, sounds = beats.clock()
    assert sounds["two"] == pytest.approx((lines[1][0], lines[2][1]), abs=2e-3)
    assert beds.bed("two").gain_db == -21.


def test_a_background_waits_for_recorded_lines_and_survives_a_missing_file(scenes, desk, beds):
    before = beds.bed()
    beds.retake(1, None)
    assert beds.bed().takes == before.takes and beds.bed().trim == before.trim
    path = desk.store.recording_path(before.takes[0])
    path.rename(path.with_suffix(".away"))
    beds.retake(1, 5)
    assert beds.bed().takes == before.takes and beds.bed().trim == before.trim
    # Nothing is given up: it fits as soon as the recording is back.
    path.with_suffix(".away").rename(path)
    assert desk.client.get(scenes.path).is_success
    assert len(beds.bed().takes) == 3


def test_a_background_does_not_chase_an_estimated_last_line(scenes, beats, beds):
    beds.edit(lambda p, c: c.extra["scene_cue"].update(through_line_id=scenes.data["lines"][2]["id"]), "two")
    beds.retake(3, 1)
    before = beds.bed("two")
    beds.retake(3, None)
    after = beds.bed("two")
    assert (after.takes, after.trim) == (before.takes, before.trim)
    beds.retake(3, 1.5)
    lines, sounds = beats.clock()
    assert sounds["two"] == pytest.approx((lines[1][0], lines[2][1]), abs=2e-3)


def test_a_preview_of_a_retimed_background_leaves_the_project_alone(scenes, desk, beds, studio, tmp_path):
    import numpy as np
    import soundfile as sf

    workflow = studio.workflow
    lines = workflow.shelf.view(scenes.bid, 1)[0]
    sf.write(tmp_path / "try.wav", .1 * np.sin(np.arange(24000 * 4) / 20), 24000)
    lines[0]["res"] = dict(path="try.wav", dur=4)
    before = scenes.project()
    layout = chapter_strip.layout(workflow.engine.root, lines, workflow.engine.pace)
    draft = chapter_strip.narrate(desk.store, scenes.bid, 1, lines, layout, workflow.engine.pace, persist=False)
    changed = draft.clip(beds.bed().id)
    assert changed.extra["scene_cue"]["span_s"] == pytest.approx(4 + AIR + 1, abs=2e-3)
    assert scenes.project() == before
