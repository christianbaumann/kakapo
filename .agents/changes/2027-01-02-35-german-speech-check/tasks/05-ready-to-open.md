---
id: 05
dependencies:
- 04
---

# Task 05: PR 2 is ready to open on current `upstream/main`

**Outcome:** The German speech check is green on the base it will be merged into.

Blocked until [PR 44](https://github.com/xiaozealer/kakapo/pull/44) is merged.

## References

* `../design.md#rebase-now-ci-after-the-merge-of-pr-44`
* [Delivery rule](../../../../.claude/rules/delivery-workflow.md)
* Branches 11 and 12; files as in task 01
* Feature files affected: none (the repository has none)

## Work

* [ ] `git fetch upstream`; `git rebase --onto upstream/main task/...-10` on 11, then rebase 12 onto the new 11 (note both old tips first)
* [ ] Relevant tests on both backends and ruff
* [ ] Force-push 11 and 12 to `origin` with `--force-with-lease`
* [ ] `gh workflow run ci.yml -R christianbaumann/kakapo --ref task/2026-12-30-german-language-support-11`
* [ ] Update `../pr-description.md` with the CI result
* [ ] Open the PR only when the author asks: `christianbaumann:...-11` to `xiaozealer/kakapo` `main`

## Verification

* [ ] CI run is green on the branch tip
* [ ] `git log --format= --name-only upstream/main..task/...-11 | grep -E '^(\.agents|\.claude|CLAUDE\.md|\.gitignore)'` prints nothing
