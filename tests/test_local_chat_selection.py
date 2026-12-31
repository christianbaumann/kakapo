"""External chat role selection requires the bounded test of the actual checkpoint and worker."""
import threading
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from kakapo import config, director_profile, llm_builtin, memory
from kakapo.runtime import chat_discovery, chat_runtimes
from kakapo.settings import WorkspaceSettings
from kakapo.studio import chat_hub, models_api
from tests.test_external_models import chat


@pytest.fixture
def studio(tmp_path, monkeypatch):
    for name in ("KAKAPO_LLM_PATH", "KAKAPO_REVIEWER_PATH", "KAKAPO_ASSISTANT", "KAKAPO_LOCAL_TRANSLATION"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KAKAPO_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("KAKAPO_MODELS", str(tmp_path / "models"))
    model = chat(tmp_path / "my-folder")
    binding = {"version": "first", "python": None}
    monkeypatch.setattr(chat_hub, "local_runtime", lambda p: "torch")
    monkeypatch.setattr(chat_runtimes, "label", lambda _: "torch")
    monkeypatch.setattr(chat_runtimes, "ready", lambda *a: True)
    monkeypatch.setattr(chat_discovery, "_binding", lambda *a: binding)
    monkeypatch.setattr(llm_builtin, "problem", lambda _: "")
    monkeypatch.setattr(llm_builtin, "loaded", lambda: False)
    monkeypatch.setattr(llm_builtin, "complete", lambda *a, **kw: {"content": "OK"})
    monkeypatch.setattr(memory, "make_room", lambda *a, **kw: None)

    def evidence(folder):
        return chat_discovery.loaded(folder, director_profile.identity(folder), {"engine": "native"})

    monkeypatch.setattr(llm_builtin, "loaded_evidence", evidence)
    engine = SimpleNamespace(root=tmp_path, lock=threading.Lock(), version="previous")
    app = FastAPI()
    _, select = models_api.mount(app, engine)
    with TestClient(app, client=("127.0.0.1", 5000)) as client:
        folder = {"folder": str(model)}
        checked = client.post("/api/models/local/inspect", json=folder).json()
        assert checked["token"] and checked["task"] == "chat", checked
        yield SimpleNamespace(client=client, select=select, path=model, binding=binding, evidence=evidence,
                              test=lambda: client.post("/api/models/local/test-chat", json={"token": checked["token"]}),
                              settings=WorkspaceSettings(tmp_path))


@pytest.mark.parametrize("role", ["llm", "assistant", "reviewer"])
def test_new_role_checked_on_server_and_no_implicit_selection(studio, role):
    value = ("folder:" if role == "assistant" else "") + str(studio.path)
    body = {role: value, "local_translation": True}
    before = studio.settings.read()
    # A normal completion can inform discovery, but is not a user-requested test.
    studio.evidence(studio.path).observe_reply({"content": "OK"})
    with pytest.raises(HTTPException, match="Test this local chat model"):
        studio.select(**{"folder" if role == "llm" else role: value})
    denied = studio.client.post("/api/model", json=body)
    assert denied.status_code == 400 and "scan" in denied.json()["detail"]
    assert studio.test().json() == {"tools": False}
    assert studio.settings.read() == before
    selected = studio.client.post("/api/model", json=body)
    assert selected.status_code == 200, selected.text
    assert selected.json()[role]["current"] == str(studio.path)


@pytest.mark.parametrize("change", ["tokenizer.json", "chat_template.jinja", "model.safetensors", "runtime", "worker"])
def test_new_selection_rejects_stale_receipt(studio, change):
    assert studio.test().status_code == 200
    if change == "runtime":
        studio.binding["version"] = "second"
    elif change == "worker":
        studio.binding["python"] = "/a/different/worker"
    else:
        (studio.path / change).write_text('{"changed":true}')
    assert studio.client.post("/api/model", json={"assistant": str(studio.path)}).status_code == 400
    assert not studio.settings.read()


def test_fallback_and_changed_during_test_do_not_count(studio, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(llm_builtin, "loaded_evidence", lambda folder: None)
        assert studio.test().status_code == 409
    with monkeypatch.context() as m:
        def replace(*args, **kwargs):
            studio.binding["version"] = "replaced"
            return {"content": "OK"}
        m.setattr(llm_builtin, "complete", replace)
        assert studio.test().status_code == 409
    assert not chat_discovery.tested(studio.path, config.workspace())
    assert studio.test().status_code == 200
    assert chat_discovery.tested(studio.path, config.workspace())


def test_existing_role_does_not_grant_another_role_or_a_sibling(studio, monkeypatch):
    monkeypatch.setenv("KAKAPO_LLM_PATH", str(studio.path))
    other = chat(studio.path.parent / "sibling")
    studio.select(folder=str(studio.path))
    studio.select(assistant=str(studio.path))  # legacy spelling of "follow the Director"
    with pytest.raises(HTTPException):
        studio.select(assistant="folder:" + str(studio.path))
    with pytest.raises(HTTPException):
        studio.select(folder=str(other))
    def listed(key):
        choices = studio.client.get("/api/models").json()[key]["options"]
        return next(c["needs_test"] for c in choices if c["id"] == str(other))

    roles = ("llm", "assistant", "reviewer")
    assert all(listed(key) for key in roles)
    assert studio.client.post("/api/models/test", json={"path": str(other)}).status_code == 200
    assert not any(listed(key) for key in roles)
    studio.select(folder=str(other))
    assert config.llm_path() == other
