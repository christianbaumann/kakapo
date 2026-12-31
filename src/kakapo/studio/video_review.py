"""Grant-scoped audition of the agent's own generated effects, before Apply."""
from __future__ import annotations

import weakref
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response
from pydantic import Field, StrictBool

from kakapo.project.model import ProjectError

from .conversation import _local_only, preview, video_sound, video_sync
from .conversation.actions_api import Discovery, Proposal
from .requests import project_call

MAX_REVIEWS = 8
MAX_SECONDS = 12


class Submit(Proposal):
    grant: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_-]+$", repr=False)


class ReviewRequest(Discovery):
    grant: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_-]+$", repr=False)
    proposal: str = Field(min_length=1, max_length=128)


class Listen(ReviewRequest):
    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)
    cue_ids: list[str] = Field(default_factory=list, max_length=64)
    audio: StrictBool = True


class Revise(ReviewRequest):
    critique: str = Field(min_length=1, max_length=800)
    changes: list[dict] = Field(default_factory=list, max_length=video_sync.MAX_CLIPS)
    add: list[dict] = Field(default_factory=list, max_length=video_sync.MAX_CLIPS)
    remove: list[str] = Field(default_factory=list, max_length=video_sync.MAX_CLIPS)


@dataclass
class Review:
    """Keep only a weak link to an existing Studio approval. Never store its token or audio URL."""
    message: str
    step: dict
    critique: str = ""
    parent: weakref.ReferenceType | None = None
    rendered: weakref.ReferenceType | None = None

    generated: frozenset = frozenset()
    removed: frozenset = frozenset()

    def capture(self, edit, rendered):
        self.generated = (self.generated | frozenset(rendered)) - self.removed
        self.rendered = weakref.ref(edit)

    def previous(self):
        if self.parent is None:
            return None
        return _draft(self.parent)


def _draft(link):
    edit = link() if link else None
    if not edit or not edit.offered or preview.fingerprint(edit.after) != edit.offered["after"]:
        raise ProjectError("Render the proposal in Studio and keep its preview open.")
    return edit


def _owned(edit, review):
    # Derive scope from the actual render, never from arbitrary metadata in an imported archive.
    out = {}
    for cid in sorted(edit.affected):
        clip = edit.after.clip(cid)
        if clip.kind == "effect" and clip.extra.get("video_cue") in review.generated:
            out.setdefault(clip.extra["video_cue"], []).append(cid)
    return out


def _patch(review, body, edit):
    allowed = _owned(edit, review)
    rows = {row["id"]: row for row in review.step["cues"]}
    seen = set()
    for patch in body.changes:
        key = patch.get("id")
        if isinstance(key, str):
            key = key.strip()
        if (not isinstance(key, str) or key not in allowed or key not in rows or key in seen or len(patch) < 2
                or not patch.keys() <= video_sound.Marker.model_fields.keys()):
            raise HTTPException(422, "Change each generated cue once, by ID.")
        seen.add(key)
        row = {**rows[key], **patch}
        if patch.get("seed") is not None and "take" not in patch:
            row.pop("take", None)
        if patch.get("take") is not None and "seed" not in patch:
            row.pop("seed", None)
        rows[key] = {k: v for k, v in row.items() if v is not None}
    for key in body.remove:
        if key in seen or key not in allowed or any(cid in edit.before.clips for cid in allowed[key]):
            raise HTTPException(422, "Only new cues in this draft can be removed.")
        seen.add(key)
        rows.pop(key)
    existing = {clip.extra.get("video_cue") for clip in edit.after.clips.values()
                if isinstance(clip.extra.get("video_cue"), str)}
    for addition in body.add:
        key = addition.get("id")
        if isinstance(key, str):
            key = key.strip()
        if not isinstance(key, str) or key in existing or key in rows or key in seen:
            raise HTTPException(422, "Use a new ID for each added cue.")
        rows[key] = addition
    if not rows or list(rows.values()) == review.step["cues"]:
        raise HTTPException(422, "Change at least one cue. Discard the preview to remove everything.")
    return dict(review.step, cues=list(rows.values()))


def mount(router, service, resolve, stage):
    def scope(body, request):
        _local_only(request, "Review generated effects on this computer.")
        resolved = resolve(service, body)
        ctx, project, _ = resolved
        if (not body.external or ctx.get("workspace") != "timeline" or not project
                or any(ctx.get(k) for k in ("clip", "book", "chapter", "voice", "direct"))):
            raise HTTPException(403, "Select the video timeline with no clip selected.")
        grant = service.video_access.authorize(project, body.grant)
        return resolved, grant

    def submit(proposal, resolved, grant, review):
        result = stage(proposal, *resolved, review=review)
        if review:
            with service.video_access.lock:
                if len(grant.reviews) >= MAX_REVIEWS:
                    grant.reviews.pop(next(iter(grant.reviews)))
                grant.reviews[result["id"]] = review
            result["reviewable"] = True
        return result

    @router.post("/video/propose")
    def propose(body: Submit, request: Request):
        resolved, grant = scope(body, request)
        if len(body.steps) != 1 or body.steps[0].get("op") != "video_sound":
            raise HTTPException(422, "Send one sound proposal.")
        # Do not put the bearer secret into the inbox or any Studio history.
        proposal = Proposal.model_validate(body.model_dump(exclude={"grant"}))
        # On-demand clients may ask to listen after rendering. Keep the weak proposal link
        # for this session only. lookup() still checks explicit audio consent on every read.
        review = Review(body.message, body.steps[0]) if grant.include_audio or grant.client else None
        return submit(proposal, resolved, grant, review)

    def lookup(body, request):
        resolved, grant = scope(body, request)
        with service.video_access.lock:
            review = grant.reviews.get(body.proposal)
        if review is None:
            raise HTTPException(404, "No such proposal under this grant.")
        if review.step["revision"] != preview.fingerprint(resolved[1]):
            raise HTTPException(409, "The saved project changed. Request a new preview.")
        if review.rendered and not service.turns.awaiting_apply(project_call(_draft, review.rendered)):
            raise HTTPException(409, "The preview is no longer pending.")
        # Only a usable preview should prompt the user for additional media access.
        if not grant.include_audio:
            raise HTTPException(403, "Enable generated audio sharing before submitting a sound proposal.")
        return resolved, grant, review

    @router.post("/video/listen")
    def listen(body: Listen, request: Request, response: Response):
        from .video_listen import excerpt

        response.headers["Cache-Control"] = "no-store"
        resolved, grant, review = lookup(body, request)
        if not review.rendered:
            return dict(status="awaiting_preview", next="Open this proposal and render the preview in Studio.")
        edit = project_call(_draft, review.rendered)
        allowed = _owned(edit, review)
        selection = body.cue_ids or list(allowed)
        if not selection or any(key not in allowed for key in selection):
            raise HTTPException(403, "Only newly generated effects in this proposal can be heard.")
        start, end = video_sound.window(resolved[1], review.step)
        if not start <= body.start_s < body.end_s <= end or body.end_s - body.start_s > MAX_SECONDS + 1e-9:
            raise HTTPException(422, "Choose up to 12 seconds inside this proposal.")
        ids = {cid for key in selection for cid in allowed[key]}
        store = service.workflow.plans.store
        times = store.times(edit.after)
        active = [k for k in dict.fromkeys(selection) if any(
            times[c][0] < body.end_s and sum(times[c]) > body.start_s for c in allowed[k])]
        result = project_call(excerpt, edit.after, store.artifacts, ids, body.start_s, body.end_s)
        # A revoke, apply or superseded grant during mixing must prevent delivery.
        if lookup(body, request)[2] is not review:
            raise HTTPException(409, "This review expired.")
        project_call(_draft, review.rendered)
        # Map project-internal clip IDs back to stable agent cue IDs, including tiled spans.
        cue_of = {cid: key for key in selection for cid in allowed[key]}
        for row in result["metrics"].get("clips", []):
            row["cue_id"] = cue_of[row.pop("id")]
        for hint in result["metrics"].get("hints", []):
            if "clip" in hint:
                hint["cue_id"] = cue_of[hint.pop("clip")]
        reply = dict(status="ready", start_s=body.start_s, end_s=body.end_s, cue_ids=active, metrics=result["metrics"])
        if body.audio:
            reply["audio"] = result["audio"]
        return reply

    @router.post("/video/revise")
    def revise(body: Revise, request: Request):
        resolved, grant, review = lookup(body, request)
        edit = project_call(_draft, review.rendered)
        step = _patch(review, body, edit)
        child = Review(review.message, step, body.critique, parent=review.rendered,
                       generated=review.generated, removed=frozenset(body.remove))
        proposal = Proposal(context=body.context, message=review.message, steps=[step], external=True)
        return submit(proposal, resolved, grant, child)
