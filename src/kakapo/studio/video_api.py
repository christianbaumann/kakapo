"""Project-scoped picture access. A text or audio request never grants access to frames."""
from __future__ import annotations

import asyncio
import secrets
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock, Timer

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool

from kakapo import cancellation, marking
from kakapo.exports import safe_title
from kakapo.project.model import ProjectError
from kakapo.runtime import policy

from .conversation import _local_only, preview, skills, video_sound
from .conversation.actions_api import Discovery
from .conversation.planning import Args
from .requests import project_call

LIFETIME = 15 * 60
DOWNLOAD_S = 5 * 60  # how long a finished film waits for its download, or to be resumed


class Share(Args):
    picture: str = Field(min_length=1, max_length=160)
    allow: bool
    include_cues: StrictBool = False
    include_audio: StrictBool = False


class Sample(Discovery):
    grant: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")
    times_s: list[float] = Field(default_factory=list, max_length=24)


@dataclass
class Grant:
    picture: str
    expires: float
    include_cues: bool = False
    include_audio: bool = False
    reviews: dict = field(default_factory=dict, repr=False)
    secret: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    frames: dict[str, float] = field(default_factory=dict)


class Access:
    """One revocable bearer grant per project. Never saved to disk or sent to the model."""

    def __init__(self):
        self.lock = Lock()
        self.active = {}

    def _get(self, project):
        now = time.monotonic()
        self.active = {pid: g for pid, g in self.active.items() if g.expires > now}
        grant = self.active.get(project.id)
        if grant and (project.reference or {}).get("artifact") != grant.picture:
            self.active.pop(project.id)
            return None
        return grant

    def share(self, project, choice=None):
        with self.lock:
            grant = self._get(project)
            if choice:
                if choice.picture != video_sound.reference(project)["artifact"]:
                    raise ProjectError("The selected video changed.")
                if choice.allow:
                    grant = Grant(choice.picture, time.monotonic() + LIFETIME, include_cues=choice.include_cues,
                                  include_audio=choice.include_audio)
                    self.active[project.id] = grant
                    return dict(allow=True, include_cues=grant.include_cues, include_audio=grant.include_audio,
                                grant=grant.secret, expires_in=LIFETIME)
                self.active.pop(project.id, None)
                grant = None
            return dict(allow=bool(grant), include_cues=bool(grant and grant.include_cues),
                        include_audio=bool(grant and grant.include_audio),
                        expires_in=max(0, int(grant.expires - time.monotonic())) if grant else 0)

    def authorize(self, project, secret, frames=(), *, cues=False):
        with self.lock:
            grant = self._get(project)
            if not grant or not secrets.compare_digest(secret, grant.secret):
                raise HTTPException(403, "Authorize this client for the selected video in Studio.")
            if cues and not grant.include_cues:
                raise HTTPException(403, "Cue sharing requires separate permission in Studio.")
            if len(grant.frames) + len(frames) > 4096:
                raise HTTPException(429, "Review the frame sharing budget in Studio and renew access.")
            for item in frames:
                grant.frames[item["id"]] = item["at_s"]
            return grant

    def verify_frame(self, project, frame, *, cue=None):
        with self.lock:
            grant = self._get(project)
            if not grant or frame not in grant.frames:
                raise ProjectError("Review the cited frame with the current video grant.")
            if cue and cue["basis"] == "visible":
                t = grant.frames[frame]
                tolerance = cue.get("within_s", 0.)
                if not cue["at_s"] - tolerance <= t <= cue.get("end_s", cue["at_s"]) + tolerance:
                    raise ProjectError("The cited frame is outside the cue's timing window.")


async def _while_connected(request, work, *args):
    """work(*args) in a worker thread, stopped (kakapo.cancellation) when the client goes away."""
    stop = Event()

    async def watch():
        # Not request.is_disconnected(): behind an http middleware it never sees the client go.
        while (await request.receive())["type"] != "http.disconnect":
            pass
        stop.set()

    def run():
        with cancellation.using(stop):
            return work(*args)

    watcher = asyncio.create_task(watch())
    try:
        return await run_in_threadpool(run)
    except cancellation.Stopped:
        raise HTTPException(499, "The export was stopped.") from None  # nobody is left to read it
    finally:
        stop.set()  # the studio may be stopping with the work still going
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)


class _Film(FileResponse):
    """A file response that says when it is over, also when the client leaves halfway."""

    def __init__(self, path, over, **kwargs):
        super().__init__(path, **kwargs)
        self.over = over

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.over()


class _Downloads:
    """Finished films waiting for the browser's own download. Each is deleted DOWNLOAD_S after its last use, or when
    the same project is exported again; what is left goes when the studio stops (TemporaryDirectory's finalizer)."""

    def __init__(self):
        self.lock = Lock()
        self.films = {}

    def add(self, pid, folder, path, name):
        key = secrets.token_urlsafe(24)
        with self.lock:
            for old in [k for k, film in self.films.items() if film["pid"] == pid and not film["users"]]:
                self._drop(old)
            self.films[key] = dict(pid=pid, folder=folder, path=path, name=name, users=0)
            self._wait(key)
        return key

    def open(self, pid, key):
        with self.lock:
            film = self.films.get(key)
            if not film or film["pid"] != pid:
                raise HTTPException(404, "This download expired. Export the video again.")
            film["timer"].cancel()
            film["users"] += 1
            return film["path"], film["name"]

    def close(self, key):
        with self.lock:
            film = self.films[key]
            film["users"] -= 1
            if not film["users"]:
                self._wait(key)

    def _wait(self, key):
        timer = self.films[key]["timer"] = Timer(DOWNLOAD_S, self._expire, (key,))
        timer.daemon = True
        timer.start()

    def _expire(self, key):
        with self.lock:
            if key in self.films and not self.films[key]["users"]:
                self._drop(key)

    def _drop(self, key):
        film = self.films.pop(key)
        film["timer"].cancel()
        film["folder"].cleanup()


def mount(app, service):
    router = APIRouter()
    access = service.video_access = Access()
    downloads = _Downloads()
    base = "/api/projects/{pid}/video"

    def load(pid):
        return project_call(service.workflow.plans.store.load, pid)

    from . import video_direction
    video_direction.mount(router, access, load)

    @router.get(base + "/status")
    def status(pid: str):
        from . import video_vision
        project = load(pid)
        ref = project_call(video_sound.reference, project)
        executor = service.workflow.plans
        executor.refresh()
        ready = executor.ready()
        effects = [dict(id=p.id, name=p.name) for p in executor.candidates("sfx/1")
                   if p.id in ready and p.variant and not p.remote and p.variant.network != "run"]
        return dict(video_vision.status(project), cloud=video_vision.cloud_limits(), picture=ref["artifact"], revision=preview.fingerprint(project), effects=effects)

    @router.get(base + "/consent")
    def sharing(pid: str):
        return access.share(load(pid))

    @router.post(base + "/consent")
    def consent(pid: str, choice: Share, request: Request, response: Response):
        _local_only(request, "Share frames from the computer running Kakapo.")
        response.headers["Cache-Control"] = "no-store"
        return project_call(access.share, load(pid), choice)

    @router.post("/api/actions/video/look")
    def inspect(body: Sample, request: Request, response: Response):
        from kakapo.project import video

        _local_only(request, "Only a local authorized client can inspect the video.")
        response.headers["Cache-Control"] = "no-store"
        ctx = body.context.editor()
        if (not body.external or ctx.get("workspace") != "timeline" or not ctx.get("project")
                or any(ctx.get(k) for k in ("clip", "voice", "book", "chapter", "direct"))):
            raise HTTPException(403, "Select the video timeline with no clip selected.")
        project = load(ctx["project"])
        access.authorize(project, body.grant)
        ref = project_call(video_sound.reference, project)
        duration = ref["duration_s"]
        times = body.times_s or [duration * (i + .5) / 8 for i in range(8)]
        if not all(0 <= t < duration for t in times):
            raise HTTPException(422, "Use seconds within the video.")
        frames = project_call(video.look, service.workflow.plans.store, project, times)
        # A revoke or a replacement during decoding must take effect before disclosure.
        current = load(project.id)
        access.authorize(current, body.grant, frames)
        guide = skills.installed(service).get("sound-for-picture")
        return dict(picture=ref["artifact"], revision=preview.fingerprint(project), duration_s=duration,
                    frames=frames, guidance=guide.body if guide else "")

    def render(pid):
        """The licensed, marked film in a temporary folder of its own: (folder, path, project name)."""
        from kakapo.project import video

        project = load(pid)
        project_call(video_sound.reference, project)
        executor = service.workflow.plans
        plugins = executor.registry.plugins()
        report = project_call(policy.check_project, project, executor.store.artifacts, plugins=plugins)
        if not report["ok"]:
            raise HTTPException(409, "Review the project's export licence findings before exporting video.")
        summary = project_call(policy.summary, project, executor.store.artifacts, plugins=plugins)
        made = summary["models"] or any(source["origin"] != "imported" for source in summary["sources"])
        mark = marking.fields([m["plugin"] for m in summary["models"]], bool(summary["sources"])) if made else False
        folder = tempfile.TemporaryDirectory(prefix="studio-video-", ignore_cleanup_errors=True)
        try:
            path = Path(folder.name) / "mix.mp4"
            project_call(video.export_video, executor.store, project, path, mark=mark)
            cancellation.checkpoint()
            return folder, path, project.name
        except BaseException:
            folder.cleanup()
            raise

    @router.post(base + "/export")
    async def export(pid: str, request: Request):
        """The film itself, for a client that reads the response."""
        folder, path, _ = await _while_connected(request, render, pid)
        return _Film(path, folder.cleanup, media_type="video/mp4", filename="mix.mp4")

    @router.post(base + "/export/download")
    async def prepare_download(pid: str, request: Request):
        """{url, name} of the finished film, for the page: the browser saves it without holding it in memory."""
        folder, path, title = await _while_connected(request, render, pid)
        name = (safe_title(title) or "Project") + ".mp4"
        return dict(url=f"/api/projects/{pid}/video/export/download/{downloads.add(pid, folder, path, name)}", name=name)

    @router.get(base + "/export/download/{key}")
    def download(pid: str, key: str):
        path, name = downloads.open(pid, key)
        return _Film(path, lambda: downloads.close(key), media_type="video/mp4", filename=name,
                     headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    app.include_router(router)
