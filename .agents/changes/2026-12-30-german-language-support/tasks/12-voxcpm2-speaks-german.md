---
id: 12
status: done
dependencies:
- 11
---

# Task 12: VoxCPM2 speaks German

**Outcome:** The default speech model is offered for German, at a calibrated volume, with measured quality beside CosyVoice3.

## References

* `design.md#voxcpm2-is-the-german-speech-model`
* Prototype: branch `2026-12-30-german-language-support` and `task/2026-12-30-german-language-support-07` (CosyVoice3 section)
* Main: `plugins/openbmb.voxcpm2/plugin.toml` (`speak/1` only), `tts/engine.py` (`USUAL_TEXTS`), `tests/data/german_listening.txt`, header comment of `plugins/funaudiollm.cosyvoice3/plugin.toml`
* Tests: `test_capabilities.py`, `test_speech_engine.py`, `test_bundled_locks.py`; docs: `docs/VERIFIED.md`, `docs/MODELS.md`
* Audio and measurements: `listening/voxcpm2/`, `listening/cosyvoice3/` (local)
* Feature files affected: none (the repository has none)

## Work

* [x] Declare `de` on VoxCPM2 `speak/1` and update its `[about]` text
* [x] Add the German usual sentences
* [x] Take over both measurement sections; CosyVoice3 says "no preference, unverified" instead of "pending"

## Verification

* [x] A German line selects VoxCPM2 on `mlx` and `cuda`
* [x] `VERIFIED.md` figures match the files in `listening/`, using the number comparison of task 11
* [x] VoxCPM2 listening is stated as accepted, NVIDIA as not checked, CosyVoice3 as no preference
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [x] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)

## Notes

* Branch `task/2026-12-30-german-language-support-12` (stacked on 11), pushed
* Verified: capability, engine, lock and degree tests on both backends; figures recomputed from `listening/` with the branch's comparison (VoxCPM2 5.3 %, CosyVoice3 6.7 %); second agent
* Deviation: built on task 11
* For the PR: VoxCPM2 is picked on `mlx` only if it is the sole speech model or the step default (CosyVoice3 ranks first otherwise); Drama 3, default narrator on 48 GB+ Macs, lists no German; `tts/degree.py` adds English degree words to German direction words
* Not checked: NVIDIA, model runs
