"""Trusted interpretation of speech measurements, separate from plugin selection and raw scores.

Like the fitted signal checks, only the host can supply calibration. Neither a
project nor a model's response can attenuate a warning or authorize a retry.
"""

from __future__ import annotations

import json
import math
import os
import warnings
from dataclasses import dataclass
from pathlib import Path

from kakapo.language import tag


@dataclass(frozen=True)
class Speaker:
    dim: int
    weak: float
    separation: float
    neutral: float
    expressive: float


@dataclass(frozen=True)
class Emotion:
    labels: tuple[str, ...]
    aliases: dict[str, str]
    strong: float
    weak: float
    contrast: float
    rise: float
    neutral: str | None = None

    def target(self, name):
        return self.aliases.get(name, name)

    def accepts(self, scores):
        return (isinstance(scores, dict) and scores.keys() == set(self.labels)
                and all(type(x) in (int, float) and 0 <= x <= 1 for x in scores.values()))


@dataclass(frozen=True)
class Recognition:
    error: float
    units_per_second: dict[str, float]


SCHEMA = "kakapo.speech-profiles/1"


def _number(value, maximum=1):
    return type(value) in (int, float) and 0 < value <= maximum and math.isfinite(value)


def _key(name):
    return isinstance(name, str) and 0 < len(name.strip()) <= 256


def parse(data):
    """Validate a whole override before using any part of it."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.keys() - {"schema", "speakers", "emotions", "recognizers"}:
        raise ValueError("Invalid speech profile schema.")
    parsed = {}
    for kind, cls in (("speakers", Speaker), ("emotions", Emotion), ("recognizers", Recognition)):
        rows = data.get(kind, {})
        if not isinstance(rows, dict):
            raise ValueError("Expected named profiles.")
        profiles = parsed[kind] = {}
        for name, fields in rows.items():
            if not _key(name) or not isinstance(fields, dict):
                raise ValueError("Invalid profile.")
            try:
                p = cls(**fields)
            except TypeError as exc:
                raise ValueError("Unexpected profile fields.") from exc
            if isinstance(p, Speaker):
                valid = (type(p.dim) is int and p.dim > 0 and all(_number(v) for v in (p.weak, p.separation, p.neutral, p.expressive))
                         and p.weak <= min(p.neutral, p.expressive))
            elif isinstance(p, Emotion):
                valid = (isinstance(p.labels, list) and all(map(_key, p.labels)) and len(set(p.labels)) == len(p.labels) >= 2
                         and (p.neutral is None or p.neutral in p.labels)
                         and isinstance(p.aliases, dict) and all(_key(k) and k not in p.labels and v in p.labels for k, v in p.aliases.items())
                         and all(_number(v) for v in (p.strong, p.weak, p.contrast, p.rise)) and p.weak < p.strong)
                if valid:
                    p = Emotion(tuple(p.labels), p.aliases, p.strong, p.weak, p.contrast, p.rise, p.neutral)
            else:
                valid = (_number(p.error) and p.error < 1 and isinstance(p.units_per_second, dict)
                         and all(tag(k) == k and _number(v, 1000) for k, v in p.units_per_second.items()))
            if not valid:
                raise ValueError(f"Invalid profile in {kind}.")
            profiles[name] = p
    return parsed


def _load(filename):
    if filename:
        try:
            path = Path(filename)
            if path.is_absolute() and path.is_file():
                with path.open("rb") as f:
                    raw = f.read(65537)
                if len(raw) <= 65536:
                    return parse(json.loads(raw))
        except (OSError, ValueError, RecursionError):
            pass
        warnings.warn("Invalid speech profiles. Using bundled calibration.", RuntimeWarning, stacklevel=2)
    return parse({"schema": SCHEMA})


# Only the legacy direct measurements use default speaker and emotion
# profiles. Worker-backed checks always require a matching calibration.
_data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
_defaults = _data.pop("defaults")
_builtin = parse(_data)
_custom = _load(os.environ.get("KAKAPO_SPEECH_PROFILES"))
SPEAKERS = {**_builtin["speakers"], **_custom["speakers"]}
EMOTIONS = {**_builtin["emotions"], **_custom["emotions"]}
RECOGNIZERS = {**_builtin["recognizers"], **_custom["recognizers"]}
DEFAULT_SPEAKER = SPEAKERS[_defaults["speaker"]]
DEFAULT_EMOTION = EMOTIONS[_defaults["emotion"]]
STANDARD = RECOGNIZERS["*"]


def speaker(plugin):
    op = plugin.op("embed_speaker/1") if callable(getattr(plugin, "op", None)) else None
    profile = SPEAKERS.get(getattr(op, "space", None))
    return profile if profile and profile.dim == getattr(op, "dim", None) else None


def emotion(plugin):
    profile = EMOTIONS.get(plugin.id)
    op = plugin.op("emotion/1") if callable(getattr(plugin, "op", None)) else None
    labels = getattr(op, "labels", ())
    return profile if profile and len(profile.labels) == len(labels) and set(profile.labels) == set(labels) else None


def recognition(model):
    return RECOGNIZERS.get(model, STANDARD) if isinstance(model, str) else STANDARD


def match(a, b):
    if not a or not b or len(a) != len(b):
        return None
    if not all(type(x) in (float, int) for x in (*a, *b)):
        return None
    try:
        left, right = math.hypot(*a), math.hypot(*b)
    except OverflowError:
        return None
    if not left or not right or not (math.isfinite(left) and math.isfinite(right)):
        return None
    return math.fsum((x / left) * (y / right) for x, y in zip(a, b, strict=True))
