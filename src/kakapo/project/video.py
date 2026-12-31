"""The picture of a project: its length, frames to look at, and a movie of it with the project's mix.

One clock everywhere: seconds from the first frame a player shows, which is also where the project's timeline starts. A
file can start at another time, hold hidden frames before its first (a trimmed phone clip), change its frame rate or
repeat frames, so nothing here multiplies a frame rate. Times come from the file's own presentation timestamps (pts).

Only the ffmpeg program is used: the one Kakapo ships has no ffprobe beside it."""
from __future__ import annotations

import base64
import re
import subprocess
import tempfile
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

from kakapo import cancellation, config, portable
from kakapo.project import mixdown
from kakapo.project.model import MAX_S, ProjectError

MOST_FRAMES = 24  # frames one look returns
MOST_SIDE = 768  # pixels, the longer side of a returned frame
MOST_BYTES = 256 * 1024  # of one returned JPEG
MOST_HELD_S = 1800  # of a mix kept in memory, where it cannot be streamed
SNAP_S = 0.0005  # a time written to the millisecond still finds the frame it was read from
COPIED = {"h264", "hevc", "av1", "vp9", "mpeg4"}  # pictures an mp4 holds as they are
ENCODERS = ("libx264", "libopenh264", "h264_videotoolbox", "mpeg4")
AAC_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000, 64000, 88200, 96000)
# Containers only. A playlist renamed .mp4 could otherwise have ffmpeg open other files.
SAFE = ["-protocol_whitelist", "file,pipe", "-format_whitelist",
        "mov,mp4,matroska,webm,avi,mpegts,mpeg,mpegvideo,flv,asf,ogg,mxf,nut,dv,rm,wtv,ivf,h264,hevc,m4v,gif,apng"]
# Keep each frame's own time. ffmpeg 5 renamed -vsync, later ones removed it and the number for "the source's clock".
OWN_TIMES = (["-fps_mode", "vfr", "-enc_time_base", "demux"], ["-fps_mode", "vfr", "-enc_time_base", "-1"],
             ["-vsync", "vfr", "-enc_time_base", "-1"])
EVERY_FRAME = (["-fps_mode", "passthrough"], ["-vsync", "passthrough"])  # none repeated or dropped to fit a rate
_NO_OPTION = re.compile(r"Unrecognized option|Option not found|Invalid time ?base")
_PACKET = re.compile(r"^0,\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*\d+,\s*\w+(?:, F=0x([0-9A-F]+))?", re.M)
_FRAME = re.compile(r"\] n:\s*\d+ pts:\s*(-?\d+|NOPTS)(?:.*? duration:\s*(\d+))?")
_NONE = -(1 << 63)  # a packet without a timestamp


class _Failed(Exception):
    """ffmpeg ended with an error. Holds what it said."""


@dataclass(frozen=True)
class Picture:
    """When each frame of a file is shown, in units of `base` seconds on the file's own clock."""
    base: Fraction
    pts: tuple[int, ...]  # distinct and ascending, from the first frame shown
    keys: tuple[int, ...]  # those a decoder can start from (empty: unknown)
    last: int  # how long the last frame stays
    codec: str
    whole: bool  # every stored frame is shown, so the stream can be copied as it is

    cadence: int = 0  # ticks per frame, only when presentation times were missing

    @property
    def start(self) -> Fraction:
        """Seconds on the file's clock at which the first frame is shown."""
        return self.pts[0] * self.base

    @property
    def duration_s(self) -> float:
        return round(float((self.pts[-1] + self.last - self.pts[0]) * self.base), 6)

    def at(self, pts: int) -> float:
        return round(float((pts - self.pts[0]) * self.base), 6)

    def frame(self, at_s: float) -> int:
        """The pts of the frame on screen at at_s."""
        pts = self.start + Fraction(at_s + SNAP_S)
        return self.pts[max(0, bisect_right(self.pts, pts / self.base) - 1)]


# ---------------- running ffmpeg
def _ffmpeg(args, *, cancel=None, timeout=600) -> tuple[str, str]:
    """Run ffmpeg to its end and return (stdout, stderr). cancel: an Event that stops it (default: the request's own)."""
    config.ensure_ffmpeg()
    cancel = cancel or cancellation.current()
    # Files, not pipes: a long film lists hundreds of thousands of frames.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            process = subprocess.Popen(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", *map(str, args)],
                                       stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        except OSError:
            raise ProjectError("Working with video needs ffmpeg, which is not installed.") from None
        deadline = time.monotonic() + timeout
        try:
            while process.poll() is None:
                if cancel is not None and cancel.is_set():
                    raise cancellation.Stopped()
                if time.monotonic() > deadline:
                    raise ProjectError("Reading or writing this video took too long.")
                try:
                    process.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        texts = []
        for f in (out, err):
            f.seek(0)
            texts.append(f.read().decode("utf-8", errors="replace"))
    if process.returncode:
        raise _Failed(texts[1][-2000:])
    return texts[0], texts[1]


def _input(path, *before):
    """The file as an input whose timestamps stay the file's own."""
    return ["-copyts", *before, *SAFE, "-i", path]


def _shown(text):
    """What the showinfo filter reported: (base, [(pts, duration), ...])."""
    base = re.search(r"config in time_base: (\d+)/(\d+)", text)
    frames = [(int(p), int(d or 0)) for p, d in _FRAME.findall(text) if p != "NOPTS"]
    return (Fraction(int(base[1]), int(base[2])) if base and int(base[1]) else None), frames


# ---------------- when each frame is shown
def picture(path, *, cancel=None) -> Picture | None:
    """The frame times of a video file, or None when it has no picture ffmpeg can show."""
    path = Path(path)
    stat = path.stat()
    known = (str(path), stat.st_size, stat.st_mtime_ns)
    return _picture(known, cancel)


class _Known(tuple):
    """A file as a cache key, with the caller's cancel signal carried along but not compared."""


def _picture(known, cancel):
    key = _Known(known)
    key.cancel = cancel
    return _read_picture(key)


@lru_cache(maxsize=16)
def _read_picture(known) -> Picture | None:
    path, cancel = known[0], known.cancel
    try:
        # The first frame a decoder gives. Packets before it are hidden, or cannot be decoded on their own.
        _, text = _ffmpeg([*_input(path), "-map", "0:V:0", "-vf", "showinfo=checksum=0", "-frames:v", "1",
                           "-f", "null", "-"], cancel=cancel, timeout=120)
        base, head = _shown(text)
        if not base or not head:
            return None
        listed, _ = _ffmpeg(["-loglevel", "error", *_input(path), "-map", "0:V:0", "-c", "copy", "-f", "framecrc", "-"],
                            cancel=cancel)
    except _Failed:
        return None
    tb = re.search(r"^#tb 0: (\d+)/(\d+)", listed, re.M)
    codec = re.search(r"^#codec_id 0: (\S+)", listed, re.M)
    codec = codec[1] if codec else ""
    # Flags are printed for all but plain key frames: 1 key, 4 not shown.
    packets = [(int(p), int(d), int(f, 16) if f else 1) for _, p, d, f in _PACKET.findall(listed)]
    first = head[0][0]
    if tb and packets and Fraction(int(tb[1]), int(tb[2])) == base and all(p != _NONE for p, _, _ in packets):
        shown = {p: d for p, d, f in packets if not f & 4 and p >= first}
        if first in shown:
            keys = sorted(p for p, _, f in packets if f & 1 and p in shown)
            whole = len(shown) == len(packets) and bool(packets[0][2] & 1)
            return _made(base, shown, keys, codec, whole)
    # With no presentation timestamps, some decoders invent shorter intervals
    # while draining reordered frames. Only recover a clock from an entirely
    # regular decode stream with one visible decoded frame per packet.
    if tb and len(packets) >= 2 and Fraction(int(tb[1]), int(tb[2])) == base and all(
            p == _NONE and not f & 4 for p, _, f in packets):
        dts = [int(d) for d, *_ in _PACKET.findall(listed)]
        step = dts[1] - dts[0]
        if dts[0] != _NONE and step > 0 and all(b - a == step for a, b in zip(dts, dts[1:])):
            return _decoded(path, codec, cancel, cadence=(base, step, len(dts)))
    return _decoded(path, codec, cancel)


def _decoded(path, codec="", cancel=None, *, cadence=None) -> Picture | None:
    """The same by decoding all of it, for a file whose packets do not say when they are shown."""
    try:
        _, text = _ffmpeg([*_input(path), "-map", "0:V:0", "-vf", "showinfo=checksum=0", "-f", "null", "-"],
                          cancel=cancel, timeout=3600)
    except _Failed:
        return None
    base, frames = _shown(text)
    if cadence and base == cadence[0] and len(frames) == cadence[2]:
        step = cadence[1]
        return _made(base, {frames[0][0] + i * step: step for i in range(len(frames))}, (), codec, False, step)
    return _made(base, dict(frames), (), codec, False) if base and frames else None


def _made(base, shown, keys, codec, whole, cadence=0) -> Picture | None:
    pts = tuple(sorted(shown))
    gaps = [b - a for a, b in zip(pts, pts[1:])]
    last = shown[pts[-1]]
    if gaps and last * 2 < min(gaps):  # not stated, or one tick of a clock that means nothing
        last = gaps[-1]
    last = max(1, last or round(Fraction(1, 25) / base))
    if (pts[-1] + last - pts[0]) * base > MAX_S:
        return None
    return Picture(base, pts, tuple(keys), last, codec, whole, cadence)


def reference(store, key, name="", kind="video", *, cancel=None) -> dict:
    """A project's reference record for this artifact, with the picture's duration_s when it can be read."""
    ref = {"artifact": key, "kind": kind, "name": name}
    if kind != "video":
        return ref
    try:
        found = picture(store.recording_path(key), cancel=cancel)
    except (KeyError, OSError, ProjectError):  # no such file, or no ffmpeg: still a reference, of unknown length
        found = None
    return {**ref, "duration_s": found.duration_s} if found else ref


def _of(store, project, cancel=None) -> tuple[str, Path, Picture]:
    ref = project.reference or {}
    key = ref.get("artifact")
    if not key or (ref.get("kind") or "video") != "video":
        raise ProjectError("This project has no video.")
    try:
        path = store.recording_path(key)
        found = picture(path, cancel=cancel)
    except (KeyError, OSError):
        raise ProjectError("The video of this project is missing.") from None
    if found is None:
        raise ProjectError("The picture of this video cannot be read.")
    return key, path, found


# ---------------- looking
def look(store, project, times_s, *, cancel=None) -> list[dict]:
    """The frames on screen at these times (at most 24, in seconds from the first frame), upright, in order of time:
    [{"id", "at_s", "jpeg"}]. at_s is when the frame is really first shown, so it can be earlier than the time asked for.
    Two times that fall on one frame return it once. The id names that frame of that file, in every session."""
    cancel = cancel or cancellation.current()  # the frames are read in threads, which do not inherit it
    if isinstance(times_s, (str, bytes)):
        raise ProjectError("Ask for frames by their times in seconds.")
    try:
        times = [float(t) for t in times_s if not isinstance(t, bool)]
        plain = len(times) == len(times_s)
    except (TypeError, ValueError, OverflowError):
        plain = False
    if not plain or not np.isfinite(times).all():
        raise ProjectError("Ask for frames by their times in seconds.")
    if not 1 <= len(times) <= MOST_FRAMES:
        raise ProjectError(f"Ask for between 1 and {MOST_FRAMES} frames at a time.")
    key, path, found = _of(store, project, cancel)
    if min(times) < 0 or max(times) > found.duration_s + SNAP_S:
        raise ProjectError(f"This video runs from 0 to {found.duration_s:g} seconds.")
    try:
        got = _frames(path, found, sorted({found.frame(t) for t in times}), cancel)
        if got is None:  # packets that are never shown, or a wrong index: ask the decoder what there is
            found = _decoded(path, found.codec, cancel)
            got = found and _frames(path, found, sorted({found.frame(t) for t in times}), cancel)
    except _Failed:
        got = None
    if not got:
        raise ProjectError("The picture of this video cannot be read.")
    return [{"id": f"{key[:16]}-{pts - found.pts[0]}", "at_s": found.at(pts), "jpeg": base64.b64encode(data).decode("ascii")}
            for pts, data in sorted(got.items())]


def _frames(path, found, wanted, cancel) -> dict[int, bytes] | None:
    """{pts: JPEG} of these frames, each decoded from the key frame before it. None when one is not there."""
    groups = {}
    for pts in wanted:
        i = bisect_right(found.keys, pts) - 1
        groups.setdefault(found.keys[i] if i > 0 else None, []).append(pts)
    with ThreadPoolExecutor(4) as pool:
        got = {}
        for part in pool.map(lambda g: _grab(path, found, g[1], g[0], cancel), groups.items()):
            got.update(part)
    missing = [pts for pts in wanted if pts not in got]
    if missing and any(start is not None for start in groups):  # an inexact seek: read from the start
        got.update(_grab(path, found, missing, None, cancel))
    return got if all(pts in got for pts in wanted) else None


def _grab(path, found, wanted, start, cancel) -> dict[int, bytes]:
    # Square pixels within MOST_SIDE. ffmpeg has already turned the frame upright.
    fit = f"min(1,{MOST_SIDE}/max(iw*sar,ih))"
    seek = [] if start is None else ["-seek_timestamp", "1", "-noaccurate_seek", "-ss", f"{float(start * found.base):.6f}"]
    chain = ",".join([
        *([f"setpts=STARTPTS+N*{found.cadence}"] if found.cadence else []),
        "select='" + "+".join(f"eq(pts,{pts})" for pts in wanted) + "'", "showinfo=checksum=0",
        f"scale=w='max(2,trunc(iw*sar*{fit}/2)*2)':h='max(2,trunc(ih*{fit}/2)*2)':out_range=pc", "setsar=1",
        "format=yuvj420p",
        "setpts=N/(25*TB)"])
    with tempfile.TemporaryDirectory() as folder:
        for sync in EVERY_FRAME:
            try:
                _, text = _ffmpeg([*_input(path, *seek), "-map", "0:V:0", "-vf", chain, "-enc_time_base", "1:25", *sync, "-frames:v", len(wanted),
                                   "-c:v", "mjpeg", "-q:v", "4", "-map_metadata", "-1", "-f", "image2", Path(folder) / "%03d.jpg"],
                                  cancel=cancel)
                break
            except _Failed as ex:
                if not _NO_OPTION.search(str(ex)):
                    return {}
        else:
            return {}
        seen = [pts for pts, _ in _shown(text)[1]][:len(wanted)]
        files = sorted(Path(folder).glob("*.jpg"))
        # An image is only as good as the time it is given: no guess when they do not pair up.
        return {pts: _small(f, cancel) for pts, f in zip(seen, files)} if len(seen) == len(files) else {}


def _small(path, cancel) -> bytes:
    """The JPEG in at most MOST_BYTES: noise and grain compress badly."""
    for n in range(6):
        if path.stat().st_size <= MOST_BYTES:
            break
        smaller = path.with_suffix(f".{n}.jpeg")
        _ffmpeg(["-loglevel", "error", "-i", path, "-vf", "scale=trunc(iw*0.35)*2:trunc(ih*0.35)*2", "-q:v", "6", "-f", "image2",
                 "-update", "1", smaller], cancel=cancel, timeout=60)
        path = smaller
    return path.read_bytes()


# ---------------- exporting
def export_video(store, project, output_path, *, mark: dict | bool | None = None, bitrate="192k", cancel=None) -> dict:
    """Write the project's picture with its mix as an mp4 that lasts as long as the picture: the mix is cut there, or
    silent to there. The picture is copied as it is where an mp4 can hold it, else encoded as H.264. The file's own
    sound is heard only as far as the project plays it. mark: as mixdown.export. The file appears once it is whole.
    Returns {"path", "duration_s", "sample_rate", "channels", "video": "copied" or "encoded", "peak_before_limit"}."""
    from kakapo import marking

    mark = marking.fields() if mark is None or mark is True else mark or {}
    output_path = Path(output_path)
    if output_path.suffix.lower() != ".mp4":
        raise ProjectError("A video exports as mp4.")
    _, source, found = _of(store, project, cancel)
    cancel = cancel or cancellation.current()
    rate = project.sample_rate if project.sample_rate in AAC_RATES else 48000
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # beside the export: a rename cannot cross disks
    with tempfile.TemporaryDirectory(dir=output_path.parent, prefix=".video-") as folder:
        wav, out = Path(folder) / "mix.wav", Path(folder) / "out.mp4"
        peak = _write_mix(project, store.artifacts, wav, found.duration_s, cancel)
        how = _write(source, found, wav, out, ["-ar", rate, *marking.ffmpeg_args(mark)], bitrate, cancel)
        portable.replace(out, output_path)
    return {"path": str(output_path), "duration_s": found.duration_s, "sample_rate": rate, "channels": project.channels,
            "video": how, "peak_before_limit": peak}


def _write_mix(project, artifacts, wav, seconds, cancel) -> float:
    """The limited mix from 0 to `seconds` as a WAV, a block at a time. Returns the peak before the limiter."""
    from kakapo.reviewer import mix_stream

    frames = round(seconds * project.sample_rate)

    def write(blocks):
        left = frames
        with sf.SoundFile(wav, "w", project.sample_rate, project.channels, "PCM_24", format="RF64") as out:  # may pass 4 GB
            for block in blocks:
                if cancel is not None and cancel.is_set():
                    raise cancellation.Stopped()
                out.write(block[:left])
                left -= min(left, len(block))
            while left:
                n = min(left, 1 << 20)
                out.write(np.zeros((n, project.channels), np.float32))
                left -= n

    try:
        peak = mix_stream.Peak()
        write(mix_stream.Timeline(project, artifacts, pad_to_s=seconds).limited_blocks(stop=frames, meter=peak))
        return peak.amplitude
    except ProjectError:
        # It is stricter than the project's own mixer, about surround takes for one, which a short project can still use.
        if mixdown.mix_seconds(project, artifacts) > MOST_HELD_S:
            raise
    mix = mixdown.mix(project, artifacts)
    write([mix.audio])
    return mix.peak_before_limit


def _write(source, found, wav, out, tags, bitrate, cancel) -> str:
    def attempt(picture_args):
        out.unlink(missing_ok=True)
        # The picture's first frame moves to zero, where the mix starts.
        _ffmpeg(["-loglevel", "error", "-y", *_input(source, "-itsoffset", f"{float(-found.start):.6f}"), "-i", wav,
                 "-map", "0:V:0", "-map", "1:a:0", "-map_metadata", "-1", *picture_args,
                 "-c:a", "aac", "-b:a", bitrate, *tags, "-movflags", "+faststart", "-f", "mp4", out],
                cancel=cancel, timeout=6 * 3600)
        made = picture(out, cancel=cancel)
        # Half a frame, or a rounding of the container's clock.
        if made is None or abs(made.duration_s - found.duration_s) > max(0.02, float(found.last * found.base) / 2):
            raise _Failed("the picture's length changed")

    if found.whole and found.codec in COPIED:
        try:
            attempt(["-c:v", "copy", *(["-tag:v", "hvc1"] if found.codec == "hevc" else [])])
            return "copied"
        except _Failed:
            pass
    available, _ = _ffmpeg(["-loglevel", "error", "-encoders"], cancel=cancel, timeout=60)
    encoder = next((e for e in ENCODERS if re.search(rf"\s{e}\s", available)), "mpeg4")
    quality = {"libx264": ["-crf", "18", "-preset", "veryfast"], "mpeg4": ["-q:v", "3"]}.get(encoder, ["-b:v", "12M"])
    filters = "scale=ceil(iw/2)*2:ceil(ih/2)*2"
    if found.cadence:
        filters += f",setpts=N*{found.cadence},fps={1 / (found.base * found.cadence)}"
    for times in OWN_TIMES:
        try:
            # The shift is exact and frames hidden by the source stay out. Encoders want even sides.
            # Preserve variable frame durations when older muxers infer them from DTS.
            attempt(["-vf", filters, *times, "-c:v", encoder, "-bf", "0", *quality, "-pix_fmt", "yuv420p"])
            return "encoded"
        except _Failed as ex:
            if not _NO_OPTION.search(str(ex)):
                break
    raise ProjectError("ffmpeg could not write this video.") from None


__all__ = ["MOST_FRAMES", "Picture", "export_video", "look", "picture", "reference"]
