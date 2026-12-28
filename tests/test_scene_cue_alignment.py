"""A chapter's generated sound follows the spoken words until the editor takes control."""
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from kakapo import book_project
from kakapo.studio import chapter_strip, scene_alignment
from tests.chapter_fixture import make_studio, rows


@pytest.fixture
def scene(tmp_path):
    studio = make_studio(tmp_path)
    shelf = studio.workflow.shelf
    bid = studio.context["book"]
    store = shelf.chapters.store
    project, _ = chapter_strip.companion(store, bid, 1, "Test", create=True)
    layout = chapter_strip.chapter_layout(tmp_path, bid, 1, store=store)
    row = layout["lines"][1]
    clip = book_project.narration_clips(project)[1]
    anchor = "here"
    offset, timing = scene_alignment.cue_offset(dict(anchor=anchor), clip, row)
    track = next(t for t in project.tracks if t.kind == "effects")
    project, effect = store.add_clip(project.id, track.id, takes=[clip.take], kind="effect", start_s=row["start_s"] + offset)
    assert effect.placement["anchor"] == clip.id and timing == "estimated"
    effect.extra["scene_cue"] = dict(line_id=rows(studio)[1]["id"], anchor=anchor, offset_s=effect.placement["offset_s"], timing=timing)
    store.save(project)

    def sync(*, persist=True):
        source = rows(studio)
        lay = chapter_strip.layout(tmp_path, source)
        draft = chapter_strip.narrate(store, bid, 1, source, lay, persist=persist)
        return draft.clip(effect.id)

    def retake():
        source = rows(studio)
        sf.write(tmp_path / "retake.wav", np.zeros(72000), 24000)
        source[1]["res"] = dict(path="retake.wav", dur=3)
        shelf.save_lines(bid, 1, source)

    return SimpleNamespace(store=store, pid=project.id, tid=track.id, lead=clip.id, effect=effect.id,
                           offset=effect.placement["offset_s"], sync=sync, retake=retake)


def transcript(take):
    words = [dict(text=w, start=at, end=at + .1) for w, at in zip(("Is", "anyone", "here", "1"), (.12, .36, 1.28, 1.6), strict=True)]
    return dict(take=take, segments=[dict(text="Is anyone here? 1", words=words)])


def test_cues_follow_an_actual_retake_and_use_only_its_word_marks(scene, monkeypatch):
    scene.retake()
    # A preview sees the updated timing without changing the live project.
    new = scene.sync(persist=False)
    assert new.placement["offset_s"] == pytest.approx(scene.offset * 1.5, abs=2e-6)
    project = scene.store.load(scene.pid)
    assert project.clip(scene.effect).placement["offset_s"] == scene.offset
    lead = project.clip(scene.lead)
    assert len(lead.takes) == 2
    lead.checks["transcript"] = transcript(lead.takes[0])
    scene.store.save(project)
    assert scene.sync().extra["scene_cue"]["timing"] == "estimated"
    project = scene.store.load(scene.pid)
    lead = project.clip(scene.lead)
    lead.checks["transcript"] = transcript(lead.take)
    scene.store.save(project)
    for phrase, expected in (("Is", .12), ("anyone", .36), ("here", 1.28)):
        assert scene_alignment.cue_offset(dict(anchor=phrase), lead, dict(text="Is anyone here? 1", dur_s=3)) == (expected, "aligned")
    aligned = scene.sync()
    assert aligned.placement["offset_s"] == aligned.extra["scene_cue"]["offset_s"] == 1.28
    assert aligned.extra["scene_cue"]["timing"] == "aligned"
    monkeypatch.setattr(scene.store, "save", lambda p: pytest.fail("Repeated layout rewrote the project"))
    assert scene.sync().placement == aligned.placement


@pytest.mark.parametrize("change", ["move", "different-line", "track-lock", "clip-lock", "line-lock", "project-lock", "stale", "stale-id", "unmarked"])
def test_retake_leaves_manual_changes_protection_and_stale_cues_alone(scene, change):
    project = scene.store.load(scene.pid)
    clip = project.clip(scene.effect)
    if change in {"move", "different-line"}:
        start = clip.placement["start_s"] - .3 if change == "move" else scene.offset
        project, clip = scene.store.move_clip(scene.pid, clip.id, start_s=start)
    elif change == "stale":
        clip.extra["scene_cue"]["anchor"] = "removed"
    elif change == "stale-id":
        clip.extra["scene_cue"]["line_id"] = "old"
    elif change == "unmarked":
        clip.extra.pop("scene_cue")
    else:
        target = {"clip-lock": clip, "track-lock": project.track(scene.tid),
                  "line-lock": project.clip(scene.lead), "project-lock": project}[change]
        target.extra["locked"] = True
    scene.store.save(project)
    scene.retake()
    assert scene.sync().placement == clip.placement


@pytest.mark.parametrize("anchor", ["aa", "", None, 8, "not present"])
def test_ambiguous_or_invalid_phrases_cannot_move_anything(anchor):
    with pytest.raises(ValueError, match="exactly once"):
        scene_alignment.cue_offset(dict(anchor=anchor), None, dict(text="aaa", dur_s=2))
