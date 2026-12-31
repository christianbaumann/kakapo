"""Foreground direction uses the same limits as cloud chat and the same drafts as local scenes."""
import json

import pytest

from kakapo import cloud_inference
from kakapo.studio import chapter_strip, scene_plans_api
from kakapo.studio.conversation import skills
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_cloud_chat import API, SECRET, ask, start
from tests.test_cloud_chat import cloud as cloud
from tests.test_conversation import desk as desk
from tests.test_function_calls import call, response
from tests.test_scene_planner import model as model
from tests.test_transcript_ops import interview as interview


@pytest.fixture
def passage(cloud, studio):
    c = cloud
    c.ctx = dict(studio.context)
    scene_plans_api.mount(c.client.app, c.desk.service)
    c.path = f"/api/books/{c.ctx['book']}/chapters/1/scenes"
    c.view = lambda: c.client.get(c.path).json()
    saved = c.view()
    skill = skills.bundled()["cinematic-storytelling"]
    c.body = dict(first=1, last=2, revision=saved["revision"], role="scene", context=c.ctx, brief="Leave space.",
                  skill_id="studio:" + skill.name, skill_revision=skill.revision)
    c.ids = [line["id"] for line in saved["lines"][:2]]
    return c


def post(c, action, body, status=200, headers=None):
    r = c.client.post(API + "/cloud/direction/" + action, json=body, headers=c.headers if headers is None else headers)
    assert r.status_code == status and SECRET not in r.text, r.text
    return r.json()


def review(c, status=200, **changes):
    return post(c, "review", c.body | changes, status)


def send(c, quote, status=200, *, accepted=True):
    return post(c, "send", dict(token=quote["token"], accepted=accepted), status)


def answer():
    return response(call("submit_scene_plan", json.dumps(dict(
        intent="Let the question hang.", directions=[dict(line_id="2", delivery="softly")],
        backgrounds=[dict(line_id="1", prompt="Wind in leaves")], new_setting_lines=[], cues=[]))))


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_review_send_edit_and_share_chat_budget(passage, provider):
    c = passage
    start(c, provider, requests=2)
    quote = review(c)
    assert quote["reserved"] == 4096 and quote["lines"] == c.view()["lines"][:2]
    assert not c.sent and quote["cloudUsage"]["requests"] == 0
    c.answers.append(answer())
    result = send(c, quote)
    assert result["key"] == c.ids[0] and result["cloudUsage"]["tokens"] == 80
    wire = json.dumps(c.sent)
    assert all(word in wire for word in ("Nia", "orchard", "Leave space."))
    assert all(word not in wire for word in (*c.ids, "Teo", "station", "Guest", "sp_sample", SECRET))
    data = c.view()
    scene = data["scenes"][result["key"]]
    assert scene["direction"] == dict(provider=provider, model="test-model", role="scene")
    assert not scene["applied"] and not scene["staged"]
    assert scene["plan"]["directions"][0]["line_id"] == c.ids[1]
    assert scene["plan"]["cues"][0]["through_line_id"] == c.ids[1]
    send(c, quote, 409)
    review(c, 409, revision=data["revision"])
    scene["plan"]["cues"] = []
    edit = dict(key=result["key"], revision=data["revision"], plan=scene["plan"])
    saved = c.client.post(c.path + "/save", json=edit)
    assert saved.is_success, saved.text
    assert saved.json()["scenes"][result["key"]]["direction"] == scene["direction"]
    assert len(c.sent) == 1
    c.answers.append(response(text="I can help."))
    card = ask(c)
    assert card["cloudUsage"]["requests"] == 2 and "Wind in leaves" not in str(c.sent[-1])


def test_german_lines_ask_for_cues_in_the_effects_models_language(passage, monkeypatch):
    from kakapo.studio import scene_plans_api

    c = passage
    plans = c.desk.service.workflow.plans
    monkeypatch.setattr(plans, "ready", lambda: [], raising=False)
    monkeypatch.setattr(plans, "local_choice", lambda op, needs, *rest: needs == ["lang:en"], raising=False)
    original = scene_plans_api.passage

    def german(*args, **kwargs):
        source, ids = original(*args, **kwargs)
        return [dict(line, text="Ich weiß nicht, was das ist.") for line in source], ids

    monkeypatch.setattr(scene_plans_api, "passage", german)
    start(c)
    quote = review(c)
    c.answers.append(answer())
    send(c, quote)
    assert "supported language (en)" in c.sent[0]["messages"][0]["content"]


def test_casting_uses_speakers_only_and_never_assigns(passage):
    c = passage
    start(c, requests=1)
    initial = c.view()
    quote = review(c, role="casting", last=3)
    cast = [dict(role="NARRATOR", description="Measured, low register"), dict(role="Nia", description="Bright and quick")]
    c.answers.append(response(call("suggest_cast", json.dumps(dict(cast=cast[::-1])))))
    assert send(c, quote)["cast"] == cast
    assert c.view() == initial
    review(c, 409)
    ask(c, 409)
    assert len(c.sent) == 1 and "Host" not in str(c.sent) and "Guest" not in str(c.sent)


def test_fail_closed_and_no_retry(passage):
    c = passage
    start(c)
    post(c, "review", c.body, 409, {})
    post(c, "review", c.body, 403, {**c.headers, "Origin": "https://elsewhere.invalid"})
    review(c, 409, context=dict(c.ctx, chapter=2))
    review(c, 409, brief="/Users/test/private")
    review(c, 422, staged=True)
    review(c, 409, skill_revision="a" * 64)
    review(c, 409, last=99)
    quote = review(c)
    send(c, quote, 409, accepted=False)
    send(c, quote, 409)
    quote = review(c)
    review(c, role="casting")
    send(c, quote, 409)
    assert not c.sent
    for role in ("scene", "casting"):
        quote = review(c, role=role)
        c.answers.append(response(call("suggest_cast", '{"cast":[{"role":"other","description":"Unknown"}]}')))
        send(c, quote, 409)
        send(c, quote, 409)
    assert len(c.sent) == 2 and not c.view()["scenes"]
    assert review(c)["cloudUsage"]["tokens"] == 160


def test_project_changes_after_review_or_during_inference(passage, monkeypatch):
    c = passage
    start(c)

    def change():
        p = chapter_strip.find_companion(c.desk.store, c.ctx["book"], 1)
        p.name += " changed"
        c.desk.store.save(p)

    quote = review(c)
    change()
    send(c, quote, 409)
    assert not c.sent
    quote = review(c, revision=c.view()["revision"])

    def generate(**kwargs):
        change()
        return dict(message=answer(), usage=dict(prompt_tokens=14, completion_tokens=10))

    client = cloud_inference.completion("openai", "test-model", SECRET)
    client.tool_chat = generate
    monkeypatch.setattr(cloud_inference, "completion", lambda *args: client)
    send(c, quote, 409)
    assert not c.view()["scenes"]


def test_review_checks_token_reservation_and_disconnect(passage):
    c = passage
    start(c, tokens=4095)
    review(c, 409)
    start(c)
    quote = review(c)
    c.client.post(API + "/cloud/stop", headers=c.headers)
    send(c, quote, 409)
    assert not c.sent


@pytest.mark.parametrize("example", ["harbour", "courtyard"])
def test_identical_decisions_produce_the_same_local_and_cloud_draft(model, example):
    """Compare the two paths on the same simulated decisions, without claiming model quality."""
    from tests import test_cloud_scene as examples
    from tests.test_scene_planner import plan

    lines, answer = ((examples.HARBOUR, examples.harbour) if example == "harbour"
                     else (examples.COURTYARD, examples.courtyard))
    timing = {row["id"]: dict(speech_s=2.5, gap_s=.4, estimated=False) for row in lines}
    model.replies.append(answer())
    local = plan(lines=lines, skill=examples.SKILL, brief="", timing=timing)
    request = examples.cloud_scene.prepare(examples.SKILL, "", lines, timing=timing)
    assert request.parse(examples.message(answer())) == local
    assert len(model.sent) == 1


def test_changing_delivery_capabilities_or_returning_to_chat_requires_a_new_review(passage):
    c = passage
    start(c)
    quote = review(c)
    c.desk.service.workflow.engine.speech.facts = lambda: {"mood": True}
    send(c, quote, 409)
    assert not c.sent
    quote = review(c)
    c.answers.append(response(text="Ready."))
    ask(c)
    send(c, quote, 409)
    assert len(c.sent) == 1


def test_disconnect_during_direction_never_saves_a_draft(passage, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from kakapo import cancellation

    c = passage
    start(c)
    quote = review(c)
    entered = threading.Event()

    def generate(**kwargs):
        entered.set()
        assert cancellation.current().wait(4)
        return dict(message=answer(), usage=dict(prompt_tokens=14, completion_tokens=10))

    client = cloud_inference.completion("openai", "test-model", SECRET)
    client.tool_chat = generate
    monkeypatch.setattr(cloud_inference, "completion", lambda *args: client)
    with ThreadPoolExecutor() as pool:
        task = pool.submit(send, c, quote, 409)
        assert entered.wait(4)
        assert c.client.post(API + "/cloud/stop", headers=c.headers).is_success
        assert "No draft was saved" in task.result()["detail"]
    assert not c.view()["scenes"]


def test_approved_plan_renders_locally_and_can_be_undone_after_disconnect(desk, sfx, passage):
    c = passage
    start(c, requests=1)
    c.answers.append(answer())
    key = send(c, review(c))["key"]
    c.client.post(API + "/cloud/stop", headers=c.headers)

    def local(action, **data):
        r = c.client.post(c.path + "/" + action, json=dict(revision=c.view()["revision"], **data))
        assert r.is_success, r.text
        return r.json()

    providers = local("check", key=key)
    preview = local("preview", key=key, providers=providers)
    assert c.client.get(preview["url"], headers={"Range": "bytes=0-99"}).content.startswith(b"RIFF")
    assert not c.view()["scenes"][key]["applied"]
    saved = local("apply", token=preview["token"])
    assert saved["scenes"][key]["applied"]
    restored = local("undo", token=saved["undo"])
    assert not restored["scenes"][key]["applied"]
    assert len(c.sent) == 1


def test_casting_allows_book_markup_but_rejects_broken_generated_descriptions(passage):
    from kakapo.studio.conversation.cloud_turn import _fields

    text = "<i>Hello</i>"
    assert _fields(dict(text=text), "text")["text"] == text
    assert _fields(dict(text=text + "/home/me/private"), "text")["text"] == "[local path withheld]"
    c = passage
    start(c)
    quote = review(c, role="casting", brief=text, last=1)
    cast = [dict(role="NARRATOR", description="low</parameter><parameter>noise")]
    c.answers.append(response(call("suggest_cast", json.dumps(dict(cast=cast)))))
    assert "one valid description" in send(c, quote, 409)["detail"]
    assert len(c.sent) == 1 and not c.view()["scenes"]


def test_other_enabled_skill_drives_the_request_without_cinematic_defaults(passage):
    c = passage
    start(c)
    selected = skills.bundled()["creative-edits"]
    quote = review(c, skill_id="studio:" + selected.name, skill_revision=selected.revision)
    c.answers.append(answer())
    result = send(c, quote)
    data = json.loads(c.sent[0]["messages"][1]["content"])
    assert data["guidance"] == selected.body
    assert c.view()["scenes"][result["key"]]["skill_revision"] == selected.revision
