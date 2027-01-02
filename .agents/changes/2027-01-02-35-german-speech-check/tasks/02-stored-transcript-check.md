---
id: 02
dependencies: []
status: done
---

# Task 02: Speech check is tried on stored German transcripts

**Outcome:** It is known whether the number comparison misjudges real Qwen3-ASR output.

## References

* `../design.md#check-against-stored-transcripts-before-the-pr`
* Input: `../../2026-12-30-german-language-support/listening/voxcpm2/asr.json` (`text`, `heard`)
* Code, read only: `spoken_words.comparison`, `arena.error_rate` on branch 11 (`ffca052` or later)
* Feature files affected: none (the repository has none)

## Work

* [x] Run the comparison on every `text`/`heard` pair with a script in the scratchpad
* [x] Compare with the result on `upstream/main`; inspect every pair whose result differs or still has errors
* [x] Record findings under `## Notes` here: pair, expected, actual, bug or recogniser error
* [x] Change no branch; task 04 fixes bugs

## Verification

* [x] Every pair is accounted for
* [x] Each remaining difference is classed as bug, known limit or real recogniser error

## Notes

150 pairs, `ffca052` vs `upstream/main`: errors 41 -> 35, 6 cleared, none worse, no bug, no new false accept. Reproduced by a second agent. # = 0-based index in `asr.json`. "Recogniser" = ASR or TTS deviation (no listening, not separated).

Cleared: #15-17, 54-56 (date and year said as words).

| # | expected | heard (compared) | class |
|---|---|---|---|
| 18,20,57 | `7:45 Uhr` | `7 45` | known limit (times); "Uhr" also absent |
| 19 | `7:45` | `7 Uhr 45` | known limit (times) |
| 58 | `7:45 Uhr` | `7 von 45` | recogniser ("von"); times |
| 59 | `7:45 Uhr`, `12` | `7 45`, `One Falls` | times; recogniser (Gleis) |
| 21-23,61,62 | `ca.` | `circa` | known limit, unlisted (abbreviation) |
| 60 | `19,90 Euro`, `ca.` | `neunzehn neunzig Euro` (`19 90`), `circa` | known limit, unlisted (price without "Komma", "Euro" after the cents) |
| 24,25,63,64 | `Goethestr.` | `Goetheest` / `Goethestrasse` / `Göterst` | #25 known limit, unlisted (abbreviation); others recogniser |
| 64 | `8, 3.` | `Eichte` | recogniser |
| 24-26,63-65 | `bzw.` | `beziehungsweise` | known limit, unlisted (abbreviation) |
| 27-29,67,68 | `z. B.` | `Zählbäuer` / `C, B` / `zählt b` / `CP` / `Zebb` | recogniser |
| 66 | (nothing) | `erst` | recogniser |
| 40,41 | `ungeheueren` | `ungeheuren` | recogniser (spelling variant) |
| 45,47 | `seine vielen` | `punkte seine vielen` / `punkte sehr viele fielen` | recogniser |
| 83,89,127 | `Ich habe` | `Er hat` / `Ja, ich habe` / `Ich hab` | recogniser |
| 116,120,136,148 | `dir doch` | `jedoch` | recogniser |

- Accepted although possibly misread: #24-26 `3. Stock` heard `drei Stock` (listed limit, same kind as `der 2. Platz` / `zwei`).
- `19,90 Euro` heard `neunzehn Komma neunzig Euro` (#21,22,61,62) compares equal: odd reading, same value.
- Not covered: Review seek position (no word marks stored).
