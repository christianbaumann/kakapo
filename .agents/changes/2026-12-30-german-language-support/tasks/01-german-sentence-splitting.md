---
id: 01
status: done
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

* [x] Failing tests first for `Nr. 5`, `bzw. Haus`, `23. Mai`, `12. Jahrhundert`, `3. Stock`, `2. Kapitel`, `5. Mal`
* [x] Add German abbreviations (`nr`, `bzw`, `ca`, `ggf`, `vgl`, `str` and others) to the built-ins
* [x] Keep a one or two digit ordinal with a following known German noun
* [x] Recognise `ich`, `mich`, `mir` as first person; add German pronouns to `PRONOUNS`
* [x] Check the noun list against real public-domain German text

## Verification

* [x] The listed examples stay one sentence
* [x] A sentence ending in a number still ends it (`Es war 1989. Dann ging er.`)
* [x] A German story told as `ich` is detected as first person
* [x] English and Chinese splitting tests are unchanged
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Verified: `tests/test_script_rules.py`, callers on both backends; Gutenberg German texts, one English text
* Wider than the design table: more abbreviations and ordinal nouns
* German pronouns `du/er/es/sie/mir` apply only to text detected as German (else a voice `Du` would drop from the cast)
* Accepted limit of global rules: another language's sentence ending in a 1-2 digit number before e.g. `August` is joined
* Pre-existing, own task: one stray `«` inverts `»…«` pairing for the rest of the text
