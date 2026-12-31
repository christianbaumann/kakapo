"""Read GGUF metadata without loading weights. Only bundled runtimes may opt in.

A listed package supplies the worker's task, entry point, session options and
relative file layout. Never derive any of those from untrusted model metadata.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import struct
from collections import defaultdict
from pathlib import PurePosixPath

from kakapo import hub
from kakapo.runtime import external
from kakapo.runtime import local_inspect as li

# GGUF scalar types, excluding string (8) and array (9).
WIDTH = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

# GGML type id -> (elements per block, stored bytes) for common weights.
# For other quantizations check the start of the data without guessing its encoding.
# https://github.com/ggml-org/llama.cpp/blob/master/gguf-py/gguf/constants.py
BLOCK = {
    0: (1, 4), 1: (1, 2), 2: (32, 18), 3: (32, 20), 6: (32, 22), 7: (32, 24), 8: (32, 34), 9: (32, 36),
    10: (256, 84), 11: (256, 110), 12: (256, 144), 13: (256, 176), 14: (256, 210), 15: (256, 292),
    16: (256, 66), 17: (256, 74), 18: (256, 98), 19: (256, 50), 20: (32, 18), 21: (256, 110),
    22: (256, 82), 23: (256, 136), 24: (1, 1), 25: (1, 2), 26: (1, 4), 27: (1, 8), 28: (1, 8),
    29: (256, 56), 30: (1, 2), 34: (256, 54), 35: (256, 66), 39: (32, 17), 40: (64, 36),
    41: (128, 18), 42: (64, 18), 43: (1, 1),
}


def _single_speaker(arrays, prefix):
    """Read only an embedded config. Filenames in a GGUF are never opened on disk."""
    try:
        names, offsets, data = (arrays[f"{prefix}.{key}"] for key in ("names", "offsets", "data"))
        if (len(offsets) != len(names) + 1 or offsets[0] != 0 or offsets[-1] != len(data)
                or any(a > b for a, b in zip(offsets, offsets[1:])) or names.count("config.json") != 1):
            return False
        i = names.index("config.json")
        config = json.loads(data[offsets[i]:offsets[i + 1]].decode("utf-8"), object_pairs_hook=li._unique_object)
        return li.single_speaker(config)
    except (KeyError, TypeError, ValueError, RecursionError):
        return False


def metadata(path, keys, embedded=()):
    """Bound both bytes and iterations, including skipped tokenizer arrays."""
    limit = min(path.stat().st_size, li.HEADER_MOST)
    with path.open("rb") as f:
        def read(n):
            if f.tell() + n > limit:
                raise ValueError
            data = f.read(n)
            if len(data) != n:
                raise ValueError
            return data

        def number(fmt):
            return struct.unpack(fmt, read(struct.calcsize(fmt)))[0]

        def string():
            n = number("<Q")
            if n > 4096:
                raise ValueError
            return read(n).decode("utf-8")

        def skip(n):
            if f.tell() + n > limit:
                raise ValueError
            f.seek(n, 1)

        magic, version, tensors, count = struct.unpack("<4sIQQ", read(24))
        if magic != b"GGUF" or version not in (2, 3) or not 0 < tensors <= 200_000 or count > 65536:
            raise ValueError
        result = {}
        # Only trusted providers name embedded manifests. They are optional, with
        # smaller bounds than the full header to avoid reading large payloads.
        arrays = {}
        fields = {f"{p}.{suffix}": kind for p in embedded for suffix, kind in (("names", 8), ("offsets", 10), ("data", 0))}
        alignment = None
        budget = 1_000_000
        for _ in range(count):
            key, kind = string(), number("<I")
            if key in fields:
                if kind != 9 or key in arrays:
                    raise ValueError
                arrays[key] = None
            if key == "general.alignment":
                if kind != 4 or alignment is not None:
                    raise ValueError
                alignment = number("<I")
                if not alignment or alignment & (alignment - 1):
                    raise ValueError
            elif key == "tokenizer.chat_template" and kind == 8:
                # Chat templates may exceed the string limit. Check presence
                # without storing, rendering or interpreting the template.
                n = number("<Q")
                skip(n)
                if n:
                    result[key] = True
            elif key in keys:
                if kind != 8 or key in result:
                    raise ValueError
                result[key] = string()
            elif kind == 8:
                skip(number("<Q"))
            elif kind == 9:
                item, length = number("<I"), number("<Q")
                if item == 8:
                    budget -= length
                    if budget < 0:
                        raise li._unsupported("This GGUF tokenizer exceeds the inspection limit.",
                                              "此 GGUF 分词器超出检查限制。")
                    if fields.get(key) == item and length <= 128:
                        arrays[key] = [string() for _ in range(length)]
                    else:
                        for _ in range(length):
                            skip(number("<Q"))
                elif fields.get(key) == item == 10 and length <= 129:
                    arrays[key] = [number("<Q") for _ in range(length)]
                elif fields.get(key) == item == 0 and length <= 2**20:
                    arrays[key] = read(length)
                else:
                    skip(WIDTH[item] * length)
            else:
                skip(WIDTH[kind])
        # A metadata-only stub or a truncated tensor directory is not a model.
        alignment = alignment or 32
        end = 0
        for _ in range(tensors):
            if not string():
                raise ValueError
            dims = number("<I")
            if not 1 <= dims <= 4:
                raise ValueError
            shape = [number("<Q") for _ in range(dims)]
            kind, offset = number("<I"), number("<Q")
            if not all(shape) or offset % alignment:
                raise ValueError
            size = 1
            if kind in BLOCK:
                width, block_bytes = BLOCK[kind]
                if shape[0] % width:
                    raise ValueError
                size = math.prod(shape) // width * block_bytes
            end = max(end, offset + size)
        start = f.tell() + (-f.tell() % alignment)
        if start + end > path.stat().st_size:
            raise ValueError
        for prefix in embedded:
            if any(k.startswith(prefix + ".") for k in arrays):
                result[prefix] = _single_speaker(arrays, prefix)
        return result


class Catalog:
    def __init__(self, registry):
        self.registry = registry
        self.by_name = defaultdict(list)
        self.repo_dirs = defaultdict(set)
        self.by_family = defaultdict(list)
        self.parts = set()
        self.claimed = set()
        self.keys = {"general.architecture"}
        self.embedded = set()
        for plugin in registry.runtimes():
            if plugin.source != "bundled" or "*.gguf" not in plugin.manifest.runtime.weights:
                continue
            rt = hub.Runtime(plugin)
            if not (spec := rt.table.get("local_gguf")):
                continue
            if "family_key" in spec:
                self.keys.add(spec["family_key"])
            if prefix := spec.get("embedded_files"):
                self.embedded.add(prefix)
            non_runtime = set(spec.get("non_runtime_files", ()))
            for rule in rt.spec.search:
                if not rule.listed or rule.contract not in hub.WRITES:
                    continue
                for family, row in rt.builds(rule.contract):
                    files = [p for p in map(PurePosixPath, row["files"]) if p.name not in non_runtime]
                    main = PurePosixPath(row["path"]) if row.get("path") else next((p for p in files if p.suffix == ".gguf"), None)
                    if main not in files or main.suffix != ".gguf":
                        continue
                    # Repository prefixes are irrelevant in a user's library.
                    names = [p.relative_to(main.parent).as_posix() for p in files if p.is_relative_to(main.parent)]
                    if len(names) != len(files):
                        continue
                    self.repo_dirs[row["repo"]].add(main.parent)
                    self.parts.update(names)
                    build = rt, rule, family, row, names
                    self.by_name[main.name].append(build)
                    if "family_key" in spec:
                        self.by_family[spec["architecture"], spec["family_key"], row.get("family", family)].append(build)

    def cached(self, snapshot, workspace):
        """Offer one picker entry per folder. Only probe catalog paths inside a revision."""
        repo = external.repo_of(snapshot)
        if not repo:
            return
        for relative in sorted({PurePosixPath("."), *self.repo_dirs.get(repo[0], ())}):
            folder = snapshot / relative
            try:
                if folder.resolve(strict=True) != folder:
                    continue
                with os.scandir(folder) as entries:
                    names = set()
                    for i, entry in enumerate(entries):
                        if i >= li.NAMES_MOST:
                            break
                        if entry.name.lower().endswith(".gguf") and entry.name.isprintable():
                            names.add(entry.name)
                best = None
                for found in self.candidates(folder, names, workspace):
                    if found.package and found.status != "unsupported":
                        best = found
                        if found.status == "ready":
                            break
                if best:
                    best.origin["ref"] = (PurePosixPath(repo[0]) / relative).as_posix()
                    yield best
            except OSError:
                continue

    def matches(self, name, meta):
        arch = meta.get("general.architecture")
        exact = False
        for rt, rule, family, row, files in self.by_name.get(name, ()):
            spec = rt.table["local_gguf"]
            base = row.get("family", family)
            # Some packages are published in the upstream architecture. The
            # alternate is valid only for this exact catalog entry point.
            alternative = spec.get("alternative_architectures", {}).get(base)
            if not alternative or arch != alternative:
                if arch != (spec.get("architecture") or row[spec["architecture_field"]]):
                    continue
                if "family_key" in spec and meta.get(spec["family_key"]) != base:
                    continue
            exact = True
            yield rt, rule, family, row, files
        if exact:
            return
        # A renamed file is sufficient only when the embedded family uniquely
        # determines a single-file loader. Never guess a route or missing part.
        for key, value in meta.items():
            builds = self.by_family.get((arch, key, value))
            if not builds or any(len(b[4]) != 1 or not b[3].get("path") for b in builds):
                continue
            if len({(rt.id, rule.contract, family) for rt, rule, family, _, _ in builds}) == 1:
                rt, rule, family, row, _ = builds[0]
                yield rt, rule, family, {**row, "name": li.clean_name(PurePosixPath(name).stem)}, [name]

    def candidates(self, folder, names, workspace):
        companions = []
        real = os.path.realpath(folder)
        for name in sorted(names):
            if not name.lower().endswith(".gguf"):
                continue
            if name not in self.by_name and name in self.parts:
                companions.append(name)
                continue
            try:
                path = li._file(real, name)
                meta = metadata(path, self.keys, self.embedded)
            except li.NotUsable as ex:
                yield li.Found(str(folder), real, name, ex.status, ex.problem, ex.missing)
                continue
            except (KeyError, ValueError, OSError):
                yield li.Found(str(folder), real, name, "incomplete", {
                    "en": f"{name} contains incomplete or invalid GGUF data.",
                    "zh": f"{name} 的 GGUF 数据不完整或无效。"}, [name])
                continue
            matched = {}
            for rt, rule, family, row, files in self.matches(name, meta):
                self.claimed.update(folder / n for n in files)
                # Registrations keep this key, so it must survive catalog
                # updates to the files or session options. Mirrors repeat a
                # package. An alternative with other companions adds its name.
                identity = [rt.id, rule.contract, family, name]
                layouts = matched.setdefault(tuple(identity), [])
                layout = sorted(files), row.get("session") or {}
                if layout in layouts:
                    continue
                if layouts:
                    identity.append(row.get("package") or row["ref"])
                layouts.append(layout)
                key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                found = li.Found(str(folder), real, row.get("name") or family, task=rule.task, contract=rule.contract,
                                 family=family, runtime=rt.id, runtime_name=rt.label, package=key, filename=name)
                if repo := external.snapshot(folder):
                    found.origin = {"repo": repo[0], "revision": repo[1]}
                try:
                    if li.owned(folder, workspace):
                        raise li._unsupported("Kakapo already manages this folder.", "此目录已由 Kakapo 管理。")
                    if not rt.plugin.variant:
                        found.unavailable = True
                        why = rt.not_here(self.registry.platform)
                        raise li._unsupported(why["en"], why["zh"])
                    found.files = self._files(real, name, files)
                    found.bytes = sum(s["size"] for s in found.files.values())
                    j = hub._listed(rt, family, row, rule.task, self.registry.platform)
                    facts = hub.listed_facts(rt, family, row, j, found.bytes, {})
                    if rule.contract == "speak/1" and row.get("check_speakers") and not facts["presets"]:
                        prefix = rt.table["local_gguf"].get("embedded_files")
                        checks = [meta[prefix]] if prefix in meta else []
                        if "config.json" in files:  # only a sidecar required by this package
                            checks.append(li.single_speaker(li._json(real, "config.json")))
                        facts["fixed_voice"] = bool(checks) and all(checks)
                    facts.update(external=True, repo="", only=[], gated=False, path=name if row.get("path") else "",
                                 page=rt.plugin.manifest.homepage)
                    found.facts, found.languages, found.memory_gb = facts, facts["languages"], facts["memory_gb"]
                except li.NotUsable as ex:
                    found.status, found.problem, found.missing = ex.status, ex.problem, ex.missing
                yield found
            if not matched:
                if meta.get("general.architecture") and meta.get("tokenizer.chat_template"):
                    yield li.Found(str(folder), real, name, "unsupported", {
                        "en": "This file contains a chat template. If it is a chat model, load it in a local chat server. For audio, check the original package layout or browse compatible models.",
                        "zh": "此文件包含对话模板。如果是对话模型，请用本机对话服务加载。如果是音频模型，请检查原始文件结构或浏览兼容模型。"}, task="chat", needs_server=True)
                else:
                    yield li.Found(str(folder), real, name, "unsupported", {
                        "en": "No local loader matches this GGUF. Check the original filename and package layout.",
                        "zh": "没有匹配此 GGUF 的本地加载器。请检查原始文件名和模型包结构。"})

        for name in companions:
            if folder / name not in self.claimed:
                yield li.Found(str(folder), real, name, "incomplete", {
                    "en": "This file is part of a package. Choose a folder with the main GGUF and its companion files.",
                    "zh": "这是模型包的配套文件。请选择包含主 GGUF 和配套文件的目录。"})

    def _files(self, real, name, files):
        stats, missing = {}, []
        for part in files:
            try:
                path = li._file(real, part)
                if part != name and part.endswith(".gguf"):
                    metadata(path, self.keys)
                if part.endswith(".safetensors"):
                    li._tensors(real, part)
                stats[part] = external.stat_of(path)
            except li.NotUsable as ex:
                if ex.status != "incomplete":
                    raise
                missing.append(part)
            except (KeyError, ValueError, OSError):
                missing.append(part)
        if missing:
            raise li._absent(missing)
        return stats
