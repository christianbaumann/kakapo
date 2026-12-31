---
id: 12
status: todo
dependencies: []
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

* [ ] Declare `de` on VoxCPM2 `speak/1` and update its `[about]` text
* [ ] Add the German usual sentences
* [ ] Take over both measurement sections; CosyVoice3 says "no preference, unverified" instead of "pending"

## Verification

* [ ] A German line selects VoxCPM2 on `mlx` and `cuda`
* [ ] `VERIFIED.md` figures match the files in `listening/`, using the number comparison of task 11
* [ ] VoxCPM2 listening is stated as accepted, NVIDIA as not checked, CosyVoice3 as no preference
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [ ] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)
