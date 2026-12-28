"""One frozen local Director per turn. A sentence from a remote worker must never be a silent fallback."""
from __future__ import annotations

from types import SimpleNamespace

from kakapo import cancellation, config, llm, llm_providers
from kakapo.services import steps

from . import guidance


def selected():
    plugin = steps.chosen("chat")
    if plugin:
        return plugin
    path = config.llm_path()
    return config.llm_label(path) if path else ""


def conversing():
    """The model that holds the assistant's conversation: its own when one is chosen, else the chat model."""
    return llm.assistant_label() or selected()


def project_scope(project):
    return project if project is not None else SimpleNamespace(policy="personal", extra={})


def choices(project=None):
    """Ready, permitted local Directors that can be pinned for one production."""
    return [item.public() for item in llm_providers.directors(project_scope(project))]


class Director:
    automatic_followups = True

    def __init__(self, project=None, *, choice=None):
        self.tool_search = None
        self.selected_skill: guidance.Selection | None = None
        self._project = project_scope(project)
        self._pin = None
        if choice is not None:
            self._pin = next((item for item in llm_providers.directors(self._project) if item.id == choice), None)
            if self._pin is None:
                raise ValueError("Choose an available local Director for this production.")
        self.model = self._pin.label if self._pin else selected()
        self._identity = self._pin.snapshot if self._pin else self._selection()
        self._voice = None if self._pin else llm.assistant_identity()
        self.speaker = self.model if self._pin else conversing()
        self.produced = False
        self.calls = 0
        self.turns = 0
        self._complete = None
        self._converse = None

    def _selection(self):
        return self._pin.identity() if self._pin else llm.selection_identity()

    @property
    def identity(self):
        """For caches that must not mix different models behind the same display name."""
        return self._identity

    def structured(self, prompt, schema, *, max_tokens=800):
        """The strict, retrying structured calls used to direct speech."""
        return llm.ask(prompt, schema, max_tokens=max_tokens, completion=self.complete)

    @property
    def available(self):
        if self._pin:
            if self._identity is None or self._selection() != self._identity:
                return False
            # Re-check the current project policy before each pass. The pinned target never falls back.
            self._complete = self._pin.completion(self._project)
        elif self._complete is None:
            self._complete = llm.local_completion(self._project) or False
        return bool(self._complete)

    def _own(self):
        """The assistant's own model, when one is chosen and this project may run it."""
        if self._pin:
            return None
        if self._converse is None:
            self._converse = llm.assistant_completion(self._project) or False
        return self._converse or None

    def _current(self):
        return self._selection() == self._identity and llm.assistant_identity() == self._voice

    @property
    def conversing(self):
        """Whether a local model can hold the conversation. Director tasks still need `available`."""
        return not self._pin and (bool(self._own()) or self.available)

    @property
    def writes_code(self):
        """Whether the chosen model's profile declares it can write programs for run_code. Off unless declared."""
        speaker = self._own()
        if speaker is None:
            return False
        if getattr(speaker, "code_ability", False) is True:
            return True
        from kakapo import director_profile

        folder = getattr(speaker, "folder", None)
        return bool(folder) and director_profile.supports(folder, "code/1")

    @property
    def parallel_calls(self):
        """How many conversations the local runtime serves at once, as its provider declares (`parallel`); else 1."""
        speaker = self._own() or (self._complete if self.available else None)
        try:
            return max(1, int(getattr(speaker, "parallel", 1) or 1))
        except (TypeError, ValueError):
            return 1

    @property
    def credit(self):
        """The model to name on a reply: the one that held the conversation, else the Director."""
        return self.speaker if self._own() and self.turns else self.model

    def bind(self, project):
        """Never carry permission to run a local worker between different projects."""
        if self._project is not project:
            self._project, self._complete, self._converse = project, None, None
        return self

    def converse(self, prompt, schema, *, max_tokens=400, decode=llm.parse_json):
        """A structured answer from the model that holds the conversation."""
        cancellation.checkpoint()
        if self._pin:
            raise ValueError("A production Director cannot take over the assistant conversation.")
        own = self._own()
        if self.selected_skill:
            self.selected_skill.read()
            guidance.check(own or self._complete, prompt, max_tokens)
        if not own:
            return self.ask(prompt, schema, max_tokens=max_tokens, decode=decode)
        if not self._current():
            raise ValueError("The selected assistant changed.")
        self.calls += 1
        self.turns += 1
        text, _ = own(prompt, schema, max_tokens=max_tokens)
        self.produced = True
        if not self._current():
            raise ValueError("The selected assistant changed.")
        obj = decode(text)
        if not isinstance(obj, dict):
            raise ValueError("The assistant did not supply a structured plan.")
        return obj

    def complete(self, prompt, schema, *, max_tokens=400):
        cancellation.checkpoint()
        if not self.available or self._selection() != self._identity:
            raise ValueError("Choose a suitable local Director in Models and try again.")
        self.calls += 1
        result = self._complete(prompt, schema, max_tokens=max_tokens)
        self.produced = True
        return result

    def palette(self, rows, notes=()):
        """Read musical changes directly if the selected Director has this skill."""
        from kakapo.cinematic import palette

        if not self.available or self._selection() != self._identity:
            return None
        result = palette.suggest(rows, self._complete, notes)
        if result:
            self.calls += 1
            self.produced = True
        return result

    @property
    def project(self):
        """The same policy context used to authorize the local completion."""
        return self._project

    def assistant_turn(self, frame, schema):
        """A pinned local provider may handle assistant/1 natively, without a prompting adapter."""
        if not self.conversing or not self._current():
            raise ValueError("The selected assistant changed.")
        speaker = self._own() or self._complete
        native = getattr(speaker, "assistant_turn", None)
        menu = None
        if native is None:
            # A verified folder's own protocol takes precedence over the
            # tokenizer's generic function support. Never select by name.
            from kakapo import director_profile

            from . import agent, function_calls

            folder = getattr(speaker, "folder", None)
            if folder and director_profile.supports(folder, agent.VERSION):
                return self.converse(agent.data(frame), schema, max_tokens=800, decode=agent.decode)
            native = getattr(speaker, "tool_chat", None)
            if native is None:
                return NotImplemented
            menu = function_calls.Menu(frame, schema, session=getattr(self, "session", None))
        def generate(*args, **kwargs):
            cancellation.checkpoint()
            if self.selected_skill:
                self.selected_skill.read()
                guidance.check(speaker, kwargs or args[0], getattr(speaker, "response_tokens", 800))
            result = native(*args, **kwargs)
            cancellation.checkpoint()
            if not self._current():
                raise ValueError("The selected assistant changed.")
            if result is not NotImplemented:
                self.calls += 1
                self.turns += 1
                self.produced = True
            return result

        if menu is None:
            return generate(frame, schema)
        return menu.complete(generate, self.tool_search)

    def ask(self, prompt, schema, *, max_tokens=400, decode=llm.parse_json):
        text, _ = self.complete(prompt, schema, max_tokens=max_tokens)
        if self._selection() != self._identity:
            raise ValueError("The selected assistant changed.")
        # Keep schema alternatives intact for the timeline's stricter field-level validator.
        obj = decode(text)
        if not isinstance(obj, dict):
            raise ValueError("The Director did not supply a structured plan.")
        return obj
