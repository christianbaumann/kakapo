"""A short excerpt of generated effects for an agent's review, as audio and as plain measurements.

The caller decides which clips may be heard. Everything returned is computed from a private project holding only those
clips, so no other track can reach the listener through the mix, the limiter's gain or a statistic. Levels are those
of the ordinary export mixer and are never normalized.
"""
from __future__ import annotations

import base64
import io
import math
import re
from dataclasses import replace

import numpy as np
import soundfile as sf

from kakapo.project import mixdown
from kakapo.project.artifacts import sha256_file
from kakapo.project.model import Clip, Project, ProjectError, Track, stereo_position
from kakapo.reviewer import mix_stream

from .conversation.video_sync import MAX_CLIPS

MAX_S = 12.
RATE = 24000
FLOOR_DB = -100.  # reported as null: digital silence for any practical purpose
QUIET_DB = -60.
GAP_S = .3
HOP_S = .02
CONTEXT_S = .05  # heard by the resampler only, so an excerpt does not start or end with its ringing
MAX_ROWS = 48  # clips listed, loudest first
MAX_EVENTS = 24  # gaps or onsets listed
MAX_HINTS = 16
MAX_ANCESTORS = 32
CLIP_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")

HINTS = dict(
    silent="No audible effect in this range.",
    quiet_gap="Nothing is audible here. Check whether the picture needs sound or room tone.",
    low_level="The whole range is very quiet.",
    limited="The combined effects exceed the export ceiling and the limiter turns them down here. Lower the loudest clips.",
    source_clipping="The recording of this clip has flattened peaks and may sound distorted. Listen, or try another take.",
    buried="Other effects cover this clip even at its loudest moment. Raise it, thin out the layers or remove it.",
    hard_edge="This clip starts or stops abruptly at a high level. Listen for a click or add a short fade.",
    mono_loss="Left and right cancel in mono. The attached mono audio understates the stereo mix.",
    one_sided="Nearly all of the sound is on one side.",
    muted="This clip or its track is muted and is not in the excerpt.",
)


def excerpt(project, artifacts, clip_ids, start_s, end_s):
    """{"audio": base64 WAV (PCM16, mono, 24 kHz), "metrics": {...}} of only these clips between two picture times.

    Mutes are kept. Solo is ignored, since it can belong to a track that must not be disclosed. A clip that is missing,
    unfinished, changed on disk or not a generated effect refuses the whole request rather than leaving it out.
    """
    try:
        # A corrupt gain or position becomes a non-finite sample, which the mixer refuses. No need to warn as well.
        with np.errstate(all="ignore"):
            return _excerpt(project, artifacts, clip_ids, start_s, end_s)
    except ProjectError:
        raise
    except (OSError, KeyError, ValueError, TypeError, AttributeError, RuntimeError, ArithmeticError):
        # These can carry a file name or project data.
        raise ProjectError("The selected effects could not be prepared for listening.") from None


def _excerpt(project, artifacts, clip_ids, start_s, end_s):
    seconds, start_s, end_s = _bounds(project, start_s, end_s)
    private, muted = _isolate(project, artifacts, clip_ids)
    timeline = mix_stream.Timeline(private, artifacts, pad_to_s=seconds)
    rate = timeline.rate
    first, last = round(start_s * rate), round(end_s * rate)
    if last <= first:
        raise ProjectError("Choose a longer range to listen to.")
    pad = round(CONTEXT_S * rate)
    left = max(0, first - pad)
    raw = _Raw()
    limited = np.concatenate(list(timeline.limited_blocks(start=left, stop=min(timeline.frames, last + pad), meter=raw)))
    window = slice(first - left, last - left)
    mono = _mono(limited, rate, (first - left) / rate, round((last - first) * RATE / rate))
    metrics = _measure(timeline, private, raw.data()[window], limited[window], first, muted)
    if not timeline.current():
        raise ProjectError("The selected effects changed. Request a new draft.")
    out = io.BytesIO()
    sf.write(out, mono, RATE, format="WAV", subtype="PCM_16")
    return dict(audio=base64.b64encode(out.getvalue()).decode("ascii"),
                metrics=dict(start_s=round(start_s, 3), end_s=round(end_s, 3), **metrics))


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _bounds(project, start_s, end_s):
    seconds = (project.reference or {}).get("duration_s")
    if not _number(seconds) or seconds <= 0:
        raise ProjectError("Import a video with a readable duration first.")
    if not _number(start_s) or not _number(end_s) or not 0 <= start_s < end_s <= seconds:
        raise ProjectError("Select an interval within the video.")
    if end_s - start_s > MAX_S + 1e-9:  # 12.3 - 0.3 is not exactly 12
        raise ProjectError(f"Listen to at most {MAX_S:g} seconds at a time.")
    return float(seconds), float(start_s), float(end_s)


# ---------------- isolation
def _isolate(project, artifacts, clip_ids):
    """(a new project with nothing but the audible chosen clips at their resolved times, the muted ones' IDs)."""
    if not isinstance(clip_ids, (list, tuple, set, frozenset)) or not all(
            isinstance(cid, str) and CLIP_ID.fullmatch(cid) for cid in clip_ids):
        raise ProjectError("Choose the effects to listen to.")
    chosen = set(clip_ids)
    if not chosen or len(chosen) != len(clip_ids) or len(chosen) > MAX_CLIPS:
        raise ProjectError(f"Choose between 1 and {MAX_CLIPS} different effects to listen to.")
    # A cue may follow a clip on another track, so its position needs the whole timeline. Only the position is used.
    times = mix_stream.placements(project, artifacts)
    if project.channels not in (1, 2) or not 8000 <= project.sample_rate <= 192000:
        raise ProjectError("Choose a mono or stereo project between 8 and 192 kHz.")
    private = Project("listen", "", sample_rate=project.sample_rate, channels=project.channels)
    muted, checked = [], {}
    for track in project.tracks:
        lane = Track(track.id, "", "effects", gain_db=track.gain_db)
        for cid in track.clips:
            if cid not in chosen:
                continue
            chosen.remove(cid)
            clip = project.clips.get(cid)
            if track.kind != "effects" or clip is None or clip.track != track.id or clip.kind != "effect":
                raise ProjectError("Only generated effects can be shared for listening.")
            if clip.status != "ok" or not clip.take:
                raise ProjectError("Finish the selected effects before listening.")
            if clip.take not in checked:
                checked[clip.take] = _generated(artifacts, clip.take)
            # Listed twice, a clip would play twice.
            if track.clips.count(cid) != 1 or not all(math.isfinite(v) for v in times[cid]) or times[cid][1] <= 0:
                raise ProjectError("The selected effects could not be prepared for listening.")
            if not math.isfinite(10 ** ((clip.gain_db + track.gain_db) / 20)):
                raise ProjectError("The selected effects have invalid levels.")
            if clip.mute or track.mute:
                muted.append(cid)
                continue
            private.clips[cid] = Clip(cid, track.id, "effect", placement=dict(start_s=times[cid][0]), trim=dict(clip.trim),
                                      gain_db=clip.gain_db, pan=stereo_position(clip.pan), takes=[clip.take])
            lane.clips.append(cid)
        if lane.clips:
            private.tracks.append(lane)
    if chosen:
        raise ProjectError("A selected effect is no longer on the timeline.")
    return private, muted


def _generated(artifacts, key):
    """Refuse a recording, or anything still traceable to one, also when a user put it on an effects track."""
    if sha256_file(artifacts.path(key)) != key:
        raise ProjectError("The selected effects changed. Request a new draft.")
    queue, seen = [key], set()
    while queue:
        item = queue.pop()
        if item in seen:
            continue
        seen.add(item)
        try:
            record = artifacts.record(item)
        except KeyError:
            if item == key:
                raise
            continue  # the store collects a processed take's source, which no project lists
        if record.get("origin") != "made" or len(seen) > MAX_ANCESTORS:
            raise ProjectError("Only generated effects can be shared for listening.")
        queue.extend(record.get("inputs") or [])
    return True


# ---------------- audio
class _Raw:
    """The mix as it enters the limiter, collected through the timeline's meter."""

    def __init__(self):
        self.blocks = []

    def observe(self, samples, start=0):
        self.blocks.append(samples.copy())

    def data(self):
        return np.concatenate(self.blocks)


def _mono(audio, rate, offset_s, frames):
    x = mixdown.resample(mixdown.to_channels(audio, 1), rate, RATE)
    at = round(offset_s * RATE)
    x = x[at:at + frames]
    x = np.pad(x, ((0, frames - len(x)), (0, 0)))  # rounding, or a range that ends with the timeline
    return np.clip(x, -1., 1.)


# ---------------- measurements
def _db(value, scale=20):
    """Decibels of an amplitude (or a power with scale=10), null for silence. JSON has no infinity."""
    db = scale * math.log10(value) if value > 0 else -math.inf
    return round(db, 1) if db > FLOOR_DB else None


def _peak(x):
    return float(np.max(np.abs(x), initial=0.))


def _power(x):
    return float(np.mean(np.square(x, dtype=np.float64))) if x.size else 0.


def _frames(x, hop):
    """(power, peak) of each hop across channels, with a shorter last one."""
    edges = np.arange(0, len(x), hop)
    count = np.diff(np.append(edges, len(x))) * x.shape[1]
    power = np.add.reduceat(np.square(x, dtype=np.float64).sum(axis=1), edges) / count
    return power, np.maximum.reduceat(np.abs(x).max(axis=1), edges)


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.concatenate(([False], mask, [False])).astype(np.int8)))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _measure(timeline, project, raw, heard, first, muted):
    rate, seconds = timeline.rate, len(heard) / timeline.rate
    clock = lambda frame: round((first + frame) / rate, 3)
    peak, power = _peak(heard), _power(heard)
    silent = peak < 10 ** (QUIET_DB / 20)
    hop = max(1, round(HOP_S * rate))
    fine_power, fine_peak = _frames(heard, hop)
    quiet = [(a * hop, min(b * hop, len(heard))) for a, b in _runs(fine_peak < 10 ** (QUIET_DB / 20))]
    gaps = [] if silent else [(a, b) for a, b in quiet if b - a >= GAP_S * rate]
    limited = _runs(np.max(np.abs(raw), axis=1) > mixdown.CEILING)
    step = .25 if seconds > 3 else .1
    power_rows, peak_rows = _frames(heard, max(1, round(step * rate)))
    rows, notes = _clips(timeline, project, raw, first)

    hints = []
    if silent:
        hints.append(_hint("silent"))
    elif power < 10 ** (-50 / 10) and peak < 10 ** (-35 / 20):
        hints.append(_hint("low_level"))
    if limited:
        hints.append(_hint("limited", at_s=clock(limited[0][0]), end_s=clock(limited[-1][1])))
    hints += [_hint(code, **facts) for code, facts in notes]
    balance = mono_loss = None
    if heard.shape[1] == 2 and not silent:
        sides = [_power(heard[:, ch]) for ch in (0, 1)]
        # Limited to what a listener could tell apart from fully left or right.
        balance = round(float(np.clip(10 * math.log10(max(sides[1], 1e-15) / max(sides[0], 1e-15)), -60, 60)), 1)
        mono_loss = round(min(60., 10 * math.log10(power / max(_power(heard.mean(axis=1)), 1e-15))), 1)
        # Uncorrelated channels lose 3 dB, and a hard pan 3 dB. Beyond that they cancel.
        if mono_loss > 6:
            hints.append(_hint("mono_loss"))
        if abs(balance) > 20:
            hints.append(_hint("one_sided"))
    hints += [_hint("quiet_gap", at_s=clock(a), end_s=clock(b)) for a, b in sorted(gaps, key=lambda g: g[0] - g[1])]
    hints += [_hint("muted", clip=cid) for cid in muted]

    return dict(
        silent=silent, peak_db=_db(peak), peak_at_s=None if silent else clock(int(np.abs(heard).max(axis=1).argmax())),
        rms_db=_db(power, 10), peak_before_limit_db=_db(_peak(raw)),
        limited_s=round(sum(b - a for a, b in limited) / rate, 4),
        balance_db=balance, mono_loss_db=mono_loss, bands_db=_bands(heard, rate),
        quiet_s=round(sum(b - a for a, b in quiet) / rate, 3),
        gaps=[[clock(a), clock(b)] for a, b in gaps[:MAX_EVENTS]],
        onsets=_onsets(fine_power, fine_peak, hop, clock),
        levels=dict(step_s=step, rms_db=[_db(v, 10) for v in power_rows.tolist()], peak_db=[_db(v) for v in peak_rows.tolist()]),
        clips=sorted(rows[:MAX_ROWS], key=lambda row: (row["at_s"], row["id"])), clips_playing=len(rows),
        hints=hints[:MAX_HINTS], notes={hint["code"]: HINTS[hint["code"]] for hint in hints[:MAX_HINTS]}, hints_omitted=max(0, len(hints) - MAX_HINTS))


def _hint(code, **facts):
    return dict(code=code, **facts)


def _onsets(power, peak, hop, clock):
    """Where the sound rises at least 9 dB over the preceding 100 ms, the strongest rises first when there are many."""
    level = 10 * np.log10(np.maximum(power, 1e-7))
    found = []
    for i in range(len(level)):
        # What sounds at the first instant may have started before the excerpt.
        before = level[max(0, i - 5):i]
        if not len(before) or peak[i] < .003:
            continue
        rise = float(level[i] - before.mean())
        if rise < 9:
            continue
        if found and i - found[-1][2] <= 5:  # the same attack, still rising
            found[-1] = (max(rise, found[-1][0]), found[-1][1], i, max(float(peak[i]), found[-1][3]))
        else:
            found.append((rise, i, i, float(peak[i])))
    strongest = sorted(found, reverse=True)[:MAX_EVENTS]
    return [dict(at_s=clock(i * hop), rise_db=round(rise, 1), peak_db=_db(top))
            for rise, i, _, top in sorted(strongest, key=lambda row: row[1])]


def _bands(x, rate):
    """RMS below 250 Hz, up to 4 kHz and above: rumble, body and air. Averaged over short windows."""
    size = min(len(x), max(16, round(.05 * rate)))
    window = np.hanning(size + 2)[1:-1, None]
    freq = np.fft.rfftfreq(size, 1 / rate)
    total = np.zeros(len(freq))
    starts = range(0, len(x) - size + 1, max(1, size // 2))
    for at in starts:
        total += np.square(np.abs(np.fft.rfft(x[at:at + size] * window, axis=0))).mean(axis=1)
    one_sided = np.full(len(freq), 2.)
    one_sided[0] = 1.
    if size % 2 == 0:
        one_sided[-1] = 1.
    density = total * one_sided / (len(starts) * size * float(np.square(window).sum()))
    split = np.searchsorted(freq, (250, 4000))
    return {name: _db(float(part.sum()), 10) for name, part in zip(("low", "mid", "high"), np.split(density, split))}


def _clips(timeline, project, raw, first):
    """Each clip's own part of the mix before the limiter, loudest first, and what to check about it."""
    rate, last = timeline.rate, first + len(raw)
    order = [clip for track in mixdown.playing_tracks(project) for clip in mixdown.unmuted_clips(project, track)]
    if len(order) != len(timeline.sources):  # a clip shorter than a sample is left out there, and shifts the order
        raise ProjectError("The selected effects could not be prepared for listening.")
    rows, notes = [], []
    for source in timeline.sources:
        a, b = max(first, source.at), min(last, source.end)
        if b <= a:
            continue
        clip = order[source.order]
        part = np.zeros((b - a, timeline.channels), np.float32)
        copy = replace(source)
        copy.begin(a, b)
        copy.add(part, a)
        top, mean = _peak(part), _power(part)
        # Compare at the clip's own loudest moment: its quiet tail is expected to be covered.
        hop = max(1, round(.1 * rate))
        own = _frames(part, hop)[0]
        loud = int(own.argmax())
        others = (raw[a - first:b - first] - part)[loud * hop:(loud + 1) * hop]
        # Subtraction leaves rounding noise, far below anything audible.
        margin = 10 * math.log10(max(float(own[loud]), 1e-15) / max(_power(others), 1e-10))
        alone = _power(others) <= 1e-10
        rows.append((top, dict(id=clip.id, at_s=round(source.at / rate, 3), end_s=round(source.end / rate, 3), peak_db=_db(top),
                               rms_db=_db(mean, 10), over_others_db=None if alone or not top else round(margin, 1))))
        at = round((a + loud * hop) / rate, 3)
        if not alone and top and margin < -15:
            notes.append(("buried", dict(clip=clip.id, at_s=at)))
        for edge, inside, ends in ((source.at, part[:1], a), (source.end, part[-1:], b)):
            # Only an edge within the excerpt. A sample this loud next to silence is a step, not a waveform.
            if edge == ends and _peak(inside) > .02 and _peak(inside) > .1 * top:
                notes.append(("hard_edge", dict(clip=clip.id, at_s=round(edge / rate, 3))))
        if _flattened(source.path, clip.trim, (a - source.at) / rate, (b - source.at) / rate):
            notes.append(("source_clipping", dict(clip=clip.id, at_s=round(a / rate, 3), end_s=round(b / rate, 3))))
    rows.sort(key=lambda row: -row[0])
    rank = {"source_clipping": 0, "hard_edge": 1, "buried": 2}
    return [row for _, row in rows], sorted(notes, key=lambda note: rank[note[0]])


def _flattened(path, trim, start_s, end_s):
    """Repeated flat tops at the loudest level of the played recording, whatever that level was later scaled to."""
    begin = float(trim.get("start_s") or 0.)
    x, _ = mixdown.read_take(path, dict(start_s=begin + start_s, end_s=begin + end_s))
    top = _peak(x)
    if top < .05:
        return False
    flat = 0
    for channel in x.T:
        same = (channel[1:] == channel[:-1]) & (np.abs(channel[1:]) >= .999 * top)
        flat += sum(b - a >= 4 for a, b in _runs(same))  # five equal samples in a row
    return flat >= 3
