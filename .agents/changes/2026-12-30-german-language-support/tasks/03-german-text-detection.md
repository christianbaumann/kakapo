---
id: 03
status: done
dependencies: []
---

# Task 03: Detect German text

**Outcome:** German text without a language tag resolves to `de` instead of `en`.

## References

* `design.md#interfaces`
* `design.md#automatic-german-detection-selector-to-correct-it`
* Code: `src/kakapo/language.py` (`detect`, `resolve`)
* Callers to check: `tts/engine.py`, `ops/bindings.py`, `studio/listening.py`, `studio/review_speech.py`
* Tests: new `tests/test_language.py`
* Feature files affected: none (the repository has none)

## Work

* [x] Failing tests first: German, English, Dutch, short lines, mixed text, shared words (`die`, `war`, `man`)
* [x] Add `detect(text)` returning `de` or `None`, standard library only
* [x] Use it in `resolve()` after explicit hints and before the Latin script default

## Verification

* [x] Clear German sentences resolve to `de`
* [x] English, Dutch and unclear text resolve as before
* [x] An explicit tag always wins
* [x] German text with English names or a quote resolves to `de`
* [x] `tests/test_indextts_plugin.py` still passes (its copy distinguishes EN/ZH only)
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Verified: `tests/test_language.py`, `test_bindings_more.py`, `test_conversation_dialogue.py`, both backends; Gutenberg recall 80-90% of German sentences, whole books detected
* Deviations: `language.script_hint` (no detection) for sfx prompts, music descriptions and lyrics, which no `de` model covers; names, umlauts, `ß` and shared words alone are no evidence
* Short lines stay undetected: task 04 must judge the whole chapter
* Until task 06 is merged, untagged German `speak` steps pick no VoxCPM2
* German voice design descriptions now read as `de` and fall back to built-in sentences (task 08)
