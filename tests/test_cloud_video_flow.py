"""Studio cloud preview, apply and undo over actual synthetic video and the test effects worker.

Only the model directory and provider transport are mocked. No credential, media
or request ever goes to an external service.
"""
import json
import shutil
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from kakapo import cloud_inference, config
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_cloud_chat import API, SECRET, start
from tests.test_cloud_inference import anthropic, openai
from tests.test_conversation import act, stamp
from tests.test_conversation import desk as desk
from tests.test_project_video import add, film

config.ensure_ffmpeg()
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
ROUTE = API + "/cloud/video/send"
MIX = dict(lane="Power", speed=1.1, space=.1, drive=.05, gain_db=-2, highpass_hz=80, lowpass_hz=10000)


@pytest.fixture
def connected(desk, sfx, monkeypatch, tmp_path):
    add(desk.store, desk.p.id, film(tmp_path / "private-input.mp4", 48))
    desk.p = desk.store.load(desk.p.id)
    ctx = dict(workspace="timeline", project=desk.p.id)
    state = SimpleNamespace(ctx=ctx, sent=[], desk=desk)
    monkeypatch.setattr(cloud_inference, "models", lambda *args: ["test-model"])

    def exchange(provider, key, method, path, body, deadline):
        assert key == SECRET and method == "POST"
        state.sent.append(json.loads(body))
        event = dict(first=1, last=15, peak=0, sync="span", seen="The lighting changes.",
                     sound="A gentle electrical buzz", basis="implied", importance=2, pan=0, **MIX)
        result = dict(scene="A light", changes="Brighter", cues=[event])
        if provider == "openai":
            payload = openai(dict(type="function_call", name=cloud_inference.REPORT, arguments=json.dumps(result)))
        else:
            payload = anthropic(dict(type="tool_use", name=cloud_inference.REPORT, input=result), stop="tool_use")
        return 200, json.dumps(payload).encode()

    monkeypatch.setattr(cloud_inference, "_exchange", exchange)
    with TestClient(desk.client.app, base_url="http://127.0.0.1:8770", client=("127.0.0.1", 40001)) as client:
        state.client = client
        yield state


def _offer(c, provider="openai"):
    start(c, provider)
    return dict(context=c.ctx, provider=provider, model="test-model", accepted=True, picture=c.desk.p.reference["artifact"],
                revision=stamp(c.desk), brief="Bring out subtle changes in the lighting.", start_s=0., end_s=1.9)


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_send_is_an_offer_then_one_picture_call_then_local_apply_and_undo(connected, provider):
    c = connected
    before = stamp(c.desk)
    data = _offer(c, provider)
    response = c.client.post(ROUTE, json=data, headers=c.headers)
    assert response.status_code == 200 and not c.sent, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["cloudUsage"]["requests"] == 0 and stamp(c.desk) == before
    draft = act(c.desk, response.json())
    assert len(c.sent) == 1
    wire = json.dumps(c.sent[0])
    assert data["brief"] in wire and "image/jpeg" in wire and "sound_for_picture" in wire
    assert "private-input" not in wire and "A reference" not in wire and SECRET not in wire
    assert stamp(c.desk) == before and draft["video"]["cues"][0]["sound"] == "A gentle electrical buzz"
    assert MIX.items() <= draft["video"]["cues"][0].items()
    assert SECRET not in json.dumps(draft) and "base64" not in json.dumps(draft["video"])
    result = act(c.desk, draft)
    assert stamp(c.desk) != before and len(c.sent) == 1
    saved = c.desk.store.load(c.desk.p.id)
    lane, = (track for track in saved.tracks if track.name == MIX["lane"])
    assert MIX.items() <= lane.extra["video_sheet"]["cues"][0].items()
    act(c.desk, result, undo=True)
    assert stamp(c.desk) == before and len(c.sent) == 1
    usage = c.client.post(API + "/cloud/usage", headers=c.headers).json()
    assert usage["requests"] == 1 and usage["tokens"] == 18


def test_grant_revoked_before_render_cannot_send_anything(connected):
    c = connected
    data = _offer(c)
    response = c.client.post(ROUTE, json=data, headers=c.headers)
    assert response.status_code == 200, response.text
    assert c.client.post(API + "/cloud/stop", headers=c.headers).is_success
    act(c.desk, response.json(), status=409)
    assert not c.sent and stamp(c.desk) == data["revision"]


def test_wrong_model_document_or_unapproved_picture_sends_nothing(connected):
    c = connected
    data = _offer(c)
    for patch in (dict(model="different"), dict(provider="anthropic"), dict(picture="other"), dict(revision="stale"),
                  dict(accepted=False), dict(session="a" * 32)):
        answer = c.client.post(ROUTE, json=data | patch, headers=c.headers)
        assert answer.status_code == 409, answer.text
    assert c.client.post(ROUTE, json=data).status_code == 409
    assert not c.sent and stamp(c.desk) == data["revision"]
