---
id: 03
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

* [ ] Failing tests first: German, English, Dutch, short lines, mixed text, shared words (`die`, `war`, `man`)
* [ ] Add `detect(text)` returning `de` or `None`, standard library only
* [ ] Use it in `resolve()` after explicit hints and before the Latin script default

## Verification

* [ ] Clear German sentences resolve to `de`
* [ ] English, Dutch and unclear text resolve as before
* [ ] An explicit tag always wins
* [ ] German text with English names or a quote resolves to `de`
* [ ] `tests/test_indextts_plugin.py` still passes (its copy distinguishes EN/ZH only)
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
