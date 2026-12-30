---
id: 05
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

* [ ] Failing tests first
* [ ] German number words without a new dependency: cardinals, ordinals, years, dates, decimal comma, thousands point
* [ ] Normalise both sides in `comparison` for `de`; ignore ordinal inflection
* [ ] Test that a `de` check selects a recogniser that declares `de` (stand-in for Qwen3-ASR)

## Verification

* [ ] `Am 23. Mai 1989` and the spoken form compare without errors
* [ ] A wrong number is still an error
* [ ] A `de` line is checked by the `de` recogniser, not the Chinese one
* [ ] Comparisons for other languages are unchanged
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
