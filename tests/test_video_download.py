"""The video export as a file the browser saves itself, and an export that stops when nobody waits for it."""
import json
import re
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
import uvicorn
from fastapi import FastAPI, HTTPException

from kakapo import cancellation, project
from kakapo.project.model import ProjectError
from kakapo.studio import conversation, video_api
from tests.test_assistant_book_crowd import sfx as sfx
from tests.test_assistant_books import studio as studio
from tests.test_conversation import desk as desk

FILM = bytes(range(256)) * 4096


@pytest.fixture
def film(desk, monkeypatch):
    """A project with a video, whose export writes FILM. .folders: where each export was written."""
    desk.p.reference = dict(artifact=desk.p.clip("c1").take, kind="video", duration_s=5.)
    desk.p.name = "Été: neige/1"
    desk.store.save(desk.p)
    folders = []

    def export(store, p, path, *, mark):
        folders.append(path.parent)
        path.write_bytes(FILM)

    monkeypatch.setattr(project, "video", SimpleNamespace(export_video=export), raising=False)
    return SimpleNamespace(desk=desk, client=desk.client, folders=folders, base=f"/api/projects/{desk.p.id}/video/export")


def gone(folder, wait=5):
    end = time.monotonic() + wait
    while folder.exists() and time.monotonic() < end:
        time.sleep(.02)
    return not folder.exists()


def test_an_api_client_still_gets_the_film_itself(film):
    r = film.client.post(film.base)
    assert r.content == FILM and r.headers["content-type"] == "video/mp4"
    assert r.headers["content-disposition"] == 'attachment; filename="mix.mp4"'
    assert gone(film.folders[0])


def test_the_page_gets_a_link_the_browser_can_save_and_resume(film):
    made = film.client.post(film.base + "/download", json={}).json()
    assert set(made) == {"url", "name"} and made["name"] == "Été_ neige_1.mp4"
    r = film.client.get(made["url"])
    assert r.content == FILM and int(r.headers["content-length"]) == len(FILM)
    assert r.headers["content-disposition"] == "attachment; filename*=utf-8''" + quote(made["name"])
    part = film.client.get(made["url"], headers={"Range": "bytes=1000-", "If-Range": r.headers["etag"]})
    assert part.status_code == 206 and part.content == FILM[1000:]


def test_a_link_belongs_to_its_project_and_expires(film, monkeypatch):
    monkeypatch.setattr(video_api, "DOWNLOAD_S", .4)
    url = film.client.post(film.base + "/download").json()["url"]
    assert film.client.get(url.replace(film.desk.p.id, "p-other")).status_code == 404
    assert film.client.get(url + "x").status_code == 404
    assert film.client.get(url).content == FILM
    assert gone(film.folders[0]) and film.client.get(url).status_code == 404


def test_the_next_export_replaces_a_waiting_one(film):
    first = film.client.post(film.base + "/download").json()["url"]
    second = film.client.post(film.base + "/download").json()["url"]
    assert gone(film.folders[0], 0) and film.client.get(first).status_code == 404
    assert film.client.get(second).content == FILM


def test_a_film_is_kept_while_it_is_being_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(video_api, "DOWNLOAD_S", .05)
    dropped = []
    folder = lambda n: SimpleNamespace(cleanup=lambda: dropped.append(n))  # noqa: E731
    downloads = video_api._Downloads()
    key = downloads.add("p", folder(1), tmp_path / "a", "a.mp4")
    downloads.open("p", key)
    downloads.open("p", key)  # a browser may ask twice
    downloads.close(key)
    downloads.add("p", folder(2), tmp_path / "b", "b.mp4")
    time.sleep(.2)
    assert dropped == [2]
    downloads.close(key)
    time.sleep(.2)
    assert dropped == [2, 1] and not downloads.films
    with pytest.raises(HTTPException):
        downloads.open("p", key)


@pytest.mark.parametrize("route", ["", "/download"])
def test_a_refused_or_failed_export_leaves_nothing(film, route, monkeypatch):
    def broken(store, p, path, *, mark):
        film.folders.append(path.parent)
        path.write_bytes(b"half")
        raise ProjectError("The video of this project is missing.")

    monkeypatch.setattr(project, "video", SimpleNamespace(export_video=broken), raising=False)
    r = film.client.post(film.base + route)
    assert r.status_code == 400 and "missing" in r.json()["detail"] and gone(film.folders[0], 0)
    monkeypatch.setattr(video_api.policy, "check_project", lambda *a, **kw: dict(ok=False))
    r = film.client.post(film.base + route)
    assert r.status_code == 409 and "licence" in r.json()["detail"] and len(film.folders) == 1


@contextmanager
def served(desk, studio):
    """The same routes on a real socket behind an http middleware, as the studio has."""
    app = FastAPI()

    @app.middleware("http")
    async def passing(request, call_next):
        return await call_next(request)

    service = conversation.mount(app, studio.workflow, studio.url_of, models=(None, None), voices=(None, None), books=(None, None))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        end = time.monotonic() + 10
        while not server.started:
            if not thread.is_alive():
                pytest.fail("The test server stopped while starting. This test must be able to listen on 127.0.0.1.")
            if time.monotonic() > end:
                pytest.fail("The test server did not start within 10 seconds.")
            time.sleep(.01)
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(10)
        service.turns.close()


def ask(port, method, path):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    body = "{}" if method == "POST" else ""
    s.sendall(f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
    return s


@pytest.mark.parametrize("route", ["", "/download"])
def test_an_export_stops_when_the_client_leaves(film, studio, route, monkeypatch):
    started, outcome = threading.Event(), []

    def slow(store, p, path, *, mark):
        film.folders.append(path.parent)
        path.write_bytes(b"half")
        started.set()
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if cancellation.stopped():
                outcome.append("stopped")
                raise cancellation.Stopped()
            time.sleep(.01)
        outcome.append("ran on")

    monkeypatch.setattr(project, "video", SimpleNamespace(export_video=slow), raising=False)
    with served(film.desk, studio) as port:
        s = ask(port, "POST", film.base + route)
        assert started.wait(5)
        time.sleep(.2)
        assert not outcome  # a client that waits is served
        s.close()
        assert gone(film.folders[0]) and outcome == ["stopped"]


def test_a_download_dropped_halfway_can_be_resumed_then_expires(film, studio, monkeypatch):
    monkeypatch.setattr(video_api, "DOWNLOAD_S", 1.5)
    big = FILM * 40  # more than the sockets hold

    def export(store, p, path, *, mark):
        film.folders.append(path.parent)
        path.write_bytes(big)

    monkeypatch.setattr(project, "video", SimpleNamespace(export_video=export), raising=False)
    with served(film.desk, studio) as port:
        s = ask(port, "POST", film.base + "/download")
        reply = b""
        while not (found := re.search(rb"\{.*\}", reply)):
            chunk = s.recv(65536)
            assert chunk, reply
            reply += chunk
        url = json.loads(found[0])["url"]
        s.close()
        s = ask(port, "GET", url)
        assert s.recv(1000).startswith(b"HTTP/1.1 200")
        time.sleep(2)
        assert film.folders[0].exists()  # still being read, though DOWNLOAD_S has passed
        s.close()
        s = ask(port, "GET", url)
        assert s.recv(1000).startswith(b"HTTP/1.1 200")
        s.close()
        assert gone(film.folders[0])


def test_the_page_never_reads_the_film_into_memory():
    source = (Path(video_api.__file__).parent / "editor" / "project-files.js").read_text(encoding="utf-8")
    export = source[source.index("async function pjExport("):source.index("function pjRelang(")]
    assert "/video/export/download" in export and "blob" not in export.lower()
