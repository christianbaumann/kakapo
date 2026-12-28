"""Local skill inspection, import and review. Only the reviewed Markdown is portable."""
from __future__ import annotations

from collections import OrderedDict
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from kakapo.studio import plugin_marketplace, plugin_upload
from kakapo.studio.conversation import _local_only, skills


class SkillPreview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=100)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SkillChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["import", "enable", "disable", "remove"]
    preview_token: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    markdown: str | None = Field(None, max_length=skills.MAX_FILE)
    id: str | None = Field(None, min_length=1, max_length=512)
    revision: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


def _local(request: Request, response: Response):
    _local_only(request, "Manage skills on the computer running Kakapo.")
    response.headers["Cache-Control"] = "no-store"


def mount(app, studio):
    router = APIRouter(dependencies=[Depends(_local)])

    # Keep only metadata, local to this Studio. A caller cannot assert a publisher for arbitrary Markdown.
    previews = OrderedDict()
    lock = Lock()

    def view(change=None):
        try:
            result = {}
            if change:
                listing = None
                if change.preview_token:
                    with lock:
                        listing = previews.get(change.preview_token)
                    if not listing or change.action != "import":
                        raise HTTPException(409, "Review the skill again before importing.")
                result["id"] = skills.update(studio, change.action, markdown=change.markdown, skill_id=change.id,
                                             revision=change.revision, listing=listing)
            result["skills"] = skills.library(studio)
            return result
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, "Could not access the local skill library.") from exc

    @router.get("/api/skills")
    def list_skills():
        return view()

    @router.post("/api/skills")
    def change_skill(change: SkillChange):
        return view(change)

    @router.post("/api/skills/preview")
    def preview(choice: SkillPreview):
        try:
            item = plugin_marketplace.preview_skill(choice.id, choice.sha256)
            token = uuid4().hex
            with lock:
                previews[token] = item["listing"]
                if len(previews) > 64:
                    previews.popitem(last=False)
            return dict(item, token=token)
        except plugin_upload.UploadRefused as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    app.include_router(router)
