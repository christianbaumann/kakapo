"""Decide what the CI run of a pull request tests, as outputs for the jobs after it.

A pull request that only changes documentation skips the browser tests and runs only the unit tests that may
read a document. Everything else runs in full, and so does every push to main. A change that cannot be read fails the run."""

import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHARDS = 3
# Text and pictures for readers. Markdown elsewhere can be part of the app (src/kakapo/skills) or of a test.
DOCS = re.compile(r"[^/]+\.md|\.github/(?:[^/]+/)*[^/]+\.md|docs/(?:[^/]+/)*[^/]+\.(?:md|png|jpe?g|gif|svg|webp|mp4)")
# Some of the repository's scripts read documents, so a test of any script counts too.
MAY_READ_A_DOCUMENT = re.compile(r"README|CONTRIBUTING|\bdocs\b|\.md\b|\bscripts\b")


def docs_only(paths):
    return bool(paths) and all(DOCS.fullmatch(p) for p in paths)


def changed():
    """The files the pull request changes. Its checkout is a merge commit, whose first parent is the target branch."""
    out = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"], cwd=ROOT)
    return [p for p in out.decode().split("\0") if p]


def document_tests():
    return [f"tests/{p.name}" for p in sorted((ROOT / "tests").glob("test_*.py"))
            if MAY_READ_A_DOCUMENT.search(p.read_text(encoding="utf-8"))]


def plan(event, paths):
    if event == "pull_request" and docs_only(paths()):
        return {"docs_only": "true", "shards": json.dumps(["1/1"]), "tests": " ".join(document_tests())}
    return {"docs_only": "false", "shards": json.dumps([f"{i}/{SHARDS}" for i in range(1, SHARDS + 1)]), "tests": ""}


if __name__ == "__main__":
    lines = "".join(f"{k}={v}\n" for k, v in plan(os.environ["GITHUB_EVENT_NAME"], changed).items())
    print(lines, end="")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(lines)
