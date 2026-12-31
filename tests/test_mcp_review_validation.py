"""An agent learns which cue to correct, and never sees another value, path or raw Studio error."""
import copy
import io
import json
import random
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
from pydantic import ValidationError

from kakapo import action_schema, mcp_actions
from kakapo.mcp_server import Server, ToolError
from kakapo.mcp_server import Studio as Client
from kakapo.studio.conversation import agent, video_sound
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import act, stamp
from tests.test_conversation import desk as desk
from tests.test_mcp_actions import call, listing
from tests.test_video_review import render
from tests.test_video_sound_actions import picture as picture

CONTEXT = dict(workspace="timeline", project="p-abc123")
GENERIC = "Studio could not prepare this request. Check the selection and available actions in Studio."
SECRET = "/Users/private/recording.wav"
CUE = dict(id="a", at_s=1., sound="A light tap", basis="requested")


class Studio:
    """The published cue schema, with a scripted answer for everything else."""
    url = "http://127.0.0.1:8770"

    def __init__(self):
        self.sent = []
        self.error = None
        self.looks = dict(picture="film", revision="r1", duration_s=10., guidance="",
                          frames=[dict(id="f1", at_s=1., jpeg="QUJD"), dict(id="f8", at_s=8., jpeg="QUJD")])

    def request(self, method, path, body):
        if path.endswith("/list"):
            return dict(actions=[dict(id="video_sound", description="Place cues.", mode="alone", external=True,
                                      parameters=agent.parameters(video_sound.Sheet))])
        if self.error:
            raise ToolError(self.error)
        if path.endswith("/look"):
            return copy.deepcopy(self.looks)
        self.sent.append((path.removeprefix("/api/actions/"), body))
        return dict(status="pending", id="next-1", reviewable=True)


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "grant-secret")
    studio = Studio()
    return studio, Server(studio, CONTEXT)


def text(result):
    return result["content"][0]["text"]


def sheet(server, *cues, **args):
    return call(server, "studio_video_sound", **{**dict(message="Add sound", picture="film", revision="r1", cues=list(cues)), **args})


def revise(server, **args):
    return call(server, "studio_revise_sound", **{**dict(proposal="p1", critique="Too loud"), **args})


@pytest.mark.parametrize("patch, reason", [
    (dict(seen="A door"), "cues[1].seen needs a frame"),
    (dict(basis="visible"), "cues[1].frame is required when basis is visible"),
    (dict(frame="f1"), "cues[1].seen is required with a frame"),
    (dict(end_s=.5), "cues[1].end_s must be after at_s"),
    (dict(peak_s=1.), "cues[1].peak_s must lie between at_s and end_s"),
    (dict(peak_s=3., end_s=3.), "cues[1].peak_s must lie between at_s and end_s"),
    (dict(seed=1, take=1), "cues[1].take cannot be combined with seed"),
    (dict(highpass_hz=900, lowpass_hz=900), "cues[1].highpass_hz must be below lowpass_hz"),
    (dict(end_s=2., source_in_s=.1), "cues[1].source_in_s applies only to a hit"),
    (dict(end_s=2., duration_s=.1), "cues[1].duration_s applies only to a hit"),
    (dict(source_in_s=2., source_duration_s=2.), "cues[1].source_in_s must be below source_duration_s"),
    (dict(lane="a\nb"), "cues[1].lane must be printable text"),
    (dict(pan=2), "cues[1].pan must be at most 1"),
    (dict(duration_s=0), "cues[1].duration_s must be above 0"),
    (dict(take=1.), "cues[1].take must be an integer"),
    (dict(at_s=True), "cues[1].at_s must be a number"),
    (dict(at_s=float("nan")), "cues[1].at_s must be finite"),
    (dict(sound="  "), "cues[1].sound must not be empty"),
    (dict(sound="x" * 401), "cues[1].sound is limited to 400 characters"),
    (dict(basis="guess"), "cues[1].basis must be one of visible, implied, requested"),
    (dict(id="a"), "cues[1].id repeats cues[0].id"),
])
def test_reason_names_the_cue_and_field(fake, patch, reason):
    studio, server = fake
    result = sheet(server, CUE, {**CUE, "id": "b", **patch})
    assert result["isError"] and reason in text(result), text(result)
    assert "cues[0]." not in text(result).replace("repeats cues[0].id", "") and not studio.sent
    # The same rules hold for a complete cue added in a revision.
    added = revise(server, add=[CUE, {**CUE, "id": "b", **patch}])
    assert added["isError"] and reason.replace("cues[", "add[") in text(added)
    assert not studio.sent


def test_all_mistakes_at_once_within_a_bound(fake):
    studio, server = fake
    result = text(sheet(server, *[dict(CUE, id=f"c{i}", pan=9) for i in range(20)]))
    assert "cues[0].pan" in result and "cues[7].pan" in result and "cues[8]" not in result and "12 more" in result
    assert "cues must be an array" in text(sheet(server, cues=[]))
    assert "cues must be an array" in text(sheet(server, cues="a"))
    assert "cues[0] must be an object" in text(sheet(server, "a"))
    assert "revision is required" in text(call(server, "studio_video_sound", message="x", picture="film", cues=[CUE]))
    assert not studio.sent


def test_values_are_never_echoed(fake):
    studio, server = fake
    rows = [{**CUE, SECRET: 1}, {**CUE, "id": SECRET * 9}, {**CUE, "basis": SECRET}, {**CUE, "at_s": SECRET},
            {**CUE, "id": SECRET, "end_s": 0.5}, {**CUE, "id": SECRET}, {**CUE, "id": SECRET}]
    assert SECRET not in str(sheet(server, *rows))
    assert SECRET not in str(sheet(server, CUE, effects_model=dict(path=SECRET)))
    assert SECRET not in str(revise(server, proposal=SECRET, critique=SECRET * 99, changes=rows, add=rows, remove=[SECRET, SECRET, {SECRET: 1}]))
    assert not studio.sent


def test_frames_and_duration_are_checked_after_looking(fake):
    studio, server = fake
    visible = dict(CUE, basis="visible", seen="The hand lands")
    # Without a look here, only Studio can judge the frame.
    assert not sheet(server, dict(visible, frame="f8"))["isError"]
    assert not call(server, "studio_look")["isError"]
    assert "cues[0].frame is further than within_s" in text(sheet(server, dict(visible, frame="f8")))
    assert not sheet(server, dict(visible, frame="f1", at_s=1.08))["isError"]
    assert not sheet(server, dict(visible, frame="f8", end_s=8.))["isError"]
    assert not sheet(server, dict(visible, frame="f8", basis="implied"))["isError"]
    assert not sheet(server, dict(visible, frame="from-another-client"))["isError"]
    assert "cues[0].at_s is outside" in text(sheet(server, dict(CUE, at_s=10.)))
    assert "cues[0].end_s is outside" in text(sheet(server, dict(CUE, end_s=10.5)))
    assert "cues[0].at_s is outside" in text(sheet(server, CUE, start_s=2., end_s=4.))
    assert "end_s must be after start_s" in text(sheet(server, CUE, start_s=4., end_s=4.))
    assert "add[0].at_s is outside" in text(revise(server, add=[dict(CUE, at_s=11.)]))
    # Another picture starts over, even where a frame ID is reused.
    assert not sheet(server, dict(visible, frame="f8", at_s=20.), picture="other")["isError"]
    studio.looks.update(picture="other", frames=[dict(id="f9", at_s=9., jpeg="QUJD")])
    call(server, "studio_look")
    assert not sheet(server, dict(visible, frame="f8"), picture="other")["isError"]


def test_a_look_without_a_picture_id_still_returns_frames(fake):
    studio, server = fake
    del studio.looks["picture"], studio.looks["duration_s"]
    assert not call(server, "studio_look")["isError"] and not call(server, "studio_look")["isError"]
    assert not sheet(server, CUE)["isError"]


def test_revision_forwards_only_the_given_edits(fake):
    studio, server = fake
    base = dict(proposal="p1", critique="Too loud")
    for edits in (dict(changes=[dict(id="a", level_db=-30)]), dict(add=[dict(CUE, id="n")]), dict(remove=["b"]),
                  dict(changes=[dict(id="a", take=None, seed=4)], add=[dict(CUE, id="n")], remove=["b", "c"])):
        assert not revise(server, **edits)["isError"]
        endpoint, body = studio.sent[-1]
        assert endpoint == "video/revise"
        assert body == dict(context=CONTEXT, external=True, grant="grant-secret", **base, **edits)
    assert not revise(server, changes=[], add=[], remove=["b"])["isError"]
    assert not {"changes", "add"} & studio.sent[-1][1].keys()


@pytest.mark.parametrize("args, reason", [
    (dict(), "at least one edit in changes, add or remove"),
    (dict(changes=[], add=[], remove=[]), "at least one edit"),
    (dict(changes={}), "changes must be an array"),
    (dict(remove="a"), "remove must be an array"),
    (dict(add=None), "add must be an array"),
    (dict(changes=[dict(id="a")]), "changes[0] needs a field to change"),
    (dict(changes=[dict(pan=0)]), "changes[0].id is required"),
    (dict(changes=[dict(id="a", at_s=None)]), "changes[0].at_s must be a number"),
    (dict(changes=[dict(id="a", pan=0), dict(id="b", gain_db=45)]), "changes[1].gain_db must be at most 12"),
    (dict(changes=[dict(id="a", volume=1)]), "changes[0] has a field that is not published"),
    (dict(changes=[dict(id="a", seed=1, take=2)]), "changes[0].take cannot be combined with seed"),
    (dict(changes=[dict(id="a", at_s=2, end_s=1)]), "changes[0].end_s must be after at_s"),
    (dict(changes=[dict(id="a", pan=0), dict(id=" a", pan=1)]), "changes[1].id repeats changes[0].id"),
    (dict(changes=[dict(id="a", pan=0)], remove=["a"]), "remove[0] repeats changes[0].id"),
    (dict(add=[CUE], remove=["b", "a"]), "remove[1] repeats add[0].id"),
    (dict(add=[dict(id="n", at_s=1.)]), "add[0].sound is required"),
    (dict(remove=["b", "b"]), "remove[1] repeats remove[0]"),
    (dict(remove=[""]), "remove[0] must not be empty"),
    (dict(remove=[3]), "remove[0] must be a string"),
    (dict(critique=" ", remove=["b"]), "critique must not be empty"),
    (dict(critique="x" * 801, remove=["b"]), "critique is limited to 800"),
    (dict(proposal="../a", remove=["b"]), "proposal must be the ID"),
    (dict(remove=["b"], token="x"), "Give proposal and critique"),
])
def test_revision_reasons(fake, args, reason):
    studio, server = fake
    result = revise(server, **args)
    assert result["isError"] and reason in text(result), text(result)
    assert not studio.sent


def test_a_partial_change_leaves_the_rest_to_studio(fake):
    # These depend on the stored cue, which this client does not have.
    studio, server = fake
    for patch in (dict(peak_s=3.), dict(end_s=.1), dict(frame="f1"), dict(seen="A door"), dict(basis="visible"),
                  dict(highpass_hz=9000), dict(source_in_s=3.), dict(end_s=None, source_in_s=.1)):
        assert not revise(server, changes=[dict(id="a", **patch)])["isError"], patch
    assert len(studio.sent) == 8


def test_published_schemas(fake):
    _, server = fake
    tools = listing(server)
    schema = tools["studio_revise_sound"]["inputSchema"]
    assert schema["required"] == ["proposal", "critique"] and schema["additionalProperties"] is False
    props = schema["properties"]
    assert set(props) == {"proposal", "critique", "changes", "add", "remove"}
    marker = tools["studio_video_sound"]["inputSchema"]["properties"]["cues"]["items"]
    assert props["add"]["items"] == marker and "basis" in marker["required"]
    patch = props["changes"]["items"]
    assert patch["required"] == ["id"] and patch["additionalProperties"] is False
    assert patch["properties"].keys() == marker["properties"].keys()
    assert not any("default" in field for field in patch["properties"].values())
    assert patch["properties"]["seed"]["type"] == ["integer", "null"] and patch["properties"]["sound"]["type"] == "string"
    assert props["remove"]["items"]["type"] == "string"
    listen = tools["studio_listen"]["description"]
    assert "48 loudest" in listen and "clips_playing" in listen
    assert "over_others_db" in listen and "selected cues" in listen


def test_only_fixed_studio_reasons_pass(fake):
    studio, server = fake
    studio.error = "The video or project has changed. Review the picture again."
    assert "studio_look" in text(sheet(server, CUE))
    for private in (studio.error + " " + SECRET, SECRET, f"Cue {SECRET} requests a longer take", "", '{"detail": "' + SECRET + '"}'):
        studio.error = private or " "
        assert text(sheet(server, CUE)) == GENERIC
        assert text(revise(server, remove=["b"])) == GENERIC


def test_mapped_sentences_exist_in_studio():
    # A reworded backend error would silently fall back to the generic answer.
    root = Path(mcp_actions.__file__).parent
    source = "".join(p.read_text(encoding="utf-8") for p in (root / "studio").rglob("*.py"))
    assert not [sentence for sentence in mcp_actions.REASONS if json.dumps(sentence) not in source]


def test_client_never_refuses_what_studio_accepts():
    """Random cues against Studio's own model: the client must agree on every verdict, not only on examples."""
    schema = action_schema.data_schema("video_sound", agent.parameters(video_sound.Sheet))["properties"]["cues"]["items"]
    rng = random.Random(5)
    numbers = [None, -1, 0, 0., .1, .25, .5, 1, 1., 2, 3, 15, 15.5, 200, 22000, -60, True, "1", float("inf")]
    pools = dict(id=["a", " a ", "", " ", "x" * 81, "x" * 80 + " ", 3], sound=["Tap", " ", "x" * 401], name=["Tap", "", None],
                 basis=["visible", "implied", "requested", "Visible", None], frame=["f", "", None], seen=["s", " ", None],
                 lane=["steps", " steps\n", "a\tb", " "])
    good = dict(id="a", at_s=1., sound="Tap", basis="requested")
    verdicts = {True: 0, False: 0}
    for _ in range(12000):
        cue = dict(good)
        for key in rng.sample(sorted(schema["properties"]), rng.randint(1, 4)):
            cue[key] = rng.choice(pools.get(key, numbers))
        if rng.random() < .05:
            cue.pop(rng.choice(sorted(good)), None)
        try:
            video_sound.Marker.model_validate(cue)
            valid = True
        except ValidationError:
            valid = False
        reasons = mcp_actions._record(cue, schema, "c") or mcp_actions._conflicts(cue, "c")
        if valid and "source_in_s" in cue and cue["source_in_s"] >= cue.get("source_duration_s", 99):
            valid = False  # Studio refuses this trim later, when it prepares the render
        assert valid == (not reasons), (cue, reasons)
        verdicts[valid] += 1
    assert min(verdicts.values()) > 1000, verdicts


def test_client_module_is_standard_library():
    # The launcher runs without Studio's own dependencies.
    code = ("import sys; import kakapo.mcp_server; "
            "print(sorted({m.split('.')[0] for m in sys.modules} - set(sys.stdlib_module_names) - {'kakapo', '__main__'}))")
    baseline = subprocess.run([sys.executable, "-c", code.replace("import kakapo.mcp_server; ", "")], capture_output=True, text=True, check=True)
    loaded = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert loaded.stdout == baseline.stdout


# ---------------------------------------------------------------- against the real routes

class Opener:
    """Carry the real client's requests, status codes and error bodies to the application under test."""

    def __init__(self, client):
        self.client = client

    def open(self, req, timeout=None):
        path = req.full_url.split("8770", 1)[1]
        r = self.client.request(req.get_method(), path, content=req.data, headers={"content-type": "application/json"})
        if not r.is_success:
            raise urllib.error.HTTPError(req.full_url, r.status_code, "refused", {}, io.BytesIO(r.content))
        return io.BytesIO(r.content)


@pytest.fixture
def live(desk, sfx, picture, monkeypatch):
    client = Client("http://127.0.0.1:8770")
    client.opener = client.local = Opener(desk.client)
    token = desk.client.post(f"/api/projects/{desk.p.id}/video/consent",
                             json=dict(picture=desk.p.reference["artifact"], allow=True, include_audio=True)).json()["grant"]
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", token)
    server = Server(client, picture)

    def propose(*cues, **args):
        return sheet(server, *cues, **{**dict(picture=desk.p.reference["artifact"], revision=stamp(desk)), **args})

    return server, propose


def test_real_reasons_reach_the_agent(desk, picture, live, monkeypatch):
    server, propose = live
    assert "Call studio_look again" in text(propose(CUE, revision="stale"))
    cited = dict(CUE, basis="visible", frame="unknown", seen="A hand")
    assert "does not belong to the current grant" in text(propose(cited))
    assert "outside the video" in text(propose(dict(CUE, at_s=400.)))
    done = propose(CUE, dict(CUE, id="b", at_s=2.))
    assert not done["isError"], text(done)
    key = json.loads(text(done))["id"]
    assert "render this proposal" in text(revise(server, proposal=key, remove=["b"]))
    render(desk, picture, key)
    args = dict(proposal=key, audio=False)
    assert "up to 12 seconds" in text(call(server, "studio_listen", **args, start_s=0., end_s=400.))
    assert "generated in this proposal" in text(call(server, "studio_listen", **args, start_s=0., end_s=2., cue_ids=["zz"]))
    assert "No reviewable proposal" in text(call(server, "studio_listen", proposal="gone", start_s=0., end_s=2.))
    for edits, reason in ((dict(changes=[dict(id="zz", pan=0)]), "Change each cue generated"), (dict(remove=["zz"]), "Remove only cues"),
                          (dict(add=[CUE]), "Choose a new one"), (dict(remove=["a", "b"]), "removes every cue"),
                          (dict(changes=[dict(id="a", end_s=.5)]), "conflicting fields")):
        result = revise(server, proposal=key, **edits)
        assert result["isError"] and reason in text(result), (edits, text(result))
    monkeypatch.setenv("KAKAPO_VIDEO_GRANT", "expired")
    ordinary = propose(CUE)  # a proposal needs no access, and never asks for it
    assert not ordinary["isError"] and "reviewable" not in json.loads(text(ordinary))


def test_real_revision_adds_removes_and_changes(desk, picture, live):
    server, propose = live
    before = stamp(desk)
    key = json.loads(text(propose(dict(CUE, seed=1), dict(CUE, id="b", at_s=2., seed=2))))["id"]
    render(desk, picture, key)
    result = revise(server, proposal=key, changes=[dict(id="a", level_db=-30.)], remove=["b"],
                    add=[dict(CUE, id="n", at_s=3., seed=3)])
    assert not result["isError"], text(result)
    draft = render(desk, picture, json.loads(text(result))["id"])
    assert {cue["id"] for cue in draft["video"]["cues"]} == {"a", "n"} and stamp(desk) == before
    act(desk, draft)
    assert stamp(desk) != before
