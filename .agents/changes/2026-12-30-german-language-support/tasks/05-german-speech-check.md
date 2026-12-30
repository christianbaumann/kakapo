---
id: 05
status: done
dependencies: []
---

# Task 05: German speech check

**Outcome:** Checking German audio no longer reports digits against spoken numbers as errors.

## References

* `design.md#check-with-qwen3-asr-plus-number-normalisation`
* Code: `src/kakapo/spoken_words.py` (`comparison`), new module for German numbers
* Callers affected: `studio/book_workflow.py` (`check_line`), `runtime/verify.py`, `agent_tools.py`, `casting/design.py`
* Tests: new tests for numbers; recogniser selection in the book or listening tests
* Feature files affected: none (the repository has none)

## Work

* [x] Failing tests first
* [x] German number words without a new dependency: cardinals, ordinals, years, dates, decimal comma, thousands point
* [x] Normalise both sides in `comparison` for `de`; ignore ordinal inflection
* [x] Test that a `de` check selects a recogniser that declares `de` (stand-in for Qwen3-ASR)

## Verification

* [x] `Am 23. Mai 1989` and the spoken form compare without errors
* [x] A wrong number is still an error
* [x] A `de` line is checked by the `de` recogniser, not the Chinese one
* [x] Comparisons for other languages are unchanged
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Verified: `tests/test_german_numbers.py`, caller tests on both backends, three review rounds by a second agent
* Deviation: `audio_review` (Studio Review) and `arena.error_rate` are normalised too; without them German lines were still flagged, the design names only `comparison`
* Still give false errors: times, currency, units, `§`, Roman numerals, `minus`, millions with a remainder
* Open (manual): behaviour on real Qwen3-ASR output, in the listening test
