---
id: 06
status: done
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

* [x] Test text: passage from Kafka, "Die Verwandlung", plus sentences with numbers, dates, abbreviations and dialogue
* [x] Failing tests first, then add `de` to the `speak/1` op and its `[about]` text
* [x] Add German sentences under `DE` in `USUAL_TEXTS`
* [x] Generate the test text on the Mac; record Qwen3-ASR error rate, model, hardware, method, limits
* [x] Note whether German direction words are followed; add a `de` degree vocabulary only if they are

## Verification

* [x] The author has listened and accepted the audio (manual; not done without it)
* [x] `docs/VERIFIED.md` states the result and that NVIDIA is not checked
* [x] Volume of German lines is even
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Author listened and accepted (2026-12-30), including volume
* Audio: `../listening/voxcpm2/` (local only, `*.wav` ignored); reference for task 07
* Qwen3-ASR word error 5.3% (3.0% with equivalent spellings accepted); level spread like English, single runs up to 9.9 dB apart
* German direction words showed no effect: no `de` degree vocabulary
* Follow-ups: `tts/degree.py` treats non-Han phrases as English; speech check still flags `ca.`, `bzw.`, `7:45 Uhr`; `voxcpm_text.pieces` can cut after `19.`; closing `“`/`«` not seen as sentence end
