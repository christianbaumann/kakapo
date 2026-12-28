"""Fit a continuous environment to its recorded lines, at preview and after a retake."""
from __future__ import annotations

from copy import deepcopy

import soundfile as sf

from .conversation import mix


def fit(store, clip, seconds):
    """Start from the original generated take on every preview, including after timing edits."""
    info = sf.info(store.recording_path(clip.take))
    frames = round(seconds * info.samplerate)
    if frames < 1:
        raise ValueError("Choose a longer passage for the ambience.")
    if frames > info.frames:
        mix.loop_source(store, clip, seconds)
    elif frames < info.frames:
        clip.trim.update(end_s=seconds, fade_out_s=min(.32, seconds / 8))


def refit(store, clip, seconds):
    """Fit an applied background to its retimed lines, from the recordings it already has.

    A recording long enough is trimmed. Only when none is does the source repeat again.
    Changes nothing when a recording cannot be read.
    """
    source = clip.extra["scene_cue"]["fit"]["source"]
    lengths = {}
    for key in clip.takes:
        record = store.artifacts.record(key)
        if key == source or (record.get("op") == "loop" and record.get("inputs") == [source]):
            lengths[key] = sf.info(store.recording_path(key))
    enough = [key for key, info in lengths.items() if info.frames >= round(seconds * info.samplerate)]
    take = source if source in enough else min(enough, key=lambda key: lengths[key].frames, default=source)
    draft = deepcopy(clip)
    draft.chosen = draft.takes.index(take)
    draft.trim = {k: v for k, v in draft.trim.items() if k != "fade_out_s"} | dict(end_s=None)
    fit(store, draft, seconds)
    clip.takes, clip.chosen, clip.trim = draft.takes, draft.chosen, draft.trim
    clip.extra["scene_cue"] = dict(clip.extra["scene_cue"], span_s=seconds, fit=snapshot(clip, source))


def snapshot(clip, source):
    """What Studio last set. A clip that no longer matches was edited by hand."""
    return dict(source=source, take=clip.take, trim=dict(clip.trim))
