---
id: 01
dependencies: []
---

# Task 01: Zip and tar.gz weights install on an exFAT model store

Reproduction test and fix in one task (one task = one PR).

## References

* `src/kakapo/runtime/files.py`: `_ignored()`, `_unpack()`
* `tests/test_url_weights.py`
* `docs/PLUGINS.md`, `docs/design/CONTRACTS.md`: tree hash exclusions

## Work

* [x] Failing tests: `._*` beside the top folder and inside it
* [x] `_ignored()` skips `._*`; `_unpack()` ignores `._*` when picking the top folder
* [x] Docs

## Verification

* [x] New tests red before, green after
* [x] The five pinned archives unpack to their pinned hash on an exFAT disk

Verified: `tests/test_url_weights.py`; `_unpack` of all five archives on exFAT, old code fails, new passes.
