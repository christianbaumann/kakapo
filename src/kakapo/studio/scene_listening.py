"""Optional read-only evidence about speech takes in a staged scene.

Keep the original signal checks independent of the selected acoustic reviewer.
Only measured values, finding codes and bounded categorical answers may reach
the scene planner. No transcript, script, file path or model response text.
"""

from __future__ import annotations

from kakapo import audio_review, cancellation, config, llm
from kakapo.reviewer import Review, listener, speech

from . import listening


class Session:
    """Pin one eligible local reviewer for the scene, including a choice of none."""

    def __init__(self, project):
        self.provider = self.label = None
        if getattr(project, "policy", None) != "personal":
            return
        try:
            provider = llm.reviewer_completion(project)
            folder = getattr(provider, "folder", None)
            if folder and callable(getattr(provider, "listen", None)) and llm.can_listen(folder):
                self.label = config.llm_label(folder)
                self.provider = provider
        except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
            # The selected model may have been moved or be incomplete. No fallback.
            return


def available(project):
    """Display name of the eligible listener, without loading a model."""
    return Session(project).label


def inspect(studio, project, clip, line, cancel, *, session=None):
    """Review the actual narration artifact, never a caller-supplied audio path."""
    with cancellation.using(cancel):
        missing = dict(status="partial", issues=[], signal={}, listening={}, checked=[], missing=["signal", "listening"])
        # Book narration consists of whole takes. Do not judge a hidden portion
        # of a trimmed recording against the complete script.
        if (clip.kind != "speech" or clip.status != "ok" or not clip.take or clip.mute
                or clip.trim.get("start_s") or clip.trim.get("end_s") is not None or clip.trim.get("fade_in_s") or clip.trim.get("fade_out_s")):
            return missing
        artifacts = studio.workflow.plans.artifacts
        try:
            path = artifacts.path(clip.take).resolve()
            if not path.is_relative_to(artifacts.root.resolve()):
                return missing
            signal = audio_review.measure(path)
        except (KeyError, OSError, RuntimeError, ValueError):
            return missing

        req = line.get("req") or line
        script = req.get("text") or line.get("text")
        result = audio_review.review(signal, script)
        whisper = speech.requests_whisper(req.get("words"))
        try:
            speech.acoustic_checks(path, signal, result, {}, whisper=whisper)
        except (OSError, RuntimeError, ValueError):
            # A secondary check can fail even when the signal scan succeeded.
            pass
        checked = result["checked"]
        issues = [issue["code"] for issue in result["issues"]]
        absent = [name for name in ("artifacts", "whisper") if name not in checked and (name != "whisper" or whisper)]
        heard = {}
        if not signal.get("fault"):
            cancellation.checkpoint()
            selected = session or Session(project)
            if selected.provider is not None:
                report = Review("audiobook", {}).result()
                listener.attach(report, project, path, provider=selected.provider, script=script,
                                direction=req.get("words") or listening.mood_target(line))
                if evidence := report["evidence"].get("listening"):
                    heard = listener.public_evidence(evidence)
                    checked.append("listening")
                    if heard.get("fit") == "possible_conflict":
                        issues.append("delivery")
                    if heard.get("words") == "possible_difference":
                        issues.append("words")
        if not heard:
            absent.append("listening")
        # An advisory words estimate does not replace an independent transcript.
        status = result["status"]
        if issues and status == "partial":
            status = "check"
        levels = {k: round(v, 3) if isinstance(v, float) else v for k, v in signal.items() if v is not None}
        return dict(status=status, issues=issues, signal=levels, listening=heard, checked=checked, missing=absent)
