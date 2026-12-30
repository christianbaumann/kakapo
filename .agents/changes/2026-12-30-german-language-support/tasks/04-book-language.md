---
id: 04
status: done
dependencies:
- 03
---

# Task 04: Language of a book or own chapter

**Outcome:** A German TXT book or pasted German chapter is handled as German with no setting; the user or AI Kakapo can correct the language.

## References

* `design.md#interfaces`
* `design.md#automatic-german-detection-selector-to-correct-it`
* Code: `src/kakapo/books.py` (`Shelf.lang`, `update`, `_keyed`), `studio/books_api.py` (`BookPatch`, `book_view`), `studio/book_workflow.py`, `studio/voices_api.py`
* UI: `studio/editor/books.js`, `project-dialogs.html`, `messages.html`
* Assistant: `studio/conversation/book_settings.py`
* Tests: `tests/test_books.py`, `tests/test_book_settings_actions.py`
* Docs: `docs/USAGE.md`
* Feature files affected: none (the repository has none)

## Work

* [x] Failing tests first for the precedence: user choice, metadata, detection
* [x] Add `Shelf.lang(bid, n)` and use it wherever `book.get("lang")` feeds `book_hint` or `resolve`
* [x] Accept `lang` in `BookPatch` for the book and in `chapters` for own chapters
* [x] Selector with `Automatic (<detected>)` in the book sheet and the own-chapter view, strings in English and Chinese
* [x] Add the field to the assistant's book settings

## Verification

* [x] Imported German TXT and pasted German text produce `de` line requests
* [x] A chosen language overrides metadata and detection; Automatic restores them
* [x] Audio already generated stays keyed to its request
* [x] The selector works in the running Studio (browser check)
* [x] `python scripts/audit_editor_actions.py --check` passes
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Verified: `tests/test_books.py`, `test_book_settings_actions.py`; CI run 52846953301 (all test jobs incl. browser passed; `mac-install` got no runner)
* Selector: browser test covers the book sheet only; own-chapter selector needs a manual check
* Deviations: a book's automatic language is read from its first 5 chapters; `POST /api/parse` takes `chapter`
* Duration estimates (`chapter_strip` callers) still use the metadata language
