"""One reviewed passage per foreground direction request, isolated from ordinary chat and jobs."""
import secrets
import time
from typing import Literal

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from kakapo import cancellation
from kakapo.studio import scene_plans_api as scenes
from kakapo.studio import scene_production as production
from kakapo.studio.timeline_plan import revision

from . import Context, sessions, skills
from .cloud import Paused, _policy
from .cloud_cast import Casting


class Review(scenes.Generate):
    context: Context
    role: Literal["casting", "scene"]
    staged: Literal[False] = False


class Send(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: str = Field(min_length=1, max_length=100)
    accepted: StrictBool


def _selection(service, grant, body):
    ctx = body.context.editor()
    if (not grant.model or grant.document != sessions.document(ctx) or ctx.get("workspace") != "script"
            or ctx.get("project") or not ctx.get("book") or not ctx.get("chapter") or ctx.get("enhance") == "book"):
        raise Paused("Open the saved script in this cloud chat.")
    _policy(service, ctx)
    lines, project = scenes.chapter_snapshot(service.workflow, ctx["book"], ctx["chapter"], body.revision)
    source, ids = scenes.passage(lines, project, body, allow_planned=body.role == "casting")
    skill = skills.resolve(service, body.skill_id, body.skill_revision)
    return ctx, project, source, ids, skill


def _prepare(service, grant, body):
    ctx, project, source, ids, skill = _selection(service, grant, body)
    if body.role == "casting":
        proposal = Casting(skill, body.brief, source)
    else:
        from kakapo.language import resolve
        from kakapo.studio import cloud_scene, scene_direction

        from .dialogue import sound_language

        # Model-facing line numbers have no connection to Studio's internal IDs.
        timing, limits = production.planning_context(service.workflow.plans, project, ids)
        numbered = [dict(line, id=str(i)) for i, line in enumerate(source, 1)]
        clock = {str(i): timing[key] for i, key in enumerate(ids, 1) if key in timing}
        language = resolve(" ".join(line["text"] for line in source), default="und")
        renderer = sound_language(service.workflow.plans, project, language)
        proposal = cloud_scene.prepare(skill, body.brief, numbered, timing=clock, max_cue_s=limits,
                                       controls=scene_direction.controls(service.workflow.engine),
                                       sound_language=renderer if renderer != language else None)
    _, needed = grant.estimate(proposal.messages, proposal.tools)
    origin = dict(provider=grant.provider, model=grant.model, role=body.role)
    # No cached answers. Bind the review to this exact outbound message, schema, role and usage estimate.
    identity = revision([origin, grant.session, body.model_dump(), source, proposal.messages, proposal.tools, needed])
    return ctx, source, proposal, needed, origin, identity


def _restore(plan, source):
    lookup = {str(i): line["id"] for i, line in enumerate(source, 1)}
    for row in plan["directions"] + plan["cues"]:
        for key in ("line_id", "through_line_id"):
            if key in row:
                row[key] = lookup[row[key]]
    return production.validate(plan, source)


def mount(router, service, connections):
    @router.post("/cloud/direction/review")
    def review(body: Review, request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with connections.access(request) as grant, scenes._errors():
            grant.pending_direction = None
            _, source, _, needed, origin, identity = _prepare(service, grant, body)
            token = secrets.token_urlsafe(24)
            grant.pending_direction = token, time.monotonic() + 300, body, identity
            return dict(token=token, lines=source, reserved=needed, cloudUsage=grant.usage(), **origin)

    @router.post("/cloud/direction/send")
    def send(approval: Send, request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        stopped = "Stopped. No draft was saved. The provider may still charge for this request."
        with connections.access(request) as grant, scenes._errors(stopped=stopped), grant.running():
            pending, grant.pending_direction = grant.pending_direction, None
            if not pending or not approval.accepted or pending[0] != approval.token or time.monotonic() >= pending[1]:
                raise Paused("Review this passage again before sharing it.")
            _, _, body, reviewed = pending
            ctx, source, proposal, _, origin, identity = _prepare(service, grant, body)
            if identity != reviewed:
                raise Paused("The request changed. Review it again.")
            message = grant.generate(service, ctx, proposal.messages, proposal.tools)
            try:
                result = proposal.parse(message)
            except ValueError as exc:
                raise Paused(f"{exc} The request counted toward usage. No retry was made.") from None
            if _selection(service, grant, body)[2] != source:
                raise Paused("The passage changed. Reopen the scene plan.")
            grant.check()
            cancellation.checkpoint()
            if body.role == "casting":
                return dict(cast=result, cloudUsage=grant.usage())
            plan = _restore(result, source)
            scenes.save_draft(service, ctx["book"], ctx["chapter"], body, source, plan, direction=origin)
            return dict(key=source[0]["id"], cloudUsage=grant.usage())
