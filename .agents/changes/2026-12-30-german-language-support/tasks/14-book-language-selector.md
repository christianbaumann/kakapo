---
id: 14
status: todo
dependencies:
- 10
---

# Task 14: Language of a book or own chapter

**Outcome:** A German TXT book or pasted chapter is read in German with no setting; the user or AI Kakapo can correct the language. The usage guide says what German does not cover.

## References

* `design.md#interfaces-and-behaviour`, `design.md#features-without-german`
* Prototype: branch `2026-12-30-german-language-support` (`books.py`, `studio/`, `docs/USAGE.md`)
* Main: `books.py` (`Shelf.lang`, `auto_lang`, `update`), `studio/books_api.py`, `book_workflow.py`, `book_bridge.py`, `scene_production.py`, `server.py`, `voices_api.py`, `conversation/book_settings.py`, `editor/{books,chapters,compose}.js`, `editor/{messages,project-dialogs,workspace}.html`
* Tests: `test_books.py`, `test_book_settings_actions.py`, `test_speech_evidence.py`, `frontend/tests/bookLanguage.e2e.ts`; docs: `docs/USAGE.md`, `docs/ACTION_INVENTORY.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] Add `Shelf.lang` (choice, metadata, detection over the chapter) and use it wherever the book's language feeds a request
* [ ] Accept `lang` in `PATCH /api/books/{id}` for the book and for own chapters
* [ ] Add the selector with `Automatic (<detected>)` in the book sheet and under own chapter text, strings in English and Chinese
* [ ] Add the field to the assistant's book and chapter settings
* [ ] Add the "Not supported in German" section to the usage guide

## Verification

* [ ] Imported German TXT and pasted German text produce `de` line requests
* [ ] A chosen language overrides metadata and detection; Automatic restores them
* [ ] Lines with audio keep their request and key
* [ ] `python scripts/audit_editor_actions.py --check` passes
* [ ] The browser test passes on GitHub Actions
* [ ] Selector under own chapter text works in a running Studio (manual)
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [ ] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)
