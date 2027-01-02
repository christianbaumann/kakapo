---
id: 02
dependencies: []
---

# Task 02: Speech check is tried on stored German transcripts

**Outcome:** It is known whether the number comparison misjudges real Qwen3-ASR output.

## References

* `../design.md#check-against-stored-transcripts-before-the-pr`
* Input: `../../2026-12-30-german-language-support/listening/voxcpm2/asr.json` (`text`, `heard`)
* Code, read only: `spoken_words.comparison`, `arena.error_rate` on branch 11 (`ffca052` or later)
* Feature files affected: none (the repository has none)

## Work

* [ ] Run the comparison on every `text`/`heard` pair with a script in the scratchpad
* [ ] Compare with the result on `upstream/main`; inspect every pair whose result differs or still has errors
* [ ] Record findings under `## Notes` here: pair, expected, actual, bug or recogniser error
* [ ] Change no branch; task 04 fixes bugs

## Verification

* [ ] Every pair is accounted for
* [ ] Each remaining difference is classed as bug, known limit or real recogniser error
