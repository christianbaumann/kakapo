---
id: 10
status: done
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

* [x] Add the registry and `languages/de.py`: abbreviations, ordinal nouns, pronouns, first person, headings, detection words
* [x] Feed `script.Rules` from the pack when the text is German; keep book `script_options` on top
* [x] Build the German heading and volume patterns from the pack
* [x] Add `language.detect` over the packs; do not call it from `resolve`

## Verification

* [x] `Nr. 5`, `23. Mai`, `12. Jahrhundert`, `20. Jh.` stay in one sentence in German text
* [x] English, Chinese and Dutch text splits as on `upstream/main` (`in room 12. April was there.`)
* [x] A plain-text German book is cut into its chapters; prose starting with `Teil` is no heading
* [x] A voice named `Du` stays in the cast for English and Chinese text
* [x] `detect` returns `de` for German and `None` for English, Dutch, Danish and short unclear text
* [x] `resolve` returns what it returns on `upstream/main`
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [x] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)

## Notes

* Branch `task/2026-12-30-german-language-support-10`: `4bde424`, `e66ae04`
* Verified: `test_language.py`, `test_script_rules.py`, `test_ebook.py` and 54 related files on both backends; ruff; second agent (first round failed on false `de`, fixed, then passed); 106,811 en/zh/nl chunks split as on `upstream/main`
* Deviations: splitter has no explicit `lang` argument (no caller yet, `Rules.for_language` is for task 14); heading rules stricter than the prototype; `detect` needs two different words, several shared words count only beside another
* Limits: German with only weak words is not detected; `Kapitel 3 Seite 4` is a heading, `Hundertstes Kapitel` is not; `casting/design.py` splits without the pack
* Not checked: heading rules against real German books
* `test_a_stream_that_starts_late` hangs in ffmpeg on this Mac, also on `upstream/main`
* PR 1: https://github.com/xiaozealer/kakapo/pull/44 (2026-12-31); `mac-install` run on a second Mac instead of GitHub, see `../mac-install-report.md`
* Review on PR 44 (number-first headings, number words, `Einleitung`, `Nachwort`): `b608504`, upstream CI green including `mac-install`; tasks 11-15 still stack on `e66ae04`
