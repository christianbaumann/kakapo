---
id: 06
dependencies:
- 05
---

# Task 06: VoxCPM2 speaks German

**Outcome:** The default speech model is offered for German, with measured quality and calibrated volume.

## References

* `design.md#two-speech-models-chosen-by-ear`
* `design.md#verification`
* Code: `src/kakapo/plugins/openbmb.voxcpm2/plugin.toml`, `src/kakapo/tts/engine.py` (`USUAL_TEXTS`)
* Tests: `tests/test_capabilities.py`, `tests/test_speech_engine.py`; new `tests/data/german_listening.txt`
* Docs: `docs/VERIFIED.md`, `docs/MODELS.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] Test text: passage from Kafka, "Die Verwandlung", plus sentences with numbers, dates, abbreviations and dialogue
* [ ] Failing tests first, then add `de` to the `speak/1` op and its `[about]` text
* [ ] Add German sentences under `DE` in `USUAL_TEXTS`
* [ ] Generate the test text on the Mac; record Qwen3-ASR error rate, model, hardware, method, limits
* [ ] Note whether German direction words are followed; add a `de` degree vocabulary only if they are

## Verification

* [ ] The author has listened and accepted the audio (manual; not done without it)
* [ ] `docs/VERIFIED.md` states the result and that NVIDIA is not checked
* [ ] Volume of German lines is even
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
