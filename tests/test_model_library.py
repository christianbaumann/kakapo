"""Scan real plugin catalogs with tiny file fixtures. No inference, downloads or link privileges required."""
import json
import struct
from pathlib import Path

import pytest

from kakapo.runtime import external, local_inspect, model_library, registry, setup
from tests import test_external_models
from tests.test_external_models import shot, tensors, vits, whisper

desk = test_external_models.desk

SCAN = "/api/models/local/scan"
INSPECT = "/api/models/local/inspect"
ADD = "/api/models/local/add"


def gguf(path, family="kokoro_tts", arch="audiocpp"):
    def string(s):
        data = s.encode()
        return struct.pack("<Q", len(data)) + data

    path.parent.mkdir(parents=True, exist_ok=True)
    data = struct.pack("<4sIQQ", b"GGUF", 3, 1, 3)
    data += string("tokenizer.tokens") + struct.pack("<IIQ", 9, 8, 2) + string("a") + string("b")
    data += string("general.architecture") + struct.pack("<I", 8) + string(arch)
    data += string("audiocpp.model_spec.family") + struct.pack("<I", 8) + string(family)
    data += string("tensor") + struct.pack("<IQIQ", 1, 1, 0, 0)
    path.write_bytes(data + bytes(-len(data) % 32 + 4))
    return path


def add(desk, row):
    body = {k: row[k] for k in ("folder", "package")}
    check = desk.post(INSPECT, body)
    assert check["token"], check
    got = desk.post(ADD, {"token": check["token"]})
    if got["job"]:
        assert desk.wait(got["job"])["result"]["id"] == got["id"]
    return got["id"]


def test_scan_mixed_tree_and_reuse(desk, monkeypatch):
    root = desk.tmp / "资料"
    folder = root / "ComfyUI" / "models" / "audio"
    vits(folder / "custom")
    whisper(root / "hub/models--me--asr/snapshots/abcd")
    whisper(root / "hub/models--me--asr/blobs/skip")
    gguf(folder / "kokoro-82m-q8_0.gguf")
    gguf(folder / "kokoro-82m-bf16.gguf")
    gguf(folder / "chat.gguf", arch="llama")
    gguf(folder / "pocket-tts-english-q8_0.gguf", "pocket_tts")
    before = shot(root)
    body = {"folder": str(root)}
    assert desk.far.post(SCAN, json=body).status_code == 403
    with monkeypatch.context() as m:
        m.setattr(local_inspect, "hash_files", lambda *a: pytest.fail("hashed on scan"))
        result = desk.post(SCAN, body)
    rows = result["models"]
    assert len(rows) == 6, result
    assert not any(r["token"] for r in rows)
    assert rows[-1]["status"] == "unsupported"
    assert rows[-2]["missing"] == ["embeddings/alba.safetensors"]
    assert not external.records(desk.ws)
    a, b = [r for r in rows if r["family"] == "kokoro_tts"]
    assert not a["runtime_ready"]
    pid, other = add(desk, a), add(desk, b)
    assert pid != other and add(desk, a) == pid
    p = desk.plugin(pid)
    assert p and p.variant and p.source == "external"
    assert p.manifest.op("speak/1").voice.default_preset == "af_heart"
    assert setup.weights_paths(p, desk.ws)["main"] == str(folder)
    assert json.loads((Path(p.folder) / "model.json").read_text())["path"] == a["filename"]
    state = setup.state(p, desk.ws)
    assert state["download_mb"] == state["missing_mb"] > 0
    assert [w["name"] for w in state["weights"] if not w["present"]] == ["program"]
    assert desk.act(pid, "recheck")["state"] == "done"
    assert desk.client.delete("/api/models/local/" + pid).status_code == 200
    assert shot(root) == before


@pytest.mark.parametrize("platform,backend", [("darwin-arm64", "mlx"), ("windows-x86_64", "cpu"), ("linux-x86_64", "cpu")])
def test_platform_builds(desk, platform, backend):
    root = desk.tmp / "weights"
    gguf(root / "kokoro-82m-q8_0.gguf")
    gguf(root / "ace-step-1.5-turbo-bf16.gguf", "ace_step")
    reg = registry.load(workspace=desk.ws, platform=platform, backend=backend)
    rows = model_library.scan(str(root), desk.ws, reg).models
    assert {r.task for r in rows} == {"speech", "music"}
    for r in rows:
        assert r.status == "ready"
        pid = local_inspect.register(r, local_inspect.hash_files(r.real, r.files), desk.ws, plugin_id=local_inspect.new_id(r.family))
        again = registry.load(workspace=desk.ws, platform=platform, backend=backend)
        assert again.get(pid) and again.get(pid).variant, again.problems


def test_sidecar_and_relocation(desk):
    root = desk.tmp / "files"
    gguf(root / "pocket-tts-english-q8_0.gguf", "pocket_tts")
    side = root / "embeddings/alba.safetensors"
    side.parent.mkdir()
    tensors(side, ["voice"])
    row, = desk.post(SCAN, {"folder": str(root)})["models"]
    pid = add(desk, row)
    assert external.state(desk.plugin(pid), desk.ws)[0] == "ready"
    moved = root.rename(desk.tmp / "moved")
    assert desk.act(pid, "locate", folder=str(moved))["state"] == "done"
    (moved / "embeddings/alba.safetensors").unlink()
    assert external.state(desk.plugin(pid), desk.ws)[0] == "missing"


def test_fail_closed(desk, monkeypatch):
    root = desk.tmp / "files"
    path = gguf(root / "kokoro-82m-q8_0.gguf", arch="llama")
    body = {"folder": str(root)}
    assert desk.post(SCAN, body)["models"][0]["status"] == "unsupported"
    path.write_bytes(b"GGUF")
    assert desk.post(SCAN, body)["models"][0]["status"] == "incomplete"
    desk.post(SCAN, {"folder": "../other"}, 400)
    desk.post(INSPECT, {**body, "package": "a" * 64}, 400)
    monkeypatch.setattr(model_library, "MAX_ENTRIES", 0)
    assert desk.post(SCAN, body)["truncated"]


def test_named_weights_and_changed_files(desk):
    root = desk.tmp / "ComfyUI/models/tts"
    voice = vits(root / "voice")
    (voice / "model.safetensors").rename(voice / "démo.safetensors")
    gguf(root / "narration.gguf")
    gguf(root / "Breeze-ASR-25-Q8_0.gguf", arch="whisper")
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert {r["runtime"] for r in rows} == {"kakapo.transformers", "kakapo.audio-cpp", "kakapo.transcribe-cpp"}
    for r in rows:
        if registry.load(workspace=desk.ws).get(r["runtime"]).variant is None:
            assert r["status"] == "unsupported" and r["problem"] and not r["actions"]
            continue
        pid = add(desk, r)
        p = desk.plugin(pid)
        assert p and p.variant
        assert json.loads((Path(p.folder) / "model.json").read_text())["path"] == r["filename"]
        assert r["filename"] in external.get(pid, desk.ws)["files"]
    row = next(r for r in rows if r["family"] == "kokoro_tts")
    token = desk.post(INSPECT, {"folder": str(root), "package": row["package"]})["token"]
    (root / row["filename"]).write_bytes(b"changed")
    desk.post(ADD, {"token": token}, 409)


@test_external_models.LINKS
def test_only_snapshot_blobs_may_live_outside_the_selected_folder(desk):
    root = desk.tmp / "hf"
    repo = root / "models--example--weights"
    blob = gguf(repo / "blobs" / "1234")
    folder = repo / "snapshots/abc/voices"
    folder.mkdir(parents=True)
    (folder / "voice.gguf").symlink_to(blob)
    (root / "outside").symlink_to(whisper(desk.tmp / "other"), target_is_directory=True)
    (root / "escape.gguf").symlink_to(gguf(desk.tmp / "escape"))
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert [m["status"] for m in rows] == ["ready", "unsupported"]
    assert rows[0]["origin"] == {"repo": "example/weights", "revision": "abc"}
    pid = add(desk, rows[0])
    with pytest.raises(external.InUse):
        external.guard(blob)
    blob.unlink()
    assert external.state(desk.plugin(pid), desk.ws)[0] == "missing"


def test_plugin_opt_in_and_catalog_dependencies(desk, monkeypatch):
    from kakapo import hub

    root = desk.tmp / "library"
    gguf(root / "future.gguf", "future")
    real = hub.Runtime.builds

    def builds(rt, contract):
        rows = real(rt, contract)
        if rt.id == "kakapo.audio-cpp" and contract == "speak/1":
            rows.append(("future", {"name": "Future voice", "files": ["future.gguf", "parts/codec.gguf"],
                                     "path": "future.gguf", "repo": "new/voice", "ref": "new/voice"}))
        return rows

    monkeypatch.setattr(hub.Runtime, "builds", builds)
    row, = desk.post(SCAN, {"folder": str(root)})["models"]
    assert row["family"] == "future" and row["missing"] == ["parts/codec.gguf"]
    assert not row["token"]


def test_partial_comfy_checkpoint_and_empty_folder(desk):
    folder = desk.tmp / "ComfyUI/models/audio"
    folder.mkdir(parents=True)
    body = {"folder": str(folder)}
    assert desk.post(SCAN, body) == {"models": [], "truncated": False, "skipped": 0}
    tensors(folder / "my-asr.safetensors", ["model.encoder.conv1.weight", "model.decoder.embed_tokens.weight"])
    row, = desk.post(SCAN, body)["models"]
    assert row["family"] == "whisper" and row["status"] == "incomplete"
    assert set(row["missing"]) == {"config.json", "preprocessor_config.json", "tokenizer.json"}


def test_program_check_reads_only_receipts(desk, monkeypatch):
    from kakapo.runtime import files

    root = desk.tmp / "audio"
    gguf(root / "model.gguf")
    monkeypatch.setattr(files, "_adopt", lambda *a: pytest.fail("discovery must not adopt files"))
    row, = desk.post(SCAN, {"folder": str(root)})["models"]
    assert row["status"] == "ready" and not row["runtime_ready"]
    assert desk.inspect(root)["family"] == "kokoro_tts"


def test_shared_files_have_distinct_routes_and_no_implicit_selection(desk):
    from kakapo.runtime import local_gguf

    root = desk.tmp / "collection"
    catalog = local_gguf.Catalog(registry.load(workspace=desk.ws))
    name = next(n for n, builds in catalog.by_name.items() if {b[1].task for b in builds} == {"sfx", "music"})
    gguf(root / name, catalog.by_name[name][0][2])
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert len(rows) == 2
    ids = [add(desk, row) for row in rows]
    assert len(set(ids)) == 2
    for pid in ids:
        assert not desk.plugin(pid).manifest.ops[0].auto
        assert external.get(pid, desk.ws)["files"].keys() == {name}
