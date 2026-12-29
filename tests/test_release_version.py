"""The release tag decides the version of every installer. The packaging scripts run on a small repository here, with
stand-ins for the compilers, so a tag that the repository's own version knows nothing about is built as a release is."""
import importlib.util
import io
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
OLD = "0.5.5"  # the version in the small repository
TAGS = [("v0.6.0", "0.6.0"), ("v0.6.0-preview.2", "0.6.0"), ("v1.10.0-preview.11", "1.10.0"), (None, OLD)]


def load(path, **modules):
    spec = importlib.util.spec_from_file_location(Path(path).stem, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


rv = load("scripts/release_version.py")
guard = load(".github/scripts/release_guard.py")


@pytest.mark.parametrize("tag, number", [t for t in TAGS if t[0]] + [("v0.6.0-preview", "0.6.0"), ("v0.0.0", "0.0.0")])
def test_a_preview_has_the_version_of_its_release(tag, number):
    assert rv.version(tag) == number
    # All supported release channels must also pass the workflow guard.
    with pytest.raises(KeyError):
        guard.check("a" * 40, tag, {}.__getitem__)


@pytest.mark.parametrize("tag", ["", "0.6.0", "v0.6", "v0.6.0.1", "v01.6.0", "v0.06.0", "v0.6.0-", "v0.6.0-a..b", "v0.6.0-a.",
                                 "v0.6.0\n", "v0.6.0 ", "v0.6.0/x", 'v0.6.0"', "V0.6.0", "v٠.6.0", "v0.6.0-" + "a" * 60])
def test_other_tags_are_refused_by_the_guard_and_the_build(tag):
    with pytest.raises(ValueError):
        rv.version(tag)
    with pytest.raises(SystemExit, match="Invalid version tag"):
        guard.check("a" * 40, tag, lambda _: pytest.fail("asked GitHub"))


def source(folder, version=OLD):
    for name, text in {
        "pyproject.toml": f'[project]\nname = "kakapo"\nversion = "{version}"\nrequires = ["other==1"]\n',
        "src/kakapo/__init__.py": f'"""夜航"""\n__version__ = "{version}"\nother = "{version}"\n',
    }.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode())
    return folder


def versions(folder):
    return (tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"],
            re.search(r'^__version__ = "(.*)"$', (folder / "src/kakapo/__init__.py").read_text(encoding="utf-8"), re.M)[1])


def test_only_the_version_changes(tmp_path):
    rv.stamp(source(tmp_path / "copy"), "0.6.0")
    want = source(tmp_path / "want", "0.6.0")
    path = want / "src/kakapo/__init__.py"
    path.write_bytes(path.read_bytes().replace(b'other = "0.6.0"', b'other = "0.5.5"'))
    for name in rv.FILES:
        assert (tmp_path / "copy" / name).read_bytes() == (want / name).read_bytes()


def test_the_real_files_can_be_stamped(tmp_path):
    for name in rv.FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    rv.stamp(tmp_path, "12.34.56")
    assert versions(tmp_path) == ("12.34.56", "12.34.56")


@pytest.mark.parametrize("problem", ["checkout", "no version", "two versions", "not a version"])
def test_nothing_is_written_when_a_copy_cannot_be_stamped(tmp_path, problem):
    copy, number = source(tmp_path), "0.6.0"
    init = copy / "src/kakapo/__init__.py"
    if problem == "checkout":
        (copy / ".git").write_text("gitdir: elsewhere")  # as in a worktree
    elif problem == "no version":
        init.write_text("")
    elif problem == "two versions":
        init.write_text('__version__ = "1"\n__version__ = "2"\n')
    else:
        number = '0.6.0"\nevil = "1'
    before = {name: (copy / name).read_bytes() for name in rv.FILES}
    with pytest.raises(ValueError):
        rv.stamp(copy, number)
    assert before == {name: (copy / name).read_bytes() for name in rv.FILES}


# ---- the packaging scripts ----

STANDINS = {
    "go": """#!/bin/bash
echo "$@" >> "$LOG"
case "$1 $2" in
  "env GOVERSION") echo "$GOTOOLCHAIN" ;;
  "env GOROOT") echo "$STANDINS" ;;
  build*) while [ "$1" != -o ]; do shift; done; cp studio.tar.gz "$2" ;;  # the "installer" is its payload
esac
""",
    "uname": '#!/bin/bash\nif [ "$1" = -sm ]; then echo "Darwin arm64"; else exec /usr/bin/uname "$@"; fi\n',
    # A wheel is named after the version in the source it is built from.
    "uv": f"""#!{sys.executable}
import pathlib, sys, tomllib
source, out = pathlib.Path(sys.argv[-1]), pathlib.Path(sys.argv[sys.argv.index("--out-dir") + 1])
number = tomllib.loads((source / "pyproject.toml").read_text())["project"]["version"]
out.mkdir()
(out / f"kakapo-{{number}}-py3-none-any.whl").write_bytes((source / "src/kakapo/__init__.py").read_bytes())
""",
    "plutil": f"""#!{sys.executable}
import pathlib, plistlib, sys
path = pathlib.Path(sys.argv[-1])
info = plistlib.loads(path.read_bytes())
if sys.argv[1] == "-extract":
    print(info[sys.argv[2]])
elif sys.argv[1] == "-remove":
    del info[sys.argv[2]]
else:
    info[sys.argv[2]] = sys.argv[4]
path.write_bytes(plistlib.dumps(info))
""",
    "codesign": "#!/bin/bash\n",
    # The disk image is a tar of its folder.
    "hdiutil": """#!/bin/bash
[ "$1" = create ] || exit 0
for out; do :; done
while [ "$1" != -srcfolder ]; do shift; done
tar -cf "$out" -C "$2" .
""",
}
# scripts/make_app.sh needs a Mac. tests/test_mac_app.py checks that the app has the version of the folder it is given.
MAKE_APP = f"""#!/bin/bash
set -eu
mkdir -p "$2/Contents/MacOS"
printf '#!/bin/bash\\n' > "$2/Contents/MacOS/Kakapo"
chmod +x "$2/Contents/MacOS/Kakapo"
echo "update tag $KAKAPO_UPDATE_TAG" >> "$LOG"
"{sys.executable}" - "$1" "$2/Contents/Info.plist" <<'EOF'
import pathlib, plistlib, sys, tomllib
number = tomllib.loads(pathlib.Path(sys.argv[1], "pyproject.toml").read_text())["project"]["version"]
pathlib.Path(sys.argv[2]).write_bytes(plistlib.dumps(dict(KakapoHome="", CFBundleShortVersionString=number)))
EOF
"""


@pytest.fixture
def repo(tmp_path):
    if os.name == "nt" or not shutil.which("shasum"):
        pytest.skip("the installers are built with bash and shasum")
    root = source(tmp_path / "repo")
    for name in ("make_dmg.sh", "make_installers.sh", "installer_docs.sh", "release_version.py", "install.sh", "launch.sh",
                 "make_desktop.sh", "setup/setup.go", "setup/setup.sh", "mac/setup_runtime.sh"):
        (root / "scripts" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "scripts" / name, root / "scripts" / name)
    (root / "scripts/make_app.sh").write_text(MAKE_APP)
    for name in (".python-version", "MANIFEST.in", "LICENSE", "NOTICE", "README.md", "sdk/LICENSE", "scripts/windows/x.py",
                 "src/kakapo/cli.py", "src/kakapo/studio/web/index.html", "requirements/macos-app-py313.txt",
                 "requirements/macos-editor-py313.txt", "docs/LICENSING-SCOPE.md", "docs/ASSISTANT_MODELS.md", "docs/USAGE.md",
                 "docs/MODELS.md", "docs/media/last-train.vsproj", "docs/media/last-train-zh.vsproj"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "LICENSE").write_text("Go")
    for name, text in STANDINS.items():
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("KAKAPO_", "GIT_", "GITHUB_"))}
    env.update(PATH=f"{bin_}{os.pathsep}{env['PATH']}", LOG=str(tmp_path / "log"), STANDINS=str(bin_), KAKAPO_DIST=str(tmp_path / "dist"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1",
               COPYFILE_DISABLE="1")  # or tar on a Mac adds a ._ file beside each file

    def run(*args, **kw):
        return subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, **kw)

    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x"]):
        done = run("git", *args)
        assert done.returncode == 0, done.stderr
    return SimpleNamespace(root=root, run=run, dist=tmp_path / "dist", log=tmp_path / "log", sha=run("git", "rev-parse", "HEAD").stdout.strip())


def unpack(data, folder):
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        names = [m.name for m in tar.getmembers() if m.isfile()]
        assert len(names) == len(set(names))  # no file of the tag beside the one of the commit
        tar.extractall(folder, filter="data")
    return {n.removeprefix("./") for n in names}


def check_provenance(repo, text, tag):
    for link in (f"Revision {repo.sha}\n", f"/tree/{repo.sha}\n", f"/archive/{repo.sha}.tar.gz\n", f"Built as {tag}: "):
        assert link in text


@pytest.mark.parametrize("tag, number", TAGS)
def test_linux_installer_carries_the_version_of_the_tag(repo, tmp_path, tag, number):
    done = repo.run("bash", "scripts/make_installers.sh", *filter(None, [tag]))
    assert done.returncode == 0, done.stdout + done.stderr
    tag = tag or f"v{OLD}-preview"
    setup = repo.dist / f"Kakapo-{tag}-Linux-x86_64-Setup"
    assert {file.name for file in repo.dist.iterdir()} == {setup.name, f"Kakapo-{tag}-Setup.sha256"}
    app = tmp_path / "app"
    names = unpack(setup.read_bytes(), app)
    assert not any(name.startswith("scripts/windows/") for name in names)
    assert versions(app) == (number, number)
    check_provenance(repo, (app / "SOURCE.txt").read_text(), tag)
    # Everything else is the commit's own file.
    for name in names - set(rv.FILES) - {"SOURCE.txt", "README.md", "README_zh-CN.md"}:
        assert (app / name).read_bytes() == (repo.root / name).read_bytes(), name
    assert {"src/kakapo/cli.py", "scripts/install.sh", ".python-version", "docs/USAGE.md"} <= names
    assert repo.log.read_text().count(f"-X main.version={tag} ") == 2  # Linux installer and host verification
    assert repo.run("git", "status", "--porcelain").stdout == ""


@pytest.mark.parametrize("tag, number", TAGS)
def test_the_mac_image_carries_the_version_of_the_tag(repo, tmp_path, tag, number):
    done = repo.run("bash", "scripts/make_dmg.sh", *filter(None, [tag]))
    assert done.returncode == 0, done.stdout + done.stderr
    tag = tag or f"v{OLD}-preview"
    image = tmp_path / "image"
    with tarfile.open(repo.dist / f"Kakapo-{tag}-macOS-arm64.dmg") as tar:
        tar.extractall(image, filter="fully_trusted")  # it links to /Applications
    contents = image / "Kakapo.app/Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    assert info["CFBundleShortVersionString"] == number and "KakapoHome" not in info
    wheel, = (contents / "Resources/Studio").glob("*.whl")
    assert wheel.name == f"kakapo-{number}-py3-none-any.whl" and f'__version__ = "{number}"' in wheel.read_text(encoding="utf-8")
    check_provenance(repo, (contents / "Resources/Studio/SOURCE.txt").read_text(), tag)
    assert repo.log.read_text() == f"update tag {tag}\n"
    assert repo.run("git", "status", "--porcelain").stdout == ""


@pytest.mark.parametrize("script", ["make_dmg.sh", "make_installers.sh"])
def test_a_changed_checkout_or_a_wrong_tag_builds_nothing(repo, script):
    done = repo.run("bash", f"scripts/{script}", "v0.6")
    assert done.returncode and "Expected a version tag" in done.stderr
    source(repo.root, "0.6.0")  # the version belongs in the copy, never in the checkout
    done = repo.run("bash", f"scripts/{script}", "v0.6.0")
    assert done.returncode and "Commit packaging inputs" in done.stderr
    assert not repo.dist.exists() or not list(repo.dist.iterdir())


@pytest.mark.parametrize("number", ["0.6.0", None])
def test_the_desktop_editor_is_built_from_a_stamped_copy(tmp_path, monkeypatch, number):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/windows"))
    bundle = load("scripts/windows/bundle_editor.py", native_editor=load("scripts/windows/native_editor.py"))
    built = []

    def run(args, cwd, **kw):
        if args[1:3] == ("python", "install"):
            (cwd / "python" / f"cpython-{bundle.PYTHON}-test").mkdir(parents=True)
        elif args[1] == "build":
            built.append(versions(args[-1]))
            raise InterruptedError  # the rest needs a real Python
        return SimpleNamespace(stdout=str(next((cwd / "python").iterdir()) / "site"))

    monkeypatch.setattr(bundle, "build_target", lambda: ("linux", "python"))
    monkeypatch.setattr(bundle, "copy_source", lambda _, root: source(root / "source"))
    monkeypatch.setattr(bundle.subprocess, "check_output", lambda *a, **kw: f"uv {bundle.UV_VERSION}")
    monkeypatch.setattr(bundle.subprocess, "run", run)
    monkeypatch.setenv("UV", "uv")
    with pytest.raises(InterruptedError):
        bundle.bundle(tmp_path / "runtime", *filter(None, [number]))
    assert built == [(number or OLD,) * 2]
