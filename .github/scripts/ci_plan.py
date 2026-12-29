"""Decide whether the CI run of a pull request needs tests, as an output for the jobs after it.

A pull request that only changes documentation runs none. The tests that read documents run on main after the merge.
Everything else runs in full, and so does every push to main. A change that cannot be read fails the run."""

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Text and pictures for readers. Markdown elsewhere can be part of the app (src/kakapo/skills) or of a test.
DOCS = re.compile(r"[^/]+\.md|\.github/(?:[^/]+/)*[^/]+\.md|docs/(?:[^/]+/)*[^/]+\.(?:md|png|jpe?g|gif|svg|webp|mp4)")


def changed():
    """The files the pull request changes. Its checkout is a merge commit, whose first parent is the target branch."""
    out = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"], cwd=ROOT)
    return [p for p in out.decode().split("\0") if p]


def docs_only(event, paths):
    if event != "pull_request":
        return False
    files = paths()
    return bool(files) and all(DOCS.fullmatch(p) for p in files)


if __name__ == "__main__":
    line = f"docs_only={str(docs_only(os.environ['GITHUB_EVENT_NAME'], changed)).lower()}\n"
    print(line, end="")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(line)
