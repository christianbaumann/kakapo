---
id: 09
status: done
dependencies: []
---

# Task 09: Models for the remaining gaps

**Outcome:** For line editing, mood scoring and built-in voices, a German-capable candidate is named or the feature is documented as not available.

## References

* `design.md#models-without-german`
* Plugins today: `dots.tts-edit`, `astar.meralion-ser`, `hexgrad.kokoro-82m`; runtimes with `de` in `plugins/*/families.toml`
* Output: `research.md` in this change folder (on `main`, not in PRs)
* Docs (PR): `docs/USAGE.md`
* Feature files affected: none (the repository has none)

## Work

* [x] Per gap: candidates with German support quoted from the source, licence, platforms, memory
* [x] Propose one follow-up task per candidate worth a listening test
* [x] Document what is not available in German

## Verification

* [x] Every claim has a source link
* [x] Each of the three gaps has a candidate or a documented limit
* [x] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`

## Notes

* Result: `research.md`; `docs/USAGE.md`, "Not supported in German"
* Verified: second agent opened the source links (licence texts not opened, no model run); docs tests also with `KAKAPO_BACKEND=cuda`
* Follow-ups proposed in `research.md` (10-13), not created as tasks
