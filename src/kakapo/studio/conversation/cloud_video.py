"""One deliberate picture-sharing decision, bound to one saved project, range and connected chat."""
from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException, Request, Response
from pydantic import Field, StrictBool

from kakapo import cancellation
from kakapo.project.model import ProjectError

from . import Context, cloud, dialogue, preview, sessions, video_sound
from .actions_api import Proposal, _catalog, _resolve, _validate
from .director import Director
from .planning import Caller


class RequestFrames(video_sound.Watch):
    context: Context
    session: sessions.SessionChoice | None = None
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=256)
    accepted: StrictBool
    picture: str = Field(min_length=1, max_length=160)
    revision: str = Field(min_length=1, max_length=128)


@dataclass(frozen=True)
class _Analysis:
    # Only a retained local render callback sees this object. No credential is
    # ever a tool argument, a part of project history, or input to a model.
    grant: object = field(repr=False)
    service: object = field(repr=False)
    ctx: dict
    consent: RequestFrames

    @property
    def label(self):
        return f"{cloud.PROVIDERS[self.consent.provider]} · {self.consent.model}"

    def check(self, project):
        grant, body = self.grant, self.consent
        grant.check()
        if (not body.accepted or body.provider != grant.provider or body.model != grant.model
                or grant.document != sessions.document(self.ctx) or (body.session or "new") != (grant.session or "new")):
            raise cloud.Paused("Confirm picture access for this project and the selected cloud chat.")
        if (not project or project.policy != "personal" or project.id != self.ctx.get("project")
                or (project.reference or {}).get("artifact") != body.picture or preview.fingerprint(project) != body.revision):
            raise cloud.Paused("The project or picture changed. Review it before sharing frames.")
        cloud._policy(self.service, self.ctx)

    def plan(self, store, project, brief, start, end, cancel, *, guidance):
        from kakapo.studio import video_vision

        from . import cloud_vision

        grant = self.grant
        if not grant.lock.acquire(blocking=False):
            raise ProjectError("The cloud chat is busy. Wait for its current request to finish.")
        try:
            self.check(store.load(project.id))
            body = self.consent
            if brief != body.brief or (start, end) != video_sound.window(project, body.model_dump(exclude_none=True)):
                raise ProjectError("Review the selected picture range and instructions again.")
            with cancellation.using(cancel), grant.running():
                see = cloud_vision.bind(grant, self.service, self.ctx, accepted=body.accepted,
                                        picture=body.picture, revision=body.revision, provider=body.provider,
                                        model=body.model, start_s=start, end_s=end)
                return video_vision.plan(store, project, brief, start, end, cancel, guidance=guidance, remote=see)
        except cloud.Paused as exc:
            raise ProjectError(str(exc)) from None
        finally:
            grant.lock.release()


def mount(router, service, connections):
    @router.post("/cloud/video/send")
    def offer(body: RequestFrames, request: Request, response: Response):
        from kakapo.studio import video_vision

        response.headers["Cache-Control"] = "no-store"
        with connections.access(request) as grant:
            step = body.model_dump(include=set(video_sound.Watch.model_fields), exclude_none=True)
            proposal = Proposal(context=body.context, message=body.brief, steps=[dict(op="sound_for_picture", **step)])
            ctx, project, scope = _resolve(service, proposal)
            if (ctx.get("workspace") != "timeline" or not ctx.get("project")
                    or any(ctx.get(k) for k in ("clip", "book", "voice", "direct", "dirty", "reviewSession"))):
                raise HTTPException(409, "Choose a saved video project on the timeline with no clip selected.")
            analysis = _Analysis(grant, service, ctx, body)
            analysis.check(project)
            planner = _catalog(service, ctx, project)
            plan, _ = _validate(planner, proposal, ctx)
            chat = dialogue.Dialogue(service, Director(project), ctx, project, None, body.brief, "preview", caller=Caller.FORM)
            if chat.failed:
                raise HTTPException(409, "Reopen the saved project before previewing.")
            chat.planner = planner
            try:
                start, end = video_sound.window(project, step)
                if end - start > video_vision.MAX_SPAN_S:
                    raise ProjectError("Choose a shorter video range.")
                card = video_sound.watch(chat, plan.steps, analysis=analysis)
            except ProjectError as exc:
                raise HTTPException(409, str(exc)) from None
            if not card.get("render"):
                raise HTTPException(409, "Select a locally installed sound effects model before sharing frames.")
            return dict(service.present(chat, card, scope), cloudUsage=grant.usage())
