"""Bounded, read-only discovery under a directory chosen by the local user."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from kakapo.runtime import external, local_gguf
from kakapo.runtime import local_inspect as li

MAX_ENTRIES = 50_000
MAX_DEPTH = 12
MAX_RESULTS = 256
DEPENDENCY_DIRS = {"node_modules", "site-packages", "venv", "__pycache__"}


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
    groups = {"ready": [], "incomplete": [], "unsupported": []}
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
                        break
                    name = entry.name
                    if name.startswith(".") or not name.isprintable():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.is_junction():
                            result.skipped += 1
                            continue
                        if name in DEPENDENCY_DIRS or (external.SNAPSHOT.fullmatch(here.name) and name in ("blobs", "refs")):
                            continue
                        children.append(here / name)
                    elif entry.is_symlink() and entry.is_dir():
                        result.skipped += 1
                    elif entry.is_file(follow_symlinks=False) or entry.is_symlink():
                        names.add(name)
            if remaining < 0:
                break
            if "model_index.json" in names:
                parts = _pipeline_parts(here)
                children = [child for child in children if child.name not in parts]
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
                group = groups[found.status]
                if len(group) < MAX_RESULTS:
                    group.append(found)
                else:
                    result.truncated = True
                if len(groups["ready"]) == MAX_RESULTS:
                    result.truncated = True
                    pending.clear()
                    break
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            # One inaccessible directory or malformed config must not hide its siblings.
            result.skipped += 1
    for group in groups.values():
        room = MAX_RESULTS - len(result.models)
        result.truncated |= len(group) > room
        result.models.extend(sorted(group, key=lambda f: (f.name.casefold(), f.folder))[:room])
    return result


def _pipeline_parts(folder) -> set:
    """The component folders of a Diffusers pipeline. Its text encoder is not a chat model of its own."""
    try:
        index = li._json(str(folder), "model_index.json")
    except li.NotUsable:
        return set()
    return {name for name, value in index.items() if isinstance(value, list) and len(value) == 2}


def _models(folder: Path, names, workspace, registry, catalog):
    gguf = any(n.lower().endswith(".gguf") for n in names)
    if gguf:
        yield from catalog.candidates(folder, names, workspace)
    elif "model_index.json" in names:
        repo = external.snapshot(folder)
        yield li.Found(str(folder), str(folder), li._title(folder, {"repo": repo[0]} if repo else None), "unsupported", {
            "en": "Kakapo cannot use Diffusers pipelines from a local folder yet.",
            "zh": "Kakapo 暂时不能从本机文件夹使用 Diffusers 模型。"})
    remaining = {n for n in names if folder / n not in catalog.claimed}
    # A GGUF repository can also carry a config for the upstream model.
    if ({"model.safetensors.index.json", "adapter_config.json"} & remaining
            or ("config.json" in remaining and (not gguf or any(n.endswith(".safetensors") for n in remaining)))
            or any(re.fullmatch(r"model-\d+-of-\d+\.safetensors", n) for n in remaining)):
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
