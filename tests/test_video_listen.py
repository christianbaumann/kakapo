"""An agent's listening excerpt carries the chosen generated effects and nothing else, at their mixed level."""
import base64
import io
import json
import wave

import numpy as np
import pytest
import soundfile as sf

from kakapo.project import mixdown
from kakapo.project.model import ProjectError
from kakapo.project.store import ProjectStore
from kakapo.studio import video_listen

RATE = 48000
SECONDS = 20.


def tone(seconds, hz=440., level=.2, rate=RATE, channels=1):
    t = np.arange(round(seconds * rate)) / rate
    return np.repeat((level * np.sin(2 * np.pi * hz * t)).astype(np.float32)[:, None], channels, axis=1)


def put(store, data, rate=RATE, **record):
    buf = io.BytesIO()
    sf.write(buf, data, rate, format="WAV", subtype="FLOAT")
    return store.artifacts.put_bytes(buf.getvalue(), "wav", **{"origin": "made", "op": "sfx/1", **record})


class Film:
    def __init__(self, path, channels=2, rate=RATE):
        self.store = ProjectStore(path)
        self.artifacts = self.store.artifacts
        self.project = self.store.create("Private title", sample_rate=rate, channels=channels)
        self.project.reference = dict(artifact="film-key", kind="video", duration_s=SECONDS, name="secret.mp4")
        self.store.save(self.project)
        self.lanes = {}

    def add(self, data, at, *, lane="Effects", kind="effects", rate=RATE, record=None, **settings):
        key = data if isinstance(data, str) else put(self.store, data, rate, **(record or {}))
        if lane not in self.lanes:
            _, track = self.store.add_track(self.project.id, lane, kind)
            self.lanes[lane] = track.id
        _, clip = self.store.add_clip(self.project.id, self.lanes[lane], [key], start_s=at)
        self.project = self.store.load(self.project.id)
        clip = self.project.clip(clip.id)
        clip.kind = "effect" if kind == "effects" else "audio"
        for name, value in settings.items():
            setattr(clip, name, value)
        self.store.save(self.project)
        return clip.id

    def track(self, lane="Effects"):
        return self.project.track(self.lanes[lane])

    def hear(self, ids, start, end):
        return video_listen.excerpt(self.project, self.artifacts, ids, start, end)


@pytest.fixture
def film(tmp_path):
    return Film(tmp_path)


def pcm(result):
    data = base64.b64decode(result["audio"], validate=True)
    with wave.open(io.BytesIO(data)) as audio:
        assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) == (1, 2, 24000)
        return np.frombuffer(audio.readframes(audio.getnframes()), "<i2") / 32768


def codes(result):
    return [hint["code"] for hint in result["metrics"]["hints"]]


def expected(film, start, end):
    """The same passage of the ordinary export mix, for a project holding effects only."""
    mix = mixdown.mix(film.project, film.artifacts).audio
    mix = np.pad(mix, ((0, max(0, round(end * RATE) - len(mix))), (0, 0)))
    return mixdown.resample(mixdown.to_channels(mix, 1), RATE, 24000)[round(start * 24000):round(end * 24000), 0]


# ---------------- the mix
@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("source_rate", [48000, 44100])
def test_matches_the_export_mix_with_gain_pan_trim_and_fades(tmp_path, channels, source_rate):
    film = Film(tmp_path, channels)
    noise = np.random.default_rng(3).normal(0, .1, (source_rate * 5, 2)).astype(np.float32)
    a = film.add(noise, 1., rate=source_rate, pan=-.6, gain_db=-4.,
                 trim=dict(start_s=.5, end_s=4.2, fade_in_s=.7, fade_out_s=1.1))
    b = film.add(tone(3), 2.5, lane="Hits", pan=.8, gain_db=2.)
    film.track("Hits").gain_db = -3.
    result = film.hear([a, b], .75, 6.)
    heard = pcm(result)
    assert len(heard) == 24000 * 5.25
    np.testing.assert_allclose(heard, expected(film, .75, 6.), atol=1e-3)
    json.dumps(result, allow_nan=False)


def test_levels_are_not_normalized(film):
    clip = film.add(tone(4, level=.01), 0.)
    result = film.hear([clip], 1., 3.)
    assert np.max(np.abs(pcm(result))) == pytest.approx(.01, rel=.02)
    assert result["metrics"]["peak_db"] == pytest.approx(-40, abs=.1)
    assert result["metrics"]["rms_db"] == pytest.approx(-43, abs=.1)


def test_the_limiter_matches_the_whole_mix_and_is_reported(film):
    ids = [film.add(tone(6, hz, .7), 1., lane=str(hz)) for hz in (300., 470.)]
    result = film.hear(ids, 2., 4.)
    np.testing.assert_allclose(pcm(result), expected(film, 2., 4.), atol=2e-3)
    metrics = result["metrics"]
    assert metrics["peak_before_limit_db"] > 0 and metrics["peak_db"] <= -.9 and metrics["limited_s"] > 0
    assert "limited" in codes(result)


def test_a_following_clip_keeps_its_place(film):
    line = film.add(tone(2), 4., lane="Voice", kind="dialogue", record=dict(origin="imported"))
    clip = film.add(tone(1), 0.)
    film.project.clip(clip).placement = dict(anchor=line, offset_s=1.5, start_s=0.)
    row, = film.hear([clip], 5., 7.)["metrics"]["clips"]
    assert row["at_s"] == 5.5 and row["end_s"] == 6.5


# ---------------- isolation
def test_nothing_else_reaches_the_audio_or_the_numbers(film, tmp_path):
    ids = [film.add(tone(3), 2.), film.add(tone(1, 900.), 6.)]
    before = film.hear(ids, 1., 8.)
    # Loud enough that its limiter gain alone would be audible in a shared mix.
    noise = np.random.default_rng(8).normal(0, 1., (RATE * 18, 1)).astype(np.float32)
    private = [film.add(noise, 0., lane="Reference", kind="reference", record=dict(origin="imported"), name="Private memo"),
               film.add(noise * .9, 0., lane="Voice", kind="dialogue", record=dict(origin="imported")),
               film.add(noise * .8, 0., name="Unshared effect")]
    film.track("Voice").solo = True
    after = film.hear(ids, 1., 8.)
    assert after == before
    assert film.track("Voice").solo
    text = json.dumps(after["metrics"])
    for secret in ("Private", "secret", "Unshared", "film-key", *private, *(film.project.clip(c).take for c in ids + private)):
        assert f'"{secret}"' not in text and (len(secret) < 6 or secret not in text)


def test_solo_of_one_clip(film):
    a, b = film.add(tone(2), 1.), film.add(tone(2, 1200.), 1.)
    both, one = film.hear([a, b], 1., 3.), film.hear([a], 1., 3.)
    assert not np.array_equal(pcm(both), pcm(one))
    assert [row["id"] for row in one["metrics"]["clips"]] == [a] and one["metrics"]["clips"][0]["over_others_db"] is None
    np.testing.assert_allclose(pcm(one)[2000:4000], tone(2, 440., rate=24000)[2000:4000, 0], atol=1e-3)


@pytest.mark.parametrize("kind", ["dialogue", "music", "reference"])
def test_clips_outside_effects_tracks_are_refused(film, kind):
    clip = film.add(tone(2), 1., lane="Other", kind=kind)
    with pytest.raises(ProjectError, match="Only generated effects"):
        film.hear([clip], 0., 4.)


def test_a_recording_on_an_effects_track_is_refused_even_when_processed(film):
    recording = put(film.store, tone(2, 333.), origin="imported", name="memo.wav")
    denoised = put(film.store, tone(2, 334.), op="clean/1", inputs=[recording])
    trimmed = put(film.store, tone(2, 335.), op="sound_design/1", inputs=[denoised])
    good = film.add(tone(2), 1.)
    for key in (recording, denoised, trimmed):
        with pytest.raises(ProjectError, match="Only generated effects") as error:
            film.hear([good, film.add(key, 1.)], 0., 4.)
        assert "memo" not in str(error.value)


def test_a_processed_effect_outlives_its_collected_source(film):
    source = put(film.store, tone(2, 500.))
    clip = film.add(put(film.store, tone(2, 501.), op="sound_design/1", inputs=[source]), 1.)
    film.hear([clip], 0., 4.)
    assert source in film.artifacts.collect()
    assert not film.hear([clip], 0., 4.)["metrics"]["silent"]


def test_the_project_is_not_changed(film):
    clip = film.add(tone(2), 1., pan=.3)
    before = film.project.to_dict()
    film.hear([clip], 0., 4.)
    assert film.project.to_dict() == before


# ---------------- bounds and bad data
@pytest.mark.parametrize("start,end", [
    (-.1, 2.), (2., 2.), (3., 2.), (0., 20.001), (0., 12.01), (float("nan"), 2.), (0., float("nan")),
    (0., float("inf")), (None, 2.), ("0", 2.), (False, True), (1., 1.000001)])
def test_invalid_ranges(film, start, end):
    clip = film.add(tone(2), 1.)
    with pytest.raises(ProjectError):
        film.hear([clip], start, end)


def test_longest_range_and_the_end_of_the_picture(film):
    clip = film.add(tone(4), 18.)  # runs past the picture
    assert len(pcm(film.hear([clip], 8., 20.))) == 12 * 24000
    assert len(pcm(film.hear([clip], .3, 12.3))) == 12 * 24000
    assert np.max(np.abs(pcm(film.hear([clip], 19.9, 20.))[-20:])) > .01


@pytest.mark.parametrize("duration", [None, 0, float("nan"), float("inf"), "20", True])
def test_the_picture_needs_a_duration(film, duration):
    clip = film.add(tone(2), 0.)
    film.project.reference["duration_s"] = duration
    with pytest.raises(ProjectError):
        film.hear([clip], 0., 1.)


@pytest.mark.parametrize("ids", [[], None, "c1", ["c1", "c1"], ["nope"], [3], ["c1", "nope"], ["../c1"], ["c1"] * 600])
def test_invalid_selections(film, ids):
    assert film.add(tone(2), 0.) == "c1"
    with pytest.raises(ProjectError):
        film.hear(ids, 0., 1.)


@pytest.mark.parametrize("change", [
    dict(status="pending"), dict(status="stale"), dict(takes=[]), dict(takes=["0" * 64]), dict(takes=["../secret"]),
    dict(gain_db=float("nan")), dict(gain_db=1e9), dict(pan=float("nan")), dict(pan=2.), dict(trim=dict(start_s=float("nan"))),
    dict(trim=dict(start_s=1.5, end_s=1.)), dict(trim=dict(start_s=50.)), dict(placement=dict(start_s="soon")), dict(track="t9")])
def test_incomplete_or_corrupt_clips_refuse_the_request(film, change):
    good, bad = film.add(tone(2), 0.), film.add(tone(2, 600.), 10.)
    for name, value in change.items():
        setattr(film.project.clip(bad), name, value)
    # Also when the bad clip would not sound within the range.
    with pytest.raises(ProjectError) as error:
        film.hear([good, bad], 0., 2.)
    assert "secret" not in str(error.value) and str(film.artifacts.root) not in str(error.value)


def test_missing_replaced_and_nonfinite_files_are_refused(film):
    clip = film.add(tone(2), 0.)
    path = film.artifacts.path(film.project.clip(clip).take)
    sf.write(path, tone(2, 700.), RATE, subtype="FLOAT")
    with pytest.raises(ProjectError, match="changed"):
        film.hear([clip], 0., 1.)
    path.unlink()
    with pytest.raises(ProjectError) as error:
        film.hear([clip], 0., 1.)
    assert str(path) not in str(error.value)
    broken = tone(2)
    broken[RATE // 2] = np.nan
    with pytest.raises(ProjectError):
        film.hear([film.add(broken, 0.)], 0., 1.)


# ---------------- measurements
def test_silent_range_and_muted_clips(film):
    a, b = film.add(tone(1), 1.), film.add(tone(1, 700.), 3., mute=True)
    result = film.hear([a, b], 3., 5.)
    metrics = result["metrics"]
    assert not np.any(pcm(result)) and metrics["silent"] and metrics["clips"] == [] and metrics["onsets"] == []
    assert metrics["peak_db"] is metrics["rms_db"] is metrics["balance_db"] is metrics["peak_at_s"] is None
    assert metrics["quiet_s"] == 2. and set(metrics["levels"]["rms_db"]) == {None}
    assert codes(result) == ["silent", "muted"] and metrics["hints"][1]["clip"] == b
    json.dumps(metrics, allow_nan=False)
    film.track().mute = True
    assert codes(film.hear([a], 0., 3.)) == ["silent", "muted"]


def test_gaps_onsets_and_levels_use_picture_time(film):
    ids = [film.add(tone(1), 5.), film.add(tone(1), 8.)]
    metrics = film.hear(ids, 4., 10.)["metrics"]
    assert metrics["start_s"] == 4. and metrics["end_s"] == 10.
    np.testing.assert_allclose(metrics["gaps"], [[4, 5], [6, 8], [9, 10]], atol=.021)
    np.testing.assert_allclose([hit["at_s"] for hit in metrics["onsets"]], [5, 8], atol=.021)
    assert set(metrics["notes"]) == {"quiet_gap"}
    levels = metrics["levels"]
    assert levels["step_s"] == .25 and len(levels["rms_db"]) == len(levels["peak_db"]) == 24
    assert levels["rms_db"][3] is None and levels["rms_db"][5] == pytest.approx(-17, abs=.1)
    longest, *_ = [hint for hint in metrics["hints"] if hint["code"] == "quiet_gap"]
    assert longest["at_s"] == pytest.approx(6, abs=.021)


def test_bands_and_stereo(film):
    low, high = film.add(tone(4, 100.), 0., pan=-1.), film.add(tone(4, 8000., channels=2) * [[1, -1]], 6.)
    rumble, air = film.hear([low, high], 1., 3.), film.hear([low, high], 7., 9.)
    assert rumble["metrics"]["bands_db"]["low"] == pytest.approx(rumble["metrics"]["rms_db"], abs=.2)
    assert air["metrics"]["bands_db"]["high"] == pytest.approx(air["metrics"]["rms_db"], abs=.2)
    assert rumble["metrics"]["balance_db"] == -60 and "one_sided" in codes(rumble) and "mono_loss" not in codes(rumble)
    assert air["metrics"]["balance_db"] == 0 and "mono_loss" in codes(air)
    assert np.max(np.abs(pcm(air))) < 1e-3


def test_buried_clip_abrupt_edge_and_flattened_take(film):
    cut = tone(2.0013, 500., .4)
    loud, faint = film.add(cut, 1.), film.add(tone(1, 900., .01), 1.5)
    flat = film.add(np.clip(tone(2, 200., 3.), -1, 1), 6., gain_db=-20.)
    result = film.hear([loud, faint, flat], 0., 9.)
    hints = {hint["code"]: hint for hint in result["metrics"]["hints"]}
    assert hints["buried"]["clip"] == faint and 1.5 <= hints["buried"]["at_s"] <= 2.5
    assert hints["hard_edge"]["clip"] == loud and hints["hard_edge"]["at_s"] == pytest.approx(3.001, abs=.001)
    assert hints["source_clipping"]["clip"] == flat and "limited" not in hints
    rows = {row["id"]: row for row in result["metrics"]["clips"]}
    assert rows[faint]["over_others_db"] == pytest.approx(-32, abs=.2) and rows[flat]["over_others_db"] is None
    assert not {"hard_edge", "source_clipping", "buried"} & set(codes(film.hear([faint], 1.6, 2.4)))


def test_the_report_stays_small_in_a_dense_scene(film):
    key = put(film.store, tone(.3, level=.05))
    ids = [film.add(key, .1 * i) for i in range(110)]
    metrics = film.hear(ids, 0., 12.)["metrics"]
    assert metrics["clips_playing"] == 110 and len(metrics["clips"]) == 48
    assert len(metrics["hints"]) <= 16 and len(metrics["onsets"]) <= 24
    assert len(json.dumps(metrics)) < 12000
