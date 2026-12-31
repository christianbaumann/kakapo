"""Attach a verified installer to the prepared draft or refresh a published download."""

import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def gh(*args):
    return subprocess.check_output(["gh", *args], encoding="utf-8")


def installers(tag, target):
    suffix = {"mac": "macOS-arm64.dmg", "setup": "Linux-x86_64-Setup"}[target]
    return [Path("source/dist") / f"Kakapo-{tag}-{suffix}"]


def desktop(tag, platform):
    """The desktop app's installer built on this system, renamed as the release names it."""
    pattern, suffix = {"win32": ("*Setup*.exe", "Windows-x64-Desktop-Experimental.exe"),
                       "linux": ("*_amd64.deb", "Linux-x86_64-Desktop-Experimental.deb")}[platform]
    built, = Path("source/desktop/dist").glob(pattern)
    return [built.rename(built.with_name(f"Kakapo-{tag}-{suffix}"))]


def refresh(tag, release_id, files, *, draft):
    base = f"repos/{os.environ['GITHUB_REPOSITORY']}/releases"

    def assets():
        release = json.loads(gh("api", f"{base}/{release_id}"))
        if release["tag_name"] != tag or release["draft"] != draft or release.get("immutable"):
            raise SystemExit("Release changed")
        return {a["name"]: a for a in release["assets"]}

    def rename(asset, name):
        gh("api", "-X", "PATCH", f"{base}/assets/{asset['id']}", "-f", f"name={name}")

    # Upload under temporary names first. A failed upload must not remove a working installer.
    token = f"{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    current = assets()
    staged = {f"pending-{token}-{f.name}": f for f in files}
    try:
        with tempfile.TemporaryDirectory(dir=files[0].parent) as temp:
            for name, path in staged.items():
                (Path(temp) / name).hardlink_to(path)
            gh("release", "upload", tag, *(Path(temp) / name for name in staged))
        uploaded = assets()
        for name, path in staged.items():
            with path.open("rb") as stream:
                digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
            if uploaded[name]["state"] != "uploaded" or uploaded[name]["digest"] != digest:
                raise SystemExit(f"Upload verification failed for {name}")
        for name, path in staged.items():
            old = current.get(path.name)
            if old:
                rename(old, f"previous-{token}-{path.name}")
            try:
                rename(uploaded[name], path.name)
            except subprocess.CalledProcessError:
                if old:
                    rename(old, path.name)
                raise
            if old:
                gh("api", "-X", "DELETE", f"{base}/assets/{old['id']}")
    except (subprocess.CalledProcessError, SystemExit, KeyError):
        # A multi-file upload can stop partway through. Only clean up temporary
        # names from this attempt, never an already promoted or previous asset.
        with contextlib.suppress(subprocess.CalledProcessError, SystemExit):
            for name, asset in assets().items():
                if name in staged and name not in current:
                    gh("api", "-X", "DELETE", f"{base}/assets/{asset['id']}")
        raise


def attach(tag, release_id, files):
    if not all(f.stat().st_size for f in files):
        raise SystemExit("Empty installer")
    refresh(tag, release_id or os.environ["TARGET_ID"], files, draft=not release_id)


if __name__ == "__main__":
    tag = os.environ["TAG"]
    target, = sys.argv[1:]
    files = desktop(tag, sys.platform) if target == "desktop" else installers(tag, target)
    attach(tag, os.environ["RELEASE_ID"], files)
    package, = files
    with package.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"{sys.platform if target == 'desktop' else target}={digest}", file=output)
