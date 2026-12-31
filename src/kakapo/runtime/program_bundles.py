"""Reuse a bundled runtime's exact program build from a user-selected installation.

The bundled inventory is an allowlist for copying. The final authority remains
the archive's unpacked tree hash in plugin.toml. Only a managed, verified copy
can be activated. The source supplies neither receipts nor executable modes.
"""
from __future__ import annotations

import ntpath
import os
import re
import tempfile
import tomllib
from functools import lru_cache
from pathlib import Path

from kakapo import models, portable
from kakapo.runtime import external, files, setup

INVENTORY = "locks/program-files.toml"


def _safe(name: str) -> bool:
    return ("\\" not in name and ":" not in name and not ntpath.isreserved(name)
            and all(part not in ("", ".", "..") for part in name.split("/")))


@lru_cache(maxsize=16)
def _read(path, stamp, size, build):
    with path.open("rb") as f:
        rows = tomllib.load(f)["builds"][build]
    # Every model of this build shares the same trusted file list. Validate it
    # once per inventory revision, even when scanning a large library.
    if all(_safe(rel) and type(spec["bytes"]) is int and spec["bytes"] >= 0
           and re.fullmatch("[0-9a-f]{64}", spec["sha256"]) and type(spec.get("executable", False)) is bool
           for rel, spec in rows.items()):
        return rows
    return None


def _bundle(plugin):
    """Only fully described, single-archive builds of a bundled provider can be copied."""
    if plugin.source != "bundled" or not plugin.manifest.runtime or not plugin.variant or len(plugin.variant.weights) != 1:
        return None
    w, = plugin.variant.weights
    if w.source != "url" or w.owner or w.store or len(w.files) != 1:
        return None
    archive, = w.files
    if not archive.unpack or not _safe(archive.path):
        return None
    path = Path(plugin.folder) / INVENTORY
    try:
        stat = path.stat()
        rows = _read(path, stat.st_mtime_ns, stat.st_size, archive.sha256)
        if not rows:
            return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return w, archive, rows


def describe(plugin) -> dict | None:
    """An optional source for a program component. Reads only Kakapo's own files."""
    bundle = _bundle(plugin)
    if not bundle:
        return None
    _, archive, rows = bundle
    return dict(runtime=plugin.id, version=plugin.manifest.version, build=archive.sha256,
                bytes=sum(spec["bytes"] for spec in rows.values()))


def _stage(source, stage, archive, rows, stopped, progress, mismatch):
    """Read only listed regular files. A changed program, missing part or unsafe path aborts the whole copy."""
    target = stage / archive.path
    progress("install")
    for rel, spec in rows.items():
        if stopped():
            raise setup.Stopped("The program copy was stopped.")
        src = source / rel
        if src.parent.resolve(strict=True) != src.parent or portable.is_link(src):
            raise ValueError("Choose the original installation folder without links.")
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        with portable.open_regular(src) as reader, dst.open("xb") as out:
            left = spec["bytes"]
            if os.fstat(reader.fileno()).st_size != left:
                raise ValueError(mismatch)
            while left:
                if stopped():
                    raise setup.Stopped("The program copy was stopped.")
                data = reader.read(min(left, files.CHUNK))
                if not data:
                    raise ValueError(mismatch)
                out.write(data)
                left -= len(data)
        if files.sha256_of(dst, stopped) != spec["sha256"]:
            raise ValueError(mismatch)
        dst.chmod(0o755 if spec.get("executable") else 0o644)
    progress("verify")
    if files.tree_hash(target, stopped) != archive.sha256:
        raise ValueError(mismatch)
    if not files._write_note(target, archive, None):
        raise ValueError("Cannot save the verified program. Check free space and folder permissions.")


def copy_program(plugin, folder, workspace, stopped, progress) -> None:
    """Copy into the program's existing managed location, never downloading a fallback."""
    bundle = _bundle(plugin)
    if not bundle:
        raise ValueError("This build cannot be copied. Review the available runtime downloads.")
    w, archive, rows = bundle
    dest = Path(setup.weights_paths(plugin, workspace)[w.name])
    source = Path(folder).expanduser()
    if not source.is_absolute() or ".." in source.parts or portable.is_link(source) or not source.is_dir():
        raise ValueError("Choose the original program folder on this computer.")
    source = source.resolve(strict=True)
    mismatch = (f"Choose the complete {plugin.name} {plugin.manifest.version} build for this computer "
                f"or review its download ({archive.size_mb:g} MB).")
    try:
        with setup.making_lock(dest):
            root = setup._models_dir(setup._ws(workspace))
            if not models._inside(dest / archive.path, root) or external.overlaps(dest, source):
                raise ValueError("Choose a separate installation outside Kakapo's managed program folder.")
            if portable.is_link(files._note(dest / archive.path)):
                raise ValueError("The program receipt is a link. Remove the damaged installation first.")
            if files._noted(dest, archive):
                return  # Another approved setup has already finished this component.
            external.guard(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".program-") as temp:
                stage, old = Path(temp) / "copy", Path(temp) / "old"
                _stage(source, stage, archive, rows, stopped, progress, mismatch)
                if stopped():
                    raise setup.Stopped("The program copy was stopped.")
                if dest.exists():
                    portable.replace(dest, old)
                try:
                    portable.replace(stage, dest)
                except BaseException:
                    if old.exists():
                        portable.replace(old, dest)
                    raise
    except files.Stopped:
        raise setup.Stopped("The program copy was stopped.") from None
    except FileNotFoundError:
        raise ValueError(mismatch) from None
    except OSError as ex:
        raise ValueError("Cannot copy the program. Check free space, folder permissions and the installation path.") from ex
