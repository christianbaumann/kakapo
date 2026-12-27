"""Stage a saved scene on a private chapter copy. Only approval replaces the live project."""
from __future__ import annotations

import tempfile
from copy import deepcopy
from pathlib import Path

from kakapo import book_project, books, director
from kakapo.project.model import ProjectError
from kakapo.project.store import ProjectStore
from kakapo.runtime import policy, select
from kakapo.tts import joining

from . import backing, chapter_review, chapter_strip, scene_alignment, scene_ambience, scene_planner
from .conversation import balance, mix_audio, model_parameters, preview, score_edit, tasks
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


def _reserve(workflow, project, lines, indices, plan, seconds):
    """Make room for the sounds that play on their own before or after a line.

    seconds: the length of each planned cue. Returns the pause to keep before each
    affected line by index, and how far each such cue starts from its line's edge.
    The chapter's own pause between lines separates every sound from its neighbours.
    A pause already there counts towards the room. An earlier scene can have used
    part of the same gap, so its sounds keep their place beside their own line.
    """
    pace = workflow.engine.pace or chapter_strip.PACE
    air = pace["gap_same"]
    clips = book_project.narration_clips(project)
    index = {clip.id: i for i, clip in enumerate(clips)}
    used = {}  # (line the gap comes before, side): seconds already taken from that side
    times = workflow.plans.store.times(project)
    for clip in (project.clips[cid] for track in chapter_strip.shown(project) for cid in track.clips if cid in project.clips):
        cue, place = clip.extra.get("scene_cue") or {}, clip.placement
        side = cue.get("placement")
        # A sound moved by hand is the user's now, and no longer holds the gap.
        if side in ("before", "after") and place.get("anchor") in index and place.get("offset_s") == cue["offset_s"]:
            key = index[place["anchor"]] + (side == "after"), side
            reach = cue["lead_s"] + (times[clip.id][1] if side == "after" else 0.)
            used[key] = max(used.get(key, 0.), reach)

    at = {lines[i]["id"]: i for i in indices}
    beats = {}
    for k, cue in enumerate(plan["cues"]):
        side = cue.get("placement")
        if side in ("before", "after"):
            beats.setdefault((at[cue["line_id"]] + (side == "after"), side), []).append(k)
    leads = {}
    for (gap, side), cues in beats.items():
        reach = used.get((gap, side), 0.)
        # Work outwards from the line, so the sounds of either side are heard in plan order.
        for k in cues if side == "after" else reversed(cues):
            leads[k] = round(reach + air + (seconds[k] if side == "before" else 0.), 6)
            reach += air + seconds[k]
        used[gap, side] = reach

    pauses = joining.chapter_pauses(lines, pace)
    changed = {at[x["line_id"]] for x in plan["directions"] if x.get("pause_before_s") is not None}
    gaps = {}
    for i in sorted({gap for gap, _ in beats} | {gap for gap, _ in used if gap in changed}):
        if i == len(lines):
            continue  # nothing follows the last line
        needed = used.get((i, "after"), 0.) + used.get((i, "before"), 0.) + air
        if needed > scene_planner.PAUSE_S[1]:
            raise ValueError(f"The sounds before line {i+1} need more than {scene_planner.PAUSE_S[1]} seconds. Shorten or remove one.")
        if needed > pauses[i] and chapter_review.flags(project, clips[i], lines[i])["locked"]:
            raise ValueError(f"Line {i+1} is protected and needs a longer pause for this sound. Move the sound or review the lock.")
        gaps[i] = round(max(pauses[i], needed), 6)
    return gaps, leads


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
    for i in indices:
        for row in plan["directions"]:
            if row["line_id"] == lines[i]["id"] and row.get("pause_before_s") is not None:
                lines[i]["production_gap_s"] = row["pause_before_s"]
    # Refuse what cannot fit before any model runs. The rendered lengths decide the actual pauses.
    _reserve(workflow, project, lines, indices, plan, [cue["duration_s"] for cue in plan["cues"]])
    jobs = _jobs(workflow.plans, project, plan["cues"], defaults)
    return indices, pending, voice, jobs, notes


def _surround(cues, leads, rows, by_id, seconds):
    """Let a background hold through the sounds that open or close its own setting.

    Returns how far such a background starts before its first line, and how far it
    lasts beyond its last. A sound after one setting always ends before a sound that
    opens the next, so neighbouring backgrounds stay apart.
    """
    early, late = {}, {}
    for k, cue in enumerate(cues):
        if not (end := cue.get("through_line_id")):
            continue
        text = rows[by_id[cue["line_id"]]]["text"]
        opening = [leads[j] for j in leads if cues[j]["placement"] == "before" and cues[j]["line_id"] == cue["line_id"]]
        # An anchor further into the line is a chosen entrance.
        if opening and not any(ch.isalnum() for ch in text[:max(0, text.find(cue["anchor"]))]):
            early[k] = max(opening)
        late[k] = max((leads[j] + seconds[j] for j in leads
                       if cues[j]["placement"] == "after" and cues[j]["line_id"] == end), default=0.)
    return early, late


def _positions(cues, leads, by_id, clips, rows, seconds):
    """Where each cue starts on the chapter's clock, how long it is heard, its distance from
    its line when that is measured from the line's edge rather than from a phrase, and how
    long each background lasts after its final line."""
    early, late = _surround(cues, leads, rows, by_id, seconds)
    leads = {**leads, **early}
    offsets, intervals, tails = [], [], {}
    for k, cue in enumerate(cues):
        i = by_id[cue["line_id"]]
        offset, how = scene_alignment.cue_offset(dict(cue, lead_s=leads.get(k)), clips[i], rows[i])
        position = dict(start_s=round(rows[i]["start_s"] + offset, 6), timing=how)
        if end := cue.get("through_line_id"):
            final = rows[by_id[end]]
            position["span_s"] = round(final["start_s"] + final["dur_s"] + late[k] - position["start_s"], 6)
            tails[k] = round(late[k], 6)
            if position["span_s"] <= 0:
                raise ValueError("Choose an ambience end after its start.")
        elif k in leads:
            position["span_s"] = round(seconds[k], 6)
        offsets.append(position)
        intervals.append((position["start_s"], position.get("span_s", seconds[k])))
    return offsets, intervals, leads, tails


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
    cues = scene["plan"]["cues"]
    pauses = {x["line_id"] for x in scene["plan"]["directions"] if x.get("pause_before_s") is not None}
    kept = {i: lines[i]["production_gap_s"] for i in indices if lines[i]["id"] in pauses}

    def clock(seconds):
        """The chapter with room for sounds of these lengths."""
        gaps, leads = _reserve(workflow, project, lines, indices, scene["plan"], seconds)
        gaps = {**kept, **gaps}
        timed = [dict(line, production_gap_s=gaps[i]) if i in gaps else line for i, line in enumerate(lines)]
        return gaps, leads, timed, chapter_strip.layout(engine.root, timed, engine.pace, lang)

    seconds = [cue["duration_s"] for cue in cues]
    gaps, leads, timed, layout = clock(seconds)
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
        draft = chapter_strip.narrate(work, bid, n, timed, layout, engine.pace, persist=False)
        work.settle(draft)
        clips = book_project.narration_clips(draft)
        for i, gap in gaps.items():
            draft.extra.setdefault("production_gaps", {})[clips[i].id] = gap
        by_id = {lines[i]["id"]: i for i in indices}
        offsets, intervals, leads, tails = _positions(cues, leads, by_id, clips, rows, seconds)
        for job, position in zip(jobs, offsets, strict=True):
            job["args"]["start_s"] = position["start_s"]
        groups = []
        if jobs:
            clear = {line for item in project.extra[SCENES].values() for line in item["plan"].get("clear_lines", [])}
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
            if leads:
                # A model rarely returns the exact length requested. Fit the pauses to what it made.
                times = work.times(after)
                seconds = [times[cid][1] for (cid,) in groups]
                gaps, leads, timed, layout = clock(seconds)
                rows = layout["lines"]
                clips = book_project.narration_clips(after)
                for i, gap in gaps.items():
                    clips[i].placement["gap_s"] = after.extra["production_gaps"][clips[i].id] = gap
                offsets, intervals, leads, tails = _positions(cues, leads, by_id, clips, rows, seconds)
                for k, ((cid,), position) in enumerate(zip(groups, offsets, strict=True)):
                    place = after.clip(cid).placement = dict(start_s=position["start_s"])
                    if k in leads:
                        # Belongs to its own line even when it starts under the one before.
                        i = by_id[cues[k]["line_id"]]
                        place.update(anchor=clips[i].id, offset_s=round(position["start_s"] - rows[i]["start_s"], 6))
            originals = {}
            for cue, (cid,), position in zip(cues, groups, offsets, strict=True):
                if cue.get("through_line_id"):
                    clip = after.clip(cid)
                    if clip.kind != "effect" or not clip.take:
                        raise ProjectError("The model did not produce the requested ambience.")
                    originals[cid] = clip.take
                    scene_ambience.fit(work, clip, position["span_s"])
            backing.route_generated(draft, after, jobs)
            work.settle(after)
            listening = score_edit.listening_view(after, layout)
            for k, (cue, group, position) in enumerate(zip(cues, groups, offsets, strict=True)):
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
                if k in leads:
                    clip.extra["scene_cue"]["lead_s"] = leads[k]
                    if side := cue.get("placement"):
                        clip.extra["scene_cue"]["placement"] = side
                if cid in originals:
                    clip.extra["scene_cue"].update(through_line_id=cue["through_line_id"], tail_s=tails[k],
                                                   span_s=position["span_s"], fit=scene_ambience.snapshot(clip, originals[cid]))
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
