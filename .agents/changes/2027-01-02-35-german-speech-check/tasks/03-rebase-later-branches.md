---
id: 03
dependencies: []
status: done
---

# Task 03: Detection, selector and voice design branches carry the heading fix

**Outcome:** The branches for PRs 4 and 5 are built on the current language pack.

## References

* `../design.md#rebase-all-later-branches-in-one-pass`
* [Delivery rule](../../../../.claude/rules/delivery-workflow.md)
* Worktrees `.agents/worktrees/2026-12-30-german-language-support-13`, `-14`, `-15`
* 13: `language.py`, `ops/bindings.py`, `studio/conversation/`
* 14: `books.py`, `studio/`, `studio/editor/`, `docs/USAGE.md`
* 15: `casting/`, `plugins/openbmb.voxcpm2/plugin.toml`
* Feature files affected: none (the repository has none)

## Work

* [x] `git rebase --onto task/...-10 e66ae04` on 13 (old tip `b062324`)
* [x] `git rebase --onto task/...-13 b062324` on 14 (old tip `ec0c866`)
* [x] `git rebase --onto task/...-14 ec0c866` on 15 (old tip `0fbe95d`)
* [x] In a venv of its own outside the repo: per branch, relevant tests on both backends and ruff; for 14 and 15 also `python scripts/audit_editor_actions.py --check`
* [x] Force-push 13, 14, 15 to `origin` with `--force-with-lease`

## Verification

* [x] Each branch contains `b608504` and its predecessor's tip
* [x] Tests, ruff and audit pass
* [x] `origin` matches the local branches

## Notes

- 13 `b062324` -> `b0d7a8d`, 14 `ec0c866` -> `8ac9151`, 15 `0fbe95d` -> `adf4bfd`, no conflicts, patches identical, pushed
- Relevant tests pass on both backends except, on mlx only, `test_models_can_be_listed_switched_and_are_remembered` (also fails on `upstream/main`)
- `test_project_video.py::...stays_in_sync` hangs with local ffmpeg 9.1, also on `upstream/main`
- `test_run_code.py::test_limits_stop_the_program[while True: pass-cpu]` failed once under full-suite load on 13, passed alone
- ruff clean; editor-actions audit exit 0 on 14, 15; browser tests not run
