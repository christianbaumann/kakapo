"""Bounded take processing. Source audio stays immutable, timeline controls stay live."""
from __future__ import annotations

import io
import math
from dataclasses import asdict, dataclass, fields

import numpy as np
import soundfile as sf

from . import mixdown
from .model import ProjectError

MAX_SOURCE_S = 15.


@dataclass(frozen=True)
class Design:
    source_in_s: float = 0.
    speed: float = 1.
    highpass_hz: float = 0.
    lowpass_hz: float = 0.
    space: float = 0.
    drive: float = 0.

    @classmethod
    def of(cls, settings):
        return cls(**{f.name: settings[f.name] for f in fields(cls) if f.name in settings})

    def __post_init__(self):
        if not (0 <= self.source_in_s < MAX_SOURCE_S and .5 <= self.speed <= 2
                and 0 <= self.highpass_hz <= 96000 and 0 <= self.lowpass_hz <= 96000
                and (not self.lowpass_hz or self.highpass_hz < self.lowpass_hz)
                and 0 <= self.space <= 1 and 0 <= self.drive <= 1):
            raise ProjectError("Check the source trim, playback speed, filter range and effects amounts.")

    def source_seconds(self, duration):
        return self.source_in_s + duration * self.speed

    def render(self, artifacts, key, seconds):
        """Return a new take key, or reuse an unprocessed source. Never edit a source in place."""
        if not self.source_in_s < seconds <= MAX_SOURCE_S:
            raise ProjectError("The source trim is outside this model's available take.")
        path = artifacts.path(key)
        info = sf.info(path)
        if not 8000 <= info.samplerate <= 192000 or info.channels not in (1, 2):
            raise ProjectError("Choose a mono or stereo take between 8 and 192 kHz.")
        if self == Design():
            return key
        wave, rate = mixdown.read_take(path, dict(start_s=self.source_in_s, end_s=seconds))
        if not len(wave) or not np.isfinite(wave).all():
            raise ProjectError("The selected portion of the take is empty or invalid.")
        if self.speed != 1:
            wave = mixdown.resample(wave, round(rate * self.speed), rate)
        if self.highpass_hz or self.lowpass_hz:
            wave = _filter(wave, rate, self.highpass_hz, self.lowpass_hz)
        if self.drive:
            peak = max(.0001, np.max(np.abs(wave), initial=0.))
            strength = self.drive * 5
            wave = np.tanh(wave * (strength / peak)) * (peak / np.tanh(strength))
        if self.space:
            wave = _reflect(wave, rate, self.space)
        if not len(wave) or not np.isfinite(wave).all():
            raise ProjectError("The processed take is empty or invalid.")
        wave /= max(1., float(np.max(np.abs(wave))))
        return _derived(artifacts, key, wave, rate, "sound_design/1", **asdict(self), end_s=seconds)


def _derived(artifacts, key, wave, rate, op, **args):
    # Integer PCM avoids timestamp-bearing floating-point WAV headers. Keep identical
    # slices of different recordings distinct so each retains its own licence chain.
    buffer = io.BytesIO()
    with sf.SoundFile(buffer, "w", samplerate=rate, channels=wave.shape[1], format="WAV", subtype="PCM_24") as file:
        file.comment = f"{op} {key}"
        file.write(wave)
    out = artifacts.put_bytes(buffer.getvalue(), "wav", origin="made", op=op, inputs=[key],
                              licence=artifacts.record(key).get("licence"), args=dict(args, training_allowed=False))
    if artifacts.record(out).get("inputs") != [key]:
        raise ProjectError("The processed recording already has a different source.")
    return out


def _section(artifacts, key, trim):
    path = artifacts.path(key)
    info = sf.info(path)
    if not (0 < trim["end_s"] <= 2 * MAX_SOURCE_S + .001 and 8000 <= info.samplerate <= 192000
            and info.channels in (1, 2)):
        raise ProjectError("Check the length and audio format of this take.")
    return mixdown.read_take(path, trim)


def peak_db(artifacts, key, trim):
    """Peak of just the played portion, after fades and before pan or track level."""
    wave, _ = _section(artifacts, key, trim)
    peak = float(np.max(np.abs(wave), initial=0.))
    if not math.isfinite(peak) or peak < 1e-8:
        raise ProjectError("There is no audible signal in the selected portion.")
    return 20 * math.log10(peak)


def compensate(artifacts, key, end_s, gain_db):
    """Bake only the excess outside the clip fader's range. Retain the pre-roll and the source."""
    wave, rate = _section(artifacts, key, dict(end_s=end_s))
    if not -100 <= gain_db <= 160 or not np.isfinite(wave).all():
        raise ProjectError("Check the requested take level.")
    wave *= 10 ** (gain_db / 20)
    return _derived(artifacts, key, wave, rate, "sound_gain/1", gain_db=gain_db, end_s=end_s)


def original(artifacts, key):
    record = artifacts.record(key)
    if record.get("op") != "sound_gain/1" or len(record["inputs"]) != 1:
        raise ProjectError("The original take is unavailable.")
    return record["inputs"][0]


def _filter(wave, rate, highpass, lowpass):
    """Smooth 12 dB/octave slopes. Half-overlapping sine windows preserve the source clock."""
    if highpass >= rate / 2:
        raise ProjectError("The high-pass frequency exceeds this take's available bandwidth.")
    size = 1 << round(np.log2(rate * .25))
    hop = size // 2
    freq = np.fft.rfftfreq(size, 1 / rate)
    response = np.ones_like(freq)
    if highpass:
        response[0] = 0
        response[1:] /= np.sqrt(1 + (highpass / freq[1:]) ** 4)
    if lowpass:
        response /= np.sqrt(1 + (freq / lowpass) ** 4)
    window = np.sin(np.arange(size) * (np.pi / size))[:, None]
    out = np.zeros_like(wave)
    for start in range(-hop, len(wave), hop):
        lo, hi = max(0, start), min(len(wave), start + size)
        region = slice(lo - start, hi - start)
        block = np.zeros((size, wave.shape[1]))
        block[region] = wave[lo:hi] * window[region]
        spectrum = np.fft.rfft(block, axis=0)
        block = np.fft.irfft(spectrum * response[:, None], axis=0)
        out[lo:hi] += block[region] * window[region]
    return out


def _reflect(wave, rate, amount):
    """Feed-forward stereo reflections, bounded by the input duration with no feedback or latency."""
    stereo = mixdown.to_channels(wave, 2)
    out = stereo.copy()
    for index, delay in enumerate((.013, .023, .037, .059, .083, .113)):
        frames = round(delay * rate)
        channel = index % 2
        out[frames:, channel] += stereo[:-frames, 1 - channel] * (amount * .45 * .78 ** index)
    return out
