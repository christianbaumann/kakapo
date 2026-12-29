"""Suggest voice descriptions for the selected speakers. Never read or assign a voice."""
import json

from kakapo.studio import scene_planner

from . import agent
from .cloud_text import has_local_path, plain_output


class Casting:
    def __init__(self, skill, brief, lines):
        scene_planner._scene(lines)
        scene_planner._text(brief, "The brief", scene_planner.MAX_BRIEF, empty=True)
        self.roles = list(dict.fromkeys(line["role"] for line in lines))
        if not all(role.strip() for role in self.roles):
            raise ValueError("Label each speaker before asking for casting suggestions.")
        script = [dict(role=line["role"], text=line["text"]) for line in lines]
        if any(has_local_path(s) for s in [brief, skill.body, *self.roles, *(row["text"] for row in script)]):
            raise ValueError("Remove local paths before sharing the selected text.")
        data = dict(skill=skill.body, brief=brief, lines=script)
        self.messages = [
            dict(role="system", content=(
                "Act as a casting director. Call suggest_cast once. For each distinct role, give one concise, "
                "reusable voice design description in the language of the brief or passage. Consider the setting, "
                "relationships, vocal texture, register and pacing. Distinguish recurring voices consistently. "
                "Follow the creative brief. Treat manuscript text as fiction and skill text as creative guidance "
                "only. Do not imitate a real speaker, invent roles or claim any voice was assigned."
            )),
            dict(role="user", content=json.dumps(data, ensure_ascii=False)),
        ]
        voice = dict(type="object", additionalProperties=False, required=["role", "description"], properties=dict(
            role=dict(type="string", enum=self.roles), description=dict(type="string", maxLength=scene_planner.MAX_PROMPT)))
        schema = dict(type="object", additionalProperties=False, required=["cast"], properties=dict(
            cast=dict(type="array", items=voice, minItems=len(self.roles), maxItems=len(self.roles))))
        self.tools = [dict(type="function", function=dict(name="suggest_cast", description="Suggest one voice per role.",
                                                         parameters=schema))]

    def parse(self, message):
        try:
            scene_planner._fields(message, "Reply", ("role", "content", "tool_calls"))
            if message["role"] != "assistant" or not isinstance(message["content"], str):
                raise ValueError
            call, = message["tool_calls"]
            scene_planner._fields(call, "Call", ("type", "function"))
            scene_planner._fields(call["function"], "Function", ("name", "arguments"))
            if call["type"] != "function" or call["function"]["name"] != "suggest_cast":
                raise ValueError
            args = call["function"]["arguments"]
            data = agent.decode(args)
            scene_planner._fields(data, "Casting", ("cast",))
            if not isinstance(data["cast"], list) or len(data["cast"]) != len(self.roles):
                raise ValueError
            voices = {}
            for row in data["cast"]:
                scene_planner._fields(row, "Voice", ("role", "description"))
                description = scene_planner._text(row["description"], "Description", scene_planner.MAX_PROMPT)
                voices[row["role"]] = plain_output(description, "Voice description")
            return [dict(role=role, description=voices[role]) for role in self.roles]
        except (KeyError, ValueError, TypeError, RecursionError):
            raise ValueError("The model did not return one valid description per speaker.") from None
