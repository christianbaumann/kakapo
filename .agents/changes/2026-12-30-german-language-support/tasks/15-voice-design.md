---
id: 15
status: todo
dependencies:
- 14
---

# Task 15: German voice design and starter voices

**Outcome:** German books and pasted German text get German designed and starter voices with VoxCPM2.

## References

* `design.md#voice-design-waits-for-listening`
* Prototype: branch `task/2026-12-30-german-language-support-08`
* Main: `plugins/openbmb.voxcpm2/plugin.toml` (`design_voice/1`), `casting/design.py`, `casting/starter.py`, `casting/reference_texts.json`, `books.py` (`voice_lang`), `studio/voices_api.py`, `book_workflow.py`, `editor/compose.js`
* Tests: `test_design.py`, `test_starter_voices.py`, `test_casting_requests.py`; docs: `docs/USAGE.md`, `docs/VERIFIED.md`
* Audio: `listening/voice_design/` (local)
* Feature files affected: none (the repository has none)

## Work

* [ ] Declare `de` on `design_voice/1`; add German anchor, mood and starter texts
* [ ] Take the book's language for design and starters (`voice_lang`: German only if most first chapters are)
* [ ] Update the voice design line in the usage guide and record the measurements

## Verification

* [ ] A German TXT book gets German voices, also with the dialog's default language
* [ ] An untagged English book with one German chapter keeps English voices
* [ ] A design model without `de` speaks English or Chinese and flags the voice
* [ ] English and Chinese voice design is unchanged
* [ ] The author accepts the voices by ear before the PR opens (manual)
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [ ] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)
