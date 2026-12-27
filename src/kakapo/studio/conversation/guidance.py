"""An explicit, reviewed skill is scoped to one assistant request and its own continuations."""
from __future__ import annotations

import json
from dataclasses import dataclass

from . import memory, skills


class Unavailable(ValueError):
    """A skill disappeared, changed, was disabled or lost one of its providers."""


class TooLong(ValueError):
    """The whole guidance and current task cannot fit in the selected model."""


@dataclass(frozen=True)
class Selection:
    studio: object
    id: str
    revision: str

    def read(self):
        # Re-resolve from the reviewed ID, never from model output, history or a cached body.
        try:
            return skills.resolve(self.studio, self.id, self.revision)
        except (ValueError, OSError) as exc:
            raise Unavailable from exc


def attach(director, frame):
    if selected := getattr(director, "selected_skill", None):
        skill = selected.read()
        return dict(frame, selected_skill=dict(skills.observation(skill), revision=selected.revision))
    return frame


def check(speaker, payload, output_tokens):
    """Use the actual adapter request including the tools it will send, after discovery.

    Context size is an estimate, as for history compaction. A server with no declared
    window decides for itself. Never truncate or silently drop part of a skill.
    """
    tokens = memory.provider_window(speaker)
    if tokens is None or output_tokens is None:
        return
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if memory.estimate_tokens(text) + output_tokens > tokens:
        raise TooLong
