"""Local skill inspection, import and review. Only the reviewed Markdown is portable."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from kakapo.studio.conversation import _local_only, skills


class SkillChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["import", "enable", "disable", "remove"]
    markdown: str | None = Field(None, max_length=skills.MAX_FILE)
    id: str | None = Field(None, min_length=1, max_length=512)
    revision: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


def _local(request: Request, response: Response):
    _local_only(request, "Manage skills on the computer running Kakapo.")
    response.headers["Cache-Control"] = "no-store"


def mount(app, studio):
    router = APIRouter(dependencies=[Depends(_local)])

    def view(change=None):
        try:
            result = {}
            if change:
                result["id"] = skills.update(studio, change.action, markdown=change.markdown, skill_id=change.id, revision=change.revision)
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

    app.include_router(router)
