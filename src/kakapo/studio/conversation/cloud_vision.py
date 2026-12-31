"""One foreground picture operation on an active, explicitly approved cloud connection.

The host supplies its own question, schema and decoded video frames. No tool
or caller may provide a file path, URL, model credential or arbitrary image.
"""
import base64
import json
import math
import subprocess

from kakapo import cancellation, cloud_inference, config
from kakapo.project import video
from kakapo.project.model import ProjectError
from kakapo.studio import video_vision

from . import preview, sessions
from .cloud import Paused
from .cloud_text import has_local_path

MAX_CALLS = video_vision.cloud_limits()["max_calls"]
MAX_FRAMES = video_vision.FRAMES_PER_WINDOW
MAX_SIDE = 384
CHANGED = "The picture, selection or cloud connection changed. Review the picture again before sharing it."
INVALID = "The cloud model did not return a valid picture report. No automatic retry."


def _thumbnails(frames):
    """Decode the host's JPEGs and encode only resized pixels, stripping metadata."""
    config.ensure_ffmpeg()
    size = f"scale={MAX_SIDE}:{MAX_SIDE}:force_original_aspect_ratio=decrease"
    try:
        raw = b"".join(base64.b64decode(f["jpeg"], validate=True) for f in frames)
        command = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "pipe", "-f", "image2pipe",
                   "-c:v", "mjpeg", "-i", "pipe:0", "-map_metadata", "-1", "-frames:v", str(len(frames)),
                   "-vf", size, "-c:v", "mjpeg", "-q:v", "6", "-f", "image2pipe", "pipe:1"]
        result = subprocess.run(command, input=raw, capture_output=True, timeout=20, check=True)
        images = result.stdout.split(b"\xff\xd9")
        if len(images) != len(frames) + 1 or images[-1] or not all(i.startswith(b"\xff\xd8") for i in images[:-1]):
            raise ValueError
        return [base64.b64encode(i + b"\xff\xd9").decode("ascii") for i in images[:-1]]
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Paused("Studio could not prepare the selected pictures. Nothing was sent for this step.") from None


def _matches(value, schema):
    """The closed object, array and scalar subset used for picture questions."""
    kind = schema["type"]
    if kind == "object":
        props = schema["properties"]
        return isinstance(value, dict) and value.keys() == props.keys() and all(_matches(value[key], field) for key, field in props.items())
    if kind == "array":
        return isinstance(value, list) and len(value) <= schema["maxItems"] and all(_matches(item, schema["items"]) for item in value)
    if "enum" in schema and value not in schema["enum"]:
        return False
    if kind in {"integer", "number"}:
        if type(value) is not int and not (kind == "number" and type(value) is float and math.isfinite(value)):
            return False
        return schema.get("minimum", -math.inf) <= value <= schema.get("maximum", math.inf)
    return kind == "string" and isinstance(value, str)


def _report(answer, schema):
    try:
        call, = answer["tool_calls"]
        function = call["function"]
        if function["name"] == cloud_inference.REPORT:
            data = json.loads(function["arguments"])
            if _matches(data, schema):
                return data
    except (KeyError, ValueError, TypeError, RecursionError):
        pass
    raise Paused(INVALID)


def bind(grant, service, ctx, *, accepted, picture, revision, provider, model, start_s, end_s):
    """Create a read-only, revocable see() valid only inside this grant.running() scope."""
    stop = grant.stop
    if accepted is not True or not stop or not grant.lock.locked():
        raise Paused("Confirm sharing selected video frames for this request.")
    store = service.workflow.plans.store
    remaining = MAX_CALLS

    def check():
        grant.check()
        if (grant.stop is not stop or cancellation.current() is not stop or not grant.lock.locked()
                or not grant.model or (grant.provider, grant.model) != (provider, model)
                or grant.document != sessions.document(ctx) or not ctx.get("project")):
            raise Paused(CHANGED)
        cancellation.checkpoint()
        try:
            project = store.load(ctx["project"])
        except (OSError, KeyError, ProjectError):
            raise Paused(CHANGED) from None
        ref = project.reference or {}
        if (project.policy != "personal" or ref.get("kind") != "video" or ref.get("artifact") != picture
                or not 0 <= start_s < end_s <= ref.get("duration_s", 0) or preview.fingerprint(project) != revision):
            raise Paused(CHANGED)

    check()

    def see(frames, question, schema, limit):
        nonlocal remaining
        check()
        if remaining <= 0 or not 1 <= len(frames) <= MAX_FRAMES:
            raise Paused("This preview reached its picture limit. Select a shorter range.")
        if has_local_path(question):
            raise Paused("Remove local file paths before using cloud picture analysis.")
        times = [frame["at_s"] for frame in frames]
        if any(not math.isfinite(t) or t < 0 or t >= end_s for t in times):
            raise Paused(CHANGED)
        if min(times) < start_s:
            # A VFR frame can begin before the selection and still be visible at its start.
            clock = video.picture(store.artifacts.path(picture))
            if not clock or min(times) != clock.at(clock.frame(start_s)):
                raise Paused(CHANGED)
        prompt = "Picture numbers and presentation times: " + ", ".join(f"{i}: {t:.4f}s" for i, t in enumerate(times, 1)) + ".\n" + question
        images = _thumbnails(frames)
        check()
        try:
            client = cloud_inference.completion(provider, model, grant.key)
            needed, send = client.picture(images, prompt, schema, limit)
        except cloud_inference.CloudError as error:
            raise Paused(str(error)) from None
        remaining -= 1
        answer = grant.send(service, ctx, needed, send)
        check()
        return _report(answer, schema)

    return see
