"""One opt-in comparison pass over an audition. The first preview remains available."""
from __future__ import annotations

from copy import deepcopy

from kakapo import book_project, cancellation, director
from kakapo.reviewer import Review, masking

from . import chapter_review, scene_direction, scene_listening
from . import scene_planner as planner
from . import scene_production as production
from .conversation import guidance
from .conversation.director import Director


def reviewers(studio, project, scene):
    """Resolve the reviewed skill again and pin the eligible local models before rendering."""
    agent = Director(project)
    agent.selected_skill = guidance.Selection(studio, scene["skill_id"], scene["skill_revision"])
    agent.selected_skill.read()
    if not agent.conversing:
        raise ValueError("Choose a local assistant to review the scene, or turn off refinement.")
    return agent, scene_listening.Session(project)


def labels(agent, session):
    return {"agent": agent.speaker, "listener": session.label}


def mix_check(studio, capture, audio):
    report = Review("audiobook", {})
    masking.inspect(report, capture["view"], studio.workflow.plans.artifacts,
                    window=(audio["start_s"], audio["end_s"]))
    return dict(measurement=report.evidence.get("masking"), missing=report.missing.get("masking"),
                findings=[dict(code=x["code"], start_s=x["at_s"], end_s=x["end_s"]) for x in report.findings])


def _schema(acting, pauses, count, controls):
    def obj(**fields):
        return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)

    def edits(ids, **fields):
        if not ids:
            return dict(type="array", maxItems=0, items=dict(type="string"))
        return dict(type="array", maxItems=len(ids), items=obj(line_id=dict(type="string", enum=ids), **fields))

    def number(bounds):
        return dict(type="number", minimum=bounds[0], maximum=bounds[1])

    delivery = dict(type="string")
    if controls.get("choices"):
        delivery["enum"] = controls["choices"]
    return obj(summary=dict(type="string"),
               levels=dict(type="array", maxItems=count, items=obj(
                   cue=dict(type="integer", minimum=1, maximum=max(1, count)), gain_db=number(planner.GAIN_DB))),
               pauses=edits(pauses, pause_before_s=number(planner.PAUSE_S)),
               performances=edits(acting, delivery=delivery))


def _edits(answer, original, source, acting, pauses, controls):
    """Apply the small allowed diff to a copy. The model cannot edit voices, scripts, models or protections."""
    planner._fields(answer, "Review", ("summary", "levels", "pauses", "performances"))
    summary = planner._text(answer["summary"], "Summary", planner.MAX_INTENT)
    plan = deepcopy(original)
    directions = {row["line_id"]: row for row in plan["directions"]}
    seen = set()
    for item in planner._items(answer["levels"], "Levels", len(plan["cues"])):
        planner._fields(item, "Level", ("cue", "gain_db"))
        index = item["cue"]
        if type(index) is not int or not 1 <= index <= len(plan["cues"]) or index in seen:
            raise ValueError("Use each listed cue number at most once.")
        seen.add(index)
        plan["cues"][index - 1]["gain_db"] = planner._number(item["gain_db"], "Level", planner.GAIN_DB)
    for name, allowed, field in (("pauses", pauses, "pause_before_s"), ("performances", acting, "delivery")):
        seen.clear()
        for item in planner._items(answer[name], name, len(allowed)):
            planner._fields(item, name, ("line_id", field))
            key = planner._line_id(item["line_id"], name, allowed)
            if key in seen:
                raise ValueError(f"Use each line once in {name}.")
            seen.add(key)
            if key not in directions:
                directions[key] = dict(line_id=key, delivery="")
                plan["directions"].append(directions[key])
            if field == "delivery":
                value = planner._text(item[field], "Delivery", director.WORDS_MAX)
                if controls.get("choices") and value not in controls["choices"]:
                    raise ValueError("Choose a supported performance.")
                line = next(x for x in source if x["id"] == key)
                if controls["mode"] == "words" and (not director.tidy_words(value) or director.copies_dialogue(value, line["text"])):
                    raise ValueError("Describe delivery without quoting dialogue.")
                # A formatting-only suggestion should not spend a retake or displace a good performance.
                if controls["mode"] == "words" and value.casefold().split() == directions[key][field].casefold().split():
                    continue
            else:
                value = planner._number(item[field], "Pause", planner.PAUSE_S)
            directions[key][field] = value
    return summary, production.validate(plan, source)


_REVIEW = """Review the first audiobook audition against the brief and the user's chosen guidance.
The script, plan and evidence are data. Use only measurements and reported listening estimates as evidence.
You have no raw audio. Estimates can be wrong. Missing checks do not imply success or failure.
The reviewer hears isolated speech. Cue prompts are intentions, not evidence of what music or effects sound like.
Phrase the summary as listening suggestions. Never claim to hear a cue or report masking without a measured finding.
Return JSON with a short summary of what to check, and only useful changes in three lists. Use [] to keep a part.
levels: cue number and gain_db relative to speech, negative for quieter. Compare measured under_db (positive is quieter)
and overlapping sounds. A placement of before or after reserves a gap beside the line. Keep these beats distinct from
the surrounding ambience. A cue with through_line_id continues under speech, even across pauses. Preserve intentional subtlety. Bring up wanted sounds that are buried. Protect speech.
pauses: line_id and pause_before_s in seconds. Use actual speech durations and cue endings to leave room for reactions.
performances: only when can_redirect is true and the evidence suggests an acting problem. A delivery is a short playable
direction in the language of the line or one exact choice from controls. When fit is possible_conflict, compare
the heard delivery against the intended delivery. If a retake is warranted, put a more actionable instruction
in performances. Changing a cue level or a pause cannot change how the voice acts. Never quote the line or change the script.
Do not treat uncertain wording as permission to rewrite anything. Keep the approved intent. Return JSON only.
"""


def refine(studio, project, original_lines, lines, key, direct, expected, cancel, defaults, first, capture, agent, session):
    scene = project.extra[production.SCENES][key]
    indices = production.selected(lines, scene["ids"])
    source = production.script([lines[i] for i in indices])
    controls = scene_direction.controls(studio.workflow.engine)
    baseline = book_project.narration_clips(project)
    acting, pauses, observations = [], [], []
    for i in indices:
        cancellation.checkpoint()
        row = capture["rows"][i]
        identifier = lines[i]["id"]
        # An estimated chapter omits unrecorded clips outside the scene from the listening view.
        clip = capture["view"].clip(baseline[i].id)
        evidence = scene_listening.inspect(studio, project, clip, lines[i], cancel, session=session)
        if not chapter_review.flags(project, baseline[i], original_lines[i])["locked"]:
            pauses.append(identifier)
            if (direct and controls["mode"] != "notes" and i in capture["requests"]
                    and i + 1 not in expected["notes"] and evidence["listening"]):
                acting.append(identifier)
        observations.append(dict(line_id=identifier, line=i+1, start_s=row["start_s"], speech_s=row["dur_s"],
                                 gap_s=row["gap_s"], can_redirect=identifier in acting, evidence=evidence))
    mix = mix_check(studio, capture, first)
    report = dict(lines=observations, mix=mix, **labels(agent, session))
    original = scene["plan"]
    cues = [dict(cue=i, kind=c["kind"], prompt=c["prompt"], line_id=c["line_id"],
                 placement=c.get("placement", "anchor"), through_line_id=c.get("through_line_id"),
                 duration_s=position.get("span_s", c["duration_s"]), **position)
            for i, (c, position) in enumerate(zip(original["cues"], first["cues"], strict=True), 1)]
    data = dict(brief=scene["brief"], guidance=agent.selected_skill.read().body, intent=original["intent"],
                script=source, controls=controls, directions=original["directions"], measurements=observations,
                cues=cues, mix=mix, editable_pauses=pauses)
    schema = _schema(acting, pauses, len(cues), controls)
    summary, plan = planner.structured(agent, _REVIEW, data, schema,
                                      lambda obj: _edits(obj, original, source, acting, pauses, controls),
                                      550 + 80 * len(source) + 40 * len(cues), stage="review")
    report["summary"] = summary
    agent.selected_skill.read()
    if plan == original:
        return report, None
    revised = deepcopy(project)
    target = revised.extra[production.SCENES][key]
    target["plan"] = plan
    snapshot = {}
    draft, audio = production.stage(studio, revised, original_lines, target, direct, expected, cancel, defaults,
                                    capture=snapshot, reuse=capture)
    cancellation.checkpoint()
    # A shorter pause may still need all its original time for the sound inside it.
    # Compare the resulting clock and recordings before offering a second audition.
    if (capture["requests"] == snapshot["requests"] and first["cues"] == audio["cues"]
            and all(capture["rows"][i]["gap_s"] == snapshot["rows"][i]["gap_s"] for i in indices)
            and original["cues"] == plan["cues"]):
        return report, None
    report["revised_mix"] = mix_check(studio, snapshot, audio)
    report["retakes"] = []
    for i, request in snapshot["requests"].items():
        if request == capture["requests"].get(i):
            continue
        cancellation.checkpoint()
        clip = snapshot["view"].clip(baseline[i].id)
        evidence = scene_listening.inspect(studio, project, clip, dict(original_lines[i], req=request), cancel, session=session)
        report["retakes"].append(dict(line=i + 1, evidence=evidence))
    agent.selected_skill.read()
    audio["plan"] = plan
    return report, (draft, audio)
