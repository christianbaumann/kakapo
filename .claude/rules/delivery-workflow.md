# Delivery

Fork-local rule, adapted from `finn-gewinnt`. Never part of a pull request.

## Branches and pull requests

One task of a change folder = one branch = one pull request.

- Task and design files under `.agents/changes/` live only on `main` of the fork, edited in the main checkout
- No feature branch. Where a workflow merges a task into `<change>`, do not merge; push the task branch
- Branch `task/<change>-<id>`, worktree `.agents/worktrees/<change>-<id>`. The branch is the claim
- Start it from `upstream/main`; with a dependency, from that task's branch (its PR merged: from `upstream/main`). Several dependencies: merge the others in
- Where a workflow says "merge `main`", merge `upstream/main`. Never merge the fork's `main` into a task branch
- A task is done, and satisfies dependencies, when committed, verified and pushed. Fix on a dependency: rebase the branches built on it
- Old branch `2026-12-30-german-language-support` and `task/...-07`, `-08` are the prototype: read only
- The branch never contains `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line
- PR from `christianbaumann:task/<change>-<id>` to `xiaozealer/kakapo` `main`, opened only when the user asks, one open at a time, in the order `design.md` gives. Rebase onto `upstream/main` first. No PR within the fork
- Every `gh pr` command names `-R christianbaumann/kakapo`, unless the user asked for an upstream PR (`-R xiaozealer/kakapo`). Never rely on the `gh` default: in a fork it can be the upstream repository
- Commit subject: one sentence that says what is true after the change
- Follow `.github/CONTRIBUTING.md`; the user posts the CLA acceptance

## Gates

Run locally what the Mac can check. GitHub Actions (`.github/workflows/ci.yml`) runs the whole suite and the browser tests.

- Run only the tests relevant to the change (test files of changed modules and their callers)
- The main checkout's `.venv` lacks `pytest`, `ruff` and `fastapi` (API tests skip). Use a venv outside the repo: `uv pip install -e "<worktree>[studio,books,dev]" 'numba>=0.62' pytest==9.2.0 torch==2.8.0 torchaudio==2.8.0`; `uvx ruff@0.17.6`
- Per task, in the task worktree: relevant tests (also with `KAKAPO_BACKEND=cuda`), `ruff check src tests sdk`, review by a second agent. No `ruff format`
- Editor bindings changed: `python scripts/audit_editor_actions.py --check`
- `frontend/` changed: `npm run build` and `npm test`, commit `src/kakapo/studio/web/`
- Browser tests run only on GitHub Actions
- Before the PR: the same for everything the branch adds to `upstream/main`; result in the PR description
- `ci.yml` does not run on task branches and has no selective mode: `gh workflow run ci.yml -R christianbaumann/kakapo --ref <branch>`, check with `gh run list`
- Green run before the PR

## Merge

The upstream maintainer merges. Never merge or close the PR yourself.
