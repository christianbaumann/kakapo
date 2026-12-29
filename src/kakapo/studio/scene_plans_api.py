"""Editable creative decisions saved with the chapter. Preview tickets live only in this Studio."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from copy import deepcopy
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from kakapo import book_project, books, cancellation
from kakapo.project.model import ProjectError

from . import chapter_strip, scene_direction, scene_planner, scene_refinement
from . import scene_production as production
from .books_api import require_book
from .conversation import _local_only, preview, skills
from .timeline_plan import revision


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str = Field(max_length=100)


class Range(Change):
    first: int = Field(ge=1)
    last: int = Field(ge=1)


class Generate(Range):
    staged: bool = False
    skill_id: str = Field(min_length=1, max_length=512)
    skill_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    brief: str = Field(default="", max_length=scene_planner.MAX_BRIEF)


class Edit(Change):
    key: str = Field(min_length=1, max_length=200)
    plan: dict


class Check(Change):
    key: str = Field(min_length=1, max_length=200)
    direct: bool = False
    refine: bool = False
    models: dict[Literal["music", "sfx"], Annotated[str, Field(min_length=1, max_length=160)]] = Field(default_factory=dict)


class Render(Check):
    providers: dict


class Accept(Change):
    token: str = Field(min_length=1, max_length=100)


def _local(request: Request, response: Response):
    _local_only(request, "Review the plan on the computer running Kakapo.")
    response.headers["Cache-Control"] = "no-store"


@contextmanager
def _errors(*, stopped="Stopped. Completed scenes are saved."):
    try:
        yield
    except (ValueError, ProjectError, books.Paused) as exc:
        raise HTTPException(409, str(exc) or "The chapter changed. Reopen the plan.") from exc
    except cancellation.Stopped as exc:
        raise HTTPException(409, stopped) from exc
    except TimeoutError as exc:
        raise HTTPException(409, "The model timed out. Try a shorter scene or a smaller model.") from exc
    except RuntimeError as exc:
        raise HTTPException(409, "The selected model could not finish. Check its setup and try a shorter scene.") from exc
    except (KeyError, OSError) as exc:
        raise HTTPException(409, "A project, voice or model is missing. Check the saved chapter and Models.") from exc


def chapter_snapshot(workflow, bid, n, expected=None):
    store, shelf = workflow.plans.store, workflow.shelf
    with shelf.lock, store.lock:
        require_book(shelf, bid, n)
        lines, _ = shelf.view(bid, n)
        project = shelf.chapters.find(bid, n)
        if not lines or project is None:
            raise ValueError("Split and save the chapter before planning a scene.")
        if not book_project.linked(project, bid, n):
            raise ValueError("The chapter project changed.")
        if expected is not None:
            if preview.fingerprint(project) != expected:
                raise ValueError("The chapter changed. Reopen the scene plan.")
            if workflow.runner.uses(bid, n, include_queue=True):
                raise ValueError("Wait for the chapter job to finish.")
        return lines, project


def passage(lines, project, body, *, allow_planned=False):
    if not body.first <= body.last <= len(lines):
        raise ValueError("Choose consecutive saved lines.")
    source = production.script(lines[body.first - 1:body.last])
    ids = [x["id"] for x in source]
    if not allow_planned and any(set(ids).intersection(s["ids"]) for s in project.extra.get(production.SCENES, {}).values()):
        raise ValueError("These lines already have a plan. Choose a different passage or remove the old plan first.")
    return source, ids


def save_draft(studio, bid, n, body, source, plan, **metadata):
    workflow = studio.workflow
    store, shelf = workflow.plans.store, workflow.shelf
    skill = skills.resolve(studio, body.skill_id, body.skill_revision)
    with shelf.lock, store.lock:
        lines, project = chapter_snapshot(workflow, bid, n, body.revision)
        current, ids = passage(lines, project, body)
        if current != source:
            raise ValueError("The script changed. Reopen the scene plan.")
        project.extra.setdefault(production.SCENES, {})[ids[0]] = dict(
            ids=ids, source=revision(source), skill_id=body.skill_id, skill_revision=body.skill_revision, title=skill.title,
            brief=body.brief, plan=plan, staged=body.staged, applied=False, **metadata)
        return lines, store.save(project)


def mount(app, studio):
    router = APIRouter(prefix="/api/books/{bid}/chapters/{n}/scenes", dependencies=[Depends(_local)])
    workflow = studio.workflow
    store, shelf = workflow.plans.store, workflow.shelf
    running = {}

    @contextmanager
    def working(project):
        with store.lock:
            if project.id in running:
                raise ValueError("A scene is already running for this chapter.")
            running[project.id] = event = threading.Event()
        try:
            with cancellation.using(event):
                yield event
        finally:
            with store.lock:
                running.pop(project.id, None)

    def snapshot(bid, n, expected=None):
        return chapter_snapshot(workflow, bid, n, expected)

    def view(lines, project, *, catalog=False):
        choices = {}
        if catalog and hasattr(workflow.plans, "candidates"):
            workflow.plans.refresh()
            ready = workflow.plans.ready()
            for kind in ("sfx", "music"):
                choices[kind] = [dict(id=p.id, name=p.name) for p in workflow.plans.candidates(kind + "/1")
                                 if p.id in ready and not p.remote]

        return dict(revision=preview.fingerprint(project), lines=production.script(lines),
                    scenes=project.extra.get(production.SCENES, {}), limit=scene_planner.MAX_LINES, **({"models": choices} if catalog else {}))

    def active(project, key):
        scene = project.extra.get(production.SCENES, {}).get(key)
        if not scene or scene.get("applied"):
            raise ValueError("Choose an unfinished scene. Applied audio can be edited on the timeline.")
        return scene

    @router.get("")
    def get_scenes(bid: str, n: int):
        with _errors():
            # The editor opens its timeline concurrently. Settle the same derived
            # clock before issuing a revision, so that first read is never an edit.
            lines, _ = snapshot(bid, n)
            layout = chapter_strip.layout(workflow.engine.root, lines, workflow.engine.pace, shelf.get(bid).get("lang"))
            with shelf.lock, store.lock:
                current, project = snapshot(bid, n)
                if current != lines:
                    raise ValueError("The chapter changed. Reopen the scene plan.")
                project = chapter_strip.narrate(store, bid, n, lines, layout, workflow.engine.pace)
            return view(lines, project, catalog=True)

    @router.post("/plan")
    def create(bid: str, n: int, body: Generate):
        with _errors():
            lines, project = snapshot(bid, n, body.revision)
            source, ids = passage(lines, project, body)
            skill = skills.resolve(studio, body.skill_id, body.skill_revision)
            with working(project):
                timing, limits = production.planning_context(workflow.plans, project, ids)
                options = dict(staged=True, controls=scene_direction.controls(workflow.engine),
                               skill_id=body.skill_id) if body.staged else {}
                plan = scene_planner.plan_scene(studio, skill, body.brief, source, project=project,
                                                timing=timing, max_cue_s=limits, **options)
            return view(*save_draft(studio, bid, n, body, source, plan))

    @router.post("/save")
    def save(bid: str, n: int, body: Edit):
        with _errors(), shelf.lock, store.lock:
            lines, project = snapshot(bid, n, body.revision)
            scene = active(project, body.key)
            indices = production.selected(lines, scene["ids"])
            source = production.script([lines[i] for i in indices])
            scene["plan"] = production.validate(body.plan, source)
            scene["source"] = revision(source)
            return view(lines, store.save(project))

    @router.post("/forget")
    def forget(bid: str, n: int, body: Check):
        with _errors(), shelf.lock, store.lock:
            lines, project = snapshot(bid, n, body.revision)
            active(project, body.key)
            del project.extra[production.SCENES][body.key]
            return view(lines, store.save(project))

    @router.post("/check")
    def check(bid: str, n: int, body: Check):
        with _errors():
            lines, project = snapshot(bid, n, body.revision)
            _, pending, voice, jobs, notes = production.prepare(workflow, project, lines, active(project, body.key), body.direct, body.models)
            result = production.providers(pending, voice, jobs, notes)
            if body.refine:
                result["review"] = scene_refinement.labels(*scene_refinement.reviewers(studio, project, active(project, body.key)))
            return result

    @router.post("/preview")
    def render(bid: str, n: int, body: Render):
        with _errors():
            lines, project = snapshot(bid, n, body.revision)
            scene = active(project, body.key)
            expected = dict(body.providers)
            review = expected.pop("review", None)
            if body.refine != (review is not None):
                raise ValueError("Check the review models again.")
            alternative = None
            with working(project) as cancel:
                capture = None
                if body.refine:
                    reviewers = scene_refinement.reviewers(studio, project, scene)
                    if review != scene_refinement.labels(*reviewers):
                        raise ValueError("Check the review models again.")
                    originals, capture = deepcopy(lines), {}
                draft, audio = production.stage(studio, project, lines, scene, body.direct, expected, cancel, body.models,
                                                capture=capture)
                if body.refine:
                    snapshot(bid, n, body.revision)
                    try:
                        audio["review"], alternative = scene_refinement.refine(
                            studio, project, originals, lines, body.key, body.direct, expected,
                            cancel, body.models, audio, capture, *reviewers)
                    except (ValueError, RuntimeError, OSError, TimeoutError):
                        # An unavailable reviewer or unplayable revision does not invalidate the first audition.
                        audio["review"] = dict(review, unavailable=True)
                cancellation.checkpoint()
            snapshot(bid, n, body.revision)
            if alternative:
                revised, other = alternative
                audio["alternative"] = dict(other, token=studio.turns._put("scene", (body.revision, revised)))
            token = studio.turns._put("scene", (body.revision, draft))
            return dict(audio, token=token)

    @router.post("/stop")
    def stop(bid: str, n: int):
        with _errors(), shelf.lock, store.lock:
            _, project = snapshot(bid, n)
            if event := running.get(project.id):
                event.set()
            return dict(stopped=bool(event))

    @router.post("/apply")
    def apply(bid: str, n: int, body: Accept):
        with _errors(), shelf.lock, store.lock:
            _, project = snapshot(bid, n, body.revision)
            version, draft = studio.turns._get("scene", body.token, consume=True)
            if draft.id != project.id or version != body.revision:
                raise ValueError("Preview this chapter again before applying.")
            preview.verify_media(store, {c.take for c in draft.clips.values() if c.take and
                                         (c.id not in project.clips or c.take != project.clip(c.id).take)}, production._en)
            # The project is authoritative, including all previous takes. Keep the mirror marker
            # until the next script save so a legacy editor's change is still detected.
            store.save(draft)
            undo = studio.turns._put("scene-undo", (preview.fingerprint(draft), project))
            return dict(view(*snapshot(bid, n)), undo=undo)

    @router.post("/undo")
    def undo(bid: str, n: int, body: Accept):
        with _errors(), shelf.lock, store.lock:
            _, current = snapshot(bid, n, body.revision)
            version, old = studio.turns._get("scene-undo", body.token, consume=True)
            if old.id != current.id or version != body.revision:
                raise ValueError("The chapter changed after applying this scene.")
            store.save(old)
            return view(*snapshot(bid, n))

    app.include_router(router)
