---
id: 01
dependencies: []
---

# Task 01: German sentence splitting

**Outcome:** German abbreviations and ordinals no longer break a sentence, and first-person narration with `ich` is recognised.

## References

* `design.md#built-in-split-rules-and-headings`
* Code: `src/kakapo/script.py` (`ABBREVIATIONS`, `PRONOUNS`, `_first_person`, `sentences`)
* Tests: `tests/test_script_rules.py`
* Feature files affected: none (the repository has none)

## Work

* [ ] Failing tests first for `Nr. 5`, `bzw. Haus`, `23. Mai`, `12. Jahrhundert`, `3. Stock`, `2. Kapitel`, `5. Mal`
* [ ] Add German abbreviations (`nr`, `bzw`, `ca`, `ggf`, `vgl`, `str` and others) to the built-ins
* [ ] Keep a one or two digit ordinal with a following known German noun
* [ ] Recognise `ich`, `mich`, `mir` as first person; add German pronouns to `PRONOUNS`
* [ ] Check the noun list against real public-domain German text

## Verification

* [ ] The listed examples stay one sentence
* [ ] A sentence ending in a number still ends it (`Es war 1989. Dann ging er.`)
* [ ] A German story told as `ich` is detected as first person
* [ ] English and Chinese splitting tests are unchanged
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
