---
id: 01
dependencies: []
status: done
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

* [x] `git rebase --onto task/...-10 e66ae04` on branch 11 (old tip `ffca052`)
* [x] In a venv of its own outside the repo: tests of changed modules and their callers, also with `KAKAPO_BACKEND=cuda`; `uvx ruff@0.17.6 check src tests sdk`
* [x] Second-agent review of the diff against task 10; fix findings test first
* [x] `git rebase --onto task/...-11 ffca052` on branch 12 (old tip `58e6142`); run its tests
* [x] Force-push 11 and 12 to `origin` with `--force-with-lease`

## Verification

* [x] Both branches contain `b608504`
* [x] Relevant tests pass on both backends; ruff is clean
* [x] Review has no open finding
* [x] `origin` matches both local branches

## Notes

- 11 `ffca052` -> `8d36438`, 12 `58e6142` -> `94f13df`, no conflicts, pushed
- Review: fixed `fc4f278` (`5%-10%` read as minus), `8d36438` (digit runs over 4300 raised); no open finding
- Open limit for the PR: wrong ordinal endings compare equal (`der zweite` / `der zweiten`)
- Tests pass on both backends except, on mlx only, `test_models_can_be_listed_switched_and_are_remembered` (also fails on `b608504`)
- `test_project_video.py::...stays_in_sync` not run: hangs with local ffmpeg 9.1
- One unnamed intermittent mlx failure in the first run, not reproduced in 7 reruns
