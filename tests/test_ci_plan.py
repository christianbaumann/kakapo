"""What a CI run tests: the documentation-only plan, and the parts scripts/test.py splits the files into."""

import argparse
import importlib.util
import json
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
def test_a_document_or_its_picture_is_documentation(path):
    assert ci_plan.docs_only([path])
    assert not ci_plan.docs_only([path, "src/kakapo/llm.py"])


@pytest.mark.parametrize("path", [
    "src/kakapo/skills/scenes.md", "sdk/README.md", "frontend/README.md", "tests/data/book.md",  # shipped or tested
    "docs/media/last-train.vsproj", "docs/conf.py", ".github/workflows/ci.yml", ".github/scripts/ci_plan.py",
    "pyproject.toml", "LICENSE", "docs/a.md/worker.py", "docs/notes.md\nsrc/x.py"])
def test_anything_else_is_not(path):
    assert not ci_plan.docs_only([path])


def test_only_a_documentation_pull_request_runs_less():
    everything = {"docs_only": "false", "shards": json.dumps(["1/3", "2/3", "3/3"]), "tests": ""}
    assert ci_plan.plan("pull_request", lambda: ["docs/USAGE.md", "src/kakapo/llm.py"]) == everything
    assert ci_plan.plan("pull_request", lambda: []) == everything
    for event in ("push", "workflow_dispatch"):  # a release needs the full run on main
        assert ci_plan.plan(event, lambda: ["README.md"]) == everything
    less = ci_plan.plan("pull_request", lambda: ["README.md"])
    assert less["docs_only"] == "true" and less["shards"] == '["1/1"]'
    tests = less["tests"].split()
    # The last two read documents through a script.
    assert {"tests/test_plugin_docs.py", "tests/test_license_boundaries.py", "tests/test_action_inventory.py",
            "tests/test_native_editor_setup.py"} <= set(tests)
    assert all((ROOT / t).is_file() for t in tests)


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
