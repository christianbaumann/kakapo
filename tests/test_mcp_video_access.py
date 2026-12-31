"""A video tool asks the user in Studio when it first needs media. Listing tools and proposing sounds never ask."""
import io
import json
import re
from types import SimpleNamespace

import pytest

from kakapo import mcp_actions, project
from kakapo.mcp_server import QUICK, Server, ToolError
from kakapo.mcp_server import Studio as Client
from kakapo.studio.conversation import agent, video_sound
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import desk as desk
from tests.test_conversation import stamp
from tests.test_mcp_actions import call, listing, rpc
from tests.test_mcp_review_validation import CONTEXT, CUE, Opener, revise, sheet, text
from tests.test_video_review import render
from tests.test_video_sound_actions import picture as picture

GRANT = "grant-secret-1"
PENDING = dict(status="pending", request_id="request-secret-1")
APPROVED = dict(status="approved", grant=GRANT)
HEARD = dict(proposal="next-1", start_s=0., end_s=2.)
MEDIA = ("studio_look", "studio_read_cues", "studio_listen", "studio_revise_sound")


class Studio:
    """Scripted answers to access requests. The last one repeats."""
    url = "http://127.0.0.1:8770"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked, self.sent = [], []
        self.stale = set()
        self.audio = {"launcher-grant"}  # the grants that include it
        self.sound = True

    def request(self, method, path, body):
        path = path.removeprefix("/api/actions/")
        if path == "list":
            return dict(actions=[dict(id="video_sound", description="Place cues.", mode="alone", external=True,
                                      parameters=agent.parameters(video_sound.Sheet))] if self.sound else [])
        assert body["external"] is True
        if path == "video/access":
            self.asked.append(body)
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, Exception):
                raise answer
            if body["scope"] == "audio" and answer == APPROVED:
                self.audio.add(GRANT)
            return answer
        if body.get("grant") in self.stale:
            raise ToolError(mcp_actions.NO_GRANT)
        if path in ("video/listen", "video/revise") and body["grant"] not in self.audio:
            raise ToolError(mcp_actions.NO_AUDIO)
        self.sent.append((path, body))
        if path == "video/look":
            return dict(picture="film", revision="r1", duration_s=10., frames=[dict(id="f1", at_s=1., jpeg="QUJD")])
        if path == "video/cues":
            return dict(cues=[], total=0)
        if path == "video/listen":
            return dict(status="ready", metrics={}, audio="UklGRg==")
        return dict(status="pending", id="next-1", reviewable=path != "preview")


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Waiting costs no time in tests, and is counted."""
    monkeypatch.delenv("KAKAPO_VIDEO_GRANT", raising=False)
    fake = SimpleNamespace(now=100.)
    fake.monotonic = lambda: fake.now
    fake.sleep = lambda seconds: setattr(fake, "now", fake.now + seconds)
    monkeypatch.setattr(mcp_actions, "time", fake)
    return fake


def session(*answers):
    studio = Studio(*answers)
    return studio, Server(studio, CONTEXT)


def use(server, tool):
    if tool == "studio_revise_sound":
        return revise(server, proposal="next-1", remove=["b"])
    return call(server, tool, **(HEARD if tool == "studio_listen" else {}))


def reviewable(server):
    """The usual order: look, then propose."""
    assert not call(server, "studio_look")["isError"]
    assert json.loads(text(sheet(server, CUE)))["reviewable"]


def test_listing_tools_shows_them_and_never_asks():
    studio, server = session(PENDING)
    for _ in range(3):
        assert set(MEDIA) <= set(listing(server))
    assert not studio.asked
    for other in (dict(clip="c1"), dict(voice="v1"), dict(book="b1"), dict(chapter="1"), dict(direct=True), dict(workspace="studio")):
        elsewhere = Server(studio, {**CONTEXT, **other})
        assert not set(MEDIA) & set(listing(elsewhere))
        assert all(use(elsewhere, tool)["isError"] for tool in MEDIA)
    studio.sound = False
    assert not listing(server) and call(server, "studio_look")["isError"]
    assert not studio.asked


@pytest.mark.parametrize("tool, scope, endpoint", [
    ("studio_look", "frames", "video/look"), ("studio_read_cues", "cues", "video/cues"),
    ("studio_listen", "audio", "video/listen"), ("studio_revise_sound", "audio", "video/revise"),
])
def test_waits_for_approval_then_sends_the_grant(clock, tool, scope, endpoint):
    studio, server = session(APPROVED)
    if scope == "audio":
        reviewable(server)
    studio.asked.clear()
    studio.answers = [PENDING, PENDING, PENDING, APPROVED]
    began = clock.now
    result = use(server, tool)
    assert not result["isError"], text(result)
    assert clock.now - began == pytest.approx(3 * mcp_actions.POLL_S)
    first, *polls = studio.asked
    assert first == dict(context=CONTEXT, external=True, client=first["client"], scope=scope)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", first["client"])
    assert polls == [dict(first, request_id="request-secret-1")] * 3
    assert studio.sent[-1][0] == endpoint and studio.sent[-1][1]["grant"] == GRANT


def test_one_client_identity_for_a_session_and_a_check_at_each_use():
    studio, server = session(APPROVED)
    listing(server)
    for _ in range(3):
        assert not call(server, "studio_look")["isError"]
    call(server, "studio_read_cues")
    assert len(studio.asked) == 4 and len({body["client"] for body in studio.asked}) == 1
    call(Server(studio, CONTEXT), "studio_look")
    assert studio.asked[-1]["client"] != studio.asked[0]["client"]


@pytest.mark.parametrize("status, words", [("denied", "did not allow"), ("expired", "expired"), ("busy", "Another access request")])
@pytest.mark.parametrize("before", [[], [PENDING]])
def test_refusals_share_nothing(status, words, before):
    studio, server = session(*before, dict(status=status))
    result = call(server, "studio_look")
    assert result["isError"] and words in text(result)
    assert not studio.sent and len(studio.asked) == len(before) + 1  # a refusal is never followed by a second request


def test_an_unanswered_request_stops_and_the_next_call_resumes(clock):
    studio, server = session(PENDING)
    began = clock.now
    result = call(server, "studio_look")
    assert result["isError"] and "call this tool again" in text(result)
    assert 44 <= clock.now - began <= 45 and len(studio.asked) <= 91
    assert not studio.sent
    studio.answers = [APPROVED]
    assert not call(server, "studio_look")["isError"]


@pytest.mark.parametrize("answer", [
    {}, dict(status="approved"), dict(status="approved", grant=""), dict(status="approved", grant="not a grant"),
    dict(status="approved", grant=7), dict(status="pending"), dict(status="pending", request_id="../x"),
    dict(status=["approved"], grant=GRANT), dict(status="odd", grant=GRANT), [GRANT], None,
    ToolError("private: /Users/path/film.mp4 " + GRANT), OSError(GRANT),
])
def test_unusable_answers_fail_closed(answer):
    studio, server = session(answer)
    result = call(server, "studio_look")
    assert result["isError"] and not studio.sent and len(studio.asked) == 1
    assert GRANT not in str(result) and "/Users" not in str(result)


@pytest.mark.parametrize("tool, args", [
    ("studio_look", dict(times_s="all")), ("studio_look", dict(times_s=[-1])), ("studio_look", dict(times_s=[0] * 25)),
    ("studio_look", dict(times_s=[True])), ("studio_look", dict(grant=GRANT)), ("studio_look", dict(client="x" * 43)),
    ("studio_look", dict(scope="audio")), ("studio_look", dict(request_id="r")),
    ("studio_read_cues", dict(limit=65)), ("studio_read_cues", dict(offset=-1)), ("studio_read_cues", dict(grant=GRANT)),
    ("studio_listen", {}), ("studio_listen", dict(HEARD, end_s=0.)), ("studio_listen", dict(HEARD, end_s=12.5)),
    ("studio_listen", dict(HEARD, cue_ids=[3])), ("studio_listen", dict(HEARD, grant=GRANT)),
    ("studio_listen", dict(HEARD, proposal="unknown")),
    ("studio_revise_sound", dict(proposal="next-1", critique="Too loud")),
    ("studio_revise_sound", dict(proposal="unknown", critique="Too loud", remove=["b"])),
    ("studio_revise_sound", dict(proposal="next-1", critique="Too loud", remove=["b"], client="x")),
])
def test_a_call_that_cannot_work_never_asks_the_user(tool, args):
    studio, server = session(APPROVED)
    reviewable(server)
    studio.asked.clear()
    result = call(server, tool, **args)
    assert result["isError"] and not studio.asked
    assert GRANT not in str(result)


def test_a_proposal_never_asks_and_uses_access_already_given():
    studio, server = session(APPROVED)
    assert "reviewable" not in json.loads(text(sheet(server, CUE)))
    assert [path for path, _ in studio.sent] == ["preview"] and "grant" not in studio.sent[0][1]
    call(server, "studio_look")
    asked = len(studio.asked)
    assert json.loads(text(sheet(server, CUE)))["reviewable"]
    assert studio.sent[-1][0] == "video/propose" and studio.sent[-1][1]["grant"] == GRANT
    studio.stale.add(GRANT)  # revoked or expired since
    assert "reviewable" not in json.loads(text(sheet(server, CUE)))
    assert studio.sent[-1][0] == "preview"
    assert len(studio.asked) == asked


def test_a_new_grant_forgets_the_old_reviews():
    studio, server = session(APPROVED)
    reviewable(server)
    studio.answers = [dict(status="approved", grant="grant-secret-2")]
    call(server, "studio_look")
    asked = len(studio.asked)
    assert "submit a new" in text(use(server, "studio_listen"))
    assert len(studio.asked) == asked


def test_nothing_secret_reaches_the_client(capsys):
    studio, server = session(PENDING, APPROVED)
    seen = [listing(server), call(server, "studio_look"), sheet(server, CUE)]
    seen += [use(server, tool) for tool in MEDIA[1:]]
    assert not any(result["isError"] for result in seen[1:])
    for answer in (PENDING, dict(status="denied", grant=GRANT), dict(status="busy", client="other-secret")):
        studio.answers = [answer]
        seen.append(call(server, "studio_look"))
    output = json.dumps(seen) + "".join(capsys.readouterr())
    for secret in (GRANT, "request-secret-1", "other-secret", studio.asked[0]["client"]):
        assert secret not in output


def test_an_ended_grant_never_asks_for_audio():
    studio, server = session(APPROVED)
    reviewable(server)
    studio.stale.add(GRANT)
    asked = len(studio.asked)
    for tool in ("studio_listen", "studio_revise_sound"):
        assert "submit a new" in text(use(server, tool))
    assert len(studio.asked) == asked


def test_the_launcher_grant_still_works_without_asking(monkeypatch):
    studio, server = session(PENDING)
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "launcher-grant")
    assert "studio_look" in listing(server)
    for tool in MEDIA:
        assert not use(server, tool)["isError"]
    assert not sheet(server, CUE)["isError"]
    assert not studio.asked and {body["grant"] for _, body in studio.sent} == {"launcher-grant"}


@pytest.mark.parametrize("tool, scope", [("studio_look", "frames"), ("studio_read_cues", "cues")])
@pytest.mark.parametrize("ended", ["launcher-grant", "not a grant"])
def test_an_ended_launcher_grant_asks_at_the_next_media_use(monkeypatch, tool, scope, ended):
    studio, server = session(PENDING, APPROVED)
    studio.stale.add("launcher-grant")
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", ended)
    listing(server)
    assert not studio.asked
    result = use(server, tool)
    assert not result["isError"], text(result)
    assert [body["scope"] for body in studio.asked] == [scope] * 2
    assert studio.sent[-1][1]["grant"] == GRANT and ended not in str(result)
    studio.answers = [dict(status="denied")]
    assert "did not allow" in text(use(server, tool))  # never approved by itself


def test_an_ended_launcher_grant_never_asks_for_a_proposal_or_its_old_preview(monkeypatch):
    studio, server = session(APPROVED)
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "launcher-grant")
    reviewable(server)
    assert not use(server, "studio_listen")["isError"]
    studio.stale.add("launcher-grant")
    for tool in ("studio_listen", "studio_revise_sound"):
        assert "submit a new" in text(use(server, tool))
    assert "reviewable" not in json.loads(text(sheet(server, CUE)))
    assert studio.sent[-1][0] == "preview" and not studio.asked
    call(server, "studio_look")  # asks, and gives a new grant
    asked = len(studio.asked)
    assert "submit a new" in text(use(server, "studio_listen"))  # the preview of the old grant
    assert len(studio.asked) == asked
    assert json.loads(text(sheet(server, CUE)))["reviewable"]
    assert not use(server, "studio_listen")["isError"]


def test_a_proposal_alone_notices_that_the_launcher_grant_ended(monkeypatch):
    studio, server = session(APPROVED)
    studio.stale.add("launcher-grant")
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "launcher-grant")
    assert "reviewable" not in json.loads(text(sheet(server, CUE)))
    assert not studio.asked


def test_a_replaced_launcher_grant_is_used_at_once(monkeypatch):
    studio, server = session(APPROVED)
    studio.stale.add("launcher-grant")
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "launcher-grant")
    call(server, "studio_look")
    asked = len(studio.asked)
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "launcher-grant-2")
    assert not call(server, "studio_look")["isError"]
    assert studio.sent[-1][1]["grant"] == "launcher-grant-2" and len(studio.asked) == asked


@pytest.mark.parametrize("error", [
    "Cue sharing requires separate permission in Studio.", "Use seconds within the video.",
    "The studio is not running at http://127.0.0.1:8770; start it with `kakapo studio` and try again.",
    mcp_actions.NO_GRANT + " /Users/private",
])
def test_other_errors_keep_the_launcher_grant(monkeypatch, error):
    studio, server = session(APPROVED)
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "launcher-grant")
    working = studio.request

    def failing(method, path, body):
        if path.endswith("/list"):
            return working(method, path, body)
        raise ToolError(error)

    studio.request = failing
    assert call(server, "studio_look")["isError"]
    studio.request = working
    assert not call(server, "studio_look")["isError"]
    assert studio.sent[-1][1]["grant"] == "launcher-grant" and not studio.asked


def test_stdio_keeps_one_session():
    studio, server = session(PENDING, APPROVED)
    lines = [dict(method="tools/list"), dict(method="tools/call", params=dict(name="studio_look", arguments={})),
             dict(method="tools/list"), dict(method="tools/call", params=dict(name="studio_read_cues", arguments={}))]
    out = io.StringIO()
    server.serve(io.StringIO("\n".join(json.dumps(dict(jsonrpc="2.0", id=i, **line)) for i, line in enumerate(lines))), out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [0, 1, 2, 3] and not any(r["result"].get("isError") for r in replies)
    assert len(studio.asked) == 3 and len({body["client"] for body in studio.asked}) == 1


def test_remote_studios_are_never_asked():
    studio, server = session(APPROVED)
    studio.url = "http://studio.example:8770"
    assert rpc(server, "tools/call", name="studio_look", arguments={})["result"]["isError"]
    assert not studio.asked


def test_access_requests_use_a_short_http_timeout():
    seen = []

    class Recorder:
        def open(self, req, timeout=None):
            seen.append(timeout)
            return io.BytesIO(b"{}")

    client = Client("http://127.0.0.1:8770")
    client.opener = client.local = Recorder()
    client.request("POST", "/api/actions/video/access", {})
    assert seen == [QUICK["/api/actions/video/access"]] and seen[0] <= 10


# ---------------------------------------------------------------- against the real routes

@pytest.fixture
def live(desk, sfx, picture, monkeypatch, clock):
    """The real client and Studio. The user answers each request at the first poll."""
    monkeypatch.setattr(project, "video", SimpleNamespace(look=lambda *_: [dict(id="f8", at_s=.3, jpeg="QUJD")]), raising=False)
    client = Client("http://127.0.0.1:8770")
    client.opener = client.local = Opener(desk.client)
    consent = f"/api/projects/{desk.p.id}/video/consent"
    user = SimpleNamespace(shown=[], choice=dict(allow=True))

    def answer(**choice):
        pending = desk.client.get(consent).json().get("pending")
        if pending:
            user.shown.append(pending["scope"])
            reply = desk.client.post(consent, json=dict(picture=pending["picture"], request_id=pending["request_id"], **choice))
            assert reply.is_success and "grant" not in reply.json()
        return bool(pending)

    def sleep(seconds):
        clock.now += seconds
        answer(**user.choice)

    clock.sleep = sleep
    return Server(client, picture), user, answer, consent


def test_real_requests_from_look_to_revision(desk, picture, live):
    server, user, answer, consent = live
    listing(server)
    assert "pending" not in desk.client.get(consent).json()
    for _ in range(2):
        assert not call(server, "studio_look")["isError"]
    assert user.shown == ["frames"]

    def propose():
        result = sheet(server, dict(CUE, seed=1), dict(CUE, id="b", at_s=2., seed=2),
                       picture=desk.p.reference["artifact"], revision=stamp(desk))
        assert not result["isError"], text(result)
        return json.loads(text(result))

    proposal = propose()
    assert proposal["reviewable"] and user.shown == ["frames"]
    render(desk, picture, proposal["id"])
    user.choice = dict(allow=True, include_audio=True)
    heard = call(server, "studio_listen", proposal=proposal["id"], start_s=0., end_s=3.)
    assert not heard["isError"], text(heard)
    assert heard["content"][1]["type"] == "audio"
    revised = revise(server, proposal=proposal["id"], remove=["b"])
    assert not revised["isError"], text(revised)
    assert user.shown == ["frames", "audio"]
    user.choice = dict(allow=True, include_cues=True)
    cues = call(server, "studio_read_cues")
    assert not cues["isError"], text(cues)
    assert user.shown == ["frames", "audio", "cues"]
    assert desk.client.post(consent, json=dict(picture=desk.p.reference["artifact"], allow=False)).is_success
    assert "reviewable" not in propose()  # revoked, so an ordinary proposal
    user.choice = dict(allow=False)
    for _ in range(2):
        assert "did not allow" in text(call(server, "studio_look"))
    assert user.shown[3:] == ["frames"]


def test_a_real_request_can_be_answered_after_the_call_gave_up(live, monkeypatch):
    server, user, answer, consent = live
    monkeypatch.setattr(mcp_actions, "ACCESS_S", 0)
    assert "call this tool again" in text(call(server, "studio_look"))
    assert answer(allow=True)
    assert not call(server, "studio_look")["isError"]
    assert user.shown == ["frames"]


def test_a_second_client_takes_over_only_when_the_user_confirms(live, desk, picture, monkeypatch):
    server, user, answer, consent = live
    user.choice = dict(allow=True, include_cues=True, include_audio=True)
    assert not call(server, "studio_look")["isError"]
    old = desk.service.video_access.active[desk.p.id].secret
    proposal = json.loads(text(sheet(server, dict(CUE, seed=1), picture=desk.p.reference["artifact"], revision=stamp(desk))))
    monkeypatch.setattr(mcp_actions, "ACCESS_S", 0)
    other = Server(server.studio, picture)
    assert "call this tool again" in text(call(other, "studio_look"))
    state = desk.client.get(consent).json()
    assert state["pending"]["replacing"] is True and state["pending"]["scope"] == "frames"
    for tool in ("studio_look", "studio_read_cues"):
        assert not call(server, tool)["isError"]  # the first client works until the user confirms
    assert answer(allow=True)
    assert not call(other, "studio_look")["isError"]
    grant = desk.service.video_access.active[desk.p.id]
    assert grant.secret != old and not grant.include_cues and not grant.include_audio
    # The first client's preview ended with its grant, and does not ask to take the video back.
    assert "submit a new" in text(call(server, "studio_listen", proposal=proposal["id"], start_s=0., end_s=2.))
    assert "pending" not in desk.client.get(consent).json()


def test_an_ended_launcher_grant_asks_in_the_real_studio(live, desk, monkeypatch):
    server, user, answer, consent = live
    choice = dict(picture=desk.p.reference["artifact"], allow=True)
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", desk.client.post(consent, json=choice).json()["grant"])
    assert not call(server, "studio_look")["isError"] and not user.shown
    assert desk.client.post(consent, json=dict(choice, allow=False)).is_success
    result = sheet(server, dict(CUE, seed=1), picture=choice["picture"], revision=stamp(desk))
    assert not result["isError"] and not user.shown
    assert not call(server, "studio_look")["isError"] and user.shown == ["frames"]
    # A fresh launcher grant is used again without a restart.
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", desk.client.post(consent, json=choice).json()["grant"])
    assert not call(server, "studio_look")["isError"] and user.shown == ["frames"]
