"""Protocol facts for the in-memory local listening workers."""

from types import SimpleNamespace

from kakapo.reviewer import speech_profiles


def worker(name):
    labels = speech_profiles.DEFAULT_EMOTION.labels
    op = SimpleNamespace(space="funasr.campplus:mean-1.5s", dim=speech_profiles.DEFAULT_SPEAKER.dim, labels=labels)
    return SimpleNamespace(id=name, op=lambda _: op)


def vector(a, b):
    return [a, b] + [0.] * (speech_profiles.DEFAULT_SPEAKER.dim - 2)
