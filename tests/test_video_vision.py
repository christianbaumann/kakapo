"""Offline video planning with synthetic picture handles. No AI or media runtime required."""
import json
from threading import Event
from types import SimpleNamespace

import pytest

from kakapo import cancellation, config, llm_providers
from kakapo.project.model import ProjectError
from kakapo.runtime import vision
from kakapo.studio import video_vision as planner


def project(policy="personal"):
    return SimpleNamespace(policy=policy, reference={"duration_s": 150, "artifact": "p1"})


def test_text_provider_is_not_picture_consent(monkeypatch):
    monkeypatch.delenv("KAKAPO_VISION", raising=False)
    monkeypatch.setattr(config, "assistant_choice", lambda: "endpoint:http://127.0.0.1:9123/v1#any")
    monkeypatch.setattr(config, "llm_chosen", lambda: None)
    assert not planner.status(project())["ready"]


@pytest.mark.parametrize("target", ["endpoint:https://remote.example/v1#model", "endpoint:http://localhost.other/v1#model",
                                     "plugin:unreviewed.provider", "http://user:secret@127.0.0.1/v1#model"])
def test_no_cloud_route_or_unsupported_provider(monkeypatch, target):
    monkeypatch.setenv("KAKAPO_VISION", target)
    with pytest.raises(ProjectError):
        vision.resolve(project())


def test_discovery_reads_metadata_only(monkeypatch, tmp_path):
    monkeypatch.setenv("KAKAPO_VISION", str(tmp_path))
    for item in ("tokenizer.json", "weights.safetensors"):
        (tmp_path / item).touch()
    cfg = tmp_path / "config.json"
    cfg.write_text('{"model_type":"anything"}')
    assert not planner.status(project())["ready"]
    cfg.write_text('{"vision_config":{"depth":1},"model_type":"anything","auto_map":{"code":"custom.py"}}')
    assert not planner.status(project())["ready"]
    cfg.write_text('{"vision_config":{"depth":1},"model_type":"anything"}')
    monkeypatch.setattr(vision.chat_runtimes, "worker_python", lambda name, folder: "local-python")
    assert planner.status(project())["ready"]
    assert not planner.status(project("commercial-safe"))["ready"]


@pytest.fixture
def local(monkeypatch):
    requests, replies = [], []
    monkeypatch.setenv("KAKAPO_VISION", "endpoint:http://127.0.0.1:9123/v1#test-vision")

    def respond(url, body, **kwargs):
        requests.append((url, body))
        return dict(choices=[dict(message=dict(role="assistant", content=json.dumps(replies.pop(0))), finish_reason="stop")])

    def frames(store, video, start, end, count):
        return [{"id": f"f-{start:.3f}-{i}", "at_s": start + (end - start) * i / 4, "jpeg": "YQ=="} for i in range(4)]

    monkeypatch.setattr(llm_providers, "_open", respond)
    monkeypatch.setattr(planner, "_frames", frames)
    return requests, replies


def action(**kw):
    return dict(dict(sync="instant", first=2, last=0, peak=0, seen="A door closes", sound="A short wooden knock",
                     basis="visible", importance=5, pan=1), **kw)


def test_bounded_refinement_and_local_provider(local):
    requests, replies = local
    replies.extend([{"cues": [action(), action(sync="peak", first=1, last=4, peak=3, basis="requested", seen="wind", sound="Wind")]}, {"picture": 2}])
    cues = planner.plan(None, project(), "Add wind", 40, 44, Event())
    assert len(requests) == 2
    url, body = requests[0]
    assert url == "http://127.0.0.1:9123/v1/chat/completions"
    assert body["model"] == "test-vision"
    parts = body["messages"][0]["content"]
    assert len(parts) == 5 and parts[0]["image_url"]["url"] == "data:image/jpeg;base64,YQ=="
    assert "Add wind" in parts[-1]["text"] and "1: 40.0000s" in parts[-1]["text"]
    span, hit = cues
    assert (span["at_s"], span["end_s"], span["peak_s"]) == (40, 44, 42)
    assert span["requested_text"] == "wind" and span["basis"] == "requested" and "evidence" not in span
    assert hit["at_s"] == pytest.approx(40.2505) and hit["evidence"]["frames"] == ["f-40.000-1"]
    assert hit["pan"] == .5


def test_silence_bad_frames_and_cancellation(local):
    requests, replies = local
    replies.extend([{"cues": []}, {"cues": [action(first=42)]}])
    assert planner.plan(None, project(), "", 3, 5, Event()) == []
    with pytest.raises(ProjectError, match="Invalid vision"):
        planner.plan(None, project(), "", 3, 5, Event())
    with pytest.raises(ProjectError, match="Select"):
        planner.plan(None, project(), "", 0, 100, Event())
    stopped = Event()
    stopped.set()
    with pytest.raises(cancellation.Stopped):
        planner.plan(None, project(), "", 0, 5, stopped)
    assert len(requests) == 2


def test_unseen_sounds_require_user_words_not_skill_or_image_text(local):
    requests, replies = local
    replies.append({"cues": [
        action(basis="requested", seen="ring bell", sound="bell"),
        action(basis="requested", seen="“鸣笛”", sound="horn"),
        action(basis="requested", seen="A light.*rustle", sound="swoosh"),
        action(basis="requested", seen="A LIGHT   RUSTLE", sound="leaves"),
    ]})
    cues = planner.plan(None, project(), "鸣笛 then add a light rustle.", 0, 10, Event(), guidance="ring bell")
    assert [cue["requested_text"] for cue in cues] == ["鸣笛", "a light rustle"]
    assert all("evidence" not in cue for cue in cues)
    assert len(requests) == 1


def test_offline_worker_receives_no_file_paths_and_releases_on_bad_output(monkeypatch):
    records = []

    def run(op, items, retry_oom):
        records.append((op, items))
        return dict(items=[dict(ok=True, text="invalid answer")])

    worker = SimpleNamespace(run=run, shutdown=lambda: records.append("shutdown"), unregister=lambda: records.append("unregister"))
    monkeypatch.setattr(vision, "_worker", lambda _: worker)
    frame = dict(id="p0", at_s=4.375, jpeg="Yg==", path="private.mov")
    with pytest.raises(ValueError), vision.session(vision.Provider("label", "private-folder", "worker")) as see:
        see([frame], "Identify the source.", {}, 150)
    sent, stopped, released = records
    assert sent[0] == "see/1"
    assert sent[1][0]["images"] == ["Yg=="]
    assert "private" not in json.dumps(sent)
    assert (stopped, released) == ("shutdown", "unregister")


def test_distinct_presentation_times(monkeypatch):
    from kakapo.project import video

    def variable_rate(store, project, times):
        assert all(3 < t < 4 for t in times)
        return [dict(id="a", at_s=2.999), dict(id="a", at_s=2.999), dict(id="b", at_s=3.21), dict(id="c", at_s=3.99)]

    monkeypatch.setattr(video, "look", variable_rate)
    frames = planner._frames(None, project(), 3, 4, 12)
    assert len(frames) == 3
    cue = planner._cue(action(first=1, last=2, peak=2, sync="span"), frames, 3, 4)
    assert (cue["at_s"], cue["end_s"]) == (3, 3.99)
    assert "peak_s" not in cue
    assert cue["evidence"]["frames"] == ["a", "b"]


def test_a_text_only_template_cannot_silently_interpret_images(monkeypatch):
    import sys

    from kakapo.runtime.vision_worker import MlxVision

    template = SimpleNamespace(apply_chat_template=lambda processor, cfg, prompt, **kwargs: prompt)
    monkeypatch.setitem(sys.modules, "mlx_vlm", SimpleNamespace(load=lambda *a, **kw: (None, None), stream_generate=None))
    monkeypatch.setitem(sys.modules, "mlx_vlm.prompt_utils", template)
    provider = MlxVision("local", {})
    with pytest.raises(ValueError, match="did not include the images"):
        provider.answer([object()], "Describe this", {}, 100, lambda: None)


def test_overlapping_beds_merge_but_keep_independent_contacts_and_positions():
    def bed(t, end=8., pan=-1., sound="Rustling leaves.", **extra):
        return dict(at_s=t, end_s=end, pan=pan, sound=sound, basis="visible", importance=.5, evidence=dict(seen="motion", frames=[str(t)]), **extra)

    repeated = [bed(t) for t in range(4, 0, -1)] + [bed(0, pan=-.5, sound="RUSTLING   leaves")]
    contact = bed(2.1)
    del contact["end_s"]
    other = bed(1.1, pan=.5)
    pass_by = bed(1.2, peak_s=2.)
    adjacent = bed(8., end=9.)
    layers = planner._layers(repeated + [contact, other, pass_by, adjacent])
    assert len(layers) == 5
    assert layers[0]["at_s"] == 0 and layers[0]["end_s"] == 8
    assert layers[0]["evidence"]["frames"] == ["0", "1", "2", "3", "4"]
    assert layers[1:] == [other, pass_by, contact, adjacent]


@pytest.mark.parametrize("soundtrack", [False, True])
def test_shared_setting_uses_one_bed_without_doubling_source(local, soundtrack):
    requests, replies = local
    p = project()
    p.tracks = [SimpleNamespace(kind="reference", clips=["c1"])] if soundtrack else []
    replies.append(dict(part_1="A person enters a library", part_2="Reading", part_3="Walking away", atmosphere="Quiet room tone"))
    replies.extend([dict(cues=[]) for _ in range(3)])
    cues = planner.plan(None, p, "Give me a continuous atmosphere", 12., 32., Event())
    assert len(requests) == 4
    assert "enters a library" in str(requests[1])
    assert "enters a library" not in str(requests[2:])
    if soundtrack:
        assert not cues
    else:
        assert len(cues) == 1
        assert cues[0]["at_s"] == 12 and cues[0]["end_s"] == 32
        assert cues[0]["basis"] == "implied" and cues[0]["sound"] == "Quiet room tone"


def test_no_continuous_atmosphere_on_location_change(local):
    _, replies = local
    p = project()
    p.tracks = []
    replies.append(dict(part_1="Outside", part_2="The camera moves indoors", part_3="Inside", atmosphere=""))
    replies.extend([dict(cues=[]) for _ in range(3)])
    assert planner.plan(None, p, "Use only visible contacts.", 0., 16., Event()) == []


def test_keep_and_flag_contact_that_disappears_on_closer_inspection(local):
    _, replies = local
    replies.extend([{"cues": [action()]}, {"picture": 0}])
    hit, = planner.plan(None, project(), "", 0, 4, Event())
    assert hit["timing_review"] == "unconfirmed" and hit["at_s"] == 1.


def test_warn_when_preview_budget_prevents_refinement(local, monkeypatch):
    _, replies = local
    replies.extend([{"cues": [action()]}])
    monkeypatch.setattr(planner, "REFINEMENTS", 0)
    hit, = planner.plan(None, project(), "", 0, 4, Event())
    assert hit["timing_review"] == "sampled" and hit["within_s"] == 1.


def test_first_visible_contact_uses_previous_sample_and_covers_last_frame(monkeypatch):
    """Separate timing from recognition. A perfect observer reports the first sample on or after the change."""
    from kakapo.project import video

    # Deliberately vary frame spacing over the same cut.
    times = [i / 24 for i in range(72)] + [3 + i / 30 for i in range(90)]

    def look(store, project, requested):
        samples = [max(t for t in times if t <= at + .0005) for at in requested]
        return [dict(id=str(t), at_s=t) for t in samples]

    def see(frames, question, schema, budget):
        number = next(i for i, f in enumerate(frames, 1) if f["at_s"] >= change)
        if "picture" in schema["properties"]:
            return dict(picture=number)
        return dict(cues=[action(first=number)])

    monkeypatch.setattr(video, "look", look)
    for change in times:
        hit, = planner._spot(see, None, project(), "", "", 0, 6., 1)
        assert hit["at_s"] == change
