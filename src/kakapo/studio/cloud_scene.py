"""One cloud request that plans one scene, and the only reading of its answer.

    request = prepare(skill, brief, lines, timing=…, max_cue_s=…)
    request.messages, request.tools     # for one cloud_inference.Completion.tool_chat
    request.parse(result["message"])    # a plan like scene_planner.plan_scene() returns, or ValueError

Nothing here calls a provider or a local model, and nothing is asked twice: a refused answer ends the request the
user approved. Who may send it, for which chapter and at what cost, is decided by the caller. The rules of a plan
are scene_planner's own, so a cloud plan is edited, performed and saved like a local one.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import scene_planner as planner
from .conversation import agent
from .conversation.cloud_text import has_local_path, plain_output

TOOL = "submit_scene_plan"
KINDS = ("music", "sfx")
SECONDS = (0, 86_400)  # a measured length or pause: finite, and never longer than a day

_SUBMIT = f"""Submit that JSON as the arguments of one {TOOL} call. Include every field and add no others. Write nothing else.
"""


def _shareable(value, name):
    """The same text back. A path is refused, not replaced: a cue cannot quote a replaced line, and a replaced skill
    or brief would be paid for without being followed."""
    if has_local_path(value):
        raise ValueError(f"{name} contains a local file path. Remove it, or plan this scene with a local model.")
    return value


def _measured(timing, scene):
    """Only the known measurements of this scene's own lines, whatever else the caller's rows hold."""
    rows = {}
    for number, key in enumerate(scene, 1):
        known = (timing or {}).get(key) or {}
        row = {name: planner._number(known[name], f"The {label} of line {number}", SECONDS)
               for name, label in (("speech_s", "length"), ("gap_s", "pause")) if known.get(name) is not None}
        if row and type(known.get("estimated")) is bool:
            row["estimated"] = known["estimated"]
        rows[key] = row
    return rows


def _answer(message):
    """The one plan in an adapter message: the arguments of a single call, or a written reply that is only the JSON."""
    planner._fields(message, "The answer", ("role", "content", "tool_calls"))
    calls, text = message["tool_calls"], message["content"]
    if message["role"] != "assistant" or not isinstance(calls, list) or not isinstance(text, str):
        raise ValueError("It was not an assistant message.")
    if not calls:
        return planner._read(text)
    # Text beside a call is the model's commentary. It is neither used nor shown.
    if len(calls) != 1:
        raise ValueError("It made more than one call.")
    planner._fields(calls[0], "The call", ("type", "function"))
    function = planner._fields(calls[0]["function"], "The function", ("name", "arguments"))
    if calls[0]["type"] != "function" or function["name"] != TOOL:
        raise ValueError("It called something other than the scene plan.")
    return planner._usual_gaps(agent.decode(function["arguments"]))


@dataclass(frozen=True)
class Request:
    """What to send, and how to read the answer. It holds the book's text, so repr() shows none of it."""

    messages: list = field(repr=False)
    tools: list = field(repr=False)
    _scene: dict = field(repr=False)
    _lines: list = field(repr=False)
    _data: dict = field(repr=False)

    def parse(self, message):
        """The validated plan in the provider's message. ValueError means it is unusable; the request was still billed."""
        try:
            return self._plan(_answer(message))
        except ValueError as error:
            problem = "It was not one complete JSON object." if isinstance(error, json.JSONDecodeError) else str(error)
        raise ValueError(f"The cloud model did not return a usable scene plan. {problem}")

    def _plan(self, answer):
        plan = planner._whole(answer, self._scene, self._lines, self._data, self.messages[0]["content"])
        planner._check_delivery(plan, self._data.get("controls", {}))
        for name, text in (("The intent", plan["intent"]), *(("A delivery", row["delivery"]) for row in plan["directions"]),
                           *(("A cue's prompt", cue["prompt"]) for cue in plan["cues"])):
            plain_output(text, name)
        for number, cue in enumerate(plan["cues"], 1):
            limit = self._data.get("max_cue_s", {}).get(cue["kind"], planner.DURATION_S[1])
            planner._number(cue["duration_s"], f"The duration of cue {number}", (planner.DURATION_S[0], limit))
        return plan


def prepare(skill, brief, lines, *, timing=None, max_cue_s=None, controls=None, sound_language=None):
    """The one request for this skill, brief and scene. ValueError says what is wrong; nothing has been sent."""
    limits = {kind: planner._number(max_cue_s[kind], f"The {kind} limit", planner.DURATION_S)
              for kind in KINDS if (max_cue_s or {}).get(kind) is not None}
    scene = planner._scene(lines)
    lines = [dict(line) for line in lines]  # the caller may edit its rows while the provider answers
    scene, data = planner._inputs(skill, brief, lines, _measured(timing, scene), limits)
    _shareable(brief, "The brief")
    _shareable(data["guidance"], "The skill")
    for number, line in enumerate(lines, 1):
        for name in ("id", "role", "text"):
            _shareable(line[name], f"The {name if name != 'id' else 'ID'} of line {number}")
    if controls:
        # Project only the studio capability, never a model name or plugin-provided text.
        mode = controls.get("mode")
        if mode not in ("words", "mood", "notes"):
            raise ValueError("Unknown delivery control.")
        data["controls"] = dict(mode=mode)
        if mode == "mood":
            from kakapo.director import MOOD_NAMES

            choices = [name for name in MOOD_NAMES if name in controls.get("choices", [])]
            if not choices:
                raise ValueError("No supported moods.")
            data["controls"]["choices"] = choices
    delivery, moods = planner._delivery_rules(data.get("controls", {}))
    instructions = planner._whole_rules(delivery)
    if sound_language and re.fullmatch(r"[a-z]{2,3}", sound_language):
        instructions += (f"Write only the sound effect and background prompts in the renderer's supported language "
                         f"({sound_language}). Keep anchors in the original text.\n")
    instructions += _SUBMIT
    longest = max(limits.get(kind, planner.DURATION_S[1]) for kind in KINDS)
    tool = dict(name=TOOL, description="Submit the complete plan for this scene. The user reviews it before anything is made.",
                parameters=planner._schema(scene, moods=moods, duration=(planner.DURATION_S[0], longest)))
    return Request(messages=[dict(role="system", content=instructions), dict(role="user", content=agent.data(data))],
                   tools=[dict(type="function", function=tool)], _scene=scene, _lines=lines, _data=data)
