---
id: 07
status: superseded
dependencies:
- 06
---

# Task 07: Compare CosyVoice3 in German

**Outcome:** CosyVoice3 is measured in German beside VoxCPM2, and the preferred model is documented.

## References

* `design.md#two-speech-models-chosen-by-ear`
* Code: `src/kakapo/plugins/funaudiollm.cosyvoice3/` only if set-up fails
* Test text: `tests/data/german_listening.txt`
* Docs: `docs/VERIFIED.md`, `docs/MODELS.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] Set up the plugin (its set-up has never run); fix what fails, test first
* [ ] Generate the same text and record the same figures

## Verification

* [ ] Both models are compared by the author's ear (manual)
* [ ] `docs/VERIFIED.md` names the preference and the limits, or why CosyVoice3 did not run
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
