"""Read GGUF metadata without loading weights. Only bundled runtimes may opt in.

A listed package supplies the worker's task, entry point, session options and
relative file layout. Never derive any of those from untrusted model metadata.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
from collections import defaultdict
from pathlib import PurePosixPath

from kakapo import hub
from kakapo.runtime import external
from kakapo.runtime import local_inspect as li

# GGUF scalar types, excluding string (8) and array (9).
WIDTH = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def metadata(path, keys):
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
        budget = 500_000
        for _ in range(count):
            key, kind = string(), number("<I")
            if key in keys:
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
                        raise ValueError
                    for _ in range(length):
                        skip(number("<Q"))
                else:
                    skip(WIDTH[item] * length)
            else:
                skip(WIDTH[kind])
        # A metadata-only stub or a truncated tensor directory is not a model.
        last = 0
        for _ in range(tensors):
            if not string():
                raise ValueError
            dims = number("<I")
            if not 1 <= dims <= 4 or any(not number("<Q") for _ in range(dims)):
                raise ValueError
            read(4)
            last = max(last, number("<Q"))
        if f.tell() + last >= path.stat().st_size:
            raise ValueError
        return result


class Catalog:
    def __init__(self, registry):
        self.registry = registry
        self.by_name = defaultdict(list)
        self.by_family = defaultdict(list)
        self.parts = set()
        self.claimed = set()
        self.keys = {"general.architecture"}
        for plugin in registry.runtimes():
            if plugin.source != "bundled" or "*.gguf" not in plugin.manifest.runtime.weights:
                continue
            rt = hub.Runtime(plugin)
            if not (spec := rt.table.get("local_gguf")):
                continue
            if "family_key" in spec:
                self.keys.add(spec["family_key"])
            for rule in rt.spec.search:
                if not rule.listed or rule.contract not in hub.WRITES:
                    continue
                for family, row in rt.builds(rule.contract):
                    files = [PurePosixPath(n) for n in row["files"]]
                    main = PurePosixPath(row["path"]) if row.get("path") else next((p for p in files if p.suffix == ".gguf"), None)
                    if main not in files or main.suffix != ".gguf":
                        continue
                    # Repository prefixes are irrelevant in a user's library.
                    names = [p.relative_to(main.parent).as_posix() for p in files if p.is_relative_to(main.parent)]
                    if len(names) != len(files):
                        continue
                    self.parts.update(names)
                    build = rt, rule, family, row, names
                    self.by_name[main.name].append(build)
                    if "family_key" in spec:
                        self.by_family[spec["architecture"], spec["family_key"], row.get("family", family)].append(build)

    def matches(self, name, meta):
        arch = meta.get("general.architecture")
        exact = False
        for rt, rule, family, row, files in self.by_name.get(name, ()):
            spec = rt.table["local_gguf"]
            if arch != (spec.get("architecture") or row[spec["architecture_field"]]):
                continue
            if "family_key" in spec and meta.get(spec["family_key"]) != row.get("family", family):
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
        for name in sorted(names):
            if not name.lower().endswith(".gguf"):
                continue
            if name not in self.by_name and name in self.parts:
                continue
            real = os.path.realpath(folder)
            try:
                path = li._file(real, name)
                meta = metadata(path, self.keys)
            except li.NotUsable as ex:
                yield li.Found(str(folder), real, name, ex.status, ex.problem, ex.missing)
                continue
            except (KeyError, ValueError, OSError):
                yield li.Found(str(folder), real, name, "incomplete", li._broken(name).problem, [name])
                continue
            matched = set()
            for rt, rule, family, row, files in self.matches(name, meta):
                self.claimed.update(folder / n for n in files)
                # Mirrors may publish the same package. Conversely one entry
                # point may have several tasks or different companion files.
                layout = [rt.id, rule.contract, family, name, sorted(files), row.get("session") or {}]
                key = hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest()
                if key in matched:
                    continue
                matched.add(key)
                found = li.Found(str(folder), real, row.get("name") or family, task=rule.task, contract=rule.contract,
                                 family=family, runtime=rt.id, runtime_name=rt.label, package=key, filename=name)
                if repo := external.snapshot(folder):
                    found.origin = {"repo": repo[0], "revision": repo[1]}
                try:
                    if li.owned(folder, workspace):
                        raise li._unsupported("Kakapo already manages this folder.", "此目录已由 Kakapo 管理。")
                    if not rt.plugin.variant:
                        why = rt.not_here(self.registry.platform)
                        raise li._unsupported(why["en"], why["zh"])
                    found.files = self._files(real, name, files)
                    found.bytes = sum(s["size"] for s in found.files.values())
                    j = hub._listed(rt, family, row, rule.task, self.registry.platform)
                    facts = hub.listed_facts(rt, family, row, j, found.bytes, {})
                    facts.update(external=True, repo="", only=[], gated=False, path=name if row.get("path") else "",
                                 licence="", licence_answers=None, page=rt.plugin.manifest.homepage)
                    found.facts, found.languages, found.memory_gb = facts, facts["languages"], facts["memory_gb"]
                except li.NotUsable as ex:
                    found.status, found.problem, found.missing = ex.status, ex.problem, ex.missing
                yield found
            if not matched:
                yield li.Found(str(folder), real, name, "unsupported", {
                    "en": "No local runtime matches this GGUF name and architecture. For chat, connect a local server.",
                    "zh": "没有匹配此 GGUF 文件名和架构的本机运行环境。聊天模型可连接本机服务器。"})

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
