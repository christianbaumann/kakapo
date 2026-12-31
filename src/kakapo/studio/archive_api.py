"""A project as one file, over HTTP: make_router(workspace) gives

    GET  /api/projects/{id}/archive?takes=all|chosen   the .vsproj file, as a download named for the project
    GET  /api/projects/{id}/archive/summary?takes=...  what that file would hold, in numbers: {tracks, clips, takes, files,
                                                       bytes, video, revision}; the route above takes the revision as
                                                       `expected` and answers 409 when the project has changed since
    POST /api/projects/open-archive                    multipart `file`; answers the new project as GET /api/projects/{id}
    POST /api/projects/{id}/duplicate                  {name?}; answers the copy the same way

Errors are {"detail": "one plain sentence"} with a 4xx status."""
from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from kakapo import cancellation
from kakapo.project import archive
from kakapo.project.artifacts import ArtifactStore
from kakapo.project.store import ProjectStore
from kakapo.share_link import valid_address
from kakapo.studio.public_download import UploadRefused, fetch
from kakapo.studio.requests import body_of, project_call, while_connected
from kakapo.studio.timeline_plan import revision

LINK_LIMIT = 512 * 1024 * 1024


def make_router(workspace, store: ProjectStore | None = None) -> APIRouter:
    ws = Path(workspace).resolve()
    store = store or ProjectStore(ws, ArtifactStore(ws))
    artifacts = store.artifacts
    router = APIRouter()

    def tmp_root() -> Path:
        d = ws / "studio" / "tmp"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @router.get("/api/projects/{pid}/archive")
    def download(pid: str, takes: str = "all", expected: str | None = None):
        if takes not in ("all", "chosen"):
            raise HTTPException(400, "Takes must be all or chosen.")
        p = project_call(store.load, pid)
        if expected is not None and expected != revision(p.to_dict()):
            raise HTTPException(409, "The project changed. Request a new archive.")
        d = tempfile.mkdtemp(dir=tmp_root())
        out = os.path.join(d, "project" + archive.SUFFIX)
        try:
            project_call(archive.write_snapshot, p, store.workspace, artifacts, out, takes=takes)
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise
        # WebKit rewrites the Studio project suffix to .zip for application/zip.
        # Preserve the user-visible project name and avoid automatic archive expansion.
        return FileResponse(out, media_type="application/octet-stream", filename=archive.archive_name(p.name),
                            headers={"X-Content-Type-Options": "nosniff"},
                            background=BackgroundTask(shutil.rmtree, d, ignore_errors=True))

    @router.get("/api/projects/{pid}/archive/summary")
    def summary(pid: str, response: Response, takes: str = "all"):
        p = project_call(store.load, pid)
        seen = revision(p.to_dict())
        response.headers["Cache-Control"] = "no-store"
        return {**project_call(archive.summary, p, artifacts, takes=takes), "revision": seen}

    @router.post("/api/projects/open-archive")
    def open_archive(file: UploadFile | None = File(None)):
        if file is None:
            raise HTTPException(400, "Choose an archive to open.")
        with tempfile.TemporaryDirectory(dir=tmp_root()) as d:
            src = os.path.join(d, "upload" + archive.SUFFIX)
            with open(src, "wb") as f:
                shutil.copyfileobj(file.file, f)
            pid = project_call(archive.read, src, store, artifacts)
        return store.view(store.load(pid))

    def import_link(url):
        with tempfile.TemporaryDirectory(dir=tmp_root()) as d:
            src = Path(d) / ("shared" + archive.SUFFIX)
            try:
                with src.open("wb") as stream:
                    fetch(url, LINK_LIMIT, time.monotonic() + 180, destination=stream)
            except UploadRefused as ex:
                raise HTTPException(ex.status, str(ex)) from None
            cancellation.checkpoint()
            pid = project_call(archive.read, str(src), store, artifacts, max_entry=LINK_LIMIT,
                               max_total=2 * LINK_LIMIT, max_metadata=archive.MAX_JSON)
        return store.view(store.load(pid))

    @router.post("/api/projects/open-shared")
    async def open_shared(request: Request):
        from .conversation import _local_only

        _local_only(request, "Open shared projects on this computer.")
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "Send a project link as JSON.")
        url = (await body_of(request)).get("url")
        if not valid_address(url):
            raise HTTPException(400, "Use a direct public HTTPS link to a .vsproj file.")
        return await while_connected(request, import_link, url)

    @router.post("/api/projects/{pid}/duplicate")
    async def duplicate(pid: str, request: Request):
        body = await body_of(request)
        name = body.get("name")
        if name is not None and not isinstance(name, str):
            raise HTTPException(400, "A project's name must be text.")
        new = await run_in_threadpool(project_call, archive.duplicate, pid, store, name or None)
        return store.view(store.load(new))

    router.store = store
    return router
