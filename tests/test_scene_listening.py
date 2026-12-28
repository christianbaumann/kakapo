"""Scene review uses the staged speech take and a pinned, local, advisory listener."""

import json
from copy import deepcopy
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from kakapo import cancellation, llm
from kakapo.project.artifacts import ArtifactStore
from kakapo.project.model import Clip, Project
from kakapo.studio import scene_listening


@pytest.fixture
def scene(tmp_path, monkeypatch):
    store = ArtifactStore(tmp_path)
    studio = SimpleNamespace(workflow=SimpleNamespace(plans=SimpleNamespace(artifacts=store)))
    project = Project("p", "Test")
    path = tmp_path / "take.wav"
    sf.write(path, .1 * np.sin(np.arange(16000) * .1), 16000)
    clip = Clip("c1", "t1", kind="speech", takes=[store.put(path)])
    line = dict(text="Saved words", req=dict(text="Saved words", words="quiet, joyful"), res=dict(path="/private/stale.wav"))
    project.clips[clip.id] = clip
    calls = []

    def listen(samples, checks):
        calls.append((samples, checks))
        return dict(delivery=[1, 4, 0, 2], words=[0, 2], fit=[0, 2, 1])

    reviewer = SimpleNamespace(folder=tmp_path / "acoustic-reviewer", listen=listen)
    monkeypatch.setattr(llm, "reviewer_completion", lambda project: reviewer)
    monkeypatch.setattr(llm, "can_listen", lambda folder: folder == reviewer.folder)
    cancel = Event()

    def inspect(**kwargs):
        return scene_listening.inspect(studio, project, clip, line, cancel, **kwargs)

    return SimpleNamespace(inspect=inspect, calls=calls, reviewer=reviewer, project=project, clip=clip,
                           store=store, line=line, cancel=cancel)


def test_pinned_local_reviewer_uses_actual_takes_and_directions(scene, monkeypatch):
    assert scene_listening.available(scene.project) == "acoustic-reviewer"
    session = scene_listening.Session(scene.project)
    monkeypatch.setattr(llm, "reviewer_completion", lambda _: pytest.fail("reviewer selection changed"))
    before = deepcopy(scene.project.to_dict())
    result = scene.inspect(session=session)
    assert result["listening"] == dict(advisory=True, delivery="sad", fit="possible_conflict", words="possible_difference")
    assert "listening" in result["checked"] and result["status"] == "check"
    assert {"delivery", "words"} <= set(result["issues"])
    assert result["signal"]["seconds"] == 1.
    assert len(scene.calls) == 1 and scene.project.to_dict() == before
    samples, checks = scene.calls[0]
    assert samples.shape == (16000,)
    assert "quiet, joyful" in checks["fit"][0] and "Saved words" in checks["words"][0]
    public = json.dumps(result, allow_nan=False)
    for private in ("Saved words", "private", "joyful", "acoustic-reviewer", str(scene.store.root)):
        assert private not in public
    scene.line["req"].pop("words")
    scene.line["req"]["mood"] = "happy"
    scene.inspect(session=session)
    assert "happy" in scene.calls[1][1]["fit"][0]


def test_no_implicit_model_switch_if_listener_was_unavailable(scene, monkeypatch):
    monkeypatch.setattr(llm, "can_listen", lambda _: False)
    assert scene_listening.available(scene.project) is None
    session = scene_listening.Session(scene.project)
    monkeypatch.setattr(llm, "can_listen", lambda _: True)
    result = scene.inspect(session=session)
    assert not scene.calls and "signal" in result["checked"]
    assert result["listening"] == {} and "listening" in result["missing"]


def test_nonpersonal_policy_also_blocks_previously_pinned_listener(scene, monkeypatch):
    session = scene_listening.Session(scene.project)
    scene.project.policy = "commercial-safe"
    monkeypatch.setattr(llm, "reviewer_completion", lambda _: pytest.fail("private reviewer requested"))
    assert scene_listening.available(scene.project) is None
    result = scene.inspect(session=session)
    assert "listening" in result["missing"] and not scene.calls


def test_listener_failure_preserves_measurements_without_error_text(scene):
    def fail(*args):
        raise RuntimeError("/private/model/path")

    scene.reviewer.listen = fail
    result = scene.inspect()
    assert "signal" in result["checked"] and "listening" in result["missing"]
    assert "private" not in json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("seconds, amplitude", [(.1, .1), (1., .0), (1., np.nan)])
def test_short_and_damaged_takes_never_invent_delivery(scene, tmp_path, seconds, amplitude):
    path = tmp_path / "short.wav"
    sf.write(path, amplitude * np.sin(np.arange(round(16000 * seconds)) * .1), 16000, subtype="FLOAT")
    scene.clip.takes = [scene.store.put(path)]
    result = scene.inspect()
    assert not scene.calls and not result["listening"]
    assert "listening" in result["missing"]
    if amplitude != .1:
        assert result["status"] == "retry"
    json.dumps(result, allow_nan=False)


def test_missing_or_trimmed_audio_not_substituted_from_line_path(scene):
    scene.clip.trim["start_s"] = .25
    assert "signal" in scene.inspect()["missing"]
    scene.clip.trim.clear()
    scene.clip.takes = ["a" * 64]
    assert "signal" in scene.inspect()["missing"]
    assert not scene.calls


def test_cancellation_during_review_prevents_publishing_evidence(scene):
    def cancel(*args):
        scene.cancel.set()
        return {}

    scene.reviewer.listen = cancel
    with pytest.raises(cancellation.Stopped):
        scene.inspect()
