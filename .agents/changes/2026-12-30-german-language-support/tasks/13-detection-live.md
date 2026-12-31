---
id: 13
status: todo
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

* [ ] Use `detect` in `resolve` after explicit hints
* [ ] Add `script_hint` and use it for sfx prompts, music descriptions and lyrics
* [ ] Keep detection for speech and chat text in the conversation callers

## Verification

* [ ] Clear German resolves to `de`; an explicit tag wins; English, Dutch and unclear text as before
* [ ] A German sfx prompt selects the same model as on `upstream/main`
* [ ] A German sfx description is translated for an English-only model
* [ ] `test_indextts_plugin.py`, `test_request_text_ratchet.py`, `test_wording_invariance.py` pass
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
* [ ] The branch holds no file under `.agents/`, `.claude/`, `CLAUDE.md` or its `.gitignore` line (`design.md#never-in-an-upstream-pr`)
