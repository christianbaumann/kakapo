"""A scene can direct only controls declared by the selected speech renderer."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from kakapo import books, director
from kakapo.studio import scene_direction, scene_production
from kakapo.studio.narration import line_request
from tests.chapter_fixture import make_studio, rows


@pytest.fixture
def chapter(tmp_path):
    studio = make_studio(tmp_path)
    workflow = studio.workflow
    engine = workflow.engine
    engine.plugin = lambda: SimpleNamespace(id="local.reader", remote=False)
    lines = rows(studio)
    project = workflow.shelf.chapters.find(studio.context["book"], 1)

    def check(delivery, *, direct=True):
        plan = dict(directions=[dict(line_id=lines[1]["id"], delivery=delivery)])
        return scene_production._speech(workflow, project, lines, [1], plan, direct)

    return engine, lines[1], check


@pytest.mark.parametrize("facts", [{}, {"delivery": True}, {"mood": True}])
def test_unplayable_prose_is_a_note_and_preserves_the_take(chapter, facts):
    engine, line, check = chapter
    engine.speech.facts = lambda: facts
    line["req"]["delivery_id"] = "original"
    original = deepcopy(line)
    assert check("Afraid but trying to sound happy") == ({}, None, [2])
    assert line == original
    assert check("happy", direct=False) == ({}, None, [])
    assert line == original


def test_missing_take_uses_saved_voice_with_unsupported_directions_as_notes(chapter):
    engine, line, check = chapter
    del engine.speech
    assert scene_direction.controls(engine) == {"mode": "notes"}
    line["res"] = None
    original = line_request(line)
    assert check("quiet") == ({1: original}, "local.reader", [2])
    assert line["req"] == original


def test_mood_only_uses_a_director_mood_and_no_text_prompt(chapter):
    engine, line, check = chapter
    engine.speech.facts = lambda: {"mood": True}
    assert scene_direction.controls(engine) == {"mode": "mood", "choices": director.MOOD_NAMES}
    line["req"].update(words="quiet", speed=1.2, ref_id="first", support_ref_id="second", take=3)
    original = line_request(line)
    pending, plugin, notes = check("fearful")
    assert plugin == "local.reader" and notes == []
    req = pending[1]
    assert req == dict(original, mood="fearful", words=None)
    assert req == line_request(line) and line["key"] == books.line_key(req)
    assert line["mood"] == "fearful" and line["words"] is None
    line["res"] = {"path": "new.wav"}
    assert check("fearful") == ({}, None, [])
    assert check("neutral")[0][1]["mood"] == "auto"


def test_spoken_direction_replaces_conflicting_controls_only(chapter):
    engine, line, check = chapter
    engine.speech.facts = lambda: {"words": True, "mood": True}
    assert scene_direction.controls(engine) == {"mode": "words"}
    line["req"].update(mood="sad", mood2="happy", mood_mix=.4, mood_strength=.7, delivery_strength=.8,
                       delivery_id="old", speed=.94, ref_id="primary", sound="sigh")
    original = line_request(line)
    req = check("soft, measured")[0][1]
    assert req == dict(original, words="soft, measured", mood="auto", mood2=None, mood_mix=0., mood_strength=None,
                       delivery_strength=None, delivery_id=None)
    assert line["sound"] == req["sound"] and line["req"] == line_request(line)
    assert line["key"] == books.line_key(req)
    with pytest.raises(ValueError, match="performance direction"):
        check(line["text"])


def test_disabled_strength_locked_lines_and_remote_renderers(chapter):
    engine, line, check = chapter
    engine.speech.facts = lambda: {"words": True}
    engine.direction = 0
    assert scene_direction.controls(engine) == {"mode": "notes"}
    assert check("sharp") == ({}, None, [2])
    engine.direction = 1
    line["locked"] = True
    assert check("sharp") == ({}, None, [2])
    line.pop("locked")
    engine.plugin = lambda: SimpleNamespace(id="remote.reader", remote=True)
    with pytest.raises(ValueError, match="local speech model"):
        check("sharp")
