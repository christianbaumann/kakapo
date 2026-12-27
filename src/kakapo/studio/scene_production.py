"""Stage a saved scene on a private chapter copy. Only approval replaces the live project."""
from __future__ import annotations

import tempfile
from copy import deepcopy
from pathlib import Path

from kakapo import book_project, books, director
from kakapo.project.model import ProjectError
from kakapo.project.store import ProjectStore
from kakapo.runtime import policy, select

from . import backing, chapter_review, chapter_strip, scene_alignment, scene_planner
from .conversation import balance, mix, mix_audio, model_parameters, preview, score_edit, tasks
from .narration import line_request
from .timeline_plan import revision

SCENES = "scene_plans_v1"


def _en(en, zh):
    return en


def script(lines):
    return [dict(id=x["id"], text=x["text"], role=x.get("label") or x.get("voice") or "") for x in lines]


def planning_context(executor, project, ids):
    """Only timing and duration hints. No other text, paths, model names or plugin prose."""
    times = executor.store.times(project)
    timing = {}
    for clip in book_project.narration_clips(project):
        line_id = (clip.payload.get("line") or {}).get(book_project.LINE_ID)
        if line_id in ids:
            timing[line_id] = dict(speech_s=round(times[clip.id][1], 3),
                                   gap_s=round(clip.placement.get("gap_s") or 0., 3),
                                   estimated=clip.status != "ok")

    # Planning is also useful before installation. Only suggest a ceiling when
    # every ready local option for a layer declares one. Preview checks the choice.
    limits = {}
    if hasattr(executor, "candidates"):
        executor.refresh()
        ready = executor.ready()
        attested = policy.project_attested(project)
        for kind in ("music", "sfx"):
            op = kind + "/1"
            bounds = [p.op(op).max_s for p in executor.candidates(op)
                      if p.id in ready and tasks._local(p)
                      and select.allowed(p.manifest, project.policy, attested)]
            if bounds and None not in bounds:
                longest = max(bounds)
                if scene_planner.DURATION_S[0] <= longest < scene_planner.DURATION_S[1]:
                    limits[kind] = longest
    return timing, limits


def selected(lines, ids):
    starts = {x["id"]: i for i, x in enumerate(lines)}
    first = starts.get(ids[0], -1)
    if first < 0 or [x["id"] for x in lines[first:first + len(ids)]] != ids:
        raise ValueError("The selected lines moved or changed. Select the scene again.")
    return range(first, first + len(ids))


def validate(data, lines):
    """Keep explicit listener protections outside model control."""
    if not isinstance(data, dict):
        raise ValueError("Choose a saved plan.")
    raw = deepcopy(data)
    models = {}
    cues = raw.get("cues")
    if isinstance(cues, list):
        for i, cue in enumerate(cues):
            if isinstance(cue, dict) and "model" in cue:
                name = cue.pop("model")
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160:
                    raise ValueError("Choose an installed model or use automatic selection.")
                models[i] = name

    clear = raw.pop("clear_lines", [])
    ids = {line["id"] for line in lines}
    if not isinstance(clear, list) or len(clear) > len(ids) or any(not isinstance(x, str) or x not in ids for x in clear):
        raise ValueError("Choose protected lines inside this scene.")
    plan = scene_planner.validate_plan(raw, lines)
    for i, name in models.items():
        plan["cues"][i]["model"] = name
    if clear:
        if any(x["line_id"] in clear for x in plan["cues"]):
            raise ValueError("Remove cues anchored to a protected line before saving.")
        plan["clear_lines"] = list(dict.fromkeys(clear))
    return plan


def _protect(clear, lines, rows, intervals):
    for i, line in enumerate(lines):
        if line["id"] in clear:
            a = rows[i]["start_s"]
            b = a + rows[i]["dur_s"]
            if any(start < b and start + length > a for start, length in intervals):
                raise ValueError(f"A new cue overlaps protected line {i+1}. Shorten or move the cue.")


def _speech(workflow, project, lines, indices, plan, direct):
    """Leave existing takes intact unless the user explicitly requests new performances."""
    from . import scene_direction

    engine = workflow.engine
    deliveries = {x["line_id"]: x["delivery"] for x in plan["directions"]} if direct else {}
    control = scene_direction.controls(engine) if deliveries else None
    pending, notes = {}, []
    clips = book_project.narration_clips(project)
    pauses = {row["line_id"] for row in plan["directions"] if "pause_before_s" in row}
    for i in indices:
        line = lines[i]
        req = line_request(line)
        delivery = deliveries.get(line["id"])
        locked = chapter_review.flags(project, clips[i], line)["locked"]
        if locked and (not line.get("res") or line["id"] in pauses):
            raise ValueError(f"Line {i+1} is protected. Keep its take and pause.")
        if delivery and delivery != req.get("words"):
            if locked or len(delivery) > director.WORDS_MAX or not scene_direction.perform(line, req, delivery, control, i+1):
                notes.append(i+1)
        if not line.get("res"):
            if req["text"] != line["text"] or req["voice"] != line["voice"]:
                raise ValueError(f"Save the text and voice for line {i+1} again.")
            line.update(req=req, key=books.line_key(req))
            pending[i] = req
    if pending:
        plugin = engine.plugin() if callable(getattr(engine, "plugin", None)) else None
        if not plugin or not tasks._local(plugin):
            raise ValueError("Select a local speech model before rendering this scene.")
        if project.policy != "personal":
            report = policy.check_project(project, workflow.plans.artifacts, plugins=engine.speech.registry.plugins())
            if not report["ok"] or not select.allowed(plugin.manifest, project.policy, policy.project_attested(project)):
                raise ValueError("Check voice rights and model licences under this chapter’s usage policy.")
        if any(r.get("words") for r in pending.values()) and (control or scene_direction.controls(engine))["mode"] != "words":
            raise ValueError("This voice model cannot take written directions. Keep the existing delivery or change models.")
        return pending, plugin.id, notes
    return {}, None, notes


def _jobs(executor, project, cues, defaults):
    jobs = []
    if cues:
        executor.refresh()
        ready = executor.ready()
        for cue in cues:
            op = cue["kind"] + "/1"
            args = dict(prompt=cue["prompt"], dur_s=cue["duration_s"], start_s=0.)
            job = dict(op=op, args=args)
            binding = executor.binding(op)
            plugin = None
            if binding:
                plugin, _ = model_parameters.resolve(executor, project, op, binding.needs(job, project), _en,
                                                      ready=ready, args=args, name=cue.get("model") or defaults.get(cue["kind"]))
            if not plugin:
                raise ValueError(f"No compatible local model for {op}. Check Models or remove this cue.")
            jobs.append(dict(job, plugin=plugin.id))
        executor.check(project.id, jobs)
    return jobs


def prepare(workflow, project, lines, scene, direct, defaults):
    indices = selected(lines, scene["ids"])
    source = script([lines[i] for i in indices])
    if scene.get("source") != revision(source):
        raise ValueError("The words or speakers changed. Review and save the scene again or create a new plan.")
    plan = validate(scene["plan"], source)
    if any(t.solo for t in project.tracks):
        raise ValueError("Turn off Solo before previewing a scene.")
    pending, voice, notes = _speech(workflow, project, lines, indices, plan, direct)
    jobs = _jobs(workflow.plans, project, plan["cues"], defaults)
    return indices, pending, voice, jobs, notes


def _fit_ambience(store, clip, seconds):
    """Start from the original generated take on every preview, including after timing edits."""
    import soundfile as sf

    info = sf.info(store.recording_path(clip.take))
    frames = round(seconds * info.samplerate)
    if frames < 1:
        raise ValueError("Choose a longer passage for the ambience.")
    if frames > info.frames:
        mix.loop_source(store, clip, seconds)
    elif frames < info.frames:
        clip.trim.update(end_s=seconds, fade_out_s=min(.32, seconds / 8))


def stage(studio, project, lines, scene, direct, expected, cancel, defaults, *, capture=None, reuse=None):
    """A revised preview may change acting, pauses, cue placement and levels only.
    Keep every unchanged recording identical for a meaningful comparison.
    """
    workflow = studio.workflow
    executor, engine = workflow.plans, workflow.engine
    bid, n = project.extra["link"]["book"], project.extra["link"]["chapter"]
    indices, pending, voice, jobs, notes = prepare(workflow, project, lines, scene, direct, defaults)
    if providers(pending, voice, jobs, notes) != expected:
        raise ValueError("The selected models changed. Check the plan again.")
    for i, request in pending.items():
        if cancel.is_set() or engine.plugin().id != voice:
            raise ValueError("Scene stopped or speech model changed. Resume from the saved plan.")
        if reuse and reuse["requests"].get(i) == request:
            lines[i]["res"] = reuse["results"][i]
        else:
            lines[i]["res"] = workflow.narration.book_line(request, None)
    lang = workflow.shelf.get(bid).get("lang")
    pauses = {x["line_id"]: x["pause_before_s"] for x in scene["plan"]["directions"] if x.get("pause_before_s") is not None}
    for i in indices:
        if lines[i]["id"] in pauses:
            lines[i]["production_gap_s"] = pauses[lines[i]["id"]]
    layout = chapter_strip.layout(engine.root, lines, engine.pace, lang)
    rows = layout["lines"]
    if any(not rows[i]["audio"] for i in indices):
        raise ValueError("Some narration could not be read. Check the selected voices and try again.")
    with tempfile.TemporaryDirectory(prefix="kakapo-scene-") as tmp:
        work = ProjectStore(Path(tmp), executor.artifacts)
        work.save(deepcopy(project))
        if pending:
            chapters = book_project.Chapters(engine.root, work)
            state, _ = chapters.read(project)
            for i in pending:
                line = lines[i]
                state["lines"][i] = {k: v for k, v in line.items() if k not in book_project.VIEW_KEYS}
                state["results"][line["key"]] = line["res"]
                state["failures"].pop(line["key"], None)
            chapters.write(bid, n, state, lambda: project.name, lambda _: project.extra["mirror"], lang)
        draft = chapter_strip.narrate(work, bid, n, lines, layout, engine.pace, persist=False)
        work.settle(draft)
        clips = book_project.narration_clips(draft)
        for i in indices:
            if lines[i]["id"] in pauses:
                draft.extra.setdefault("production_gaps", {})[clips[i].id] = pauses[lines[i]["id"]]
        by_id = {lines[i]["id"]: i for i in indices}
        offsets = []
        for cue, job in zip(scene["plan"]["cues"], jobs, strict=True):
            i = by_id[cue["line_id"]]
            offset, how = scene_alignment.cue_offset(cue, clips[i], rows[i])
            job["args"]["start_s"] = round(rows[i]["start_s"] + offset, 6)
            position = dict(start_s=job["args"]["start_s"], timing=how)
            if end := cue.get("through_line_id"):
                final = rows[by_id[end]]
                position["span_s"] = round(final["start_s"] + final["dur_s"] - position["start_s"], 6)
                if position["span_s"] <= 0:
                    raise ValueError("Choose an ambience end after its start.")
            offsets.append(position)
        groups, intervals = [], []
        if jobs:
            clear = {line for item in project.extra[SCENES].values() for line in item["plan"].get("clear_lines", [])}
            intervals = [(p["start_s"], p.get("span_s", job["args"]["dur_s"])) for p, job in zip(offsets, jobs, strict=True)]
            _protect(clear, lines, rows, intervals)
            executor.check(project.id, jobs)
            # Only the clock may change between the two renders of a layer.
            sources = [dict(job, args={k: v for k, v in job["args"].items() if k != "start_s"}) for job in jobs]
            if reuse:
                if sources != reuse["sources"]:
                    raise ValueError("The cue sources changed. Preview the scene again.")
                groups = reuse["groups"]
                after = deepcopy(draft)
                after.tracks.extend(deepcopy(reuse["tracks"]))
                after.clips.update(deepcopy(reuse["clips"]))
                touched = list(reuse["clips"])
                for (cid,), job in zip(groups, jobs, strict=True):
                    after.clip(cid).placement = dict(start_s=job["args"]["start_s"])
                work.settle(after)
            else:
                after, touched, _ = tasks._render(executor, project, jobs, work, cancel, _en, staged=draft, results=groups)
            if (len(touched) != len(jobs) or set(after.clips) - set(draft.clips) != set(touched)
                    or any(after.clips.get(cid) != c for cid, c in draft.clips.items())
                    or any(after.track(t.id) != t for t in draft.tracks)):
                raise ProjectError("The renderer changed existing tracks. The scene was not applied.")
            if capture is not None:
                existing = {t.id for t in draft.tracks}
                capture.update(sources=sources, groups=groups, tracks=deepcopy([t for t in after.tracks if t.id not in existing]),
                               clips={cid: deepcopy(after.clip(cid)) for cid in touched})
            for (cid,), position in zip(groups, offsets, strict=True):
                if "span_s" in position:
                    clip = after.clip(cid)
                    if clip.kind != "effect" or not clip.take:
                        raise ProjectError("The model did not produce the requested ambience.")
                    _fit_ambience(work, clip, position["span_s"])
            backing.route_generated(draft, after, jobs)
            work.settle(after)
            listening = score_edit.listening_view(after, layout)
            for cue, group, position in zip(scene["plan"]["cues"], groups, offsets, strict=True):
                cid, = group
                clip = after.clip(cid)
                if clip.kind != {"music": "music", "sfx": "effect"}[cue["kind"]] or not clip.take:
                    raise ProjectError("The model did not produce the requested audio.")
                measured = balance.settle(work, listening, [listening.clip(cid)], under_db=-cue["gain_db"])
                if measured is None:
                    raise ValueError("The generated sound or its reference voice is silent. Check the prompt and voice.")
                clip.gain_db = listening.clip(cid).gain_db
                position["under_db"] = measured.reading(after)["under_db"]
                clip.extra["scene_cue"] = dict(line_id=cue["line_id"], anchor=cue["anchor"],
                                               offset_s=clip.placement["offset_s"], timing=position["timing"])
            actual = work.times(after)
            _protect(clear, lines, rows, [actual[c] for c in touched])
            draft = after
            work.settle(draft)
    if cancel.is_set():
        raise ValueError("Scene preview stopped.")
    applied = draft.extra[SCENES][scene["ids"][0]]
    applied.update(applied=True, providers=expected, directed=direct)
    for cue, provider in zip(applied["plan"]["cues"], expected["layers"], strict=True):
        cue["model"] = provider
    start = rows[indices.start]["start_s"] - rows[indices.start]["gap_s"]
    last = rows[indices.stop - 1]
    end = max([last["start_s"] + last["dur_s"]] + [start + duration for start, duration in intervals])
    view = preview.audible(score_edit.listening_view(draft, layout))
    if capture is not None:
        capture.update(requests=pending, results={i: lines[i]["res"] for i in pending}, view=view, rows=rows)
    track = mix_audio.Track(view, executor.artifacts)
    audio = studio.listen(scene["plan"]["intent"], track)
    return draft, dict(url=audio["url"], start_s=start, end_s=min(track.duration, end), cues=offsets)


def providers(pending, voice, jobs, notes):
    return dict(lines=len(pending), speech=voice, notes=notes, layers=[job["plugin"] for job in jobs])
