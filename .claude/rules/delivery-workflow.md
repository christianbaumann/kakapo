# Delivery

Fork-local rule, adapted from `finn-gewinnt`. Never part of a pull request.

## Branches and pull requests

One stage of upstream issue #35 = one change folder = one branch = one pull request.

- Task and design files under `.agents/changes/` live only on `main` of the fork, edited in the main checkout
- Feature branch `<change>` from `upstream/main`, worktree `.agents/worktrees/<change>`. Stage 2 starts from the stage 1 branch if that is not merged yet
- Where a workflow says "merge `main` into `<change>`", merge `upstream/main`. Never merge the fork's `main` into it
- Per task: branch `task/<change>-<id>` from the feature branch, worktree `.agents/worktrees/<change>-<id>`. The branch is the claim
- Rebase the task branch onto the feature branch before merging, then `merge --ff-only`. No pull request per task
- The branch never contains `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line
- All tasks of the stage done: one PR from `christianbaumann:<change>` to `xiaozealer/kakapo` `main`, opened only when the user asks. No PR within the fork
- Every `gh pr` command names `-R christianbaumann/kakapo`, unless the user asked for an upstream PR (`-R xiaozealer/kakapo`). Never rely on the `gh` default: in a fork it can be the upstream repository
- Commit subject: one sentence that says what is true after the change
- Follow `.github/CONTRIBUTING.md`; the user posts the CLA acceptance

## Gates

Run locally what the Mac can check. GitHub Actions (`.github/workflows/ci.yml`) runs the whole suite and the browser tests.

- Run only the tests relevant to the change (test files of changed modules and their callers)
- Python in a worktree uses the main checkout's environment: `<main>/.venv/bin/python scripts/test.py <files>`
- Per task, in the task worktree: relevant tests (also with `KAKAPO_BACKEND=cuda`), `ruff check src tests sdk`, review by a second agent. No `ruff format`
- Editor bindings changed: `python scripts/audit_editor_actions.py --check`
- `frontend/` changed: `npm run build` and `npm test`, commit `src/kakapo/studio/web/`
- Browser tests run only on GitHub Actions
- Before the PR: the same in the feature worktree for everything the branch touches; result in the PR description
- Push the feature branch after every task merge
- `ci.yml` does not run on feature branches and has no selective mode: `gh workflow run ci.yml -R christianbaumann/kakapo --ref <branch>`, check with `gh run list`
- Green run before the PR

## Merge

The upstream maintainer merges. Never merge or close the PR yourself.
