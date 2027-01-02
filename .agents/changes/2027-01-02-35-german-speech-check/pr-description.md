Title: German numbers, dates and money compare as spoken in the speech check

---

The speech check no longer reports a German line as wrong when the recogniser writes a number, date or amount in another spelling than the script.

Second of five PRs for German support. Builds on #44.

See also: #35

## What changes

- New `languages/de_numbers.py`: reads digits and number words alike in both texts, including dates, counts ("3mal") and money
- A language pack may now offer `units()`. `spoken_words.comparison` uses it, so German changes in the book check, Studio Review (also the seek position), plugin verification, the assistant's listening check and voice design; the listening test's error rate uses it too
- The listening test's error rate now counts apostrophes in German
- Other languages compare as before

Known limits. Correct readings still reported:
- abbreviations said in full ("ca.", "bzw.", "Goethestr.")
- "19,90 Euro" said as "neunzehn neunzig Euro"; cents below ten without "Cent" ("neunzehn Euro fünf")
- clock times with minutes ("7:45 Uhr"), "+5", "3x", "3-malig", units such as "km", "Mio.", "EUR", "ct"
- "das 3 Mal" (no dot) for "das 3. Mal" or "das dritte Mal"
- "5,50-10 €"; "2.500.000" said as "zwei Millionen fünfhunderttausend"
- "0,50 $" or "£0,50" said as "fünfzig Cent" or "Pence"; "US$ 5" said as "fünf US-Dollar"
- "3-jährig" heard as "dreijährige"
- number words written apart ("zweitausend fünf"), decimals with no word between them ("3,5, 4"), "3.5." at the end of a sentence (read as a date)

Wrong readings still accepted:
- wrong endings ("der zweite" / "der zweiten", "eine Million" / "einer Million")
- "Er ist 5." heard as "fünfte", "1. Platz" as "eine Platz"
- "am 3. Mai" heard as "drei", "der 2. Platz" as "zwei"
- in Studio Review only: a sign heard as another or none ("5 €" as "5 $" or "5")

## How it was checked

- New `tests/test_german_numbers.py`
- Relevant tests locally: mlx backend 1958 passed, 1 failed, 2 skipped; cuda backend 1959 passed, 2 skipped. The mlx failure (`test_models_can_be_listed_switched_and_are_remembered`) also fails without this change. One unnamed mlx failure in a first run did not recur in 7 reruns
- `ruff check src tests sdk` passes
- Review by a second agent; its two findings are fixed, none open
- Bug check on 150 stored pairs of script line and Qwen3-ASR transcript (synthetic VoxCPM2 German speech): no line came out worse than on `main`
- CI: PENDING
- NOT run: `test_project_video.py::test_a_stream_that_starts_late_or_early_stays_in_sync` (hangs with local ffmpeg), browser tests
- NOT checked: the Studio page with a real German line, human speech, NVIDIA

- [ ] `ruff check src tests sdk` and `pytest -q` pass
- [x] Every new string a person can see has English and Chinese entries (none added)
- [x] Docs changed where a command, setting, file or claim changed (`docs/ARCHITECTURE.md`)
- [x] No private audio, transcripts, voice banks, weights or keys are added

🤖 Generated with [Claude Code](https://claude.com/claude-code)
