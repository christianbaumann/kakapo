---
id: 02
dependencies: []
---

# Task 02: German chapter headings

**Outcome:** German headings in books without a contents list start a chapter.

## References

* `design.md#built-in-split-rules-and-headings`
* Code: `src/kakapo/ebook.py` (`HEADING`, `chapters_from_paragraphs`)
* Tests: `tests/test_ebook.py`
* Docs: `docs/USAGE.md` if it lists recognised headings
* Feature files affected: none (the repository has none)

## Work

* [ ] Failing tests first
* [ ] Match `Kapitel 3`, `Teil II`, `Prolog`, `Epilog`, `Vorwort`, `Erstes Kapitel`

## Verification

* [ ] A plain-text German book is cut into its chapters
* [ ] A prose line that starts with `Teil` or `Kapitel` mid-sentence is no heading
* [ ] Existing heading tests are unchanged
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
