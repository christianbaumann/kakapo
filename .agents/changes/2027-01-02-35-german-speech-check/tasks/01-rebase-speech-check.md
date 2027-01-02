---
id: 01
dependencies: []
---

# Task 01: Speech check branch carries the heading fix and passes gates and review

**Outcome:** The German speech check sits on the current language pack, including the number-first headings, and VoxCPM2 German stays stacked on it.

## References

* `../design.md#state-on-2027-01-02`, `../design.md#steps`
* [Delivery rule](../../../../.claude/rules/delivery-workflow.md)
* Worktrees `.agents/worktrees/2026-12-30-german-language-support-11`, `-12`
* Main files of 11: `src/kakapo/languages/{de_numbers,de,__init__}.py`, `spoken_words.py`, `audio_review.py`, `arena.py`, `tests/test_german_numbers.py`, `docs/ARCHITECTURE.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] `git rebase --onto task/...-10 e66ae04` on branch 11 (old tip `ffca052`)
* [ ] In a venv of its own outside the repo: tests of changed modules and their callers, also with `KAKAPO_BACKEND=cuda`; `uvx ruff@0.17.6 check src tests sdk`
* [ ] Second-agent review of the diff against task 10; fix findings test first
* [ ] `git rebase --onto task/...-11 ffca052` on branch 12 (old tip `58e6142`); run its tests
* [ ] Force-push 11 and 12 to `origin` with `--force-with-lease`

## Verification

* [ ] Both branches contain `b608504`
* [ ] Relevant tests pass on both backends; ruff is clean
* [ ] Review has no open finding
* [ ] `origin` matches both local branches
