---
id: 11
status: todo
dependencies:
- 10
---

# Task 11: Speech check reads German numbers

**Outcome:** Checking German audio no longer reports digits against spoken number words as errors, and a wrong number stays an error.

## References

* `design.md#check-with-qwen3-asr-and-number-normalisation`
* Prototype: branch `2026-12-30-german-language-support` (`german_numbers.py`, `spoken_words.py`, `audio_review.py`, `arena.py`)
* Main: new `languages/de_numbers.py`, one hook in `languages/de.py`, `spoken_words.py`, `audio_review.py`, `arena.py`
* Tests: prototype `tests/test_german_numbers.py`; docs: `docs/ARCHITECTURE.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] Move the number normaliser into the pack and reach it by `lang` from `comparison`
* [ ] Use it in Studio Review (also the seek position) and in the listening test's error rate
* [ ] Carry over the tests

## Verification

* [ ] `Am 23. Mai 1989` and its spoken form compare without errors, in the book check and in Review
* [ ] Wrong day, year, decimal, sign or percentage is still an error
* [ ] Review seeks to the wrong word, also when the recogniser splits a number
* [ ] A `de` line is checked by a recogniser that declares `de`
* [ ] Comparisons for other languages are unchanged
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [ ] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)
