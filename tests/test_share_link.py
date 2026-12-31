"""kakapo:// links: one grammar in Python, TypeScript and Swift, and what each launcher does with a link."""
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from kakapo import desktop, share_link

ROOT = Path(__file__).resolve().parent.parent
LINKS = json.loads((ROOT / "tests/share_links.json").read_text(encoding="utf-8"))
LINK, FRAGMENT = LINKS["accept"][0]["link"], LINKS["accept"][0]["fragment"]


def test_a_link_names_one_https_project_file():
    for case in LINKS["accept"]:
        assert share_link.project_address(case["link"]) == case["address"], case
        assert share_link.fragment(case["address"]) == case["fragment"]
        assert share_link.project_address(share_link.make_link(case["address"])) == case["address"]
    for link in [*LINKS["reject"], None, 7, b"kakapo:", [LINK]]:
        assert share_link.project_address(link) is None, link
    for address in ("http://e.org/x.vsproj", "https://a@e.org/x.vsproj", "https://e.org/x.vsproj#a", "https://e.org/x.vsproj\n", None):
        with pytest.raises(ValueError):
            share_link.make_link(address)


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs swiftc on a Mac")
def test_the_mac_app_reads_the_same_links(tmp_path):
    (tmp_path / "main.swift").write_text('''import Foundation
let links = try! JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile()) as! [String]
let out = links.map { link -> [String?] in let a = ShareLink.address(link); return [a, a.map(ShareLink.fragment)] }
print(String(decoding: try! JSONEncoder().encode(out), as: UTF8.self))
''')
    program = tmp_path / "links"
    subprocess.run(["xcrun", "--sdk", "macosx", "swiftc", "-swift-version", "5", "-target", f"{platform.machine()}-apple-macos12.0",
                    "-o", str(program), str(ROOT / "scripts/mac/ShareLink.swift"), str(tmp_path / "main.swift")], check=True, timeout=180)
    links = [case["link"] for case in LINKS["accept"]] + LINKS["reject"]
    result = subprocess.run([str(program)], input=json.dumps(links), capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(result.stdout) == [[c["address"], c["fragment"]] for c in LINKS["accept"]] + [[None, None]] * len(LINKS["reject"])


def test_mac_bundle_declares_the_scheme_and_builds_the_reader():
    script = (ROOT / "scripts/make_app.sh").read_text()
    assert "<key>CFBundleURLSchemes</key><array><string>kakapo</string></array>" in script
    assert "mac/ShareLink.swift" in script


def test_windows_passes_the_link_after_the_options(tmp_path):
    exe = tmp_path / "Kakapo Preview.exe"
    exe.touch()
    with (patch.dict(os.environ, {"KAKAPO_DESKTOP_EXE": str(exe)}), patch.object(sys, "platform", "win32"),
          patch.object(subprocess, "Popen") as start):
        assert desktop.main([LINK]) == 0
        start.assert_called_once_with([str(exe), "--", LINK], cwd=tmp_path)
        assert desktop.main(["kakapo://open?url=file%3A%2F%2F%2Fx.vsproj"]) == 1
        assert start.call_count == 1


@pytest.fixture
def linux(monkeypatch, tmp_path):
    (tmp_path / "work").mkdir()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":9")
    monkeypatch.setattr(desktop, "find_home", lambda: tmp_path)
    monkeypatch.setattr(desktop, "find_browser", lambda: "/usr/bin/chromium")
    monkeypatch.setattr(desktop, "have_webview", lambda: False)
    return tmp_path


def test_a_running_studio_gets_a_window_on_the_link(linux, monkeypatch):
    started = []
    monkeypatch.setattr(desktop.Studio, "info", lambda self: {"started": 1})
    monkeypatch.setattr(desktop.Studio, "stop", lambda self: pytest.fail("a studio started elsewhere is left running"))
    monkeypatch.setattr(subprocess, "Popen", lambda command, **options: started.append(command))
    assert desktop.main(["--port", "8770", LINK]) == 0
    assert started[0][1] == "--app=http://127.0.0.1:8770/" + FRAGMENT


def test_a_cold_start_offers_the_link_once(linux, monkeypatch):
    seen = []
    monkeypatch.setattr(desktop.Studio, "info", lambda self: None)
    monkeypatch.setattr(desktop, "close_on_signals", lambda closers: None)
    monkeypatch.setattr(desktop.signal, "set_wakeup_fd", lambda fd: None)

    def window(status, *_):
        seen.append(status.json()["url"])
    monkeypatch.setattr(desktop, "browser_window", window)
    assert desktop.main(["--port", "8770", LINK]) == 0
    assert desktop.main(["--port", "8770"]) == 0
    assert desktop.main(["--port", "8770", "kakapo://run?url=x"]) == 1
    assert seen == ["http://127.0.0.1:8770/" + FRAGMENT, "http://127.0.0.1:8770/"]


def test_a_stopped_studio_does_not_offer_it_again(tmp_path):
    status = desktop.Status(desktop.Studio(ROOT, 8770))
    status.fragment = FRAGMENT
    stop = desktop.threading.Event()
    answers = iter([{"started": 1}, None, None])
    with (patch.object(status.studio, "start", return_value=(True, "")), patch.object(status.studio, "info", side_effect=lambda: next(answers))):
        desktop.run_studio(status, on_lost=stop.set, interval=.01, stop=stop)
    assert status.json()["state"] == "stopped" and status.json()["url"] == "http://127.0.0.1:8770/"
