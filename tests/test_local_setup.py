"""Local setup follows a reviewed plan. Exercise HTTP jobs with tiny model folders."""
import struct
import threading
import time
from pathlib import Path

import pytest

from kakapo.runtime import chat_runtimes, chat_validation, external, files, local_setup, program_bundles, setup
from kakapo.settings import WorkspaceSettings
from kakapo.studio import chat_hub
from tests import test_external_models
from tests.test_external_models import chat, shot, vits, whisper
from tests.test_model_library import INSPECT, SCAN, gguf

desk = test_external_models.desk
SETUP = "/api/models/local/setup"


def test_scan_distinguishes_chat_from_unknown_gguf(desk):
    root = desk.tmp / "mixed"
    gguf(root / "unknown.gguf", arch="unknown")

    def string(s):
        return struct.pack("<Q", len(s)) + s

    data = struct.pack("<4sIQQ", b"GGUF", 3, 1, 2)
    for key, value in ((b"general.architecture", b"novel"), (b"tokenizer.chat_template", b"x" * 6000)):
        data += string(key) + struct.pack("<I", 8) + string(value)
    data += string(b"tensor") + struct.pack("<IQIQ", 1, 1, 0, 0)
    (root / "chat.gguf").write_bytes(data + bytes(-len(data) % 32 + 4))
    gguf(root / "pocket-tts-english-q8_0.gguf", "pocket_tts")
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert {r["reason"]: r["next_actions"] for r in rows} == {
        "chat_needs_server": ["chat_server", "browse"], "unrecognized": ["browse"], "incomplete": ["locate", "rescan"]}
    assert all(not row["token"] and not row["components"] and not row["actions"] for row in rows)


@pytest.mark.parametrize("make", [vits, whisper])
def test_immediate_setup_and_existing_setup_do_not_choose_roles(desk, make):
    folder = make(desk.tmp / "local")
    settings = WorkspaceSettings(desk.ws)
    before = settings.read()
    row = desk.inspect(folder)
    assert row["reason"] == "ready" and row["runtime_ready"]
    assert [c["kind"] for c in row["components"]] == ["environment"]
    body = {"token": row["token"]}
    assert desk.far.post(SETUP, json=body).status_code == 403
    desk.post(SETUP, {**body, "components": []}, 422)
    desk.post(SETUP, {**body, "copy_from": str(folder)}, 409)
    added = desk.post(SETUP, body)
    pid = added["id"]
    assert desk.wait(added["job"])["result"] == {"id": pid, "speech": pid if make == vits else None, "transcription": make == whisper}
    assert desk.inspect(folder)["reason"] == "registered"
    assert desk.wait(desk.post(SETUP, body)["job"])["result"]["id"] == pid
    assert settings.read() == before


def test_setup_rechecks_file_identity_and_consent(desk, monkeypatch):
    folder = vits(desk.tmp / "voice")
    body = {"token": desk.inspect(folder)["token"]}
    with monkeypatch.context() as m:
        m.setattr(setup, "_env_ready", lambda *a: False)
        desk.post(SETUP, body, 409)
    actual = local_setup.components
    for changes in (dict(license="changed terms"), dict(id="changed lock"), dict(download_bytes=1)):
        with monkeypatch.context() as m:
            m.setattr(local_setup, "components", lambda *a, **kw: [dict(c, **changes) for c in actual(*a, **kw)])
            desk.post(SETUP, body, 409)
    (folder / "vocab.json").write_text("{}")
    desk.post(SETUP, body, 409)
    assert not external.records(desk.ws)


def test_jobs_share_program_and_retry_after_failed_copy(desk, monkeypatch):
    root = desk.tmp / "local"
    for file in ("a.gguf", "b.gguf"):
        gguf(root / file)
    before = shot(root)
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert len(rows) == 2 and rows[0]["components"] == rows[1]["components"]
    program, env = rows[0]["components"]
    assert program["kind"] == "program" and program["download_bytes"] > 0 and program["copy"]["bytes"] > 0
    assert program["runtime_target"] == program["copy"]["runtime"] and env["runtime_target"] is None
    assert program["reusable"] and env["ready"] and "copy" in rows[0]["next_actions"]
    assert all(r["reason"] == "needs_components" and not r["token"] for r in rows)
    tokens = [desk.post(INSPECT, {"folder": row["folder"], "package": row["package"]})["token"] for row in rows]
    attempts, present = [], threading.Event()

    def copy(provider, folder, workspace, stopped, progress):
        assert provider.id == program["copy"]["runtime"] and provider.source == "bundled"
        attempts.append(folder)
        if len(attempts) == 1:
            raise ValueError("Program mismatch")
        time.sleep(.1)
        present.set()

    monkeypatch.setattr(program_bundles, "copy_program", copy)
    monkeypatch.setattr(files, "_noted", lambda *a: present.is_set())
    monkeypatch.setattr(setup, "set_up", lambda *a, **kw: pytest.fail("unexpected download"))
    jobs = [{"token": t, "copy_from": str(root)} for t in tokens]
    failed = desk.wait(desk.post(SETUP, jobs[0])["job"])
    assert failed["state"] == "failed" and failed["error"] == "Program mismatch"
    retry, = [r for r in desk.post(SCAN, {"folder": str(root)})["models"] if r["existing"]]
    assert retry["reason"] == "needs_components" and "setup" in retry["next_actions"]
    answers = [desk.post(SETUP, body) for body in jobs]
    for j in answers:
        result = desk.wait(j["job"])
        assert result["state"] == "done", result
    assert len(attempts) == 2 and shot(root) == before
    assert all(r["reason"] == "registered" for r in desk.post(SCAN, {"folder": str(root)})["models"])


def test_chat_setup_cancel_retry_and_changed_token(desk, monkeypatch):
    folder = chat(desk.tmp / "chat")
    monkeypatch.setattr(chat_hub, "local_runtime", lambda p: "torch")
    ready, started = threading.Event(), threading.Event()
    monkeypatch.setattr(chat_runtimes, "ready", lambda *a: ready.is_set())
    checked = []
    monkeypatch.setattr(chat_validation, "check", lambda p, runtime: checked.append((p, runtime)))

    def prepare(runtime, stop):
        if not started.is_set():
            started.set()
            while not stop():
                time.sleep(.01)
            raise setup.Stopped
        ready.set()

    monkeypatch.setattr(chat_runtimes, "prepare", prepare)
    settings = WorkspaceSettings(desk.ws)
    before = settings.read()
    row = desk.inspect(folder)
    assert row["reason"] == "needs_components"
    assert row["components"][0]["runtime_target"] is None  # this adapter has no independent version manager
    body = {"token": row["token"]}
    jid = desk.post(SETUP, body)["job"]
    assert started.wait(5)
    desk.post(f"/api/plugins/jobs/{jid}/cancel")
    assert desk.wait(jid)["state"] == "stopped"
    result = desk.wait(desk.post(SETUP, body)["job"])
    assert result["result"] == {"folder": str(folder), "runtime": "torch"}, result
    assert settings.read() == before and checked == [(Path(folder), "torch")] and not external.records(desk.ws)
    (folder / "tokenizer.json").write_text("{}")
    desk.post(SETUP, body, 409)


def test_cli_narrator_rechecks_after_prompt_and_install_only_accepts_bundled_names(desk, monkeypatch):
    from kakapo import models, narrators
    from kakapo.runtime import registry

    folder = vits(desk.tmp / "voice")
    pid = desk.add(folder)
    assert desk.act(pid, "test")["state"] == "done"
    reg = registry.load(workspace=desk.ws)
    monkeypatch.setattr(models, "llm_room", lambda: {"where": "mac", "name": "", "total_gb": 32, "room_gb": 24})
    rows = narrators.ranked(narrators.options(reg, desk.ws))
    number = next(n for n, row in enumerate(rows, 1) if row["plugin"] == pid)
    answers = iter((str(number), ""))

    def change_while_choosing(prompt):
        (folder / "vocab.json").write_text("{}")
        return next(answers)

    assert narrators.choose(reg, desk.ws, answer=change_while_choosing) is None
    with pytest.raises(SystemExit) as exc:
        models.main(["install", "--narrate", pid])
    assert exc.value.code == 2 and narrators.saved(desk.ws) is None


def test_steps_cli_requires_test_before_new_local_choice(desk, monkeypatch):
    from kakapo import config
    from kakapo.services import steps

    monkeypatch.setattr(config, "enter_workspace", lambda: None)
    pid = desk.add(whisper(desk.tmp / "listener"))
    assert steps.main(["--set", f"asr={pid}"]) == 1
    assert steps.chosen("asr") is None
    assert desk.act(pid, "test")["state"] == "done"
    steps.choose("asr", pid)
    assert steps.chosen("asr") == pid
    steps.choose("asr", None)
    assert steps.chosen("asr") is None


def test_approved_reuse_never_falls_back_to_download(desk, monkeypatch):
    folder = desk.tmp / "audio"
    gguf(folder / "voice.gguf")
    plugin = desk.plugin(desk.add(folder))

    def unexpected(*a, **kw):
        pytest.fail("a missing reviewed component must never silently trigger another install")

    with pytest.raises(setup.SetupError, match="download"):
        setup.set_up(plugin, desk.ws, run=unexpected, fetch=unexpected, allow_download=False)
    monkeypatch.setattr(setup, "_env_ready", lambda *a: False)
    with pytest.raises(setup.SetupError, match="environment is missing"):
        setup.set_up(plugin, desk.ws, run=unexpected, fetch=unexpected, allow_env_install=False)
