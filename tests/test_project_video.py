"""The picture's clock, checked on generated films: how long it lasts, what is on screen when, sound that starts late or
early, and the exported movie. Every film is made here; frame colors and clicks say what should be found."""
import base64
import io
import json
import re
import shutil
import subprocess
import threading
import zipfile
from unittest import mock

import numpy as np
import pytest
import soundfile as sf

from kakapo import cancellation, config
from kakapo.project import archive, media, mixdown, video
from kakapo.project.model import ProjectError
from kakapo.project.store import ProjectStore

config.ensure_ffmpeg()
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
RATE = 48000


def ff(*args, **kw):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                          check=True, capture_output=True, **kw).stdout


@pytest.fixture(params=["ffprobe", "ffmpeg only"])
def tools(request, monkeypatch):
    """With and without ffprobe: the ffmpeg Kakapo ships comes alone."""
    if request.param == "ffmpeg only":
        real = shutil.which
        monkeypatch.setattr(media.shutil, "which", lambda name, *a, **k: None if name == "ffprobe" else real(name, *a, **k))


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "ws")


@pytest.fixture
def pid(store):
    return store.create("Film", sample_rate=RATE).id


def film(path, frames=24, fps=24, size="64x36", *extra):
    """A film whose frame n has brightness 16 + 8n (n below 28): a frame says which one it is."""
    ff("-f", "lavfi", "-i", f"color=black:size={size}:rate={fps},format=gray,geq=lum='16+8*mod(N,28)',format=yuv420p",
       "-frames:v", frames, *extra, "-c:v", "libx264", *([] if "-x264-params" in extra else ["-g", "12"]), "-qp", "4", path)
    return path


def click(path, at, length=2.0):
    x = np.zeros(round(length * RATE), np.float32)
    x[round(at * RATE):][:480] = 0.8
    sf.write(path, x, RATE)
    return path


def add(store, pid, path):
    with open(path, "rb") as f:
        return media.import_file(store, pid, f, path.name)


def pixels(frame):
    raw = ff("-f", "image2pipe", "-i", "-", "-f", "rawvideo", "-pix_fmt", "gray", "-", input=base64.b64decode(frame["jpeg"], validate=True))
    return np.frombuffer(raw, np.uint8)


def number(frame):
    """Which frame this is, from its brightness."""
    return round((pixels(frame).mean() - 16) / 8)


def onset(x, level=0.1):
    return int(np.argmax(np.abs(x) > level)) / RATE


def sound(path):
    raw = ff("-i", path, "-map", "0:a:0", "-ac", "1", "-ar", RATE, "-f", "f32le", "-")
    return np.frombuffer(raw, np.float32)


# ---------------- length
def test_a_silent_film_knows_how_long_it_is(store, pid, tmp_path, tools):
    r = add(store, pid, film(tmp_path / "silent.mp4", 30))
    assert r["clip"] is None and r["reference"]["duration_s"] == 1.25
    p = store.load(pid)
    assert p.reference == r["reference"] and p.reference["kind"] == "video"
    assert store.view(p)["reference"]["duration_s"] == 1.25
    assert store.view(p)["duration_s"] == 0  # the audio's own length: the picture's is beside it


@pytest.mark.parametrize("ext", ["mp4", "mov", "mkv", "ts", "avi"])
def test_length_and_frames_in_every_container(store, pid, tmp_path, ext):
    film(tmp_path / "a.mp4", 27, 25)
    path = tmp_path / f"b.{ext}"
    ff("-i", tmp_path / "a.mp4", "-c", "copy", path)
    ref = add(store, pid, path)["reference"]
    assert ref["duration_s"] == pytest.approx(27 / 25, abs=0.002)
    got = video.look(store, store.load(pid), [0, 0.5, 26 / 25])
    assert [number(f) for f in got] == [0, 12, 26]
    assert [f["at_s"] for f in got] == pytest.approx([0, 0.48, 1.04], abs=0.001)


def test_the_length_is_the_pictures_not_the_containers(store, pid, tmp_path):
    film(tmp_path / "v.mp4", 24)
    ff("-i", tmp_path / "v.mp4", "-i", click(tmp_path / "a.wav", 1, 3.0), "-c:v", "copy", "-c:a", "aac", tmp_path / "f.mp4")
    r = add(store, pid, tmp_path / "f.mp4")
    assert r["reference"]["duration_s"] == 1.0
    assert r["clip"]["dur_s"] == pytest.approx(3.0, abs=0.03)


def test_an_unreadable_picture_has_no_length(store, pid):
    key = store.artifacts.put_bytes(b"not a film", "mp4")
    p = store.set_reference(pid, key, "video", "x.mp4")
    assert p.reference == {"artifact": key, "kind": "video", "name": "x.mp4"}
    with pytest.raises(ProjectError, match="cannot be read"):
        video.look(store, p, [0])


def test_a_project_from_before_gets_its_length(store, pid, tmp_path):
    add(store, pid, film(tmp_path / "a.mp4", 24))
    p = store.load(pid)
    del p.reference["duration_s"]
    store.save(p)
    assert store.measure_reference(pid).reference["duration_s"] == 1.0
    assert store.load(pid).reference["duration_s"] == 1.0


def test_an_archive_carries_fades_and_measures_the_length_again(store, pid, tmp_path):
    ff("-i", film(tmp_path / "v.mp4", 24), "-i", click(tmp_path / "a.wav", .5, 1), "-c:v", "copy", tmp_path / "f.mp4")
    cid = add(store, pid, tmp_path / "f.mp4")["clip"]["id"]
    store.change_clip(pid, cid, trim={"fade_in_s": .2, "fade_out_s": .3})
    archive.write(pid, store, store.artifacts, tmp_path / "x.vsproj")
    other = ProjectStore(tmp_path / "other")
    # someone else's claim about the length is not taken over
    with zipfile.ZipFile(tmp_path / "x.vsproj") as a, zipfile.ZipFile(tmp_path / "y.vsproj", "w") as b:
        for n in a.namelist():
            data = a.read(n)
            if n == "project.json":
                doc = json.loads(data)
                doc["reference"]["duration_s"] = 9e99
                data = json.dumps(doc)
            b.writestr(n, data)
    p = other.load(archive.read(tmp_path / "y.vsproj", other, other.artifacts))
    assert p.reference["duration_s"] == 1.0
    assert p.clips[cid].trim == {"start_s": 0, "end_s": None, "fade_in_s": .2, "fade_out_s": .3}


# ---------------- sound beside the picture
@pytest.mark.parametrize("ext", ["mp4", "mkv", "ts"])
@pytest.mark.parametrize(("picture_at", "sound_at"), [(0, .4), (.4, 0), (.3, .3)])
def test_a_stream_that_starts_late_or_early_stays_in_sync(store, pid, tmp_path, tools, ext, picture_at, sound_at):
    film(tmp_path / "v.mp4", 48)
    path = tmp_path / f"f.{ext}"
    ff("-itsoffset", picture_at, "-i", tmp_path / "v.mp4", "-itsoffset", sound_at, "-i", click(tmp_path / "a.wav", 1.0),
       "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", path)
    r = add(store, pid, path)
    x, rate = sf.read(store.artifacts.path(store.load(pid).clips[r["clip"]["id"]].take))
    assert rate == RATE
    assert onset(x) == pytest.approx(1.0 + sound_at - picture_at, abs=0.004)
    assert r["clip"]["start_s"] == 0
    assert r["reference"]["duration_s"] == pytest.approx(2.0, abs=0.002)


def test_a_recording_without_a_picture_is_converted_as_before(store, pid, tmp_path):
    ff("-i", click(tmp_path / "a.wav", .5), "-c:a", "flac", tmp_path / "a.flac")
    r = add(store, pid, tmp_path / "a.flac")
    x, _ = sf.read(store.artifacts.path(store.load(pid).clips[r["clip"]["id"]].take))
    np.testing.assert_array_equal(x, sf.read(tmp_path / "a.wav")[0])


# ---------------- looking
def test_uneven_frames_are_found_by_their_own_times(store, pid, tmp_path):
    # frame n is shown at n*n/100 s
    film(tmp_path / "v.mkv", 12, 25, "64x36", "-vf", "settb=1/1000,setpts=N*N*10", "-fps_mode", "vfr", "-enc_time_base", "1/1000")
    add(store, pid, tmp_path / "v.mkv")
    p = store.load(pid)
    got = video.look(store, p, [0, .1, .3, .36, .5, 1.2])
    assert [number(f) for f in got] == [0, 3, 5, 6, 7, 10]
    assert [f["at_s"] for f in got] == [0, .09, .25, .36, .49, 1.0]
    assert p.reference["duration_s"] >= 1.21


@pytest.mark.parametrize("fps", [2, 12, 60])
def test_many_frames_at_once_keep_their_own_picture(store, pid, tmp_path, fps):
    add(store, pid, film(tmp_path / "v.mp4", 28, fps, "64x36", "-x264-params", "keyint=300:scenecut=0"))
    got = video.look(store, store.load(pid), [n / fps for n in range(3, 27)])
    assert [number(f) for f in got] == list(range(3, 27))
    assert [f["at_s"] for f in got] == pytest.approx([n / fps for n in range(3, 27)], abs=1e-6)


def test_a_trimmed_clip_starts_at_the_first_frame_shown(store, pid, tmp_path):
    film(tmp_path / "v.mp4", 27)
    ff("-ss", "0.3", "-i", tmp_path / "v.mp4", "-c", "copy", tmp_path / "cut.mp4")  # hidden frames before the cut
    ref = add(store, pid, tmp_path / "cut.mp4")["reference"]
    p = store.load(pid)
    first, later = video.look(store, p, [0, .5])
    assert first["at_s"] == 0 and number(first) in (7, 8)
    assert number(later) - number(first) == 12
    assert ref["duration_s"] == pytest.approx((27 - number(first)) / 24, abs=0.03)
    r = video.export_video(store, p, tmp_path / "out.mp4")
    assert r["video"] == "encoded"
    p2 = store.create("Again").id
    assert add(store, p2, tmp_path / "out.mp4")["reference"]["duration_s"] == pytest.approx(ref["duration_s"], abs=0.02)
    assert number(video.look(store, store.load(p2), [0])[0]) == number(first)


def test_a_time_survives_being_written_down(store, pid, tmp_path):
    add(store, pid, film(tmp_path / "v.mp4", 24))
    p = store.load(pid)
    all_of_them = video.look(store, p, [n / 24 for n in range(24)])
    assert [number(f) for f in all_of_them] == list(range(24))
    for digits in (3, 6):
        again = video.look(store, p, [round(f["at_s"], digits) for f in all_of_them])
        assert [f["id"] for f in again] == [f["id"] for f in all_of_them]
    assert len({f["id"] for f in all_of_them}) == 24
    # the same ids from another copy of the store's memory, and one entry for one frame
    video._read_picture.cache_clear()
    assert video.look(store, p, [.5, .501, .5])[0]["id"] == all_of_them[12]["id"]
    assert len(video.look(store, p, [.5, .501, .5])) == 1


def test_a_turned_phone_film_is_upright_and_exports_as_it_was(store, pid, tmp_path):
    ff("-f", "lavfi", "-i", "color=black:size=128x64:rate=24,drawbox=x=0:y=0:w=64:h=64:color=white:t=fill", "-frames:v", 12,
       "-c:v", "libx264", "-pix_fmt", "yuv420p", tmp_path / "v.mp4")
    ff("-display_rotation", 90, "-i", tmp_path / "v.mp4", "-c", "copy", tmp_path / "turned.mp4")
    add(store, pid, tmp_path / "turned.mp4")
    p = store.load(pid)
    before, = video.look(store, p, [.2])
    x = pixels(before).reshape(128, 64)
    assert abs(float(x[:60].mean()) - float(x[68:].mean())) > 200
    assert video.export_video(store, p, tmp_path / "out.mp4")["video"] == "copied"
    p2 = store.create("Again").id
    add(store, p2, tmp_path / "out.mp4")
    after, = video.look(store, store.load(p2), [.2])
    np.testing.assert_allclose(pixels(after).reshape(128, 64).astype(int), x.astype(int), atol=8)


def test_frames_are_bounded(store, pid, tmp_path):
    ff("-f", "lavfi", "-i", "nullsrc=size=1920x1080:rate=10,geq=random(1)*255:128:128", "-frames:v", 2, "-vf", "setsar=2",
       "-c:v", "libx264", "-preset", "ultrafast", "-qp", "10", tmp_path / "noise.mp4")
    add(store, pid, tmp_path / "noise.mp4")
    frame, = video.look(store, store.load(pid), [0])
    data = base64.b64decode(frame["jpeg"])
    assert len(data) <= video.MOST_BYTES
    shape = subprocess.run(["ffmpeg", "-hide_banner", "-i", "-"], input=data, capture_output=True).stderr.decode()
    w, h = map(int, re.search(r" (\d+)x(\d+)", shape).groups())
    assert max(w, h) <= video.MOST_SIDE and w / h == pytest.approx(32 / 9, rel=.03)


@pytest.mark.parametrize("times", [[], [0] * 25, [-1], [float("nan")], [float("inf")], [5], ["x"], None, "0", [True]])
def test_times_that_cannot_be_looked_at(store, pid, tmp_path, times):
    add(store, pid, film(tmp_path / "v.mp4", 24))
    with pytest.raises(ProjectError):
        video.look(store, store.load(pid), times)


def test_a_project_without_a_video(store, pid, tmp_path):
    for act in (lambda p: video.look(store, p, [0]), lambda p: video.export_video(store, p, tmp_path / "x.mp4")):
        with pytest.raises(ProjectError, match="no video"):
            act(store.load(pid))


def test_a_stopped_request_stops(store, pid, tmp_path):
    add(store, pid, film(tmp_path / "v.mp4", 24))
    stop = threading.Event()
    stop.set()
    with pytest.raises(cancellation.Stopped):
        video.look(store, store.load(pid), [.5], cancel=stop)
    with pytest.raises(cancellation.Stopped):
        video.export_video(store, store.load(pid), tmp_path / "x.mp4", cancel=stop)
    assert not (tmp_path / "x.mp4").exists() and not list(tmp_path.glob(".video-*"))


def test_a_playlist_named_as_a_film_opens_nothing(store, pid, tmp_path):
    film(tmp_path / "private.mp4", 24)
    key = store.artifacts.put_bytes(f"ffconcat version 1.0\nfile '{tmp_path}/private.mp4'\n".encode(), "mp4")
    p = store.set_reference(pid, key)
    assert "duration_s" not in p.reference


# ---------------- the movie
@pytest.mark.parametrize(("name", "how"), [("v.mp4", "copied"), ("v.mkv", "copied"), ("v.ts", "copied"), ("v.avi", "encoded")])
def test_the_movie_lasts_as_long_as_the_picture_with_the_mix_in_sync(store, pid, tmp_path, name, how):
    film(tmp_path / "a.mp4", 60, 24)
    ff("-i", tmp_path / "a.mp4", "-c", "copy", tmp_path / name)
    add(store, pid, tmp_path / name)
    _, t = store.add_track(pid, "Effects", "effects")
    key = store.artifacts.put(click(tmp_path / "hit.wav", 0, .1))
    store.add_clip(pid, t.id, [key], start_s=1.25)
    p = store.load(pid)
    r = video.export_video(store, p, tmp_path / "out.mp4", mark=False)
    assert r["video"] == how and r["duration_s"] == p.reference["duration_s"] == pytest.approx(2.5, abs=.002)
    made = video.picture(tmp_path / "out.mp4")
    assert made.start == 0 and made.duration_s == pytest.approx(2.5, abs=.002)
    x = sound(tmp_path / "out.mp4")
    assert onset(x) == pytest.approx(1.25, abs=.002)
    assert len(x) / RATE == pytest.approx(2.5, abs=1024 / RATE)
    p2 = store.create("Again").id
    add(store, p2, tmp_path / "out.mp4")
    assert [number(f) for f in video.look(store, store.load(p2), [0, .5, 1])] == [0, 12, 24]


def test_a_mix_longer_than_the_picture_is_cut_and_none_is_silence(store, pid, tmp_path):
    add(store, pid, film(tmp_path / "v.mp4", 24))
    video.export_video(store, store.load(pid), tmp_path / "quiet.mp4")
    x = sound(tmp_path / "quiet.mp4")
    assert len(x) / RATE == pytest.approx(1, abs=1024 / RATE) and np.abs(x).max() < 1e-4
    _, t = store.add_track(pid, "T")
    store.add_clip(pid, t.id, [store.artifacts.put(click(tmp_path / "long.wav", 0, 5))], start_s=.5)
    video.export_video(store, store.load(pid), tmp_path / "cut.mp4")
    assert len(sound(tmp_path / "cut.mp4")) / RATE == pytest.approx(1, abs=1024 / RATE)


def test_uneven_frames_keep_their_times_when_encoded_again(store, pid, tmp_path):
    ff("-f", "lavfi", "-i", "testsrc=size=63x35:rate=25", "-frames:v", 12, "-vf", "settb=1/1000,setpts=N*N*10",
       "-fps_mode", "vfr", "-enc_time_base", "1/1000", "-c:v", "ffv1", tmp_path / "v.mkv")  # odd sides, a codec mp4 lacks
    add(store, pid, tmp_path / "v.mkv")
    p = store.load(pid)
    assert video.export_video(store, p, tmp_path / "out.mp4")["video"] == "encoded"
    made = video.picture(tmp_path / "out.mp4")
    assert [made.at(x) for x in made.pts] == pytest.approx([n * n / 100 for n in range(12)], abs=.0011)


def test_markers_in_the_source_do_not_change_its_length(store, pid, tmp_path):
    marks = tmp_path / "marks.txt"
    marks.write_text(";FFMETADATA1\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1\nSTART={a}\nEND={b}\ntitle=x\n" for a, b in ((0, 1), (1, 9))))
    ff("-i", film(tmp_path / "v.mp4", 48), "-i", marks, "-map", "0", "-map_chapters", "1", "-c", "copy", tmp_path / "v.mkv")
    add(store, pid, tmp_path / "v.mkv")
    video.export_video(store, store.load(pid), tmp_path / "out.mp4")
    said = subprocess.run(["ffmpeg", "-hide_banner", "-i", tmp_path / "out.mp4"], capture_output=True, text=True).stderr
    assert "Duration: 00:00:02.0" in said


def test_a_failed_export_leaves_the_old_file(store, pid, tmp_path):
    add(store, pid, film(tmp_path / "v.mp4", 24))
    out = tmp_path / "out.mp4"
    out.write_bytes(b"before")
    with mock.patch.object(video, "_write", side_effect=ProjectError("no")), pytest.raises(ProjectError):
        video.export_video(store, store.load(pid), out)
    assert out.read_bytes() == b"before"
    with pytest.raises(ProjectError, match="mp4"):
        video.export_video(store, store.load(pid), tmp_path / "out.mov")


def test_the_movie_says_a_model_made_its_sound(store, pid, tmp_path):
    from kakapo import marking

    add(store, pid, film(tmp_path / "v.mp4", 24))
    video.export_video(store, store.load(pid), tmp_path / "out.mp4", mark=marking.fields(["a.model"], True))
    assert marking.parse(marking.tags_of(tmp_path / "out.mp4")["comment"])["composite"]


# ---------------- fades
def test_fades_at_both_ends(store, pid, tmp_path):
    _, t = store.add_track(pid, "T")
    data = io.BytesIO()
    sf.write(data, np.full(RATE, .5, np.float32), RATE, format="WAV", subtype="FLOAT")
    key = store.artifacts.put_bytes(data.getvalue(), "wav")
    _, c = store.add_clip(pid, t.id, [key], start_s=0)
    _, c = store.change_clip(pid, c.id, trim={"fade_in_s": .2})
    _, c = store.change_clip(pid, c.id, trim={"fade_out_s": .1})
    assert c.trim == {"start_s": 0, "end_s": None, "fade_in_s": .2, "fade_out_s": .1}
    x = mixdown.mix(store.load(pid), store.artifacts, channels=1).audio[:, 0]
    assert x[0] == 0 and x[-1] == pytest.approx(0, abs=1e-6)
    assert x[RATE // 10] == pytest.approx(.25, abs=1e-3) and x[RATE // 2] == .5
    assert x[-RATE // 20] == pytest.approx(.25, abs=1e-3)
    _, c = store.change_clip(pid, c.id, trim={"fade_in_s": 0})
    assert "fade_in_s" not in c.trim and c.trim["fade_out_s"] == .1
    for bad in (-1, 31, float("nan"), "x"):
        with pytest.raises(ProjectError):
            store.change_clip(pid, c.id, trim={"fade_in_s": bad})


def test_the_streamed_mix_fades_the_same_way(store, pid):
    from kakapo.reviewer import mix_stream

    _, t = store.add_track(pid, "T")
    data = io.BytesIO()
    sf.write(data, np.random.default_rng(1).uniform(-.3, .3, 3 * RATE).astype(np.float32), RATE, format="WAV", subtype="FLOAT")
    _, c = store.add_clip(pid, t.id, [store.artifacts.put_bytes(data.getvalue(), "wav")], start_s=.1)
    store.change_clip(pid, c.id, trim={"start_s": .5, "fade_in_s": 1.6, "fade_out_s": 1.5})
    p = store.load(pid)
    out = np.concatenate(list(mix_stream.Timeline(p, store.artifacts).limited_blocks()))
    np.testing.assert_allclose(out, mixdown.mix(p, store.artifacts).audio, atol=1e-6)


# ---------------- refusals and long films
@pytest.mark.parametrize("damage", ["unknown codec", "scrambled"])
def test_a_film_whose_sound_cannot_be_read_is_refused(store, pid, tmp_path, tools, damage):
    path = tmp_path / "f.mkv"
    ff("-i", film(tmp_path / "v.mp4", 24), "-i", click(tmp_path / "a.wav", .5, 1), "-c:v", "copy", "-c:a", "ac3", path)
    data = path.read_bytes()
    assert data.count(b"A_AC3") == 1 and data.count(b"\x0b\x77") > 20
    path.write_bytes(data.replace(b"A_AC3", b"A_XYZ") if damage == "unknown codec" else data.replace(b"\x0b\x77", b"\0\0"))
    with pytest.raises(ProjectError, match="sound of this video"):
        add(store, pid, path)
    p = store.load(pid)
    assert p.reference is None and not p.clips


def test_sound_that_ends_before_the_picture_starts_is_no_sound(store, pid, tmp_path):
    ff("-itsoffset", 2, "-i", film(tmp_path / "v.mp4", 24), "-i", click(tmp_path / "a.wav", .5, 1), "-c:v", "copy", "-c:a", "aac",
       tmp_path / "f.mkv")
    r = add(store, pid, tmp_path / "f.mkv")
    assert r["clip"] is None and r["reference"]["duration_s"] == pytest.approx(1, abs=.002)


@pytest.mark.parametrize(("channels", "kept"), [(1, 1), (2, 2), (6, 2)])
def test_a_films_sound_can_be_mixed_and_previewed(store, pid, tmp_path, channels, kept):
    from kakapo.reviewer import mix_stream

    x = np.zeros((RATE, channels), np.float32)
    x[RATE // 2:, 0] = .5
    sf.write(tmp_path / "a.wav", x, RATE, format="WAVEX")
    ff("-i", film(tmp_path / "v.mp4", 24), "-i", tmp_path / "a.wav", "-c:v", "copy", "-c:a", "flac", tmp_path / "f.mkv")
    r = add(store, pid, tmp_path / "f.mkv")
    x, _ = sf.read(store.recording_path(store.load(pid).clips[r["clip"]["id"]].take), always_2d=True)
    assert x.shape[1] == kept and np.abs(x[:, 0]).max() > .1
    if kept == 2:
        assert np.abs(x[:, 1]).max() < .01  # left stays left
    assert list(mix_stream.Timeline(store.load(pid), store.artifacts).limited_blocks())


def test_a_linked_file_is_not_the_projects_video(store, pid, tmp_path):
    key = add(store, pid, film(tmp_path / "v.mp4", 24))["reference"]["artifact"]
    path = store.artifacts.path(key)
    path.unlink()
    path.symlink_to(tmp_path / "v.mp4")
    with pytest.raises(ProjectError, match="unavailable"):
        video.look(store, store.load(pid), [0])
    with pytest.raises(ProjectError, match="unavailable"):
        video.export_video(store, store.load(pid), tmp_path / "out.mp4")


def _noisy(store, pid, seconds, channels=1):
    _, t = store.add_track(pid, "T")
    x = np.random.default_rng(1).uniform(-.9, .9, (round(seconds * RATE), channels)).astype(np.float32)
    data = io.BytesIO()
    sf.write(data, x, RATE, format="WAV", subtype="FLOAT")
    key = store.artifacts.put_bytes(data.getvalue(), "wav")
    for at in (0, .4):  # together above the limiter's ceiling
        store.add_clip(pid, t.id, [key], start_s=at)
    return store.load(pid)


def test_the_streamed_export_is_the_projects_mix(store, pid, tmp_path):
    p = _noisy(store, pid, 4)
    whole = mixdown.mix(p, store.artifacts)
    with mock.patch.object(mixdown, "mix", side_effect=AssertionError("held in memory")):
        peak = video._write_mix(p, store.artifacts, tmp_path / "a.wav", 3.3, None)  # cut inside the sound
        video._write_mix(p, store.artifacts, tmp_path / "b.wav", 6, None)  # silence after it
    x, y = (sf.read(tmp_path / n, dtype="float32")[0] for n in ("a.wav", "b.wav"))
    assert len(x) == round(3.3 * RATE) and len(y) == 6 * RATE
    np.testing.assert_allclose(x, whole.audio[:len(x)], atol=1e-6)
    np.testing.assert_allclose(y[:len(whole.audio)], whole.audio, atol=1e-6)
    assert not y[len(whole.audio):].any() and 1 < peak <= whole.peak_before_limit


def test_only_a_short_mix_is_ever_held_in_memory(store, pid, tmp_path, monkeypatch):
    p = _noisy(store, pid, 1, channels=6)  # which cannot be streamed
    assert video._write_mix(p, store.artifacts, tmp_path / "a.wav", 2, None) > 0
    assert sf.info(tmp_path / "a.wav").frames == 2 * RATE
    monkeypatch.setattr(video, "MOST_HELD_S", 1)
    with pytest.raises(ProjectError, match="mono or stereo"):
        video._write_mix(p, store.artifacts, tmp_path / "b.wav", 2, None)


def test_a_rate_an_mp4_cannot_carry_is_converted(store, tmp_path):
    pid = store.create("Odd", sample_rate=37000).id
    add(store, pid, film(tmp_path / "v.mp4", 24))
    _, t = store.add_track(pid, "T")
    store.add_clip(pid, t.id, [store.artifacts.put(click(tmp_path / "hit.wav", 0, .1))], start_s=.5)
    assert video.export_video(store, store.load(pid), tmp_path / "out.mp4")["sample_rate"] == 48000
    assert onset(sound(tmp_path / "out.mp4")) == pytest.approx(.5, abs=.002)
