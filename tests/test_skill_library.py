"""The skills picker is complete, reviewable and independent of model tool discovery."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kakapo.ops.bindings import BINDINGS
from kakapo.studio import skills_api
from kakapo.studio.conversation import skills
from tests.test_skills import write

TEXT = "\ufeff---\r\nname: podcast-cleanup\r\ntitle: 清理访谈\r\ndescription: 保留呼吸。\r\nlicense: CC0\r\n---\r\n只去掉重复的开头。\r\n"


@pytest.fixture
def studio(tmp_path):
    plans = SimpleNamespace(store=SimpleNamespace(workspace=tmp_path), registry=SimpleNamespace(plugins=lambda: []), bindings=BINDINGS)
    plans.ready = set
    plans.local_choice = lambda op, needs, available, project: SimpleNamespace(plugin="local" if op in available else None)
    return SimpleNamespace(workflow=SimpleNamespace(plans=plans))


@pytest.fixture
def client(studio):
    app = FastAPI()
    skills_api.mount(app, studio)
    with TestClient(app) as client:
        yield client


def lookup(entries, skill_id):
    return next(row for row in entries if row["id"] == skill_id)


def change(client, action, status=200, **kwargs):
    response = client.post("/api/skills", json={"action": action, **kwargs})
    assert response.status_code == status, response.text
    return response.json()


def test_disabled_import_review_round_trip_and_removal(client, studio):
    got = client.get("/api/skills")
    assert got.headers["Cache-Control"] == "no-store"
    built_in = lookup(got.json()["skills"], "studio:podcast-cleanup")
    result = change(client, "import", markdown=TEXT)
    key = result["id"]
    copied = lookup(result["skills"], key)
    assert key.startswith("user:") and copied["source"] == "user"
    assert copied["name"] == built_in["name"] and copied["title"] == "清理访谈"
    assert copied["markdown"] == TEXT and "license" in copied["warnings"][0]
    assert not copied["enabled"] and not copied["needs"]
    assert lookup(result["skills"], built_in["id"]) == built_in
    revision = copied["revision"]
    with pytest.raises(ValueError, match="enable"):
        skills.resolve(studio, key, revision)
    change(client, "import", status=400, markdown=TEXT)
    change(client, "enable", id=key, revision=revision)
    assert lookup(client.get("/api/skills").json()["skills"], key)["enabled"]
    assert skills.resolve(studio, key, revision).body == "只去掉重复的开头。"
    assert skills.installed(studio)["podcast-cleanup"].source == "studio"
    change(client, "disable", id=key, revision=revision)
    with pytest.raises(ValueError, match="enable"):
        skills.resolve(studio, key, revision)
    result = change(client, "remove", id=key, revision=revision)
    assert all(row["id"] != key for row in result["skills"])
    with pytest.raises(ValueError, match="available"):
        skills.resolve(studio, key, revision)


def test_builtin_can_be_disabled_but_never_removed(studio, client):
    original = skills.bundled()["dubbing"]
    pin = dict(id="studio:dubbing", revision=original.revision)
    change(client, "remove", status=400, **pin)
    change(client, "disable", **pin)
    assert "dubbing" not in skills.installed(studio)
    change(client, "enable", **pin)
    assert skills.installed(studio)["dubbing"] == original


def test_changed_file_requires_a_fresh_review(studio, client, tmp_path):
    result = change(client, "import", markdown=TEXT)
    key = result["id"]
    revision = lookup(result["skills"], key)["revision"]
    change(client, "enable", id=key, revision=revision)
    path, = (tmp_path / "studio" / "skills").glob("*.md")
    path.write_bytes((TEXT + "More advice.").encode())
    new = lookup(client.get("/api/skills").json()["skills"], key)
    assert not new["enabled"] and new["revision"] != revision
    with pytest.raises(ValueError, match="changed"):
        skills.resolve(studio, key, revision)
    for action in ("enable", "disable", "remove"):
        change(client, action, id=key, revision=revision, status=400)
    change(client, "enable", id=key, revision=new["revision"])
    assert skills.resolve(studio, key, new["revision"]).body.endswith("More advice.")


def test_complete_plugin_picker_explicit_selection_only(studio, tmp_path):
    plugins = []
    for n in range(55):
        folder = tmp_path / f"plugin-{n}"
        write(folder, "edit.md", "dubbing", f"Advice from {n}.")
        plugins.append(SimpleNamespace(manifest=SimpleNamespace(id=f"acme.plugin-{n}", folder=str(folder), skills=["edit.md"])))
    studio.workflow.plans.registry.plugins = lambda: plugins
    entries = skills.library(studio)
    assert len(entries) == len(skills.bundled()) + len(plugins)
    key = "plugin:acme.plugin-54:dubbing"
    skill = lookup(entries, key)
    assert not skill["enabled"] and skill["name"] == "dubbing" and skill["origin"] == "acme.plugin-54"
    skills.update(studio, "enable", skill_id=key, revision=skill["revision"])
    assert skills.resolve(studio, key, skill["revision"]).body == "Advice from 54."
    assert skills.installed(studio) == skills.bundled()
    plugins.pop()
    with pytest.raises(ValueError, match="available"):
        skills.resolve(studio, key, skill["revision"])


def test_sound_for_picture_is_visible_before_model_setup(client, studio):
    def requirements():
        return lookup(client.get("/api/skills").json()["skills"], "studio:sound-for-picture")["needs"]

    assert requirements() == [dict(id="sfx/1", status="unavailable")]
    studio.workflow.plans.ready = lambda: {"sfx/1"}
    assert requirements() == [dict(id="sfx/1", status="ready")]


def test_requirements_are_versioned_local_checks_not_install_requests(studio):
    plans = studio.workflow.plans
    ready = {"music/1"}
    plans.ready = lambda: ready
    text = TEXT.replace("license: CC0", "needs: music/1, sfx/1, music/123")
    key = skills.update(studio, "import", markdown=text)
    skill = lookup(skills.library(studio), key)
    assert [n["status"] for n in skill["needs"]] == ["ready", "unavailable", "unknown"]
    skills.update(studio, "enable", skill_id=key, revision=skill["revision"])
    with pytest.raises(ValueError, match="sfx/1"):
        skills.resolve(studio, key, skill["revision"])
    ready.add("sfx/1")
    with pytest.raises(ValueError, match="music/123"):
        skills.resolve(studio, key, skill["revision"])


@pytest.mark.parametrize("invalid", ["license: CC0\nname: again", "needs: [music/1]", "needs: music/1, music/1", "title: ", "run: eval", "title: a\x00b"])
def test_invalid_headers_are_refused(studio, invalid):
    with pytest.raises(ValueError):
        skills.update(studio, "import", markdown=TEXT.replace("license: CC0", invalid))
    assert all(s["source"] == "studio" for s in skills.library(studio))


def test_byte_and_character_limits():
    assert skills.parse(TEXT + "字" * 2001).warnings[-1].startswith("Long guidance")
    with pytest.raises(ValueError, match="16 KB"):
        skills.parse(TEXT + "字" * 6000)
    with pytest.raises(ValueError, match="8000"):
        skills.parse(TEXT + "a" * skills.MAX_BODY)


def test_local_only_no_path_parameters_and_no_symlink_reads(client, tmp_path):
    headers = {"x-forwarded-for": "192.0.2.1"}
    assert client.get("/api/skills", headers=headers).status_code == 403
    assert client.post("/api/skills", json={"action": "import", "markdown": TEXT}, headers=headers).status_code == 403
    change(client, "import", status=422, markdown=TEXT, path="not-used.md")
    change(client, "remove", status=400, id="user:../../outside", revision="0" * 64)
    folder = tmp_path / "studio" / "skills"
    target = tmp_path / "other.md"
    target.write_bytes(TEXT.encode())
    link = folder / ("0" * 32 + ".md")
    link.symlink_to(target)
    assert all(row["source"] == "studio" for row in client.get("/api/skills").json()["skills"])
    assert target.read_bytes() == TEXT.encode()


def test_catalog_skill_is_verified_before_review_and_import(client, monkeypatch):
    import hashlib
    import json

    from kakapo.studio import plugin_marketplace as market

    data = TEXT.encode()
    checksum = hashlib.sha256(data).hexdigest()
    revision = "b" * 40
    url = f"https://raw.githubusercontent.com/acme/audio/{revision}/skills/podcast-cleanup.md"
    choice = dict(id="acme.podcast-cleanup", sha256=checksum)
    item = dict(**choice, name="清理访谈", description="保留呼吸。", repository="https://github.com/acme/audio",
                version="1.0.0", code_licence="CC0", revision=revision, download_url=url)
    calls = []

    def fetch(source, limit, deadline):
        calls.append(source)
        if source == market.INDEX:
            return json.dumps(dict(schema=1, skills=[item], plugins=[])).encode()
        assert source == url and limit == skills.MAX_FILE
        return data

    monkeypatch.setattr(market, "_fetch", fetch)
    url_path = "/api/skills/preview"
    before = client.get("/api/skills").json()
    assert client.post(url_path, json=choice, headers={"x-forwarded-for": "127.0.0.1"}).status_code == 403
    assert client.post(url_path, json={**choice, "url": url}).status_code == 422
    assert not calls
    assert client.post(url_path, json={**choice, "sha256": "0"*64}).status_code == 409
    assert calls == [market.INDEX]
    preview = client.post(url_path, json=choice)
    assert preview.status_code == 200 and preview.json()["markdown"] == TEXT
    assert client.get("/api/skills").json() == before
    token = preview.json()["token"]
    change(client, "import", status=409, markdown=TEXT, preview_token="0"*32)
    change(client, "import", status=400, markdown=TEXT + "altered", preview_token=token)
    imported = change(client, "import", markdown=preview.json()["markdown"], preview_token=token)
    local = lookup(imported["skills"], imported["id"])
    assert not local["enabled"] and local["revision"] == checksum
    assert local["listing"]["id"] == item["id"] and local["listing"]["revision"] == revision
    assert lookup(client.get("/api/skills").json()["skills"], imported["id"])["listing"] == local["listing"]
    change(client, "remove", id=local["id"], revision=checksum)
    assert client.get("/api/skills").json() == before
    item["download_url"] = "https://other.example/skill.md"
    assert client.post(url_path, json=choice).status_code == 502
    item.update(download_url=url, name="different")
    assert client.post(url_path, json=choice).status_code == 409
    data += b"more"
    assert client.post(url_path, json=choice).status_code == 409


def test_offline_skill_pins_follow_the_bundled_bytes(client):
    import json

    entries = client.get("/api/skills").json()["skills"]
    for name, pin in json.loads((skills.BUNDLED / "sources.json").read_text()).items():
        skill = lookup(entries, "studio:" + name)
        assert pin["id"].partition(".")[2] == name
        assert skill["listing"] == pin
        assert skill["revision"] == pin["sha256"]
