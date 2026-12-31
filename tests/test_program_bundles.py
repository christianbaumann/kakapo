"""A trusted build can be staged offline. The user's program and its neighbours are never touched."""
import json
import os
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kakapo.runtime import files, manifest, program_bundles, registry, setup


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    monkeypatch.delenv("KAKAPO_MODELS", raising=False)
    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setenv("KAKAPO_WORKSPACE", str(ws))
    source = tmp_path / "download"
    (source / "specs").mkdir(parents=True)
    (source / "engine").write_bytes(b"sample executable")
    (source / "specs/dialogue.json").write_bytes(b"{}")
    archive = manifest.File("package", "https://example.invalid/build.zip", files.tree_hash(source), 42, unpack="zip")
    weights = manifest.Weights("program", "url", archive.size_mb, files=(archive,))
    variant = manifest.Variant("generic", "cpu", weights=(weights,))
    definition = SimpleNamespace(id="example.engine", name="Engine", version="4.1", runtime=True,
                                 variants=(variant,), model=None, catalogue={})
    runtime = tmp_path / "provider"
    inventory = runtime / program_bundles.INVENTORY
    inventory.parent.mkdir(parents=True)
    rows = [f"[builds.{archive.sha256}]"]
    for name, path in files.tree_files(source):
        mode = ", executable = true" if name == "engine" else ""
        rows.append(f'"{name}" = {{bytes = {path.stat().st_size}, sha256 = "{files.sha256_of(path)}"{mode}}}')
    inventory.write_text("\n".join(rows), encoding="utf-8")
    provider = registry.Plugin(definition, variant, "bundled", str(runtime))
    dest = Path(setup.weights_paths(provider, ws)[weights.name])
    return SimpleNamespace(provider=provider, inventory=inventory, ws=ws, dest=dest, source=source,
                           archive=archive, output=dest / archive.path)


def copy(b, stop=lambda: False, progress=lambda _: None):
    program_bundles.copy_program(b.provider, b.source, b.ws, stop, progress)


def snapshot(folder):
    return {p.relative_to(folder): (p.stat().st_mtime_ns, files.sha256_of(p) if p.is_file() else None)
            for p in [folder, *folder.rglob("*")]}


def test_only_requested_files_imported_once(bundle):
    b = bundle
    assert program_bundles.describe(b.provider) == dict(runtime="example.engine", version="4.1", build=b.archive.sha256, bytes=19)
    for extra in ("messages.log", "voice.gguf", "old.dll", ".engine.sha256"):
        (b.source / extra).write_text("extra")
    before = snapshot(b.source)
    events = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _: copy(b, progress=events.append), range(10)))
    assert events == ["install", "verify"]
    assert setup.weights_ready(b.provider, b.ws)
    assert files.tree_hash(b.output) == b.archive.sha256
    assert set(p.relative_to(b.output).as_posix() for p in b.output.rglob("*")) == {"engine", "specs", "specs/dialogue.json"}
    if os.name == "posix":
        assert os.access(b.output / "engine", os.X_OK)
        assert not os.access(b.output / "specs/dialogue.json", os.X_OK)
    assert snapshot(b.source) == before
    (b.source / "engine").write_bytes(b"new version")
    assert (b.output / "engine").read_bytes() == b"sample executable"
    updated = snapshot(b.source)
    setup.remove(b.provider, b.ws, weights_only=True)
    assert not b.output.exists()
    assert snapshot(b.source) == updated


@pytest.mark.parametrize("problem", ["missing", "wrong", "stale_inventory", "cancel", "activation"])
def test_failed_import_preserves_previous_build(bundle, monkeypatch, problem):
    b = bundle
    b.output.mkdir(parents=True)
    (b.output / "previous").write_text("still here")
    if problem == "missing":
        (b.source / "engine").unlink()
    if problem in ("wrong", "stale_inventory"):
        (b.source / "specs/dialogue.json").write_bytes(b"[]")
        # A receipt in or beside the user's folder must never stand in for verification.
        files._write_note(b.source, b.archive, None)
        if problem == "stale_inventory":
            contents = b.inventory.read_text()
            b.inventory.write_text(contents[:contents.index('"specs/')])  # staged tree must still match
    if problem == "activation":
        original = program_bundles.portable.replace

        def fail(src, dst):
            if Path(src).name == "copy":
                raise PermissionError("busy")
            original(src, dst)
        monkeypatch.setattr(program_bundles.portable, "replace", fail)
    events = []
    with pytest.raises(setup.Stopped if problem == "cancel" else ValueError) as err:
        copy(b, lambda: problem == "cancel" and "verify" in events, events.append)
    if problem in ("missing", "wrong", "stale_inventory"):
        assert "Engine 4.1" in str(err.value) and "42 MB" in str(err.value)
    assert (b.output / "previous").is_file()
    assert not list(b.dest.parent.glob(".program-*"))
    assert not files._noted(b.dest, b.archive)


@pytest.mark.parametrize("link", ["source", "file", "directory", "managed"])
def test_reject_links_even_to_matching_files(bundle, link):
    b = bundle
    paths = dict(source=b.source, file=b.source / "engine", directory=b.source / "specs", managed=b.dest.parent)
    p = paths[link]
    if link == "managed":
        p.mkdir(parents=True)
    original = p.rename(b.source.parent / "elsewhere")
    try:
        p.symlink_to(original, target_is_directory=original.is_dir())
    except OSError:
        pytest.skip("This host cannot create links.")
    before = snapshot(original)
    with pytest.raises(ValueError):
        copy(b)
    assert snapshot(original) == before
    assert not b.output.exists()


@pytest.mark.parametrize("name", ["../file", "a/../../file", "/file", r"..\file", "C:/file", "file:stream", "aux", "a//b"])
def test_reject_unsafe_inventory_paths(bundle, name):
    b = bundle
    b.inventory.write_text(b.inventory.read_text().replace('"engine"', json.dumps(name)))
    assert program_bundles.describe(b.provider) is None
    with pytest.raises(ValueError):
        copy(b)
    assert not b.dest.exists()


def test_untrusted_or_unlisted_builds_never_offer_copy(bundle):
    b = bundle
    assert not program_bundles.describe(replace(b.provider, source="installed"))
    assert not program_bundles.describe(replace(b.provider, variant=None))
    before = snapshot(b.source)
    with pytest.raises(ValueError):
        program_bundles.copy_program(b.provider, b.ws, b.ws, lambda: False, lambda _: None)
    b.inventory.unlink()
    assert not program_bundles.describe(b.provider)
    assert snapshot(b.source) == before
    assert not b.dest.exists()


def test_shipped_inventory_covers_every_pinned_program_build():
    inventories = list(registry.BUNDLED.glob("*/" + program_bundles.INVENTORY))
    assert inventories
    for inventory in inventories:
        runtime = inventory.parent.parent
        m = manifest.parse(tomllib.loads((runtime / "plugin.toml").read_text(encoding="utf-8")))
        shipped = tomllib.loads(inventory.read_text(encoding="utf-8"))["builds"]
        seen = set()
        for variant in m.variants:
            for platform in variant.platforms:
                selected = m.on(platform).variant_for(variant.backend, platform)
                provider = registry.Plugin(m, selected, "bundled", str(runtime))
                offer = program_bundles.describe(provider)
                assert offer and offer["bytes"] > 0 and offer["build"] == selected.weights[0].files[0].sha256
                seen.add(offer["build"])
        assert seen == set(shipped)
