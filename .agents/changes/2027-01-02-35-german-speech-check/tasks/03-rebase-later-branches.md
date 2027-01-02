---
id: 03
dependencies: []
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

* [ ] `git rebase --onto task/...-10 e66ae04` on 13 (old tip `b062324`)
* [ ] `git rebase --onto task/...-13 b062324` on 14 (old tip `ec0c866`)
* [ ] `git rebase --onto task/...-14 ec0c866` on 15 (old tip `0fbe95d`)
* [ ] In a venv of its own outside the repo: per branch, relevant tests on both backends and ruff; for 14 and 15 also `python scripts/audit_editor_actions.py --check`
* [ ] Force-push 13, 14, 15 to `origin` with `--force-with-lease`

## Verification

* [ ] Each branch contains `b608504` and its predecessor's tip
* [ ] Tests, ruff and audit pass
* [ ] `origin` matches the local branches
