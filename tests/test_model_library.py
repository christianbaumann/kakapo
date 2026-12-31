"""Scan real plugin catalogs with tiny file fixtures. No inference, downloads or link privileges required."""
import json
import os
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


def gguf(path, family="kokoro_tts", arch="audiocpp", embedded=None):
    def string(s):
        data = s.encode()
        return struct.pack("<Q", len(data)) + data

    path.parent.mkdir(parents=True, exist_ok=True)
    data = struct.pack("<4sIQQ", b"GGUF", 3, 1, 3 if embedded is None else 6)
    data += string("tokenizer.tokens") + struct.pack("<IIQ", 9, 8, 2) + string("a") + string("b")
    data += string("general.architecture") + struct.pack("<I", 8) + string(arch)
    data += string("audiocpp.model_spec.family") + struct.pack("<I", 8) + string(family)
    if embedded is not None:
        data += string("audiocpp.embedded_files.names") + struct.pack("<IIQ", 9, 8, 1) + string("config.json")
        data += string("audiocpp.embedded_files.offsets") + struct.pack("<IIQQQ", 9, 10, 2, 0, len(embedded))
        data += string("audiocpp.embedded_files.data") + struct.pack("<IIQ", 9, 0, len(embedded)) + embedded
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


@pytest.mark.parametrize("config,expected", [
    (b'{"num_speakers":1}', True), (None, False), (b'{}', False), (b'{"num_speakers":2}', False),
    (b'{"num_speakers":true}', False), (b'{"num_speakers":1,"speaker_count":2}', False),
    (b'{"num_speakers":2,"num_speakers":1}', False), (b'{"num_speakers":1,"speaker_id_map":{"a":0,"b":1}}', False),
    (b'{"num_speakers":1}' + b' ' * 2**20, False),
])
def test_fixed_voice_requires_positive_unambiguous_package_evidence(desk, config, expected):
    from kakapo.services import speak

    root = desk.tmp / "voice"
    gguf(root / "renamed.gguf", "piper_tts", embedded=config)
    (root / "config.json").write_text('{"num_speakers":1}')  # unrelated neighbor, never part of this package
    row = next(x for x in desk.post(SCAN, {"folder": str(root)})["models"] if x.get("package"))
    pid = add(desk, row)
    assert speak.fixed_voice(desk.plugin(pid)) == (pid if expected else None)
    assert speak.narrates(desk.plugin(pid)) is expected


def test_an_unknown_speaker_count_is_not_a_single_speaker_model(desk):
    from kakapo.services import speak

    root = vits(desk.tmp / "unknown", num_speakers=None)
    assert not speak.fixed_voice(desk.plugin(desk.add(root)))


def test_a_fixed_voice_label_is_preserved_as_data(desk):
    name = 'An "English" narrator'
    pid = desk.add(vits(desk.tmp / "voice"), name=name)
    assert desk.plugin(pid).manifest.op("speak/1").voice.presets[0].label == name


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
    gguf(path)
    path.write_bytes(path.read_bytes()[:-1])  # aligned header, incomplete float32
    assert desk.post(SCAN, body)["models"][0]["status"] == "incomplete"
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
    result = desk.post(SCAN, {"folder": str(root)})
    assert result["skipped"] == 1
    rows = result["models"]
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


def test_broken_files_cannot_hide_usable_models(desk, monkeypatch):
    root = desk.tmp / "library"
    root.mkdir()
    (root / "broken.gguf").write_bytes(b"GGUF")
    whisper(root / "voice")
    monkeypatch.setattr(model_library, "MAX_RESULTS", 1)
    result = desk.post(SCAN, {"folder": str(root)})
    row, = result["models"]
    assert result["truncated"] and row["status"] == "ready" and row["family"] == "whisper"


@test_external_models.LINKS
@pytest.mark.parametrize("name", ["model.safetensors.index.json", ".voice-source.json"])
def test_chat_scan_checks_optional_links_before_reading(desk, name):
    folder = test_external_models.chat(desk.tmp / "chat")
    (folder / name).symlink_to(gguf(desk.tmp / "outside"))
    row, = desk.post(SCAN, {"folder": str(folder)})["models"]
    assert row["status"] == "unsupported" and "link" in row["problem"]["en"]


def test_only_runtime_dependencies_are_required(desk):
    folder = desk.tmp / "kitten"
    path = gguf(folder / "kitten-tts2-q4-multilingual.gguf", "kitten_tts2")
    (folder / "config.json").write_text("{}")
    row, = desk.post(SCAN, {"folder": str(folder)})["models"]
    assert row["status"] == "ready"
    assert external.get(add(desk, row), desk.ws)["files"].keys() == {path.name}


def test_orphan_companion_and_loose_checkpoints(desk):
    folder = desk.tmp / "loose"
    gguf(folder / "xtts-v2-vocoder-f16.gguf", "xtts_v2")
    tensors(folder / "model-foo.safetensors", ["unknown"])
    tensors(folder / "asr.safetensors", ["model.encoder.conv1.weight", "model.decoder.embed_tokens.weight"])
    rows = desk.post(SCAN, {"folder": str(folder)})["models"]
    assert {r["name"]: r["status"] for r in rows} == {
        "xtts-v2-vocoder-f16.gguf": "incomplete", "model-foo.safetensors": "unsupported", "asr.safetensors": "incomplete"}


def test_cached_gguf_packages_and_licence(desk):
    root = desk.tmp / "hf/models--audio-cpp--audio.cpp-gguf/snapshots/abcd"
    gguf(root / "Kokoro-82M-GGUF/kokoro-82m-q8_0.gguf")
    gguf(root / "Breeze-TTS-2-GGUF/breeze-tts-2-q8_0.gguf", "breeze_tts")
    snapshots = desk.client.get("/api/models/local").json()["snapshots"]
    assert {s["family"] for s in snapshots} == {"kokoro_tts", "breeze_tts"}
    assert all(s["repo"] == "audio-cpp/audio.cpp-gguf" and s["complete"] for s in snapshots)
    assert all(s["ref"] == s["repo"] + "/" + Path(s["folder"]).name for s in snapshots)
    row, = desk.post(SCAN, {"folder": str(root / "Breeze-TTS-2-GGUF")})["models"]
    licence = desk.plugin(add(desk, row)).manifest.licence
    assert licence.commercial_use == "no" and not licence.verified
    assert "Non-Commercial" in licence.weights


def test_upstream_architecture_requires_listed_package(desk):
    root = desk.tmp / "liquid"
    gguf(root / "LFM2.5-Audio-1.5B-Q8_0.gguf", "", "lfm2")
    gguf(root / "unrelated.gguf", "", "lfm2")
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert [r["status"] for r in rows] == ["incomplete", "incomplete", "unsupported"]
    missing = rows[0]["missing"]
    assert len(missing) == 3
    for name in missing:
        gguf(root / name, "", "clip")
    rows = desk.post(SCAN, {"folder": str(root)})["models"]
    assert [r["status"] for r in rows] == ["ready", "ready", "unsupported"]
    assert {r["task"] for r in rows[:2]} == {"speech", "listening"}


def test_entry_limit_keeps_earlier_results(desk, monkeypatch):
    folder = desk.tmp / "library"
    (folder / "large").mkdir(parents=True)
    (folder / "large/file").touch()
    (folder / "unsupported.ckpt").touch()
    monkeypatch.setattr(model_library, "MAX_ENTRIES", 2)
    result = desk.post(SCAN, {"folder": str(folder)})
    assert result["truncated"] and result["models"][0]["name"] == "unsupported.ckpt"


def test_named_whisper_resolves_extractor_before_building_pipeline(desk, monkeypatch):
    import runpy
    import sys
    from types import SimpleNamespace
    from unittest.mock import Mock

    source = whisper(desk.tmp / "renamed")
    name = "interview.safetensors"
    (source / "model.safetensors").rename(source / name)
    plugin = desk.plugin(desk.add(source))
    monkeypatch.delenv("KAKAPO_IN_PLACE", raising=False)
    monkeypatch.setattr(sys, "argv", ["worker.py", "--model", str(plugin.folder)])
    monkeypatch.syspath_prepend(str(plugin.code))
    monkeypatch.delitem(sys.modules, "_vs_worker", raising=False)
    module = runpy.run_path(str(Path(plugin.code) / "worker.py"))
    worker = module["Transformers"].__new__(module["Transformers"])
    worker.weights_dir = lambda _: str(source)
    worker.load.__globals__.update(IN_PLACE=set(), device=lambda: ("cpu", "float32"), espeak=lambda: None)
    config, extractor, pipeline = SimpleNamespace(), Mock(), Mock()
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace()))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoConfig=SimpleNamespace(from_pretrained=lambda *a, **kw: config),
        AutoModelForSpeechSeq2Seq=Mock(), AutoModelForTextToWaveform=Mock(),
        AutoFeatureExtractor=extractor, pipeline=pipeline))
    worker.load({}, None, None, {}, lambda *a: None)
    assert config.transformers_weights == name
    extractor.from_pretrained.assert_called_once_with(str(source), trust_remote_code=False, local_files_only=True)
    assert pipeline.call_args.kwargs["feature_extractor"] is extractor.from_pretrained.return_value


def test_tokenizer_safety_limit_is_not_reported_as_file_damage(desk):
    path = gguf(desk.tmp / "library/voice.gguf")
    data = path.read_bytes().replace(struct.pack("<IIQ", 9, 8, 2), struct.pack("<IIQ", 9, 8, 1_000_001))
    path.write_bytes(data)
    row, = desk.post(SCAN, {"folder": str(path.parent)})["models"]
    assert row["status"] == "unsupported" and "inspection limit" in row["problem"]["en"]


@pytest.mark.parametrize("kind,width,size", [(9, 32, 36), (12, 256, 144)])
def test_quantized_tensor_extent(desk, kind, width, size):
    path = gguf(desk.tmp / "quantized/voice.gguf")
    data = path.read_bytes()[:-4].replace(struct.pack("<IQIQ", 1, 1, 0, 0), struct.pack("<IQIQ", 1, width, kind, 0))
    path.write_bytes(data + bytes(size))
    assert desk.inspect(path.parent)["status"] == "ready"
    path.write_bytes(data + bytes(size - 1))
    assert desk.inspect(path.parent)["status"] == "incomplete"


def _catalog(monkeypatch, change):
    """Serve the bundled audio.cpp voices as a later Kakapo version would list them."""
    from kakapo import hub

    real = hub.Runtime.builds
    monkeypatch.setattr(hub.Runtime, "builds", lambda rt, contract: [
        (family, change(dict(row)) if family == "kokoro_tts" else row) for family, row in real(rt, contract)])


@pytest.mark.parametrize("change", [
    lambda row: {**row, "session": {"kokoro.new_default": "1"}},
    lambda row: {**row, "files": [*row["files"], str(Path(row["path"]).parent / "new-companion.gguf")]}])
def test_catalog_updates_keep_registered_packages(desk, monkeypatch, change):
    root = desk.tmp / "library"
    path = gguf(root / "kokoro-82m-q8_0.gguf")
    row, = desk.post(SCAN, {"folder": str(root)})["models"]
    pid = add(desk, row)
    _catalog(monkeypatch, change)
    row, = desk.post(SCAN, {"folder": str(root)})["models"]
    assert row["existing"] == pid
    os.utime(path, (1, 1))
    assert desk.row(pid)["state"] == "changed"
    assert desk.act(pid, "recheck")["result"] == {"id": pid}
    moved = root.rename(desk.tmp / "moved")
    assert desk.row(pid)["state"] == "missing"
    assert desk.act(pid, "locate", folder=str(moved))["result"] == {"id": pid}
    assert external.state(desk.plugin(pid), desk.ws)[0] == "ready"
    gguf(moved / path.name, "kokoro_tts", "different")
    assert desk.act(pid, "recheck")["state"] == "failed"
    (moved / path.name).unlink()
    assert "Missing" in desk.post(f"/api/models/local/{pid}/recheck", code=400)["detail"]


def test_adding_again_repairs_changed_timestamps(desk):
    root = desk.tmp / "library"
    path = gguf(root / "kokoro-82m-q8_0.gguf")
    row, = desk.post(SCAN, {"folder": str(root)})["models"]
    pid = add(desk, row)
    external.update(pid, desk.ws, tested={"at": "now", "build": "x"})
    os.utime(path, (1, 1))
    assert desk.row(pid)["state"] == "changed"
    token = desk.post(INSPECT, {"folder": str(root), "package": row["package"]})["token"]
    assert desk.wait(desk.post(ADD, {"token": token})["job"])["result"] == {"id": pid}
    record, = external.records(desk.ws).values()
    assert external.status(record)[0] == "ready" and record["tested"] == {"at": "now", "build": "x"}
    # Different bytes are never taken for the registered model.
    path.write_bytes(path.read_bytes()[:-4] + b"\1" * 4)
    token = desk.post(INSPECT, {"folder": str(root), "package": row["package"]})["token"]
    other = desk.wait(desk.post(ADD, {"token": token})["job"])["result"]["id"]
    assert other != pid and desk.row(pid)["state"] == "changed" and external.status(external.get(other, desk.ws))[0] == "ready"


def test_alternative_companions_are_separate_packages(desk):
    root = desk.tmp / "zonos"
    for name in ("backbone-ptq.gguf", "zac-keep2.gguf", "spk-encoder.gguf"):
        gguf(root / name, "zonos3")
    first, second = desk.post(SCAN, {"folder": str(root)})["models"]
    assert (first["status"], second["status"]) == ("ready", "incomplete")
    assert first["package"] != second["package"]
    pid = add(desk, first)
    for name in second["missing"]:
        gguf(root / name, "zonos3")
    rows = {r["package"]: r for r in desk.post(SCAN, {"folder": str(root)})["models"]}
    assert rows[first["package"]]["existing"] == pid
    assert rows[second["package"]]["status"] == "ready" and rows[second["package"]]["existing"] is None


def test_diffusers_components_are_not_models(desk):
    root = desk.tmp / "ComfyUI/models/image"
    test_external_models.chat(root / "text_encoder")
    test_external_models.chat(root / "my-chat")
    index = root / "model_index.json"
    index.write_text(json.dumps({"_class_name": "FluxPipeline", "text_encoder": ["transformers", "Qwen3ForCausalLM"]}))
    rows = desk.post(SCAN, {"folder": str(root.parent)})["models"]
    assert {(r["name"], r["status"]) for r in rows} == {("my-chat", "ready"), ("image", "unsupported")}
    index.write_text("[")  # an unreadable index hides nothing
    rows = desk.post(SCAN, {"folder": str(root.parent)})["models"]
    assert {r["name"] for r in rows} == {"my-chat", "text_encoder", "image"}
