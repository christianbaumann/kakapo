"""kakapo://open?url=<encodeURIComponent(address)>: a link that offers a project file to the editor.

A link is only ever a suggestion. Nothing here opens a connection. The same grammar is in desktop/src/main/share.ts
and scripts/mac/ShareLink.swift, and tests/share_links.json holds all three to it. Standard library only."""
from __future__ import annotations

import re
from urllib.parse import quote, unquote

LONGEST = 2048
SCHEME = "kakapo:"
_ESC = "%[0-9A-Fa-f]{2}"
_LINK = re.compile(rf"kakapo://open/?\?url=((?:[A-Za-z0-9\-_.!~*'()]|{_ESC})+)", re.I | re.A)
# One plain grammar instead of a URL parser in each language, which would not all agree.
_PROJECT = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::443)?/"
                      rf"(?:[a-z0-9\-._~!$&'()*+,;=:@/]|{_ESC})*(?<!/)\.vsproj"
                      rf"(?:\?(?:[a-z0-9\-._~!$&'()*+,;=:@/?]|{_ESC})*)?", re.I | re.A)
_PLAIN = re.compile("[!-~]+")


def valid_address(address) -> bool:
    """Whether an address may be offered at all. Fetching it needs its own checks and the user's consent."""
    return isinstance(address, str) and len(address) <= LONGEST and bool(_PLAIN.fullmatch(address) and _PROJECT.fullmatch(address))


def project_address(link) -> str | None:
    if not isinstance(link, str) or len(link) > 3 * LONGEST + 32 or not _PLAIN.fullmatch(link):
        return None
    found = _LINK.fullmatch(link)
    if not found:
        return None
    try:
        address = unquote(found[1], errors="strict")
    except UnicodeDecodeError:
        return None
    return address if valid_address(address) else None


def _encoded(address):  # as encodeURIComponent
    return quote(address, safe="!~*'()")


def make_link(address) -> str:
    if not valid_address(address):
        raise ValueError("Use an HTTPS address of a .vsproj file.")
    return "kakapo://open?url=" + _encoded(address)


def fragment(address) -> str:
    """What the editor's page is opened with."""
    return "#open=" + _encoded(address)
