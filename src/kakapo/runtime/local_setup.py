"""Read-only component planning for in-place models, and checks for explicit setup jobs."""
from __future__ import annotations

import hashlib
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path

from kakapo import models, portable
from kakapo.runtime import chat_runtimes, files, program_bundles, runtime_manager, runtime_plugins, setup


def _component(kind, build, name, version, ready, *, size=None, license="", copy=None, target=None):
    key = hashlib.sha256(repr(build).encode()).hexdigest()
    return dict(id=f"{kind}:{key}", kind=kind, name=name, version=version, ready=bool(ready),
                download_bytes=size, reusable=copy is not None, license=license, copy=copy, runtime_target=target)


def chat_ready(found):
    try:
        return chat_runtimes.ready(found.runtime, Path(found.folder))
    except (OSError, ValueError, KeyError):
        return False


def _managed_build(runtime, folder):
    """Identify the active/pinned build or the exact stable lock that prepare() would install."""
    chosen = runtime_manager.binding(runtime, folder)
    stable = runtime_manager.stable_versions(runtime)
    version = chosen["version"] if chosen else stable[0]["id"] if stable else ""
    if pin := next((s for s in stable if s["id"] == version), None):
        return pin["label"], (runtime, version, runtime_manager.env_key(runtime_manager.lock_here(pin["path"])))
    return version, (runtime, version)


def _named_build(name):
    if env := models.envs().get(name):
        python, _, lock, extras = env
        return f"Python {python}", (name, python, Path(lock).read_bytes(), extras)
    return "", name


def _chat_environment(found):
    runtime = found.runtime
    spec = chat_runtimes.profile(chat_runtimes.for_loader(runtime))
    if spec.managed_versions:
        version, build = _managed_build(runtime, Path(found.folder))
    elif spec.setup_env:
        version, build = _named_build(spec.setup_env)
    else:
        version, build = "", (runtime, spec.packages)
    target = runtime if spec.managed_versions and runtime_manager.manageable(runtime) else None
    return _component("environment", build, runtime, version, chat_ready(found), target=target)


def _audio_environment(provider, family, workspace, existing):
    # As in Registry._with_runtime, a family can override the provider's default lock.
    # A registered model may also have its own version pin or private environment.
    v, manifest = provider.variant, provider.manifest
    variant = replace(v, runtime=provider.id, family=family, lock=manifest.runtime.locks.get(family, v.lock))
    p = existing or replace(provider, code=provider.folder, variant=variant)
    ready = setup.env_ready(p, workspace)
    if managed := runtime_plugins.runtime_id(p):
        version, identity = _managed_build(managed, p.folder if existing else None)
    elif p.variant.env:
        version, identity = _named_build(p.variant.env)
    else:
        key = setup.lock_key(p)
        version = f"Python {p.variant.python}" if p.variant.python else ""
        identity = key or (provider.id, v.name, setup.lock_stamp(p))
        if not ready and key:
            shared = setup._ws(workspace) / "work" / "envs" / f"{setup.LOCK_ENV}{key}"
            ready = (shared / setup.DONE).is_file() and portable.env_python(shared).is_file()
    return _component("environment", identity, provider.name, version, ready, license=manifest.code_licence, target=managed)


def components(found, workspace, registry, *, existing=None):
    """A scan must not adopt downloads, probe symlinks or write a setup receipt."""
    if found.status != "ready":
        return []
    if found.task == "chat":
        return [_chat_environment(found)]
    provider = registry.get(found.runtime)
    if not provider or provider.source != "bundled" or not provider.variant:
        return []
    v, manifest = provider.variant, provider.manifest
    result = []
    if v.weights:
        paths = setup.weights_paths(provider, workspace)
        ready = all(w.files and all(files._noted(paths[w.name], f) for f in w.files) for w in v.weights)
        size = round(sum(w.size_mb for w in v.weights) * 1_000_000) if all(w.size_mb for w in v.weights) else None
        result.append(_component("program", (provider.id, manifest.version, v.name, v.weights), provider.name, manifest.version,
                                 ready, size=size, license=manifest.code_licence, copy=program_bundles.describe(provider),
                                 target=runtime_plugins.program_id(provider)))
    result.append(_audio_environment(provider, found.family, workspace, registry.get(existing) if existing else None))
    return result


def outcome(found, plan, existing):
    """Return a machine-readable reason and UI actions, independently of localized problem text."""
    if found.needs_server:
        return "chat_needs_server", ["chat_server", "browse"]
    if found.status == "incomplete":
        return "incomplete", ["locate", "rescan"]
    if found.status != "ready":
        return ("unavailable_here" if found.unavailable else "unrecognized"), ["browse"]
    if not plan:
        return "unavailable_here", ["browse"]
    actions = ["open"] if existing else []
    if all(c["ready"] for c in plan):
        return ("registered", actions) if existing else ("ready", ["review", "setup"])
    if any(c["copy"] and not c["ready"] for c in plan):
        actions.append("copy")
    return "needs_components", ["review", "setup", *actions]


def check(approved, current):
    """A shared install can finish in the meantime. New work or changed terms need a new review."""
    def terms(c):
        return {k: v for k, v in c.items() if k != "ready"}
    if (not approved or len(approved) != len(current)
            or any(terms(a) != terms(c) or (a["ready"] and not c["ready"]) for a, c in zip(approved, current))):
        raise ValueError("The required setup changed. Review the model again.")


@contextmanager
def installing(plan, stop):
    """Serialize competing jobs before rechecking the plan. Setup still takes its own directory locks."""
    with ExitStack() as held:
        for component in sorted({c["id"] for c in plan}):
            lock = setup.making_lock(("local-component", component))
            while not lock.acquire(timeout=.2):
                if stop():
                    raise setup.Stopped
            held.callback(lock.release)
        if stop():
            raise setup.Stopped
        yield
