"""Exercise the upload and replacement sequence without publishing a release."""

import hashlib
import json
import runpy
import subprocess
import tomllib
from pathlib import Path

import pytest

TAG = "v0.4.0-preview"
SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/release_assets.py"


def test_release_metadata_is_utf8_even_with_a_windows_locale(monkeypatch):
    notes = "“夜航”"
    module = runpy.run_path(str(SCRIPT))

    def output(args, *, encoding):
        assert args == ["gh", "api", "releases/77"]
        return notes.encode("utf-8").decode(encoding)

    monkeypatch.setattr(subprocess, "check_output", output)
    assert module["gh"]("api", "releases/77") == notes


@pytest.fixture
def build(tmp_path, monkeypatch):
    module = runpy.run_path(str(SCRIPT))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setenv("TARGET_ID", "77")
    files = module["installers"](TAG, "mac") + module["installers"](TAG, "setup")
    files[0].parent.mkdir(parents=True)
    for path in files:
        path.write_bytes(path.name.encode())
    return module["attach"], files


def test_draft_only_uploads_to_prepared_release(build, monkeypatch):
    attach, files = build
    assert [file.name for file in files] == [f"Kakapo-{TAG}-macOS-arm64.dmg", f"Kakapo-{TAG}-Linux-x86_64-Setup"]
    calls = []

    def gh(*args):
        calls.append(args)
        return json.dumps({"tag_name": TAG, "draft": False})

    monkeypatch.setitem(attach.__globals__, "gh", gh)
    with pytest.raises(SystemExit):
        attach(TAG, "", files)
    assert calls == [("api", "repos/owner/repo/releases/77")]


@pytest.mark.parametrize("release_id", ["", "77"])
@pytest.mark.parametrize("scenario", ["empty", "replace", "upload error", "bad digest", "rename error"])
def test_staged_upload(build, monkeypatch, release_id, scenario):
    attach, files = build
    base = "repos/owner/repo/releases"
    assets = {1: "manual.pdf"}
    if scenario != "empty":
        assets.update({i: file.name for i, file in enumerate(files, 2)})
    original = assets.copy()
    digests = {}

    def gh(*args):
        if args[:3] == ("release", "upload", TAG):
            for i, path in enumerate(args[3:], 10):
                assets[i] = path.name
                digests[i] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                if scenario == "upload error":
                    raise subprocess.CalledProcessError(1, "upload")
            if scenario == "bad digest":
                digests[10] = "wrong"
        elif args == ("api", base + "/77"):
            return json.dumps({"tag_name": TAG, "draft": not release_id, "assets": [
                dict(name=name, id=i, state="uploaded", digest=digests.get(i)) for i, name in assets.items()]})
        else:
            assert args[:2] == ("api", "-X")
            i = int(args[3].removeprefix(base + "/assets/"))
            if args[2] == "DELETE":
                del assets[i]
            else:
                assert args[2] == "PATCH" and args[4] == "-f"
                name = args[5].removeprefix("name=")
                assert name not in assets.values()
                if scenario == "rename error" and i == 10:
                    raise subprocess.CalledProcessError(1, "rename")
                assets[i] = name

    monkeypatch.setitem(attach.__globals__, "gh", gh)
    if scenario in ("empty", "replace"):
        attach(TAG, release_id, files)
        assert assets == {1: "manual.pdf", **{i: file.name for i, file in enumerate(files, 10)}}
    else:
        with pytest.raises((SystemExit, subprocess.CalledProcessError)):
            attach(TAG, release_id, files)
        assert assets == original


@pytest.mark.parametrize("platform, built, name", [
    ("win32", "Kakapo Preview Setup 0.4.0.exe", f"Kakapo-{TAG}-Windows-x64-Desktop-Experimental.exe"),
    ("linux", "kakapo-desktop_0.4.0_amd64.deb", f"Kakapo-{TAG}-Linux-x86_64-Desktop-Experimental.deb"),
])
def test_the_desktop_app_joins_the_draft_and_never_publishes(build, monkeypatch, platform, built, name):
    attach, _ = build
    dist = Path("source/desktop/dist")
    dist.mkdir(parents=True)
    (dist / built).write_bytes(b"app")
    (dist / f"{built}.blockmap").write_bytes(b"map")
    files = attach.__globals__["desktop"](TAG, platform)
    assert [f.name for f in files] == [name] and files[0].read_bytes() == b"app"
    calls = []
    monkeypatch.setitem(attach.__globals__, "refresh", lambda *args, **kwargs: calls.append((args, kwargs)))
    attach(TAG, "", files)
    assert calls == [((TAG, "77", files), {"draft": True})]


def test_every_app_has_the_release_version():
    root = SCRIPT.parents[2]
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    for name in ("package.json", "package-lock.json"):
        assert json.loads((root / "desktop" / name).read_text(encoding="utf-8"))["version"] == version
    assert f'__version__ = "{version}"' in (root / "src/kakapo/__init__.py").read_text(encoding="utf-8")
