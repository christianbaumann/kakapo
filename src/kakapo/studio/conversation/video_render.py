"""Render validated picture cues with local sfx/1 providers into one private timeline edit.

Timing and identity remain independent of the model. The cue sheet lives on
the generated track in the project, survives the project archive, and keeps a
fingerprint of each linked clip so manual changes are never overwritten.
"""
from __future__ import annotations

import math
from collections import Counter
from copy import deepcopy

import numpy as np

from kakapo.project import mixdown, sound_design
from kakapo.project.model import Clip, ProjectError, Track
from kakapo.project.store import LOCKED, hidden, hidden_last
from kakapo.reviewer.mix_stream import Timeline
from kakapo.studio.timeline_plan import revision

from . import arrangement, mix_audio, model_parameters, preview, video_sync

OP = "sfx/1"
ACTION = "video_sound"
# Limits are on work per draft, independent of input categories or providers.
BATCH_SIZE = 8
MAX_JOBS = 128
MAX_SOURCE_S = sound_design.MAX_SOURCE_S


def _check(cancel):
    if cancel.is_set():
        raise ProjectError("Preview cancelled. The timeline is unchanged.")


def _signature(project, ids):
    return revision([project.clip(cid).to_dict() for cid in ids])


def _sheet(track, picture):
    sheet = track.extra.get("video_sheet")
    if isinstance(sheet, dict) and sheet.get("schema") == "cues/1" and sheet.get("picture") == picture:
        return sheet


def _changes(store, project, step, interval):
    """Resolve updates by stable cue ID. Unmentioned and manually edited cues stay put."""
    existing = {}
    times = store.times(project)
    for lane in project.tracks:
        if sheet := _sheet(lane, step["picture"]):
            if not isinstance(sheet.get("cues"), list):
                raise ProjectError("This track has an invalid cue sheet.")
            for row in sheet["cues"]:
                if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] in existing:
                    raise ProjectError("Check the video track for duplicate or missing cue IDs.")
                existing[row["id"]] = (lane, row)
    changed = []
    for cue in step["cues"]:
        old = existing.get(cue["id"])
        if old:
            lane, row = old
            ids = row.get("clips")
            if (lane.kind != "effects" or lane.layout != "anchored" or hidden(lane) or lane.mute or lane.extra.get(LOCKED)
                    or not isinstance(ids, list) or not ids or len(ids) > video_sync.MAX_CLIPS
                    or type(row.get("importance")) not in (int, float) or not 0 <= row["importance"] <= 1
                    or any(not isinstance(cid, str) or cid not in lane.clips or cid not in project.clips
                           or project.clip(cid).track != lane.id or project.clip(cid).extra.get(LOCKED)
                           or project.clip(cid).extra.get("video_cue") != cue["id"] for cid in ids)
                    or len(set(ids)) != len(ids) or row.get("revision") != _signature(project, ids)
                    or any(clip.placement.get("anchor") in ids for clip in project.clips.values())):
                raise ProjectError("This cue was edited, locked or removed. Review its clips before replacing it.")
            if row.get("request") == revision([cue, step.get("effects_model")]):
                continue
            if any(times[cid][0] < interval[0] - 1e-6 or sum(times[cid]) > interval[1] + 1e-6 for cid in ids):
                raise ProjectError("The existing cue extends outside this selection. Select the entire cue.")
        changed.append((cue, old))
    return changed


def _source_request(cue, step):
    # Pan, intensity and provenance revisions do not need a new recording.
    controls = {k: v for k, v in cue.items() if k not in {
        "id", "name", "importance", "pan", "level_db", "gain_db", "fade_in_s", "fade_out_s", "lane", "within_s",
        "evidence", "basis", "timing_review", "requested_text"}}
    return revision([step.get("effects_model"), controls])


def _provider(setting):
    return dict(plugin_id=setting.plugin.id, plugin_version=setting.plugin.manifest.version,
                options_fingerprint=revision([setting.startup, setting.values]))


def _plan(executor, project, step, changed, t):
    """Negotiate local providers first. A model's declared maximum controls span tiling."""
    executor.refresh()
    ready = executor.ready()
    bank, settings, notices, groups = {}, {}, [], {}
    prompts = Counter(cue["sound"].strip() for cue, _ in changed)
    for cue, old in sorted(changed, key=lambda item: -item[0]["importance"]):
        if old and old[1].get("source_request") == _source_request(cue, step):
            continue
        prompt = cue["sound"].strip()
        interval = cue["end_s"] - cue["at_s"] if "end_s" in cue else cue.get("duration_s", 1.5)
        design = sound_design.Design.of(cue)
        requested = round(design.source_seconds(interval), 6)
        request = dict(op=OP, args=dict(prompt=prompt))
        worker, destination = model_parameters.resolve(
            executor, project, OP, executor.binding(OP).needs(request, project), t, ready=ready, args=request["args"],
            name=step.get("effects_model"))
        if not worker:
            return None, dict(action="video-setup", title=t("Choose a sound effects model", "选择音效模型"),
                              detail=OP, links=[destination], provider_target=(OP, "effects_model"))
        if worker.id not in settings:
            settings[worker.id] = model_parameters.bind(executor, worker, OP, project.id, {}, t)
            lic = worker.manifest.licence
            if lic.commercial_use == "no" or lic.outputs == "non-commercial":
                notices.append(t(f"{worker.name} is for non-commercial use only.", f"{worker.name} 仅限非商业用途。"))
        previous = old[1].get("provenance") if old else None
        if isinstance(previous, dict) and any(previous.get(k) != v for k, v in _provider(settings[worker.id]).items()):
            notice = t("The effects model, version or settings changed. Regenerated sounds may differ.",
                       "音效模型、版本或设置已更改。重新生成的音效可能不同。")
            if notice not in notices:
                notices.append(notice)
        maximum = min(MAX_SOURCE_S, worker.op(OP).max_s or MAX_SOURCE_S)
        if "source_duration_s" in cue:
            seconds = cue["source_duration_s"]
            if seconds > maximum:
                raise ProjectError(f"Cue {cue['id']} requests a longer take than the model supports ({maximum:g} s).")
        elif "source_in_s" in cue or "seed" in cue:
            # A pinned recording must not change when the agent revises its trim or playback speed.
            seconds = maximum
        else:
            seconds = min(maximum, max(.25, requested))
        if design.source_in_s >= seconds:
            raise ProjectError("The source trim is outside this model's available take.")
        # Keep pinned seeds independent of other cues sharing the same prompt.
        if "seed" in cue:
            seeds = (cue["seed"],)
        elif "take" in cue:
            seeds = (1, 2, 3)
        else:
            seeds = (1, 2) if prompts[prompt] > 1 or requested > seconds or cue["importance"] >= .8 else (1,)
        keys = tuple((worker.id, prompt, seconds, seed) for seed in seeds)
        groups[cue["id"]] = keys
        for key in keys:
            bank[key] = None
    jobs = [dict(op=OP, plugin=plugin, args=dict(prompt=prompt, dur_s=seconds, start_s=0., seed=seed))
            for plugin, prompt, seconds, seed in bank]
    if len(jobs) > MAX_JOBS:
        raise ProjectError(f"Request at most {MAX_JOBS} distinct generated takes per preview.")
    if jobs:
        executor.check(project.id, jobs)
    return (jobs, settings, notices, groups), None


def _pool(executor, project, jobs, settings, cancel, t):
    """The executor owns cost tracking, cache, cancellation and provider validation."""
    pool = {}
    for i in range(0, len(jobs), BATCH_SIZE):
        _check(cancel)
        for setting in settings.values():
            setting.check(executor, t)
        batch = jobs[i:i + BATCH_SIZE]
        sources = arrangement._sources(executor, project, batch, cancel, t)
        for job, key in zip(batch, sources, strict=True):
            _check(cancel)
            args = job["args"]
            pool[job["plugin"], args["prompt"], args["dur_s"], args["seed"]] = key
    return pool


def _source_levels(project, artifacts, interval, cancel):
    """Activity by short time window. Leave space for speech and existing reference audio."""
    tracks = {tr.id for tr in mixdown.playing_tracks(project) if tr.kind in {"dialogue", "reference"} and tr.clips}
    if not tracks:
        return lambda *_: -math.inf
    stream = Timeline(project, artifacts, tracks, pad_to_s=interval[1])
    hop = round(.1 * stream.rate)
    levels = []
    for block in stream.blocks(hop, start=round(interval[0] * stream.rate), stop=round(interval[1] * stream.rate)):
        _check(cancel)
        levels.append(10 * math.log10(float(np.mean(np.square(block))) + 1e-12))

    def level(at, length):
        first = max(0, math.floor((at - interval[0]) * stream.rate / hop))
        last = math.ceil((at + length - interval[0]) * stream.rate / hop)
        return max(levels[first:last], default=-math.inf)

    return level


def _density(store, project, step, replacing):
    """Count distinct cues, including saved clips at their current audible positions."""
    times = store.times(project)
    windows = []
    for track in mixdown.playing_tracks(project):
        if hidden(track) or not _sheet(track, step["picture"]):
            continue
        for clip in mixdown.unmuted_clips(project, track):
            ident = clip.extra.get("video_cue")
            if isinstance(ident, str) and ident not in replacing:
                at, length = times[clip.id]
                if length > 0:
                    windows.append((at, at + length, ident))
    for cue in step["cues"]:
        if cue["id"] in replacing:
            at = cue["at_s"]
            windows.append((at, cue.get("end_s", at + cue.get("duration_s", .25)), cue["id"]))

    def count(at, length):
        return len({ident for start, end, ident in windows if start < at + length and end > at})

    return count


def _lane(project, picture, span, t, name=None):
    layer = "ambience" if span else "effects"
    for track in project.tracks:
        sheet = _sheet(track, picture)
        if (sheet and sheet.get("lane") == name and (name or track.extra.get("layer") == layer)
                and track.kind == "effects" and track.layout == "anchored"
                and not track.mute and not track.extra.get(LOCKED) and not hidden(track)):
            return track
    label = t("Video layers", "视频环境声") if span else t("Video effects", "视频音效")
    sheet = dict(schema="cues/1", picture=picture, cues=[])
    if name:
        sheet["lane"] = name
    track = Track(project.next_track_id(), name or label, "effects", extra=dict(layer=layer, video_sheet=sheet))
    project.tracks.append(track)
    hidden_last(project)
    return track


def _choices(store, takes, cue):
    """Choosing another take keeps the same clip trims, gain and sync point.

    Match the alternative to the primary source clock. Retain the unmodified
    model output as a provenance input, including its original licence.
    """
    primary = takes[0]
    keys = [primary.key]
    for choice in takes[1:]:
        if "peak_s" in cue:
            delta = primary.peak - choice.peak
        elif "end_s" in cue or "source_in_s" in cue:
            delta = 0.
        else:
            delta = primary.attack - choice.attack
        audio, rate = mixdown.read_take(store.recording_path(choice.key), {"end_s": choice.seconds})
        frames = round(rate * primary.seconds)
        shift = round(rate * delta)
        dest, src = max(0, shift), max(0, -shift)
        n = min(frames - dest, len(audio) - src)
        if n <= 0:
            continue
        data = np.zeros((frames, audio.shape[1]), dtype=np.float32)
        change = min(primary.rms_db - choice.rms_db, primary.peak_db - choice.peak_db)
        data[dest:dest + n] = audio[src:src + n] * 10 ** (change / 20)
        if np.max(np.abs(data)) < .0001:
            continue
        record = store.artifacts.record(choice.key)
        key = store.artifacts.put_bytes(
            preview.wav(data, rate), "wav", origin="made", op=ACTION, inputs=[choice.key],
            licence=record.get("licence"), args=dict(shift_s=delta, gain_db=change, training_allowed=False))
        if key not in keys and (key == choice.key or store.artifacts.record(key).get("inputs") == [choice.key]):
            keys.append(key)
    return keys


def _takes(store, cue, keys, pool, cache, cancel):
    """Process before measuring, since trims, speed and filtering can all move a landmark."""
    design = sound_design.Design.of(cue)
    candidates = []
    for key in keys:
        _check(cancel)
        raw, seconds = pool[key], key[2]
        if "duration_s" in cue:
            seconds = min(seconds, design.source_seconds(cue["duration_s"]))
        limit = (seconds - design.source_in_s) / design.speed
        quiet = "level_db" in cue
        recipe = raw, seconds, design, quiet
        if recipe not in cache:
            out = design.render(store.artifacts, raw, seconds)
            cache[recipe] = video_sync.measure(out, store.recording_path(out), limit, quiet=quiet)
        if take := cache[recipe]:
            candidates.append((take, key[3]))
    if not candidates:
        raise ProjectError("An effect was silent. Change its description or choose another model.")
    span = "end_s" in cue and "peak_s" not in cue
    candidates.sort(key=lambda item: -item[0].seconds if span else -item[0].contrast_db)
    rank = cue.get("take", 1)
    if rank > len(candidates):
        raise ProjectError("There were not enough audible takes. Select an earlier take.")
    # A worker can return identical audio for multiple seeds.
    selected = candidates.pop(rank - 1)
    seeds = {}
    for take, seed in [selected, *candidates]:
        seeds.setdefault(take, seed)
    return list(seeds), seeds


def _mix_controls(store, clip, cue, first, last):
    """Keep the automatic mix point so clearing an override exactly restores it."""
    base = clip.extra["video_mix"]
    delta = (cue["importance"] - base["importance"]) * video_sync.DYNAMIC_RANGE_DB
    clip.name = cue.get("name", cue["sound"].strip()[:80])
    clip.pan = cue["pan"]
    duration = clip.trim["end_s"] - clip.trim["start_s"]
    for key, edge in (("fade_in_s", first), ("fade_out_s", last)):
        if edge:
            clip.trim[key] = min(duration, cue.get(key, base[key]))
    if base.pop("compensated", False):
        clip.takes = [sound_design.original(store.artifacts, key) for key in clip.takes]
    gain = base["gain_db"] + delta
    if "level_db" in cue:
        gain = cue["level_db"] - sound_design.peak_db(store.artifacts, clip.take, clip.trim)
    gain += cue.get("gain_db", 0.)
    clip.gain_db = round(float(np.clip(gain, -60., 24.)), 2)
    if "level_db" in cue and not -60. <= gain <= 24.:
        # Keep the project fader within its editable range even for very quiet source slices.
        clip.takes = [sound_design.compensate(store.artifacts, key, clip.trim["end_s"], gain - clip.gain_db)
                      for key in clip.takes]
        base["compensated"] = True


def _compose(chat, step, changed, interval, pool, groups, settings, cancel, previous=None):
    edit = preview.Edit(chat.studio, chat.project, chat.t)
    if previous is not None:
        # Branch the private preview. The original saved project remains the single undo target.
        edit.after = deepcopy(previous.after)
        removed = chat.audio_review.removed
        if removed:
            for lane in edit.after.tracks:
                if sheet := _sheet(lane, step["picture"]):
                    for row in list(sheet["cues"]):
                        if row["id"] in removed:
                            for cid in row["clips"]:
                                if cid in edit.before.clips or cid not in previous.affected:
                                    raise ProjectError("Cannot remove saved material from this preview.")
                                lane.clips.remove(cid)
                                del edit.after.clips[cid]
                            sheet["cues"].remove(row)
            saved_tracks = {track.id for track in edit.before.tracks}
            edit.after.tracks = [tr for tr in edit.after.tracks if tr.clips or tr.id in saved_tracks]
    project, store = edit.after, edit.store
    original = _source_levels(edit.before, store.artifacts, interval, cancel) if groups else None
    density = _density(store, project, step, groups) if groups else None
    repeats = Counter()
    markers, retired = [], []
    aligned, processed = {}, {}

    def attach(lane, cue, ids, provenance, **sync):
        if len(edit.affected) + len(ids) > video_sync.MAX_CLIPS:
            raise ProjectError("Too many clips in one preview. Select a shorter range.")
        edit.affected.update(ids)
        marker = dict(cue, clips=ids, takes=len(project.clip(ids[0]).takes), **sync)
        markers.append(marker)
        lane.extra["video_sheet"]["cues"].append(dict(marker, provenance=provenance,
                                                     request=revision([cue, step.get("effects_model")]),
                                                     source_request=_source_request(cue, step), revision=_signature(project, ids)))

    for cue, old in sorted(changed, key=lambda item: item[0]["at_s"]):
        _check(cancel)
        prompt = cue["sound"].strip()
        span = "end_s" in cue and "peak_s" not in cue
        prior_ids = []
        track = _lane(project, step["picture"], span, chat.t, cue.get("lane"))
        if old:
            prior, row = old
            former = project.track(prior.id)
            former.extra["video_sheet"]["cues"].remove(row)
            prior_ids = row["clips"]
            if former is not track:
                for cid in prior_ids:
                    former.clips.remove(cid)
                    track.clips.append(cid)
                    project.clip(cid).track = track.id
        if cue["id"] not in groups:
            for i, cid in enumerate(prior_ids):
                _mix_controls(store, project.clip(cid), cue, i == 0, i == len(prior_ids) - 1)
            attach(track, cue, prior_ids, row.get("provenance", {}),
                   **{k: row[k] for k in ("sync_offset_s", "uncertain") if k in row})
            continue
        keys = groups[cue["id"]]
        takes, seeds = _takes(store, cue, keys, pool, processed, cancel)
        if "take" not in cue and "seed" not in cue:
            index = repeats[prompt] % len(takes)
            repeats[prompt] += 1
            takes = takes[index:] + takes[:index]
        # A selected take, unlike an automatic variation, stays pinned throughout a tiled span.
        parts = list(video_sync.align(cue, takes[:1] if "take" in cue else takes, interval))
        if len(edit.affected) + len(parts) > video_sync.MAX_CLIPS:
            raise ProjectError("Too many clips in one preview. Select a shorter range.")
        retired.extend((track, cid) for cid in prior_ids[len(parts):])
        ids = []
        for i, part in enumerate(parts):
            _check(cancel)
            overlap = density(part.at, part.duration)
            gain = video_sync.level(part, cue["importance"], overlap, original(part.at, part.duration))
            # Keep stable IDs for revised clips. Retire surplus IDs only
            # after every new clip in this draft has been allocated.
            cid = prior_ids[i] if i < len(prior_ids) else project.next_clip_id()
            alignment = (tuple(takes), part.take.key, span, "peak_s" in cue, "source_in_s" in cue)
            if alignment not in aligned:
                options = [part.take, *(other for other in takes if other.key != part.take.key)]
                aligned[alignment] = _choices(store, options, cue)
            clip = Clip(cid, track.id, "effect", name=prompt[:80], takes=list(aligned[alignment]),
                        payload=dict(prompt=prompt), placement=dict(start_s=part.at), trim=part.trim,
                        pan=cue.get("pan", 0.), gain_db=gain,
                        extra=dict(video_cue=cue["id"], layer=track.extra.get("layer"), training_allowed=False))
            clip.extra["video_mix"] = dict(gain_db=gain, importance=cue["importance"],
                                           fade_in_s=part.attack, fade_out_s=part.release)
            _mix_controls(store, clip, cue, i == 0, i == len(parts) - 1)
            if i >= len(prior_ids):
                track.clips.append(clip.id)
            project.clips[clip.id] = clip
            ids.append(clip.id)
        sync = {}
        if not span:
            sync["sync_offset_s"] = cue.get("peak_s", cue["at_s"]) - parts[0].at
            sync["uncertain"] = (bool(cue.get("timing_review")) or ("source_in_s" not in cue and (
                parts[0].take.contrast_db < 9 or not video_sync.HOP_S <= cue["within_s"] <= .09)))
        plugin, _, seconds, _ = keys[0]
        setting = settings[plugin]
        primary = parts[0].take
        provenance = dict(**_provider(setting),
                          seeds=[key[3] for key in keys], primary_seed=seeds[primary], source_duration_s=seconds,
                          attack_s=primary.attack, peak_s=primary.peak)
        attach(track, cue, ids, provenance, **sync)
    for track, cid in retired:
        track.clips.remove(cid)
        del project.clips[cid]
    if previous is not None:
        edit.affected.update(previous.affected.intersection(project.clips))
        if len(edit.affected) > video_sync.MAX_CLIPS:
            raise ProjectError("Too many clips for one revised preview.")
        updated = {marker["id"] for marker in markers}
        carried = {project.clip(cid).extra.get("video_cue") for cid in edit.affected} - updated
        for lane in project.tracks:
            if sheet := _sheet(lane, step["picture"]):
                for row in sheet["cues"]:
                    if row["id"] in carried:
                        markers.append({k: v for k, v in row.items()
                                        if k not in {"provenance", "source_request", "request", "revision"}})
        markers.sort(key=lambda m: m["at_s"])
    store.settle(project)
    edit.stackable = True
    if not markers:
        raise ProjectError("Discard the preview to remove all proposed effects.")
    edit.focus_at = markers[0]["at_s"]
    layers = {tr.id for tr in project.tracks if _sheet(tr, step["picture"]) and not hidden(tr)}
    return edit, layers, markers


def prepare(chat, steps):
    step, = steps
    project, t = chat.project, chat.t
    executor = chat.studio.workflow.plans
    ref = project.reference or {}
    if ref.get("artifact") != step["picture"] or ref.get("kind") != "video":
        raise ProjectError("The picture changed. Choose the current video.")
    if project.extra.get(LOCKED) or project.extra.get("approved") or project.extra.get("link") or any(tr.solo for tr in project.tracks):
        raise ProjectError("Choose an editable project and turn off Solo before adding effects.")
    interval = step.get("range_s") or (0., ref["duration_s"])
    review = getattr(chat, "audio_review", None)
    previous = review.previous() if review else None
    changed = _changes(executor.store, previous.after if previous else project, step, interval)
    title = t("Sound for picture", "视频配音效")
    if not changed and not (review and review.removed):
        return dict(action=ACTION, title=title, detail=t("These cues are already on the timeline.", "这些音效已在时间线上。"))
    plan, setup = _plan(executor, project, step, changed, t)
    if setup:
        return setup
    jobs, settings, notices, groups = plan
    details = [f"{cue['at_s']:.3f} s · {cue['sound']}" for cue, _ in changed]
    models = ", ".join(setting.plugin.name for setting in settings.values())
    cue_count = "1 cue" if len(changed) == 1 else f"{len(changed)} cues"
    job_count = "1 take" if len(jobs) == 1 else f"{len(jobs)} takes"
    detail = t(f"{cue_count} · {job_count} · {models}", f"{len(changed)} 个音效 · {len(jobs)} 个片段 · {models}")
    if not jobs:
        detail = t(f"Adjust {len(changed)} existing cues", f"调整 {len(changed)} 个现有音效")
    if review:
        if review.removed:
            count = len(review.removed)
            detail = t(f"Remove {count} proposed cue(s)", f"移除 {count} 个试听音效") + (" · " + detail if changed else "")
        notices.append(t("The agent can review newly generated effects while audio sharing is enabled.",
                         "启用音频共享时，智能体可试听本次新生成的音效。"))
        if review.critique:
            details.insert(0, t("Agent feedback", "智能体反馈") + " — " + review.critique)
            detail = t("Revised preview", "修改后的试听") + " · " + detail
    warning = " ".join(notices)

    def render(cancel):
        _check(cancel)
        preview.verify(executor.store, project)
        preview.verify_media(executor.store, [step["picture"]], t)
        pool = _pool(executor, project, jobs, settings, cancel, t)
        edit, layers, markers = _compose(chat, step, changed, interval, pool, groups, settings, cancel, previous)
        edit.lines = [f"1. {title} · {detail}"]
        samples = [(t("Original", "原混音"), project, None), (t("Preview mix", "试听混音"), edit.after, None),
                   (t("Effects only", "仅音效"), edit.after, layers)]
        audio = [chat.studio.listen(label, mix_audio.Track(p, edit.store.artifacts, selected=selected, interval=interval))
                 for label, p, selected in samples]
        _check(cancel)
        preview.verify(executor.store, project)
        cautions = []
        for kind, en, zh in (
            ("sampled", "Only sampled, timing may be off by up to {gap:.2f} s", "仅抽帧估计，时间可能相差 {gap:.2f} 秒"),
            ("unconfirmed", "Could not confirm the event on closer inspection", "放大检查未能确认事件"),
            (None, "Check approximate timing", "请核对同步情况"),
        ):
            check = [m for m in markers if m.get("uncertain") and m.get("timing_review") == kind]
            if check:
                times = ", ".join(f"{m['at_s']:.2f}" for m in check[:5])
                if len(check) > 5:
                    times += " …"
                why = t(en, zh).format(gap=max(m["within_s"] for m in check))
                cautions.append(t(f"{why} at {times} s.", f"{why}（{times} 秒）。"))
        note = " ".join(filter(None, [warning, *cautions]))
        card = edit.offer(ACTION, title, detail, details=details, audio=audio, warning=note)
        if review:
            review.capture(edit, groups)
        execute = card["execute"]

        def apply():
            keys = {key for cid in edit.affected for key in edit.after.clip(cid).takes}
            preview.verify_media(edit.store, keys | {step["picture"]}, t)
            return execute()

        video = dict(picture=step["picture"], start_s=interval[0], end_s=interval[1], cues=markers)
        return dict(card, video=video, execute=apply)

    return dict(action=ACTION, title=title, detail=detail, details=details, warning=warning,
                confirm=t("Render preview", "生成试听"), render=render)
