---
id: 04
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

* [ ] Failing tests first for the precedence: user choice, metadata, detection
* [ ] Add `Shelf.lang(bid, n)` and use it wherever `book.get("lang")` feeds `book_hint` or `resolve`
* [ ] Accept `lang` in `BookPatch` for the book and in `chapters` for own chapters
* [ ] Selector with `Automatic (<detected>)` in the book sheet and the own-chapter view, strings in English and Chinese
* [ ] Add the field to the assistant's book settings

## Verification

* [ ] Imported German TXT and pasted German text produce `de` line requests
* [ ] A chosen language overrides metadata and detection; Automatic restores them
* [ ] Audio already generated stays keyed to its request
* [ ] The selector works in the running Studio (browser check)
* [ ] `python scripts/audit_editor_actions.py --check` passes
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
