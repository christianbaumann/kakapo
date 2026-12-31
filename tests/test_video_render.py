"""The sfx fixture is a real out-of-process worker, without a model download."""
from __future__ import annotations

import hashlib
import io
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from kakapo.project.model import ProjectError
from kakapo.studio.conversation import mix_audio, preview, video_render, video_sync
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio


def _cue(ident="a", at=1., **more):
    return {**dict(id=ident, at_s=at, sound="A light metallic tap", pan=-.3, importance=.9,
                   basis="requested", within_s=.05), **more}


def _sheet(*cues):
    return [dict(op="video_sound", picture=hashlib.sha256(b"picture").hexdigest(), cues=list(cues), range_s=[0., 5.])]


@pytest.fixture
def chat(sfx):
    store = sfx.workflow.plans.store
    project = store.create("Silent film")
    project.reference = dict(artifact=store.artifacts.put_bytes(b"picture", "bin"), kind="video", duration_s=5.)
    store.save(project)
    return SimpleNamespace(project=project, studio=sfx, t=lambda en, zh: en)


def _samples(track):
    data = b"".join(track._bytes(0, track._size))
    return sf.read(io.BytesIO(data), always_2d=True)


def test_video_approval_reuse_and_undo(chat):
    step = _sheet(_cue(), _cue("b", 3., within_s=.2))
    store = chat.studio.workflow.plans.store
    before = preview.fingerprint(chat.project)
    proposal = video_render.prepare(chat, step)
    assert "2 takes" in proposal["detail"]
    card = proposal["render"](Event())
    assert preview.fingerprint(store.load(chat.project.id)) == before
    assert card["video"]["start_s"] == 0 and card["video"]["end_s"] == 5.
    assert card["video"]["cues"][1]["uncertain"] and "3.00" in card["warning"]
    original, mix, fx = [_samples(item["data"])[0] for item in card["audio"]]
    assert np.max(np.abs(original)) == 0
    assert len(mix) == chat.project.sample_rate * 5
    assert np.max(np.abs(mix)) > 0 and np.array_equal(mix, fx)
    saved = card["execute"]()
    chat.project = store.load(chat.project.id)
    lane, = chat.project.tracks
    assert lane.kind == "effects" and len(lane.clips) == 2
    assert all(clip.pan == -.3 for clip in chat.project.clips.values())
    assert len(lane.extra["video_sheet"]["cues"]) == 2
    assert "render" not in video_render.prepare(chat, step)
    saved["undo"]()
    assert preview.fingerprint(store.load(chat.project.id)) == before


def test_selective_and_manual_changes(chat):
    store = chat.studio.workflow.plans.store
    video_render.prepare(chat, _sheet(_cue(), _cue("b", 3.)))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    first, second = chat.project.clips
    untouched = chat.project.clip(first).to_dict()
    update = _sheet(_cue("b", 3., pan=.6))
    modified = video_render.prepare(chat, update)["render"](Event())
    assert len(modified["video"]["cues"]) == 1
    modified["execute"]()
    chat.project = store.load(chat.project.id)
    assert chat.project.clip(first).to_dict() == untouched
    assert chat.project.clip(second).pan == .6
    chat.project.clip(second).gain_db = -7.
    store.save(chat.project)
    with pytest.raises(ProjectError, match="edited"):
        video_render.prepare(chat, _sheet(_cue("b", 3.)))


def test_stale_and_cancelled_work(chat):
    store = chat.studio.workflow.plans.store
    proposal = video_render.prepare(chat, _sheet(_cue()))
    cancel = Event()
    cancel.set()
    with pytest.raises(ProjectError, match="cancelled"):
        proposal["render"](cancel)
    assert not chat.studio.workflow.plans.jobs
    draft = proposal["render"](Event())
    other = store.load(chat.project.id)
    other.reference["artifact"] = "changed"
    store.save(other)
    with pytest.raises(ProjectError, match="changed"):
        draft["execute"]()
    assert not store.load(chat.project.id).clips


def test_onset_not_loudest_and_boundaries(tmp_path):
    rate = 16000
    wave = np.zeros(rate, dtype=np.float32)
    wave[160:320] = .025
    wave[3200:3520] = .4
    wave[9600:9850] = .95
    path = tmp_path / "double.wav"
    sf.write(path, wave, rate)
    take = video_sync.measure("key", path, 1.)
    assert take.attack == pytest.approx(.2) and take.peak == pytest.approx(.6)
    part, = video_sync.align(_cue(at=.04), [take], (0., 1.))
    assert part.at == 0 and part.offset == pytest.approx(.16)
    assert part.at + take.attack - part.offset == pytest.approx(.04)
    moving, = video_sync.align(_cue(at=3., end_s=4., peak_s=3.1), [take], (0., 4.))
    assert moving.at + take.peak - moving.offset == pytest.approx(3.1)
    spans = list(video_sync.align(_cue(at=0., end_s=3.5), [take], (0., 4.)))
    assert spans[-1].at + spans[-1].duration == pytest.approx(3.5)
    for a, b in zip(spans, spans[1:], strict=False):
        assert a.at + a.duration == pytest.approx(b.at + b.attack)
        assert a.release == b.attack
    sf.write(path, wave * 0, rate)
    assert video_sync.measure("key", path, 1.) is None


def test_streamed_preview_preserves_trims_fades_and_silent_tails(chat):
    store = chat.studio.workflow.plans.store
    rate = chat.project.sample_rate
    wave = np.full((rate, 2), .3, np.float32)
    key = store.artifacts.put_bytes(preview.wav(wave, rate), "wav")
    project, clip = store.attach_media(chat.project.id, "tone.wav", key)
    clip.trim.update(fade_in_s=.5, fade_out_s=.3)
    track = mix_audio.Track(project, store.artifacts, interval=(.25, 1.5))
    data, sr = _samples(track)
    assert sr == rate and len(data) == round(1.25 * rate)
    assert data[0, 0] == pytest.approx(.15, abs=.001)
    assert np.max(np.abs(data[rate:])) == 0


def test_aligned_alternate_preserves_source_and_contact(chat):
    store = chat.studio.workflow.plans.store
    rate = 24000
    takes = []
    for position, polarity in [(.2, 1), (.45, -1)]:
        wave = np.zeros(rate, dtype=np.float32)
        wave[round(rate * position):round(rate * position) + 720] = .25 * polarity
        key = store.artifacts.put_bytes(preview.wav(wave, rate), "wav")
        takes.append(video_sync.measure(key, store.recording_path(key), 1.))
    original, alternative = video_render._choices(store, takes, _cue())
    assert original == takes[0].key
    assert store.artifacts.record(alternative)["inputs"] == [takes[1].key]
    assert video_sync.measure(alternative, store.recording_path(alternative), 1.).attack == pytest.approx(.2)
    assert video_sync.measure(takes[1].key, store.recording_path(takes[1].key), 1.).attack == pytest.approx(.45)


def test_no_tail_replacement_or_media_substitution(chat):
    store = chat.studio.workflow.plans.store
    draft = video_render.prepare(chat, _sheet(_cue()))["render"](Event())
    draft["execute"]()
    chat.project = store.load(chat.project.id)
    shorter = _sheet(_cue(pan=.5))
    shorter[0]["range_s"] = [0., 1.2]
    with pytest.raises(ProjectError, match="outside"):
        video_render.prepare(chat, shorter)
    saved = preview.fingerprint(chat.project)
    changed = video_render.prepare(chat, _sheet(_cue(pan=.5)))["render"](Event())
    store.recording_path(chat.project.reference["artifact"]).write_bytes(b"changed-picture")
    with pytest.raises(ProjectError, match="changed"):
        changed["execute"]()
    assert preview.fingerprint(store.load(chat.project.id)) == saved


def test_continuous_layer_splits_at_provider_limit(chat, monkeypatch):
    executor = chat.studio.workflow.plans
    monkeypatch.setattr(video_render, "MAX_SOURCE_S", 1.)
    sheet = _sheet(_cue("a", .5, end_s=4.5, sound="A soft sustained breeze"))
    card = video_render.prepare(chat, sheet)
    assert "2 takes" in card["detail"]
    saved = card["render"](Event())["execute"]()
    chat.project = executor.store.load(saved["project"])
    assert len(chat.project.clips) > 4
    lane, = chat.project.tracks
    cue, = lane.extra["video_sheet"]["cues"]
    assert cue["clips"] == lane.clips
    times = list(executor.store.times(chat.project).values())
    assert times[0][0] == .5 and sum(times[-1]) == pytest.approx(4.5)
    assert all(sum(a) > b[0] for a, b in zip(times, times[1:], strict=False))
    assert all(clip.trim["fade_in_s"] > 0 and clip.trim["fade_out_s"] > 0 for clip in chat.project.clips.values())


def test_level_and_pan_updates_do_not_regenerate_existing_take(chat, monkeypatch):
    executor = chat.studio.workflow.plans
    video_render.prepare(chat, _sheet(_cue()))["render"](Event())["execute"]()
    chat.project = executor.store.load(chat.project.id)
    before, = chat.project.clips.values()
    monkeypatch.setattr(executor, "start", lambda *a, **kw: pytest.fail("Unexpected generation"))
    card = video_render.prepare(chat, _sheet(_cue(pan=.5, importance=.3)))
    draft = card["render"](Event())
    draft["execute"]()
    after, = executor.store.load(chat.project.id).clips.values()
    assert before.id == after.id and before.takes == after.takes
    assert after.pan == .5 and after.gain_db < before.gain_db


@pytest.mark.parametrize("source_rate", [24000, 48000])
def test_stream_and_export_agree_with_overlapping_edge_fades(tmp_path, source_rate):
    from tests.test_review_mix_stream import compare, fixture

    project, artifacts = fixture(tmp_path, source_rate, 24000, 2)
    for clip in project.clips.values():
        clip.trim.update(fade_in_s=2.7, fade_out_s=2.)
    compare(tmp_path, project, artifacts)


def test_effect_markers_survive_project_archive_and_video_export(chat, tmp_path):
    import shutil

    from kakapo.project import archive, media, video
    from kakapo.project.store import ProjectStore
    from tests.test_project_video import film, sound

    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    store = chat.studio.workflow.plans.store
    pid = chat.project.id
    picture = film(tmp_path / "picture.mp4")
    with picture.open("rb") as src:
        media.import_file(store, pid, src, picture.name)
    chat.project = store.load(pid)
    assert chat.project.reference["duration_s"] == pytest.approx(1.)
    sheet = _sheet(_cue("move", .2, end_s=.8))
    sheet[0].update(picture=chat.project.reference["artifact"], range_s=[0., 1.])
    draft = video_render.prepare(chat, sheet)["render"](Event())
    draft["execute"]()
    path = tmp_path / "project.vsproj"
    archive.write(pid, store, store.artifacts, path)
    new = ProjectStore(tmp_path / "reopen")
    loaded = new.load(archive.read(path, new, new.artifacts))
    assert loaded.tracks == store.load(pid).tracks
    assert loaded.clips == store.load(pid).clips
    assert not video_render._changes(new, loaded, sheet[0], (0., 1.))
    out = tmp_path / "result.mp4"
    video.export_video(new, loaded, out)
    audio = sound(out)
    assert abs(len(audio) / 48000 - 1.) < .05
    assert np.max(np.abs(audio[:6400])) < .001 and np.max(np.abs(audio[42000:])) < .001
    assert np.max(np.abs(audio[15000:25000])) > .01


def test_directed_cue_recipe_approval_and_live_mix_revisions(chat, monkeypatch):
    executor = chat.studio.workflow.plans
    store = executor.store
    cue = _cue(seed=0, source_duration_s=1.2, source_in_s=.3, duration_s=.6, speed=1.5, highpass_hz=100., lowpass_hz=4500.,
               space=.5, drive=.25, gain_db=-3., fade_in_s=.035, fade_out_s=.17, lane="Contacts")
    proposal = video_render.prepare(chat, _sheet(cue))
    assert "1 take" in proposal["detail"]
    draft = proposal["render"](Event())
    assert not store.load(chat.project.id).clips
    draft["execute"]()
    chat.project = store.load(chat.project.id)
    clip, = chat.project.clips.values()
    assert chat.project.track(clip.track).name == "Contacts"
    assert clip.trim["fade_in_s"] == .035 and clip.trim["fade_out_s"] == .17
    assert store.times(chat.project)[clip.id] == pytest.approx((1., .6), abs=.0001)
    rec = store.artifacts.record(clip.take)
    raw, = rec["inputs"]
    source = store.artifacts.record(raw)
    assert source["op"] == "sfx/1" and source["dur"] == pytest.approx(1.2)
    assert rec["op"] == "sound_design/1" and rec["licence"] == source["licence"]
    assert rec["args"]["drive"] == .25 and rec["args"]["speed"] == 1.5
    assert len(clip.takes) == 1 and clip.gain_db == pytest.approx(clip.extra["video_mix"]["gain_db"] - 3.)
    assert "render" not in video_render.prepare(chat, _sheet(cue))

    # A reroute and a fader move don't need the generator. Removing overrides restores the automatic mix.
    monkeypatch.setattr(executor, "start", lambda *a, **kw: pytest.fail("Unexpected generation"))
    remixed = dict(cue, lane="Impacts", gain_db=2., fade_in_s=0.)
    del remixed["fade_out_s"]
    video_render.prepare(chat, _sheet(remixed))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    revised = chat.project.clip(clip.id)
    assert revised.take == clip.take and revised.gain_db == pytest.approx(clip.gain_db + 5.)
    assert revised.trim["fade_in_s"] == 0 and revised.trim["fade_out_s"] == pytest.approx(.09)
    assert chat.project.track(revised.track).name == "Impacts"
    assert clip.id not in chat.project.track(clip.track).clips
    revised.trim["fade_in_s"] = .08
    store.save(chat.project)
    with pytest.raises(ProjectError, match="edited"):
        video_render.prepare(chat, _sheet(cue))


def test_ranked_takes_and_pinned_seeds_share_raw_jobs_without_cross_contamination(chat, monkeypatch):
    store = chat.studio.workflow.plans.store
    rate = 16000
    sources = {}
    calls = []

    def render(executor, project, batch, cancel, t):
        for job in batch:
            seed = job["args"]["seed"]
            calls.append(seed)
            wave = np.full(rate, .01, np.float32)
            wave[800:1200] = {1: .45, 2: .1, 3: .8, 58: .25}[seed]
            key = store.artifacts.put_bytes(preview.wav(wave, rate), "wav", origin="made", op="sfx/1")
            sources[seed] = key
            yield key

    monkeypatch.setattr(video_render.arrangement, "_sources", render)
    step = _sheet(_cue("rank", take=2, lane="Foley"), _cue("exact", 2., seed=58, lane="Foley"),
                  _cue("third", 3., take=3, lane="Foley"), _cue("pinned", 4., seed=3, lane="Foley", source_duration_s=1.5))
    video_render.prepare(chat, step)["render"](Event())["execute"]()
    assert sorted(calls) == [1, 2, 3, 58]
    p = store.load(chat.project.id)
    lane, = p.tracks
    assert lane.name == "Foley"
    second, exact, third, pinned = [p.clip(cid) for cid in lane.clips]
    assert second.take == sources[1] and third.take == sources[2]
    assert exact.takes == [sources[58]] and pinned.takes == [sources[3]]


def test_directed_source_changes_and_limited_spans(chat, monkeypatch):
    executor = chat.studio.workflow.plans
    store = executor.store
    monkeypatch.setattr(video_render, "MAX_SOURCE_S", 1.)
    with pytest.raises(ProjectError, match="source trim"):
        video_render.prepare(chat, _sheet(_cue(source_in_s=1.1, duration_s=.5)))
    cue = _cue(seed=16, end_s=3.8, speed=2., lane="Room", fade_in_s=.04, fade_out_s=.1)
    video_render.prepare(chat, _sheet(cue))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    lane, = chat.project.tracks
    clips = [chat.project.clip(cid) for cid in lane.clips]
    assert len(clips) > 5 and len({c.take for c in clips}) == 1
    assert clips[0].trim["fade_in_s"] == .04 and clips[-1].trim["fade_out_s"] == .1
    assert clips[1].trim["fade_in_s"] == clips[0].trim["fade_out_s"]
    video_render.prepare(chat, _sheet(dict(cue, drive=.6)))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    assert chat.project.clip(clips[0].id).take != clips[0].take
    assert len(chat.project.tracks) == 1


def test_replay_deduplicates_one_source_across_many_directed_cues(chat, monkeypatch):
    store = chat.studio.workflow.plans.store
    jobs = []
    real = video_render.arrangement._sources

    def recording(executor, project, batch, cancel, t):
        jobs.extend(batch)
        return real(executor, project, batch, cancel, t)

    monkeypatch.setattr(video_render.arrangement, "_sources", recording)
    cues = [_cue(str(i), i / 55, seed=129, source_duration_s=1., name=f"Contact {i}", lane=f"Layer {i % 15}",
                 source_in_s=.1 * (i % 4), duration_s=.12, speed=.5 + (i % 4) * .5,
                 level_db=-30., fade_in_s=.01, fade_out_s=.02) for i in range(252)]
    proposal = video_render.prepare(chat, _sheet(*cues))
    card = proposal["render"](Event())
    assert not any(marker.get("uncertain") for marker in card["video"]["cues"])
    card["execute"]()
    chat.project = store.load(chat.project.id)
    job, = jobs
    assert job["args"]["dur_s"] == 1 and job["args"]["seed"] == 129
    assert len(chat.project.tracks) == 15 and len(chat.project.clips) == len(cues)
    assert {clip.name for clip in chat.project.clips.values()} == {cue["name"] for cue in cues}
    assert "render" not in video_render.prepare(chat, _sheet(*cues))
    with pytest.raises(ProjectError, match="distinct generated takes"):
        video_render.prepare(chat, _sheet(*[dict(c, seed=i + 5000) for i, c in enumerate(cues)]))


def test_directed_quiet_slice_peak_target_and_reversible_compensation(chat, monkeypatch):
    from kakapo.project import sound_design

    store = chat.studio.workflow.plans.store
    wave = np.full(16000, .5, np.float32)
    wave[8000:] = .00006
    raw = store.artifacts.put_bytes(preview.wav(wave, 16000), "wav", origin="made", op="sfx/1",
                                    licence={"commercial_use": "no"})
    monkeypatch.setattr(video_render.arrangement, "_sources", lambda *_: [raw])
    base = _cue(seed=70, name="Distant", source_duration_s=1., source_in_s=.5, duration_s=.25,
                fade_in_s=.17, fade_out_s=.2)
    for change in (dict(level_db=-18., gain_db=-3.), dict(level_db=-65.), {}, dict(level_db=-12.)):
        video_render.prepare(chat, _sheet(dict(base, **change)))["render"](Event())["execute"]()
        chat.project = store.load(chat.project.id)
        clip, = chat.project.clips.values()
        assert -60 <= clip.gain_db <= 24
        if change:
            actual = sound_design.peak_db(store.artifacts, clip.take, clip.trim) + clip.gain_db
            assert actual == pytest.approx(change["level_db"] + change.get("gain_db", 0.), abs=.02)
        else:
            assert clip.gain_db == clip.extra["video_mix"]["gain_db"]
        assert store.artifacts.record(clip.take)["licence"]["commercial_use"] == "no"


def test_replacing_one_cue_keeps_other_audible_cues_in_the_mix_estimate(chat):
    store = chat.studio.workflow.plans.store
    cues = [_cue(str(i), lane=f"Lane {i}", duration_s=.4, seed=0, source_duration_s=.5) for i in range(8)]
    video_render.prepare(chat, _sheet(*cues))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    first = chat.project.clip(chat.project.tracks[0].clips[0])
    changed = dict(cues[0], seed=12)
    # Both the omitted neighbors and the unmodified cue included in this edit count exactly once.
    video_render.prepare(chat, _sheet(changed, cues[1]))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    assert chat.project.clip(first.id).gain_db == first.gain_db
    chat.project.tracks[1].mute = True
    chat.project.tracks[2].extra["hidden"] = True
    chat.project.clip(chat.project.tracks[3].clips[0]).mute = True
    chat.project.clip(chat.project.tracks[4].clips[0]).placement["start_s"] = 3.
    store.save(chat.project)
    video_render.prepare(chat, _sheet(cues[0]))["render"](Event())["execute"]()
    current = store.load(chat.project.id)
    assert current.clip(first.id).gain_db - first.gain_db == pytest.approx(3.01, abs=.01)


def test_provider_duration_pinning_rejection_and_mid_wave_fade(chat, monkeypatch):
    from dataclasses import replace

    from kakapo.runtime.registry import Plugin

    store = chat.studio.workflow.plans.store
    original = Plugin.op
    monkeypatch.setattr(Plugin, "op", lambda plugin, op: replace(original(plugin, op), max_s=2.))
    with pytest.raises(ProjectError, match="over-limit"):
        video_render.prepare(chat, _sheet(_cue("over-limit", source_duration_s=2.1)))
    cues = [_cue("cut", source_in_s=.15, duration_s=.2), _cue("zero", source_in_s=0., duration_s=.4),
            _cue("pin", seed=0, duration_s=.25), _cue("manual", source_in_s=.3, duration_s=.33, fade_in_s=0.)]
    video_render.prepare(chat, _sheet(*cues))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    lane, = chat.project.tracks
    assert [chat.project.clip(cid).trim["fade_in_s"] for cid in lane.clips] == [.003, 0., 0., 0.]
    assert all(row["provenance"]["source_duration_s"] == 2. for row in lane.extra["video_sheet"]["cues"])


def test_render_provenance_is_private_stable_and_relative_to_the_selected_take(chat, monkeypatch):
    from dataclasses import replace

    store = chat.studio.workflow.plans.store
    original = video_render.model_parameters.bind

    def settings(*args):
        return replace(original(*args), startup={"private": "/private/path"}, values={"private": "secret value"})

    monkeypatch.setattr(video_render.model_parameters, "bind", settings)

    def generate(executor, project, jobs, cancel, t):
        for job in jobs:
            seed = job["args"]["seed"]
            wave = np.full(16000, .005, np.float32)
            wave[3200:3520] = .4
            wave[8000:8320] = seed * .3
            yield store.artifacts.put_bytes(preview.wav(wave, 16000), "wav", origin="made", op="sfx/1")

    monkeypatch.setattr(video_render.arrangement, "_sources", generate)
    original_cue = _cue(at=3., take=2)
    video_render.prepare(chat, _sheet(original_cue))["render"](Event())["execute"]()
    chat.project = store.load(chat.project.id)
    row, = chat.project.tracks[0].extra["video_sheet"]["cues"]
    evidence = row["provenance"]
    fingerprint = evidence["options_fingerprint"]
    assert len(fingerprint) == 64
    assert evidence == dict(plugin_id="test.sfx", plugin_version="1.0.0", seeds=[1, 2, 3],
                            primary_seed=2, source_duration_s=1.5, options_fingerprint=fingerprint, attack_s=.2, peak_s=.5)
    assert "private" not in str(row) and "secret value" not in str(row)
    assert row["request"] == video_render.revision([original_cue, None])
    video_render.prepare(chat, _sheet(dict(original_cue, lane="Revised", gain_db=2.)))["render"](Event())["execute"]()
    updated = store.load(chat.project.id)
    revised, = updated.tracks[-1].extra["video_sheet"]["cues"]
    assert revised["provenance"] == evidence
    chat.project = updated
    moved = _sheet(dict(original_cue, at_s=2.))
    assert "settings changed" not in video_render.prepare(chat, moved)["warning"]
    monkeypatch.setattr(video_render.model_parameters, "bind", original)
    assert "settings changed" in video_render.prepare(chat, moved)["warning"]
