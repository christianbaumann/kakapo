---
id: 11
status: done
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

* [x] Move the number normaliser into the pack and reach it by `lang` from `comparison`
* [x] Use it in Studio Review (also the seek position) and in the listening test's error rate
* [x] Carry over the tests

* [x] `3mal`, `20-mal`, `3-jährig` and currency amounts compare equal to the spoken words

## Verification

* [x] `Am 23. Mai 1989` and its spoken form compare without errors, in the book check and in Review
* [x] Wrong day, year, decimal, sign or percentage is still an error
* [x] Review seeks to the wrong word, also when the recogniser splits a number
* [x] A `de` line is checked by a recogniser that declares `de`
* [x] Comparisons for other languages are unchanged
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [x] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)

## Notes

* Branch `task/2026-12-30-german-language-support-11` (stacked on 10): `60fd98e`, pushed
* Verified: `test_german_numbers.py`, `test_speech_evidence.py` and related files on both backends; en/zh/fr/ja/nl output identical to `upstream/main`; second agent, four rounds, last passed; commits squashed before push
* Deviations: hook is `units` in `de.py`; new `languages.pack(lang)`; "minus" handling and separated adjacent numbers beyond the prototype
* Limits: listed in the commit message
* Manual: real German audio with a real recogniser
* Added `737214c`, `ffca052` (multiples, currency), pushed; use the limit list of `ffca052` for the PR
* In Studio Review a wrong currency sign passes (`5 €` heard as `5 $`), as on `upstream/main`
