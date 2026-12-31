"""Exercise the actual scoped MCP bridge, preview approvals and immutable draft branches."""
import base64
import io
import json

import pytest
import soundfile as sf

from kakapo.mcp_server import Server
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import act, stamp
from tests.test_conversation import desk as desk
from tests.test_mcp_actions import call, listing
from tests.test_video_sound_actions import Local
from tests.test_video_sound_actions import picture as picture


@pytest.fixture
def session(desk, sfx, picture, monkeypatch):
    endpoint = f"/api/projects/{desk.p.id}/video/consent"
    server = Server(Local(desk), picture)
    ref = desk.p.reference["artifact"]

    def grant(enabled=True):
        token = desk.client.post(endpoint, json=dict(picture=ref, allow=True, include_audio=enabled)).json()["grant"]
        monkeypatch.setenv("KAKAPO_VIDEO_GRANT", token)
        return token

    return server, endpoint, grant


def send(server, name, **args):
    result = call(server, name, **args)
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


def propose(desk, server):
    return send(server, "studio_video_sound", message="Review two sounds", picture=desk.p.reference["artifact"],
                revision=stamp(desk), cues=[
                    dict(id="a", sound="A brief soft click", at_s=.6, seed=11, level_db=-24., basis="requested"),
                    dict(id="b", sound="A longer rustle", at_s=2., seed=12, level_db=-27., basis="requested")])


def render(desk, picture, key):
    r = desk.client.post("/api/actions/pending/" + key, json=dict(context=picture))
    assert r.is_success and "token" in r.json(), r.text
    return act(desk, r.json())


def test_review_branch_and_undo(desk, picture, session):
    server, _, grant = session
    token = grant()
    assert {"studio_listen", "studio_revise_sound"} <= set(listing(server))
    before = stamp(desk)
    proposal = propose(desk, server)
    assert proposal["reviewable"] and token not in str(proposal)
    args = dict(proposal=proposal["id"], start_s=0., end_s=4.)
    assert send(server, "studio_listen", **args)["status"] == "awaiting_preview"
    first = render(desk, picture, proposal["id"])
    assert stamp(desk) == before and "token" in first
    assert call(server, "studio_read_cues")["isError"]

    def listen(key, cue):
        result = call(server, "studio_listen", proposal=key, cue_ids=[cue], start_s=0., end_s=4.)
        assert not result["isError"], result
        text, wave = result["content"]
        assert json.loads(text["text"])["cue_ids"] == [cue]
        assert token not in text["text"] and "audio/" not in text["text"] and first["token"] not in text["text"]
        assert wave["type"] == "audio" and wave["mimeType"] == "audio/wav"
        samples, rate = sf.read(io.BytesIO(base64.b64decode(wave["data"])))
        assert rate == 24000 and len(samples) == 96000
        return samples

    a, b = [listen(proposal["id"], cue) for cue in "ab"]
    assert max(abs(a)) > 0 and max(abs(b)) > 0
    text, = call(server, "studio_listen", **args, audio=False)["content"]
    assert "metrics" in json.loads(text["text"])
    assert call(server, "studio_listen", **args, cue_ids=["c1"])["isError"]
    assert call(server, "studio_listen", **args, grant="Override")["isError"]
    for changes in ([dict(id="wrong", seed=1)], [dict(id="a", path="secret")], [dict(id="a", gain_db=45.)]):
        assert call(server, "studio_revise_sound", proposal=proposal["id"], critique="Change it", changes=changes)["isError"]
    revision = send(server, "studio_revise_sound", proposal=proposal["id"], critique="The click is too loud",
                    changes=[dict(id="a", level_db=-30.)])
    revised = render(desk, picture, revision["id"])
    assert stamp(desk) == before
    assert "The click is too loud" in str(revised["details"]) and len(revised["video"]["cues"]) == 2
    assert max(abs(listen(revision["id"], "a"))) == pytest.approx(max(abs(a)) * .501, abs=.001)
    assert (listen(revision["id"], "b") == b).all()
    assert (listen(proposal["id"], "a") == a).all()
    saved = act(desk, revised)
    assert stamp(desk) != before and call(server, "studio_listen", **args)["isError"]
    act(desk, saved, undo=True)
    assert stamp(desk) == before


def test_review_permissions_and_revocation(desk, picture, session, monkeypatch):
    from kakapo.studio import video_listen
    server, endpoint, grant = session
    grant(False)
    pending = propose(desk, server)
    assert not pending.get("reviewable")
    render(desk, picture, pending["id"])
    assert call(server, "studio_listen", proposal=pending["id"], start_s=0., end_s=1.)["isError"]
    grant()
    assert call(server, "studio_listen", proposal=pending["id"], start_s=0., end_s=1.)["isError"]
    key = propose(desk, server)["id"]
    render(desk, picture, key)
    args = dict(proposal=key, start_s=0., end_s=2.)
    assert call(Server(Local(desk), dict(picture, clip="c1")), "studio_listen", **args)["isError"]
    assert call(server, "studio_listen", **{**args, "end_s": 6.})["isError"]

    def revoke(*args):
        assert desk.client.post(endpoint, json=dict(picture=desk.p.reference["artifact"], allow=False)).is_success
        return dict(metrics={}, audio="never-share")

    monkeypatch.setattr(video_listen, "excerpt", revoke)
    result = call(server, "studio_listen", **args)
    assert result["isError"] and "never-share" not in str(result)
    grant()
    assert call(server, "studio_listen", **args)["isError"]


def test_branch_add_remove_and_dismiss(desk, picture, session):
    server, _, grant = session
    grant()
    before = stamp(desk)
    original = propose(desk, server)["id"]
    render(desk, picture, original)

    def change(parent, **edits):
        return send(server, "studio_revise_sound", proposal=parent, critique="Simplify the rhythm", **edits)["id"]

    def heard(key):
        return send(server, "studio_listen", proposal=key, audio=False, start_s=0., end_s=5.)

    second = change(original, remove=["a"], add=[dict(id="c", sound="A quick tap", seed=2, at_s=1., basis="requested")])
    render(desk, picture, second)
    assert set(heard(second)["cue_ids"]) == {"b", "c"}
    assert set(heard(original)["cue_ids"]) == {"a", "b"}
    assert all("cue_id" in c and "id" not in c for c in heard(second)["metrics"]["clips"])
    third = change(second, remove=["b"])
    draft = render(desk, picture, third)
    assert heard(third)["cue_ids"] == ["c"] and stamp(desk) == before
    assert desk.client.post("/api/assistant/dismiss", json=dict(context=picture, turn=draft["turn"])).is_success
    assert call(server, "studio_listen", proposal=third, start_s=0., end_s=5.)["isError"]
    assert set(heard(second)["cue_ids"]) == {"b", "c"}


def test_existing_audio_requires_fresh_generation(desk, picture, session):
    server, _, grant = session
    grant()
    key = propose(desk, server)["id"]
    act(desk, render(desk, picture, key))
    before = stamp(desk)
    # A new approval changes one fader and actually regenerates the other source.
    new = send(server, "studio_video_sound", message="Edit existing effects", picture=desk.p.reference["artifact"],
               revision=before, cues=[
                   dict(id="a", sound="A brief soft click", at_s=.6, seed=11, level_db=-20., basis="requested"),
                   dict(id="b", sound="A new metallic ring", at_s=2., seed=13, level_db=-27., basis="requested")])["id"]
    render(desk, picture, new)
    args = dict(proposal=new, start_s=0., end_s=5., audio=False)
    assert send(server, "studio_listen", **args)["cue_ids"] == ["b"]
    assert call(server, "studio_listen", **args, cue_ids=["a"])["isError"]
    assert call(server, "studio_revise_sound", proposal=new, critique="Remove saved material", remove=["b"])["isError"]
    assert stamp(desk) == before


def test_expired_grant_and_untrusted_request(desk, picture, session):
    server, _, grant = session
    key = grant()
    proposal = propose(desk, server)["id"]
    render(desk, picture, proposal)
    args = dict(proposal=proposal, start_s=0., end_s=3.)
    r = desk.client.post("/api/actions/video/listen", json=dict(context=picture, external=True, grant=key, **args),
                         headers={"x-forwarded-for": "192.0.2.1"})
    assert r.status_code == 403
    desk.service.video_access.active[desk.p.id].expires = 0
    assert call(server, "studio_listen", **args)["isError"]
    assert call(server, "studio_revise_sound", proposal=proposal, critique="Expired", changes=[dict(id="a", gain_db=1.)])["isError"]


def test_review_round_trips_normalized_ids(desk, picture, session):
    server, _, grant = session
    grant()
    proposal = send(server, "studio_video_sound", message="Check whitespace", picture=desk.p.reference["artifact"],
                    revision=stamp(desk), cues=[
                        dict(id="  tap  ", sound="A small tap", at_s=.5, basis="requested")])
    render(desk, picture, proposal["id"])
    child = send(server, "studio_revise_sound", proposal=proposal["id"], critique="Quieter",
                 changes=[dict(id=" tap ", gain_db=-3)])
    render(desk, picture, child["id"])
    args = dict(start_s=0., end_s=2., audio=False)
    assert send(server, "studio_listen", proposal=child["id"], **args)["cue_ids"] == ["tap"]
