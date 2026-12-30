---
id: 09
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

* [ ] Per gap: candidates with German support quoted from the source, licence, platforms, memory
* [ ] Propose one follow-up task per candidate worth a listening test
* [ ] Document what is not available in German

## Verification

* [ ] Every claim has a source link
* [ ] Each of the three gaps has a candidate or a documented limit
* [ ] `ruff check src tests sdk` and the relevant tests pass, also with `KAKAPO_BACKEND=cuda`
