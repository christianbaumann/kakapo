"""What a CI run tests: whether it needs tests, and the parts scripts/test.py splits the files into."""

import argparse
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ci_plan = load("ci_plan", ".github/scripts/ci_plan.py")
runner = load("kakapo_test_runner", "scripts/test.py")


@pytest.mark.parametrize("path", ["README.md", "README_zh-CN.md", "docs/USAGE.md", "docs/design/PLAN.md",
                                  "docs/media/banner.png", ".github/CONTRIBUTING.md"])
def test_a_pull_request_with_only_documents_and_their_pictures_needs_no_tests(path):
    assert ci_plan.docs_only("pull_request", lambda: [path])
    assert not ci_plan.docs_only("pull_request", lambda: [path, "src/kakapo/llm.py"])
    for event in ("push", "workflow_dispatch"):  # a release needs the full run on main
        assert not ci_plan.docs_only(event, lambda: [path])


@pytest.mark.parametrize("path", [
    "src/kakapo/skills/scenes.md", "sdk/README.md", "frontend/README.md", "tests/data/book.md",  # shipped or tested
    "docs/media/last-train.vsproj", "docs/conf.py", ".github/workflows/ci.yml", ".github/scripts/ci_plan.py",
    "pyproject.toml", "LICENSE", "docs/a.md/worker.py", "docs/notes.md\nsrc/x.py"])
def test_anything_else_needs_them(path):
    assert not ci_plan.docs_only("pull_request", lambda: [path])


def test_a_pull_request_without_changes_runs_in_full():
    assert not ci_plan.docs_only("pull_request", lambda: [])


@pytest.mark.parametrize("n", [1, 2, 3, 7])
def test_every_file_is_in_exactly_one_part(n):
    files = runner.test_files([])
    parts = [runner.part(files, i, n) for i in range(1, n + 1)]
    assert sorted(f for p in parts for f in p) == sorted(files)
    assert max(map(len, parts)) - min(map(len, parts)) <= 1
    assert parts == [runner.part(files[::-1], i, n) for i in range(1, n + 1)]


@pytest.mark.parametrize("text", ["0/3", "4/3", "1", "a/b", "1/0", "-1/3"])
def test_a_part_that_does_not_exist_is_refused(text):
    with pytest.raises(argparse.ArgumentTypeError):
        runner.shard(text)
