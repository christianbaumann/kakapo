---
id: 10
status: todo
dependencies: []
---

# Task 10: Language pack with German splitting, headings and detection

**Outcome:** German text splits into correct sentences, `ich` narration and German headings are recognised, and a new language is added in one module. No speech language changes yet.

## References

* `design.md#language-pack`, `design.md#german-split-rules-only-for-german-text`
* Prototype: branch `2026-12-30-german-language-support` (`script.py`, `ebook.py`, `language.py`)
* Main: new `src/kakapo/languages/`, `script.py`, `ebook.py`, `language.py` (`detect`, `DETECTABLE` only)
* Tests: `tests/test_script_rules.py`, `tests/test_ebook.py`, new `tests/test_language.py`; docs: `docs/ARCHITECTURE.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] Add the registry and `languages/de.py`: abbreviations, ordinal nouns, pronouns, first person, headings, detection words
* [ ] Feed `script.Rules` from the pack when the text is German; keep book `script_options` on top
* [ ] Build the German heading and volume patterns from the pack
* [ ] Add `language.detect` over the packs; do not call it from `resolve`

## Verification

* [ ] `Nr. 5`, `23. Mai`, `12. Jahrhundert`, `20. Jh.` stay in one sentence in German text
* [ ] English, Chinese and Dutch text splits as on `upstream/main` (`in room 12. April was there.`)
* [ ] A plain-text German book is cut into its chapters; prose starting with `Teil` is no heading
* [ ] A voice named `Du` stays in the cast for English and Chinese text
* [ ] `detect` returns `de` for German and `None` for English, Dutch, Danish and short unclear text
* [ ] `resolve` returns what it returns on `upstream/main`
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [ ] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)
