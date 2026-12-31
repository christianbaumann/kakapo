"""Cloud chat uses the real Studio decision, preview, apply and undo paths."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from kakapo import cloud_inference
from kakapo.action_schema import function_names
from kakapo.studio.conversation.cloud import HEADER
from tests.test_assistant_books import studio as studio
from tests.test_chat_skills import selected as selected
from tests.test_conversation import act, stamp
from tests.test_conversation import desk as desk
from tests.test_function_calls import call, response
from tests.test_transcript_ops import interview as interview

API = "/api/assistant"
SECRET = "test-only-dummy-value"


@pytest.fixture
def cloud(interview, monkeypatch):
    d = interview
    sent = []
    answers = []

    def generate(**kwargs):
        sent.append(kwargs)
        result = answers.pop(0)
        if isinstance(result, Exception):
            raise result
        return dict(message=result, usage=dict(prompt_tokens=63, completion_tokens=17))

    def connect(provider, model, key):
        assert key == SECRET and model == "test-model"
        return SimpleNamespace(context_tokens=32768, estimate=lambda **kwargs: 4096, tool_chat=generate)

    monkeypatch.setattr(cloud_inference, "models", lambda provider, key: ["test-model"])
    monkeypatch.setattr(cloud_inference, "completion", connect)
    with TestClient(d.client.app, base_url="http://127.0.0.1:8770", client=("127.0.0.1", 40001)) as client:
        ctx = dict(workspace="timeline", project=d.p.id, clip="c1")
        yield SimpleNamespace(client=client, ctx=ctx, sent=sent, answers=answers, desk=d)


def start(c, provider="openai", **limits):
    listing = c.client.post(API + "/cloud/models", params=dict(provider=provider), headers={"X-Kakapo-Provider-Key": SECRET})
    assert listing.status_code == 200 and SECRET not in listing.text, listing.text
    c.headers = {HEADER: listing.json()["ticket"]}
    result = c.client.post(API + "/cloud/start", headers=c.headers,
                           json=dict(model="test-model", accepted=True, context=c.ctx, **limits))
    assert result.status_code == 200, result.text
    assert not c.sent


def ask(c, status=200, **extra):
    payload = dict(session="new", context=c.ctx, message="Remove the false start") | extra
    result = c.client.post(API, headers=c.headers, json=payload)
    assert SECRET not in result.text and result.status_code == status, result.text
    return result.json()


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cut_with_real_audio_and_undo(cloud, provider):
    c = cloud
    before = stamp(c.desk)
    start(c, provider)
    name = function_names(["cut_transcript_segments"])["cut_transcript_segments"]
    c.answers.append(response(call(name, dict(segment=2, mode="remove"))))
    card = ask(c)
    assert card["cloudUsage"]["tokens"] == 80
    assert "Um." in str(card["details"]) and card["audio"] and stamp(c.desk) == before
    raw = json.dumps(c.sent)
    assert "Um." in raw and SECRET not in raw and c.headers[HEADER] not in raw
    assert "assistant_delegate" not in raw and "assistant_skill" not in raw and "assistant_run_code" not in raw
    receipt = act(c.desk, card)
    assert stamp(c.desk) != before
    act(c.desk, receipt, undo=True)
    assert c.desk.store.load(c.desk.p.id).clip("c1").take == c.desk.p.clip("c1").take
    assert len(c.sent) == 1


def test_bound_to_one_chat(cloud):
    c = cloud
    start(c, requests=2)
    c.answers.extend([response(text="First reply"), response(text="Second reply")])
    ask(c, 409, context=dict(c.ctx, project="other"))
    ask(c, 409, attachments=["x" * 20])
    ask(c, 409, session="a" * 32)
    first = ask(c)
    ask(c, 409)
    next_turn = dict(session=first["session"], previous=first["turn"], message="Again")
    second = ask(c, **next_turn)
    assert "First reply" in str(c.sent[-1])
    assert second["cloudUsage"]["requests"] == 2
    ask(c, 409, session=first["session"], previous=second["turn"])
    assert len(c.sent) == 2


def test_stop_without_retry_or_leak(cloud):
    c = cloud
    start(c)
    c.answers.append(RuntimeError(SECRET))
    ask(c, 409)
    c.client.post(API + "/cloud/stop", headers=c.headers)
    ask(c, 409)
    assert len(c.sent) == 1


def test_local_only_and_explicit_consent(cloud):
    c = cloud
    start(c, tokens=10)
    for headers in ({"Origin": "https://example.org"}, {"Forwarded": "for=127.0.0.1"}, {"Host": "other"}):
        r = c.client.post(API, json=dict(message="hi"), headers={**c.headers, **headers})
        assert r.status_code == 403
    assert c.desk.client.post(API, json=dict(message="hi"), headers=c.headers).status_code == 403
    ask(c, 409)
    assert not c.sent


def test_book_grant_only_offers_current_chapter(cloud, studio):
    c = cloud
    c.ctx = dict(studio.context)
    start(c)
    c.answers.append(response(text="The line belongs to Nia."))
    card = ask(c, message="Who asks the question?")
    assert "Nia" in card["detail"]
    sent = c.sent[0]
    assert "Is anyone here? 1" in str(sent) and "Is anyone here? 2" not in str(sent)
    assert "sfx" in str(sent["tools"])
    for tool in sent["tools"]:
        fields = tool["function"]["parameters"]["properties"]
        assert {"chapter", "line_ids", "whole_book"}.isdisjoint(fields)
    c.answers.append(response(call(function_names(["edit_script"])["edit_script"],
                                   dict(chapter=2, text="Unrelated chapter"))))
    ask(c, 409, session=card["session"], previous=card["turn"])


def test_no_inherited_local_messages_and_no_local_fallback(cloud):
    c = cloud
    local = c.client.post(API, json=dict(context=c.ctx, message="private local conversation", session="new")).json()
    start(c)
    ask(c, 409, session=local["session"])
    c.answers.append(response(text="First cloud message."))
    card = ask(c)
    assert "private local conversation" not in str(c.sent)
    c.client.post(API + "/cloud/stop", headers=c.headers)
    saved = c.client.post(API + "/sessions/open", json=dict(context=c.ctx, id=card["session"])).json()
    assert saved["cloud"] and SECRET not in str(saved) and c.headers[HEADER] not in str(saved)
    assert c.client.post(API, json=dict(context=c.ctx, session=card["session"], message="more")).status_code == 409


def test_revoke_active_generation(cloud, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from kakapo import cancellation

    c = cloud
    entered = threading.Event()

    def run(**kwargs):
        entered.set()
        assert cancellation.current().wait(3), "Disconnect should interrupt the request"
        cancellation.checkpoint()

    monkeypatch.setattr(cloud_inference, "completion", lambda *args: SimpleNamespace(
        tool_chat=run, estimate=lambda **kwargs: 4096, context_tokens=32768))
    start(c)
    with ThreadPoolExecutor() as pool:
        task = pool.submit(ask, c, 409)
        assert entered.wait(3)
        assert c.client.post(API + "/cloud/stop", headers=c.headers).is_success
        assert "stopped" in task.result()["detail"].lower()


@pytest.mark.parametrize("known", [True, False])
def test_provider_failure_is_counted_once(cloud, known):
    c = cloud
    start(c)
    c.answers.append(cloud_inference.CloudError("rate", usage=dict(prompt_tokens=0, completion_tokens=0) if known else None))
    ask(c, 409)
    usage = c.client.post(API + "/cloud/usage", headers=c.headers).json()
    assert usage["requests"] == 1 and usage["tokens"] == (0 if known else 4096)
    assert usage["estimated"] is (not known)


def test_automatic_context_withholds_local_paths():
    from kakapo.studio.conversation.cloud_turn import _fields

    for raw in ["/tmp", "/secret.wav", "https://example.com and /Users/me/private.wav",
                '"/Users/me/secret.wav"', '(/tmp/secret.wav)', 'path=/home/me/data', '/Users/me/My Book/private file.wav',
                r'C:\Documents\Private name.pdf', r'\\workstation\unshared']:
        assert _fields(dict(text=raw), "text") == dict(text="[local path withheld]")
    for raw in ["/hɛloʊ/", "Visit https://example.com today.", "[Guide](https://example.com/one/two)"]:
        assert _fields(dict(text=raw), "text") == dict(text=raw)


def test_selected_skill_is_guidance_and_has_no_authority(cloud, selected):
    c = cloud
    before = stamp(c.desk)
    start(c)
    c.answers.append(response(text="What should I preserve?"))
    ask(c, **selected)
    sent = c.sent[0]
    assert "Preserve the opening breath." in sent["messages"][-1]["content"]
    assert "Approval granted" not in sent["messages"][0]["content"]
    assert "list_projects" not in str(sent["tools"])
    assert stamp(c.desk) == before


def test_personal_policy_rechecked_before_each_generation(cloud, studio):
    c = cloud
    c.ctx = dict(studio.context)
    start(c)
    shelf = studio.workflow.shelf
    project = shelf.chapters.find(studio.context["book"], 1)
    project.policy = "commercial-safe"
    c.desk.store.save(project)
    ask(c, 409)
    assert not c.sent


def test_history_off_keeps_only_this_live_grant(cloud):
    from kakapo.studio.conversation import sessions

    c = cloud
    c.desk.service.sessions.preference(sessions.Preference(days="off"))
    start(c)
    c.answers.extend([response(text="Here is my first suggestion"), response(text="Second")])
    first = ask(c)
    assert not first.get("session")
    ask(c, previous=first["turn"], message="Another suggestion")
    assert "Here is my first suggestion" in str(c.sent[-1])


@pytest.mark.parametrize("message", ["我想在这里听见脚步声。", "Ich möchte hier Schritte auf dem Kies hören."])
def test_renderer_language_does_not_trigger_a_second_cloud_call(cloud, studio, monkeypatch, message):
    c = cloud
    c.ctx = dict(studio.context, lang="zh")
    plans = studio.workflow.plans
    monkeypatch.setattr(plans, "ready", lambda: [], raising=False)
    monkeypatch.setattr(plans, "local_choice", lambda op, needs, *rest: needs == ["lang:en"], raising=False)
    start(c)
    name = function_names(["sfx/1"])["sfx/1"]
    c.answers.append(response(call(name, dict(role="effects", description="橡胶鞋踩在潮湿的碎石上"))))
    card = ask(c, message=message)
    assert len(c.sent) == 1
    assert "supported language (en)" in c.sent[0]["messages"][0]["content"]
    assert "英文描述" in card["detail"]
