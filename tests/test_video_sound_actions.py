"""One project, separate picture sharing, rendering and apply permissions."""
import json
from types import SimpleNamespace

import pytest

from kakapo import project
from kakapo.mcp_server import Server, ToolError
from kakapo.project.model import ProjectError
from kakapo.studio import video_vision
from kakapo.studio.conversation import preview, video_sound
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import act, stamp
from tests.test_conversation import desk as desk
from tests.test_mcp_actions import call, listing


class Local:
    url = "http://127.0.0.1"

    def __init__(self, desk):
        self.client = desk.client

    def request(self, method, path, body):
        result = self.client.post(path, json=body)
        if not result.is_success:
            raise ToolError(result.text)
        return result.json()


@pytest.fixture
def picture(desk):
    # The bytes are immaterial to the synthetic decoder in these transport tests.
    desk.p.reference = dict(artifact=desk.p.clip("c1").take, kind="video", duration_s=5.)
    desk.store.save(desk.p)
    return dict(workspace="timeline", project=desk.p.id)


def test_scope_and_evidence(desk, picture, monkeypatch):
    def look(store, p, times):
        return [dict(id="f8", at_s=.3, jpeg="QUJD")]

    monkeypatch.setattr(project, "video", SimpleNamespace(look=look), raising=False)
    base = f"/api/projects/{desk.p.id}/video/consent"
    server = Server(Local(desk), picture)
    monkeypatch.delenv("KAKAPO_VIDEO_GRANT", raising=False)
    monkeypatch.setattr("kakapo.mcp_actions.ACCESS_S", 0)  # nobody answers the request
    assert "studio_look" in listing(server)
    assert "pending" not in desk.client.get(base).json()
    assert "studio_sound_for_picture" in listing(server)
    assert "studio_video_sound" in listing(server)
    assert call(server, "studio_look")["isError"]
    sharing = {"picture": desk.p.reference["artifact"], "allow": True}
    assert desk.client.post(base, json=sharing, headers={"x-forwarded-for": "10.0.0.3"}).status_code == 403
    token = desk.client.post(base, json=sharing).json()["grant"]
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", token)
    assert "grant" not in desk.client.get(base).json()
    assert "studio_look" in listing(server)
    clipped = Server(Local(desk), {**picture, "clip": "c1"})
    assert "studio_look" not in listing(clipped) and "studio_video_sound" not in listing(clipped)
    assert call(clipped, "studio_look")["isError"]
    assert call(server, "studio_look", times_s=[5])["isError"]
    result = call(server, "studio_look", times_s=[.3])
    assert not result["isError"] and token not in str(result)
    meta, frame, image = result["content"]
    assert image["type"] == "image" and json.loads(frame["text"])["frame"] == "f8"
    info = json.loads(meta["text"])
    assert info["revision"] == preview.fingerprint(desk.p) and info["guidance"]
    desk.service.video_access.verify_frame(desk.p, "f8", cue=dict(basis="visible", at_s=.31, within_s=.02))
    with pytest.raises(ProjectError, match="timing window"):
        desk.service.video_access.verify_frame(desk.p, "f8", cue=dict(basis="visible", at_s=3., within_s=.02))
    assert desk.client.post(base, json={**sharing, "allow": False}).is_success
    assert call(server, "studio_look")["isError"]
    with pytest.raises(ProjectError):
        desk.service.video_access.verify_frame(desk.p, "f8")


def test_external_cue_sheet_is_only_a_proposal(desk, sfx, picture):
    before = stamp(desk)
    server = Server(Local(desk), picture)
    cue = dict(id="soft", at_s=.4, sound="Soft rustle", basis="requested")
    params = dict(message="Add the requested sound", picture=desk.p.reference["artifact"],
                  revision=preview.fingerprint(desk.p))
    assert call(server, "studio_video_sound", **params, cues=[{**cue, "path": "/tmp"}])["isError"]
    bad = call(server, "studio_video_sound", **params, cues=[cue, {**cue, "within_s": 45.}])
    assert bad["isError"] and "cues[1].within_s" in bad["content"][0]["text"]
    stale = dict(cue, basis="visible", frame="expired", seen="a leaf")
    assert call(server, "studio_video_sound", **params, cues=[stale])["isError"]
    result = call(server, "studio_video_sound", **params, cues=[cue])
    assert not result["isError"], result
    pending = json.loads(result["content"][0]["text"])
    assert "token" not in pending and stamp(desk) == before
    card = desk.client.post("/api/actions/pending/" + pending["id"], json=dict(context=picture)).json()
    assert "token" in card, card
    draft = act(desk, card)
    assert len(draft["audio"]) == 3 and stamp(desk) == before
    saved = act(desk, draft)
    assert stamp(desk) != before
    act(desk, saved, undo=True)
    assert stamp(desk) == before


def test_local_action_loads_skill_and_keeps_source(desk, sfx, picture, monkeypatch):
    def plan(store, project, brief, start, end, cancel, *, guidance):
        assert "sound_for_picture" in guidance and "requested brief" == brief
        assert (start, end) == (.1, 2.)
        return [dict(id="x", at_s=.8, sound="A sharp click", basis="visible", evidence=dict(frames=["a"], seen="Contact"))]

    monkeypatch.setattr(video_vision, "plan", plan)
    before = stamp(desk)
    step = dict(op="sound_for_picture", brief="requested brief", start_s=.1, end_s=2.)
    card = desk.client.post("/api/actions/preview", json=dict(context=picture, steps=[step])).json()
    assert "token" in card, card
    draft = act(desk, card)
    assert draft["video"]["cues"][0]["id"] == "x" and stamp(desk) == before
    act(desk, draft)
    saved = desk.store.load(desk.p.id)
    assert saved.reference == desk.p.reference and saved.clip("c1") == desk.p.clip("c1")


@pytest.mark.parametrize("origin", ["imported", "generated", None])
def test_export_labels_only_generated_audio(desk, picture, monkeypatch, origin):
    from kakapo.studio import video_api

    def export(store, project, path, *, mark):
        assert bool(mark) == (origin == "generated")
        path.write_bytes(b"test")

    monkeypatch.setattr(project, "video", SimpleNamespace(export_video=export), raising=False)
    sources = [dict(origin=origin)] if origin else []
    monkeypatch.setattr(video_api.policy, "summary", lambda *a, **kw: dict(models=[], sources=sources))
    result = desk.client.post(f"/api/projects/{desk.p.id}/video/export")
    assert result.content == b"test"


def test_cue_schema():
    cue = dict(id="a", at_s=.25, sound="Tap", basis="requested")
    for patch in [dict(at_s=-1.), dict(at_s=float("inf")), dict(peak_s=1), dict(basis="visible"),
                  dict(end_s=.1), dict(end_s=4), dict(sound=" "), dict(pan=2.)]:
        with pytest.raises(ProjectError):
            video_sound.normalize([cue | patch], (0., 2.))
    with pytest.raises(ProjectError):
        video_sound.normalize([cue, cue], (0., 2.))


def test_saved_direction_requires_separate_consent_and_filters_archive_extras(desk, picture, sfx, monkeypatch):
    server = Server(Local(desk), picture)
    base = f"/api/projects/{desk.p.id}/video/"
    project_id = desk.p.reference["artifact"]
    raw = dict(id="a", basis="requested", name="Latch", lane="Hardware", at_s=.2, sound="A light click",
               source_in_s=.02, source_duration_s=1.5, speed=1.1, level_db=-21, seed=8)
    result = call(server, "studio_video_sound", message="Place the recorded cues", picture=project_id,
                  revision=preview.fingerprint(desk.p), cues=[raw])
    key = json.loads(result["content"][0]["text"])["id"]
    offer = desk.client.post("/api/actions/pending/" + key, json=dict(context=picture)).json()
    act(desk, act(desk, offer))
    saved = desk.store.load(desk.p.id)
    sheet = next(t.extra["video_sheet"] for t in saved.tracks if "video_sheet" in t.extra)
    sheet["cues"][0]["private"] = "never-share"
    desk.store.save(saved)
    response = desk.client.get(base + "direction")
    assert response.is_success and "attachment" in response.headers["content-disposition"]
    assert "never-share" not in response.text
    row, = response.json()["cues"]
    assert row.items() >= raw.items()
    assert "revision" not in row and "clips" not in row
    for share in (False, True):
        token = desk.client.post(base + "consent", json=dict(picture=project_id, allow=True, include_cues=share)).json()["grant"]
        monkeypatch.setenv("KAKAPO_VIDEO_GRANT", token)
        reply = call(server, "studio_read_cues", limit=1)
        if not share:
            assert reply["isError"]
            continue
        assert "never-share" not in str(reply) and token not in str(reply)
        detail = json.loads(reply["content"][0]["text"])
        assert detail["cues"] == [row] and detail["total"] == 1 and not detail["sources"][0]["modified"]
        assert detail["next_offset"] is None
        assert not json.loads(call(server, "studio_read_cues", offset=1)["content"][0]["text"])["cues"]
    desk.client.post(base + "consent", json=dict(picture=project_id, allow=False))
    assert call(server, "studio_read_cues")["isError"]
