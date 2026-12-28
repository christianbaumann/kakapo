"""Adapt a reviewed scene direction to the active speech model's declared controls."""
from __future__ import annotations

from kakapo import books, director


def controls(engine):
    """Describe the formats the scene planner can use without selecting new voice references."""
    facts = getattr(getattr(engine, "speech", None), "facts", None)
    fx = (facts() or {}) if callable(facts) and getattr(engine, "direction", 1.) else {}
    if fx.get("words"):
        return {"mode": "words"}
    if fx.get("mood"):
        return {"mode": "mood", "choices": list(director.MOOD_NAMES)}
    # A clip-only director needs a separate, reviewed choice from the voice library.
    return {"mode": "notes"}


def perform(line, req, delivery, control, number):
    """Update the staged take only for a playable change. False means keep a note instead."""
    if control["mode"] == "words":
        if not director.tidy_words(delivery) or director.copies_dialogue(delivery, line["text"]):
            raise ValueError(f"Use a short performance direction of up to {director.WORDS_MAX} characters on line {number}.")
        decision = dict(words=delivery)
    elif control["mode"] == "mood" and delivery in control["choices"]:
        # The plan specifies one exact mood, with no intensity or blend override.
        sheet = {"mood": delivery}
        decision = dict(sheet=sheet, **director.mood_fields(sheet, {}))
        if (req.get("mood") or "auto") == decision["mood"] and not (req.get("words") or req.get("delivery_id")):
            return True
    else:
        return False

    # Share the book editor's mutually exclusive controls and inspector fields.
    # A scene's acting direction leaves the cast, pinned references and gestures alone.
    decision["sound"] = req.get("sound")
    line["req"] = req
    books.direct_line(line, decision)
    line.update(delivery_strength=None, dstr=None, res=None)
    req["delivery_strength"] = None
    return True
