"""Advisory acoustic evidence for one bounded take. No model can mark or replace a take here."""
from __future__ import annotations

import json
import math
from string import ascii_uppercase

import soundfile as sf

from kakapo import config, llm, moss_audio


def public_evidence(values):
    """Only categorical outcomes can enter an assistant turn."""
    return dict(advisory=True, **{key: values[key] for key, (_, labels) in moss_audio.QUESTIONS.items()
                                 if values.get(key) in (*labels, "unclear")})


def _choice(scores, labels):
    if len(scores) != len(labels) or not all(math.isfinite(x) for x in scores):
        return "unclear"
    best = max(scores)
    return labels[scores.index(best)] if scores.count(best) == 1 else "unclear"


def _listen(provider, path, script, direction, background):
    with sf.SoundFile(path) as audio:
        sr = audio.samplerate
        if not (8000 <= sr <= 192000 and 1 <= audio.channels <= 8 and .32 * sr <= len(audio) <= moss_audio.MAX_SEC * sr):
            return None
        samples = moss_audio.waveform(audio.read(dtype="float32"), sr)

    inputs = {}
    if script:
        inputs.update(delivery=script, words=script)
        if direction:
            inputs["fit"] = json.dumps(dict(script=script, direction=direction), ensure_ascii=False, separators=(",", ":"))
    if background:
        inputs["background"] = ""
    questions = moss_audio.QUESTIONS
    checks = {key: (prompt + inputs[key], ascii_uppercase[:len(labels)]) for key, (prompt, labels) in questions.items() if key in inputs}
    scores = provider.listen(samples, checks)
    return dict(advisory=True, **{key: _choice(scores[key], questions[key][1]) for key in checks})


def attach(report, project, path, *, script=None, direction=None, background=False, provider=None):
    """Use only the reviewer permitted by this project. Preserve independent checks and their decisions."""
    if getattr(project, "policy", None) != "personal" or not (script or background):
        return
    try:
        if provider is None:
            provider = llm.reviewer_completion(project)
        folder = getattr(provider, "folder", None)
        if not folder or not llm.can_listen(folder):
            return
        script = script.strip() if isinstance(script, str) else ""
        direction = direction.strip() if isinstance(direction, str) else ""
        if not (script or background):
            return
        heard = None
        if len(script) <= 660 and len(direction) <= 470:
            heard = _listen(provider, path, script, direction, background)
        if heard:
            report["evidence"]["listening"] = heard
            report["checked"].append("listening")
            report["models"]["listening"] = config.llm_label(folder)
            report["uncertain"]["listening"] = "experimental_listening"
        else:
            report["missing"]["listening"] = "select_one_short_take"
    except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        report["missing"]["listening"] = "audio_reviewer_unavailable"
    if report["recommendation"] == "accept":
        report["recommendation"] = "ask"


def summary(report, t):
    heard = report.get("evidence", {}).get("listening")
    if not heard:
        return ""
    parts = []
    if "delivery" in heard:
        label = heard["delivery"]
        estimate = t(label, dict(moss_audio.DELIVERY).get(label, "无法确定情绪"))
        parts.append(t(f"closest of {len(moss_audio.DELIVERY)} delivery labels · {estimate}", f"在 {len(moss_audio.DELIVERY)} 种语气中最接近：{estimate}"))
        if heard["words"] == "possible_difference":
            parts.append(t("check wording against the script", "请核对原文"))
        if heard.get("fit") == "possible_conflict":
            parts.append(t("check the acting direction", "请核对表演要求"))
    if "background" in heard:
        label = heard["background"]
        parts.append(t(f"background voices by half of the clip · {label}", "按前后半段判断背景人声 · " + dict(moss_audio.BACKGROUND).get(label, "无法确定")))
    name = (report.get("models") or {}).get("listening") or ""
    return t(f"{name} listening estimate".strip(), f"{name} 试听参考".strip()) + " · " + " · ".join(parts)
