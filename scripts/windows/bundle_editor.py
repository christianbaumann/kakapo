"""Build a relocatable editor for the Electron package. Run on the target OS only."""
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

from native_editor import PROBE, PYTHON, SOURCE, copy_source, set_apart

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_version import stamp  # noqa: E402

UV_VERSION = "0.13.10"
TARGETS = {("win32", "win-amd64"): "windows", ("linux", "x86_64"): "linux", ("darwin", "arm64"): "linux"}  # Mac test harness uses the same pins


def build_target():
    # Windows reports the physical ARM64 machine even for an emulated x64 Python.
    arch = sysconfig.get_platform() if sys.platform == "win32" else platform.machine().lower()
    target = TARGETS.get((sys.platform, arch))
    if not target:
        raise RuntimeError(f"Unsupported editor build platform: {sys.platform} {arch}. Use x64 Python on Windows and Linux.")
    runtime = f"cpython-{PYTHON}-windows-x86_64-none" if target == "windows" else PYTHON
    return target, runtime


def bundle(destination: Path, version: str | None = None):
    """version: what Electron calls the app, which refuses an editor of any other version. Default: the source's own."""
    target, runtime = build_target()
    lock = SOURCE / "requirements" / f"{target}-editor-py313.txt"
    uv = os.environ.get("UV") or shutil.which("uv")
    if not uv or subprocess.check_output([uv, "--version"], text=True).split()[1] != UV_VERSION:
        raise RuntimeError(f"Build with uv {UV_VERSION} for the pinned standalone Python distribution.")
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    env.update(UV_NO_CONFIG="1", UV_NO_PROGRESS="1", UV_LINK_MODE="copy", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    with tempfile.TemporaryDirectory(prefix="kakapo-build-") as tmp:
        root = Path(tmp).resolve()
        env["UV_PYTHON_INSTALL_DIR"] = str(root / "python")

        def run(*args, **kw):
            return subprocess.run(args, cwd=root, env=env, check=True, **kw)

        run(uv, "python", "install", "--no-bin", "--no-registry", runtime)
        standalone, = (root / "python").glob(f"cpython-{PYTHON}-*")
        python = standalone / ("python.exe" if os.name == "nt" else "bin/python3.13")
        query = "import sysconfig; print(sysconfig.get_path('purelib'))"
        site = Path(run(python, "-I", "-X", "utf8", "-c", query, capture_output=True, encoding="utf8").stdout.strip()).resolve()
        site.relative_to(standalone)
        source = copy_source(SOURCE, root)
        if version:
            stamp(source, version)
        run(uv, "build", "--wheel", "--python", python, "--out-dir", root, source)
        wheel, = root.glob("kakapo-*.whl")
        install = [uv, "pip", "install", "--python", python, "--target", site, "--no-deps"]
        run(*install, "--require-hashes", "--only-binary", ":all:", "-r", lock)
        run(*install, wheel)
        run(uv, "pip", "check", "--python", python)
        set_apart(site, standalone / "app")
        shutil.copy2(os.path.realpath(uv), python.with_name("uv.exe" if os.name == "nt" else "uv"))  # sets up models: a new PC has none
        # Console launchers and local wheel metadata contain absolute build paths.
        for name in ("bin", "Scripts"):
            if (site / name).is_dir():
                shutil.rmtree(site / name)
        for file in site.glob("kakapo-*.dist-info/direct_url.json"):
            file.unlink()
        shutil.copytree(standalone, destination, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        executable = destination / python.relative_to(standalone)
    # Verify relocation after the whole build directory has disappeared.
    probe = ("import cryptography, kakapo.studio.desktop_host; from kakapo import __version__, config; print(__version__); "
             "print(*sorted(p.name for p in config.PACKAGE_PARENT.iterdir())); " + PROBE)
    out = subprocess.check_output([executable, "-I", "-B", "-X", "utf8", "-c", probe], cwd=destination, env=env, encoding="utf8")
    if not Path(out.strip().splitlines()[-1]).resolve().is_relative_to(destination.resolve()):
        raise RuntimeError("Packaged editor imported from outside the application.")
    subprocess.run([executable.with_name("uv.exe" if os.name == "nt" else "uv"), "--version"], env=env, check=True)
    stamped, packages = out.splitlines()[:2]
    if version and stamped != version:
        raise RuntimeError(f"Packaged editor is version {stamped}, expected {version}.")
    if packages.split() != ["kakapo", "kakapo_plugin", "vs_conformance"]:
        raise RuntimeError("Model workers would import the editor's packages in place of their own.")


if __name__ == "__main__":
    bundle(Path(sys.argv[1]).absolute(), *sys.argv[2:3])
