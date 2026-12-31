"""The Studio side of the local, on-demand MCP media handshake."""
import secrets

import pytest

from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import desk as desk
from tests.test_video_sound_actions import picture as picture

ASK = "/api/actions/video/access"


@pytest.fixture
def flow(desk, picture):
    endpoint = f"/api/projects/{desk.p.id}/video/consent"
    client = secrets.token_urlsafe(32)
    params = dict(context=picture, external=True, scope="frames", client=client)

    def ask(**kwargs):
        result = desk.client.post(ASK, json=params | kwargs)
        assert result.is_success and result.headers["cache-control"] == "no-store"
        return result.json()

    def decide(request_id, allow, **kwargs):
        response = desk.client.post(endpoint, json=dict(picture=desk.p.reference["artifact"],
                                                        request_id=request_id, allow=allow, **kwargs))
        assert client not in response.text and "grant" not in response.json()
        return response

    return endpoint, params, ask, decide


def test_only_requester_can_collect_approval(desk, flow):
    endpoint, params, ask, decide = flow
    first = ask()
    key = first["request_id"]
    assert first["status"] == "pending" and ask(request_id=key) == first
    other = secrets.token_urlsafe(32)
    assert ask(client=other, request_id=key) == {"status": "busy"}
    info = desk.client.get(endpoint)
    assert info.json()["pending"]["request_id"] == key and not info.json()["allow"]
    assert params["client"] not in info.text and "grant" not in info.json()
    assert decide("wrong", True).status_code == 409
    assert decide(key, True).is_success
    assert decide(key, True).status_code == 409
    answer = ask(request_id=key)
    assert answer["status"] == "approved" and ask() == answer
    assert answer["grant"] not in desk.client.get(endpoint).text
    switch = ask(client=other)["request_id"]
    assert desk.client.get(endpoint).json()["pending"]["replacing"]
    assert ask() == answer
    assert decide(switch, False).is_success and ask() == answer
    assert decide(None, False).is_success
    assert ask(request_id=key) == {"status": "expired"}


def test_extra_permissions_do_not_extend_grant(desk, flow):
    _, _, ask, decide = flow
    assert decide(ask()["request_id"], True).is_success
    active = desk.service.video_access.active[desk.p.id]
    deadline = active.expires
    key = ask(scope="audio")["request_id"]
    assert decide(key, True).status_code == 400
    assert not active.include_audio
    assert decide(key, True, include_audio=True).is_success
    assert active.include_audio and not active.include_cues and active.expires == deadline
    assert ask(scope="audio") == ask()
    key = ask(scope="cues")["request_id"]
    assert decide(key, False).is_success
    assert ask(scope="cues", request_id=key) == {"status": "denied"}
    assert not active.include_cues and ask(scope="audio")["status"] == "approved"


def test_requests_cannot_outlive_video_or_session(desk, flow):
    endpoint, _, ask, decide = flow
    access = desk.service.video_access
    key = ask()["request_id"]
    access.pending[desk.p.id].expires = 0
    assert decide(key, True).status_code == 409
    assert ask(request_id=key) == {"status": "expired"}
    assert decide(ask()["request_id"], True).is_success
    key = ask(scope="cues")["request_id"]
    access.active[desk.p.id].expires = 0
    assert decide(key, True, include_cues=True).status_code == 409
    key = ask()["request_id"]
    desk.p.reference["artifact"] = "a" * 64
    desk.store.save(desk.p)
    assert decide(key, True).status_code == 409
    assert "pending" not in desk.client.get(endpoint).json()


def test_only_local_whole_video_clients_may_ask(desk, flow):
    endpoint, params, _, _ = flow
    for extra in (dict(external=False), dict(context=params["context"] | {"clip": "c1"})):
        assert desk.client.post(ASK, json=params | extra).status_code == 403
    headers = {"x-forwarded-for": "10.0.0.5"}
    assert desk.client.post(ASK, json=params, headers=headers).status_code == 403
    assert desk.client.get(endpoint, headers=headers).status_code == 403
    assert desk.client.post(ASK, json=params | {"client": "short"}).status_code == 422
    assert "pending" not in desk.client.get(endpoint).json()


@pytest.mark.parametrize("stale", [True, False])
def test_audio_upgrade_only_for_a_current_preview(desk, picture, sfx, flow, stale):
    from kakapo.studio.conversation.preview import fingerprint
    from tests.test_video_review import render

    _, params, ask, decide = flow
    assert decide(ask()["request_id"], True).is_success
    auth = dict(context=picture, external=True, grant=ask()["grant"])
    step = dict(op="video_sound", picture=desk.p.reference["artifact"], revision=fingerprint(desk.p),
                cues=[dict(id="a", sound="Soft click", at_s=.5, basis="requested")])
    result = desk.client.post("/api/actions/video/propose", json=dict(**auth, message="Add a click", steps=[step]))
    assert result.is_success and result.json()["reviewable"]
    key = result.json()["id"]
    render(desk, picture, key)
    query = dict(**auth, proposal=key, start_s=0., end_s=1.)
    if stale:
        desk.p.name += " (changed)"
        desk.store.save(desk.p)
        assert desk.client.post("/api/actions/video/listen", json=query).status_code == 409
        return
    assert desk.client.post("/api/actions/video/listen", json=query).status_code == 403
    assert decide(ask(scope="audio")["request_id"], True, include_audio=True).is_success
    audio = desk.client.post("/api/actions/video/listen", json=query)
    assert audio.is_success and audio.json()["audio"] and params["client"] not in audio.text


def test_switch_starts_with_a_new_grant_and_no_shared_material(desk, flow):
    _, _, ask, decide = flow
    assert decide(ask()["request_id"], True, include_cues=True, include_audio=True).is_success
    original = desk.service.video_access.active[desk.p.id]
    original.frames["sample"] = .5
    other = secrets.token_urlsafe(32)
    assert ask(scope="audio", client=other) == {"status": "expired"}
    switch = ask(client=other)["request_id"]
    assert decide(switch, True).is_success
    assert ask(client=other, request_id=switch)["grant"] != original.secret
    active = desk.service.video_access.active[desk.p.id]
    assert not (active.include_audio or active.include_cues or active.frames)
    assert ask()["status"] == "pending"
