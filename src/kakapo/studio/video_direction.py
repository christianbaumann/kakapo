"""Portable sound direction, independent of project internals and artifact paths."""
from __future__ import annotations

import math

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError

from kakapo.project.model import ProjectError

from .conversation import _local_only, preview, video_render, video_sound, video_sync
from .conversation.actions_api import Discovery
from .requests import project_call


class ReadCues(Discovery):
    grant: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=32, ge=1, le=64)


def _facts(row):
    # An imported archive can contain arbitrary extra fields. Do not project those onto an agent.
    raw = row.get("provenance")
    if not isinstance(raw, dict):
        return {}
    out = {k: raw[k] for k in ("plugin_id", "plugin_version", "options_fingerprint")
           if isinstance(raw.get(k), str) and len(raw[k]) <= 160 and all(c.isalnum() or c in ".-_" for c in raw[k])}
    for k in ("primary_seed", "source_duration_s", "attack_s", "peak_s"):
        v = raw.get(k)
        if type(v) in (int, float) and 0 <= v <= 2147483647 and math.isfinite(v):
            out[k] = v
    seeds = raw.get("seeds")
    if isinstance(seeds, list) and len(seeds) <= 3 and all(type(i) is int and 0 <= i <= 2147483647 for i in seeds):
        out["seeds"] = seeds
    return out


def read(project, offset=0, limit=None):
    picture = video_sound.reference(project)["artifact"]
    cues, notes = [], []
    for track in project.tracks:
        sheet = video_render._sheet(track, picture)
        if not sheet:
            continue
        if not isinstance(sheet.get("cues"), list) or not all(isinstance(row, dict) for row in sheet["cues"]):
            raise ProjectError("Invalid saved video cues.")
        for row in sheet["cues"]:
            try:
                # A replay is a user direction. Evidence handles never outlive the analysis grant.
                data = {k: row[k] for k in video_sound.Direction.model_fields if k in row}
                data["basis"] = "requested"
                data["within_s"] = min(.25, float(data.get("within_s", .08)))
                cue = video_sound.Marker.model_validate(data).model_dump(exclude_none=True)
            except (ValidationError, ValueError, TypeError, OverflowError):
                raise ProjectError("Invalid saved video cue parameters.") from None
            ids = row.get("clips")
            valid = (isinstance(ids, list) and 0 < len(ids) <= video_sync.MAX_CLIPS
                     and all(isinstance(i, str) and i in track.clips and i in project.clips for i in ids)
                     and row.get("revision") == video_render._signature(project, ids))
            notes.append(dict(id=cue["id"], modified=not valid, **_facts(row)))
            cues.append(cue)
    if limit is None:
        if len(cues) > video_sync.MAX_CLIPS:
            raise ProjectError("This direction exceeds the size of one preview. Read it in sections via MCP.")
        return dict(picture=picture, cues=cues)
    section = slice(offset, offset + limit)
    return dict(picture=picture, revision=preview.fingerprint(project), cues=cues[section], sources=notes[section],
                total=len(cues), next_offset=offset + limit if offset + limit < len(cues) else None)


def mount(router, access, load):
    @router.get("/api/projects/{pid}/video/direction")
    def download(pid: str, request: Request):
        _local_only(request, "Download direction from this computer.")
        return JSONResponse(project_call(read, load(pid)), headers={
            "Content-Disposition": 'attachment; filename="Direction.json"', "Cache-Control": "no-store"})

    @router.post("/api/actions/video/cues")
    def inspect(body: ReadCues, request: Request, response: Response):
        _local_only(request, "Read video direction from this computer.")
        response.headers["Cache-Control"] = "no-store"
        ctx = body.context.editor()
        if (not body.external or ctx.get("workspace") != "timeline" or not ctx.get("project")
                or any(ctx.get(k) for k in ("clip", "book", "chapter", "voice", "direct"))):
            raise HTTPException(403, "Select the video timeline with no clip selected.")
        p = load(ctx["project"])
        access.authorize(p, body.grant, cues=True)
        result = project_call(read, p, body.offset, body.limit)
        access.authorize(load(p.id), body.grant, cues=True)
        return result
