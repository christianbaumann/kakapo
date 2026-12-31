---
id: 14
status: done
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

* [x] Add `Shelf.lang` (choice, metadata, detection over the chapter) and use it wherever the book's language feeds a request
* [x] Accept `lang` in `PATCH /api/books/{id}` for the book and for own chapters
* [x] Add the selector with `Automatic (<detected>)` in the book sheet and under own chapter text, strings in English and Chinese
* [x] Add the field to the assistant's book and chapter settings
* [x] Add the "Not supported in German" section to the usage guide

## Verification

* [x] Imported German TXT and pasted German text produce `de` line requests
* [x] A chosen language overrides metadata and detection; Automatic restores them
* [x] Lines with audio keep their request and key
* [x] `python scripts/audit_editor_actions.py --check` passes
* [x] The browser test passes on GitHub Actions
* [ ] Selector under own chapter text works in a running Studio (manual)
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [x] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)

## Notes

* Branch `task/2026-12-30-german-language-support-14` (on 13): `ec0c866`, pushed; PR 4 comes from it
* Verified: API and unit tests on both backends, `npm test`, editor audit; browser tests passed on GitHub Actions (run 52966521971); second agent, three rounds
* Deviations: detection is applied per chapter on request, not stored; a changed language reaches recorded lines only once their audio is dropped; locked and approved chapters are skipped
* Known gaps: failed single-line Regenerate; audio already missing at load; line edit while the own-chapter change is saving; re-perform and take repair keep the recording's language
