"""The version of a release tag, and that version written into a copy of the source that an installer is built from.

    python3 scripts/release_version.py v0.6.0-preview.2                  # 0.6.0
    python3 scripts/release_version.py v0.6.0-preview.2 <source copy>    # writes it there too

The tag decides the version of a release. The version in the repository is what a build without a tag reports, so a
release needs no commit to change it. A preview has the version of its release: only the tag tells two apart."""
from __future__ import annotations  # also runs on the python3 of the Xcode command-line tools

import re
import sys
from pathlib import Path

# As tagPattern in desktop/src/main/manifest.ts.
TAG = re.compile(r"v((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})(?:-[0-9A-Za-z][0-9A-Za-z-]*(?:\.[0-9A-Za-z-]+)*)?")
FILES = {"pyproject.toml": rb'^(version = ")[^"\r\n]*(")', "src/kakapo/__init__.py": rb'^(__version__ = ")[^"\r\n]*(")'}


def version(tag: str) -> str:
    match = TAG.fullmatch(tag) if len(tag) <= 64 else None
    if not match:
        raise ValueError(f"Expected a version tag such as v0.6.0 or v0.6.0-preview.1, got {tag!r}")
    return match[1]


def stamp(copy, number: str) -> None:
    copy = Path(copy)
    if (copy / ".git").exists():
        raise ValueError(f"{copy} is a checkout. Write the version into a copy of the source.")
    version("v" + number)
    done = {}
    for name, pattern in FILES.items():
        data, count = re.subn(pattern, lambda m: m[1] + number.encode() + m[2], (copy / name).read_bytes(), flags=re.M)
        if count != 1:
            raise ValueError(f"Expected one version in {name}, found {count}")
        done[name] = data
    for name, data in done.items():
        (copy / name).write_bytes(data)


if __name__ == "__main__":
    try:
        number = version(sys.argv[1])
        for folder in sys.argv[2:]:
            stamp(folder, number)
    except ValueError as ex:
        sys.exit(str(ex))
    print(number)
