"""Shared project downloads must go through the same importer as local files."""
import io
import socket
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kakapo.studio import archive_api, public_download

URL = 'https://files.example.org/last-train.vsproj?sig=private'
ROUTE = '/api/projects/open-shared'


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.include_router(archive_api.make_router(tmp_path))
    with TestClient(app, client=("127.0.0.1", 8000)) as c:
        yield c


@pytest.mark.parametrize("address", ["http://files.org/x.vsproj", "https://a@host.org/test.vsproj", "file:///test.vsproj",
                                      "https://files.org/test.zip", "https://files.org/test.vsproj#x",
                                      "https://files.org/test.vsproj\n", "https://files.org:80/test.vsproj", None])
def test_invalid(client, monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_: pytest.fail("unexpected DNS"))
    assert client.post(ROUTE, json={"url": address}).status_code == 400


def test_forwarded(client):
    assert client.post(ROUTE, json={"url": URL}, headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403


def test_download_is_a_new_copy(client, monkeypatch, tmp_path):
    archive = (Path(__file__).parents[1] / 'docs/media/last-train.vsproj').read_bytes()
    def download(url, limit, deadline, *, destination):
        assert url == URL and len(archive) < limit and deadline > time.monotonic()
        destination.write(archive)
    monkeypatch.setattr(archive_api, 'fetch', download)
    a, b = [client.post(ROUTE, json={"url": URL}) for _ in range(2)]
    assert a.status_code == b.status_code == 200, a.text[:150]
    assert a.json()['id'] != b.json()['id'] and not a.json().get('remote')
    assert 'private' not in a.text and not list((tmp_path/'studio/tmp').iterdir())


def test_download_is_streamed_and_cleaned(client, monkeypatch, tmp_path):
    conn = MagicMock()
    response = conn.getresponse.return_value.__enter__.return_value
    response.status, response.length = 200, None
    response.read1 = io.BytesIO(b'123456789').read1
    monkeypatch.setattr(public_download, '_connect', lambda *args: conn)
    monkeypatch.setattr(archive_api, 'LINK_LIMIT', 8)
    result = client.post(ROUTE, json={"url": URL})
    assert result.status_code == 413 and 'private' not in result.text
    assert not list((tmp_path/'studio/tmp').iterdir())


def test_private_redirect(client, monkeypatch):
    conn = MagicMock()
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = 302
    response.getheader.return_value = 'https://127.0.0.1/private'
    connect = public_download._connect
    monkeypatch.setattr(public_download, '_connect', lambda h, d: conn if h == 'files.example.org' else connect(h, d))
    result = client.post(ROUTE, json={"url": URL})
    assert result.status_code == 400 and 'private' not in result.text
