---
id: 06
status: blocked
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

* [ ] The author has listened and accepted the audio (manual; not done without it)
* [x] `docs/VERIFIED.md` states the result and that NVIDIA is not checked
* [ ] Volume of German lines is even
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Blocked: author's listening acceptance. Branch `task/2026-12-30-german-language-support-06` (pushed, not merged)
* Audio: `.agents/worktrees/2026-12-30-german-language-support-06/outputs/german_listening/` (`f_01..13`, `m_01..13`); keep the worktree until heard
* Listen especially to lines 6-10, male line 3, male lines 4 and 12 (quiet)
* On accept: rebase, merge into the stage branch, set `status: done`
* Qwen3-ASR word error 5.3% (about 3% with equivalent spellings accepted); level spread like English, single runs up to 9.9 dB apart (volume box left open)
* German direction words showed no effect: no `de` degree vocabulary
* Follow-ups found: `tts/degree.py` treats non-Han phrases as English; speech check still flags `ca.`, `bzw.`, `7:45 Uhr`; `voxcpm_text.pieces` can cut after `19.`; closing `“`/`«` not seen as sentence end
