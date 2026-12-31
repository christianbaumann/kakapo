"""Vision uses grant budgets, scope and fixed wire adapters. Never contact a provider."""
import base64
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from kakapo import cancellation, cloud_inference, config
from kakapo.project.model import Project
from kakapo.studio.conversation import cloud, cloud_vision, preview
from tests.test_cloud_inference import KEY, anthropic, openai

OBSERVATION = dict(picture=1)
SCHEMA = dict(type="object", properties=dict(picture=dict(type="integer", enum=[0, 1])), required=["picture"], additionalProperties=False)
FRAME = dict(at_s=.5, id="private-handle", jpeg="YQ==")


@pytest.fixture
def picture(monkeypatch):
    state = SimpleNamespace(sent=[], output=OBSERVATION, operation=cloud_inference.REPORT)
    project = Project("private-id", "private-project", reference=dict(kind="video", name="private.mov", artifact="private-ref", duration_s=5.))
    ctx = dict(workspace="timeline", project=project.id)
    store = SimpleNamespace(load=lambda pid: project)
    service = SimpleNamespace(workflow=SimpleNamespace(plans=SimpleNamespace(store=store)))

    def setup(provider="openai", **limits):
        grant = cloud.Grant(provider, KEY, ["a-model"])
        grant.approve(service, cloud.Consent(model="a-model", accepted=True, context=ctx, **limits), ctx)
        grant.history.append("private-chat")
        state.grant = grant
        state.scope = dict(accepted=True, picture="private-ref", revision=preview.fingerprint(project), provider=grant.provider,
                           model=grant.model, start_s=0., end_s=2.)
        return grant

    def bind(**kwargs):
        return cloud_vision.bind(state.grant, service, ctx, **(state.scope | kwargs))

    def exchange(provider, key, method, path, body, deadline):
        assert key == KEY and method == "POST"
        assert "private" not in body.decode() and KEY not in body.decode()
        state.sent.append((provider, path, json.loads(body)))
        if provider == "openai":
            payload = openai(dict(type="function_call", name=state.operation, arguments=json.dumps(state.output)))
        else:
            payload = anthropic(dict(type="tool_use", name=state.operation, input=state.output), stop="tool_use")
        return 200, json.dumps(payload).encode()

    state.setup, state.bind, state.project = setup, bind, project
    monkeypatch.setattr(cloud_inference, "_exchange", exchange)
    monkeypatch.setattr(cloud_vision, "_thumbnails", lambda frames: [f["jpeg"] for f in frames])
    return state


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_explicit_picture_scope_and_reservation(picture, provider):
    grant = picture.setup(provider, requests=1)
    with grant.lock, grant.running():
        see = picture.bind()
        assert see([FRAME], "Find the contact.", SCHEMA, 160) == OBSERVATION
        assert grant.calls == 1 and grant.tokens == 18
        assert grant.history == ["private-chat"]
        with pytest.raises(cloud.Paused, match="limit"):
            see([FRAME], "More", SCHEMA, 160)
    (_, path, body), = picture.sent
    assert body["model"] == "a-model"
    if provider == "openai":
        assert path == "/v1/responses" and not body["store"] and not body["parallel_tool_calls"]
        parts = body["input"][0]["content"]
        assert parts[0]["image_url"] == "data:image/jpeg;base64,YQ=="
        assert body["tools"][0]["parameters"] == SCHEMA
    else:
        assert path == "/v1/messages" and body["tool_choice"]["disable_parallel_tool_use"]
        parts = body["messages"][0]["content"]
        assert parts[0]["source"] == dict(type="base64", media_type="image/jpeg", data="YQ==")
        assert body["tools"][0]["input_schema"] == SCHEMA
    assert "0.5000s" in parts[1]["text"] and "Find the contact." in parts[1]["text"]
    assert body["tool_choice"]["name"] == cloud_inference.REPORT and len(body["tools"]) == 1


def test_no_text_only_grant_reuse_or_stale_projects(picture):
    grant = picture.setup()
    with pytest.raises(cloud.Paused):
        picture.bind()
    with grant.lock, grant.running():
        for fields in [dict(accepted=False), dict(accepted=1), dict(model="other"), dict(provider="other"),
                       dict(revision="old"), dict(picture="other"), dict(end_s=6)]:
            with pytest.raises(cloud.Paused):
                picture.bind(**fields)
        see = picture.bind()
        for frames, question in [([FRAME], "Describe /home/test/private.mp4"), ([dict(FRAME, at_s=2.)], "Check"),
                                 ([FRAME] * (cloud_vision.MAX_FRAMES + 1), "Check")]:
            with pytest.raises(cloud.Paused):
                see(frames, question, SCHEMA, 200)
    with grant.lock, grant.running():
        with pytest.raises(cloud.Paused):
            see([FRAME], "Old consent", SCHEMA, 200)
        see = picture.bind()
        picture.project.name = "changed"
        with pytest.raises(cloud.Paused):
            see([FRAME], "Changed", SCHEMA, 200)
    assert not picture.sent and grant.calls == 0


def test_per_call_budget_includes_images_and_text(picture):
    grant = picture.setup(tokens=1000)
    with grant.lock, grant.running():
        see = picture.bind()
        for frames, question in [([FRAME] * 2, "Check"), ([FRAME], "long" * 200)]:
            with pytest.raises(cloud.Paused, match="limit"):
                see(frames, question, SCHEMA, 160)
    assert not picture.sent and grant.tokens == 0


def test_revocation_in_flight_stops_the_picture_request(picture):
    grant = picture.setup()
    with grant.lock, pytest.raises(cancellation.Stopped), grant.running():
        see = picture.bind()
        grant.revoke()
        try:
            see([FRAME], "Inspect", SCHEMA, 160)
        except cloud.Paused:
            cancellation.checkpoint()
    assert not picture.sent


@pytest.mark.parametrize("report, operation", [(dict(picture=2), cloud_inference.REPORT), (dict(picture=True), cloud_inference.REPORT),
                                                (dict(picture=1, extra="private"), cloud_inference.REPORT), (OBSERVATION, "delete_media")])
def test_malformed_or_unexpected_report_counts_once(picture, report, operation):
    grant = picture.setup()
    picture.operation = operation
    picture.output = report
    with grant.lock, grant.running(), pytest.raises(cloud.Paused, match="valid picture"):
        picture.bind()([FRAME], "Check", SCHEMA, 200)
    assert len(picture.sent) == 1 and grant.tokens == 18


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_number_ranges_are_strict_on_the_wire_and_in_studio(picture, provider):
    schema = dict(type="object", properties=dict(amount=dict(type="number", minimum=-1, maximum=.5)),
                  required=["amount"], additionalProperties=False)
    grant = picture.setup(provider)
    with grant.lock, grant.running():
        picture.output = dict(amount=.25)
        assert picture.bind()([FRAME], "Check", schema, 160) == picture.output
    (_, _, body), = picture.sent
    tool = body["tools"][0]
    if provider == "openai":
        assert tool["strict"] and tool["parameters"] == schema
    else:
        assert tool["input_schema"] == schema
    for allowed in (-1, 0, .5):
        assert cloud_vision._matches(dict(amount=allowed), schema)
    for invalid in (-1.1, .501, True, False, "0", float("nan"), float("inf"), None):
        assert not cloud_vision._matches(dict(amount=invalid), schema)
    assert not cloud_vision._matches({}, schema)


def test_encoded_thumbnails_are_bounded_and_preserve_count():
    config.ensure_ffmpeg()
    if not shutil.which("ffmpeg"):
        pytest.skip("requires ffmpeg")
    jpeg = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:size=768x512", "-frames:v", "1",
                           "-c:v", "mjpeg", "-f", "image2pipe", "-"], capture_output=True, check=True).stdout
    frame = dict(FRAME, jpeg=base64.b64encode(jpeg).decode())
    images = cloud_vision._thumbnails([frame] * 15)
    assert len(images) == 15
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "image2pipe", "-i", "-", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, input=base64.b64decode(images[0]), check=True).stdout
    assert len(raw) == 384 * 256
