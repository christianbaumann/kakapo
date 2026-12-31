---
id: 13
status: done
dependencies:
- 10
---

# Task 13: Untagged German resolves to German

**Outcome:** German text without a language tag is handled as German in requests; descriptions and lyrics behave as before.

## References

* `design.md#interfaces-and-behaviour`, `design.md#automatic-detection-selector-to-correct-it`
* Prototype: branch `2026-12-30-german-language-support` (`language.py`, `ops/bindings.py`, `studio/conversation/`)
* Main: `language.py` (`resolve`, `script_hint`), `ops/bindings.py` (`written_in`), `studio/conversation/dialogue.py`, `cloud_direction.py`, `cloud_turn.py`
* Tests: `test_language.py`, `test_bindings_more.py`, `test_conversation_dialogue.py`
* Feature files affected: none (the repository has none)

## Work

* [x] Use `detect` in `resolve` after explicit hints
* [x] Add `script_hint` and use it for sfx prompts, music descriptions and lyrics
* [x] Keep detection for speech and chat text in the conversation callers

## Verification

* [x] Clear German resolves to `de`; an explicit tag wins; English, Dutch and unclear text as before
* [x] A German sfx prompt selects the same model as on `upstream/main`
* [x] A German sfx description is translated for an English-only model
* [x] `test_request_text_ratchet.py`, `test_wording_invariance.py` pass
* [ ] `test_indextts_plugin.py` passes (skips without the licensed `kakapo-indextts`)
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [x] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)

## Notes

* Branch `task/2026-12-30-german-language-support-13` (stacked on 10): `b062324`, pushed
* Verified: 150 related files on both backends, second agent (first round failed: voice design flagged German descriptions; fixed, passed); two commits squashed before push
* Deviation: voice design goes by writing system until task 15
* For the PR: "same take, revised" raises `TakeChanged` for untagged German takes made before; no "rushed" pace check and no whisper repair for German; needs PR 3 first (`de` speech model)
* Short sound descriptions like `Ein Hund bellt in der Ferne.` stay undetected
