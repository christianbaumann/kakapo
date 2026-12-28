"""Read public skill and plugin listings and files on demand. Only the existing upload path can stage or install them."""
from __future__ import annotations

import hashlib
import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .plugin_upload import MAX_BYTES, UploadRefused

INDEX = "https://raw.githubusercontent.com/xiaozealer/kakapo-registry/main/index.json"
JSON_LIMIT = 2_000_000
REDIRECTS = 5
REPO = re.compile(r"/([A-Za-z0-9-]+)/([A-Za-z0-9_-][A-Za-z0-9._-]*)/?")
BAD_URL = "Use a public HTTPS link to a GitHub repository or plugin ZIP."
BAD_INDEX = "Invalid community catalog. Try again later."


def _parse(url):
    if not isinstance(url, str) or len(url) > 8192 or not url.isascii() or "\\" in url or re.search(r"[\x00-\x20\x7f]", url):
        raise UploadRefused(BAD_URL)
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (parsed.scheme != "https" or not host or parsed.port not in (None, 443) or parsed.username is not None
                or "%" in host or host.rstrip(".").lower() == "localhost" or host.rstrip(".").lower().endswith(".localhost")):
            raise UploadRefused(BAD_URL)
    except ValueError:
        raise UploadRefused(BAD_URL) from None
    return parsed


def _public(address):
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _timeout(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(10., left)


def _connect(host, deadline):
    # Use the checked numeric address for the connection. Keep the original host for TLS/SNI and Host.
    # No proxy, second DNS lookup, cookies or credentials inherited from the environment.
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not addresses or not all(_public(addr[0]) for *_, addr in addresses):
        raise UploadRefused(BAD_URL)
    context = ssl.create_default_context()
    for family, kind, proto, _, addr in addresses:
        conn = http.client.HTTPSConnection(host, context=context, timeout=_timeout(deadline))
        conn.auto_open = False
        try:
            with socket.socket(family, kind, proto) as sock:
                sock.settimeout(_timeout(deadline))
                sock.connect(addr)
                conn.sock = context.wrap_socket(sock, server_hostname=host)
            return conn
        except ssl.SSLError:
            raise
        except OSError:
            continue
    raise OSError


def _read(response, conn, limit, deadline):
    if response.length is not None and response.length > limit:
        raise UploadRefused("The download exceeds the size limit.", 413)
    buffer = io.BytesIO()
    while True:
        remaining = _timeout(deadline)
        if conn.sock:
            conn.sock.settimeout(remaining)
        chunk = response.read1(min(65536, limit + 1 - buffer.tell()))
        if not chunk:
            if response.length:
                raise OSError
            return buffer.getvalue()
        buffer.write(chunk)
        if buffer.tell() > limit:
            raise UploadRefused("The download exceeds the size limit.", 413)


def _fetch(url, limit, deadline, *, release_lookup=False):
    for _ in range(REDIRECTS + 1):
        parsed = _parse(url)
        try:
            conn = _connect(parsed.hostname, deadline)
            try:
                path = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
                conn.request("GET", path, headers={"User-Agent": "Kakapo-Studio", "Accept-Encoding": "identity"})
                with conn.getresponse() as response:
                    if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                        url = urljoin(url, response.getheader("Location"))
                        continue
                    if release_lookup and response.status in (403, 404, 429):
                        return None
                    if response.status != 200:
                        raise UploadRefused(f"The download returned HTTP {response.status}. Check the link or import a local file.", 502)
                    return _read(response, conn, limit, deadline)
            finally:
                conn.close()
        except UploadRefused:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise UploadRefused("Could not download the catalog data. Check your connection or import a local file.", 502) from None
    raise UploadRefused("The plugin link redirects too many times.")


def _json(raw):
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
    except (ValueError, RecursionError):
        pass
    raise UploadRefused("The catalog service returned invalid data.", 502)


def _github_zip(url, deadline):
    parsed = _parse(url)
    repo = REPO.fullmatch(parsed.path) if parsed.hostname == "github.com" else None
    if not repo:
        return url
    owner, name = repo[1], repo[2].removesuffix(".git")
    raw = _fetch(f"https://api.github.com/repos/{owner}/{name}/releases/latest", JSON_LIMIT, deadline, release_lookup=True)
    if raw is not None:
        assets = _json(raw).get("assets", [])
        base = f"https://github.com/{owner}/{name}/releases/download/"
        zips = [a.get("browser_download_url") for a in assets if isinstance(a, dict)
                and isinstance(a.get("name"), str) and a["name"].lower().endswith(".zip")] if isinstance(assets, list) else []
        if len(zips) == 1 and isinstance(zips[0], str) and zips[0].lower().startswith(base.lower()):
            return zips[0]
        if zips:
            raise UploadRefused("Choose the exact plugin ZIP from the GitHub release and paste its link.")
    return f"https://codeload.github.com/{owner}/{name}/zip/HEAD"


def _entries(data, *, skill):
    entries = data.get("skills", []) if skill else data.get("plugins")
    if not isinstance(entries, list):
        raise UploadRefused(BAD_INDEX, 502)
    seen, result = set(), []
    common = ("id", "name", "version", "description", "repository", "revision", "sha256", "code_licence", "download_url")
    for entry in entries:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and 0 < len(entry[k]) <= 512
                                                  and entry[k].isprintable() for k in common):
            raise UploadRefused(BAD_INDEX, 502)
        row = {k: entry[k] for k in common}
        pid, version, repo = row["id"], row["version"], row["repository"]
        if (pid in seen or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", pid)
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
                or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) or not re.fullmatch(r"[0-9a-f]{40}", row["revision"])
                or not repo.startswith("https://github.com/") or not REPO.fullmatch(repo.removeprefix("https://github.com"))):
            raise UploadRefused(BAD_INDEX, 502)
        if skill:
            slug = pid.partition(".")[2]
            if not re.fullmatch(r"[a-z][a-z0-9-]{1,40}", slug):
                raise UploadRefused(BAD_INDEX, 502)
            path = repo.removeprefix("https://github.com/")
            expected = f"https://raw.githubusercontent.com/{path}/{row['revision']}/skills/{slug}.md"
        else:
            expected = f"{repo}/releases/download/v{version}/{pid}-{version}.zip"
            if entry.get("kind") not in ("workflow", "worker") or entry.get("protocol", 1) != 1:
                raise UploadRefused(BAD_INDEX, 502)
            row["kind"] = entry["kind"]
            for k in ("operations", "backends"):
                values = entry.get(k)
                if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values):
                    raise UploadRefused(BAD_INDEX, 502)
                row[k] = values
        if row["download_url"] != expected:
            raise UploadRefused(BAD_INDEX, 502)
        result.append(row)
        seen.add(pid)
    return result


def catalog(deadline=None):
    data = _json(_fetch(INDEX, JSON_LIMIT, deadline or time.monotonic() + 20))
    if data.get("schema") != 1:
        raise UploadRefused(BAD_INDEX, 502)
    return {"plugins": _entries(data, skill=False), "skills": _entries(data, skill=True)}


def _selected(group, key, checksum, deadline):
    for row in catalog(deadline)[group]:
        if row["id"] == key and row["sha256"] == checksum:
            return row
    raise UploadRefused("The listing changed. Refresh the catalog and review it again.", 409)


def preview_skill(key, checksum):
    """A read-only preview. Import and enabling remain two separate local decisions."""
    from .conversation import skills

    deadline = time.monotonic() + 30
    row = _selected("skills", key, checksum, deadline)
    data = _fetch(row["download_url"], skills.MAX_FILE, deadline)
    if hashlib.sha256(data).hexdigest() != checksum:
        raise UploadRefused("The skill does not match the catalog checksum.", 409)
    try:
        parsed = skills.parse(data.decode("utf-8"), source="user")
    except ValueError:
        raise UploadRefused("The listed skill is not a valid Markdown skill.", 422) from None
    if (parsed.name != key.partition(".")[2] or parsed.title != row["name"]
            or parsed.description != row["description"]):
        raise UploadRefused("The skill does not match its listing.", 409)
    return {"markdown": parsed.markdown, "warnings": parsed.warnings, "listing": row}


@dataclass
class Download:
    data: bytes
    source_url: str
    sha256: str
    listing: dict | None


def download(url, pid, checksum):
    deadline = time.monotonic() + 60
    listing = None
    if url and pid is None and checksum is None:
        source = _github_zip(url, deadline)
    elif url is None and pid and checksum:
        listing = _selected("plugins", pid, checksum, deadline)
        if listing["kind"] != "worker":
            raise UploadRefused("This Studio build cannot install workflow plugins.", 422)
        source = listing["download_url"]
    else:
        raise UploadRefused("Provide a plugin link or choose a marketplace listing.")
    data = _fetch(source, MAX_BYTES, deadline)
    actual = hashlib.sha256(data).hexdigest()
    if listing and actual != checksum:
        raise UploadRefused("The plugin ZIP does not match the registry checksum. Nothing was added.", 409)
    return Download(data, _parse(source)._replace(query="", fragment="").geturl(), actual, listing)
