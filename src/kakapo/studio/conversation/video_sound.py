"""Picture-bound sound proposals. Perception never receives project write access."""
from __future__ import annotations

from typing import Literal

from pydantic import Field, ValidationError, model_validator

from kakapo.project.model import ProjectError
from kakapo.project.store import LOCKED

from . import model_parameters, preview, skills, video_sync
from .planning import Args, Operation


class Window(Args):
    start_s: float = Field(default=0., ge=0, description="Seconds from the beginning of the picture.")
    end_s: float = Field(default=None, gt=0, description="End on the same clock. Omit for the full remaining video.")
    effects_model: str = Field(default=None, min_length=1, max_length=180)


class Watch(Window):
    brief: str = Field(min_length=1, max_length=2000, description="Preserve the user's original creative direction and constraints verbatim.")


class Evidence(Args):
    frames: list[str] = Field(min_length=1, max_length=24)
    seen: str = Field(min_length=1, max_length=500)


class Timing(Args):
    id: str = Field(min_length=1, max_length=80, description="Stable cue identifier, reused only when revising this cue.")
    at_s: float = Field(ge=0, description="Contact or span start in absolute picture seconds.")
    end_s: float = Field(default=None, gt=0)
    peak_s: float = Field(default=None, ge=0, description="Optional sync point within a span.")
    within_s: float = Field(default=.08, ge=0)
    sound: str = Field(min_length=1, max_length=400)
    importance: float = Field(default=.5, ge=0, le=1)
    pan: float = Field(default=0., ge=-1, le=1)
    basis: Literal["visible", "implied", "requested"]

    @model_validator(mode="after")
    def valid_times(self):
        if self.end_s is not None and self.end_s <= self.at_s:
            raise ValueError("A span ends after it starts.")
        if self.peak_s is not None and (self.end_s is None or not self.at_s <= self.peak_s < self.end_s):
            raise ValueError("Keep the sync point within the span.")
        return self


class Direction(Timing):
    """Optional per-source treatment for a directed cue. Never interpreted as code."""
    source_duration_s: float = Field(default=None, ge=.25, le=15, description="Requested raw generation length, before trims.")
    level_db: float = Field(default=None, ge=-80, le=0, description="Peak dBFS after trimming and fades, before pan.")
    name: str = Field(default=None, min_length=1, max_length=80, description="Editable clip caption.")
    lane: str = Field(default=None, min_length=1, max_length=64, description="Editable track group, e.g. footsteps.")
    seed: int = Field(default=None, ge=0, le=2147483647, description="Request one exact generation seed instead of ranked alternatives.")
    take: int = Field(default=None, ge=1, le=3, description="Choose a ranked variation from three generated sounds.")
    source_in_s: float = Field(default=None, ge=0, lt=15, description="For a hit, play from this source offset at the specified picture time.")
    duration_s: float = Field(default=None, gt=0, le=15, description="Maximum length of a single hit after speed adjustment.")
    speed: float = Field(default=None, ge=.5, le=2, description="Playback speed multiplier, also changes pitch.")
    highpass_hz: float = Field(default=None, ge=10, le=22000)
    lowpass_hz: float = Field(default=None, ge=10, le=22000)
    space: float = Field(default=None, ge=0, le=1, description="Amount of early reflections.")
    drive: float = Field(default=None, ge=0, le=1, description="Soft saturation.")
    gain_db: float = Field(default=None, ge=-48, le=12, description="Trim in dB relative to the automatic mix level.")
    fade_in_s: float = Field(default=None, ge=0, le=30)
    fade_out_s: float = Field(default=None, ge=0, le=30)

    @model_validator(mode="after")
    def valid_direction(self):
        if self.take is not None and self.seed is not None:
            raise ValueError("Choose either a take number or a seed.")
        if self.lowpass_hz and self.highpass_hz and self.highpass_hz >= self.lowpass_hz:
            raise ValueError("The high-pass cutoff must be below the low-pass cutoff.")
        if self.end_s is not None and (self.source_in_s is not None or self.duration_s is not None):
            raise ValueError("Source offset and duration apply only to individual hits.")
        if self.lane is not None and (not self.lane.strip() or not self.lane.isprintable()):
            raise ValueError("Use a printable track name.")
        return self


class Marker(Direction):
    within_s: float = Field(default=.08, ge=0, le=.25, description="Timing tolerance in seconds for the cited frame.")
    # Closed scalar records keep the standard library MCP validator and Studio in sync.
    frame: str = Field(default=None, min_length=1, max_length=160, description="A frame ID returned by studio_look.")
    seen: str = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def paired(self):
        if bool(self.frame) != bool(self.seen) or self.basis == "visible" and not self.frame:
            raise ValueError("Visible cues need a frame and a short observation.")
        return self


class Cue(Direction):
    timing_review: Literal["sampled", "unconfirmed"] | None = None
    evidence: Evidence | None = None
    requested_text: str = Field(default=None, max_length=500)


class Sheet(Window):
    picture: str = Field(min_length=1, max_length=160)
    revision: str = Field(min_length=1, max_length=160)
    cues: list[Marker] = Field(min_length=1, max_length=video_sync.MAX_CLIPS)


def reference(project):
    ref = project.reference or {}
    if ref.get("kind") != "video" or not ref.get("artifact") or not ref.get("duration_s"):
        raise ProjectError("Import a video with a readable duration first.")
    return ref


def window(project, step):
    duration = reference(project)["duration_s"]
    start, end = step.get("start_s", 0.), step.get("end_s", duration)
    if not 0 <= start < end <= duration:
        raise ProjectError("Select an interval within the video.")
    return start, end


def normalize(cues, bounds):
    start, end = bounds
    ids, normalized = set(), []
    if not cues:
        raise ProjectError("No suitable sounds were proposed for this selection. Try a more specific brief or add a timed cue.")
    for raw in cues:
        try:
            cue = Cue.model_validate(raw)
        except ValidationError:
            raise ProjectError("The sound plan contains invalid timing or cue data. Review the marked events.") from None
        if cue.id in ids:
            raise ProjectError("Each sound cue needs a distinct ID.")
        if not start <= cue.at_s < end or cue.end_s is not None and cue.end_s > end:
            raise ProjectError("A cue falls outside the selected video interval.")
        if cue.basis == "visible" and not cue.evidence:
            raise ProjectError("A visible event needs picture evidence.")
        ids.add(cue.id)
        normalized.append(cue.model_dump(exclude_none=True))
    return normalized


def _draft(chat, step, cues):
    from . import video_render
    bounds = window(chat.project, step)
    data = dict(op="video_sound", picture=reference(chat.project)["artifact"],
                range_s=list(bounds), cues=normalize(cues, bounds))
    if step.get("effects_model"):
        data["effects_model"] = step["effects_model"]
    return video_render.prepare(chat, [data])


def check_sheet(studio, project, step):
    if step["picture"] != reference(project)["artifact"] or step["revision"] != preview.fingerprint(project):
        raise ProjectError("The video or project has changed. Review the picture again.")
    normalized = []
    for marker in step["cues"]:
        cue = dict(marker)
        if frame := cue.pop("frame", None):
            seen = cue.pop("seen")
            studio.video_access.verify_frame(project, frame, cue=cue)
            cue["evidence"] = dict(frames=[frame], seen=seen)
        normalized.append(cue)
    return normalized


def propose(chat, steps):
    step, = steps
    return _draft(chat, step, check_sheet(chat.studio, chat.project, step))


def watch(chat, steps, *, analysis=None):
    from kakapo.studio import video_vision

    step, = steps
    start, end = window(chat.project, step)
    executor = chat.studio.workflow.plans
    store = executor.store
    t = chat.t
    worker, destination = model_parameters.resolve(executor, chat.project, "sfx/1", [], t, name=step.get("effects_model"))
    if not worker:
        return dict(action="video-setup", title=t("Choose a sound effects model", "选择音效模型"),
                    detail="sfx/1", links=[destination], provider_target=("sfx/1", "effects_model"))
    brief = step["brief"]
    guidance = skills.installed(chat.studio).get("sound-for-picture")

    def render(cancel):
        preview.verify(store, chat.project)
        plan = analysis.plan if analysis else video_vision.plan
        cues = plan(store, chat.project, brief, start, end, cancel, guidance=guidance.body if guidance else "")
        if cancel.is_set():
            raise ProjectError("Video analysis cancelled.")
        preview.verify(store, chat.project)
        proposal = _draft(chat, step, cues)
        return proposal["render"](cancel) if "render" in proposal else proposal

    if analysis:
        return dict(action="sound_for_picture", title=t("Sound for picture", "为视频配音效"),
                    detail=brief, details=[f"{start:.3f} – {end:.3f} s", analysis.label],
                    warning=t("Send sampled frames and direction to this provider for analysis. Sound generation stays local.",
                              "将抽取的画面和创作要求发送给此服务进行分析。音效在本机生成。"),
                    confirm=t("Send frames and render preview", "发送画面并生成试听"), render=render)
    return dict(action="sound_for_picture", title=t("Sound for picture", "为视频配音效"),
                detail=step["brief"], details=[f"{start:.3f} – {end:.3f} s"],
                confirm=t("Render local preview", "在本机生成试听"), render=render)


def catalog(chat):
    project = chat.project
    if (not project or chat.ctx.get("clip") or chat.ctx.get("book")
            or any(project.extra.get(k) for k in ("link", LOCKED, "approved"))):
        return {}
    try:
        reference(project)
    except ProjectError:
        return {}
    return {
        "sound_for_picture": Operation(
            "Watch the current video locally and propose synchronized effects for the user's brief. "
            "Preserve the original soundtrack. Use when asked to add sound to picture.",
            Watch, watch, label="Sound for picture", label_zh="为视频配音效"),
        "video_sound": Operation(
            "Propose a cue sheet using the picture and revision from studio_look. "
            "Cite a frame and observation for visible cues. Times are absolute seconds.",
            Sheet, propose, label="Place video cues", label_zh="添加视频音效提示"),
    }
