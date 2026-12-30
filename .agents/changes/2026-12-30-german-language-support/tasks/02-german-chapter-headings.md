---
id: 02
status: done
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

* [x] Failing tests first
* [x] Match `Kapitel 3`, `Teil II`, `Prolog`, `Epilog`, `Vorwort`, `Erstes Kapitel`

## Verification

* [x] A plain-text German book is cut into its chapters
* [x] A prose line that starts with `Teil` or `Kapitel` mid-sentence is no heading
* [x] Existing heading tests are unchanged
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Verified: `tests/test_ebook.py`; 16 German, 6 English, 3 Chinese Gutenberg books (every added heading real, en/zh unchanged); tests also with `KAKAPO_BACKEND=cuda`
* Beyond design: a `Teil` line without text prefixes the next title (`VOLUME`)
* Not matched, follow-up candidates: `1. Kapitel`, `3. Teil`, `Kapitel Drei`, `Nachwort`, `Einleitung`, `Erstes Buch`
* Possible false positive: short hard-wrapped line such as `Teil 2 Der Rest fehlte.`
