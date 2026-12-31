"""Bounded public HTTPS downloads for the marketplace and shared project files."""
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit

from kakapo import cancellation

from .plugin_upload import UploadRefused

REDIRECTS = 5
BAD_URL = "Use a public HTTPS link on the standard port."


def parse(url):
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


def _read(response, conn, limit, deadline, destination):
    if response.length is not None and response.length > limit:
        raise UploadRefused("The download exceeds the size limit.", 413)
    buffer = io.BytesIO() if destination is None else destination
    while True:
        cancellation.checkpoint()
        remaining = _timeout(deadline)
        if conn.sock:
            conn.sock.settimeout(remaining)
        chunk = response.read1(min(65536, limit + 1 - buffer.tell()))
        if not chunk:
            if response.length:
                raise OSError
            return buffer.getvalue() if destination is None else None
        buffer.write(chunk)
        if buffer.tell() > limit:
            raise UploadRefused("The download exceeds the size limit.", 413)


def fetch(url, limit, deadline, *, release_lookup=False, destination=None):
    for _ in range(REDIRECTS + 1):
        cancellation.checkpoint()
        parsed = parse(url)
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
                    return _read(response, conn, limit, deadline, destination)
            finally:
                conn.close()
        except UploadRefused:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise UploadRefused("Could not download the file. Check your connection or import a local file.", 502) from None
    raise UploadRefused("The link redirects too many times.")
