"""Local see/1. Resolve an operator-configured provider once per job, never from video or agent input.

A timed frame set, a question and a schema go in. Only the structured answer comes back.
A text chat endpoint is never implicitly authorized to receive images.
"""
import json
import os
import re
import secrets
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from kakapo import cancellation, config, llm_builtin, llm_providers
from kakapo.project.model import ProjectError
from kakapo.runtime import chat_client, chat_runtimes, protocol, weights
from kakapo.runtime.worker import WorkerClient

SETUP = ("Select a local chat folder with image support, set KAKAPO_VISION to a local vision folder or a loopback vision endpoint, "
         "or describe sounds with their times.")
# Only reviewed runtime implementations may load a checkpoint. Architecture names never select code.
IMAGE_LOADERS = ("mlx-vlm", chat_runtimes.TORCH)


@dataclass(frozen=True)
class Provider:
    label: str
    target: str
    runtime: str = ""
    python: str = ""


def resolve(project):
    if project.policy != "personal":
        raise ProjectError("Local models without a verified licence can only run in personal projects.")
    choice = llm_providers.parse(os.environ.get("KAKAPO_VISION"))
    if choice and choice.kind == "endpoint":
        if llm_providers.Endpoint.problem(choice.target):
            raise ProjectError("Vision requires a loopback model endpoint with a model ID.")
        return Provider(llm_providers.label(choice), choice.target)
    if choice and choice.kind != "folder":
        raise ProjectError(SETUP)
    folder = Path(choice.target) if choice else llm_providers.folder() or config.llm_chosen()
    if not folder or not config.is_llm_folder(folder):
        raise ProjectError(SETUP)
    cfg = chat_runtimes.metadata(folder / "config.json")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", str(cfg.get("model_type", ""))):
        raise ProjectError(SETUP)
    if not isinstance(cfg.get("vision_config"), dict) or not cfg["vision_config"] or cfg.get("model_file") or cfg.get("auto_map"):
        raise ProjectError(SETUP)
    loaders = chat_runtimes.profile(chat_runtimes.default_engine()).loaders
    loader = next((name for name in IMAGE_LOADERS if name in loaders), None)
    if not loader:
        raise ProjectError(SETUP)
    try:
        python = chat_runtimes.worker_python(loader, folder) or sys.executable
    except chat_runtimes.NeedsSetup as error:
        raise ProjectError(str(error)) from None
    repo = (weights.marked(folder) or {}).get("repo")
    label = repo if isinstance(repo, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", repo) else config.llm_label(folder)
    return Provider(label, str(folder), loader, str(python))


def _worker(provider):
    import kakapo_plugin

    env = config.child_env()
    env.update(PYTHONPATH=os.pathsep.join((str(config.PACKAGE_PARENT), str(Path(kakapo_plugin.__file__).resolve().parents[1]))),
               HF_HUB_OFFLINE="1", PYTHONNOUSERSITE="1", KAKAPO_CHAT_RUNTIME=provider.runtime)
    return WorkerClient([provider.python, "-P", "-m", "kakapo.runtime.vision_worker"], protocol=1, env=env,
                        name="vision", watch_idle=False, load_params={"weights": {"main": provider.target}},
                        resident="vision-" + secrets.token_hex(6), make_room=True, need_gb=llm_builtin.need_gb(provider.target))


def _run(worker, item):
    done, watcher = chat_client._watch(worker, time.time() + 240, cancellation.current())
    try:
        result = worker.run("see/1", [item], retry_oom=False)["items"][0]
    except protocol.Cancelled:
        cancellation.checkpoint()
        raise ProjectError("Vision took too long. Choose a smaller vision model or a shorter range.") from None
    finally:
        done.set()
        watcher.join()
    if not result.get("ok"):
        raise ProjectError("The local vision worker could not read these frames. Check the selected model and runtime.")
    return result["text"]


@contextmanager
def session(provider):
    """Keep the same vision worker through timing refinement. Free it before generating sound."""
    worker = _worker(provider) if provider.runtime else None
    try:
        def see(frames, question, schema, limit):
            cancellation.checkpoint()
            times = ", ".join(f"{i}: {frame['at_s']:.4f}s" for i, frame in enumerate(frames, 1))
            prompt = f"The pictures are in time order. Picture numbers and times: {times}.\n{question}"
            images = [f["jpeg"] for f in frames]
            if worker:
                text = _run(worker, dict(key="q", images=images, prompt=prompt, schema=schema, max_tokens=limit))
            else:
                parts = [dict(type="image_url", image_url=dict(url="data:image/jpeg;base64," + im)) for im in images]
                parts.append(dict(type="text", text=prompt))
                served = llm_providers.Served(*llm_providers.Endpoint._split(provider.target))
                text, _ = served(parts, schema, max_tokens=limit)
            cancellation.checkpoint()
            return json.loads(text)

        yield see
    except (RuntimeError, OSError, protocol.WorkerError) as error:
        cancellation.checkpoint()
        raise ProjectError("The vision provider failed. Check that the local model supports images.") from error
    finally:
        if worker:
            try:
                worker.shutdown()
            finally:
                worker.unregister()
