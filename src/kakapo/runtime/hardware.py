"""Host adapters for build selection, compute detection and conservative memory estimates.

A distribution can serve multiple targets. Only the selected adapter controls the
memory estimate. No GPU library is loaded to inspect the catalogue.
"""
from __future__ import annotations

import functools
import math
import os
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass


def apple_silicon() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


@functools.lru_cache(maxsize=1)
def nvidia_gpus() -> tuple:
    """Physical NVIDIA inventory. Include UUIDs for resolving visibility masks, never for public display.
    Asked once per process; PyTorch is not needed."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return ()
    try:
        out = subprocess.run([smi, "--query-gpu=name,memory.total,driver_version,uuid,index", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    gpus = []
    for line in out.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) in (3, 5):
            try:
                gpu = {"name": parts[0], "vram_gb": round(float(parts[1]) / 1024, 1), "driver": parts[2]}
                if len(parts) == 5:
                    gpu.update(uuid=parts[3], index=int(parts[4]))
                gpus.append(gpu)
            except ValueError:
                pass
    return tuple(gpus)


def selected_gpu(inventory):
    """Map the configured CUDA ordinal through CUDA_VISIBLE_DEVICES without importing torch.

    Only use an unambiguous match. Do not report the memory of a different device when a
    mask truncates enumeration or names a partition whose capacity we cannot determine.
    """
    device = os.environ.get("KAKAPO_DEVICE", "").strip().lower() or "cuda"
    if os.environ.get("KAKAPO_BACKEND", "").strip().lower() == "cpu" or not re.fullmatch(r"cuda(?::[0-9]+)?", device):
        return None
    ordinal = int(device.partition(":")[2] or 0)
    gpus = inventory()
    mask = os.environ.get("CUDA_VISIBLE_DEVICES")
    if mask is None:
        return gpus[ordinal] if ordinal < len(gpus) else None
    visible = []
    for token in mask.split(","):
        token = token.strip()
        if token.startswith("GPU-"):
            matches = [gpu for gpu in gpus if gpu.get("uuid", "").startswith(token)]
        else:
            matches = [gpu for i, gpu in enumerate(gpus) if token == str(gpu.get("index", i))]
        if len(matches) != 1 or any(matches[0] is item for item in visible):
            break
        visible.append(matches[0])
    return visible[ordinal] if ordinal < len(visible) else None


@dataclass(frozen=True)
class Probes:
    apple_silicon: Callable
    selected_gpu: Callable


@dataclass(frozen=True)
class Adapter:
    package: str
    where: str
    share: float = 1.
    reserve_gb: float = 0.
    dedicated: bool = False
    detect: Callable[[Probes], bool | dict | None] | None = None

    def room(self, total, name=""):
        available = max(0., round(total * self.share - self.reserve_gb, 1))
        # The user's cap may reserve additional room for other applications.
        try:
            cap = float(os.environ.get("KAKAPO_MODEL_BUDGET_GB", ""))
        except ValueError:
            cap = None
        if cap is not None and math.isfinite(cap) and cap > 0:
            available = min(available, cap)
        return dict(where=self.where, name=name, total_gb=total, room_gb=available)


# This table describes installed distribution families. CPU and CUDA share
# PyTorch packages but have distinct compute identities and memory budgets.
ADAPTERS = {
    "mlx": Adapter("mlx", "mac", share=.7, detect=lambda probes: probes.apple_silicon()),
    "cuda": Adapter("cuda", "gpu", reserve_gb=1., dedicated=True, detect=lambda probes: probes.selected_gpu()),
    "cpu": Adapter("cuda", "cpu", share=.5),
}
PACKAGES = tuple(dict.fromkeys(a.package for a in ADAPTERS.values()))


def _forced():
    return os.environ.get("KAKAPO_BACKEND", "").strip().lower()


def host_backends(probes: Probes):
    forced = _forced()
    if forced == "cpu" or (forced == ADAPTERS["cpu"].package and os.environ.get("KAKAPO_DEVICE", "").strip().lower() == "cpu"):
        return ("cpu",)
    if forced in ADAPTERS:
        return forced, "cpu"
    for backend, adapter in ADAPTERS.items():
        if adapter.detect and adapter.detect(probes):
            return backend, "cpu"
    return ("cpu",)


def package(host_backends):
    target = _forced() or host_backends()[0]
    if target not in ADAPTERS:
        raise SystemExit(f"KAKAPO_BACKEND must be one of {', '.join(ADAPTERS)}, not {target!r}")
    return ADAPTERS[target].package


def room(backend, probes: Probes, ram):
    adapter = ADAPTERS[backend]
    if adapter.dedicated:
        if adapter.detect and (info := adapter.detect(probes)):
            return adapter.room(info["vram_gb"], info["name"])
        adapter = ADAPTERS["cpu"]
    return adapter.room(ram())


def torch_device():
    if forced := os.environ.get("KAKAPO_DEVICE"):
        return forced
    if _forced() == "cpu":
        return "cpu"
    import torch

    if torch.backends.mps.is_available():
        return "mps"
    return "cuda" if torch.cuda.is_available() else "cpu"
