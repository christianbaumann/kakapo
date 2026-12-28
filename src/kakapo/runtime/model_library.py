"""Bounded, read-only discovery under a directory chosen by the local user."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from kakapo.runtime import external, local_gguf
from kakapo.runtime import local_inspect as li

MAX_ENTRIES = 50_000
MAX_DEPTH = 12
MAX_RESULTS = 256


@dataclass
class Scan:
    models: list[li.Found] = field(default_factory=list)
    skipped: int = 0
    truncated: bool = False


def scan(folder, workspace, registry) -> Scan:
    root, _ = li._resolve(folder, select_revision=False)
    try:
        root = root.resolve(strict=True)
    except OSError:
        raise li.BadFolder("The folder is no longer available.") from None
    if root == root.parent:
        raise li.BadFolder("Choose a models folder inside the drive.")
    result = Scan()
    catalog = local_gguf.Catalog(registry)
    pending = [(root, 0)]
    remaining = MAX_ENTRIES
    unsupported = []
    while pending:
        here, depth = pending.pop()
        names, children = set(), []
        try:
            if here.is_symlink() or here.is_junction() or here.resolve() != here:
                result.skipped += 1
                continue
            with os.scandir(here) as entries:
                for entry in entries:
                    remaining -= 1
                    if remaining < 0:
                        result.truncated = True
                        return result
                    name = entry.name
                    if name.startswith(".") or not name.isprintable():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.is_junction() or (external.SNAPSHOT.fullmatch(here.name) and name in ("blobs", "refs")):
                            continue
                        children.append(here / name)
                    elif entry.is_file(follow_symlinks=False) or entry.is_symlink():
                        names.add(name)
            if depth < MAX_DEPTH:
                pending.extend((child, depth + 1) for child in sorted(children, reverse=True))
            elif children:
                result.truncated = True
            if len(names) > li.NAMES_MOST:
                result.skipped += 1
                continue
            for found in _models(here, names, workspace, registry, catalog):
                # A large image checkpoint collection must not crowd out audio
                # models in later subdirectories.
                if found.status == "unsupported":
                    if len(unsupported) < MAX_RESULTS:
                        unsupported.append(found)
                    else:
                        result.truncated = True
                else:
                    result.models.append(found)
                    if len(result.models) >= MAX_RESULTS:
                        result.truncated = True
                        pending.clear()
                        break
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            # One inaccessible directory or malformed config must not hide its siblings.
            result.skipped += 1
    room = MAX_RESULTS - len(result.models)
    result.truncated |= len(unsupported) > room
    result.models.extend(unsupported[:room])
    order = {"ready": 0, "incomplete": 1, "unsupported": 2}
    result.models.sort(key=lambda f: (order[f.status], f.name.casefold(), f.folder))
    return result


def _models(folder: Path, names, workspace, registry, catalog):
    gguf = any(n.lower().endswith(".gguf") for n in names)
    if gguf:
        yield from catalog.candidates(folder, names, workspace)
    remaining = {n for n in names if folder / n not in catalog.claimed}
    if ({"config.json", "model.safetensors", "model.safetensors.index.json", "adapter_config.json"} & remaining
            or any(n.startswith("model-") and n.endswith(".safetensors") for n in remaining)):
        yield li.inspect(str(folder), workspace, registry=registry, revisions=False)
        return
    for name in sorted(remaining):
        if not name.lower().endswith((".safetensors", ".ckpt", ".pt", ".pth", ".bin")):
            continue
        found = li.Found(str(folder), str(folder), name, "unsupported", {
            "en": "No compatible local loader for this standalone file. Choose a complete model folder.",
            "zh": "没有可加载该单独文件的本机运行环境。请选择完整的模型文件夹。"})
        if name.endswith(".safetensors"):
            _identify_partial(found, remaining, registry)
        yield found


def _identify_partial(found, names, registry):
    """Tensor names can identify missing metadata but never authorize loading."""
    try:
        tensors = li._tensors(found.real, found.name)
        for (rid, contract, family), fmt in li.LOCAL_FORMATS.items():
            plugin = registry.get(rid)
            if not plugin or plugin.source != "bundled" or not fmt.matches(tensors):
                continue
            found.family, found.runtime, found.runtime_name = family, rid, plugin.name
            found.task = next(rule.task for rule in plugin.manifest.runtime.search if rule.contract == contract)
            missing = ["config.json"]
            try:
                fmt.languages(found.real, names, {})
            except li.NotUsable as ex:
                missing.extend(ex.missing)
            raise li._absent(missing)
    except li.NotUsable as ex:
        found.status, found.problem, found.missing = ex.status, ex.problem, ex.missing
