"""Measure a generated take and align its audible landmarks to a picture clock.

A clip's start and its audible event are separate times. Work on trimmed raw
takes so users can still reveal the pre-roll and edit a fade on the timeline.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from kakapo.project import mixdown
from kakapo.project.model import ProjectError

MAX_CLIPS = 512  # work per draft, independent of the video duration and model
HOP_S = .005
DYNAMIC_RANGE_DB = 14


@dataclass(frozen=True)
class Take:
    key: str
    seconds: float
    attack: float
    peak: float
    rms_db: float
    peak_db: float
    contrast_db: float


def measure(key, path, requested, *, quiet=False):
    """First substantial onset, loudest short interval and strongest 80 ms RMS.

    A quiet lead-in and a louder second hit are both common in generated
    effects. Use short-window energy relative to the take's own floor. Keep
    low-contrast sounds available for beds, with uncertain attacks flagged.
    """
    wave, rate = mixdown.read_take(path, {"end_s": requested})
    if not len(wave) or not np.isfinite(wave).all():
        return None
    magnitude = float(np.max(np.abs(wave)))
    # Only an explicit peak target can lift a very quiet cut into the audible range.
    if magnitude < (1e-8 if quiet else .0001):
        return None
    hop = max(1, round(rate * HOP_S))
    power = np.mean(np.square(wave), axis=1, dtype=np.float64)
    energy = np.pad(power, (0, -len(power) % hop)).reshape(-1, hop).mean(axis=1)
    floor = float(np.percentile(energy, 10))
    strongest = int(energy.argmax())
    crest = float(energy[strongest])
    # Prefer the first distinct attack over the absolute maximum. A
    # uniformly loud take has no dependable attack beyond the file start.
    gate = min(crest, max(crest * .04, floor * 8))
    attack = int(np.argmax(energy >= gate)) if floor < crest / 8 else 0
    window = min(len(energy), max(1, round(.08 * rate / hop)))
    mean = float(np.convolve(energy, np.ones(window) / window, mode="valid").max())
    return Take(key, len(wave) / rate, attack * hop / rate, strongest * hop / rate,
                10 * math.log10(mean), 20 * math.log10(magnitude), 10 * math.log10(crest / max(1e-15, floor)))


@dataclass(frozen=True)
class Part:
    take: Take
    at: float
    offset: float
    duration: float
    attack: float
    release: float

    @property
    def trim(self):
        return dict(start_s=self.offset, end_s=self.offset + self.duration,
                    fade_in_s=self.attack, fade_out_s=self.release)


def align(cue, takes, interval):
    """Discrete attacks, pass-by peaks and continuous intervals have different anchors."""
    at = cue["at_s"]
    if "end_s" not in cue or "peak_s" in cue:
        point = cue.get("peak_s", at)
        start, end = (at, cue["end_s"]) if "end_s" in cue else interval
        take = takes[0]
        sync = take.peak if "peak_s" in cue else take.attack
        # An explicit source edit is a frame-accurate start, not an onset search.
        if "source_in_s" in cue and "peak_s" not in cue:
            sync = 0.
        # Preserve the approach to a pass-by. For a hit retain just the
        # lead-in, so an earlier, unrelated event cannot leak into the mix.
        lead = sync if "peak_s" in cue else min(.08, sync)
        first = max(start, point - lead)
        offset = max(0., sync - (point - first))
        length = min(end - first, take.seconds - offset, cue.get("duration_s", math.inf))
        if length <= 0:
            raise ProjectError("The sync point lies outside the playable interval.")
        release = min(.09, max(0., first + length - point) / 2)
        # A mid-wave cut can start on a nonzero sample. The editable mix can still override this ramp.
        attack = min(.003, length) if cue.get("source_in_s") else min(.006, (point - first) / 2)
        yield Part(take, first, offset, length, attack, release)
        return

    # Multiple overlapping clips cover a span even when a provider's
    # maximum duration is much shorter. Vary takes without time-stretching.
    end = cue["end_s"]
    previous = 0.
    for i in range(MAX_CLIPS):
        take = takes[i % len(takes)]
        length = min(take.seconds, end - at)
        done = end - at <= length + 1e-4
        overlap = min(.25, length / 4, takes[(i + 1) % len(takes)].seconds / 4)
        attack = previous if i else min(.08, length / 4)
        release = min(.18, length / 4) if done else overlap
        yield Part(take, at, 0., length, attack, release)
        if done:
            return
        previous = overlap
        at += length - overlap
    raise ProjectError("The generated takes are too short to cover that interval. Choose a shorter range.")


def level(part, importance, overlap, source_db):
    """Conservative local gain, based on the take and the audible source, never changing existing tracks."""
    # Compensate for coincident sounds without making distant sounds as loud as foreground details.
    target = -32. + importance * DYNAMIC_RANGE_DB - 10 * math.log10(max(1, overlap))
    if source_db > -55:
        target = min(target, max(-43., source_db - 12. + importance * 6))
    gain = min(target - part.take.rms_db, -7. - part.take.peak_db)
    return round(float(np.clip(gain, -60., 24.)), 2)
