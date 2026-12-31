---
id: 08
status: superseded
dependencies:
- 06
---

# Task 08: German voice design

**Outcome:** A German voice can be designed with VoxCPM2, or the limit is documented.

## References

* `design.md#models-without-german`
* Code: `plugins/openbmb.voxcpm2/plugin.toml` (`design_voice/1`), `casting/design.py` (`lang_of`), `casting/starter.py`, `casting/reference_texts.json`
* Tests: `tests/test_design.py`, `tests/test_starter_voices.py`
* Docs: `docs/VERIFIED.md`, `docs/USAGE.md`
* Feature files affected: none (the repository has none)

## Work

* [ ] Try `design_voice/1` with German descriptions and text; record results
* [ ] If accepted: failing tests first, declare `de`, add German design and starter texts

## Verification

* [ ] The author accepts the designed voices by ear (manual)
* [ ] Either German voice design works from a German book, or the docs say it is not available
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
